#!/usr/bin/env python3
"""G1 — architecture & assembly graph validation.

Checks:
  * every scripts folder maps to a declared .asmdef whose name matches the folder contract
  * assembly dependency graph is acyclic and respects the documented layering
  * no runtime assembly references an editor-only namespace outside `#if UNITY_EDITOR`
  * every referenced assembly is either a project assembly, a known Unity package assembly, or a manifest package
  * editor-only code outside Chhalawa.EditorTools is guarded (no leak of UnityEditor)
"""
from __future__ import annotations

import re
from pathlib import Path

from gatelib import (
    ALL_ASSEMBLIES,
    EDITOR_ALLOWED_ASSEMBLIES,
    KNOWN_UNITY_ASSEMBLIES,
    RUNTIME_ASSEMBLY_ORDER,
    SCRIPTS,
    PACKAGES,
    Report,
    iter_files,
    load_json,
    read_text,
    rel,
)
from gatelib import csharp

# Directories under Assets/_Project/Scripts and the assembly they must belong to.
FOLDER_CONTRACT = {
    "Core": "Chhalawa.Core",
    "Save": "Chhalawa.Save",
    "Platform": "Chhalawa.Platform",
    "Audio": "Chhalawa.Audio",
    "Interaction": "Chhalawa.Interaction",
    "Player": "Chhalawa.Player",
    "World": "Chhalawa.World",
    "AI": "Chhalawa.AI",
    "Narrative": "Chhalawa.Narrative",
    "UI": "Chhalawa.UI",
    "EditorTools": "Chhalawa.EditorTools",
}

LAYER_RULES = {
    "Chhalawa.Core": set(),
    "Chhalawa.Save": {"Chhalawa.Core"},
    "Chhalawa.Platform": {"Chhalawa.Core", "Chhalawa.Save"},
    "Chhalawa.Audio": {"Chhalawa.Core"},
    "Chhalawa.Interaction": {"Chhalawa.Core", "Chhalawa.Audio", "Chhalawa.Save"},
    "Chhalawa.Player": {"Chhalawa.Core", "Chhalawa.Audio", "Chhalawa.Interaction", "Chhalawa.Save"},
    "Chhalawa.World": {"Chhalawa.Core", "Chhalawa.Audio", "Chhalawa.Interaction", "Chhalawa.Save",
                       "Chhalawa.Player"},
    "Chhalawa.AI": {"Chhalawa.Core", "Chhalawa.Audio", "Chhalawa.Save", "Chhalawa.World",
                    "Chhalawa.Player", "Chhalawa.Narrative"},
    "Chhalawa.Narrative": {"Chhalawa.Core", "Chhalawa.Audio", "Chhalawa.Save", "Chhalawa.Interaction",
                           "Chhalawa.World"},
    "Chhalawa.UI": {
        "Chhalawa.Core",
        "Chhalawa.Audio",
        "Chhalawa.Interaction",
        "Chhalawa.Narrative",
        "Chhalawa.Player",
        "Chhalawa.Save",
    },
    "Chhalawa.EditorTools": set(RUNTIME_ASSEMBLY_ORDER),
}

EDITOR_NAMESPACES = ("UnityEditor", "UnityEditorInternal", "UnityEditor.SceneManagement", "UnityEditor.AddressableAssets")

# Namespaces each assembly is expected to use for its own code (rootNamespace hygiene).
EXPECTED_NAMESPACE_PREFIX = {
    "Chhalawa.Core": "Chhalawa.Core",
    "Chhalawa.Save": "Chhalawa.Save",
    "Chhalawa.Platform": "Chhalawa.Platform",
    "Chhalawa.Audio": "Chhalawa.Audio",
    "Chhalawa.Interaction": "Chhalawa.Interaction",
    "Chhalawa.Player": "Chhalawa.Player",
    "Chhalawa.World": "Chhalawa.World",
    "Chhalawa.AI": "Chhalawa.AI",
    "Chhalawa.Narrative": "Chhalawa.Narrative",
    "Chhalawa.UI": "Chhalawa.UI",
    "Chhalawa.EditorTools": "Chhalawa.EditorTools",
}


