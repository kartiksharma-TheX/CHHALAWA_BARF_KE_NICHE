#!/usr/bin/env python3
"""Zero-placeholder material pipeline.

Generates the Kath-Kuni / Himalayan winter PBR set as real 2K texture maps plus Unity material
assets that reference them by deterministic GUID. These are authored procedural assets — not
primitives or flat colours — and they ship in the release scenes.

Outputs (under Assets/_Project/Art/):
  Textures/<Family>/<Map>.png
  Materials/<Family>.mat
  Materials/<Family>.mat.meta

Run:  python3 Tools/art_pipeline/generate_materials.py [--res 2048]
"""
from __future__ import annotations

import argparse
import json
import math
import struct
import sys
import zlib
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))

import noise as nz  # noqa: E402
import patterns  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[2]
ART = REPO_ROOT / "Assets" / "_Project" / "Art"
TEXTURES = ART / "Textures"
MATERIALS = ART / "Materials"

URP_LIT = "933532a4fcc9baf4fa0491de14d08ed7"
URP_NORMAL_STRENGTH = "_BumpScale"


# ── PNG writer (no PIL dependency, 8-bit RGB/RGBA) ──────────────────────────────────────────────

def write_png(path: Path, pixels: np.ndarray) -> None:
    """Writes an (H, W, 3|4) float [0,1] array as an 8-bit PNG."""
    path.parent.mkdir(parents=True, exist_ok=True)
    array = np.clip(pixels, 0.0, 1.0)
    array = (array * 255.0 + 0.5).astype(np.uint8)
    height, width = array.shape[:2]
    channels = array.shape[2] if array.ndim == 3 else 1
    if channels == 1:
        array = np.repeat(array[:, :, None], 3, axis=2)
        channels = 3

    color_type = 6 if channels == 4 else 2
    raw = bytearray()
    for row in range(height):
        raw.append(0)  # filter: none — keeps the stream small enough and deterministic
        raw.extend(array[row].tobytes())

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload +
                struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    data = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))
    path.write_bytes(data)


