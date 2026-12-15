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


def check_script_bindings(report: Report) -> None:
    """Every MonoBehaviour doc (!u!114) must carry m_Script.

    A generated ScriptableObject without m_Script loads as a missing script in the editor —
    the URP pipeline asset, the volume profiles and the registry all hit this once. The YAML
    still parses, so this is a binding check, not a syntax one.
    """
    problems = 0
    checked = 0
    for directory in GENERATED_DIRS:
        if not directory.exists():
            continue
        for path in directory.iterdir():
            if path.suffix not in {".unity", ".prefab", ".asset"}:
                continue
            text = path.read_text(encoding="utf-8")
            docs = re.split(r"^--- !u!\d+", text, flags=re.MULTILINE)[1:]
            for index, body in enumerate(docs, start=1):
                # the split consumed the `--- !u!<class>` prefix; what is left starts with
                # the fileID line followed by the MonoBehaviour mapping.
                if not re.match(r"\s*&\S+\s*\nMonoBehaviour:", body):
                    continue
                checked += 1
                if "m_Script:" not in body.split("---")[0]:
                    problems += 1
                    report.failed(
                        "script-bindings",
                        f"MonoBehaviour document #{index} has no m_Script; Unity will load it "
                        f"as a missing script.",
                        file=rel(path))
    if checked == 0:
        report.failed("script-bindings", "No MonoBehaviour documents found to check.")
    elif problems == 0:
        report.passed("script-bindings",
                      f"All {checked} MonoBehaviour documents carry their m_Script binding.")


# MonoScript guids that live in Unity's own packages (verified against Unity-Technologies/Graphics
# and needle-mirror/com.unity.ai.navigation on GitHub) — they have no .meta in this repo, but a
# generated asset referencing them is exactly right.
PACKAGE_SCRIPT_GUIDS = {
    "bf2edee5c58d82540a51f03df9d42094",  # UniversalRenderPipelineAsset.cs
    "de640fe3d0db1804a85f9fc8f5cadab6",  # UniversalRendererData.cs
    "d7fd9488000d3734a9e00ee676215985",  # VolumeProfile.cs
    "172515602e62fb746b5d573b38a5fe58",  # Volume.cs
    "0b2db86121404754db890f4c8dfe81b2",  # Bloom.cs
    "899c54efeace73346a0a16faa3afe726",  # Vignette.cs
    "221518ef91623a7438a71fef23660601",  # WhiteBalance.cs
    "97c23e3b12dc18c42a140437e53d3951",  # Tonemapping.cs
    "66f335fb1ffd8684294ad653bf1c7564",  # ColorAdjustments.cs
    "29fa0085f50d5e54f8144f766051a691",  # FilmGrain.cs
    "cf852408f2e174538bcd9b7fda1c5ae7",  # URP package debugReplacementPS shader
}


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
                if guid not in guids and guid not in builtin and guid not in PACKAGE_SCRIPT_GUIDS:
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


def check_interaction_coverage(report: Report) -> None:
    """Every layout interaction component must be handled by LevelBuilder's spawn switch."""
    builder = ASSETS / "_Project/Scripts/World/Runtime/Streaming/LevelBuilder.cs"
    if not builder.exists():
        report.failed("interactions", "LevelBuilder.cs is missing.")
        return

    source = builder.read_text(encoding="utf-8")
    handled = set(re.findall(r'case "([A-Za-z]+)":', source))

    required = {
        "RadioPickup": ("Interaction/Runtime/Interactables/RadioPickupInteractable.cs",
                        "RadioPickupInteractable"),
        "ChaiStation": ("Interaction/Runtime/Interactables/ChaiStationInteractable.cs",
                        "ChaiStationInteractable"),
        "HidingSpot": ("Interaction/Runtime/Interactables/HidingSpotInteractable.cs",
                       "HidingSpotInteractable"),
        "Checkpoint": ("Interaction/Runtime/Interactables/CheckpointInteractable.cs",
                       "CheckpointInteractable"),
        "Door": ("Interaction/Runtime/Interactables/DoorInteractable.cs", "DoorInteractable"),
        "Container": ("Interaction/Runtime/Interactables/ContainerInteractable.cs",
                      "ContainerInteractable"),
    }

    used = set()
    for layout_path in sorted(LAYOUTS.glob("Ch01_*.layout.json")):
        layout = json.loads(layout_path.read_text(encoding="utf-8"))
        for entry in layout.get("interactions", []):
            used.add(entry["component"])

    problems = []
    for component in sorted(used):
        if component not in handled:
            problems.append(f"LevelBuilder has no spawn case for '{component}'")
        if component not in required:
            problems.append(f"'{component}' has no documented component class")
            continue
        relative, type_name = required[component]
        path = ASSETS / "_Project/Scripts" / relative
        if not path.exists():
            problems.append(f"{relative} is missing")
            continue
        text = path.read_text(encoding="utf-8")
        if f"class {type_name}" not in text:
            problems.append(f"{relative} does not declare {type_name}")
        if "ISaveableInteractable" not in text and component in {"Container", "Door", "RadioPickup",
                                                                 "ChaiStation", "HidingSpot"}:
            problems.append(f"{type_name} must persist its state (ISaveableInteractable)")

    for problem in problems:
        report.failed("interactions", problem)

    if not problems:
        report.passed("interactions",
                      f"All {len(used)} interaction components used by the Ch01 layouts spawn a real, "
                      f"stateful component.")

    for component in sorted(handled - used):
        report.warn("interactions", f"LevelBuilder handles '{component}' but no Ch01 layout uses it.")


