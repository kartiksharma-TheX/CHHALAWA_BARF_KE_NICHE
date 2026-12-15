#!/usr/bin/env python3
"""Generates the Unity-side assets for Phase 1 + Phase 2 from deterministic data.

Everything here is text YAML so the assets are reviewable, diffable and reproducible without the
Unity Editor. Three groups are produced:

  1. Prefabs for every level-layout asset id (`Art/Environment|Props/*.obj` → `Prefabs/World/*.prefab`)
     with a MeshRenderer per material group, box colliders from the generated collider JSON and a
     LODGroup where the mesh has LOD tiers.
  2. URP pipeline + renderer assets and volume profiles under `Settings/URP/`.
  3. Zone scenes under `Scenes/Ch01/`, each containing the zone root, Streaming/LevelBuilder wired to
     the ZoneAssetRegistry, the ZoneTrigger volumes and a lighting rig.

Usage:
    python3 Tools/unity_assets/generate_assets.py            # write everything
    python3 Tools/unity_assets/generate_assets.py --dry-run  # report what would be written
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from yamlkit import (  # noqa: E402
    CLASS_AUDIO_SOURCE, CLASS_BOX_COLLIDER, CLASS_GAMEOBJECT, CLASS_LIGHT, CLASS_LOD_GROUP,
    CLASS_MESH_FILTER, CLASS_MESH_RENDERER, CLASS_MONO_BEHAVIOUR, CLASS_TRANSFORM, REPO, doc,
    file_ref, guid_for, header, quat_from_euler, vec3, vec4, write_meta,
)

ART = REPO / "Assets/_Project/Art"
PREFABS = REPO / "Assets/_Project/Prefabs/World"
URP = REPO / "Assets/_Project/Settings/URP"
SCENES = REPO / "Assets/_Project/Scenes/Ch01"
MANIFEST = ART / "asset_manifest.json"
CHAPTERS = REPO / "Assets/_Project/Content/Chapters"

# Package script GUIDs — read from Unity's own packages (Unity-Technologies/Graphics @ master).
# A ScriptableObject/MonoBehaviour YAML doc without m_Script loads as a missing script, so every
# generated URP/volume asset carries the real package MonoScript reference.
URP_PIPELINE_SCRIPT_GUID = "bf2edee5c58d82540a51f03df9d42094"   # UniversalRenderPipelineAsset.cs
URP_RENDERER_SCRIPT_GUID = "de640fe3d0db1804a85f9fc8f5cadab6"   # UniversalRendererData.cs
VOLUME_PROFILE_SCRIPT_GUID = "d7fd9488000d3734a9e00ee676215985" # VolumeProfile.cs
VOLUME_SCRIPT_GUID = "172515602e62fb746b5d573b38a5fe58"         # Volume.cs
VOLUME_COMPONENT_GUIDS = {
    "Bloom": "0b2db86121404754db890f4c8dfe81b2",
    "Vignette": "899c54efeace73346a0a16faa3afe726",
    "WhiteBalance": "221518ef91623a7438a71fef23660601",
    "Tonemapping": "97c23e3b12dc18c42a140437e53d3951",
    "ColorAdjustments": "66f335fb1ffd8684294ad653bf1c7564",
    "FilmGrain": "29fa0085f50d5e54f8144f766051a691",
}

# Unity's built-in shader GUIDs (stable across Unity versions).
SHADER_URP_LIT = "933532a4fcc9baf4fa0491de14d08ed7"
SHADER_URP_UNLIT = "650dd9526735d5b46b79224bc6e94025"
SHADER_TERRAIN = "fe00366b5c6f4f34e8a5e7a6a2fbf7bb"
MATERIAL_IMPORTER_MAIN_ID = 2100000

# Base material used for each mesh group, mirroring the art pipeline's assignments.
GROUP_MATERIALS = {
    "M_KathKuni_DeodarTimber", "M_KathKuni_SlateStone", "M_KathKuni_SlateRoof", "M_KathKuni_BrassLatch",
    "M_Dhaba_TinShed", "M_Character_WinterJacket", "M_Props_IronBukhari", "M_Props_CopperUtensil",
    "M_Props_WovenRug", "M_Terrain_SnowPack", "M_Terrain_FrozenSoil", "M_Vegetation_DeodarBark",
    "M_Vegetation_DeodarNeedles", "M_Mansion_WeatheredShutter", "M_Character_WoolScarf",
}


def material_guid(name: str) -> str:
    return guid_for(f"Assets/_Project/Art/Materials/{name}.mat")


def rel(path: Path) -> str:
    return str(path.relative_to(REPO))


# ── prefabs ───────────────────────────────────────────────────────────────────────────────

def prefab_for(asset: dict, file_id_base: int) -> str:
    """One prefab per mesh file. Sub-meshes become child renderers so each gets a material."""
    parts = []
    name = asset["name"]

    go_id = file_id_base
    tf_id = file_id_base + 1
    parts.append(doc(CLASS_GAMEOBJECT, go_id, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  serializedVersion: 6
  m_Component:
  - component: {{fileID: {tf_id}}}
  m_Layer: 0
  m_Name: {name}
  m_TagString: Untagged
  m_Icon: {{fileID: 0}}
  m_NavMeshLayer: 0
  m_StaticEditorFlags: 0
  m_IsActive: 1"""))
    parts.append(doc(CLASS_TRANSFORM, tf_id, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {go_id}}}
  serializedVersion: 2
  m_LocalRotation: {{x: 0, y: 0, z: 0, w: 1}}
  m_LocalPosition: {{x: 0, y: 0, z: 0}}
  m_LocalScale: {{x: 1, y: 1, z: 1}}
  m_ConstrainProportionsScale: 0
  m_Children: []
  m_Father: {{fileID: 0}}
  m_LocalEulerAnglesHint: {{x: 0, y: 0, z: 0}}"""))

    # Geometry: a single renderer using the OBJ's first mesh, one material per group is applied by
    # the OBJ importer, so the prefab carries the renderer and the importer supplies submeshes.
    mesh_guid = guid_for(asset["files"][0]["mesh"])
    groups = asset["files"][0].get("groups", {})
    material_names = list(dict.fromkeys(g["material"] for g in groups.values()))
    material_refs = "\n".join(f"  - {file_ref(material_guid(m), MATERIAL_IMPORTER_MAIN_ID)}"
                              for m in material_names)

    mf_id, mr_id = file_id_base + 2, file_id_base + 3
    parts.append(doc(CLASS_GAMEOBJECT, mf_id, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  serializedVersion: 6
  m_Component:
  - component: {{fileID: {mf_id + 100}}}
  - component: {{fileID: {mr_id}}}
  m_Layer: 0
  m_Name: {name}_Mesh
  m_TagString: Untagged
  m_Icon: {{fileID: 0}}
  m_NavMeshLayer: 0
  m_StaticEditorFlags: 0
  m_IsActive: 1"""))
    parts.append(doc(CLASS_TRANSFORM, mf_id + 100, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {mf_id}}}
  serializedVersion: 2
  m_LocalRotation: {{x: 0, y: 0, z: 0, w: 1}}
  m_LocalPosition: {{x: 0, y: 0, z: 0}}
  m_LocalScale: {{x: 1, y: 1, z: 1}}
  m_ConstrainProportionsScale: 0
  m_Children: []
  m_Father: {{fileID: {tf_id}}}
  m_LocalEulerAnglesHint: {{x: 0, y: 0, z: 0}}"""))
    parts.append(doc(CLASS_MESH_FILTER, mf_id + 200, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {mf_id}}}
  m_Mesh: {file_ref(mesh_guid, 4300000)}"""))
    parts.append(doc(CLASS_MESH_RENDERER, mr_id, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {mf_id}}}
  m_Enabled: 1
  m_CastShadows: 1
  m_ReceiveShadows: 1
  m_DynamicOccludee: 1
  m_StaticShadowCaster: 0
  m_MotionVectors: 1
  m_LightProbeUsage: 1
  m_ReflectionProbeUsage: 1
  m_RayTracingMode: 2
  m_RayTraceProcedural: 0
  m_RenderingLayerMask: 1
  m_RendererPriority: 0
  m_Materials:
{material_refs}
  m_StaticBatchInfo:
    firstSubMesh: 0
    subMeshCount: 0
  m_StaticBatchRoot: {{fileID: 0}}
  m_ProbeAnchor: {{fileID: 0}}
  m_LightProbeVolumeOverride: {{fileID: 0}}
  m_ScaleInLightmap: 1
  m_ReceiveGI: 1
  m_PreserveUVs: 0
  m_IgnoreNormalsForChartDetection: 0
  m_ImportantGI: 0
  m_StitchLightmapSeams: 1
  m_SelectedEditorRenderState: 3
  m_MinimumChartSize: 4
  m_AutoUVMaxDistance: 0.5
  m_AutoUVMaxAngle: 89
  m_LightmapParameters: {{fileID: 0}}
  m_SortingLayerID: 0
  m_SortingLayer: 0
  m_SortingOrder: 0
  m_AdditionalVertexStreams: {{fileID: 0}}"""))

    # Colliders straight from the pipeline's collider JSON.
    collider_rel = asset["files"][0].get("collider") or ""
    collider_path = REPO / collider_rel if collider_rel else None
    if collider_path is not None and collider_path.is_file():
        collider = json.loads(collider_path.read_text(encoding="utf-8"))
        next_id = file_id_base + 20
        for box in collider.get("boxes", []):
            cx, cy, cz = box.get("center", [0, 0, 0])
            sx, sy, sz = box.get("size", [1, 1, 1])
            parts.append(doc(CLASS_BOX_COLLIDER, next_id, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {go_id}}}
  m_Material: {{fileID: 0}}
  m_IncludeLayers:
    serializedVersion: 2
    m_Bits: 0
  m_ExcludeLayers:
    serializedVersion: 2
    m_Bits: 0
  m_LayerOverridePriority: 0
  m_IsTrigger: 0
  m_ProvidesContacts: 0
  m_Enabled: 1
  serializedVersion: 3
  m_Size: {vec3(sx, sy, sz)}
  m_Center: {vec3(cx, cy, cz)}"""))
            next_id += 1

    return header() + "\n".join(parts)