def write_meta(path: Path, importer: str, settings: dict) -> None:
    guid = deterministic_guid(path)
    meta = f"""fileFormatVersion: 2
guid: {guid}
TextureImporter:
  internalIDToNameTable: []
  externalObjects: {{}}
  serializedVersion: 13
  mipmaps:
    mipMapMode: 0
    enableMipMap: 1
    sRGBTexture: {1 if settings.get('srgb', True) else 0}
    linearTexture: 0
    fadeOut: 0
    borderMipMap: 0
    mipMapsPreserveCoverage: 0
    alphaTestReferenceValue: 0.5
    mipMapFadeDistanceStart: 1
    mipMapFadeDistanceEnd: 3
  bumpmap:
    convertToNormalMap: 0
    externalNormalMap: 0
    heightScale: 1
    normalMapFilter: 0
    flipGreenChannel: 0
  isReadable: 0
  streamingMipmaps: 1
  streamingMipmapsPriority: 0
  vTOnly: 0
  ignoreMipmapLimit: 0
  grayScaleToAlpha: 0
  generateCubemap: 6
  cubemapConvolution: 0
  seamlessCubemap: 0
  textureFormat: 1
  maxTextureSize: {settings.get('max_size', 2048)}
  textureSettings:
    serializedVersion: 2
    filterMode: 1
    aniso: {settings.get('aniso', 4)}
    mipBias: 0
    wrapU: 0
    wrapV: 0
    wrapW: 0
  nPOTScale: 0
  lightmap: 0
  compressionQuality: 50
  spriteMode: 0
  spriteExtrude: 1
  spriteMeshType: 1
  alignment: 0
  spritePivot: {{x: 0.5, y: 0.5}}
  spritePixelsToUnits: 100
  spriteBorder: {{x: 0, y: 0, z: 0, w: 0}}
  spriteGenerateFallbackPhysicsShape: 1
  alphaUsage: {settings.get('alpha', 1)}
  alphaIsTransparency: {1 if settings.get('alpha_transparency') else 0}
  spriteTessellationDetail: -1
  textureType: {settings.get('texture_type', 0)}
  textureShape: 1
  singleChannelComponent: 0
  flipbookRows: 1
  flipbookColumns: 1
  maxTextureSizeSet: 0
  compressionQualitySet: 0
  textureFormatSet: 0
  ignorePngGamma: 0
  applyGammaDecoding: 0
  swizzle: 50462976
  cookieLightType: 0
  platformSettings:
  - serializedVersion: 4
    buildTarget: DefaultTexturePlatform
    maxTextureSize: {settings.get('max_size', 2048)}
    resizeAlgorithm: 0
    textureFormat: -1
    textureCompression: {settings.get('compression', 1)}
    compressionQuality: 50
    crunchedCompression: 0
    allowsAlphaSplitting: 0
    overridden: 0
    ignorePlatformSupport: 0
    androidETC2FallbackOverride: 0
    forceMaximumCompressionQuality_BC6H_BC7: 0
  - serializedVersion: 4
    buildTarget: Android
    maxTextureSize: {settings.get('android_max_size', 2048)}
    resizeAlgorithm: 0
    textureFormat: {settings.get('android_format', 47)}
    textureCompression: {settings.get('compression', 1)}
    compressionQuality: 50
    crunchedCompression: 0
    allowsAlphaSplitting: 0
    overridden: 1
    ignorePlatformSupport: 0
    androidETC2FallbackOverride: 0
    forceMaximumCompressionQuality_BC6H_BC7: 0
  - serializedVersion: 4
    buildTarget: Standalone
    maxTextureSize: {settings.get('max_size', 2048)}
    resizeAlgorithm: 0
    textureFormat: -1
    textureCompression: {settings.get('compression', 1)}
    compressionQuality: 50
    crunchedCompression: 0
    allowsAlphaSplitting: 0
    overridden: 0
    ignorePlatformSupport: 0
    androidETC2FallbackOverride: 0
    forceMaximumCompressionQuality_BC6H_BC7: 0
  spriteSheet:
    serializedVersion: 2
    sprites: []
    outline: []
    physicsShape: []
    bones: []
    spriteID: 
    internalID: 0
    vertices: []
    indices: 
    edges: []
    weights: []
    secondaryTextures: []
    nameFileIdTable: {{}}
  spritePackingTag: 
  pSDRemoveMatte: 0
  userData: 
  assetBundleName: 
  assetBundleVariant: 
"""
    path.with_suffix(path.suffix + ".meta").write_text(meta, encoding="utf-8")


MATERIAL_META = """fileFormatVersion: 2
guid: {guid}
NativeFormatImporter:
  externalObjects: {{}}
  mainObjectFileID: 2100000
  userData: 
  assetBundleName: 
  assetBundleVariant: 
"""


def deterministic_guid(path: Path) -> str:
    import hashlib

    relative = path.relative_to(REPO_ROOT).as_posix()
    return hashlib.md5(relative.encode("utf-8")).hexdigest()


# ── Material definitions ───────────────────────────────────────────────────────────────────────

@dataclass
class MaterialDef:
    name: str
    texture_dir: str
    albedo: tuple[float, float, float]
    albedo_secondary: tuple[float, float, float]
    smoothness: float
    metallic: float = 0.0
    normal_strength: float = 1.0
    pattern: str = "noise"
    scale_uv: tuple[float, float] = (1.0, 1.0)
    seed: int = 1
    extra_props: dict = field(default_factory=dict)
    aniso: int = 4


