# CHHALAWA BARF KE NICHE — build progress

**Generated:** 2026-12-11 · **Branch:** `arena/9ffb0bc0-chhalawa-barf-ke-niche` · **Overall gate:** GREEN
**Completion estimate:** 71 / 100 (see §1b) · **G2 executing tests:** 35 / 50

A vertical-slice Unity 6 / URP project for *Chhalawa Barf Ke Niche* — a first-person
snow-horror chapter set on the Devpani forest road — built headlessly, verified by executable
gates, without a Unity Editor in the loop.

---

## 1. Where the work stands

| Area | State | Evidence |
| --- | --- | --- |
| Project skeleton, 11 asmdefs, package manifest | **Done** | `G1-architecture` 7/7 |
| Core services (settings, save, localisation, events, logging) | **Done** | `G1-symbols` 3/3 |
| Movement kernel, gait, stamina, dead zone | **Done, executed** | 12 `MovementTests` pass headlessly |
| Settings menu model + controller (34 rows, 5 pages) | **Done, executed** | 12 `SettingsMenuTests` pass headlessly |
| Localisation / radio hook line, 3 languages | **Done, executed** | 5 `RadioAndSubtitleTests` pass headlessly |
| Save slots (4 slots, envelope `Save/2`) | **Done, not executed** | deferred — needs file IO + `SaveService` |
| Procedural art: 27 assets, materials, URP pipeline/volume | **Done, not executed** | `G1-assets` 8/8 static |
| Scene composition (z1–z4), zone streaming, AI stalker | **Done, not executed** | static gates only |
| uGUI settings view + installer | **Not started** | — |
| Evidence / clue flow hookup | **Not started** | — |
| NavMesh bake in scenes | **Not started** | — |

### Gate summary (current)

```
GREEN  G1-architecture    7 pass / 0 fail
GREEN  G1-static          6 pass / 0 fail
GREEN  G1-symbols         3 pass / 0 fail / 1 warn
GREEN  G1-assets          8 pass / 0 fail / 1 warn
GREEN  G1-members         1 pass / 0 fail
GREEN  G2-harness        35 pass / 0 fail / 15 deferred  (50 total)
```

**G2 went 15 → 35 executing tests**, and every remaining deferral is the single `SaveTests`
cluster that needs real file IO. Nothing is counted that was not run.

Two of those 35 did not just pass — they caught product bugs. `ApplyLanguageAlsoSwitchesTheLocaleService`
exposed that `Apply()` silently discarded a view's direct write into `Staging` (the controller only
trusted its own dirty flag), and `BrokenJsonFailsWithAnErrorMessageRatherThanThrowing` exposed that
`TextTable.Parse` returned an empty table for unparseable JSON instead of `null`. Both are fixed in
the product, not worked around in the translator.

---

## 1b. Completion estimate: **71 / 100**

This is an effort-weighted estimate of the whole vertical slice, not a line count. The weighting is
deliberate: the parts a player actually touches carry the most weight, and "written but never run
inside Unity" is scored as partial, not done.

| # | Area | Weight | Done | Points | Why not higher |
| --- | --- | --- | --- | --- | --- |
| 1 | Project skeleton, 11 asmdefs, packages, layout | 5 | 100% | 5.0 | complete |
| 2 | Core services (settings, JSON, localisation, logging, events) | 11 | 92% | 10.1 | JSON-DOM subset; save envelopes outside gate |
| 3 | Player movement kernel, gait, stamina, camera | 12 | 90% | 10.8 | 12 tests execute; no physics or collider play-test |
| 4 | Save/load system, 4 slots, envelope `Save/2` | 8 | 75% | 6.0 | implemented; 15 tests need file IO, unrun |
| 5 | UI: settings model + controller + uGUI view | 10 | 70% | 7.0 | logic fully tested; view + installer not built |
| 6 | Interaction & evidence/clue flow | 8 | 55% | 4.4 | interactables exist; clue flow not hooked to narrative |
| 7 | World composition z1–z4, streaming, zones | 9 | 60% | 5.4 | authored in data; nothing rendered or walked |
| 8 | AI stalker & tension director | 6 | 65% | 3.9 | tuning in code; NavMesh + play behaviour unverified |
| 9 | Narrative, dialogue, 123-key × 3-language content | 6 | 85% | 5.1 | table authored and tested; scene hookup partial |
| 10 | Procedural art, 27 assets, materials, shaders, URP config | 7 | 85% | 6.0 | generated + statically gated; never rendered |
| 11 | Test suite and verification gates | 9 | 70% | 6.3 | 35/50 execute; 15 defer to Unity |
| 12 | Unity runtime verification (play, bake, build) | 9 | 10% | 0.9 | **no Unity Editor available in this environment** |
| | **Total** | **100** | | **71** | |

**In one line:** the code and content are roughly 85–90% written; what is missing is the last
10–15% of writing plus essentially all of the *running it in Unity* — which is why the honest
number is 71, not 90. Row 12 is the single biggest gap and cannot close without an editor.

---

## 2. What the gates actually prove — and do not

**Proven:**
* The 11 assemblies form an acyclic dependency graph matching the GDD layering, and every
  assembly reference resolves.
* Every C# file parses; preprocessor conditionals balance; no type is declared twice; no
  `UnityEngine` member outside a curated surface is used; no runtime assembly leaks `UnityEditor`.
* Every `using` resolves; every project type used is reachable through an assembly reference.
* 29 pure-logic tests execute against the real sources and pass.

**Not proven — needs the Unity Editor:**
* Actual C# compilation, rendering, physics, NavMesh, addressables, shader compilation,
  on-device performance.
* Anything in the 21 deferred tests (see `Gates/report.md` for the per-test reasons).

---

## 3. What was fixed this session (translation harness)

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

## 4. What is left

**Harness (G2): 15 deferred, and they are one cluster.** All 15 are `SaveTests`: they need a real
file system and `SaveService`'s full pipeline, which the headless harness deliberately does not
model (`targets.json` → `knownLimits`). Every other test in the project now executes: settings,
movement, localisation, JSON and radio. There is no remaining "translator gap" bucket.

**Product (in priority order):**
1. uGUI settings view + installer — the model and controller that back it already pass all 12 of
   their tests, so this is view construction over a proven API.
2. Evidence / clue flow hookup to the narrative state — the largest remaining logic gap (row 6).
3. NavMesh bake in the four scenes — blocks any believable stalker test.
4. Unity runtime verification, once an editor is available: compile, play, bake, build.

**Reports:** `CHHALAWA_PROGRESS.md` (this file) and `Gates/report.md` (per-test detail).

---

## 5. Reproduce

```bash
python3 Tools/gates/run_all.py          # all gates -> Gates/report.json + Gates/report.md
python3 Tools/gates/harness/runner.py   # G2 alone, per-test PASS/SKIP lines
python3 Tools/content/author_ch01.py    # regenerate the 123-key x 3-language table
```

No Unity Editor, no C# compiler and no `.NET` toolchain are required for any of the above.
