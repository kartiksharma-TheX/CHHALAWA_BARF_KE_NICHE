# Chhalawa gate report

Generated: 2026-12-14T00:39:06Z
Overall: **GREEN**

| Gate | Status | Pass | Fail | Warn | Skip |
| --- | --- | --- | --- | --- | --- |
| G1-architecture | GREEN | 7 | 0 | 0 | 0 |
| G1-static | GREEN | 7 | 0 | 0 | 0 |
| G1-symbols | GREEN | 3 | 0 | 1 | 0 |
| G1-assets | GREEN | 10 | 0 | 1 | 0 |
| G1-members | GREEN | 1 | 0 | 0 | 0 |
| G2-translator | GREEN | 10 | 0 | 0 | 0 |
| G2-harness | GREEN | 50 | 0 | 0 | 0 |

## What these gates do and do not prove
- **G1-architecture** proves the 11 assemblies form an acyclic dependency graph that matches the GDD layering, and that every assembly reference resolves to a declared asmdef or package.
- **G1-static** proves every C# file parses, preprocessor conditionals balance, no type is declared twice, no UnityEngine member outside the curated surface is used, no runtime assembly leaks UnityEditor, and no NotImplemented placeholders ship.
- **G1-symbols** proves every `using` resolves, every project type used is reachable through an assembly reference, and every declared base type/interface exists.
- **G1-assets** proves every asset on disk has its `.meta` with the path-derived GUID, every reference in the generated YAML resolves, and the chapter's trilingual text table and dialogue graph are complete.
- **G1-members** proves every member the runtime surface exposes is declared, so an API drift fails here rather than in the Unity Editor.
- **G2-translator** locks the C# -> Python translator's historically fragile shapes (loop steps, dual indexers, reflection rewrites, `out` parsing) with exact-output regression cases.
- **G2-harness** executes every EditMode NUnit test headlessly against the real production sources. Tests that need Unity are reported as deferred, never as passing; at least 50 tests must pass (a raise-only floor).
- **Not proven here:** actual Unity compilation, rendering, physics, NavMesh, addressables, shader compilation and on-device performance. Those require the Unity Editor and are listed as remaining work.
