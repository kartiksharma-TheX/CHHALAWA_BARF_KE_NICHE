# Chhalawa Barf Ke Niche — 4–5 GB delivery plan

**Status:** plan only. Phase 3 (world & asset production) has **not** started, because the rule set at
the start of this project is *Phase 3+ does not begin until Phase 1–2 gates are 100% green*. The gate
is green (0 failures) but G2 still has 10 deferred tests and no Unity Editor has ever compiled the
project, so Phase 1–2 is not *100%* green yet. This document fixes the packaging strategy in place so
that Phase 3 does not have to re-litigate it.

---

## 1. Where the size comes from — real content only

No padding. Every gigabyte is a file a player or the renderer actually reads. The target is
**4–5 GB of shipping content**, split roughly as follows (final numbers depend on compression and
texture settings chosen in Phase 3):

| Bucket | Content | Est. size |
| --- | --- | --- |
| Textures | 2K/4K PBR sets (Albedo, Normal, Roughness/AO packed, plus MaskMap) for Kath-Kuni timber, stone, slate roof, snow, ice, deodar bark, fabric, metal | ~1.4–1.8 GB |
| Meshes | Kath-Kuni mansion modules, dhaba kit, bus wreck, landslide, deodar LOD chains, props, Stalker body | ~0.8–1.1 GB |
| Terrain & streaming | 1.5 km² Devpani terrain, splat layers, heightmaps, occlusion data | ~0.3–0.5 GB |
| Animation | Rigged character clips: player body, Bhim Chacha, Chhalawa Stalker, plus timeline sequences | ~0.2–0.3 GB |
| Audio | Full Hindi/Pahadi voiceover for 4 chapters, spatial foley, ambience beds, radio beds | ~0.6–0.9 GB |
| Scenes & lightmaps | 4 chapter scenes, baked lightmaps and reflection probes | ~0.3–0.5 GB |
| **Total** | | **~3.6–5.1 GB** |

If the sum lands under 4 GB the answer is *more real content* (higher-resolution texel density, more
LOD variants, more recorded voice lines) — never filler files.

---

## 2. Android delivery: base APK + asset packs (mandatory)

A single Android `.apk` cannot carry 4–5 GB: the APK/ZIP container format caps an entry at 2 GB and
Play rejects oversized APKs long before that. The Android release is therefore:

| Artifact | Contents | Est. size |
| --- | --- | --- |
| `chhalawa-base.apk` | Code, first scene, boot UI, input, shaders, minimised boot assets | 150–300 MB |
| `chhalawa-ch01.assetpack` (install-time) | Chapter 1 textures, meshes, audio | ~1.0–1.2 GB |
| `chhalawa-ch02..ch04.assetpack` (fast-follow) | Later chapters | ~2.4–3.0 GB |
| `chhalawa-shared.assetpack` (install-time) | Shared deodar/stone/snow libraries, fonts, VO banks | ~0.4–0.6 GB |

Implementation: **Play Asset Delivery** via Unity Addressables, with the pack split expressed as
Addressable groups tagged for install-time vs fast-follow. The base APK must boot to the main menu
with *only* the base pack installed; every chapter scene is loaded through an Addressable reference,
never a hard scene-list entry.

Windows x64 stays a single native build of the full 4–5 GB — no split.

---

## 3. What must be true before Phase 3 starts

1. `python3 Tools/gates/run_all.py` → **0 failures** (currently true) **and** G2 defers nothing that a
   headless run could execute (currently 10 `SaveTests` still defer).
2. A real Unity 6000.3 CI job compiles the project and produces a green Android APK. This has never
   happened: there is no editor in this environment, and no `.github/workflows` job has ever run.
   Phase 3 asset work against an uncompiled project would be guessing.
3. NavMesh bake is present in the four scenes, so the stalker has a navigable surface.

Item 2 is the gate that matters. Until CI can build, producing 4–5 GB of content is unverifiable
work — it could not be loaded, measured, or shipped.

---

## 4. CI shape (to be added when the editor licence is available)

```
unity-ci (ubuntu, game-ci/unity-builder@v4):
  - projectVersion 6000.3.30f1, targetPlatform Android, buildMethod Chhalawa.EditorTools.BuildValidation
  - post: run Tools/gates/run_all.py (static gates), then the Unity edit-mode test runner
  - artifacts: chhalawa-base.apk, TestResults.xml
```

The editor licence (`UNITY_LICENSE`) is a repository secret and is not present; the workflow file is
deliberately not committed until it can be proven to run, so the repository never shows a red CI badge
for a job that was never exercised.
