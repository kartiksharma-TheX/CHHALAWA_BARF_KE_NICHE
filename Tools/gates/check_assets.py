#!/usr/bin/env python3
"""G1 — asset integrity gate.

Unity assets are text here, so their invariants can be proven without the editor:

  * every generated .unity / .prefab / .asset parses as YAML
  * every `guid:` reference resolves to a real .meta (Unity would show a missing-reference)
  * every layout asset id has a prefab, and every prefab is referenced by some layout
  * every material referenced by a prefab exists
  * no duplicate GUIDs anywhere under Assets/
  * the URP pipeline assets declare the GDD budgets (Android 0.85 scale, Windows 1.0)
  * Phase-2 scenes carry no graybox/primitive/placeholder objects
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

import yaml

from gatelib import REPO_ROOT as REPO, Report, rel

ASSETS = REPO / "Assets"
GENERATED_DIRS = (
    ASSETS / "_Project/Scenes/Ch01",
    ASSETS / "_Project/Prefabs/World",
    ASSETS / "_Project/Settings/URP",
)
LAYOUTS = ASSETS / "_Project/Content/Chapters"
PREFAB_INDEX = ASSETS / "_Project/Prefabs/World/prefab_index.json"


class UnityLoader(yaml.SafeLoader):
    pass


def _generic(loader, tag_suffix, node):
    if isinstance(node, yaml.MappingNode):
        return loader.construct_mapping(node, deep=True)
    if isinstance(node, yaml.SequenceNode):
        return loader.construct_sequence(node, deep=True)
    return loader.construct_scalar(node)


def check_yaml(report: Report) -> None:
    files = [p for directory in GENERATED_DIRS if directory.exists() for p in directory.iterdir()]
    if not files:
        report.failed("yaml", "No generated Unity assets found. Run Tools/unity_assets/generate_assets.py.")
        return

    failures = 0
    for path in files:
        if path.suffix not in {".unity", ".prefab", ".asset"}:
            continue
        text = path.read_text(encoding="utf-8")
        # Python's YAML cannot express Unity's `!u!` tag handle; strip it for validation only.
        text = re.sub(r"^%TAG.*$", "", text, flags=re.MULTILINE)
        text = re.sub(r"^--- !u!\d+", "---", text, flags=re.MULTILINE)
        loader = UnityLoader
        loader.add_multi_constructor("tag:unity3d.com,2011:", _generic)
        try:
            documents = list(yaml.load_all(text, Loader=loader))
        except yaml.YAMLError as error:
            failures += 1
            report.failed("yaml", f"Invalid Unity YAML: {str(error).splitlines()[0]}", file=rel(path))
            continue
        if not documents:
            failures += 1
            report.failed("yaml", "Empty YAML document.", file=rel(path))

    if failures == 0:
        report.passed("yaml", f"All {len(files)} generated Unity assets parse as YAML.")


def collect_guids() -> dict[str, str]:
    guids: dict[str, str] = {}
    for meta in ASSETS.rglob("*.meta"):
        for line in meta.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("guid:"):
                guids[line.split(":", 1)[1].strip()] = rel(meta)[: -len(".meta")]
                break
    return guids


def check_guid_integrity(report: Report) -> None:
    guids = collect_guids()
    duplicates = defaultdict(list)
    for meta in ASSETS.rglob("*.meta"):
        for line in meta.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("guid:"):
                duplicates[line.split(":", 1)[1].strip()].append(rel(meta))
                break

    clashes = {guid: paths for guid, paths in duplicates.items() if len(paths) > 1}
    if clashes:
        for guid, paths in list(clashes.items())[:5]:
            report.failed("guids", f"Duplicate GUID {guid}: {', '.join(paths)}")

    # The built-in Unity GUIDs are allowed to appear without a .meta.
    builtin = {"0000000000000000e000000000000000", "0000000000000000f000000000000000"}
    unresolved = []
    for directory in GENERATED_DIRS:
        if not directory.exists():
            continue
        for path in directory.iterdir():
            if path.suffix not in {".unity", ".prefab", ".asset"}:
                continue
            for guid in re.findall(r"guid: ([0-9a-f]{32})", path.read_text(encoding="utf-8")):
                if guid not in guids and guid not in builtin:
                    unresolved.append((rel(path), guid))

    for path, guid in unresolved[:10]:
        report.failed("guids", f"Reference to unknown GUID {guid}.", file=path)

    if not clashes and not unresolved:
        report.passed("guids", f"{len(guids)} GUIDs are unique and every reference resolves.")


def check_layout_coverage(report: Report) -> None:
    if not PREFAB_INDEX.exists():
        report.failed("coverage", "prefab_index.json is missing.")
        return

    index = json.loads(PREFAB_INDEX.read_text(encoding="utf-8"))
    registered = {row["assetId"] for row in index["prefabs"]}

    referenced = set()
    for layout_path in sorted(LAYOUTS.glob("Ch01_*.layout.json")):
        layout = json.loads(layout_path.read_text(encoding="utf-8"))
        for placed in layout.get("objects", []):
            referenced.add(placed["asset"])

    missing = sorted(referenced - registered)
    for asset_id in missing:
        report.failed("coverage", f"Layout asset id '{asset_id}' has no prefab.")

    unused = sorted(registered - referenced)
    if unused:
        report.warn("coverage", f"Prefabs not referenced by any Ch01 layout: {', '.join(unused)}")

    # The prefab files themselves must exist.
    for row in index["prefabs"]:
        if not (REPO / row["prefab"]).exists():
            report.failed("coverage", f"Indexed prefab is missing: {row['prefab']}")

    if not missing:
        report.passed("coverage", f"{len(referenced)} layout asset ids all resolve to prefabs.")


def check_material_references(report: Report) -> None:
    materials = {p.stem for p in (ASSETS / "_Project/Art/Materials").glob("*.mat")}
    prefab_dir = ASSETS / "_Project/Prefabs/World"
    missing = set()
    for path in prefab_dir.glob("*.prefab"):
        for guid in re.findall(r"m_Materials:\n((?:\s+- \{fileID: \d+, guid: [0-9a-f]{32}.*\n)+)",
                               path.read_text(encoding="utf-8")):
            for entry in re.findall(r"guid: ([0-9a-f]{32})", guid):
                # Resolve through .meta filenames to the material name.
                resolved = False
                for meta in (ASSETS / "_Project/Art/Materials").glob("*.mat.meta"):
                    if f"guid: {entry}" in meta.read_text(encoding="utf-8"):
                        resolved = True
                        break
                if not resolved:
                    missing.add(entry)

    if missing:
        report.failed("materials", f"{len(missing)} material GUIDs in prefabs do not resolve.")
    else:
        report.passed("materials", f"Every prefab material reference resolves ({len(materials)} materials).")


def check_urp_budgets(report: Report) -> None:
    android = ASSETS / "_Project/Settings/URP/URP_Chhalawa_Android.asset"
    windows = ASSETS / "_Project/Settings/URP/URP_Chhalawa_Windows.asset"
    problems = []

    for path, expected_scale, expected_msaa in ((android, 0.85, 2), (windows, 1.0, 4)):
        if not path.exists():
            problems.append(f"{rel(path)} is missing")
            continue
        text = path.read_text(encoding="utf-8")
        scale = re.search(r"m_RenderScale: ([\d.]+)", text)
        msaa = re.search(r"m_MSAA: (\d+)", text)
        if not scale or abs(float(scale.group(1)) - expected_scale) > 0.01:
            problems.append(f"{path.stem}: render scale {scale.group(1) if scale else '?'} != {expected_scale}")
        if not msaa or int(msaa.group(1)) != expected_msaa:
            problems.append(f"{path.stem}: MSAA {msaa.group(1) if msaa else '?'} != {expected_msaa}")
        if "m_UseSRPBatcher: 1" not in text:
            problems.append(f"{path.stem}: SRP batcher is off")

    for problem in problems:
        report.failed("urp-budgets", problem)
    if not problems:
        report.passed("urp-budgets", "Android 0.85x/2x MSAA and Windows 1.0x/4x MSAA with SRP batcher on.")


def check_no_placeholders(report: Report) -> None:
    banned = ("graybox", "greybox", "placeholder", "primitive", "temp_", "blockout")
    hits = []
    for path in (ASSETS / "_Project/Scenes/Ch01").glob("*.unity"):
        text = path.read_text(encoding="utf-8").lower()
        for word in banned:
            if word in text:
                hits.append(f"{rel(path)}: '{word}'")

    for hit in hits:
        report.failed("placeholders", f"Placeholder marker in a Phase-2 scene: {hit}")
    if not hits:
        report.passed("placeholders", "No graybox/primitive/placeholder objects in the Phase-2 scenes.")


def main() -> Report:
    report = Report("G1-assets")
    check_yaml(report)
    check_guid_integrity(report)
    check_layout_coverage(report)
    check_material_references(report)
    check_urp_budgets(report)
    check_no_placeholders(report)
    report.metrics["metaFiles"] = len(list(ASSETS.rglob("*.meta")))
    report.metrics["prefabs"] = len(list((ASSETS / "_Project/Prefabs/World").glob("*.prefab")))
    report.metrics["scenes"] = len(list((ASSETS / "_Project/Scenes/Ch01").glob("*.unity")))
    return report


if __name__ == "__main__":
    import sys

    from gatelib.cli import run_gate

    sys.exit(run_gate("G1-assets", main))
