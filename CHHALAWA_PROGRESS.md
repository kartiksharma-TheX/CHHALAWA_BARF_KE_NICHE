# CHHALAWA BARF KE NICHE — build progress

**Generated:** 2026-12-13 · **Branch:** `arena/7c33ba0f-chhalawa-barf-ke-niche` · **Overall gate:** GREEN

A vertical-slice Unity 6 / URP project for *Chhalawa Barf Ke Niche* — a first-person
snow-horror chapter set on the Devpani forest road — built headlessly, verified by executable
gates, without a Unity Editor in the loop.

---

## 1. Where the work stands

| Area | State | Evidence |
| --- | --- | --- |
| Project skeleton, 11 asmdefs, package manifest | **Done** | `G1-architecture` 7/7 |
| Core services (settings, save, localisation, events, logging) | **Done** | `G1-symbols` 3/3 |
| Movement kernel, gait, stamina, dead zone | **Done, executed** | 14 `MovementTests` pass headlessly |
| Settings menu model + controller (34 rows, 5 pages) | **Done, executed** | 16 `SettingsMenuTests` pass headlessly |
| Localisation / radio hook line, 3 languages | **Done, executed** | 5 `RadioAndSubtitleTests` pass headlessly |
| Save slots (4 slots, envelope `v=2`) | **Done, executed** | 15 `SaveTests` pass headlessly |
| ZoneAssetRegistry + generated zone scenes | **Done** | `Tools/unity_assets/generate_assets.py` writes the asset the scenes reference |
| Every `.meta` present, path-derived GUIDs | **Done** | `G1-assets` 8/8 static; 0 missing / 0 misplaced metas |
| Procedural art: 27 assets, materials, URP pipeline/volume | **Done, executed** | `G1-assets` 8/8 static |
| Scene composition (z1–z4), zone streaming, AI stalker | **Done, not executed** | static gates only |
| uGUI settings view + installer | **Not started** | — |
| Evidence / clue flow hookup | **Not started** | — |
| NavMesh bake in scenes | **Not started** | — |

### Gate summary (current)

```
GREEN  G1-architecture    7 pass / 0 fail / 0 warn / 0 skip
GREEN  G1-static          7 pass / 0 fail / 0 warn / 0 skip
GREEN  G1-symbols         3 pass / 0 fail / 1 warn  / 0 skip
GREEN  G1-assets         10 pass / 0 fail / 1 warn  / 0 skip
GREEN  G1-members         1 pass / 0 fail / 0 warn  / 0 skip
GREEN  G2-translator     10 pass / 0 fail / 0 warn  / 0 skip
GREEN  G2-harness        50 pass / 0 fail / 0 warn  / 0 skip
```

**G2 went 15 → 29 → 50 executing tests.** Every one of the 50 runs real production C#
translated to Python and executed; nothing is counted that was not run, and nothing is
deferred. `MIN_HEADLESS_PASSES = 50` in `Tools/gates/run_all.py` is a raise-only floor: a run
that silently defers or drops a test turns the gate red.

---

## 2. What the gates actually prove — and do not

**Proven:**
* The 11 assemblies form an acyclic dependency graph matching the GDD layering, and every
  assembly reference resolves.
* Every C# file parses; preprocessor conditionals balance; no type is declared twice; no
  `UnityEngine` member outside a curated surface is used; no runtime assembly leaks
  `UnityEditor`; no `NotImplemented` placeholders ship.
* Every `using` resolves; every project type used is reachable through an assembly reference.
* Every asset on disk has its path-derived `.meta`; every generated YAML reference resolves;
  the chapter's trilingual text table and dialogue graph are complete (3 languages × keys ×
  links).
* **50 of 50 EditMode tests execute headlessly against the real sources and pass**, under
  different `PYTHONHASHSEED` values (verified identical for seeds 12345 / 54321 / 0–7).
* The translator itself is locked by 10 exact-output regression cases (`G2-translator`).

**Not proven — needs the Unity Editor:**
* Actual C# compilation, rendering, physics, NavMesh, addressables, shader compilation,
  on-device performance.
* PlayMode behaviour (the PlayMode assembly exists; its tests are Unity-side).

---

## 3. What was fixed in the earlier harness sessions (history)

The G2 harness runs NUnit tests by translating C# to Python. Closing the gap from 15 to 29 meant
teaching the translator real C# semantics, not loosening the tests:

1. **`out` parameters as tuples.** `M(a, out v)` → `((t := M(a)), (v := t[1]), t[0])[2]`, and the
   callee returns `(value, out…)`. Multiple `out` parameters handled in declaration order.
2. **`Dictionary.TryGetValue(k, out v)`** → one Python dict lookup with `None` as the "absent"
   signal, ordered before the generic out-call rewrite so a plain dict lookup is not mistaken for
   a sibling method.
