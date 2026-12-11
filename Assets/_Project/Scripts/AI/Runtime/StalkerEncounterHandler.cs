// Chhalawa.AI — binds authored encounters to the stalker and reports the radio anomaly state.
using System;
using Chhalawa.Audio;
using Chhalawa.Core;
using Chhalawa.Core.Events;
using Chhalawa.Core.Progression;
using Chhalawa.World.Streaming;
using UnityEngine;

namespace Chhalawa.AI
{
    /// <summary>
    /// The AI layer's implementation of <see cref="StalkerBridge.IEncounterHandler"/>.
    /// Implements the Phase 2 authored sequence: first sighting (lure) → radio anomaly → stalk pass.
    /// </summary>
    public sealed class StalkerEncounterHandler : MonoBehaviour, StalkerBridge.IEncounterHandler
    {
        [SerializeField] StalkerStateMachine stalker;
        [SerializeField] RadioAudio radio;
        [SerializeField] TensionDirector tensionDirector;
        [SerializeField] Transform player;
        [SerializeField] Transform playerView;

        [Header("Authored encounter")]
        [SerializeField] float postEncounterDormantSeconds = 40f;
        [SerializeField] string firstSightingFlag = "flag.ch01.stalker_seen";
        [SerializeField] string encounterCompleteFlag = "flag.ch01.forest_passed";

        IProgressionState _progression;
        float _dormantUntil;
        bool _firstSightingDone;
        bool _encounterRunning;

        public string ActiveEncounterId { get; private set; }
        public bool IsPresent => stalker != null && stalker.IsPresent;
        public bool FirstSightingDone => _firstSightingDone;
        public int EncounterCount { get; private set; }

        public void Bind(StalkerStateMachine machine, RadioAudio radioAudio, TensionDirector director,
            IProgressionState progression, Transform playerTransform, Transform view)
        {
            stalker = machine;
            radio = radioAudio;
            tensionDirector = director;
            _progression = progression;
            player = playerTransform;
            playerView = view;

            if (stalker != null)
            {
                stalker.Configure(player, stalker.Profile);
                stalker.StateChanged -= OnStateChanged;
                stalker.StateChanged += OnStateChanged;
            }

            if (tensionDirector != null) tensionDirector.Configure(player, playerView, stalker);
        }

        void OnDestroy()
        {
            if (stalker != null) stalker.StateChanged -= OnStateChanged;
        }

        void OnStateChanged(StalkerState from, StalkerState to)
        {
            if (radio == null) return;

            // Radio anomaly tracks the entity: stronger when it is present and close.
            var proximity = stalker != null && stalker.IsPresent
                ? Mathf.Clamp01(1f - stalker.DistanceToPlayer / 30f)
                : 0f;
            radio.SetAnomalyProximity(proximity, stalker != null ? stalker.transform.position : (Vector3?)null);

            if (to == StalkerState.Encounter) radio.SetBand(RadioBand.Anomaly);
        }

        public bool HandleEncounter(EncounterHook hook)
        {
            if (hook == null || stalker == null)
            {
                GameLog.Warn(GameLog.Channel.AI, "Encounter hook received with no stalker bound.");
                return false;
            }

            if (Time.time < _dormantUntil)
            {
                GameLog.Info(GameLog.Channel.AI,
                    $"Encounter '{hook.TriggerId}' suppressed: entity dormant for {(_dormantUntil - Time.time):F0}s.");
                return false;
            }

            ActiveEncounterId = hook.TriggerId;
            EncounterCount++;

            // Beat 1: the first sighting is a deliberate, static lure — the player must see it.
            if (!_firstSightingDone)
            {
                _firstSightingDone = true;
                _progression?.SetFlag(firstSightingFlag);

                var lurePosition = ResolveLurePosition();
                stalker.Activate(lurePosition, StalkerState.Lure);
                tensionDirector?.ForceFire("scare.forest.first_sighting");
                GameLog.Info(GameLog.Channel.AI, $"Authored encounter '{hook.TriggerId}': first sighting at {lurePosition}.");
                return true;
            }

            // Beat 2: radio anomaly + stalk pass.
            if (radio != null)
            {
                radio.SetPowered(true);
                radio.SetBand(RadioBand.Anomaly);
                radio.SetAnomalyProximity(0.9f, stalker.transform.position);
            }

            stalker.Activate(ResolveLurePosition(), StalkerState.Stalk);
            _encounterRunning = true;
            _progression?.SetFlag(encounterCompleteFlag);
            GameLog.Info(GameLog.Channel.AI, $"Authored encounter '{hook.TriggerId}': stalk pass engaged.");
            return true;
        }

        Vector3 ResolveLurePosition()
        {
            // Authored: the guard-hut clearing, 12 m down-trail and slightly off the player's sightline.
            var basePosition = stalker.transform.position;
            if (player == null) return basePosition;

            var toStalker = basePosition - player.position;
            return player.position + toStalker.normalized * Mathf.Clamp(toStalker.magnitude, 10f, 16f);
        }

        void Update()
        {
            if (!_encounterRunning) return;
            if (stalker == null) { _encounterRunning = false; return; }

            if (stalker.State is StalkerState.Retreat or StalkerState.Patrol)
            {
                _encounterRunning = false;
                _dormantUntil = Time.time + postEncounterDormantSeconds;
                if (tensionDirector != null) tensionDirector.SetPlayerInDark(false);
                GameLog.Info(GameLog.Channel.AI, "Encounter resolved; entity dormant.");
            }
        }

        public void SetDormant(bool dormant)
        {
            if (dormant)
            {
                _dormantUntil = float.PositiveInfinity;
                stalker?.Deactivate();
            }
            else
            {
                _dormantUntil = 0f;
            }
        }

        /// <summary>Wired by the AI installer so the scare library can play its authored cues.</summary>
        public void PlayScareCue(ScareEventDefinition definition, AudioService audio)
        {
            if (definition == null || audio == null) return;
            if (definition.cue == null) return;

            var position = player != null ? player.position : transform.position;
            audio.PlayOneShot(definition.cue, position, AudioBus.Sfx, definition.volume, 0.02f, 3f, 40f);

            if (!string.IsNullOrEmpty(definition.subtitleKey))
            {
                try
                {
                    EventBus.Publish(new SubtitleEvent("speaker.narrator", definition.subtitleKey, 3.5f, false));
                }
                catch (Exception error)
                {
                    GameLog.Exception(LogChannel.AI, error, "Scare subtitle");
                }
            }
        }
    }
}
