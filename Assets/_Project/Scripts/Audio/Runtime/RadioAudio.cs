// Chhalawa.Audio — Pocket Radio: three bands, directional anomaly cues, authored broadcast routing.
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using UnityEngine;

namespace Chhalawa.Audio
{
    public enum RadioBand
    {
        OrdinaryStatic = 0,
        PahadiFolk = 1,
        Anomaly = 2
    }

    [Serializable]
    public sealed class RadioBroadcast
    {
        [Tooltip("Stable id authored in Content/Dialogues; referenced by clue and dialogue assets.")]
        public string broadcastId = "rd_dhaba_warning";
        public AudioClip clip;
        [TextArea(2, 5)] public string subtitleKey = "dialogue.dhaba.radio_warning";
        public RadioBand band = RadioBand.PahadiFolk;
        [Range(0f, 1f)] public float signalStrength = 1f;
        public bool oneShot;
    }

    /// <summary>
    /// Drives the radio handoff object: tuning sweeps between three bands, distortion responds to
    /// authored encounter proximity, and the anomaly band is directional (audio pan + radio tilt).
    /// No randomization is used for story-critical cues — broadcasts are authored and locatable.
    /// </summary>
    public sealed class RadioAudio : MonoBehaviour
    {
        [Header("Sources")]
        [SerializeField] AudioSource broadcastSource;
        [SerializeField] AudioSource staticSource;
        [SerializeField] AudioSource anomalySource;

        [Header("Authored content")]
        [SerializeField] RadioBroadcast[] broadcasts = Array.Empty<RadioBroadcast>();
        [SerializeField] AudioClip staticLoop;
        [SerializeField] AudioClip anomalyLoop;
        [SerializeField] AudioClip tuningClick;

        [Header("Tuning")]
        [SerializeField] float tuneSweepSeconds = 0.45f;
        [SerializeField] float staticBaseVolume = 0.22f;
        [SerializeField] float anomalyMaxDistance = 35f;

        readonly Dictionary<string, RadioBroadcast> _byId = new Dictionary<string, RadioBroadcast>(16);
        RadioBand _band = RadioBand.OrdinaryStatic;
        float _signal;
        float _anomalyProximity;
        float _tuneProgress = 1f;
        bool _powered;
        RadioBroadcast _playing;

        public RadioBand Band => _band;
        public bool IsPowered => _powered;
        public bool IsPlayingBroadcast => broadcastSource != null && broadcastSource.isPlaying;
        public string CurrentBroadcastId => _playing?.broadcastId;
        public float SignalStrength => _signal;

        public event Action<RadioBand> BandChanged;
        public event Action<RadioBroadcast> BroadcastStarted;
        public event Action<RadioBroadcast> BroadcastFinished;

        void Awake()
        {
            _byId.Clear();
            for (var i = 0; i < broadcasts.Length; i++)
            {
                if (broadcasts[i] == null || string.IsNullOrEmpty(broadcasts[i].broadcastId)) continue;
                _byId[broadcasts[i].broadcastId] = broadcasts[i];
            }

            if (staticSource != null && staticLoop != null)
            {
                staticSource.clip = staticLoop;
                staticSource.loop = true;
                staticSource.playOnAwake = false;
                staticSource.volume = 0f;
            }

            if (anomalySource != null && anomalyLoop != null)
            {
                anomalySource.clip = anomalyLoop;
                anomalySource.loop = true;
                anomalySource.playOnAwake = false;
                anomalySource.volume = 0f;
            }
        }

        public void SetPowered(bool powered)
        {
            _powered = powered;
            if (powered)
            {
                if (staticSource != null && !staticSource.isPlaying) staticSource.Play();
                if (anomalySource != null && !anomalySource.isPlaying) anomalySource.Play();
            }
            else
            {
                staticSource?.Stop();
                anomalySource?.Stop();
                broadcastSource?.Stop();
            }
        }

        /// <summary>Cycles OrdinaryStatic → PahadiFolk → Anomaly → OrdinaryStatic (radio knob).</summary>
        public RadioBand CycleBand(bool forward = true)
        {
            var next = (int)_band + (forward ? 1 : -1);
            if (next > (int)RadioBand.Anomaly) next = 0;
            if (next < 0) next = (int)RadioBand.Anomaly;
            SetBand((RadioBand)next);
            return _band;
        }