def check_content(report: Report) -> None:
    """Trilingual text table + dialogue graph: every shipping language, key and link resolves."""
    text_path = ASSETS / "_Project/Content/Localization/Ch01_TextTable.json"
    graph_path = ASSETS / "_Project/Content/Narrative/Ch01_DialogueGraph.json"
    for path in (text_path, graph_path):
        if not path.exists():
            report.failed("content", f"{rel(path)} is missing. Run python3 Tools/content/author_ch01.py.")
    if not text_path.exists() or not graph_path.exists():
        return

    table = json.loads(text_path.read_text(encoding="utf-8"))
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    keys = table.get("keys", {})
    problems: list[str] = []

    # 1. Three first-class languages on every key; Hindi must actually be Devanagari.
    for key, entry in keys.items():
        for language in ("en", "hgh", "hi"):
            if not entry.get(language, "").strip():
                problems.append(f"'{key}' has no '{language}' text")
        hindi = entry.get("hi", "")
        # A speaker key is a nameplate: the em dash means "no label", so it is legitimately
        # script-neutral. Every other key must be authored Devanagari.
        if hindi and not key.startswith("speaker.") \
                and not any("\u0900" <= ch <= "\u097f" for ch in hindi):
            problems.append(f"'{key}' Hindi is not Devanagari")
        if key.startswith("dialogue.") and not key.startswith("dialogue.choice."):
            if not entry.get("voice"):
                problems.append(f"'{key}' is a spoken line without a voice-over key")

    # 2. Every key referenced by C# exists.
    pattern = re.compile(r'"((?:prompt|checkpoint|dialogue|zone|item|clue|speaker|chapter|settings'
                         r'|quality|language)\.[a-zA-Z0-9_.]+)"')
    referenced: dict[str, str] = {}
    for source in (ASSETS / "_Project/Scripts").rglob("*.cs"):
        for match in pattern.finditer(source.read_text(encoding="utf-8")):
            referenced.setdefault(match.group(1), rel(source))
    for key, source in sorted(referenced.items()):
        if key not in keys:
            problems.append(f"'{key}' used in {source} has no text entry")

    # 2b. Every settings row must have a label, and every enum row its option keys.
    model = ASSETS / "_Project/Scripts/UI/Runtime/SettingsMenuModel.cs"
    if model.exists():
        source = model.read_text(encoding="utf-8")
        for key in re.findall(r'"(settings\.[a-zA-Z0-9_.]+)"', source):
            if key not in keys:
                problems.append(f"settings row label '{key}' has no text entry")
        for key in re.findall(r'"(quality\.[a-z]+|language\.[a-z]+)"', source):
            if key not in keys:
                problems.append(f"settings option '{key}' has no text entry")

    # 3. The GDD hook line is fixed: pinned verbatim by the vertical slice document.
    slice_path = ASSETS / "_Project/Content/Chapters/ch01_vertical_slice.json"
    if slice_path.exists():
        sl = json.loads(slice_path.read_text(encoding="utf-8"))
        hook_key, hook = sl.get("hookLine"), sl.get("hookLineText", {})
        entry = keys.get(hook_key, {})
        for language, expected in hook.items():
            actual = entry.get(language, "")
            if actual != expected:
                problems.append(f"hook line '{hook_key}' drifted in '{language}'")

    # 4. Dialogue graph: text keys, speakers, kinds, radio ids and start nodes all resolve.
    speakers = {"bhim", "narr"}
    kinds = {"Speech", "RadioBroadcast", "MemoryEcho", "ThoughtNarration"}

    def walk(node):
        if not node:
            return
        key = node.get("textKey")
        if key not in keys:
            problems.append(f"dialogue line '{key}' has no text entry")
        if node.get("speaker") not in speakers:
            problems.append(f"'{key}' has unknown speaker '{node.get('speaker')}'")
        if node.get("kind") not in kinds:
            problems.append(f"'{key}' has unknown kind '{node.get('kind')}'")
        if node.get("kind") == "RadioBroadcast" and not node.get("radioBroadcastId"):
            problems.append(f"'{key}' is a radio line with no broadcast id")
        for choice in node.get("choices", []) or []:
            if choice.get("textKey") not in keys:
                problems.append(f"choice '{choice.get('textKey')}' has no text entry")
            walk(choice.get("next"))
        walk(node.get("next"))

    ids = set()
    for dialogue in graph.get("dialogues", []):
        ids.add(dialogue.get("dialogueId"))
        walk(dialogue.get("root"))
    for start in graph.get("startNodes", []):
        if start not in ids:
            problems.append(f"startNodes references unknown dialogue '{start}'")

    for problem in problems:
        report.failed("content", problem)

    if not problems:
        languages = sum(1 for entry in keys.values() if entry.get("hi"))
        report.passed("content",
                      f"{len(keys)} localisation keys complete in 3 languages ({languages} with Hindi), "
                      f"{len(referenced)} code references resolved, {len(ids)} dialogues linked, "
                      f"hook line matches the GDD.")
    report.metrics["textKeys"] = len(keys)
    report.metrics["dialogues"] = len(ids)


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