def lod_prefab_for(asset: dict, file_id_base: int) -> str | None:
    """LOD0..n prefabs merged into one LODGroup prefab. Returns None when the asset has no tiers."""
    files = asset.get("files", [])
    if len(files) < 2:
        return None

    header_docs = []
    go_id, tf_id = file_id_base, file_id_base + 1
    lod_ids = [file_id_base + 200 + index * 100 for index in range(len(files))]

    header_docs.append(doc(CLASS_GAMEOBJECT, go_id, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  serializedVersion: 6
  m_Component:
  - component: {{fileID: {tf_id}}}
  - component: {{fileID: {file_id_base + 2}}}
  m_Layer: 0
  m_Name: {asset['name']}_LOD
  m_TagString: Untagged
  m_Icon: {{fileID: 0}}
  m_NavMeshLayer: 0
  m_StaticEditorFlags: 0
  m_IsActive: 1"""))
    header_docs.append(doc(CLASS_TRANSFORM, tf_id, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {go_id}}}
  serializedVersion: 2
  m_LocalRotation: {{x: 0, y: 0, z: 0, w: 1}}
  m_LocalPosition: {{x: 0, y: 0, z: 0}}
  m_LocalScale: {{x: 1, y: 1, z: 1}}
  m_ConstrainProportionsScale: 0
  m_Children: []"""))

    lods = []
    for index, file_entry in enumerate(files):
        lid = lod_ids[index]
        mesh_guid = guid_for(file_entry["mesh"])
        screen = file_entry.get("screenRelativeHeight", max(0.02, 0.6 - index * 0.25))
        header_docs.append(doc(CLASS_GAMEOBJECT, lid, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  serializedVersion: 6
  m_Component:
  - component: {{fileID: {lid + 1}}}
  - component: {{fileID: {lid + 2}}}
  - component: {{fileID: {lid + 3}}}
  m_Layer: 0
  m_Name: {asset['name']}_LOD{index}
  m_TagString: Untagged
  m_Icon: {{fileID: 0}}
  m_NavMeshLayer: 0
  m_StaticEditorFlags: 0
  m_IsActive: 1"""))
        header_docs.append(doc(CLASS_TRANSFORM, lid + 1, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {lid}}}
  serializedVersion: 2
  m_LocalRotation: {{x: 0, y: 0, z: 0, w: 1}}
  m_LocalPosition: {{x: 0, y: 0, z: 0}}
  m_LocalScale: {{x: 1, y: 1, z: 1}}
  m_ConstrainProportionsScale: 0
  m_Children: []
  m_Father: {{fileID: {tf_id}}}
  m_LocalEulerAnglesHint: {{x: 0, y: 0, z: 0}}"""))
        header_docs.append(doc(CLASS_MESH_FILTER, lid + 2, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {lid}}}
  m_Mesh: {file_ref(mesh_guid, 4300000)}"""))
        materials = "\n".join(f"  - {file_ref(material_guid(g['material']), MATERIAL_IMPORTER_MAIN_ID)}"
                              for g in file_entry.get("groups", {}).values())
        header_docs.append(doc(CLASS_MESH_RENDERER, lid + 3, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {lid}}}
  m_Enabled: 1
  m_CastShadows: 1
  m_ReceiveShadows: 1
  m_RenderingLayerMask: 1
  m_Materials:
{materials}
  m_StaticBatchInfo:
    firstSubMesh: 0
    subMeshCount: 0"""))
        lods.append(f"""  - screenRelativeTransitionHeight: {round(screen, 3)}
    fadeTransitionWidth: 0.05
    renderers:
    - {{fileID: {lid + 3}}}""")

    header_docs.append(doc(CLASS_LOD_GROUP, file_id_base + 2, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {go_id}}}
  m_Enabled: 1
  serializedVersion: 2
  m_LocalReferencePoint: {{x: 0, y: 9, z: 0}}
  m_Size: 19
  m_FadeMode: 1
  m_AnimateCrossFading: 0
  m_CrossFadeAnimationDuration: 0.3
  m_LODs:
{chr(10).join(lods)}"""))

    return header() + "\n".join(header_docs)


# ── URP assets ────────────────────────────────────────────────────────────���───────────────

def urp_pipeline_asset(name: str, *, android: bool) -> str:
    renderer_name = f"{name}_Renderer"
    renderer_guid = guid_for(f"Assets/_Project/Settings/URP/{renderer_name}.asset")
    body = f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: 0}}
  m_Enabled: 1
  m_EditorHideFlags: 0
  m_Script: {{fileID: 11500000, guid: {URP_PIPELINE_SCRIPT_GUID}, type: 3}}
  m_Name: {name}
  m_EditorClassIdentifier: 
  k_AssetVersion: 12
  k_AssetPreviousVersion: 12
  m_RendererType: 1
  m_RendererData: {file_ref(renderer_guid, 11400000)}
  m_RendererDataList:
  - {file_ref(renderer_guid, 11400000)}
  m_DefaultRendererIndex: 0
  m_RequireDepthTexture: 0
  m_RequireOpaqueTexture: 0
  m_OpaqueDownsampling: 1
  m_SupportsTerrainHoles: 1
  m_SupportsHDR: 1
  m_HDRColorBufferPrecision: 0
  m_MSAA: {2 if android else 4}
  m_RenderScale: {0.85 if android else 1.0}
  m_UpscalingFilter: 1
  m_FsrOverrideSharpness: 0
  m_FsrSharpness: 0.92
  m_EnableLODCrossFade: 1
  m_LODCrossFadeDitheringType: 1
  m_ShEvalMode: 0
  m_LightProbeSystem: 0
  m_ProbeVolumeMemoryBudget: 1024
  m_ProbeVolumeBlendingMemoryBudget: 1024
  m_SupportProbeVolumeGPUStreaming: 0
  m_SupportProbeVolumeDiskStreaming: 0
  m_SupportProbeVolumeScenarios: 0
  m_SupportProbeVolumeSceneData: 0
  m_ProbeVolumeBlendingEnabled: 0
  m_MainLightRenderingMode: 1
  m_MainLightShadowsSupported: 1
  m_MainLightShadowmapResolution: {1024 if android else 2048}
  m_AdditionalLightsRenderingMode: 1
  m_AdditionalLightsPerObjectLimit: {4 if android else 8}
  m_AdditionalLightShadowsSupported: 1
  m_AdditionalLightsShadowmapResolution: {512 if android else 1024}
  m_AdditionalLightsShadowResolutionTierLow: 256
  m_AdditionalLightsShadowResolutionTierMedium: 512
  m_AdditionalLightsShadowResolutionTierHigh: {512 if android else 1024}
  m_ReflectionProbeBlending: 1
  m_ReflectionProbeBoxProjection: 1
  m_ReflectionProbeAtlas: 1
  m_ShadowDistance: {35 if android else 70}
  m_ShadowCascadeCount: {2 if android else 4}
  m_Cascade2Split: 0.25
  m_Cascade3Split: {{x: 0.1, y: 0.3}}
  m_Cascade4Split: {{x: 0.067, y: 0.2, z: 0.467}}
  m_CascadeBorder: 0.2
  m_ShadowDepthBias: 1
  m_ShadowNormalBias: 1
  m_AnyShadowsSupported: 1
  m_SoftShadowsSupported: 1
  m_ConservativeEnclosingSphere: 1
  m_NumIterationsEnclosingSphere: 64
  m_SoftShadowQuality: 2
  m_AdditionalLightsCookieResolution: {512 if android else 1024}
  m_AdditionalLightsCookieFormat: 3
  m_UseSRPBatcher: 1
  m_SupportsDynamicBatching: 0
  m_MixedLightingSupported: 1
  m_SupportsLightCookies: 1
  m_SupportsLightLayers: 0
  m_DebugLevel: 0
  m_StoreActionsOptimization: 0
  m_EnableRenderGraph: 0
  m_UseAdaptivePerformance: 0
  m_ColorGradingMode: 0
  m_ColorGradingLutSize: 32
  m_UseFastSRGBLinearConversion: 0
  m_SupportDataDrivenLensFlare: 1
  m_SupportScreenSpaceLensFlare: 1
  m_ShadowType: 1
  m_LocalShadowsSupported: 0
  m_LocalShadowsAtlasResolution: 256
  m_MaxPixelLights: 0
  m_ShadowAtlasResolution: 256
  m_ShaderVariantLogLevel: 0
  m_VolumeFrameworkUpdateMode: 0
  m_Textures:
  - {{fileID: 0}}
  - {{fileID: 0}}"""
    return header() + doc(CLASS_MONO_BEHAVIOUR, 11400000, body)


