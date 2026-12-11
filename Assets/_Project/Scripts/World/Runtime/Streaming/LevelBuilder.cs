// Chhalawa.World — materialises an authored layout into real GameObjects using production assets.
// Only runs in the editor or when an asset registry is supplied; the shipped build loads baked scenes.
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using Chhalawa.Interaction.Interactables;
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
            public PhysicMaterial physicsMaterial;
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
    }

    /// <summary>
    /// Instantiates a <see cref="ZoneLayout"/>. Every object must resolve to a registered *production*
    /// asset; an unresolved id is a hard error in the editor and a logged skip at runtime, so the
    /// zero-placeholder rule cannot be quietly violated by a missing mesh.
    /// </summary>
    public sealed class LevelBuilder : MonoBehaviour
    {
        [Header("Assets")]
        [SerializeField] ZoneAssetRegistry registry;
        [SerializeField] bool failOnMissingAsset = true;
        [SerializeField] bool buildOnStart;
        [SerializeField] TextAsset layoutOverride;

        [Header("Output")]
        [SerializeField] Transform contentRoot;
        [SerializeField] GameObject triggerPrefab;

        readonly List<GameObject> _spawned = new List<GameObject>(128);
        readonly List<string> _missingAssets = new List<string>(8);

        public ZoneLayout Layout { get; private set; }
        public IReadOnlyList<string> MissingAssets => _missingAssets;
        public int SpawnedCount => _spawned.Count;

        void Start()
        {
            if (!buildOnStart || layoutOverride == null) return;
            if (BuildFromJson(layoutOverride.text) == null)
                GameLog.Error(GameLog.Channel.World, $"LevelBuilder failed to build zone from '{layoutOverride.name}'.");
        }

        public ZoneLayout BuildFromJson(string json)
        {
            var layout = LayoutParser.Parse(json, out var error);
            if (layout == null)
            {
                GameLog.Error(GameLog.Channel.World, $"Layout parse failed: {error}");
                return null;
            }

            return Build(layout);
        }

        public ZoneLayout Build(ZoneLayout layout)
        {
            if (layout == null) return null;
            Clear();

            Layout = layout;
            _missingAssets.Clear();
            if (registry != null) registry.BuildLookup();

            var root = contentRoot != null ? contentRoot : transform;

            for (var i = 0; i < layout.Objects.Count; i++) SpawnObject(layout.Objects[i], root);
            for (var i = 0; i < layout.Lights.Count; i++) SpawnLight(layout.Lights[i], root);
            for (var i = 0; i < layout.Interactions.Count; i++) SpawnInteraction(layout.Interactions[i], root);
            for (var i = 0; i < layout.Triggers.Count; i++) SpawnTrigger(layout.Triggers[i], root);

            if (_missingAssets.Count > 0)
            {
                var message = $"Zone '{layout.ZoneId}' is missing {_missingAssets.Count} production asset(s): " +
                              string.Join(", ", _missingAssets);
#if UNITY_EDITOR
                if (failOnMissingAsset) GameLog.Error(GameLog.Channel.World, message);
                else GameLog.Warn(GameLog.Channel.World, message);
#else
                GameLog.Warn(GameLog.Channel.World, message);
#endif
            }

            GameLog.Info(GameLog.Channel.World,
                $"Built zone '{layout.ZoneId}': {_spawned.Count} placed objects, {layout.Lights.Count} lights, " +
                $"{layout.Triggers.Count} triggers.");

            return layout;
        }

        void SpawnObject(PlacedObject placed, Transform root)
        {
            GameObject prefab = null;
            if (registry != null && registry.TryGet(placed.Asset, out var entry) && entry.lodPrefabs.Length > 0)
                prefab = entry.lodPrefabs[0];

            if (prefab == null)
            {
                _missingAssets.Add(placed.Asset);
                return;
            }

            var instance = Instantiate(prefab, placed.Position, Quaternion.Euler(placed.Rotation), root);
            instance.transform.localScale = placed.Scale;
            instance.name = placed.Name;

            if (placed.HasLods && entry != null)
                ApplyLodGroup(instance, entry, placed);
        }

        static void ApplyLodGroup(GameObject instance, ZoneAssetRegistry.Entry entry, PlacedObject placed)
        {
#if UNITY_EDITOR
            // LODGroup setup is authored in the prefab at import time; this only validates intent.
            var group = instance.GetComponentInChildren<LODGroup>();
            if (group == null)
                GameLog.Warn(GameLog.Channel.World, $"'{placed.Name}' expects LODs but its prefab has no LODGroup.");
#endif
        }

        void SpawnLight(PlacedLight placed, Transform root)
        {
            var host = new GameObject(placed.Name);
            host.transform.SetParent(root, false);
            host.transform.position = placed.Position;
            host.transform.rotation = Quaternion.Euler(placed.Rotation);

            var lightComponent = host.AddComponent<Light>();
            lightComponent.type = placed.Kind switch
            {
                "Spot" => LightType.Spot,
                "Directional" => LightType.Directional,
                "Area" => LightType.Rectangle,
                _ => LightType.Point
            };
            lightComponent.color = placed.Color;
            lightComponent.intensity = placed.Intensity;
            lightComponent.range = placed.Range;
            lightComponent.shadows = placed.Shadows ? LightShadows.Soft : LightShadows.None;
            lightComponent.renderMode = LightRenderMode.Auto;
            _spawned.Add(host);
        }

        void SpawnInteraction(JsonValue definition, Transform root)
        {
            var id = definition.GetString("id");
            var component = definition.GetString("component");
            var position = ReadVector(definition["position"], Vector3.zero);
            var rotation = ReadVector(definition["rotation"], Vector3.zero);

            var host = new GameObject(id);
            host.transform.SetParent(root, false);
            host.transform.SetPositionAndRotation(position, Quaternion.Euler(rotation));

            // A trigger collider makes the interaction focusable by InteractionFocus.
            var collider = host.AddComponent<BoxCollider>();
            collider.isTrigger = true;
            collider.size = new Vector3(0.9f, 0.9f, 0.9f);
            host.layer = LayerIds.Interactable;

            switch (component)
            {
                case "Checkpoint":
                {
                    var checkpoint = host.AddComponent<CheckpointInteractable>();
                    host.AddComponent<AudioSource>();
                    _ = checkpoint;
                    break;
                }
                case "Door":
                {
                    var body = host.AddComponent<Rigidbody>();
                    body.isKinematic = true;
                    host.AddComponent<ConfigurableJoint>();
                    host.AddComponent<AudioSource>();
                    host.AddComponent<DoorInteractable>();
                    break;
                }
                case "Container":
                {
                    host.AddComponent<AudioSource>();
                    host.AddComponent<ContainerInteractable>();
                    break;
                }
                case "RadioPickup":
                {
                    var radio = host.AddComponent<RadioPickupInteractable>();
                    radio.SetInteractionId(id);
                    host.AddComponent<AudioSource>();
                    _ = radio;
                    break;
                }
                case "ChaiStation":
                {
                    var chai = host.AddComponent<ChaiStationInteractable>();
                    chai.SetInteractionId(id);
                    host.AddComponent<AudioSource>();
                    _ = chai;
                    break;
                }
                case "HidingSpot":
                {
                    var hiding = host.AddComponent<HidingSpotInteractable>();
                    hiding.SetInteractionId(id);
                    _ = hiding;
                    break;
                }
                default:
                    // An unknown component is a content bug, not something to silently skip: the layout
                    // would spawn an object the player cannot use.
                    GameLog.Error(GameLog.Channel.World,
                        $"Interaction '{id}' names unknown component '{component}'.");
                    break;
            }

            _spawned.Add(host);
        }

        void SpawnTrigger(PlacedTrigger placed, Transform root)
        {
            var host = new GameObject(placed.Id);
            host.transform.SetParent(root, false);
            host.transform.position = placed.Position;

            var collider = host.AddComponent<BoxCollider>();
            collider.isTrigger = true;
            collider.size = placed.Size;

            var behaviour = host.AddComponent<ZoneTrigger>();
            behaviour.Configure(placed.Id, placed.TriggerKind, placed.Fields);
            _spawned.Add(host);
        }

        static Vector3 ReadVector(JsonValue value, Vector3 fallback)
        {
            if (value.Kind != JsonKind.Array || value.Count < 3) return fallback;
            return new Vector3(value[0].AsFloat(), value[1].AsFloat(), value[2].AsFloat());
        }

        public void Clear()
        {
            for (var i = _spawned.Count - 1; i >= 0; i--)
                if (_spawned[i] != null)
                    DestroyImmediate(_spawned[i]);
            _spawned.Clear();
        }
    }
}
