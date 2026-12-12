# Chhalawa gate report

Generated: 2026-12-12T04:06:49Z
Overall: **GREEN**

| Gate | Status | Pass | Fail | Warn | Skip |
| --- | --- | --- | --- | --- | --- |
| G1-architecture | GREEN | 7 | 0 | 0 | 0 |
| G1-static | GREEN | 7 | 0 | 0 | 0 |
| G1-symbols | GREEN | 3 | 0 | 1 | 0 |
| G1-assets | GREEN | 8 | 0 | 1 | 0 |
| G1-members | GREEN | 1 | 0 | 0 | 0 |
| G2-harness | GREEN | 43 | 0 | 0 | 15 |

## What these gates do and do not prove
- **G1-architecture** proves the 11 assemblies form an acyclic dependency graph that matches the GDD layering, and that every assembly reference resolves to a declared asmdef or package.
- **G1-static** proves every C# file parses, preprocessor conditionals balance, no type is declared twice, no UnityEngine member outside the curated surface is used, and no runtime assembly leaks UnityEditor.
- **G1-symbols** proves every `using` resolves, every project type used is reachable through an assembly reference, and every declared base type/interface exists.
- **G2-harness** executes the pure-logic NUnit tests (movement kernel, gait, dead zone, stamina) headlessly against the real production sources. Tests that need Unity are reported as deferred, never as passing.
- **Not proven here:** actual Unity compilation, rendering, physics, NavMesh, addressables, shader compilation and on-device performance. Those require the Unity Editor and are listed as remaining work.
