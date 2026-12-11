// Chhalawa.World — zone streaming, transitions, checkpoint autosave and safe save/restore boundaries.
using System;
using System.Collections;
using System.Collections.Generic;
using Chhalawa.Audio;
using Chhalawa.Core;
using Chhalawa.Core.Events;
using Chhalawa.Core.Localization;
using Chhalawa.Core.Serialization;
using Chhalawa.Interaction.Interactables;
using Chhalawa.Core.Progression;
using Chhalawa.Save;
using Chhalawa.World.Weather;
using UnityEngine;

namespace Chhalawa.World.Streaming
{
    /// <summary>
    /// Owns the active zone. Transitions are serialised: fade out → flush autosave → swap layout →
    /// restore player at the new spawn → fade in. No transition can run while another is active, which
    /// is what keeps save state and nav data consistent across zone boundaries.
    /// </summary>
    public sealed class ZoneDirector : MonoBehaviour
    {
        [Header("Layouts")]
        [SerializeField] TextAsset[] zoneLayouts = Array.Empty<TextAsset>();
        [SerializeField] string startingZoneId = "z1_highway";

        [Header("Scene wiring")]
        [SerializeField] LevelBuilder levelBuilder;
        [SerializeField] Transform playerTransform;
        [SerializeField] Transform playerView;
        [SerializeField] WeatherSystem weather;
        [SerializeField] AmbienceDirector ambience;
        [SerializeField] StalkerBridge stalkerBridge;

        [Header("Behaviour")]
        [SerializeField] bool autoLoadStartingZone = true;
        [SerializeField] float transitionFadeSeconds = 0.55f;
        [SerializeField] bool autosaveOnTransition = true;

        readonly Dictionary<string, ZoneLayout> _layouts = new Dictionary<string, ZoneLayout>(8);
        ZoneLayout _active;
        bool _transitioning;
        float _lastTransitionTime = -999f;

        IProgressionState _progression;
        SaveService _saves;
        ProgressionSnapshotter _snapshotter;
        LocaleService _locale;

        public ZoneLayout ActiveZone => _active;
        public bool IsTransitioning => _transitioning;
        public int TransitionCount { get; private set; }
        public string LastTransitionMessage { get; private set; }

        public event Action<string, string> ZoneChanged; // from, to
        public event Action<ZoneTrigger> TriggerFiredKeyEvent;

        public void Bind(IProgressionState progression, SaveService saves,
            ProgressionSnapshotter snapshotter, LocaleService locale)
        {
            _progression = progression;
            _saves = saves;
            _snapshotter = snapshotter;
            _locale = locale;
        }

        void Start()
        {
            IndexLayouts();

            if (!autoLoadStartingZone)
            {
                GameLog.Info(GameLog.Channel.World, "ZoneDirector idle (autoLoadStartingZone disabled).");
                return;
            }

            if (string.IsNullOrEmpty(startingZoneId))
            {
                GameLog.Error(GameLog.Channel.World, "ZoneDirector has no starting zone configured.");
                return;
            }

            if (!TryBuildZone(startingZoneId, Vector3.zero, 0f, out var error))
                GameLog.Error(GameLog.Channel.World, $"Could not load starting zone '{startingZoneId}': {error}");
        }

        void IndexLayouts()
        {
            _layouts.Clear();
            for (var i = 0; i < zoneLayouts.Length; i++)
            {
                var asset = zoneLayouts[i];
                if (asset == null) continue;

                var layout = LayoutParser.Parse(asset.text, out var error);
                if (layout == null)
                {
                    GameLog.Error(GameLog.Channel.World, $"Zone layout '{asset.name}' failed to parse: {error}");
                    continue;
                }

                if (_layouts.ContainsKey(layout.ZoneId))
                {
                    GameLog.Error(GameLog.Channel.World, $"Duplicate zone layout for '{layout.ZoneId}'.");
                    continue;
                }

                _layouts[layout.ZoneId] = layout;
            }

            if (GameLog.IsEnabled(GameLog.Channel.World))
                GameLog.Info(GameLog.Channel.World, $"Indexed {_layouts.Count} zone layouts.");
        }

        public IReadOnlyCollection<string> AvailableZones => _layouts.Keys;

        public bool TryGetLayout(string zoneId, out ZoneLayout layout) => _layouts.TryGetValue(zoneId, out layout);

