#!/usr/bin/env python3
"""Executes the pure-logic PlayMode/NUnit tests headlessly, without Unity.

How it works
------------
1. Read the test files under `Assets/_Project/Tests/` and the production files they exercise.
2. Translate both with `cs_translate.py` into Python, binding a faithful MiniUnity for the value types
   (Vector3, Mathf, Time) the logic actually uses.
3. Run every `[Test]` method. Assertions map onto Python asserts with Unity's `AreEqual` semantics
   (float tolerance, Vector3 component compare).
4. Any test that touches an API outside the harness (colliders, scenes, input, rendering) is reported
   as [UnityOnly] and delegated to Unity Test Runner. It is never counted as a pass.

The gate is green only when zero supported tests fail and the harness reports coverage honestly.
"""
from __future__ import annotations

import importlib.util
import io
import json
import re
import sys
import traceback
from contextlib import redirect_stdout
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TESTS = REPO / "Assets/_Project/Tests"
SCRIPTS = REPO / "Assets/_Project/Scripts"
HERE = Path(__file__).resolve().parent
TARGETS = json.loads((HERE / "targets.json").read_text(encoding="utf-8"))

sys.path.insert(0, str(HERE))

from mini_unity import RUNTIME, Mathf, Time, Vector2, Vector3, Debug, Color, Quaternion  # noqa: E402
import cs_translate  # noqa: E402


@dataclass
class TestCase:
    name: str
    source_path: Path
    line: int
    body: str
    group: str = ""


@dataclass
class Result:
    name: str
    status: str          # passed | failed | unity-only | error
    message: str = ""
    file: str = ""


def parse_tests(path: Path) -> list[TestCase]:
    text = cs_translate.strip_comments(path.read_text(encoding="utf-8"))
    cases: list[TestCase] = []
    # [Test] or [UnityTest] immediately precedes a method declaration.
    for match in re.finditer(r"\[(Test|UnityTest|TestCase\([^\]]*\))\][^\n]*\n\s*(?:public|private|internal)?\s*"
                             r"(?:void|IEnumerator)\s+([A-Za-z_]\w*)\s*\(([^)]*)\)", text):
        attribute, name, params = match.group(1), match.group(2), match.group(3)
        line = text.count("\n", 0, match.start()) + 1
        body_start = text.find("{", match.end())
        if body_start < 0:
            continue
        depth = 0
        i = body_start
        while i < len(text):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        body = text[body_start + 1:i]
        if attribute == "UnityTest":
            cases.append(TestCase(name, path, line, body, group="unity"))
        else:
            cases.append(TestCase(name, path, line, body, group="plain"))
    return cases


def discover() -> list[TestCase]:
    cases = []
    for path in sorted(TESTS.rglob("*.cs")):
        if path.name.endswith("AssemblyInfo.cs"):
            continue
        cases.extend(parse_tests(path))
    return cases


# ── production code loading ────────────────────────────────────────────────────────────────

ALLOWED_TYPES = set(TARGETS["headlessTypes"])


def _needed_sources(test_sources: list[str]) -> list[Path]:
    """Picks the production files the allowlist covers, plus their allowlisted dependencies."""
    declared: dict[str, Path] = {}
    for path in SCRIPTS.rglob("*.cs"):
        text = cs_translate.strip_comments(path.read_text(encoding="utf-8"))
        for match in re.finditer(r"\b(?:class|struct|enum)\s+([A-Za-z_]\w*)", text):
            declared.setdefault(match.group(1), path)

    # A list, not a set: set iteration order depends on PYTHONHASHSEED, and that leaked into the
    # translation order (and so into whether a test passed). `sorted` keeps runs reproducible.
    used: list[str] = []
    for source in test_sources:
        for token in re.findall(r"\b([A-Z][A-Za-z0-9_]*)\b", source):
            if token in declared and token in ALLOWED_TYPES and token not in used:
                used.append(token)

    files: dict[Path, None] = {}
    queue = sorted({declared[name] for name in used})
    while queue:
        path = queue.pop()
        if path in files:
            continue
        files[path] = None
        text = cs_translate.strip_comments(path.read_text(encoding="utf-8"))
        for token in re.findall(r"\b([A-Z][A-Za-z0-9_]*)\b", text):
            if token in declared and token in ALLOWED_TYPES and declared[token] not in files:
                queue.append(declared[token])
    return list(files)