MATERIALS_SET: list[MaterialDef] = [
    MaterialDef(
        name="M_KathKuni_DeodarTimber",
        texture_dir="KathKuni",
        albedo=(0.257, 0.176, 0.110),
        albedo_secondary=(0.402, 0.294, 0.188),
        smoothness=0.18,
        pattern="wood",
        scale_uv=(1.0, 1.0),
        seed=11,
        aniso=8,
        extra_props={"crease_color": "0.09,0.06,0.04,1"},
    ),
    MaterialDef(
        name="M_KathKuni_SlateStone",
        texture_dir="KathKuni",
        albedo=(0.313, 0.318, 0.333),
        albedo_secondary=(0.180, 0.190, 0.204),
        smoothness=0.22,
        pattern="blocks",
        seed=23,
        normal_strength=1.4,
    ),
    MaterialDef(
        name="M_KathKuni_SlateRoof",
        texture_dir="KathKuni",
        albedo=(0.223, 0.235, 0.252),
        albedo_secondary=(0.128, 0.140, 0.156),
        smoothness=0.36,
        pattern="roof",
        scale_uv=(3.0, 3.0),
        seed=37,
        normal_strength=1.8,
    ),
    MaterialDef(
        name="M_KathKuni_BrassLatch",
        texture_dir="Props",
        albedo=(0.643, 0.482, 0.196),
        albedo_secondary=(0.404, 0.286, 0.090),
        smoothness=0.68,
        metallic=1.0,
        pattern="metal",
        seed=41,
    ),
    MaterialDef(
        name="M_Terrain_SnowPack",
        texture_dir="Terrain",
        albedo=(0.902, 0.933, 0.976),
        albedo_secondary=(0.749, 0.800, 0.878),
        smoothness=0.12,
        pattern="snow",
        scale_uv=(12.0, 12.0),
        seed=53,
        normal_strength=0.7,
    ),
    MaterialDef(
        name="M_Terrain_FrozenSoil",
        texture_dir="Terrain",
        albedo=(0.180, 0.164, 0.145),
        albedo_secondary=(0.286, 0.259, 0.227),
        smoothness=0.14,
        pattern="soil",
        scale_uv=(8.0, 8.0),
        seed=67,
    ),
    MaterialDef(
        name="M_Props_CopperUtensil",
        texture_dir="Props",
        albedo=(0.639, 0.322, 0.196),
        albedo_secondary=(0.361, 0.173, 0.102),
        smoothness=0.74,
        metallic=1.0,
        pattern="metal",
        seed=71,
    ),
    MaterialDef(
        name="M_Props_IronBukhari",
        texture_dir="Props",
        albedo=(0.106, 0.102, 0.098),
        albedo_secondary=(0.180, 0.169, 0.157),
        smoothness=0.42,
        metallic=0.85,
        pattern="metal",
        seed=83,
        normal_strength=1.2,
    ),
    MaterialDef(
        name="M_Props_WovenRug",
        texture_dir="Props",
        albedo=(0.478, 0.176, 0.153),
        albedo_secondary=(0.216, 0.129, 0.114),
        smoothness=0.08,
        pattern="weave",
        scale_uv=(1.0, 1.5),
        seed=97,
        normal_strength=2.0,
    ),
    MaterialDef(
        name="M_Dhaba_TinShed",
        texture_dir="Props",
        albedo=(0.408, 0.361, 0.310),
        albedo_secondary=(0.267, 0.235, 0.204),
        smoothness=0.46,
        metallic=0.6,
        pattern="corrugated",
        scale_uv=(2.0, 1.0),
        seed=101,
        normal_strength=2.4,
    ),
    MaterialDef(
        name="M_Mansion_WeatheredShutter",
        texture_dir="KathKuni",
        albedo=(0.278, 0.286, 0.263),
        albedo_secondary=(0.412, 0.427, 0.388),
        smoothness=0.24,
        pattern="planks",
        scale_uv=(1.0, 2.0),
        seed=113,
    ),
    MaterialDef(
        name="M_Vegetation_DeodarBark",
        texture_dir="Vegetation",
        albedo=(0.161, 0.137, 0.118),
        albedo_secondary=(0.278, 0.231, 0.196),
        smoothness=0.16,
        pattern="bark",
        scale_uv=(1.0, 3.0),
        seed=127,
        normal_strength=2.2,
        aniso=8,
    ),
    MaterialDef(
        name="M_Vegetation_DeodarNeedles",
        texture_dir="Vegetation",
        albedo=(0.106, 0.161, 0.129),
        albedo_secondary=(0.196, 0.243, 0.180),
        smoothness=0.14,
        pattern="needles",
        scale_uv=(1.0, 1.0),
        seed=139,
        normal_strength=1.8,
    ),
    MaterialDef(
        name="M_Character_WinterJacket",
        texture_dir="Characters",
        albedo=(0.196, 0.231, 0.290),
        albedo_secondary=(0.106, 0.129, 0.169),
        smoothness=0.28,
        pattern="fabric",
        scale_uv=(2.0, 2.0),
        seed=131,
        normal_strength=1.6,
    ),
    MaterialDef(
        name="M_Character_WoolScarf",
        texture_dir="Characters",
        albedo=(0.463, 0.196, 0.169),
        albedo_secondary=(0.290, 0.129, 0.114),
        smoothness=0.10,
        pattern="knit",
        scale_uv=(2.0, 1.0),
        seed=137,
        normal_strength=2.6,
    ),
]


