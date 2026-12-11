# URP quality targets

| Feature | Android (ARM64) | Windows (x64) |
| --- | --- | --- |
| Render scale | 0.85 | 1.00 |
| MSAA | 2x | 4x |
| Main light shadowmap | 1024 | 2048 |
| Additional lights per object | 4 | 8 |
| Shadow distance | 35 m | 70 m |
| Cascades | 2 | 4 |
| Cookie resolution | 512 | 1024 |
| SRP Batcher | on | on |
| LOD cross-fade | on | on |

Frame budgets from the GDD: 33.3 ms on Android, 16.7 ms on Windows. The Visual Target
scene (`Ch01_MansionApproach`) is the profiling reference for both.