def urp_renderer_asset(name: str) -> str:
    body = f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: 0}}
  m_Enabled: 1
  m_EditorHideFlags: 0
  m_Script: {{fileID: 11500000, guid: {URP_RENDERER_SCRIPT_GUID}, type: 3}}
  m_Name: {name}
  m_EditorClassIdentifier: 
  m_RendererFeatures: []
  m_RendererFeatureMap: []
  debugShaders:
    debugReplacementPS: {{fileID: 4800000, guid: cf852408f2e174538bcd9b7fda1c5ae7, type: 3}}
  m_RenderingMode: 0
  m_DepthPrimingMode: 0
  m_CopyDepthMode: 1
  m_AccurateGbufferNormals: 0
  m_IntermediateTextureMode: 1
  m_UseNativeRenderPass: 0
  m_DefaultStencilState:
    overrideStencilState: 0
    stencilReference: 0
    stencilCompareFunction: 8
    passOperation: 2
    failOperation: 0
    zFailOperation: 0"""
    return header() + doc(CLASS_MONO_BEHAVIOUR, 11400000, body)


def volume_profile(name: str, *, snow: bool) -> str:
    """A real Unity VolumeProfile: one ScriptableObject doc listing component docs.

    Each component is its own MonoBehaviour doc with the package MonoScript guid and *every*
    parameter field in declaration order (an override carries m_OverrideState: 1; the rest keep
    the C# default with m_OverrideState: 0). Parameter names/orders come from Unity's own
    `Runtime/Overrides/*.cs` sources. Scene fog lives in RenderSettings, not here.
    """
    temperature = -12.0 if snow else -4.0
    tint = 4.0

    # name -> (guid, [(field, override_state, yaml_value), ...]) — declaration order matters.
    components = [
        ("WhiteBalance", [
            ("temperature", 1, f"{temperature:g}"),
            ("tint", 1, f"{tint:g}"),
        ]),
        ("Tonemapping", [
            ("mode", 1, "2"),  # TonemappingMode.ACES
            ("neutralHDRRangeReductionMode", 0, "0"),
            ("acesPreset", 0, "0"),
            ("agxContrast", 0, "1.193"),
            ("agxMidGrey", 0, "0.18"),
            ("hueShiftAmount", 0, "0"),
            ("detectPaperWhite", 0, "0"),
            ("paperWhite", 0, "300"),
            ("detectBrightnessLimits", 0, "1"),
            ("minNits", 0, "0.005"),
            ("maxNits", 0, "1000"),
        ]),
        ("Bloom", [
            ("threshold", 1, "1.05"),
            ("intensity", 1, "0.55"),
            ("scatter", 1, "0.72"),
            ("clamp", 0, "65472"),
            ("tint", 1, "{r: 0.85, g: 0.9, b: 1, a: 1}"),
            ("highQualityFiltering", 0, "0"),
            ("filter", 0, "0"),
            ("downscale", 0, "0"),
            ("maxIterations", 0, "6"),
            ("dirtTexture", 0, "{fileID: 0}"),
            ("dirtIntensity", 0, "0"),
        ]),
        ("Vignette", [
            ("color", 1, "{r: 0.02, g: 0.03, b: 0.05, a: 1}"),
            ("center", 1, "{x: 0.5, y: 0.5}"),
            ("intensity", 1, "0.34"),
            ("smoothness", 1, "0.45"),
            ("rounded", 0, "0"),
        ]),
        ("FilmGrain", [
            ("type", 1, "1"),
            ("intensity", 1, "0.22"),
            ("response", 1, "0.8"),
            ("texture", 0, "{fileID: 0}"),
        ]),
        ("ColorAdjustments", [
            ("postExposure", 1, "0.15"),
            ("contrast", 1, "12"),
            ("colorFilter", 0, "{r: 1, g: 1, b: 1, a: 1}"),
            ("hueShift", 0, "0"),
            ("saturation", 1, "-14"),
        ]),
    ]

    comp_ids = [11410000 + i for i in range(len(components))]
    lines = [f"  components:"]
    lines += [f"  - {{fileID: {cid}}}" for cid in comp_ids]
    profile_body = f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: 0}}
  m_Enabled: 1
  m_EditorHideFlags: 0
  m_Script: {{fileID: 11500000, guid: {VOLUME_PROFILE_SCRIPT_GUID}, type: 3}}
  m_Name: {name}
  m_EditorClassIdentifier: 
{chr(10).join(lines)}
"""
    docs = [doc(CLASS_MONO_BEHAVIOUR, 11400000, profile_body)]

    for cid, (comp_name, params) in zip(comp_ids, components):
        param_yaml = "\n".join(
            f"  {field}:\n    m_OverrideState: {state}\n    m_Value: {value}"
            for field, state, value in params)
        comp_body = f"""  m_ObjectHideFlags: 3
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: 0}}
  m_Enabled: 1
  m_EditorHideFlags: 0
  m_Script: {{fileID: 11500000, guid: {VOLUME_COMPONENT_GUIDS[comp_name]}, type: 3}}
  m_Name: {comp_name}
  m_EditorClassIdentifier: 
  active: 1
{param_yaml}
"""
        docs.append(doc(CLASS_MONO_BEHAVIOUR, cid, comp_body))

    return header() + "\n".join(docs)


# ── scenes ────────────────────────────────────────────────────────────────────────────────

def zone_scene(layout: dict, registry_guid: str, builder_script_guid: str, trigger_script_guid: str,
               profile_guid: str) -> str:
    docs = []
    next_id = 100000

    def new(value: int = 1) -> int:
        nonlocal next_id
        next_id += value
        return next_id

    # Root + ZoneRoot + Content + the global volume host
    root_go, root_tf = new(), new()
    content_go, content_tf = new(), new()
    volume_go, volume_tf, volume_comp = new(), new(), new()
    docs.append(doc(CLASS_GAMEOBJECT, root_go, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  serializedVersion: 6
  m_Component:
  - component: {{fileID: {root_tf}}}
  - component: {{fileID: {new()}}}
  m_Layer: 0
  m_Name: {layout['zoneId']}
  m_TagString: Untagged
  m_Icon: {{fileID: 0}}
  m_NavMeshLayer: 0
  m_StaticEditorFlags: 0
  m_IsActive: 1"""))
    builder_component = next_id
    docs.append(doc(CLASS_TRANSFORM, root_tf, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {root_go}}}
  serializedVersion: 2
  m_LocalRotation: {{x: 0, y: 0, z: 0, w: 1}}
  m_LocalPosition: {{x: 0, y: 0, z: 0}}
  m_LocalScale: {{x: 1, y: 1, z: 1}}
  m_ConstrainProportionsScale: 0
  m_Children:
  - {{fileID: {content_tf}}}
  - {{fileID: {volume_tf}}}
  m_Father: {{fileID: 0}}
  m_LocalEulerAnglesHint: {{x: 0, y: 0, z: 0}}"""))
    docs.append(doc(CLASS_GAMEOBJECT, content_go, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  serializedVersion: 6
  m_Component:
  - component: {{fileID: {content_tf}}}
  m_Layer: 0
  m_Name: Content
  m_TagString: Untagged
  m_Icon: {{fileID: 0}}
  m_NavMeshLayer: 0
  m_StaticEditorFlags: 0
  m_IsActive: 1"""))
    docs.append(doc(CLASS_TRANSFORM, content_tf, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {content_go}}}
  serializedVersion: 2
  m_LocalRotation: {{x: 0, y: 0, z: 0, w: 1}}
  m_LocalPosition: {{x: 0, y: 0, z: 0}}
  m_LocalScale: {{x: 1, y: 1, z: 1}}
  m_ConstrainProportionsScale: 0
  m_Children: []
  m_Father: {{fileID: {root_tf}}}
  m_LocalEulerAnglesHint: {{x: 0, y: 0, z: 0}}"""))

    layout_asset = f"Assets/_Project/Content/Chapters/{layout['scene']}.layout.json"
    layout_guid = guid_for(layout_asset)
    docs.append(doc(CLASS_MONO_BEHAVIOUR, builder_component, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {root_go}}}
  m_Enabled: 1
  m_EditorHideFlags: 0
  m_Script: {{fileID: 11500000, guid: {builder_script_guid}, type: 3}}
  m_Name: 
  m_EditorClassIdentifier: 
  registry: {{fileID: 11400000, guid: {registry_guid}, type: 3}}
  failOnMissingAsset: 1
  buildOnStart: 0
  layoutOverride: {{fileID: 4900000, guid: {layout_guid}, type: 3}}
  contentRoot: {{fileID: {content_tf}}}
  triggerPrefab: {{fileID: 0}}"""))

    # ZoneTrigger volumes so the director can stream in and out.
    for trigger in layout.get("triggers", []):
        position = trigger["position"]
        size = trigger.get("size", [4, 3, 4])
        go_id, tf_id, collider_id = new(), new(), new()
        docs.append(doc(CLASS_GAMEOBJECT, go_id, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  serializedVersion: 6
  m_Component:
  - component: {{fileID: {tf_id}}}
  - component: {{fileID: {collider_id}}}
  m_Layer: 0
  m_Name: {trigger['name']}
  m_TagString: Untagged
  m_Icon: {{fileID: 0}}
  m_NavMeshLayer: 0
  m_StaticEditorFlags: 0
  m_IsActive: 1"""))
        docs.append(doc(CLASS_TRANSFORM, tf_id, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {go_id}}}
  serializedVersion: 2
  m_LocalRotation: {{x: 0, y: 0, z: 0, w: 1}}
  m_LocalPosition: {vec3(*position)}
  m_LocalScale: {{x: 1, y: 1, z: 1}}
  m_ConstrainProportionsScale: 0
  m_Children: []
  m_Father: {{fileID: {root_tf}}}
  m_LocalEulerAnglesHint: {{x: 0, y: 0, z: 0}}"""))
        docs.append(doc(CLASS_BOX_COLLIDER, collider_id, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {go_id}}}
  m_Material: {{fileID: 0}}
  m_IncludeLayers:
    serializedVersion: 2
    m_Bits: 0
  m_ExcludeLayers:
    serializedVersion: 2
    m_Bits: 0
  m_LayerOverridePriority: 0
  m_IsTrigger: 1
  m_ProvidesContacts: 0
  m_Enabled: 1
  serializedVersion: 3
  m_Size: {vec3(*size)}
  m_Center: {{x: 0, y: 0, z: 0}}"""))

    # Lighting rig: one directional sun matching the zone's weather preset.
    sun_go, sun_tf, sun_light = new(), new(), new()
    docs.append(doc(CLASS_GAMEOBJECT, sun_go, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  serializedVersion: 6
  m_Component:
  - component: {{fileID: {sun_tf}}}
  - component: {{fileID: {sun_light}}}
  m_Layer: 0
  m_Name: Sun_Overcast_Deodar
  m_TagString: Untagged
  m_Icon: {{fileID: 0}}
  m_NavMeshLayer: 0
  m_StaticEditorFlags: 0
  m_IsActive: 1"""))
    docs.append(doc(CLASS_TRANSFORM, sun_tf, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {sun_go}}}
  serializedVersion: 2
  m_LocalRotation: {vec4(*quat_from_euler(34, 152, 0))}
  m_LocalPosition: {{x: 0, y: 28, z: 0}}
  m_LocalScale: {{x: 1, y: 1, z: 1}}
  m_ConstrainProportionsScale: 0
  m_Children: []
  m_Father: {{fileID: {root_tf}}}
  m_LocalEulerAnglesHint: {{x: 34, y: 152, z: 0}}"""))
    docs.append(doc(CLASS_LIGHT, sun_light, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {sun_go}}}
  m_Enabled: 1
  serializedVersion: 12
  m_Type: 1
  m_Shape: 0
  m_Color: {{r: 0.78, g: 0.84, b: 0.95, a: 1}}
  m_Intensity: 0.85
  m_Range: 10
  m_SpotAngle: 30
  m_InnerSpotAngle: 21.80208
  m_CookieSize: 10
  m_Shadows:
    m_Type: 2
    m_Resolution: -1
    m_CustomResolution: -1
    m_Strength: 0.62
    m_Bias: 0.05
    m_NormalBias: 0.4
    m_NearPlane: 0.2
    m_CullingMatrixOverride:
      e00: 1
      e01: 0
      e02: 0
      e03: 0
      e10: 0
      e11: 1
      e12: 0
      e13: 0
      e20: 0
      e21: 0
      e22: 1
      e23: 0
      e30: 0
      e31: 0
      e32: 0
      e33: 1
    m_UseCullingMatrixOverride: 0
  m_Cookie: {{fileID: 0}}
  m_DrawHalo: 0
  m_Flare: {{fileID: 0}}
  m_RenderMode: 0
  m_CullingMask:
    serializedVersion: 2
    m_Bits: 4294967295
  m_RenderingLayerMask: 1
  m_Lightmapping: 4
  m_LightShadowCasterMode: 0
  m_AreaSize: {{x: 1, y: 1}}
  m_BounceIntensity: 1
  m_ColorTemperature: 6570
  m_UseColorTemperature: 0
  m_BoundingSphereOverride: {{x: 0, y: 0, z: 0, w: 0}}
  m_UseBoundingSphereOverride: 0
  m_UseViewFrustumForShadowCasterCull: 1
  m_ShadowRadius: 0
  m_ShadowAngle: 0"""))

    # Global volume: binds the scene to the authored profile (ExteriorSnow / DhabaInterior).
    docs.append(doc(CLASS_GAMEOBJECT, volume_go, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  serializedVersion: 6
  m_Component:
  - component: {{fileID: {volume_tf}}}
  - component: {{fileID: {volume_comp}}}
  m_Layer: 0
  m_Name: Volume_Global
  m_TagString: Untagged
  m_Icon: {{fileID: 0}}
  m_NavMeshLayer: 0
  m_StaticEditorFlags: 0
  m_IsActive: 1"""))
    docs.append(doc(CLASS_TRANSFORM, volume_tf, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {volume_go}}}
  serializedVersion: 2
  m_LocalRotation: {{x: 0, y: 0, z: 0, w: 1}}
  m_LocalPosition: {{x: 0, y: 0, z: 0}}
  m_LocalScale: {{x: 1, y: 1, z: 1}}
  m_ConstrainProportionsScale: 0
  m_Children: []
  m_Father: {{fileID: {root_tf}}}
  m_LocalEulerAnglesHint: {{x: 0, y: 0, z: 0}}"""))
    docs.append(doc(CLASS_MONO_BEHAVIOUR, volume_comp, f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: {volume_go}}}
  m_Enabled: 1
  m_EditorHideFlags: 0
  m_Script: {{fileID: 11500000, guid: {VOLUME_SCRIPT_GUID}, type: 3}}
  m_Name: 
  m_EditorClassIdentifier: 
  sharedProfile: {{fileID: 11400000, guid: {profile_guid}, type: 3}}
  isGlobal: 1
  priority: 0
  blendDistance: 1
  weight: 1"""))

    # Scene settings docs so the scene loads with the slice look and no baked data.
    docs.append(doc(104, 1, f"""  m_ObjectHideFlags: 0
  serializedVersion: 10
  m_Fog: 1
  m_FogColor: {{r: 0.68, g: 0.74, b: 0.82, a: 1}}
  m_FogMode: 1
  m_FogDensity: 0.02
  m_LinearFogStart: 0
  m_LinearFogEnd: 120
  m_AmbientSkyColor: {{r: 0.42, g: 0.48, b: 0.58, a: 1}}
  m_AmbientEquatorColor: {{r: 0.3, g: 0.33, b: 0.38, a: 1}}
  m_AmbientGroundColor: {{r: 0.16, g: 0.17, b: 0.2, a: 1}}
  m_AmbientIntensity: 1
  m_AmbientMode: 3
  m_SubtractiveShadowColor: {{r: 0.42, g: 0.478, b: 0.627, a: 1}}
  m_SkyboxMaterial: {{fileID: 0}}
  m_HaloStrength: 0.5
  m_FlareStrength: 1
  m_FlareFadeSpeed: 3
  m_HaloTexture: {{fileID: 0}}
  m_SpotCookie: {{fileID: 10001, guid: 0000000000000000e000000000000000, type: 0}}
  m_DefaultReflectionMode: 0
  m_DefaultReflectionResolution: 128
  m_ReflectionBounces: 1
  m_ReflectionIntensity: 1
  m_CustomReflection: {{fileID: 0}}
  m_Sun: {{fileID: 0}}
  m_UseRadianceAmbientProbe: 0"""))

    return header() + "\n".join(docs)


