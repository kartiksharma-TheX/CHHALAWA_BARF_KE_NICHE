"""Minimal Unity YAML authoring helpers.

Unity's scene/prefab/meta formats are plain YAML with `!u!<classID> &<fileID>` document tags. Writing
them by hand keeps the repository free of binary or editor-generated assets and makes every reference
reviewable in a diff. This module only provides the exact shapes the Chhalawa assets need.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]

# Unity class IDs used by the generated assets.
CLASS_GAMEOBJECT = 1
CLASS_TRANSFORM = 4
CLASS_MESH_RENDERER = 23
CLASS_MESH_FILTER = 33
CLASS_BOX_COLLIDER = 65
CLASS_MESH_COLLIDER = 64
CLASS_CAPSULE_COLLIDER = 136
CLASS_LOD_GROUP = 205
CLASS_LIGHT = 108
CLASS_CAMERA = 20
CLASS_AUDIO_SOURCE = 82
CLASS_MONO_BEHAVIOUR = 114
CLASS_SCRIPTABLE_OBJECT = 114
CLASS_MATERIAL = 21
CLASS_SCENE_SETTINGS = 104
CLASS_RENDER_SETTINGS = 104
CLASS_LIGHTMAP_SETTINGS = 157
CLASS_NAV_MESH_SETTINGS = 196
CLASS_REFLECTION_PROBE = 215
CLASS_VOLUME = 114
CLASS_PREFAB_INSTANCE = 1001


def guid_for(rel_path: str) -> str:
    """Deterministic GUID: MD5 of the repo-relative path.

    Unity accepts any 32-hex GUID, so deriving it from the path makes references stable across
    regeneration and lets the art pipeline, prefabs and scenes agree without a lookup table.
    """
    return hashlib.md5(rel_path.replace("\\", "/").encode("utf-8")).hexdigest()


def meta_for(rel_path: str, importer: str, main_id: int | None = None, extra: str = "") -> str:
    guid = guid_for(rel_path)
    if importer == "NativeFormatImporter":
        body = (f"fileFormatVersion: 2\nguid: {guid}\nNativeFormatImporter:\n  externalObjects: {{}}\n"
                f"  mainObjectFileID: {main_id if main_id is not None else 2100000}\n"
                f"  userData: \n  assetBundleName: \n  assetBundleVariant: \n")
    elif importer == "DefaultImporter":
        body = (f"fileFormatVersion: 2\nguid: {guid}\nDefaultImporter:\n  externalObjects: {{}}\n"
                f"  userData: \n  assetBundleName: \n  assetBundleVariant: \n")
    elif importer == "ScriptableObjectImporter":
        body = (f"fileFormatVersion: 2\nguid: {guid}\nScriptableObjectImporter:\n  externalObjects: {{}}\n"
                f"  userData: \n  assetBundleName: \n  assetBundleVariant: \n")
    elif importer == "Folder":
        body = (f"fileFormatVersion: 2\nguid: {guid}\nfolderAsset: yes\nDefaultImporter:\n"
                f"  externalObjects: {{}}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n")
    elif importer == "MonoScript":
        body = (f"fileFormatVersion: 2\nguid: {guid}\nMonoImporter:\n  externalObjects: {{}}\n"
                f"  serializedVersion: 2\n  defaultReferences: []\n  executionOrder: 0\n"
                f"  icon: {{instanceID: 0}}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n")
    else:
        body = (f"fileFormatVersion: 2\nguid: {guid}\n{importer}:\n  externalObjects: {{}}\n"
                f"  userData: \n  assetBundleName: \n  assetBundleVariant: \n")
    return body + extra


def write_meta(rel_path: str, importer: str, main_id: int | None = None, extra: str = "") -> str:
    target = REPO / (rel_path + ".meta")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(meta_for(rel_path, importer, main_id, extra), encoding="utf-8")
    return guid_for(rel_path)


def doc(class_id: int, file_id: int, body: str, stripped: bool = False) -> str:
    name = {
        1: "GameObject", 4: "Transform", 20: "Camera", 21: "Material", 23: "MeshRenderer",
        33: "MeshFilter", 64: "MeshCollider", 65: "BoxCollider", 82: "AudioSource", 104: "RenderSettings",
        108: "Light", 114: "MonoBehaviour", 136: "CapsuleCollider", 157: "LightmapSettings",
        196: "NavMeshSettings", 205: "LODGroup", 215: "ReflectionProbe", 1001: "PrefabInstance",
    }[class_id]
    flag = " stripped" if stripped else ""
    return f"--- !u!{class_id} &{file_id}{flag}\n{name}:\n{body}"


def header() -> str:
    return "%YAML 1.1\n%TAG !u! tag:unity3d.com,2011:\n"


def file_ref(guid: str, file_id: int, kind: int = 3) -> str:
    return "{" + f"fileID: {file_id}, guid: {guid}, type: {kind}" + "}"


def vec3(x: float, y: float, z: float) -> str:
    return "{" + f"x: {round(x, 6)}, y: {round(y, 6)}, z: {round(z, 6)}" + "}"


def vec4(x: float, y: float, z: float, w: float) -> str:
    return "{" + f"x: {round(x, 6)}, y: {round(y, 6)}, z: {round(z, 6)}, w: {round(w, 6)}" + "}"


def quat_from_euler(pitch: float, yaw: float, roll: float = 0.0) -> tuple[float, float, float, float]:
    """Unity's Z-X-Y Euler order, matching Quaternion.Euler."""
    import math
    x, y, z = (math.radians(pitch), math.radians(yaw), math.radians(roll))
    cx, sx = math.cos(x / 2), math.sin(x / 2)
    cy, sy = math.cos(y / 2), math.sin(y / 2)
    cz, sz = math.cos(z / 2), math.sin(z / 2)
    return (
        sx * cy * cz + cx * sy * sz,
        cx * sy * cz - sx * cy * sz,
        cx * cy * sz - sx * sy * cz,
        cx * cy * cz + sx * sy * sz,
    )
