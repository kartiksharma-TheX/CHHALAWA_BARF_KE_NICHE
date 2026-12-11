#!/usr/bin/env python3
"""G1 — static compilation sanity for C# sources.

Unity itself is the only real compiler, so this gate does what it can deterministically:

  1. syntax errors (tree-sitter, all ERROR/MISSING nodes)
  2. unbalanced preprocessor conditionals (#if without #endif, stray #endif)
  3. duplicate type declarations inside one assembly/namespace
  4. references to `UnityEngine.*` members that are not in the curated API list
     (catches typos like `light.shadowSoftness`, which Unity would reject)
  5. un-guarded `UnityEditor` usage outside the editor assembly
  6. deterministic namespace/assembly ownership

Exit code is 1 when any check fails.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from gatelib import (
    EDITOR_ALLOWED_ASSEMBLIES,
    SCRIPTS,
    Report,
    iter_files,
    read_text,
    rel,
)
from gatelib import csharp

API_PATH = Path(__file__).resolve().parent / "unity_api.json"
GENERATED_API_PATH = Path(__file__).resolve().parent / "unity_api_generated.json"

_TYPE_RE = re.compile(r"\b(?:public|internal|private|protected|sealed|static|abstract|partial|\s)*"
                      r"(class|struct|interface|enum|record)\s+([A-Za-z_]\w*)")
_UNITY_MEMBER_RE = re.compile(r"\b(?:UnityEngine\.)?([A-Z][A-Za-z0-9_]*)\.([a-z][A-Za-z0-9_]*)")
_USING_UNITY_RE = re.compile(r"^using\s+UnityEngine(?:\.\w+)*\s*;", re.MULTILINE)


def load_api() -> dict:
    """Curated surface, widened by the real Unity reference extraction when it is available."""
    api = json.loads(API_PATH.read_text(encoding="utf-8"))
    if not GENERATED_API_PATH.exists():
        api["_source"] = "curated list only"
        api["_generatedTypeNames"] = []
        return api

    generated = json.loads(GENERATED_API_PATH.read_text(encoding="utf-8"))
    # Index generated types by short name so `Light.shadows` resolves regardless of namespace.
    by_short: dict[str, set[str]] = {}
    for qualified, members in generated["types"].items():
        short = qualified.rsplit(".", 1)[-1]
        by_short.setdefault(short, set()).update(members)
    for qualified, members in generated.get("enums", {}).items():
        short = qualified.rsplit(".", 1)[-1]
        by_short.setdefault(short, set()).update(members)

    for name, members in by_short.items():
        api["types"].setdefault(name, [])
        api["types"][name] = sorted(set(api["types"][name]) | members)

    api["_source"] = generated["source"]
    api["_generatedTypeNames"] = [qualified.rsplit(".", 1)[-1]
                                  for qualified in list(generated["types"]) + list(generated.get("enums", {}))]
    return api


def asmdef_root(path: Path) -> Path:
    for parent in path.parents:
        if any(parent.glob("*.asmdef")):
            return parent
    return SCRIPTS


def to_assembly_name(root: Path) -> str:
    for candidate in root.glob("*.asmdef"):
        try:
            return json.loads(candidate.read_text(encoding="utf-8")).get("name", root.name)
        except json.JSONDecodeError:
            return root.name
    return root.name


def check_syntax(report: Report) -> int:
    files = list(iter_files(SCRIPTS, [".cs"]))
    problems = 0
    for path in files:
        for problem in csharp.syntax_problems(path):
            problems += 1
            report.failed("syntax", problem.message, file=rel(path), line=problem.line)
    if problems == 0:
        report.passed("syntax", f"Tree-sitter parse clean across {len(files)} C# files.")
    return problems


def check_preprocessor(report: Report) -> None:
    for path in iter_files(SCRIPTS, [".cs"]):
        text = read_text(path)
        depth = 0
        for number, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if stripped.startswith("#if"):
                depth += 1
            elif stripped.startswith("#endif"):
                depth -= 1
                if depth < 0:
                    report.failed("preprocessor", "Stray #endif.", file=rel(path), line=number)
                    depth = 0
        if depth != 0:
            report.failed("preprocessor", f"{depth} unterminated #if block(s).", file=rel(path))
    if report.ok:
        report.passed("preprocessor", "All preprocessor conditionals balanced.")


def check_duplicates(report: Report) -> None:
    declarations: dict[tuple[str, str], list[tuple[str, int]]] = defaultdict(list)

    for path in iter_files(SCRIPTS, [".cs"]):
        assembly = to_assembly_name(asmdef_root(path))
        text = read_text(path)
        namespaces = list(csharp.namespaces(text)) or [("", 1)]
        namespace = namespaces[0][0]
        # Strip comments so commented-out declarations are ignored.
        stripped = re.sub(r"//.*", "", text)
        stripped = re.sub(r"/\*.*?\*/", "", stripped, flags=re.DOTALL)
        for match in _TYPE_RE.finditer(stripped):
            line = stripped.count("\n", 0, match.start()) + 1
            declarations[(assembly, match.group(2))].append((rel(path), line))

    duplicates = 0
    for (assembly, name), locations in declarations.items():
        if len(locations) <= 1:
            continue
        files = {loc[0] for loc in locations}
        if len(files) == 1:
            continue  # partial classes legitimately repeat; same-file repeats are the compiler's problem
        duplicates += 1
        report.failed("duplicates",
                      f"Type '{name}' is declared {len(locations)} times in assembly '{assembly}': "
                      + ", ".join(f"{f}:{l}" for f, l in locations))

    if duplicates == 0:
        report.passed("duplicates", f"No duplicate type declarations across {len(declarations)} declared types.")


def check_unity_api(report: Report) -> None:
    api = load_api()
    types: dict[str, set[str]] = {name: set(members) for name, members in api["types"].items()}
    known_type_names = {name.split(".")[-1] for name in types}
    # Only names that genuinely came from UnityEngine/UnityEditor may fail this check; a project
    # class called `Settings` must never be judged against Unity's `Settings` members.
    generated_types = {name.rsplit(".", 1)[-1] for name in api.get("_generatedTypeNames", [])} or known_type_names

    # Only analyse files that import UnityEngine, so pure C# (Core serialisation etc.) stays unchecked.
    unknown: list[tuple[str, int, str]] = []
    checked = 0

    for path in iter_files(SCRIPTS, [".cs"]):
        text = read_text(path)
        if not _USING_UNITY_RE.search(text):
            continue
        checked += 1

        stripped = re.sub(r"//.*", "", text)
        stripped = re.sub(r"/\*.*?\*/", "", stripped, flags=re.DOTALL)
        # Drop string literals so comments/labels don't produce false positives.
        stripped = re.sub(r'"(?:[^"\\]|\\.)*"', '""', stripped)

        for match in _UNITY_MEMBER_RE.finditer(stripped):
            type_name, member = match.group(1), match.group(2)
            if type_name not in known_type_names:
                continue
            # Merge member lists across every qualified declaration of this short name.
            allowed: set[str] = set()
            for qualified, members in types.items():
                if qualified.split(".")[-1] == type_name:
                    allowed |= members
            if member in allowed:
                continue
            if member.startswith("k") and member[1:2].isupper():
                continue  # private convention, not a Unity member
            # `args.Settings.Value` is a property chain, not a type reference: when the "type" name is
            # itself being accessed off something else, the member belongs to that object's type.
            prefix = stripped[: match.start()].rstrip()
            if prefix.endswith(".") or prefix.endswith("->"):
                continue
            if type_name not in generated_types:
                continue  # project type that happens to share a Unity short name
            line = stripped.count("\n", 0, match.start()) + 1
            unknown.append((rel(path), line, f"{type_name}.{member}"))

    for file, line, symbol in unknown:
        report.failed("unity-api", f"Unknown UnityEngine member '{symbol}'.", file=file, line=line)

    if not unknown:
        report.passed("unity-api",
                      f"All UnityEngine member accesses resolve against the Unity reference surface "
                      f"({checked} Unity-dependent files, {len(types)} known types, source: "
                      f"{api.get('_source', 'curated')}).")


def check_editor_leaks(report: Report) -> None:
    leaks = 0
    for path in iter_files(SCRIPTS, [".cs"]):
        assembly = to_assembly_name(asmdef_root(path))
        if assembly in EDITOR_ALLOWED_ASSEMBLIES:
            continue
        text = read_text(path)
        if "UnityEditor" not in text:
            continue
        ranges = csharp.preprocessor_guard_lines(text, "UNITY_EDITOR")
        for number, line in enumerate(text.splitlines(), start=1):
            if "UnityEditor" not in line:
                continue
            if not csharp.line_in_ranges(number, ranges):
                leaks += 1
                report.failed("editor-leak",
                              "UnityEditor referenced outside a #if UNITY_EDITOR block in a runtime assembly.",
                              file=rel(path), line=number)
    if leaks == 0:
        report.passed("editor-leak", "No unguarded UnityEditor references in runtime assemblies.")


def check_todo_markers(report: Report) -> None:
    """Release-blocking markers. Tolerated only as authored design notes in comments with NOT-YET."""
    blocked = 0
    for path in iter_files(SCRIPTS, [".cs"]):
        text = read_text(path)
        for number, line in enumerate(text.splitlines(), start=1):
            lowered = line.lower()
            if "todo" in lowered and "not-yet" not in lowered:
                blocked += 1
                report.warn("markers", "TODO marker found in shipped code.", file=rel(path), line=number)
            if "not implemented" in lowered or "notimplementedexception" in lowered:
                blocked += 1
                report.failed("markers", "NotImplemented placeholder in shipped code.", file=rel(path), line=number)
    if blocked == 0:
        report.passed("markers", "No placeholder implementations in gameplay code.")


UGUI_API_PATH = Path(__file__).resolve().parent / "unity_ugui_api.json"

# `Type name;`, `Type name = ...;`, `Type[] name;` - a field declaration gives us the declared type.
_FIELD_RE = re.compile(
    # Optional attributes first: `[SerializeField] Button applyButton;` is the normal Unity form, and a
    # pattern anchored on the modifiers alone silently misses every field declared that way.
    r"^\s*(?:\[[^\]\n]*\]\s*)*"
    r"(?:(?:public|private|protected|internal|static|readonly|volatile|const)\s+)*"
    r"([A-Za-z_][\w.]*(?:<[\w.,\s<>\[\]]+>)?)(?:\[\])?\s+([A-Za-z_]\w*)\s*(?:=|;|\))",
    re.MULTILINE)


def _strip_code(text: str) -> str:
    """Comment- and literal-free source, with line structure preserved for line numbers."""
    def blank(match):
        return re.sub(r"[^\n]", " ", match.group(0))
    text = re.sub(r'"(?:[^"\\\n]|\\.)*"', blank, text)
    text = re.sub(r"//[^\n]*", blank, text)
    text = re.sub(r"/\*.*?\*/", blank, text, flags=re.DOTALL)
    return text


def _has_member(allowed: dict[str, set[str]], bases: dict[str, str],
                type_name: str, member: str) -> bool:
    """True when `member` is declared on `type_name` or any modelled base of it."""
    seen = set()
    current = type_name
    while current and current not in seen:
        seen.add(current)
        if member in allowed.get(current, ()):
            return True
        current = bases.get(current)
    return False


def check_ugui_members(report: Report) -> None:
    """Verifies `field.Member` on uGUI/TMP types against a curated surface.

    UnityCsReference covers the engine assemblies only, so every UnityEngine.UI member is invisible to
    the generated API check: a typo like `button.onClick.AddListenerBogus(...)` would sail through and
    only surface as a compile error in the editor. This check resolves each view field's declared type
    (including inherited fields) and then verifies the member against the curated table.
    """
    if not UGUI_API_PATH.exists():
        report.warn("ugui-members", "No uGUI member surface; UnityEngine.UI members are unchecked.")
        return

    surface = json.loads(UGUI_API_PATH.read_text(encoding="utf-8"))
    ugui = surface["types"]
    returns = surface.get("memberReturns", {})
    short_to_qualified: dict[str, str] = {}
    for qualified in ugui:
        short_to_qualified[qualified.rsplit(".", 1)[-1]] = qualified
    allowed = {qualified: set(members) for qualified, members in ugui.items()}
    bases = surface.get("bases", {})

    problems = 0
    checked = 0
    typed_fields = 0
    for path in iter_files(SCRIPTS, [".cs"]):
        raw = read_text(path)
        if "UnityEngine.UI" not in raw and "TMPro" not in raw and "Canvas" not in raw:
            continue
        code = _strip_code(raw)

        # Symbol -> declared type, for uGUI types. Fields and locals are both tracked: view code
        # almost always works through a local (`var button = rect.AddComponent<Button>()`), and
        # checking only fields would miss the commonest place a typo lands.
        # A name may be declared more than once in different scopes (`layout` is a VerticalLayoutGroup
        # in one method and a LayoutElement in another), so keep every declaration with its position
        # and resolve a use against the nearest declaration before it.
        declarations: list[tuple[int, str, str]] = []
        for match in _FIELD_RE.finditer(code):
            type_name = match.group(1).split(".")[-1]
            resolved = short_to_qualified.get(type_name)
            if resolved:
                declarations.append((match.start(2), match.group(2), resolved))

        # `var x = ...AddComponent<Button>()` / `var x = GetComponent<Text>()` / `Button x = ...`
        for match in re.finditer(
                r"\b(?:var|[A-Za-z_][\w.]*)\s+([A-Za-z_]\w*)\s*=\s*"
                r"(?:[^;\n]*?)(?:AddComponent|GetComponent|GetComponentInChildren)<([A-Za-z_][\w.]*)>",
                code):
            resolved = short_to_qualified.get(match.group(2).split(".")[-1])
            if resolved:
                declarations.append((match.start(1), match.group(1), resolved))

        # `Button applyButton = ...` (explicitly typed local)
        for match in re.finditer(r"\b([A-Z][\w.]*)\s+([a-z][A-Za-z_]\w*)\s*=\s*new\b", code):
            resolved = short_to_qualified.get(match.group(1).split(".")[-1])
            if resolved:
                declarations.append((match.start(2), match.group(2), resolved))

        fields = {name: qualified for _, name, qualified in declarations}
        if not fields:
            continue
        typed_fields += len(fields)

        def visible_type(name: str, position: int) -> str | None:
            best = None
            for start, declared_name, declared_type in declarations:
                if declared_name == name and start < position:
                    if best is None or start > best[0]:
                        best = (start, declared_type)
            return best[1] if best else None

        for field_name, qualified in fields.items():
            # Walk the whole chain: `button.onClick.AddListener(...)` is judged on both links, because
            # the classic mistake (a misspelt event method) sits one link past the field, not on it.
            pattern = re.compile(rf"\b{re.escape(field_name)}((?:\.[A-Za-z_]\w*)+)")
            for chain in pattern.finditer(code):
                prefix = code[: chain.start()].rstrip()
                if prefix.endswith("."):
                    continue  # a property chain off something else, not this field
                current = visible_type(field_name, chain.start()) or qualified
                cursor = chain.start()
                for member in chain.group(1).strip(".").split("."):
                    if not _has_member(allowed, bases, current, member):
                        checked += 1
                        problems += 1
                        line = code.count("\n", 0, cursor) + 1
                        report.failed(
                            "ugui-members",
                            f"'{member}' does not belong to {current.split('.')[-1]} "
                            f"(via {field_name}).",
                            file=rel(path), line=line)
                        break
                    checked += 1
                    cursor += 1 + len(member)
                    current = returns.get(f"{current}.{member}")
                    if current is None:
                        break  # the rest of the chain is unmodelled; stop rather than guess

    if problems == 0:
        report.passed("ugui-members",
                      f"uGUI/TMP member chains resolve ({typed_fields} typed view field(s), "
                      f"{checked} member link(s) checked).")


def main() -> Report:
    report = Report("G1-static")
    check_syntax(report)
    check_preprocessor(report)
    check_duplicates(report)
    check_unity_api(report)
    check_ugui_members(report)
    check_editor_leaks(report)
    check_todo_markers(report)
    report.metrics["sourceFiles"] = len(list(iter_files(SCRIPTS, [".cs"])))
    return report


if __name__ == "__main__":
    import sys

    from gatelib.cli import run_gate

    sys.exit(run_gate("G1-static", main))