def load_manifest_packages() -> dict[str, str]:
    manifest = PACKAGES / "manifest.json"
    if not manifest.exists():
        return {}
    return load_json(manifest).get("dependencies", {})


def discover_asmdefs(report: Report) -> dict[str, dict]:
    asmdefs: dict[str, dict] = {}
    for path in iter_files(SCRIPTS, [".asmdef"]):
        payload = load_json(path)
        name = payload.get("name")
        if not name:
            report.failed("asmdef", f"Assembly definition without a name: {rel(path)}", file=rel(path))
            continue
        payload["__path"] = rel(path)
        payload["__dir"] = path.parent
        if name in asmdefs:
            report.failed("asmdef", f"Duplicate assembly definition name '{name}'.", file=rel(path))
            continue
        asmdefs[name] = payload
    return asmdefs


def check_folder_contract(asmdefs: dict[str, dict], report: Report) -> None:
    for folder, expected in FOLDER_CONTRACT.items():
        directory = SCRIPTS / folder
        if not directory.exists():
            report.failed("folders", f"Missing script folder Scripts/{folder}.", file=rel(directory))
            continue
        found = [name for name, meta in asmdefs.items() if meta["__dir"] == directory]
        if expected not in found:
            report.failed(
                "folders",
                f"Scripts/{folder} must contain '{expected}.asmdef' (found: {sorted(found) or 'none'}).",
                file=rel(directory),
            )
        elif len(found) > 1:
            report.failed("folders", f"Scripts/{folder} declares multiple assemblies: {sorted(found)}.", file=rel(directory))

    declared = {Path(meta["__path"]).parent.as_posix() for meta in asmdefs.values()}
    expected_paths = {f"Assets/_Project/Scripts/{folder}" for folder in FOLDER_CONTRACT}
    for extra in sorted(declared - expected_paths):
        report.warn("folders", f"Assembly defined outside the documented folder contract: {extra}")
    for missing in sorted(expected_paths - declared):
        report.failed("folders", f"No assembly definition under {missing}.")


def check_layering(asmdefs: dict[str, dict], report: Report) -> None:
    for name, meta in sorted(asmdefs.items()):
        allowed = LAYER_RULES.get(name)
        if allowed is None:
            report.warn("layering", f"Assembly '{name}' has no declared layer rule.")
            continue
        for reference in meta.get("references", []):
            if not reference.startswith("Chhalawa."):
                continue
            if reference not in allowed:
                report.failed(
                    "layering",
                    f"'{name}' references '{reference}', which violates the declared layer order.",
                    file=meta["__path"],
                )

        if name != "Chhalawa.EditorTools" and meta.get("includePlatforms"):
            report.failed(
                "layering",
                f"Runtime assembly '{name}' must not restrict platforms (found {meta.get('includePlatforms')}).",
                file=meta["__path"],
            )

    editor_tools = asmdefs.get("Chhalawa.EditorTools")
    if not editor_tools:
        report.failed("layering", "Chhalawa.EditorTools assembly is missing.")
    elif editor_tools.get("includePlatforms") != ["Editor"]:
        report.failed(
            "layering",
            "Chhalawa.EditorTools must set includePlatforms to [\"Editor\"] so it never ships in player builds.",
            file=editor_tools["__path"],
        )


def check_cycles(asmdefs: dict[str, dict], report: Report) -> None:
    graph = {
        name: [ref for ref in meta.get("references", []) if ref in asmdefs]
        for name, meta in asmdefs.items()
    }
    visiting: set[str] = set()
    visited: set[str] = set()
    stack: list[str] = []

    def visit(node: str) -> bool:
        if node in visited:
            return True
        if node in visiting:
            cycle = " → ".join(stack[stack.index(node):] + [node])
            report.failed("cycles", f"Assembly reference cycle: {cycle}")
            return False
        visiting.add(node)
        stack.append(node)
        ok = True
        for neighbour in graph.get(node, []):
            ok = visit(neighbour) and ok
        stack.pop()
        visiting.discard(node)
        visited.add(node)
        return ok

    for name in sorted(graph):
        visit(name)

    if report.ok:
        report.passed("cycles", f"Assembly graph acyclic ({len(graph)} assemblies).")


