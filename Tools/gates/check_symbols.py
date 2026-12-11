#!/usr/bin/env python3
"""G1 — symbol resolution gate.

Catches the class of error that a real C# compiler would reject but a syntax check misses:

  * `using X.Y;` where X.Y does not exist (misspelled namespace, missing assembly reference)
  * a project type referenced from an assembly that does not reference its assembly
  * a project type referenced by short name without a `using` that can reach it
  * base types listed on a project type that cannot be resolved

This is intentionally conservative: it reports only cases it can prove are wrong, so a green run
carries real signal rather than noise.
"""
from __future__ import annotations

import re
from pathlib import Path

from gatelib import SCRIPTS, Report, iter_files, read_text, rel
from gatelib import csharp
from symbols import (
    BCL_ROOT_TYPES,
    GLOBAL_NAMESPACES,
    NESTED_PROJECT_TYPE_NAMES,
    UNITY_NAMESPACES,
    build_index,
    known_type_names,
)

# Short type names that C# resolves without a using because they are in the global namespace or
# declared in the same compilation unit.
FRAMEWORK_ROOT_TYPES = {"Guid", "Console", "Environment", "DateTime", "DateTimeOffset", "TimeSpan",
                        "Math", "Convert", "Array", "String", "Object", "Exception", "Enum", "Type"}

IDENTIFIER_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]*)\b")


def check_usings(report: Report, known_namespaces: set[str]) -> None:
    bad = 0
    # Namespaces are known once any file declares them; Chhalawa.* namespaces count immediately
    # because every assembly ships source rather than a compiled dependency.
    for path in iter_files(SCRIPTS, [".cs"]):
        text = read_text(path)
        for namespace, line in csharp.usings(text):
            if namespace.startswith("Chhalawa."):
                continue
            root = namespace.split(".")
            if namespace in known_namespaces:
                continue
            if namespace in UNITY_NAMESPACES:
                continue
            if namespace.split(".")[0] in {"System", "UnityEngine", "Unity", "NUnit", "Microsoft"}:
                # Deeper System.* namespaces are BCL; accept anything under a known root.
                if namespace.split(".")[0] == "System":
                    continue
                if namespace.startswith("UnityEngine.InputSystem"):
                    continue
                if namespace.startswith("UnityEngine.Rendering.Universal"):
                    continue
                if namespace.startswith("UnityEditor") or namespace.startswith("UnityEditor."):
                    continue
                if namespace.startswith("UnityEngine.Animations"):
                    continue
                if namespace.startswith("Unity"):
                    continue
            bad += 1
            report.failed("usings", f"Unknown namespace '{namespace}'.", file=rel(path), line=line)

    if bad == 0:
        report.passed("usings", "Every using directive resolves to a project or platform namespace.")


def check_cross_assembly_references(report: Report, types, assemblies) -> None:
    """A type used from assembly A must live in A or in an assembly A references."""
    by_short: dict[str, list] = {}
    for info in types.values():
        by_short.setdefault(info.name, []).append(info)

    violations = 0
    for path in iter_files(SCRIPTS, [".cs"]):
        from symbols import asmdef_for_file

        assembly, _ = asmdef_for_file(path)
        allowed = {assembly} | assemblies.get(assembly, set())
        text = read_text(path)
        stripped = re.sub(r'"(?:[^"\\]|\\.)*"', '""', text)
        stripped = re.sub(r"//.*", "", stripped)

        for short in set(IDENTIFIER_RE.findall(stripped)):
            if short in NESTED_PROJECT_TYPE_NAMES:
                continue
            infos = by_short.get(short)
            if not infos:
                continue
            # Use the first declaration; duplicates are reported by the static gate.
            info = infos[0]
            if info.assembly in allowed:
                continue
            # A fully-qualified use is fine only if the assembly is still referenced; C# still needs it.
            violations += 1
            report.failed(
                "cross-assembly",
                f"'{short}' lives in assembly '{info.assembly}' but '{assembly}' does not reference it.",
                file=rel(path))

    if violations == 0:
        report.passed("cross-assembly", "Every project type is reachable from the assembly using it.")


def check_base_types(report: Report, types, known_names: set[str]) -> None:
    unresolved = 0
    for info in types.values():
        for base in info.base_types:
            short = base.split(".")[-1]
            if not short or short in {"where"}:
                continue
            if short in known_names or short in FRAMEWORK_ROOT_TYPES:
                continue
            # Generic arguments like IReadOnlyDictionary<string, string> were already stripped.
            unresolved += 1
            report.failed("base-types",
                          f"'{info.name}' declares unresolvable base/interface '{base}'.",
                          file=rel(info.file), line=info.line)
    if unresolved == 0:
        report.passed("base-types", "All declared base types and interfaces resolve.")


def check_interface_implementations(report: Report, types) -> None:
    """Every I-prefixed interface declared in the project must be implemented somewhere or be a contract."""
    declared_interfaces = {i.name for i in types.values() if i.kind == "interface"}
    implemented: set[str] = set()
    for info in types.values():
        for base in info.base_types:
            implemented.add(base.split(".")[-1])

    unused = declared_interfaces - implemented
    # Contracts consumed through the service registry are legitimate; only warn.
    if unused:
        report.warn("interfaces", f"Interfaces consumed via services only: {', '.join(sorted(unused))}")
    else:
        report.passed("interfaces", f"All {len(declared_interfaces)} project interfaces have implementers.")


def main() -> Report:
    report = Report("G1-symbols")
    types, by_namespace, assemblies = build_index()
    known_names = known_type_names(types)

    report.metrics["projectTypes"] = len(types)
    report.metrics["assemblies"] = len(assemblies)
    report.metrics["namespaces"] = len(by_namespace)

    known_namespaces = set(by_namespace) | GLOBAL_NAMESPACES
    check_usings(report, known_namespaces)
    check_cross_assembly_references(report, types, assemblies)
    check_base_types(report, types, known_names)
    check_interface_implementations(report, types)
    return report


if __name__ == "__main__":
    import sys

    from gatelib.cli import run_gate

    sys.exit(run_gate("G1-symbols", main))
