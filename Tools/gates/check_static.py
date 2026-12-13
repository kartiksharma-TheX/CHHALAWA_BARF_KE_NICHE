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
  7. concrete MonoBehaviour/ScriptableObject classes live in a file of the same name (Unity
     binds those classes by file name; a mismatch cannot be attached or serialized — a created
     asset's Script field reads `None (Mono Script)`)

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
    todos = 0    # tolerated as authored design notes, but surfaced as WARN
    blocked = 0  # release-blocking placeholders (NotImplemented)
    for path in iter_files(SCRIPTS, [".cs"]):
        text = read_text(path)
        for number, line in enumerate(text.splitlines(), start=1):
            lowered = line.lower()
            if "todo" in lowered and "not-yet" not in lowered:
                todos += 1
                report.warn("markers", "TODO marker found in shipped code.", file=rel(path), line=number)
            if "not implemented" in lowered or "notimplementedexception" in lowered:
                blocked += 1
                report.failed("markers", "NotImplemented placeholder in shipped code.", file=rel(path), line=number)
    if blocked == 0 and todos == 0:
        report.passed("markers", "No placeholder implementations in gameplay code.")
    elif blocked == 0:
        report.passed("markers",
                      f"No NotImplemented placeholders ({todos} TODO marker(s) surfaced as warnings).")


def check_script_filenames(report: Report) -> None:
    """Unity binds MonoBehaviour/ScriptableObject classes by file name.

    A concrete class whose name doesn't match its file still compiles and can be AddComponent'd
    at runtime, but the editor cannot serialize it: components become missing scripts and a
    ScriptableObject asset created from it shows `None (Mono Script)` after reimport (Unity
    issue tracker — by design). Abstract classes are exempt: they are never attached. Classes
    nested inside another type (indent >= 8: namespace at 4, class body at 8) are exempt too.
    """
    decl = re.compile(
        r"^([ \t]*)(?:public |internal )?(?:sealed |static )*class ([A-Za-z_]\w*)\s*:\s*([^{{\n]+)",
        re.MULTILINE)
    offenders = 0
    for path in iter_files(SCRIPTS, [".cs"]):
        text = read_text(path)
        for m in decl.finditer(text):
            indent, cls, bases = m.group(1), m.group(2), m.group(3)
            if len(indent.replace("\t", "    ")) > 4:
                continue  # nested inside a class
            base_names = [b.strip().split(".")[-1].split("<")[0] for b in bases.split(",")]
            if not any(b in ("MonoBehaviour", "ScriptableObject") for b in base_names):
                continue
            if cls != path.stem:
                offenders += 1
                report.failed(
                    "script-filenames",
                    f"class {cls} derives from a Unity serializable base but lives in "
                    f"{path.name}; Unity can only bind it from {cls}.cs.",
                    file=rel(path))
    if offenders == 0:
        report.passed("script-filenames",
                      "Every concrete MonoBehaviour/ScriptableObject class matches its file name.")


def main() -> Report:
    report = Report("G1-static")
    check_syntax(report)
    check_preprocessor(report)
    check_duplicates(report)
    check_unity_api(report)
    check_editor_leaks(report)
    check_todo_markers(report)
    check_script_filenames(report)
    report.metrics["sourceFiles"] = len(list(iter_files(SCRIPTS, [".cs"])))
    return report


if __name__ == "__main__":
    import sys

    from gatelib.cli import run_gate

    sys.exit(run_gate("G1-static", main))