def check_references_resolve(asmdefs: dict[str, dict], packages: dict[str, str], report: Report) -> None:
    unity_assembly_names = set(KNOWN_UNITY_ASSEMBLIES)
    # Assemblies shipped by the packages themselves are always resolvable; only require that the
    # *package* is present in the manifest so a missing package is caught at G1 rather than at import.
    for name, meta in sorted(asmdefs.items()):
        for reference in meta.get("references", []):
            if reference.startswith("Chhalawa."):
                if reference not in asmdefs:
                    report.failed(
                        "references",
                        f"'{name}' references missing project assembly '{reference}'.",
                        file=meta["__path"],
                    )
                continue

            package = KNOWN_UNITY_ASSEMBLIES.get(reference)
            if package is None:
                report.failed(
                    "references",
                    f"'{name}' references unknown assembly '{reference}'. Register it in KNOWN_UNITY_ASSEMBLIES.",
                    file=meta["__path"],
                )
                continue

            if package not in packages:
                report.failed(
                    "references",
                    f"'{name}' references '{reference}' but package '{package}' is missing from Packages/manifest.json.",
                    file=meta["__path"],
                )

        for package in meta.get("versionDefines", []):
            required = package.get("name")
            if required and required not in packages:
                report.failed(
                    "references",
                    f"'{name}' declares versionDefine for '{required}' which is not in the manifest.",
                    file=meta["__path"],
                )

    for reference in sorted(unity_assembly_names):
        package = KNOWN_UNITY_ASSEMBLIES[reference]
        if package not in packages:
            report.warn("references", f"Known assembly '{reference}' needs package '{package}' (not installed).")

    report.passed("references", f"{len(asmdefs)} assemblies resolve against {len(packages)} manifest packages.")


def check_editor_guards(asmdefs: dict[str, dict], report: Report) -> None:
    files = list(iter_files(SCRIPTS, [".cs"]))
    if not files:
        report.failed("editor-guards", "No C# sources found under Assets/_Project/Scripts.")
        return

    leaked: set[tuple[str, int, str]] = set()
    unguarded_checks = 0

    for path in files:
        source = read_text(path)
        assembly = asmdef_for(path, asmdefs)
        if assembly in EDITOR_ALLOWED_ASSEMBLIES:
            continue

        has_editor_using = any(name.startswith(EDITOR_NAMESPACES) for name, _ in csharp.usings(source))
        is_editor_folder = "/Editor/" in path.as_posix() or path.parent.name == "Editor"
        guard_ranges = csharp.preprocessor_guard_lines(source, "UNITY_EDITOR")
        guarded = bool(guard_ranges)

        if has_editor_using:
            unguarded_checks += 1
            if is_editor_folder:
                report.failed(
                    "editor-guards",
                    "Editor-only namespace used from a runtime assembly folder. Move the file into the "
                    "EditorTools assembly or wrap it in #if UNITY_EDITOR.",
                    file=rel(path),
                )
                continue
            if not guarded:
                report.failed(
                    "editor-guards",
                    f"'{assembly}' uses an editor namespace without a #if UNITY_EDITOR guard.",
                    file=rel(path),
                )
                continue

            for namespace, line in csharp.usings(source):
                if not namespace.startswith(EDITOR_NAMESPACES):
                    continue
                if not csharp.line_in_ranges(line, guard_ranges):
                    leaked.add((rel(path), line, namespace))
        else:
            # Guarded blocks that do nothing are harmless; flag only stray `UnityEditor` mentions.
            if "UnityEditor" in source and not guarded:
                report.failed(
                    "editor-guards",
                    "Mentions UnityEditor without a #if UNITY_EDITOR guard (string literals are fine; "
                    "check manual assertion).",
                    file=rel(path),
                )

    for file, line, namespace in sorted(leaked):
        report.failed(
            "editor-guards",
            f"`using {namespace};` sits outside a #if UNITY_EDITOR block in a runtime assembly.",
            file=file,
            line=line,
        )

    if report.ok:
        report.passed(
            "editor-guards",
            f"Zero editor namespace leaks across {len(files)} runtime source files "
            f"({unguarded_checks} files legitimately use guarded editor blocks).",
        )


