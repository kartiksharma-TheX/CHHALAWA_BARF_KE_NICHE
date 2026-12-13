// Chhalawa.World — the zone asset registry every generated scene streams against.
using System;
using System.Collections.Generic;
using UnityEngine;

namespace Chhalawa.World.Streaming
{
    /// <summary>Addressable asset catalogue keyed by the asset ids used in layout documents.</summary>
    [CreateAssetMenu(menuName = "Chhalawa/World/Asset Registry", fileName = "ZoneAssetRegistry")]
    public sealed class ZoneAssetRegistry : ScriptableObject
    {
        [Serializable]
        public sealed class Entry
        {
            public string assetId;
            public GameObject[] lodPrefabs = Array.Empty<GameObject>();
            public float[] lodScreenHeights = Array.Empty<float>();
            public PhysicsMaterial physicsMaterial;
        }

        [SerializeField] Entry[] entries = Array.Empty<Entry>();

        readonly Dictionary<string, Entry> _lookup = new Dictionary<string, Entry>(32);

        public int Count => entries?.Length ?? 0;

        public void BuildLookup()
        {
            _lookup.Clear();
            if (entries == null) return;
            for (var i = 0; i < entries.Length; i++)
            {
                var entry = entries[i];
                if (entry == null || string.IsNullOrEmpty(entry.assetId)) continue;
                _lookup[entry.assetId] = entry;
            }
        }

        public bool TryGet(string assetId, out Entry entry)
        {
            if (_lookup.Count == 0) BuildLookup();
            if (string.IsNullOrEmpty(assetId)) { entry = null; return false; }
            return _lookup.TryGetValue(assetId, out entry);
        }

        /// <summary>Index access used by the editor validator to audit layout coverage.</summary>
        public Entry GetAt(int index) => entries[index];

        public void SetEntriesForTests(params Entry[] newEntries)
        {
            entries = newEntries;
            BuildLookup();
        }
    }}