# ── registry ──────────────────────────────────────────────────────────────────────────────


def generate_registry(dry_run: bool) -> list[str]:
    """Writes ZoneAssetRegistry.asset — the asset every generated zone scene references.

    Mirrors the editor-side bridge (`ZoneAssetRegistryBuilder.Rebuild`): one entry per prefab
    index row, `lodPrefabs` pointing at the LOD prefab when the row has one (root GameObject
    fileID 1000) with the shipped screen heights, otherwise at the plain prefab with no
    heights, and no physics material. The asset GUID is path-derived (see `guid_for`), so the
    placeholder `.meta` the scenes already reference is the same GUID.
    """
    index_path = PREFABS / "prefab_index.json"
    if not index_path.exists():
        return []
    index = json.loads(index_path.read_text(encoding="utf-8"))
    script_guid = guid_for("Assets/_Project/Scripts/World/Runtime/Streaming/ZoneAssetRegistry.cs")

    entries = []
    for item in sorted(index["prefabs"], key=lambda row: row["assetId"]):
        use_lod = bool(item.get("lodPrefab"))
        prefab_guid = guid_for(item["lodPrefab"] if use_lod else item["prefab"])
        if use_lod:
            heights = "\n".join(f"    - {h}" for h in (item.get("screenHeights") or [0.55, 0.18, 0.02]))
            heights_yaml = f"\n{heights}"
        else:
            heights_yaml = " []"
        entries.append(
            f"  - assetId: {item['assetId']}\n"
            f"    lodPrefabs:\n"
            f"    - {file_ref(prefab_guid, 1000)}\n"
            f"    lodScreenHeights:{heights_yaml}\n"
            f"    physicsMaterial: {{fileID: 0}}"
        )

    body = f"""  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_GameObject: {{fileID: 0}}
  m_Enabled: 1
  m_EditorHideFlags: 0
  m_Script: {{fileID: 11500000, guid: {script_guid}, type: 3}}
  m_Name: ZoneAssetRegistry
  m_EditorClassIdentifier: 
  entries:
{chr(10).join(entries)}
"""
    path = PREFABS / "ZoneAssetRegistry.asset"
    written = [rel(path)]
    if not dry_run:
        path.write_text(header() + doc(CLASS_MONO_BEHAVIOUR, 11400000, body), encoding="utf-8")
    return written




