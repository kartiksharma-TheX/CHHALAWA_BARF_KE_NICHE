// Chhalawa.EditorTools — the G1 validator that runs inside Unity.
//
// The Python gates cover everything that can be proven without the engine. This file covers the rest:
// shader compilation, GUID uniqueness, NavMesh bake presence, addressable group wiring, URP pipeline
// assignment and the zero-placeholder rule for Phase-2 scenes.
//
//   Chhalawa/Validation/Run Full Validation      (menu)
//   Chhalawa.EditorTools.BuildValidation.RunAll   (batch mode / CI)
//
// Batch mode: `Unity -batchmode -quit -projectPath . -executeMethod Chhalawa.EditorTools.BuildValidation.RunBatch`
#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Chhalawa.Core;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.SceneManagement;

namespace Chhalawa.EditorTools
{
    public static class BuildValidation
    {
        public sealed class CheckResult
        {
            public string Name;
            public bool Passed;
            public string Detail;
        }

        const string ReportPath = "Gates/G1-unity.json";
        const string Phase2SceneRoot = "Assets/_Project/Scenes/Ch01";

        [MenuItem("Chhalawa/Validation/Run Full Validation")]
        public static void RunAll()
        {
            var results = Validate();
            WriteReport(results);

            var failures = results.Count(r => !r.Passed);
            foreach (var result in results)
                if (!result.Passed) Debug.LogError($"[G1] {result.Name}: {result.Detail}");

            if (failures == 0) Debug.Log($"[G1] All {results.Count} Unity-side checks passed.");
            else Debug.LogError($"[G1] {failures} of {results.Count} Unity-side checks failed. See {ReportPath}");
        }

        /// <summary>Entry point for `-executeMethod`. Exits non-zero so CI fails the build.</summary>
        public static void RunBatch()
        {
            var results = Validate();
            WriteReport(results);
            EditorApplication.Exit(results.Any(r => !r.Passed) ? 1 : 0);
        }

        public static List<CheckResult> Validate()
        {
            var results = new List<CheckResult>();
            results.Add(CheckShaderCompilation());
            results.Add(CheckGuidUniqueness());
            results.Add(CheckRendererPipeline());
            results.Add(CheckAddressableGroups());
            results.Add(CheckPhase2ScenesHaveNoPlaceholders());
            results.Add(CheckNavMeshBakeSettings());
            results.Add(CheckLayerSetup());
            results.Add(CheckMaterialsResolve());
            results.Add(CheckLayoutCoverage());
            return results;
        }

        // ── checks ────────────────────────────────────────────────────────────────────────

        static CheckResult CheckShaderCompilation()
        {
            var failures = new List<string>();
            var shaders = AssetDatabase.FindAssets("t:Shader", new[] { "Assets/_Project/Art/VFX/Shaders" });

            if (shaders.Length == 0)
                return Fail("shaders", "No shaders found under Art/VFX/Shaders.");

            foreach (var guid in shaders)
            {
                var path = AssetDatabase.GUIDToAssetPath(guid);
                var shader = AssetDatabase.LoadAssetAtPath<Shader>(path);
                if (shader == null)
                {
                    failures.Add($"{path}: not a shader asset");
                    continue;
                }

                // A shader that failed to compile reports errors; ShaderUtil surfaces them.
                var messageCount = ShaderUtil.GetShaderMessageCount(shader);
                if (messageCount > 0)
                {
                    foreach (var message in ShaderUtil.GetShaderMessages(shader))
                        if (message.severity == UnityEditor.Rendering.ShaderCompilerMessageSeverity.Error)
                            failures.Add($"{path}: {message.message} (line {message.line})");
                }
            }

            return failures.Count == 0
                ? Pass("shaders", $"{shaders.Length} shaders compiled with no errors.")
                : Fail("shaders", string.Join(" | ", failures));
        }

        static CheckResult CheckGuidUniqueness()
        {
            var seen = new Dictionary<string, string>();
            var duplicates = new List<string>();

            foreach (var meta in Directory.GetFiles("Assets", "*.meta", SearchOption.AllDirectories))
            {
                foreach (var line in File.ReadLines(meta))
                {
                    if (!line.StartsWith("guid:", StringComparison.Ordinal)) continue;
                    var guid = line.Substring(5).Trim();
                    if (string.IsNullOrEmpty(guid)) continue;

                    if (seen.TryGetValue(guid, out var existing) && existing != meta)
                        duplicates.Add($"{guid}: {existing} and {meta}");
                    else
                        seen[guid] = meta;
                    break;
                }
            }

            return duplicates.Count == 0
                ? Pass("guids", $"{seen.Count} unique asset GUIDs.")
                : Fail("guids", $"{duplicates.Count} duplicate GUIDs: {string.Join(" | ", duplicates.Take(10))}");
        }

