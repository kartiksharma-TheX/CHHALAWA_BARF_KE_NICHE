# CHHALAWA BARF KE NICHE — build progress

**Generated:** 2026-12-11 · **Branch:** `arena/9ffb0bc0-chhalawa-barf-ke-niche` · **Overall gate:** GREEN
**Completion estimate:** 79 / 100 for the vertical slice (see §1b) · **G2 headless cases:** 58 / 58 pass

A vertical-slice Unity 6 / URP project for *Chhalawa Barf Ke Niche* — a first-person
snow-horror chapter set on the Devpani forest road — built headlessly, verified by executable
gates, without a Unity Editor in the loop.

> **Scope boundary:** 79/100 is the vertical-slice foundation only. The Phase 3 full-game world and
> 4–5 GB production assets are **0% produced**; current `Assets/` is about 52 MB. No padding or dummy
> files are used or planned. Android remains base APK + Addressables/Play Asset Delivery packs; Windows
> remains a full native build.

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
| uGUI settings view + installer | **Done, gated** | `G1-members` 1/1 (67 uGUI member links) |
| Evidence / clue flow hookup | **Done, executed** | 8 `ClueFlowTests` pass headlessly |
| NavMesh bake in scenes | **Not started** | — |

### Gate summary (current)

```
GREEN  G1-architecture    7 pass / 0 fail
GREEN  G1-static          7 pass / 0 fail
GREEN  G1-symbols         3 pass / 0 fail / 1 warn
GREEN  G1-assets          8 pass / 0 fail / 1 warn
GREEN  G1-members         1 pass / 0 fail
GREEN  G2-harness        58 pass / 0 fail / 0 deferred  (58 total)
```

The headless harness now executes all 58 discovered cases against translated production sources;
none are deferred. This includes the complete in-memory save contract suite. These are **Python
harness executions, not Unity Test Runner executions**, and do not prove C# compilation, Unity file
I/O, rendering, physics, NavMesh, or Android packaging.

Two of those 35 did not just pass — they caught product bugs. `ApplyLanguageAlsoSwitchesTheLocaleService`
exposed that `Apply()` silently discarded a view's direct write into `Staging` (the controller only
trusted its own dirty flag), and `BrokenJsonFailsWithAnErrorMessageRatherThanThrowing` exposed that
`TextTable.Parse` returned an empty table for unparseable JSON instead of `null`. Both are fixed in
the product, not worked around in the translator.

---

## 1b. Completion estimate: **79 / 100**

This is an effort-weighted estimate of the whole vertical slice, not a line count. The weighting is
deliberate: the parts a player actually touches carry the most weight, and "written but never run
inside Unity" is scored as partial, not done.

| # | Area | Weight | Done | Points | Why not higher |
| --- | --- | --- | --- | --- | --- |
| 1 | Project skeleton, 11 asmdefs, packages, layout | 5 | 100% | 5.0 | complete |
| 2 | Core services (settings, JSON, localisation, logging, events) | 11 | 92% | 10.1 | JSON-DOM subset; actual Unity file I/O is not exercised |
| 3 | Player movement kernel, gait, stamina, camera | 12 | 90% | 10.8 | 12 tests execute; no physics or collider play-test |
| 4 | Save/load system, 4 slots, envelope `Save/2` | 8 | 98% | 7.8 | 15/15 SaveTests execute against the in-memory backend; Unity filesystem backend remains unverified |
| 5 | UI: settings model + controller + uGUI view | 10 | 85% | 8.5 | view and installer built and member-gated; not rendered in Unity |
| 6 | Interaction & evidence/clue flow | 8 | 80% | 6.4 | 8 clue-flow tests execute against the real service; scene wiring unplayed |
| 7 | World composition z1–z4, streaming, zones | 9 | 60% | 5.4 | authored in data; nothing rendered or walked |
| 8 | AI stalker & tension director | 6 | 65% | 3.9 | tuning in code; NavMesh + play behaviour unverified |
| 9 | Narrative, dialogue, 123-key × 3-language content | 6 | 85% | 5.1 | table authored and tested; scene hookup partial |
| 10 | Procedural art, 27 assets, materials, shaders, URP config | 7 | 85% | 6.0 | generated + statically gated; never rendered |
| 11 | Test suite and verification gates | 9 | 100% | 9.0 | 58/58 headless harness cases execute; Unity Test Runner is still pending |
| 12 | Unity runtime verification (play, bake, build) | 9 | 10% | 0.9 | **no Unity Editor available in this environment** |
| | **Total** | **100** | | **79** | |

