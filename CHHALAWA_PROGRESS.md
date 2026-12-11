# CHHALAWA BARF KE NICHE — build progress

**Generated:** 2026-12-11 · **Branch:** `arena/9ffb0bc0-chhalawa-barf-ke-niche` · **Overall gate:** GREEN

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
GREEN  G2-harness        29 pass / 0 fail / 21 deferred  (50 total)
```

**G2 went 15 → 29 executing tests this session.** Every one of those 29 runs real production C#
translated to Python and executed; nothing is counted that was not run.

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

**Harness (G2):** 21 deferred. The remaining reasons are narrow: `MidpointRounding`,
`System.Math`, `FocusedRow`/`SettingsChanged` property-access translation, one float-index bug,
and the `SaveTests` cluster that needs file IO plus `SaveService`. Each is a translator gap, not
a test to weaken.

**Product:**
* uGUI settings view + installer (the model and controller logic already pass their tests).
* Evidence / clue flow hookup to the narrative state.
* NavMesh bake in the four scenes.
* Final report.

---

## 5. Reproduce

```bash
python3 Tools/gates/run_all.py          # all gates -> Gates/report.json + Gates/report.md
python3 Tools/gates/harness/runner.py   # G2 alone, per-test PASS/SKIP lines
python3 Tools/content/author_ch01.py    # regenerate the 123-key x 3-language table
```

No Unity Editor, no C# compiler and no `.NET` toolchain are required for any of the above.