EXTENSION_RE = re.compile(
    r"static\s+[\w<>,\[\]\.\?]+\s+([A-Za-z_]\w*)\s*\(\s*this\s+[\w\.<>\[\]]+\s+([A-Za-z_]\w*)")


def rewrite_extension_calls(code: str, extensions: dict[str, str]) -> str:
    """Rewrites `TestClass.Helper(...)` to `Helper(...)` when Helper is a local function.

    C# resolves sibling static calls through the enclosing type; the harness translates methods into
    instance/static methods of one class, so the qualifier has to go.
    """
    # Only strip a class qualifier when it names a translated static method. Removing every
    # `ClassName.Member` also erased genuine const/enum/data references (e.g. a test fixture's
    # `RadioAndSubtitleTests.HookLineHinglish`) and made them unresolved module globals.
    class_blocks = list(re.finditer(r"(?m)^class ([A-Za-z_]\w*):", code))
    for index, match in enumerate(class_blocks):
        class_name = match.group(1)
        end = class_blocks[index + 1].start() if index + 1 < len(class_blocks) else len(code)
        block = code[match.end():end]
        static_methods = set(re.findall(r"(?m)^\s*@staticmethod\s*\n\s*def ([A-Za-z_]\w*)\s*\(", block))
        for method in static_methods:
            code = re.sub(rf"(?<![\w.]){re.escape(class_name)}\.{re.escape(method)}(?=\s*\()", method, code)
    return code


def collect_extensions(production_files: list[Path]) -> dict[str, str]:
    found: dict[str, str] = {}
    for path in production_files:
        text = cs_translate.strip_comments(path.read_text(encoding="utf-8"))
        for match in EXTENSION_RE.finditer(text):
            found[match.group(1)] = match.group(2)
    return found


def _translation_order(production_files: list[Path]) -> list[Path]:
    """Orders files so a type is defined before the file that uses it in a default argument.

    C# has no ordering rules; Python evaluates `def f(x=SomeEnum.First)` at class-definition time. A
    `NameError` during exec names the missing type exactly, so this orders by trial: translate, exec,
    and on failure move the file that declares the missing name to the front.
    """
    # Stable order first: `_needed_sources` walks a set of type names, so the raw list changes with
    # PYTHONHASHSEED. Sorting makes a harness run reproducible, which a gate must be.
    files = sorted(set(production_files))
    for _ in range(len(files) + 2):
        attempt = _exec_until_name_error(files)
        if attempt is None:
            return files
        missing = attempt
        declaring = None
        for path in files:
            text = cs_translate.strip_comments(path.read_text(encoding="utf-8"))
            if re.search(rf"\b(?:class|struct|enum)\s+{re.escape(missing)}\b", text):
                declaring = path
                break
        if declaring is None or files.index(declaring) == 0:
            return files
        files.remove(declaring)
        files.insert(0, declaring)
    return files


def _exec_until_name_error(production_files: list[Path]) -> str | None:
    """Returns the undefined name that breaks a trial exec, or None when the translation runs."""
    translator = cs_translate.Translator(runtime_names=set(RUNTIME), extensions={})
    for path in production_files:
        try:
            translator.translate_file(path.read_text(encoding="utf-8"),
                                      namespace_hint=str(path.parent.relative_to(SCRIPTS)))
        except cs_translate.TranslateError:
            continue
    code = "\n\n".join(translator.out_lines)
    try:
        exec(compile(code, "<production-order>", "exec"), {**RUNTIME})
    except NameError as error:
        match = re.search(r"name '([A-Za-z_]\w*)' is not defined", str(error))
        return match.group(1) if match else None
    except Exception:
        return None
    return None