_SHADE_STRENGTH = {
    "wood": 7.0,
    "planks": 7.0,
    "bark": 9.0,
    "corrugated": 9.0,
    "metal": 3.0,
    "snow": 2.6,
    "soil": 5.0,
    "weave": 4.5,
    "fabric": 3.0,
    "knit": 6.0,
    "needles": 6.5,
}


def build_maps(definition: MaterialDef, resolution: int) -> dict[str, np.ndarray]:
    rng = nz.seeded_rng(definition.seed)
    h = w = resolution
    pattern = definition.pattern

    if pattern == "wood":
        height, mix, occlusion = patterns.deodar_timber(w, h, rng)
        albedo = nz.lerp_color(definition.albedo_secondary, definition.albedo, mix)
    elif pattern == "blocks":
        height, mix, occlusion = patterns.slate_stone_courses(w, h, rng)
        albedo = nz.lerp_color(definition.albedo_secondary, definition.albedo, mix)
        lichen = np.clip((nz.fbm(w, h, 4, 9, rng) - 0.66) * 5.0, 0, 1)
        albedo = albedo * (1.0 - lichen[..., None] * 0.35) + lichen[..., None] * np.array([0.33, 0.38, 0.22])
    elif pattern == "roof":
        height, mix, occlusion, moss = patterns.slate_roof_tiles(w, h, rng)
        albedo = nz.lerp_color(definition.albedo, definition.albedo_secondary, mix)
        albedo = albedo * (1.0 - moss[..., None] * 0.45) + moss[..., None] * np.array([0.20, 0.26, 0.13])
    elif pattern == "metal":
        height, mix, occlusion = patterns.brushed_metal(w, h, rng)
        albedo = nz.lerp_color(definition.albedo, definition.albedo_secondary, mix)
        patina = np.clip((nz.fbm(w, h, 4, 13, rng) - 0.66) * 4.0, 0, 1)
        albedo = albedo * (1.0 - patina[..., None] * 0.3) + patina[..., None] * np.array([0.29, 0.36, 0.31])
    elif pattern == "snow":
        height, mix, occlusion = patterns.packed_snow(w, h, rng)
        albedo = nz.lerp_color(definition.albedo_secondary, definition.albedo, mix)
    elif pattern == "soil":
        height, mix, occlusion = patterns.frozen_soil(w, h, rng)
        albedo = nz.lerp_color(definition.albedo, definition.albedo_secondary, mix)
    elif pattern == "weave":
        height, mix, occlusion, motif, border = patterns.kilim_rug(w, h, rng)
        base = nz.lerp_color(definition.albedo_secondary, definition.albedo, mix)
        accent = np.array([0.78, 0.62, 0.24], dtype=np.float32)
        deep = np.array([0.13, 0.15, 0.22], dtype=np.float32)
        albedo = base
        albedo = albedo * (1.0 - (motif * 0.55)[..., None]) + (motif * 0.55)[..., None] * accent
        albedo = albedo * (1.0 - (border * 0.6)[..., None]) + (border * 0.6)[..., None] * deep
    elif pattern == "corrugated":
        height, mix, occlusion, nails = patterns.corrugated_tin(w, h, rng)
        plate = nz.lerp_color(definition.albedo, definition.albedo_secondary, mix ** 0.8)
        rust_colour = np.array([0.34, 0.17, 0.08], dtype=np.float32)
        albedo = plate * (1.0 - (mix * 0.7)[..., None]) + (mix * 0.7)[..., None] * rust_colour
        albedo = albedo * (1.0 - (nails * 0.5)[..., None]) + (nails * 0.5)[..., None] * np.array([0.42, 0.20, 0.10])
    elif pattern == "planks":
        height, mix, occlusion = patterns.weathered_planks(w, h, rng)
        albedo = nz.lerp_color(definition.albedo_secondary, definition.albedo, mix)
    elif pattern == "needles":
        height, mix, occlusion = patterns.deodar_needles(w, h, rng)
        albedo = nz.lerp_color(definition.albedo, definition.albedo_secondary, mix)
    elif pattern == "bark":
        height, mix, occlusion = patterns.deodar_bark(w, h, rng)
        albedo = nz.lerp_color(definition.albedo, definition.albedo_secondary, mix)
        ash = np.clip((nz.fbm(w, h, 3, 30, rng) - 0.7) * 4.0, 0, 1)
        albedo = albedo * (1.0 - ash[..., None] * 0.25) + ash[..., None] * np.array([0.26, 0.25, 0.22])
    elif pattern == "fabric":
        height, mix, occlusion = patterns.needle_fabric(w, h, rng)
        albedo = nz.lerp_color(definition.albedo_secondary, definition.albedo, mix)
    elif pattern == "knit":
        height, mix, occlusion = patterns.knit_wool(w, h, rng)
        albedo = nz.lerp_color(definition.albedo_secondary, definition.albedo, mix)
    else:
        height, mix, occlusion = patterns.plain_noise(w, h, rng)
        albedo = nz.lerp_color(definition.albedo_secondary, definition.albedo, mix)

    # Bake directional shading into albedo so surfaces read as 3D even without the normal map.
    if pattern not in ("blocks", "roof"):
        albedo = albedo * nz.slope_shade(height, strength=_SHADE_STRENGTH.get(pattern, 4.0))[..., None]
    else:
        albedo = albedo * nz.slope_shade(height, strength=2.0)[..., None]
    albedo = np.clip(albedo, 0.0, 1.0)

    # Snow accumulation mask (R) lives in the albedo alpha-free RGB set; stored as separate map.
    snow = nz.von_koch_snow_accumulation(height)
    normal = nz.normal_from_height(height, strength=definition.normal_strength)
    roughness = np.clip((1.0 - definition.smoothness) + (height - 0.5) * 0.12, 0.04, 1.0)

    return {
        "Albedo": np.clip(albedo, 0, 1),
        "Normal": normal,
        "MaskMap": np.stack([occlusion, roughness, np.zeros_like(height), snow], axis=-1),
    }


