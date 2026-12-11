// Chhalawa.Audio — layered wind/forest/interior ambience with weather response and reverb zones.
using System;
using System.Collections.Generic;
using UnityEngine;
using UnityEngine.Audio;

namespace Chhalawa.Audio
{
    [Serializable]
    public sealed class AmbienceLayer
    {
        public string id = "wind_low";
        public AudioClip clip;
        [Range(0f, 1f)] public float baseVolume = 0.6f;
        [Range(0f, 1f)] public float windResponse = 0.5f;
        [Range(0f, 1f)] public float indoorMask = 1f;
        public AudioBus bus = AudioBus.Ambience;
        public bool loop = true;
    }

    /// <summary>
    /// Three-layer ambience (base wind, deodar canopy hiss, distant bells/dogs) cross-faded by
    /// weather intensity and indoor/outdoor state. One AudioSource per layer avoids per-frame allocation.
    /// </summary>
    public sealed class AmbienceDirector : MonoBehaviour
    {
        [SerializeField] AmbienceLayer[] layers = Array.Empty<AmbienceLayer>();
        [SerializeField] AudioMixerGroup ambienceMixerGroup;
        [SerializeField] float crossfadeSeconds = 0.75f;
        [SerializeField] float windSmoothingPerSecond = 0.6f;

        readonly List<AudioSource> _sources = new List<AudioSource>(8);
        float _windIntensity = 0.35f;
        float _windTarget = 0.35f;
        bool _indoors;

        public float WindIntensity => _windIntensity;
        public bool Indoors => _indoors;

        void Awake()
        {
            for (var i = 0; i < layers.Length; i++)
            {
                var layer = layers[i];
                if (layer?.clip == null) continue;

                var host = new GameObject($"Ambience_{layer.id}");
                host.transform.SetParent(transform, false);
                var source = host.AddComponent<AudioSource>();
                source.clip = layer.clip;
                source.loop = layer.loop;
                source.playOnAwake = false;
                source.spatialBlend = 0f;
                source.volume = 0f;
                source.outputAudioMixerGroup = ambienceMixerGroup;
                source.Play();
                _sources.Add(source);
            }
        }

        /// <summary>Weather hook: 0 = still, 1 = blizzard. Blizzard raises wind and canopy layers.</summary>
        public void SetWindIntensity(float intensity01)
        {
            _windTarget = Mathf.Clamp01(intensity01);
        }

        public void SetIndoors(bool indoors)
        {
            if (_indoors == indoors) return;
            _indoors = indoors;
            AudioLowPassFilter lowPass = GetComponent<AudioLowPassFilter>();
            if (lowPass == null) lowPass = gameObject.AddComponent<AudioLowPassFilter>();
            lowPass.cutoffFrequency = indoors ? 1400f : 22000f;
            lowPass.lowpassResonanceQ = indoors ? 1.2f : 0.7f;
        }

        void Update()
        {
            if (Mathf.Abs(_windIntensity - _windTarget) > 0.001f)
                _windIntensity = Mathf.MoveTowards(_windIntensity, _windTarget, windSmoothingPerSecond * Time.deltaTime);

            for (var i = 0; i < layers.Length && i < _sources.Count; i++)
            {
                var layer = layers[i];
                var source = _sources[i];
                if (layer == null || source == null) continue;

                var windGain = Mathf.Lerp(1f - layer.windResponse, 1f + layer.windResponse, _windIntensity);
                var indoorGain = _indoors ? layer.indoorMask : 1f;
                var target = layer.baseVolume * windGain * indoorGain;

                source.volume = Mathf.MoveTowards(source.volume, Mathf.Clamp01(target),
                    Time.unscaledDeltaTime / Mathf.Max(0.01f, crossfadeSeconds));
            }
        }

        /// <summary>One-shot stingers for authored atmospherics (distant dog, cable creak, temple bell).</summary>
        public void PlayStinger(AudioClip clip, Vector3 position, float volume = 0.7f, AudioService audio = null)
        {
            if (clip == null) return;
            if (audio != null)
            {
                audio.PlayOneShot(clip, position, AudioBus.Ambience, volume, 0.02f, 6f, 90f);
                return;
            }

            var source = gameObject.AddComponent<AudioSource>();
            source.spatialBlend = 1f;
            source.clip = clip;
            source.volume = volume;
            source.Play();
            Destroy(source, clip.length + 0.2f);
        }
    }

    /// <summary>Trigger volume that switches ambience filtering and the mixer reverb snapshot.</summary>
    [RequireComponent(typeof(Collider))]
    public sealed class ReverbZoneTrigger : MonoBehaviour
    {
        [SerializeField] ReverbZone zone = ReverbZone.MansionRoom;
        [SerializeField] AudioReverbPreset indoorPreset = AudioReverbPreset.Room;
        [SerializeField] AmbienceDirector director;
        [SerializeField] AudioReverbZone reverbZone;

        int _occupants;

        void Reset()
        {
            var collider = GetComponent<Collider>();
            collider.isTrigger = true;
            if (director == null) director = FindObjectOfType<AmbienceDirector>();
        }

        void OnTriggerEnter(Collider other)
        {
            if (!IsPlayer(other)) return;
            _occupants++;
            ApplyEntered();
        }

        void OnTriggerExit(Collider other)
        {
            if (!IsPlayer(other)) return;
            _occupants = Mathf.Max(0, _occupants - 1);
            if (_occupants == 0) ApplyExited();
        }

        static bool IsPlayer(Collider other) => other.CompareTag("Player");

        void ApplyEntered()
        {
            // The forest zone is outdoors; every other reverb zone is an enclosed space.
            if (director != null) director.SetIndoors(zone != ReverbZone.OpenAirForest);
            if (reverbZone != null) reverbZone.enabled = true;
        }

        void ApplyExited()
        {
            if (director != null) director.SetIndoors(false);
            if (reverbZone != null) reverbZone.enabled = false;
        }
    }
}