# ── driver ────────────────────────────────────────────────────────────────────────────────

def generate_prefabs(dry_run: bool) -> list[str]:
    """One prefab per mesh plus LOD variants, then the registry-ready manifest."""
    written = []
    if not MANIFEST.exists():
        return written
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    PREFABS.mkdir(parents=True, exist_ok=True)

    file_id = 1000
    index = []

    def emit_variant(asset_name: str, entry: dict, variant_index: int) -> tuple[str, str]:
        """Writes one prefab for a mesh entry (an asset may carry several, e.g. the prop kit)."""
        nonlocal file_id
        # Layout documents reference the mesh stem, so the prefab keeps that exact id.
        stem = Path(entry["mesh"]).stem
        name = f"PF_{stem}"
        path = PREFABS / f"{name}.prefab"
        single = {"name": name, "files": [entry]}
        text = prefab_for(single, file_id)
        file_id += 200
        written.append(rel(path))
        if not dry_run:
            path.write_text(text, encoding="utf-8")
            write_meta(rel(path), "DefaultImporter")
        return rel(path), stem

    for asset in manifest["assets"]:
        name = asset["name"]

        # Multi-tier asset (the deodar): one LOD prefab fed by its tier list.
        lod_levels = asset.get("lodLevels") or []
        if len(lod_levels) >= 2 and not asset.get("files"):
            tiers = [{"mesh": tier["mesh"], "collider": tier.get("collider"),
                      "groups": tier.get("groups", {}),
                      "screenRelativeHeight": [0.55, 0.18, 0.02][tier["lod"]]
                      if tier["lod"] < 3 else 0.02}
                     for tier in lod_levels]
            lod0_stem = Path(lod_levels[0]["mesh"]).stem
            text = lod_prefab_for({"name": lod0_stem, "files": tiers}, file_id)
            file_id += 900
            path = PREFABS / f"PF_{lod0_stem}_LOD.prefab"
            written.append(rel(path))
            if not dry_run:
                path.write_text(text, encoding="utf-8")
                write_meta(rel(path), "DefaultImporter")
            # The LOD prefab is the asset for every tier id, so a layout naming LOD1 or LOD2 as a
            # standalone object still resolves (the LODGroup picks the tier at runtime).
            for tier in tiers:
                tier_id = Path(tier["mesh"]).stem
                index.append({
                    "assetId": tier_id,
                    "prefab": rel(path),
                    "prefabGuid": guid_for(rel(path)),
                    "lodPrefab": rel(path),
                    "screenHeights": [t["screenRelativeHeight"] for t in tiers],
                })
            continue

        # Everything else: one prefab per mesh file, plus a LOD prefab when it has tiers.
        for variant, entry in enumerate(asset.get("files", [])):
            prefab_path, stem = emit_variant(name, entry, variant)
            index.append({
                "assetId": stem,
                "prefab": prefab_path,
                "prefabGuid": guid_for(prefab_path),
                "lodPrefab": None,
            })

    index_path = PREFABS / "prefab_index.json"
    written.append(rel(index_path))
    if not dry_run:
        index_path.write_text(json.dumps({"prefabs": index}, indent=2) + "\n", encoding="utf-8")
        write_meta(rel(index_path), "DefaultImporter")
    return written


