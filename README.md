# CHHALAWA_BARF_KE_NICHE

Chhalawa: Barf Ke Niche — a first-person winter mystery built chapter by chapter with a
zero-placeholder rule: every asset, text and test in the repo is real, reviewable and
regenerable without the Unity Editor.

## Layout

| Path | What lives there |
| --- | --- |
| `Assets/_Project/` | The Unity project: scripts (`Scripts/`), chapter content (`Content/`), generated prefabs/scenes (`Prefabs/`, `Scenes/`), tests (`Tests/`). |
| `Tools/gates/` | The verification gates — pure Python, no Unity, no .NET. |
| `Tools/unity_assets/` | Deterministic generator for prefabs, URP settings, zone scenes, the ZoneAssetRegistry and every `.meta`. |
| `Tools/content/` | `author_ch01.py` — the trilingual text table and dialogue graph, authored as data. |
| `Tools/art_pipeline/` | Mesh/material generation for the environment art. |
| `Gates/` | Committed gate report (`report.json` + `report.md`) so results are reviewable without re-running. |

## Gates

```bash
pip install -r requirements.txt   # PyYAML (the only gate dependency)
python3 Tools/gates/run_all.py    # every gate -> Gates/report.json + Gates/report.md
```

| Gate | Proves |
| --- | --- |
| `G1-architecture` | The assembly graph is acyclic and matches the GDD layering. |
| `G1-static` | Every C# file parses, no duplicate types, no UnityEditor leaks, no `NotImplemented` placeholders. |
| `G1-symbols` | Every `using` resolves and every referenced type is reachable. |
| `G1-assets` | Every asset has its path-derived `.meta`, every YAML reference resolves, the chapter content is complete in all three languages. |
| `G1-members` | The declared runtime surface matches what the code exposes. |
| `G2-translator` | Exact-output locks on the C# → Python translator's fragile shapes. |
| `G2-harness` | Every EditMode test runs headlessly against the real production sources, with a raise-only floor of `MIN_HEADLESS_PASSES`. |

Exit code 0 means every gate is green. `G2-harness` also prints per-test `PASS`/`FAIL` lines:

```bash
python3 Tools/gates/harness/runner.py      # the suite alone
python3 Tools/gates/harness/selftest.py    # the translator locks alone
python3 Tools/content/author_ch01.py       # regenerate the 123-key x 3-language table
```

No Unity Editor, no C# compiler and no `.NET` toolchain are required for any of the above.
CI runs the same command on every push (`.github/workflows/gates.yml`).

## Unity-side work (needs the editor)

Everything above runs headlessly. Four things are *authored* as text and need a licensed
Unity 6000.3 editor only to execute:

| Item | How |
| --- | --- |
| **Android APK (10+, API 29)** | `Chhalawa/Build/Android APK` menu, or `Unity -batchmode -quit -projectPath . -executeMethod Chhalawa.EditorTools.AndroidBuild.PerformBuild` → `Builds/chhalawa-barf-ke-niche.apk` |
| **Android APK from your phone** (no computer) | Actions → **Build Android APK** → run the workflow → download the `chhalawa-barf-ke-niche-apk` artifact |
| NavMesh bake (4 zone scenes) | `Chhalawa/World/Bake NavMesh Surfaces` menu, or `Unity -batchmode -executeMethod Chhalawa.EditorTools.NavMeshBaker.BakeBatch` |
| Full editor validation | `Chhalawa/Validation/Run Full Validation` (`BuildValidation.RunBatch` for CI) |
| Addressables group setup | pending — the validation reports it instead of crashing |
| uGUI settings view, evidence flow, PlayMode run | feature work, see `CHHALAWA_PROGRESS.md` |

`ProjectSettings/` ships with the four zone scenes in the build list, the authored layer
names, the generated URP asset as the default pipeline, Linear colour space and both input
handlers. The APK configuration is locked by the `G1-assets/android-config` gate: **minSdk 29
(Android 10+)**, ARMv7+ARM64, IL2CPP, managed stripping disabled (the settings copy uses
reflection), landscape, and the Android URP asset (0.85x scale, 2x MSAA) selected at build
time. The editor build needs Unity **6000.3.30f1** with *Android Build Support* (IL2CPP +
SDK/NDK/JDK open via *Unity Hub → Install Modules*); the signed `.apk` lands in `Builds/`.

Building the APK requires the Unity Editor itself — it cannot be produced inside the
headless gate sandbox (no Unity download/license there). Everything else about the build is
verified headlessly. If you have **no computer at all**, use the CI path below: a
GitHub-hosted runner runs the real Unity editor and hands you the APK.

### No computer? Build the APK from your phone

The **Build Android APK** workflow builds the exact same APK (same
`AndroidBuild.PerformBuild` method) on a GitHub-hosted runner — only a phone browser is
needed. One-time setup:

1. Create a **free Unity account** at [id.unity.com](https://id.unity.com) (email + password).
   Do **not** enable two-factor authentication on it — headless CI activation cannot answer 2FA.
2. In this repo: **Settings → Secrets and variables → Actions → New repository secret**, add both:
   - `UNITY_EMAIL` — the Unity account email
   - `UNITY_PASSWORD` — the Unity account password
3. Make sure the workflow file is on `main` (GitHub only lists workflows from the default
   branch).

Then, for every build:

1. **Actions → Build Android APK → Run workflow** (branch `main`) → **Run workflow**.
2. Wait (~20–40 min the first time — it pulls a ~9 GB Unity editor image; later runs are
   faster thanks to the `Library` cache).
3. Open the finished run → **Artifacts → `chhalawa-barf-ke-niche-apk`** → download the zip →
   open it → tap `chhalawa-barf-ke-niche.apk` → **Install** (allow "Install unknown apps"
   for your browser/Files when asked).

Notes: builds run one at a time so the single free Unity Personal seat is never
double-booked, and the seat is released automatically when the run ends. The APK is
debug-signed and targets Android 10+ (API 29), ARMv7+ARM64.

## Status

See `CHHALAWA_PROGRESS.md` for the current state, what the gates do and do not prove, and
what is left (Unity-side work: uGUI view, NavMesh bake, final report).