        static CheckResult CheckRendererPipeline()
        {
            var pipeline = GraphicsSettings.currentRenderPipeline;
            if (pipeline == null)
                return Fail("urp", "No render pipeline is assigned. Set URP_Chhalawa_Android / _Windows in Graphics settings.");

            if (!pipeline.GetType().Name.Contains("UniversalRenderPipelineAsset"))
                return Fail("urp", $"Assigned pipeline is {pipeline.GetType().Name}, expected a URP asset.");

            var asset = (UnityEngine.Rendering.Universal.UniversalRenderPipelineAsset)pipeline;
            var problems = new List<string>();
            if (asset.msaaSampleCount < 2) problems.Add("MSAA below 2x on a snow-heavy scene");
            if (asset.renderScale < 0.75f) problems.Add($"render scale {asset.renderScale} is too low for the 33.3 ms budget");
            if (!asset.supportsHDR) problems.Add("HDR disabled; bloom and the flashlight cookie will clip");

            return problems.Count == 0
                ? Pass("urp", $"URP active ({pipeline.name}); MSAA {asset.msaaSampleCount}x, scale {asset.renderScale}.")
                : Fail("urp", string.Join(" | ", problems));
        }

        static CheckResult CheckAddressableGroups()
        {
            if (!Directory.Exists("Assets/_Project/Addressables"))
                return Fail("addressables", "Assets/_Project/Addressables does not exist yet; "
                            + "the Addressables group setup is pending editor-side work.");

            var groups = Directory.GetFiles("Assets/_Project/Addressables", "*.asset", SearchOption.AllDirectories);
            if (groups.Length == 0)
                return Fail("addressables", "No addressable group assets found under Assets/_Project/Addressables.");

            var empty = groups.Where(path => new FileInfo(path).Length < 512).ToList();
            return empty.Count == 0
                ? Pass("addressables", $"{groups.Length} addressable groups present.")
                : Fail("addressables", $"Empty group assets: {string.Join(", ", empty)}");
        }

        static CheckResult CheckPhase2ScenesHaveNoPlaceholders()
        {
            if (!Directory.Exists(Phase2SceneRoot))
                return Fail("placeholders", $"{Phase2SceneRoot} does not exist.");

            var problems = new List<string>();
            foreach (var scenePath in Directory.GetFiles(Phase2SceneRoot, "*.unity", SearchOption.TopDirectoryOnly))
            {
                var scene = EditorSceneManager.OpenScene(scenePath, OpenSceneMode.Additive);
                foreach (var root in scene.GetRootGameObjects())
                {
                    foreach (var renderer in root.GetComponentsInChildren<MeshRenderer>(true))
                    {
                        if (renderer.name.Contains("Placeholder", StringComparison.OrdinalIgnoreCase) ||
                            renderer.name.Contains("Graybox", StringComparison.OrdinalIgnoreCase) ||
                            renderer.name.Contains("Primitive", StringComparison.OrdinalIgnoreCase))
                            problems.Add($"{Path.GetFileName(scenePath)}: placeholder renderer '{renderer.name}'");

                        var materials = renderer.sharedMaterials;
                        if (materials == null || materials.All(m => m == null))
                            problems.Add($"{Path.GetFileName(scenePath)}: untextured renderer '{renderer.name}'");
                        foreach (var material in materials)
                            if (material != null && material.shader != null &&
                                material.shader.name == "Hidden/InternalErrorShader")
                                problems.Add($"{Path.GetFileName(scenePath)}: '{renderer.name}' uses the error shader");
                    }
                }
                EditorSceneManager.CloseScene(scene, true);
            }

            return problems.Count == 0
                ? Pass("placeholders", "No graybox, primitive or untextured renderers in the Phase-2 scenes.")
                : Fail("placeholders", string.Join(" | ", problems.Take(12)));
        }

        static CheckResult CheckNavMeshBakeSettings()
        {
            var problems = new List<string>();
            foreach (var scenePath in Directory.GetFiles(Phase2SceneRoot, "*.unity", SearchOption.TopDirectoryOnly))
            {
                var scene = EditorSceneManager.OpenScene(scenePath, OpenSceneMode.Additive);
                var volumes = scene.GetRootGameObjects()
                    .SelectMany(root => root.GetComponentsInChildren<Unity.AI.Navigation.NavMeshSurface>(true))
                    .ToList();

                if (volumes.Count == 0)
                    problems.Add($"{Path.GetFileName(scenePath)}: no NavMeshSurface");
                foreach (var volume in volumes)
                {
                    // A surface with no NavMeshData has never been baked; AI agents would then have
                    // nothing to path on. `collectObjects` is a serialized field of the AI Navigation
                    // package, not a public Unity API, so it is deliberately not read here.
                    if (volume.navMeshData == null)
                        problems.Add($"{Path.GetFileName(scenePath)}: surface '{volume.name}' is not baked");
                }

                EditorSceneManager.CloseScene(scene, true);
            }
            return problems.Count == 0
                ? Pass("navmesh", "Every Phase-2 scene has a baked NavMeshSurface.")
                : Fail("navmesh", string.Join(" | ", problems));
        }

