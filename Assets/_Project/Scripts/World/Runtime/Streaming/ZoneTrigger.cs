// Chhalawa.World — trigger volumes authored in layout documents.
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using UnityEngine;

namespace Chhalawa.World.Streaming
{
    /// <summary>
    /// Installed on every authored trigger volume. Parses its own fields once, then raises typed
    /// callbacks that the <see cref="ZoneDirector"/> and narrative layer subscribe to.
    /// </summary>
    [RequireComponent(typeof(Collider))]
    public sealed class ZoneTrigger : MonoBehaviour
    {
        [SerializeField] string triggerId = "trg.unnamed";
        [SerializeField] string triggerKind = "NarrativeBeat";
        [SerializeField] bool oneShot = true;
        [SerializeField] bool requirePlayerTag = true;

        readonly Dictionary<string, string> _fields = new Dictionary<string, string>(8);
        bool _fired;

        public string TriggerId => triggerId;
        public string TriggerKind => triggerKind;
        public bool HasFired => _fired;

        public event Action<ZoneTrigger, GameObject> Entered;

        public void Configure(string id, string kind, IDictionary<string, string> fields)
        {
            triggerId = id;
            triggerKind = kind;
            _fields.Clear();
            if (fields == null) return;
            foreach (var pair in fields) _fields[pair.Key] = pair.Value;

            if (_fields.TryGetValue("triggerKind", out var nestedKind)) triggerKind = nestedKind;
            if (_fields.TryGetValue("oneShot", out var oneShotValue))
                oneShot = oneShotValue != "False" && oneShotValue != "false";
        }

        public string GetField(string key, string fallback = null) =>
            _fields.TryGetValue(key, out var value) ? value : fallback;

        public float GetFloat(string key, float fallback) =>
            _fields.TryGetValue(key, out var value) && float.TryParse(value,
                System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture,
                out var parsed) ? parsed : fallback;

        public bool GetBool(string key, bool fallback) =>
            _fields.TryGetValue(key, out var value) ? value == "True" || value == "true" : fallback;

        void Reset() => GetComponent<Collider>().isTrigger = true;

        void OnTriggerEnter(Collider other)
        {
            if (requirePlayerTag && !other.CompareTag("Player")) return;
            if (_fired && oneShot) return;

            _fired = true;
            if (GameLog.IsEnabled(GameLog.Channel.World))
                GameLog.Info(GameLog.Channel.World, $"Trigger '{triggerId}' ({triggerKind}) fired by '{other.name}'.");
            Entered?.Invoke(this, other.gameObject);
        }

        /// <summary>Re-arms a one-shot trigger (new game, or returning to a zone from another save).</summary>
        public void Rearm() => _fired = false;

        void OnDrawGizmos()
        {
            var box = GetComponent<BoxCollider>();
            if (box == null) return;
            Gizmos.color = triggerKind switch
            {
                "ZoneTransition" => new Color(0.2f, 0.6f, 1f, 0.25f),
                "Checkpoint" => new Color(1f, 0.85f, 0.2f, 0.25f),
                "StalkerEncounter" => new Color(0.9f, 0.15f, 0.25f, 0.25f),
                "ChapterEnd" => new Color(0.7f, 0.3f, 1f, 0.25f),
                _ => new Color(0.3f, 1f, 0.6f, 0.2f)
            };
            Gizmos.matrix = transform.localToWorldMatrix;
            Gizmos.DrawCube(box.center, box.size);
        }
    }
}