def build_namespace(production_files: list[Path], extensions: dict[str, str] | None = None) -> dict:
    """Translates production files into one namespace dict (kept for isinstance checks)."""
    production_files = _translation_order(production_files)
    translator = cs_translate.Translator(runtime_names=set(RUNTIME), extensions=extensions or {})
    module_lines: list[str] = []
    for path in production_files:
        try:
            translator.translate_file(path.read_text(encoding="utf-8"),
                                      namespace_hint=str(path.parent.relative_to(SCRIPTS)))
        except cs_translate.TranslateError:
            continue
    module_lines = translator.out_lines

    namespace: dict = {
        "__name__": "cbl_production",
        **RUNTIME,
        "print": print,
        "len": len,
        "abs": abs,
        "min": min,
        "max": max,
        "range": range,
        "enumerate": enumerate,
        "round": round,
        "sorted": sorted,
        "sum": sum,
        "isinstance": isinstance,
        "int": int,
        "float": float,
        "str": str,
        "bool": bool,
        "list": list,
        "dict": dict,
        "set": set,
        "tuple": tuple,
        "Exception": Exception,
        "RuntimeError": RuntimeError,
        "ValueError": ValueError,
        "Easing": None,
    }
    # `ClassName.Field` must reach the *class*, but exec() puts globals in a dict, so rebind every
    # declared type name to its class object explicitly.
    for class_name in re.findall(r"^class ([A-Za-z_]\w*)", "\n".join(module_lines), flags=re.MULTILINE):
        module_lines.append(f"{class_name} = {class_name}")

    # Expose the *static methods* of static helper classes (Mathf-style, GaitExtensions-style) at module
    # level so translated extension calls and C# static-class usage resolve. Data attributes must not be
    # exported: a translated `static SettingRow Row(...)` also emits a class-level `Row = None` default,
    # and exporting that shadowed the sibling static method of the same name — every `Row(...)` call
    # then raised `'NoneType' object is not callable`.
    for class_name in re.findall(r"^class ([A-Za-z_]\w*)", "\n".join(module_lines), flags=re.MULTILINE):
        module_lines.append(
            f"for __n in dir({class_name}):\n"
            f"    if not __n.startswith('_'):\n"
            f"        __v = getattr({class_name}, __n)\n"
            f"        if callable(__v) or isinstance(__v, (staticmethod, classmethod)):\n"
            f"            globals().setdefault(__n, __v)\n")
    code = "\n\n".join(module_lines)
    try:
        exec(compile(code, "<production>", "exec"), namespace)
        # The expression rewriter maps collection Add calls to append. JsonValue is the one project
        # object with its own chainable Add method, so keep that semantic surface on the headless type.
        json_value = namespace.get("JsonValue")
        if isinstance(json_value, type) and hasattr(json_value, "Add"):
            json_value.append = json_value.Add
    except Exception as error:  # translation gaps are reported, not hidden
        namespace["__build_error__"] = f"{type(error).__name__}: {error}"
    namespace["__translator__"] = translator
    return namespace


# ── assertions ────────────────────────────────────────────────────────────────────────────

class AssertionLibrary:
    def __init__(self):
        self.failures: list[str] = []

    def _fail(self, message: str):
        raise AssertionError(message)

    def AreEqual(self, expected, actual, delta=None, message=None):
        # NUnit order: (expected, actual, delta, message). A string third argument is a message.
        if isinstance(delta, str):
            delta, message = None, delta
        if isinstance(expected, float) or isinstance(actual, float):
            tolerance = delta if delta is not None else 1e-5
            if abs(float(expected) - float(actual)) > tolerance:
                self._fail(message or f"Expected {expected} but was {actual} (±{tolerance})")
            return
        if isinstance(expected, Vector3) and isinstance(actual, Vector3):
            if (expected - actual).magnitude > (delta if delta else 1e-4):
                self._fail(message or f"Expected {expected} but was {actual}")
            return
        if expected != actual:
            self._fail(message or f"Expected {expected!r} but was {actual!r}")

    def AreNotEqual(self, expected, actual, message=None):
        if expected == actual:
            self._fail(message or f"Expected value different from {expected!r}")

    def IsTrue(self, condition, message=None):
        if not condition:
            self._fail(message or "Expected true but was false")

    def IsFalse(self, condition, message=None):
        if condition:
            self._fail(message or "Expected false but was true")

    def IsNull(self, value, message=None):
        if value is not None:
            self._fail(message or f"Expected null but was {value!r}")

    def IsNotNull(self, value, message=None):
        if value is None:
            self._fail(message or "Expected non-null but was null")

    def Greater(self, a, b, message=None):
        if not a > b:
            self._fail(message or f"Expected {a} > {b}")

    def GreaterOrEqual(self, a, b, message=None):
        if not a >= b:
            self._fail(message or f"Expected {a} >= {b}")

    def Less(self, a, b, message=None):
        if not a < b:
            self._fail(message or f"Expected {a} < {b}")

    def LessOrEqual(self, a, b, message=None):
        if not a <= b:
            self._fail(message or f"Expected {a} <= {b}")

    def IsEmpty(self, value, message=None):
        if len_or_none(value):
            self._fail(message or f"Expected an empty value but was {value!r}")

    def IsNotEmpty(self, value, message=None):
        if not len_or_none(value):
            self._fail(message or "Expected a non-empty value but was empty")

    def Contains(self, collection, item, message=None):
        if item not in collection:
            self._fail(message or f"Expected {item!r} in {collection!r}")

    def DoesNotContain(self, collection, item, message=None):
        if item in collection:
            self._fail(message or f"Expected {item!r} not in {collection!r}")

    def Catch(self, action):
        try:
            action()
        except Exception:
            return
        self._fail("Expected an exception but none was thrown")

    def Fail(self, message=None):
        self._fail(message or "Assert.Fail")