def asmdef_for(path: Path, asmdefs: dict[str, dict]) -> str:
    best: tuple[int, str] | None = None
    for name, meta in asmdefs.items():
        directory: Path = meta["__dir"]
        try:
            path.relative_to(directory)
        except ValueError:
            continue
        depth = len(directory.parts)
        if best is None or depth > best[0]:
            best = (depth, name)
    return best[1] if best else "<unassigned>"


def check_orphan_files(asmdefs: dict[str, dict], report: Report) -> None:
    for path in iter_files(SCRIPTS, [".cs"]):
        assembly = asmdef_for(path, asmdefs)
        if assembly == "<unassigned>":
            report.failed("folders", "C# file is not covered by any assembly definition.", file=rel(path))

    editor_dir = SCRIPTS / "EditorTools" / "Editor"
    for path in iter_files(editor_dir, [".cs"]):
        source = read_text(path)
        if any(name.startswith(EDITOR_NAMESPACES) for name, _ in csharp.usings(source)):
            continue
        report.warn(
            "editor-guards",
            "Editor tool file does not import an editor namespace; confirm it is genuinely editor-only.",
            file=rel(path),
        )


def check_namespaces(asmdefs: dict[str, dict], report: Report) -> None:
    for path in iter_files(SCRIPTS, [".cs"]):
        assembly = asmdef_for(path, asmdefs)
        expected = EXPECTED_NAMESPACE_PREFIX.get(assembly)
        if expected is None:
            continue
        source = read_text(path)
        declared = list(csharp.namespaces(source))
        if not declared:
            if "Tests" in path.as_posix():
                continue
            report.warn("namespaces", "File declares no namespace.", file=rel(path))
            continue
        for namespace, line in declared:
            if namespace == expected or namespace.startswith(expected + "."):
                continue
            report.failed(
                "namespaces",
                f"Namespace '{namespace}' does not match assembly root namespace '{expected}'.",
                file=rel(path),
                line=line,
            )


def main() -> Report:
    report = Report("G1-architecture")
    packages = load_manifest_packages()
    asmdefs = discover_asmdefs(report)

    missing = [name for name in ALL_ASSEMBLIES if name not in asmdefs]
    if missing:
        report.failed("asmdef", f"Missing required assemblies: {', '.join(sorted(missing))}.")
    else:
        report.passed("asmdef", f"All {len(ALL_ASSEMBLIES)} documented assemblies are declared.")

    check_folder_contract(asmdefs, report)
    if report.ok:
        report.passed("folders", "Folder structure matches the modular assembly contract.")

    check_layering(asmdefs, report)
    if report.ok:
        report.passed("layering", "Assembly references respect the declared layer order.")

    check_cycles(asmdefs, report)
    check_references_resolve(asmdefs, packages, report)
    check_namespaces(asmdefs, report)
    if report.ok:
        report.passed("namespaces", "Every C# file lives in its assembly's root namespace.")
    check_orphan_files(asmdefs, report)
    check_editor_guards(asmdefs, report)

    report.metrics["assemblies"] = len(asmdefs)
    report.metrics["packages"] = len(packages)
    return report


if __name__ == "__main__":
    import sys

    from gatelib.cli import run_gate

    sys.exit(run_gate("G1-architecture", main))