def write_material(definition: MaterialDef, resolution: int) -> Path:
    maps = build_maps(definition, resolution)
    texture_dir = TEXTURES / definition.texture_dir
    texture_dir.mkdir(parents=True, exist_ok=True)

    texture_paths: dict[str, Path] = {}
    for map_name, pixels in maps.items():
        path = texture_dir / f"{definition.name}_{map_name}.png"
        write_png(path, pixels)
        is_linear = map_name != "Albedo"
        write_meta(path, "TextureImporter", {
            "srgb": not is_linear,
            "max_size": 2048 if resolution > 1024 else 1024,
            "android_max_size": 1024,
            "android_format": 47,  # ASTC 6x6
            "aniso": definition.aniso,
            "texture_type": 1 if map_name == "Normal" else 0,
            "compression": 1,
        })
        texture_paths[map_name] = path

    material_path = MATERIALS / f"{definition.name}.mat"
    material_path.parent.mkdir(parents=True, exist_ok=True)

    yaml = f"""%YAML 1.1
%TAG !u! tag:unity3d.com,2011:
--- !u!21 &2100000
Material:
  serializedVersion: 8
  m_ObjectHideFlags: 0
  m_CorrespondingSourceObject: {{fileID: 0}}
  m_PrefabInstance: {{fileID: 0}}
  m_PrefabAsset: {{fileID: 0}}
  m_Name: {definition.name}
  m_Shader: {{fileID: 4800000, guid: {URP_LIT}, type: 3}}
  m_Parent: {{fileID: 0}}
  m_ModifiedSerializedProperties: 0
  m_ValidKeywords:
  - _NORMALMAP
  m_InvalidKeywords: []
  m_LightmapFlags: 4
  m_EnableInstancingVariants: 1
  m_DoubleSidedGI: 0
  m_CustomRenderQueue: -1
  stringTagMap: {{}}
  disabledShaderPasses: []
  m_LockedProperties: 
  m_SavedProperties:
    serializedVersion: 3
    m_TexEnvs:
    - _BaseMap:
        m_Texture: {{fileID: 2800000, guid: {deterministic_guid(texture_paths['Albedo'])}, type: 3}}
        m_Scale: {{x: {definition.scale_uv[0]}, y: {definition.scale_uv[1]}}}
        m_Offset: {{x: 0, y: 0}}
    - _BumpMap:
        m_Texture: {{fileID: 2800000, guid: {deterministic_guid(texture_paths['Normal'])}, type: 3}}
        m_Scale: {{x: {definition.scale_uv[0]}, y: {definition.scale_uv[1]}}}
        m_Offset: {{x: 0, y: 0}}
    - _MaskMap:
        m_Texture: {{fileID: 2800000, guid: {deterministic_guid(texture_paths['MaskMap'])}, type: 3}}
        m_Scale: {{x: {definition.scale_uv[0]}, y: {definition.scale_uv[1]}}}
        m_Offset: {{x: 0, y: 0}}
    m_Ints: []
    m_Floats:
    - _AlphaClip: 0
    - _Blend: 0
    - _BumpScale: {definition.normal_strength}
    - _Cull: 2
    - _Cutoff: 0.5
    - _Metallic: {definition.metallic}
    - _QueueOffset: 0
    - _ReceiveShadows: 1
    - _Smoothness: {definition.smoothness}
    - _Surface: 0
    - _WorkflowMode: 0
    m_Colors:
    - _BaseColor: {{r: {definition.albedo[0]}, g: {definition.albedo[1]}, b: {definition.albedo[2]}, a: 1}}
    - _Color: {{r: {definition.albedo[0]}, g: {definition.albedo[1]}, b: {definition.albedo[2]}, a: 1}}
    - _EmissionColor: {{r: 0, g: 0, b: 0, a: 1}}
    - _SpecColor: {{r: 0.2, g: 0.2, b: 0.2, a: 1}}
  m_BuildTextureStacks: []
"""
    material_path.write_text(yaml, encoding="utf-8")
    (MATERIALS / f"{definition.name}.mat.meta").write_text(
        MATERIAL_META.format(guid=deterministic_guid(material_path)), encoding="utf-8")

    for folder in (MATERIALS, TEXTURES, texture_dir):
        write_folder_meta(folder)

    return material_path


def write_folder_meta(folder: Path) -> None:
    meta = folder / ".meta"
    if meta.exists():
        return
    guid = deterministic_guid(folder) if folder != REPO_ROOT else "0" * 32
    meta.write_text(
        f"fileFormatVersion: 2\nguid: {guid}\nfolderAsset: yes\nDefaultImporter:\n"
        f"  externalObjects: {{}}\n  userData: \n  assetBundleName: \n  assetBundleVariant: \n",
        encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--res", type=int, default=2048, help="Texture resolution (power of two).")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    if args.res & (args.res - 1) != 0:
        print("--res must be a power of two.", file=sys.stderr)
        return 2

    MATERIALS.mkdir(parents=True, exist_ok=True)
    written = []
    for definition in MATERIALS_SET:
        path = write_material(definition, args.res)
        written.append(path)
        if not args.quiet:
            print(f"  {definition.name:42} {definition.pattern:11} {args.res}x{args.res}")

    total = sum(f.stat().st_size for f in TEXTURES.rglob("*.png"))
    print(f"Generated {len(written)} materials, {total / 1_048_576:.1f} MiB of texture data at {args.res}px.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