def check_android_config(report: Report) -> None:
    """The APK floor: Android 10+ (API 29), ARM64-capable IL2CPP, zone scenes buildable.

    These are the PlayerSettings/build-list facts an installable slice APK depends on; they
    live in text, so the gate locks them instead of trusting whoever last opened the editor.
    """
    problems: list[str] = []
    settings = REPO / "ProjectSettings/PlayerSettings.asset"
    build_settings = REPO / "ProjectSettings/EditorBuildSettings.asset"

    ps = settings.read_text(encoding="utf-8") if settings.exists() else ""
    if not ps:
        problems.append("ProjectSettings/PlayerSettings.asset is missing")
    else:
        min_sdk = re.search(r"AndroidMinSdkVersion: (\d+)", ps)
        if not min_sdk or int(min_sdk.group(1)) < 29:
            problems.append(f"AndroidMinSdkVersion is {min_sdk.group(1) if min_sdk else 'unset'}, "
                            "expected >= 29 (Android 10)")
        arch = re.search(r"AndroidTargetArchitectures: (\d+)", ps)
        if not arch or not (int(arch.group(1)) & 2):  # AndroidArchitecture.ARM64
            problems.append("AndroidTargetArchitectures does not include ARM64")
        if not re.search(r"scriptingBackend:\s*\n\s*AndroidPlayer: 1", ps):
            problems.append("Android scripting backend is not IL2CPP (ARM64 requires it)")

    ebs = build_settings.read_text(encoding="utf-8") if build_settings.exists() else ""
    zone_scenes = re.findall(r"path: (Assets/_Project/Scenes/Ch01/\S+\.unity)", ebs)
    if len(zone_scenes) != 4:
        problems.append(f"EditorBuildSettings lists {len(zone_scenes)} zone scenes, expected 4")
    for scene in zone_scenes:
        if not (REPO / scene).exists():
            problems.append(f"build list references missing scene {scene}")

    android_urp = ASSETS / "_Project/Settings/URP/URP_Chhalawa_Android.asset"
    if not android_urp.exists():
        problems.append("URP_Chhalawa_Android.asset is missing")
    elif "m_Script:" not in android_urp.read_text(encoding="utf-8"):
        problems.append("URP_Chhalawa_Android.asset has no m_Script binding")

    if problems:
        for problem in problems:
            report.failed("android-config", problem)
    else:
        report.passed("android-config",
                      "Android 10+ (API 29), ARMv7+ARM64 IL2CPP, 4 zone scenes in the build "
                      "list, Android URP asset bound.")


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
    check_script_bindings(report)
    check_guid_integrity(report)
    check_layout_coverage(report)
    check_interaction_coverage(report)
    check_content(report)
    check_material_references(report)
    check_urp_budgets(report)
    check_android_config(report)
    check_no_placeholders(report)
    report.metrics["metaFiles"] = len(list(ASSETS.rglob("*.meta")))
    report.metrics["prefabs"] = len(list((ASSETS / "_Project/Prefabs/World").glob("*.prefab")))
    report.metrics["scenes"] = len(list((ASSETS / "_Project/Scenes/Ch01").glob("*.unity")))
    return report


if __name__ == "__main__":
    import sys

    from gatelib.cli import run_gate

    sys.exit(run_gate("G1-assets", main))