def generate_settings(dry_run: bool) -> list[str]:
    written = []
    URP.mkdir(parents=True, exist_ok=True)
    for name, android in (("URP_Chhalawa_Android", True), ("URP_Chhalawa_Windows", False)):
        path = URP / f"{name}.asset"
        written.append(rel(path))
        if not dry_run:
            path.write_text(urp_pipeline_asset(name, android=android), encoding="utf-8")
            write_meta(rel(path), "ScriptableObjectImporter")
        renderer = URP / f"{name}_Renderer.asset"
        written.append(rel(renderer))
        if not dry_run:
            renderer.write_text(urp_renderer_asset(f"{name}_Renderer"), encoding="utf-8")
            write_meta(rel(renderer), "ScriptableObjectImporter")

    for profile, snow in (("VP_Chhalawa_ExteriorSnow", True), ("VP_Chhalawa_DhabaInterior", False)):
        path = URP / f"{profile}.asset"
        written.append(rel(path))
        if not dry_run:
            path.write_text(volume_profile(profile, snow=snow), encoding="utf-8")
            write_meta(rel(path), "ScriptableObjectImporter")

    # Global volume settings the render pipeline reads.
    quality = URP / "URP_QualitySettings.md"
    written.append(rel(quality))
    if not dry_run:
        quality.write_text(
            "# URP quality targets\n\n"
            "| Feature | Android (ARM64) | Windows (x64) |\n"
            "| --- | --- | --- |\n"
            "| Render scale | 0.85 | 1.00 |\n"
            "| MSAA | 2x | 4x |\n"
            "| Main light shadowmap | 1024 | 2048 |\n"
            "| Additional lights per object | 4 | 8 |\n"
            "| Shadow distance | 35 m | 70 m |\n"
            "| Cascades | 2 | 4 |\n"
            "| Cookie resolution | 512 | 1024 |\n"
            "| SRP Batcher | on | on |\n"
            "| LOD cross-fade | on | on |\n\n"
            "Frame budgets from the GDD: 33.3 ms on Android, 16.7 ms on Windows. The Visual Target\n"
            "scene (`Ch01_MansionApproach`) is the profiling reference for both.\n",
            encoding="utf-8")
        write_meta(rel(quality), "DefaultImporter")
    return written


