// Chhalawa.EditorTools — turns the generated prefab index into a real Unity asset.
//
// `prefab_index.json` is produced outside the editor (Tools/unity_assets/generate_assets.py) so the
// prefabs and their GUIDs are deterministic. This bridge is the only editor-specific step: read the
// index, load the prefabs by path, write ZoneAssetRegistry.asset.
#if UNITY_EDITOR
using System;
using System.Collections.Generic;
using System.IO;
using Chhalawa.Core;
using Chhalawa.World.Streaming;
using UnityEditor;
using UnityEngine;

namespace Chhalawa.EditorTools
{
    /// <summary>Editor-only JSON shape of one prefab index row.</summary>
    [Serializable]
    public sealed class PrefabIndexRow
    {
        public string assetId;
        public string prefab;
        public string prefabGuid;
        public string lodPrefab;
    }

    [Serializable]
    public sealed class PrefabIndex
    {
        public List<PrefabIndexRow> prefabs = new List<PrefabIndexRow>();
    }

    public static class ZoneAssetRegistryBuilder
    {
        public const string RegistryPath = "Assets/_Project/Prefabs/World/ZoneAssetRegistry.asset";
        public const string IndexPath = "Assets/_Project/Prefabs/World/prefab_index.json";
        public const string ConfigFolder = "Assets/_Project/Settings";

        [MenuItem("Chhalawa/World/Rebuild Zone Asset Registry")]
        public static void Rebuild()
        {
            var index = LoadIndex();
            if (index == null) return;

            var registry = AssetDatabase.LoadAssetAtPath<ZoneAssetRegistry>(RegistryPath);
            if (registry == null)
            {
                registry = ScriptableObject.CreateInstance<ZoneAssetRegistry>();
                AssetDatabase.CreateAsset(registry, RegistryPath);
            }

            var entries = new List<ZoneAssetRegistry.Entry>();
            var missing = new List<string>();

            foreach (var row in index.prefabs)
            {
                var prefab = AssetDatabase.LoadAssetAtPath<GameObject>(row.prefab);
                if (prefab == null)
                {
                    missing.Add(row.prefab);
                    continue;
                }

                var lodPrefab = string.IsNullOrEmpty(row.lodPrefab)
                    ? null
                    : AssetDatabase.LoadAssetAtPath<GameObject>(row.lodPrefab);

                var entry = new ZoneAssetRegistry.Entry
                {
                    assetId = row.assetId,
                    lodPrefabs = lodPrefab != null ? new[] { lodPrefab } : new[] { prefab },
                    lodScreenHeights = lodPrefab != null
                        ? new[] { 0.55f, 0.18f, 0.02f }
                        : Array.Empty<float>(),
                };
                entries.Add(entry);
            }

            registry.SetEntriesForTests(entries.ToArray());
            EditorUtility.SetDirty(registry);
            AssetDatabase.SaveAssets();
            AssetDatabase.Refresh();

            if (missing.Count > 0)
                GameLog.Error(GameLog.Channel.World,
                    $"ZoneAssetRegistry rebuilt with {missing.Count} missing prefab(s): {string.Join(", ", missing)}");
            else
                GameLog.Info(GameLog.Channel.World,
                    $"ZoneAssetRegistry rebuilt: {entries.Count} asset ids from {IndexPath}.");

            ValidateLayoutCoverage(entries);
        }

        /// <summary>Every asset id referenced by a layout must exist in the registry.</summary>
        public static bool ValidateLayoutCoverage(IReadOnlyCollection<ZoneAssetRegistry.Entry> entries)
        {
            var known = new HashSet<string>(StringComparer.Ordinal);
            foreach (var entry in entries)
                if (entry != null && !string.IsNullOrEmpty(entry.assetId)) known.Add(entry.assetId);

            const string chapterRoot = "Assets/_Project/Content/Chapters";
            var problems = new List<string>();

            if (!Directory.Exists(chapterRoot))
            {
                GameLog.Error(GameLog.Channel.World, $"{chapterRoot} is missing.");
                return false;
            }

            foreach (var path in Directory.GetFiles(chapterRoot, "*.layout.json", SearchOption.TopDirectoryOnly))
            {
                var json = File.ReadAllText(path);
                var layout = LayoutParser.Parse(json, out var error);
                if (layout == null)
                {
                    problems.Add($"{Path.GetFileName(path)}: {error}");
                    continue;
                }

                foreach (var placed in layout.Objects)
                    if (!known.Contains(placed.Asset))
                        problems.Add($"{Path.GetFileName(path)}: unknown asset id '{placed.Asset}'");
            }

            if (problems.Count == 0)
            {
                GameLog.Info(GameLog.Channel.World, "Layout coverage check passed: every asset id resolves.");
                return true;
            }

            foreach (var problem in problems) GameLog.Error(GameLog.Channel.World, problem);
            return false;
        }

        static PrefabIndex LoadIndex()
        {
            if (!File.Exists(IndexPath))
            {
                GameLog.Error(GameLog.Channel.World,
                    $"{IndexPath} is missing. Run Tools/unity_assets/generate_assets.py first.");
                return null;
            }

            try
            {
                return JsonUtility.FromJson<PrefabIndex>(File.ReadAllText(IndexPath));
            }
            catch (Exception error)
            {
                GameLog.Error(GameLog.Channel.World, $"Could not read {IndexPath}: {error.Message}");
                return null;
            }
        }
    }
}
#endif