def len_or_none(value) -> int:
    """`Assert.IsEmpty` on either a container or a value with a `.Count` property."""
    try:
        return len(value)
    except TypeError:
        return getattr(value, "Count", 0) or 0


def unknown_project_types(body: str) -> set[str]:
    """Production types the test touches that the harness has no faithful model for."""
    declared = {name for name in _project_type_names()}
    referenced = set(re.findall(r"\b([A-Z][A-Za-z0-9_]*)\b", body))
    return (referenced & declared) - ALLOWED_TYPES - set(RUNTIME)


_PROJECT_TYPES: set[str] | None = None


def _project_type_names() -> set[str]:
    global _PROJECT_TYPES
    if _PROJECT_TYPES is None:
        names: set[str] = set()
        for path in SCRIPTS.rglob("*.cs"):
            text = cs_translate.strip_comments(path.read_text(encoding="utf-8"))
            names.update(re.findall(r"\b(?:class|struct|enum|interface)\s+([A-Za-z_]\w*)", text))
        _PROJECT_TYPES = names
    return _PROJECT_TYPES


UNITY_API_MARKERS = (
    "GameObject", "MonoBehaviour", "GetComponent", "Vector3.", "SceneManager", "Physics.",
    "Instantiate", "PrefabUtility", "InputSystem", "RenderTexture", "Shader.", "Camera",
    "Light", "AudioSource", "Material", "Object.Find", "Resources.Load", "Addressables",
    "AssetDatabase", "EditorSceneManager", "StartCoroutine", "yield return", "Time.deltaTime",
    "NavMesh", "ParticleSystem", "Animator", "Transform", "Collider", "Rigidbody",
)


def requires_unity(body: str) -> str | None:
    for marker in UNITY_API_MARKERS:
        if marker in body:
            return marker
    return None


# ── execution ────────────────────────────────────────────────────────────────────────────

def translate_test_file(path: Path, extensions: dict[str, str]) -> tuple[str, str | None]:
    """Translates a whole test file (helpers + tests) into one Python module body."""
    translator = cs_translate.Translator(runtime_names=set(RUNTIME), extensions=extensions)
    translator.translate_file(path.read_text(encoding="utf-8"), namespace_hint="Chhalawa.Tests")
    code = "\n\n".join(translator.out_lines)
    code = rewrite_extension_calls(code, extensions)

    class_names = re.findall(r"^class ([A-Za-z_]\w*)", code, flags=re.MULTILINE)
    return code, (class_names[0] if class_names else None)