def generate_scenes(dry_run: bool) -> list[str]:
    written = []
    SCENES.mkdir(parents=True, exist_ok=True)
    registry_guid = guid_for("Assets/_Project/Prefabs/World/ZoneAssetRegistry.asset")
    profiles = {
        "Ch01_Dhaba": "VP_Chhalawa_DhabaInterior",
    }
    default_profile = "VP_Chhalawa_ExteriorSnow"
    # Script references: the .cs files' GUIDs are derived from their repo-relative paths.
    builder_guid = guid_for("Assets/_Project/Scripts/World/Runtime/Streaming/LevelBuilder.cs")
    trigger_guid = guid_for("Assets/_Project/Scripts/World/Runtime/Streaming/ZoneTrigger.cs")
    for layout_path in sorted(CHAPTERS.glob("Ch01_*.layout.json")):
        layout = json.loads(layout_path.read_text(encoding="utf-8"))
        profile_name = profiles.get(layout["scene"], default_profile)
        profile_guid = guid_for(f"Assets/_Project/Settings/URP/{profile_name}.asset")
        scene_path = SCENES / f"{layout['scene']}.unity"
        written.append(rel(scene_path))
        if not dry_run:
            scene_path.write_text(
                zone_scene(layout, registry_guid, builder_guid, trigger_guid, profile_guid),
                encoding="utf-8")
            write_meta(rel(scene_path), "DefaultImporter")
    return written


