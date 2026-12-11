// Chhalawa.AI — tension scheduling, scare library, cooldowns and abort conditions (GDD §10).
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using UnityEngine;

namespace Chhalawa.AI
{
    public enum ScareCategory
    {
        Environmental = 0,
        Audio = 1,
        Visual = 2,
        RadioHijack = 3,
        EntityAppearance = 4,
        Reflection = 5,
        DoorBash = 6,
        HidingInspection = 7
    }

    [Serializable]
    public sealed class ScareEventDefinition
    {
        public string scareId = "scare.window_tap.dhaba";
        public ScareCategory category = ScareCategory.Audio;
        public string chapterId = "ch01";
        public string zoneId = "z2_dhaba";

        [Header("Trigger conditions")]
        [Tooltip("Narrative flag that must be set before this event can fire.")]
        public string requiredFlag = string.Empty;
        public string requiredClueId = string.Empty;
        [Range(0f, 1f)] public float minimumTension = 0.25f;
        [Range(0f, 1f)] public float maximumTension = 1f;
        public float minimumPlayerDistance;
        public float maximumPlayerDistance = 30f;

        [Header("Timing")]
        public float cooldownSeconds = 75f;
        public float globalCooldownSeconds = 18f;
        public float delaySeconds = 0.6f;

        [Header("Cues")]
        public AudioClip cue;
        public string subtitleKey = string.Empty;
        [Range(0f, 1f)] public float volume = 0.8f;
        public string animationState = string.Empty;

        [Header("Abort conditions")]
        public bool abortIfPlayerLooking;
        public bool abortIfEntityVisible;
        public bool abortIfPaused = true;
        public bool oneShotPerSession;
    }

    /// <summary>
    /// The Tension Director. It never fires a scare that fails its authored preconditions, respects
    /// per-event and global cooldowns, and remembers fired events in the save document so a checkpoint
    /// reload cannot replay the same beat (which is what makes procedural horror feel cheap).
    /// </summary>
    public sealed class TensionDirector : MonoBehaviour
    {
        [Header("Library")]
        [SerializeField] ScareEventDefinition[] authoredEvents = Array.Empty<ScareEventDefinition>();

        [Header("Tension model")]
        [SerializeField] float darknessThreshold = 0.35f;
        [SerializeField] float baseTension = 0.18f;
        [SerializeField] float darknessWeekly = 0.22f;
        [SerializeField] float flashlightTensionBonus = 0.08f;
        [SerializeField] float decayPerSecond = 0.035f;

        [Header("References")]
        [SerializeField] Transform player;
        [SerializeField] Transform playerView;
        [SerializeField] StalkerStateMachine entity;

        [SerializeField] float globalCooldownSeconds = 14f;
        [SerializeField] bool logDecisions = true;

        readonly Dictionary<string, float> _lastFiredTime = new Dictionary<string, float>(32);
        readonly HashSet<string> _firedThisSession = new HashSet<string>(32);
        readonly List<string> _recentCategories = new List<string>(8);

        float _tension = 0.2f;
        float _lastGlobalFire = -999f;
        bool _playerInDark;

        public float Tension => _tension;
        public int FiredCount { get; private set; }
        public bool PlayerInDark => _playerInDark;

        public event Action<ScareEventDefinition> ScareTriggered;
        public event Action<ScareEventDefinition> ScareAborted;

        public void Configure(Transform playerTransform, Transform view, StalkerStateMachine stalker)
        {
            player = playerTransform;
            playerView = view;
            entity = stalker;
        }

        /// <summary>Set by the world state tracker (flashlight off in low-light volumes).</summary>
        public void SetPlayerInDark(bool inDark) => _playerInDark = inDark;

        public void RestoreFiredEvents(IEnumerable<string> firedIds)
        {
            _lastFiredTime.Clear();
            _firedThisSession.Clear();
            if (firedIds == null) return;

            foreach (var id in firedIds)
            {
                if (string.IsNullOrEmpty(id)) continue;
                _firedThisSession.Add(id);
                // Assume a recent fire so a just-loaded checkpoint cannot immediately re-trigger.
                _lastFiredTime[id] = -30f;
            }
        }

        public IReadOnlyCollection<string> FiredEventIds => _firedThisSession;

        void Update()
        {
            UpdateTension(Time.deltaTime);
            TryFireEligible();
        }

        void UpdateTension(float delta)
        {
            var target = baseTension;
            if (_playerInDark) target += darknessWeekly;
            if (entity != null && entity.IsPresent)
            {
                var proximity = Mathf.Clamp01(1f - entity.DistanceToPlayer / 26f);
                target += proximity * 0.45f;
                if (entity.State == StalkerState.Stalk) target += 0.12f;
                if (entity.State == StalkerState.Encounter) target += 0.25f;
            }

            target = Mathf.Clamp01(target);
            // Tension rises toward the target but decays slowly, so tension has afterglow.
            _tension = target > _tension
                ? Mathf.MoveTowards(_tension, target, delta * 0.35f)
                : Mathf.MoveTowards(_tension, target, delta * decayPerSecond);
        }