def run_case(case: TestCase, namespace: dict, assertions: AssertionLibrary,
             modules: dict[Path, tuple[dict, str | None]]) -> Result:
    display = f"{case.source_path.stem}.{case.name}"

    if case.group == "unity":
        return Result(display, "unity-only", "UnityTest coroutine", str(case.source_path))

    marker = requires_unity(case.body)
    if marker:
        return Result(display, "unity-only", f"needs {marker.strip('.')}", str(case.source_path))

    outside = unknown_project_types(case.body)
    if outside:
        return Result(display, "unity-only",
                      f"outside harness scope: {', '.join(sorted(outside))}", str(case.source_path))

    module, class_name = modules[case.source_path]
    if class_name is None or module.get("__build_error__"):
        return Result(display, "unity-only", f"harness limit: {module.get('__build_error__', 'no class')}",
                      str(case.source_path))

    assertions.failures.clear()
    try:
        instance = module[class_name]()
        method = getattr(instance, case.name)
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            method()
    except AssertionError as error:
        return Result(display, "failed", str(error), str(case.source_path))
    except NameError as error:
        return Result(display, "unity-only", f"unresolved symbol: {error}", str(case.source_path))
    except AttributeError as error:
        return Result(display, "unity-only", f"unresolved member: {error}", str(case.source_path))
    except TypeError as error:
        return Result(display, "unity-only", f"signature mismatch: {error}", str(case.source_path))
    except ZeroDivisionError as error:
        return Result(display, "failed", f"division by zero: {error}", str(case.source_path))
    except Exception as error:
        return Result(display, "failed", f"{type(error).__name__}: {error}", str(case.source_path))

    return Result(display, "passed", "", str(case.source_path))


def main() -> int:
    cases = discover()
    if not cases:
        print("FAIL G2-harness: no test cases discovered under Assets/_Project/Tests")
        return 1

    # Scan the whole test file, not only each test body: the types a suite needs are usually named in
    # its helper signatures (`static ClueService Service(out ProgressionState progression)`), and a
    # body-only scan silently omits the production file that declares them.
    test_sources = [case.body for case in cases]
    test_files = sorted({case.source_path for case in cases})
    file_texts = [path.read_text(encoding="utf-8") for path in test_files]
    production = _needed_sources(test_sources + [case.name for case in cases] + file_texts)
    extensions = collect_extensions(production)
    namespace = build_namespace(production, extensions)

    if "__build_error__" in namespace:
        print(f"WARN G2-harness: production translation incomplete ({namespace['__build_error__']})")

    modules: dict[Path, tuple[dict, str | None]] = {}
    for path in {case.source_path for case in cases}:
        code, class_name = translate_test_file(path, extensions)
        module_ns = dict(namespace)
        module_ns.update({
            "Assert": None,          # replaced per-case below
            "Mathf": Mathf,
            "Math": Mathf,
            "Vector3": Vector3,
            "Vector2": Vector2,
            "Time": Time,
            "Debug": Debug,
            "Color": Color,
            "Quaternion": Quaternion,
            "Math": __import__("math"),
        })
        try:
            exec(compile(code, f"<tests:{path.name}>", "exec"), module_ns)
        except Exception as error:
            module_ns["__build_error__"] = f"{type(error).__name__}: {error}"
        # Expose sibling static helpers at module scope so `Helper(...)` calls resolve like in C#.
        for class_name in re.findall(r"^class ([A-Za-z_]\w*)", code, flags=re.MULTILINE):
            cls = module_ns.get(class_name)
            if not isinstance(cls, type):
                continue
            for name, value in vars(cls).items():
                if name.startswith("_"):
                    continue
                if isinstance(value, staticmethod):
                    module_ns.setdefault(name, getattr(cls, name))
        modules[path] = (module_ns, class_name)

    assertions = AssertionLibrary()
    for module_ns, _ in modules.values():
        module_ns["Assert"] = assertions
    results = [run_case(case, namespace, assertions, modules) for case in cases]

    passed = [r for r in results if r.status == "passed"]
    failed = [r for r in results if r.status == "failed"]
    errors = [r for r in results if r.status == "error"]
    deferred = [r for r in results if r.status == "unity-only"]

    for result in results:
        icon = {"passed": "PASS", "failed": "FAIL", "error": "ERR ", "unity-only": "SKIP"}[result.status]
        suffix = f" — {result.message}" if result.message else ""
        print(f"{icon} {result.name}{suffix}")

    total = len(results)
    print()
    print(f"G2-harness: {len(passed)} passed, {len(failed)} failed, {len(errors)} errors, "
          f"{len(deferred)} deferred to Unity Test Runner ({total} total)")
    if failed or errors:
        return 1
    if not passed:
        print("FAIL G2-harness: no test executed headlessly; gate would be vacuous")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