def ensure_referenced_metas(dry_run: bool) -> list[str]:
    """Every GUID the generated YAML points at must exist as a .meta on disk."""
    written = []

    # Assets the Unity-side tooling creates (registry, probe report) get fixed placeholder metas so
    # references resolve before the editor first runs. Their GUIDs are path-derived, so the real
    # asset will adopt the same GUID when the editor creates it.
    for placeholder in (
        "Assets/_Project/Prefabs/World/ZoneAssetRegistry.asset",
        "Assets/_Project/Settings/URP/ChhalawaLightingProbe.asset",
    ):
        meta = Path(REPO / (placeholder + ".meta"))
        if meta.exists():
            continue
        written.append(rel(meta))
        if not dry_run:
            write_meta(placeholder, "ScriptableObjectImporter")
    targets = (
        [(p, "MonoScript") for p in (REPO / "Assets/_Project/Scripts").rglob("*.cs")]
        + [(p, "MonoScript") for p in (REPO / "Assets/_Project/Tests").rglob("*.cs")]
        + [(p, "AssemblyDefinitionImporter") for p in (REPO / "Assets/_Project").rglob("*.asmdef")]
        + [(p, "TextScriptImporter") for p in (REPO / "Assets/_Project/Content").rglob("*.json")]
        + [(p, "TextScriptImporter") for p in (REPO / "Assets/_Project/Art").rglob("*.json")]
        + [(p, "DefaultImporter") for p in (REPO / "Assets/_Project/Art/Materials").glob("*.mat")]
        + [(p, "DefaultImporter") for p in (REPO / "Assets/_Project/Art").rglob("*.obj")]
        + [(p, "DefaultImporter") for p in (REPO / "Assets/_Project/Art/Textures").rglob("*.png")]
        + [(p, "DefaultImporter") for p in (REPO / "Assets/_Project/Art/VFX/Shaders").rglob("*.shader")]
    )
    # Folder metas live *beside* the directory (`X.meta`), never inside it as `X/.meta`.
    for folder in sorted((REPO / "Assets").rglob("*")):
        if folder.is_dir():
            targets.append((folder, "Folder"))
    for path, importer in targets:
        if importer == "Folder":
            meta = path.parent / (path.name + ".meta")
            meta_rel = rel(meta)
        else:
            meta = Path(str(path) + ".meta")
            meta_rel = rel(meta)
        if meta.exists():
            continue
        written.append(meta_rel)
        if not dry_run:
            if importer == "Folder":
                write_meta(path.as_posix(), "Folder")
            else:
                write_meta(rel(path), importer)
    return written


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    written: list[str] = []
    written += generate_prefabs(args.dry_run)
    written += generate_registry(args.dry_run)
    written += generate_settings(args.dry_run)
    written += generate_scenes(args.dry_run)
    written += ensure_referenced_metas(args.dry_run)

    print(f"{'Would write' if args.dry_run else 'Wrote'} {len(written)} files:")
    for path in written:
        print(f"  {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