        public void SetBand(RadioBand band)
        {
            if (_band == band) return;
            _band = band;
            _tuneProgress = 0f;
            if (tuningClick != null && broadcastSource != null)
                broadcastSource.PlayOneShot(tuningClick, 0.5f);
            BandChanged?.Invoke(_band);
        }

        /// <summary>
        /// Encounter hook: the stalker and authored anomaly volumes push proximity 0..1 which raises
        /// distortion. Directional panning uses the vector from radio to the anomaly source.
        /// </summary>
        public void SetAnomalyProximity(float proximity01, Vector3? sourcePosition = null)
        {
            _anomalyProximity = Mathf.Clamp01(proximity01);

            if (sourcePosition.HasValue && anomalySource != null)
            {
                var toSource = sourcePosition.Value - transform.position;
                var distance = toSource.magnitude;
                anomalySource.spatialBlend = 0.85f;
                anomalySource.maxDistance = anomalyMaxDistance;
                anomalySource.transform.position = Vector3.Lerp(transform.position, sourcePosition.Value,
                    Mathf.Clamp01(1f - distance / Mathf.Max(0.01f, anomalyMaxDistance)));
            }

            _signal = ComputeSignal();
        }

        float ComputeSignal()
        {
            var bandWeight = _band switch
            {
                RadioBand.Anomaly => 1f,
                RadioBand.PahadiFolk => 0.65f,
                _ => 0.25f
            };
            return Mathf.Clamp01(bandWeight * (0.5f + 0.5f * _anomalyProximity));
        }

        void Update()
        {
            if (_tuneProgress < 1f) _tuneProgress = Mathf.Min(1f, _tuneProgress + Time.deltaTime / tuneSweepSeconds);

            var tuned = _tuneProgress >= 1f;
            var staticTarget = !_powered ? 0f : staticBaseVolume * (1f -(_band == RadioBand.Anomaly ? _anomalyProximity : 0f)) + (tuned ? 0f : 0.12f);
            var anomalyTarget = !_powered ? 0f : _band == RadioBand.Anomaly ? _anomalyProximity * 0.85f : 0f;

            if (staticSource != null)
                staticSource.volume = Mathf.MoveTowards(staticSource.volume, staticTarget, Time.deltaTime * 1.5f);
            if (anomalySource != null)
                anomalySource.volume = Mathf.MoveTowards(anomalySource.volume, anomalyTarget, Time.deltaTime * 1.5f);
            if (broadcastSource != null && _powered && _band != RadioBand.Anomaly)
                broadcastSource.volume = Mathf.MoveTowards(broadcastSource.volume, tuned ? 1f : 0.15f, Time.deltaTime * 2f);
        }

        /// <summary>Plays an authored broadcast by id. Returns false if unknown or already played (oneShot).</summary>
        public bool PlayBroadcast(string broadcastId, bool interrupt = true)
        {
            if (!_powered)
            {
                GameLog.Warn(GameLog.Channel.Audio, "Radio broadcast requested while radio is off.");
                return false;
            }

            if (!_byId.TryGetValue(broadcastId, out var broadcast) || broadcast.clip == null)
            {
                GameLog.Warn(GameLog.Channel.Audio, $"Unknown or silent broadcast '{broadcastId}'.");
                return false;
            }

            if (broadcastSource == null) return false;
            if (!interrupt && broadcastSource.isPlaying) return false;

            broadcastSource.Stop();
            broadcastSource.clip = broadcast.clip;
            broadcastSource.loop = !broadcast.oneShot;
            broadcastSource.spatialBlend = 0.2f;
            broadcastSource.Play();

            _playing = broadcast;
            SetBand(broadcast.band);
            _signal = ComputeSignal() * broadcast.signalStrength;
            BroadcastStarted?.Invoke(broadcast);
            return true;
        }

        public void StopBroadcast()
        {
            broadcastSource?.Stop();
            if (_playing != null)
            {
                BroadcastFinished?.Invoke(_playing);
                _playing = null;
            }
        }

        void UpdateBroadcastCompletion()
        {
            if (_playing == null || broadcastSource == null) return;
            if (broadcastSource.isPlaying) return;
            BroadcastFinished?.Invoke(_playing);
            _playing = null;
        }

        void LateUpdate() => UpdateBroadcastCompletion();

        public bool TryGetBroadcast(string id, out RadioBroadcast broadcast) => _byId.TryGetValue(id, out broadcast);
    }
}