        static CheckResult CheckLayerSetup()
        {
            var expected = new Dictionary<string, int>
            {
                { "Player", 8 }, { "Interactable", 9 }, { "Snow", 10 }, { "Wood", 11 },
                { "Stone", 12 }, { "Ice", 13 }, { "StalkerEntity", 14 }, { "HidingSpot", 15 },
                { "Occluder", 16 }, { "DeferredProp", 17 }, { "Terrain", 18 },
            };

            var problems = new List<string>();
            foreach (var pair in expected)
            {
                var name = LayerMask.LayerToName(pair.Value);
                if (name != pair.Key)
                    problems.Add($"layer {pair.Value} is '{name}', expected '{pair.Key}'");
            }

            return problems.Count == 0
                ? Pass("layers", "All 11 authored physics/render layers are in place.")
                : Fail("layers", string.Join(" | ", problems));
        }

        static CheckResult CheckMaterialsResolve()
        {
            var problems = new List<string>();
            var materials = AssetDatabase.FindAssets("t:Material", new[] { "Assets/_Project/Art/Materials" });
            if (materials.Length == 0)
                return Fail("materials", "No materials found.");

            foreach (var guid in materials)
            {
                var path = AssetDatabase.GUIDToAssetPath(guid);
                var material = AssetDatabase.LoadAssetAtPath<Material>(path);
                if (material == null) { problems.Add($"{path}: unreadable"); continue; }
                if (material.shader == null || material.shader.name == "Hidden/InternalErrorShader")
                    problems.Add($"{path}: missing or error shader");
                if (material.GetTexture("_BaseMap") == null && material.GetTexture("_MainTex") == null)
                    problems.Add($"{path}: no albedo texture");
                if (material.GetTexture("_MaskMap") == null && !path.Contains("Glass"))
                    problems.Add($"{path}: no mask map (snow accumulation lost)");
            }

            return problems.Count == 0
                ? Pass("materials", $"{materials.Length} materials resolve with textures and shaders.")
                : Fail("materials", string.Join(" | ", problems.Take(10)));
        }

        static CheckResult CheckLayoutCoverage()
        {
            var registry =
                AssetDatabase.LoadAssetAtPath<Chhalawa.World.Streaming.ZoneAssetRegistry>(
                    ZoneAssetRegistryBuilder.RegistryPath);
            if (registry == null)
                return Fail("layout-coverage", "ZoneAssetRegistry.asset is missing. Run Chhalawa/World/Rebuild Zone Asset Registry.");

            registry.BuildLookup();
            var entries = new List<Chhalawa.World.Streaming.ZoneAssetRegistry.Entry>(registry.Count);
            for (var i = 0; i < registry.Count; i++)
            {
                var entry = registry.GetAt(i);
                if (entry != null) entries.Add(entry);
            }

            if (entries.Count == 0)
                return Fail("layout-coverage", "ZoneAssetRegistry has no entries; the slice would spawn nothing.");

            return ZoneAssetRegistryBuilder.ValidateLayoutCoverage(entries)
                ? Pass("layout-coverage", "Every asset id in every Ch01 layout resolves to a prefab.")
                : Fail("layout-coverage", "One or more layout asset ids are missing from the registry.");
        }

        // ── reporting ────────────────────────────────────────────────────────────────────

        static CheckResult Pass(string name, string detail) => new CheckResult { Name = name, Passed = true, Detail = detail };

        static CheckResult Fail(string name, string detail) => new CheckResult { Name = name, Passed = false, Detail = detail };

        static void WriteReport(List<CheckResult> results)
        {
            Directory.CreateDirectory("Gates");
            var lines = new List<string>
            {
                "{",
                $"  \"generatedAt\": \"{DateTime.UtcNow:yyyy-MM-ddTHH:mm:ssZ}\",",
                $"  \"unityVersion\": \"{Application.unityVersion}\",",
                $"  \"passed\": {(results.All(r => r.Passed) ? "true" : "false")},",
                $"  \"checks\": {results.Count},", 
                $"  \"failures\": {results.Count(r => !r.Passed)},",
                "  \"results\": [",
            };

            for (var i = 0; i < results.Count; i++)
            {
                var r = results[i];
                var detail = r.Detail.Replace("\\", "\\\\").Replace("\"", "\\\"");
                lines.Add("    {\"name\": \"" + r.Name + "\", \"passed\": " + (r.Passed ? "true" : "false") +
                          ", \"detail\": \"" + detail + "\"}" + (i < results.Count - 1 ? "," : ""));
            }

            lines.Add("  ]");
            lines.Add("}");
            File.WriteAllText(ReportPath, string.Join("\n", lines) + "\n");
        }
    }
}
#endif