        /// <summary>Builds a zone immediately (no fade). Used at boot and by tests.</summary>
        public bool TryBuildZone(string zoneId, Vector3 spawnOverride, float yawOverride, out string error)
        {
            error = null;
            if (!_layouts.TryGetValue(zoneId, out var layout))
            {
                error = $"Zone '{zoneId}' is not registered.";
                return false;
            }

            if (levelBuilder == null)
            {
                error = "No LevelBuilder is wired to the ZoneDirector.";
                return false;
            }

            var built = levelBuilder.Build(layout);
            if (built == null)
            {
                error = "LevelBuilder returned no zone.";
                return false;
            }

            _active = built;
            SubscribeTriggers();
            ApplyZoneEnvironment(_active);

            var spawn = spawnOverride == Vector3.zero ? _active.SpawnPosition : spawnOverride;
            var yaw = Mathf.Approximately(yawOverride, 0f) ? _active.SpawnYaw : yawOverride;
            MovePlayer(spawn, yaw);

            _progression?.EnterZone(_active.ZoneId);
            try
            {
                EventBus.Publish(new ZoneChangedEvent(_active.ZoneId, _active.ChapterId));
            }
            catch (Exception exception)
            {
                GameLog.Exception(LogChannel.World, exception, "ZoneChanged publish");
            }

            ZoneChanged?.Invoke(null, _active.ZoneId);
            return true;
        }

        void SubscribeTriggers()
        {
            if (levelBuilder == null) return;
            var triggers = levelBuilder.GetComponentsInChildren<ZoneTrigger>(true);
            for (var i = 0; i < triggers.Length; i++)
            {
                triggers[i].Entered -= OnTriggerEntered;
                triggers[i].Entered += OnTriggerEntered;
            }
        }

        void OnTriggerEntered(ZoneTrigger trigger, GameObject actor)
        {
            TriggerFiredKeyEvent?.Invoke(trigger);

            switch (trigger.TriggerKind)
            {
                case "ZoneTransition":
                    var target = trigger.GetField("targetZone");
                    var checkpoint = trigger.GetField("checkpointOnEnter");
                    if (!string.IsNullOrEmpty(checkpoint))
                        WriteCheckpoint(checkpoint, trigger.TriggerId);
                    RequestTransition(target);
                    break;

                case "ChapterEnd":
                    var nextChapter = trigger.GetField("nextChapter");
                    if (trigger.GetBool("autosave", true))
                        _saves?.WriteCheckpoint(_snapshotter?.Capture(), trigger.TriggerId, trigger.TriggerId, _active?.ZoneId);
                    GameLog.Info(GameLog.Channel.World, $"Chapter '{_active?.ChapterId}' complete → '{nextChapter}'.");
                    break;

                case "Shelter":
                    ShelterChanged?.Invoke(trigger.GetBool("sheltered", true));
                    break;

                case "StalkerEncounter":
                    var encounter = new EncounterHook
                    {
                        TriggerId = trigger.TriggerId,
                        ProfileId = trigger.GetField("profileId"),
                        EncounterKind = trigger.GetField("encounterBeats"),
                        Trigger = trigger
                    };
                    stalkerBridge?.OnEncounterTrigger(encounter);
                    break;

                case "Dialogue":
                    DialogueRequested?.Invoke(trigger.GetField("dialogueId"));
                    break;

                case "ReverbZone":
                case "NarrativeBeat":
                default:
                    if (GameLog.IsEnabled(GameLog.Channel.World))
                        GameLog.Info(GameLog.Channel.World, $"Trigger '{trigger.TriggerId}' ({trigger.TriggerKind}) noted.");
                    break;
            }
        }

        /// <summary>Raised for triggers that start authored dialogue. The narrative layer binds this.</summary>
        public event Action<string> DialogueRequested;

        /// <summary>Raised when the player enters/leaves an authored shelter volume.</summary>
        public event Action<bool> ShelterChanged;

        void ApplyZoneEnvironment(ZoneLayout layout)
        {
            if (weather != null)
            {
                if (Enum.TryParse<WeatherPreset>(layout.WeatherPreset, out var preset))
                    weather.SetPreset(preset, blendOverrideSeconds: 2.5f);
            }

            if (ambience != null && !string.IsNullOrEmpty(layout.AmbienceProfileId))
            {
                // Ambience profiles are authored clips bound by id in the Audio assembly.
                ambience.SetWindIntensity(layout.WindIntensity);
            }

            RenderSettings.fog = true;
        }