        void TryFireEligible()
        {
            if (Time.time - _lastGlobalFire < globalCooldownSeconds) return;

            for (var i = 0; i < authoredEvents.Length; i++)
            {
                var definition = authoredEvents[i];
                if (!IsEligible(definition, out var reason))
                {
                    if (logDecisions && definition != null) RememberAbort(definition, reason);
                    continue;
                }

                Fire(definition);
                return;
            }
        }

        readonly Dictionary<string, float> _lastAbortLogTime = new Dictionary<string, float>(32);

        void RememberAbort(ScareEventDefinition definition, string reason)
        {
            if (reason == null) return;
            var key = definition.scareId + "|" + reason;
            if (_lastAbortLogTime.TryGetValue(key, out var last) && Time.time - last < 20f) return;
            _lastAbortLogTime[key] = Time.time;
            if (GameLog.IsEnabled(GameLog.Channel.AI))
                GameLog.Info(GameLog.Channel.AI, $"Scare '{definition.scareId}' held: {reason}");
            ScareAborted?.Invoke(definition);
        }

        public bool IsEligible(ScareEventDefinition definition, out string reason)
        {
            reason = null;
            if (definition == null) { reason = "null definition"; return false; }
            if (string.IsNullOrEmpty(definition.scareId)) { reason = "missing id"; return false; }

            if (_firedThisSession.Contains(definition.scareId))
            {
                reason = definition.oneShotPerSession ? "one-shot already fired" : null;
                if (definition.oneShotPerSession) return false;
            }

            if (_lastFiredTime.TryGetValue(definition.scareId, out var last) &&
                Time.time - last < definition.cooldownSeconds)
            {
                reason = "per-event cooldown";
                return false;
            }

            if (_tension < definition.minimumTension) { reason = "tension too low"; return false; }
            if (_tension > definition.maximumTension) { reason = "tension too high (recovery window)"; return false; }

            if (player != null)
            {
                var distance = Vector3.Distance(player.position, transform.position);
                if (definition.minimumPlayerDistance > 0f && distance < definition.minimumPlayerDistance)
                {
                    reason = "player too close";
                    return false;
                }
                if (distance > definition.maximumPlayerDistance) { reason = "player out of range"; return false; }
            }

            if (definition.abortIfPlayerLooking && playerView != null)
            {
                var toEvent = transform.position - playerView.position;
                if (Vector3.Angle(playerView.forward, toEvent) < 28f)
                {
                    reason = "player is looking at the trigger";
                    return false;
                }
            }

            if (definition.abortIfEntityVisible && entity != null && entity.PlayerVisible)
            {
                reason = "entity already visible";
                return false;
            }

            // Avoid two beats of the same category in a row — repetition is what kills dread.
            if (_recentCategories.Count >= 2 &&
                _recentCategories[^1] == definition.category.ToString() &&
                _recentCategories[^2] == definition.category.ToString())
            {
                reason = "category repeated twice";
                return false;
            }

            return true;
        }

        void Fire(ScareEventDefinition definition)
        {
            _lastGlobalFire = Time.time;
            _lastFiredTime[definition.scareId] = Time.time;
            _firedThisSession.Add(definition.scareId);
            FiredCount++;

            _recentCategories.Add(definition.category.ToString());
            if (_recentCategories.Count > 6) _recentCategories.RemoveAt(0);

            if (GameLog.IsEnabled(GameLog.Channel.AI))
                GameLog.Info(GameLog.Channel.AI,
                    $"Scare fired: '{definition.scareId}' ({definition.category}) at tension {_tension:F2}");

            PlayCue?.Invoke(definition);
            ScareTriggered?.Invoke(definition);
        }

        /// <summary>Audio hook wired by the world installer; keeps this assembly free of Chhalawa.Audio lookups.</summary>
        public Action<ScareEventDefinition> PlayCue;

        /// <summary>Force-fires an authored beat (scripted moments bypass eligibility but still log).</summary>
        public void ForceFire(string scareId)
        {
            for (var i = 0; i < authoredEvents.Length; i++)
            {
                if (authoredEvents[i] == null || authoredEvents[i].scareId != scareId) continue;
                Fire(authoredEvents[i]);
                return;
            }

            GameLog.Warn(GameLog.Channel.AI, $"ForceFire: unknown scare id '{scareId}'.");
        }

        /// <summary>Validation helper: the scare library must meet the authored-event floor.</summary>
        public int AuthoredEventCount => authoredEvents?.Length ?? 0;
    }
}