3. **`#if UNITY_EDITOR` blocks are stripped**, exactly as a non-editor build compiles them.
4. **Strings are opaque.** The `ref`/`out`/`in` modifier strip used to eat the word "in" inside
   test fixtures and localisation strings, silently corrupting every English subtitle.
5. **Postfix `++`/`--` as a value** now advances the counter (`CS_post`), which fixed an infinite
   loop in the JSON parser.
6. **Static-field scan rewritten.** A regex cannot find `static readonly Dictionary<A, B> x = …`;
   the scanner now walks balanced generics and treats `const` as static (it is, in C#).
7. **The module-level static export no longer leaks data attributes.** A translated
   `static SettingRow Row(...)` also emits `Row = None`; exporting that shadowed the method and
   turned every `Row(...)` call into `'NoneType' object is not callable`.
8. **NUnit surface**: `StringAssert.Contains/DoesNotContain`,
   `Assert.IsEmpty/IsNotEmpty/Contains/DoesNotContain`.
9. **A real correctness bug: the harness was nondeterministic.** Source discovery walked a `set`,
   so `PYTHONHASHSEED` changed the translation order, and the order changed whether a test passed
   — 22 or 23 of 50 depending on the run. Sources are now collected deterministically; verified
   identical for seeds 0–7. Two latent bugs that the nondeterminism had been hiding were fixed
   with it (a chained constructor emitted `def __init__(selfmessage=None)`, and `_sig` dropped
   `self` when a parameter list was empty).

---

## 4. This round: the nine-finding review, 29 → 50

**Baseline (start of the round):** `G2-harness` was **29 passed / 21 deferred (50 total)** —
only the pure-logic tests executed; the `SaveTests` cluster (file IO + `SaveService`), the
settings-menu interaction tests and the movement integration tests were all deferred, and the
`SettingsMenuTests`/`SaveTests`/`MovementTests` files could not even translate. A review of the
harness produced **nine findings, all actionable**, in three groups:

* **Translator gaps (the bulk):** `for` steps dropped on the `continue` path (an infinite loop),
  dual C# indexers collapsed to one Python `__getitem__`, instance fields emitted as class
  attributes (shared mutable state leaking between tests), `typeof(X).GetFields()` /
  `ReferenceEquals` / `nameof` unhandled, `Substring`/`Count`/`Length` on indexed receivers,
  `Math.Round(x, MidpointRounding.X)`, string-op callee renames, `ContainsKey`, `Split`,
  `StringComparison` arguments, expression-bodied constructors, generic method names, `event`
  declaration order, block-bodied properties, `out` rewriting that fired on English prose, and
  the `DateTimeOffset` clock (the `Quarantine` test's `_clock()`).
* **Runtime shim gaps:** `DateTimeOffset.UtcNow.ToUnixTimeSeconds`, `Mathf.Sign` int semantics,
  `_FieldInfo` reflection over a class's fields.
* **Repository/asset hygiene:** `ZoneAssetRegistry.asset` missing while every generated scene
  references it (guid `b2ce5176934bd7188f0eb0e14a31843c`), 25 missing file `.meta`s, 53 missing
  folder `.meta`s, 7 folder metas written *inside* the folder (`X/.meta` instead of `X.meta`),
  no `requirements.txt`, no CI workflow, no README beyond a title line, a stale
  `run_gates.py` docstring reference, a stale `G1-content` reference (the gate is `G1-assets`),
  an orphan `Tools/Gates/` report, a duplicate `"Math"` key silently shadowing `Mathf` with the
  Python `math` module, a write-only `assertions.failures` list, and a conflated
  `check_static` marker counter.

**Test-side fixes (the tests themselves were wrong, not the product):**

* `SaveFromANewerBuildIsRejectedRatherThanMisread` asserted a `"v":1` payload pattern, but the
  envelope header is `v=<data.version>` (= 2) and `TryReadFile` rejects
  `envelopeVersion > CurrentVersion` — the test now rewrites `v=2` → `v=99`.
* `EditsAreStagedUntilApplied` and `ApplyLanguageAlsoSwitchesTheLocaleService` wrote staging
  values through a bare `SettingRow.SetValue`, which has no back-reference to the controller, so
  the dirty flag could never be set and `Apply()` was a no-op (in Unity as much as in the
  harness). Both now stage through the controller's public editing API
  (`MoveRow` + `SetFocusedValue` / `StepFocused`).

**Result:** **50 passed / 0 failed / 0 errors / 0 deferred**, deterministic across hash seeds,
plus the new `G2-translator` selftest (10 locks) and the raise-only `MIN_HEADLESS_PASSES = 50`
floor. Every gate is green and `Gates/report.json` + `Gates/report.md` are regenerated.

### Unity-editor-side defects (found by research, fixed as text)

The gates cannot open Unity, so the editor-side surface was audited against Unity's own
documentation and package sources (Unity-Technologies/Graphics, needle-mirror ai.navigation on
GitHub). Four defect classes were real and are now fixed:

1. **Class/file-name binding.** Unity binds MonoBehaviour/ScriptableObject classes by file
   name; a mismatch cannot be attached and a created asset's Script field reads
   `None (Mono Script)` (Unity issue tracker, by design). `ZoneAssetRegistry` lived inside
   `LevelBuilder.cs` while four runtime components sat in sibling files — all five concrete
   classes now live in matching files (`ZoneAssetRegistry.cs`, `SurfaceTag.cs`,
   `ClockTicker.cs`, `ZoneRuntime.cs`, `ReverbZoneTrigger.cs`; the abstract `EventBehaviour`
   is exempt). New `G1-static/script-filenames` check locks this.
2. **Missing `m_Script` on every generated ScriptableObject.** The URP pipeline/renderer
   assets, both volume profiles and (through them) the whole render-pipeline setup had zero
   `m_Script` lines — Unity would load them as missing scripts. The real package MonoScript
   guids were read from Unity's repositories and emitted; the volume profiles were rewritten
   to the real multi-doc `VolumeProfile` shape (one component doc per override, parameter
   names and order taken from Unity's `Runtime/Overrides/*.cs`), and every zone scene now
   carries a global `Volume` bound to its profile (Dhaba gets the interior profile, the other
   zones the snow one). New `G1-assets/script-bindings` check locks this (27 documents).
3. **`ProjectSettings/` was empty.** Authored `TagManager.asset` (the 11 layers `LayerIds`
   declares), `EditorBuildSettings.asset` (the four zone scenes, path-derived guids),
   `GraphicsSettings.asset` (default pipeline = the generated Windows URP asset) and a
   minimal `PlayerSettings.asset` (Linear colour space, both input handlers for the
   Input System package).
4. **Editor-only workflows.** `NavMeshBaker` gives the missing bake a one-command path
   (`Chhalawa/World/Bake NavMesh Surfaces`, or `-executeMethod
   Chhalawa.EditorTools.NavMeshBaker.BakeBatch` on licensed CI); the Addressables validation
   no longer throws when the folder is absent — it reports the pending setup cleanly.

---

## 5. What is left

**Product (all Unity-side — needs a licensed Unity 6000.3 editor):**
* **Android APK:** `Chhalawa/Build/Android APK` (or the `-executeMethod
  Chhalawa.EditorTools.AndroidBuild.PerformBuild` batch entry) produces
  `Builds/chhalawa-barf-ke-niche.apk` — minSdk 29 (Android 10+), ARMv7+ARM64, IL2CPP,
  **phone-only CI path:** `.github/workflows/android-apk.yml` (Actions → Build Android APK)
  needs only the `UNITY_EMAIL` + `UNITY_PASSWORD` repo secrets (free Unity account, no 2FA) —
  game-ci personal licensing via the licensing client, no .ulf file (Unity removed manual
  Personal activation) — and uploads `chhalawa-barf-ke-niche-apk` as an artifact.
  landscape, Android URP asset; locked by `G1-assets/android-config`. Needs Unity 6000.3.30f1
  with Android Build Support — the binary itself cannot be produced in the headless sandbox.
* Open the project once and run `Chhalawa/World/Bake NavMesh Surfaces` (or the batch entry
  point), then `Chhalawa/Validation/Run Full Validation` — the bake and the Addressables
  group setup are the two checks that intentionally still fail until done in the editor.
* uGUI settings view + installer (the model and controller logic already pass their tests).
* Evidence / clue flow hookup to the narrative state.
* PlayMode tests (assembly exists; run in the editor) and an actual compile/render pass —
  the gates parse and execute the code but cannot replace Unity's compiler.
* Final report.

---

## 6. Reproduce

```bash
pip install -r requirements.txt      # PyYAML — the gates' only third-party dependency
python3 Tools/gates/run_all.py       # all gates -> Gates/report.json + Gates/report.md
python3 Tools/gates/harness/runner.py        # G2 alone, per-test PASS/FAIL lines
python3 Tools/gates/harness/selftest.py      # translator regression locks alone
python3 Tools/content/author_ch01.py         # regenerate the 123-key x 3-language table
python3 Tools/unity_assets/generate_assets.py  # regenerate prefabs, scenes, registry, metas
```

No Unity Editor, no C# compiler and no `.NET` toolchain are required for any of the above.
CI runs the same `run_all.py` on every push (`.github/workflows/gates.yml`).