**In one line:** the vertical-slice code/content estimate is 79/100; all 58 harness cases now run,
but they execute translated Python rather than compiled C# in Unity. The full-game 4–5 GB content
production has not started. Unity compilation/build verification is the largest remaining vertical-
slice gap and cannot close here without an Editor/license-backed CI run.

---

## 2. What the gates actually prove — and do not

**Proven:**
* The 11 assemblies form an acyclic dependency graph matching the GDD layering, and every
  assembly reference resolves.
* Every C# file parses; preprocessor conditionals balance; no type is declared twice; no
  `UnityEngine` member outside a curated surface is used; no runtime assembly leaks `UnityEditor`.
* Every `using` resolves; every project type used is reachable through an assembly reference.
* 58 headless harness cases execute against translated production sources and pass (not Unity-compiled tests).

**Not proven — needs the Unity Editor:**
* Actual C# compilation, rendering, physics, NavMesh, addressables, shader compilation,
  on-device performance.
* Actual C# compilation, Unity Test Runner execution, and Unity filesystem backend behavior.

---

## 3a. This session: the clue/evidence flow now executes

`ClueFlowTests` (8 tests) went from "translates but every test skips" to 8/8 executing against the
real `ClueService` and `ProgressionState`. Each fix is a genuine semantic gap in the harness, not a
loosened test:

1. **Receiver types decide the collection operation.** `HashSet<T>.Add(x)` is an insert with a
   boolean result; `List<T>.Add(x)` is an append with none. The translator now records the declared
   type of every field *and* local and emits `CS_hash_add(set, x)` only for set receivers.
2. **Field initialisers run per instance.** `readonly HashSet<string> _flags = new HashSet<string>()`
   became a Python class attribute, shared by every object of the type — so a `ProgressionState`
   created in one test still held the clues discovered in the previous one. Collection initialisers
   are now emitted into `__init__`.
3. **Nested types are emitted and attached.** `GameLog.Channel.Player` is a static nested class;
   the declaration walker skipped over nested bodies and the member walker turned `Channel` into a
   property stub. Nested types are now translated and bound as `GameLog.Channel = Channel`.
4. **`params string[]` becomes `*args`**, so `Clue("id", flag, "prereq")` packs a single-element
   array instead of dropping the argument.
5. **`out _` is a discard**, occupying a tuple slot without binding an undefined `_`.
6. **Event fields are callable.** `Event?.Invoke(x)` translates to `(self.Event(x) if self.Event is
   not None else None)`; the delegate object now supports `__call__` so that shape works.
7. **A counter captured by a lambda advances.** `CS_post_local` writes through
   `PyFrame_LocalsToFast`; on CPython 3.11 a plain `f_locals` write is a snapshot and the counter
   stayed at zero, which made "raised exactly once" unreadable.

The gate was proven live, not just green: duplicating the `ClueDiscovered?.Invoke` line in the
product makes `DiscoveryIsAnnouncedExactlyOnce` fail as it should.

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

**Harness (G2): all 58 cases execute headlessly (0 deferred).** The save tests use the in-memory
backend and the radio/localisation cases run through the Python translator. This closes the known
headless-translator gap; it does not substitute for Unity Test Runner or the real file-backed backend.

**Product (in priority order):**
1. NavMesh bake in the four scenes — blocks any believable stalker test.
2. Unity runtime verification, once an editor is available: compile, play, bake, build.
3. Phase 3 content (chapters 2–4) — **must not start** until Phase 1–2 gates are fully green.

**Reports:** `CHHALAWA_PROGRESS.md` (this file) and `Gates/report.md` (per-test detail).

---

## 5. Reproduce

```bash
python3 Tools/gates/run_all.py          # all gates -> Gates/report.json + Gates/report.md
python3 Tools/gates/harness/runner.py   # G2 alone, per-test PASS/SKIP lines
python3 Tools/content/author_ch01.py    # regenerate the 123-key x 3-language table
```

No Unity Editor, no C# compiler and no `.NET` toolchain are required for any of the above.