        void MovePlayer(Vector3 position, float yaw)
        {
            if (playerTransform == null) return;

            var controller = playerTransform.GetComponent<Chhalawa.Player.FullBody.FirstPersonBodyController>();
            if (controller != null)
            {
                controller.Teleport(position, yaw);
                return;
            }

            playerTransform.position = position;
            playerTransform.rotation = Quaternion.Euler(0f, yaw, 0f);
        }

        /// <summary>Requests a streamed transition. Ignored while another transition is running.</summary>
        public bool RequestTransition(string targetZoneId)
        {
            if (string.IsNullOrEmpty(targetZoneId))
            {
                GameLog.Warn(GameLog.Channel.World, "Transition requested without a target zone.");
                return false;
            }

            if (!_layouts.ContainsKey(targetZoneId))
            {
                GameLog.Error(GameLog.Channel.World, $"Transition target '{targetZoneId}' is not registered.");
                return false;
            }

            if (_transitioning)
            {
                GameLog.Warn(GameLog.Channel.World, $"Transition to '{targetZoneId}' ignored: another transition is in progress.");
                return false;
            }

            if (Time.time - _lastTransitionTime < 1.0f)
            {
                GameLog.Warn(GameLog.Channel.World, "Transition ignored: debounce window.");
                return false;
            }

            StartCoroutine(TransitionRoutine(targetZoneId));
            return true;
        }

        IEnumerator TransitionRoutine(string targetZoneId)
        {
            _transitioning = true;
            var from = _active?.ZoneId;

            yield return FadeTo(1f);

            if (autosaveOnTransition)
                WriteCheckpoint(_active != null ? _active.SpawnPosition.ToString() : null, "autosave.zone_transition");

            if (!TryBuildZone(targetZoneId, Vector3.zero, 0f, out var error))
            {
                GameLog.Error(GameLog.Channel.World, $"Transition failed: {error}");
                _transitioning = false;
                yield return FadeTo(0f);
                yield break;
            }

            TransitionCount++;
            _lastTransitionTime = Time.time;
            LastTransitionMessage = $"{from} → {targetZoneId}";

            yield return FadeTo(0f);

            _transitioning = false;
            ZoneChanged?.Invoke(from, targetZoneId);

            GameLog.Info(GameLog.Channel.World, $"Transition complete: {LastTransitionMessage}");
        }

        IEnumerator FadeTo(float target)
        {
            var elapsed = 0f;
            while (elapsed < transitionFadeSeconds)
            {
                elapsed += Time.unscaledDeltaTime;
                var t = Mathf.Clamp01(elapsed / Mathf.Max(0.01f, transitionFadeSeconds));
                try { EventBus.Publish(new ScreenFadeEvent(Mathf.Lerp(1f - target, target, t))); }
                catch (Exception) { /* fade is cosmetic; never let it break a transition */ }
                yield return null;
            }
        }

        void WriteCheckpoint(string checkpointId, string reason)
        {
            if (_saves == null || _snapshotter == null) return;
            var data = _snapshotter.Capture();
            var zoneId = _active?.ZoneId ?? "z1_highway";
            _saves.WriteCheckpoint(data, string.IsNullOrEmpty(checkpointId) ? reason : checkpointId,
                checkpointId ?? reason, zoneId, reason);
        }

        /// <summary>Applies a loaded save: zone, spawn, and player orientation.</summary>
        public bool ApplyLoadedSave(SaveGameData data)
        {
            if (data == null) return false;

            var zoneId = !string.IsNullOrEmpty(data.narrative.zoneId) ? data.narrative.zoneId : startingZoneId;
            var position = new Vector3(data.player.positionX, data.player.positionY, data.player.positionZ);
            var yaw = data.player.yaw;

            if (!TryBuildZone(zoneId, position, yaw, out var error))
            {
                GameLog.Error(GameLog.Channel.World, $"ApplyLoadedSave failed: {error}");
                return false;
            }

            _snapshotter?.Prime(data);
            _progression?.SetChapter(string.IsNullOrEmpty(data.narrative.chapterId) ? "ch01" : data.narrative.chapterId);
            return true;
        }
    }

}
