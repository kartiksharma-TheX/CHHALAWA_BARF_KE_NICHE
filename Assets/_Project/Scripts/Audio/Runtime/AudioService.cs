// Chhalawa.Audio — mixer routing, quiet mode, voice ducking and a pooled one-shot layer.
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using Chhalawa.Core.Settings;
using UnityEngine;
using UnityEngine.Audio;

namespace Chhalawa.Audio
{
    /// <summary>
    /// Owns the AudioMixer and translates <see cref="GameSettingsData"/> volumes into dB.
    /// Quiet mode is a real loudness limiter (not just a volume cut): it compresses the dynamic
    /// range of audio stingers so players in shared rooms are not startled — per GDD §11.
    /// </summary>
    public sealed class AudioService : IGameService, IDisposable
    {
        const float MinDb = -80f;
        const float VoiceOverDuckDb = -6f;
        const float QuietModeStingerLimitDb = -14f;

        readonly AudioMixer _mixer;
        readonly Dictionary<AudioBus, string> _parameterByBus = new Dictionary<AudioBus, string>(8);
        readonly List<AudioSource> _oneShotPool = new List<AudioSource>(16);

        Transform _poolRoot;
        GameSettingsData _settings = new GameSettingsData();
        bool _voicePlaying;

        public AudioService(AudioMixer mixer = null, Transform poolRoot = null)
        {
            _mixer = mixer;
            _poolRoot = poolRoot;

            foreach (AudioBus bus in Enum.GetValues(typeof(AudioBus)))
            {
                // Exposed mixer parameters are authored as "<Bus>Volume" in the mixer asset.
                _parameterByBus[bus] = AudioBusNames.For(bus) + "Volume";
            }

            if (_mixer == null)
                GameLog.Warn(GameLog.Channel.Audio,
                    "AudioService started without an AudioMixer. Volumes will apply to AudioListener only.");
        }

        public bool IsQuietMode => _settings.quietMode;
        public bool MixerAvailable => _mixer != null;
        public int ActiveOneShots { get; private set; }

        public void OnServicesReady() { }

        /// <summary>Binds settings so every volume slider change is reflected immediately.</summary>
        public void Bind(SettingsService settings)
        {
            if (settings == null) return;
            settings.Changed += OnSettingsChanged;
            ApplySettings(settings.Current);
        }

        void OnSettingsChanged(object sender, SettingsChangedEventArgs args) => ApplySettings(args.Settings);

        public void ApplySettings(GameSettingsData settings)
        {
            if (settings == null) return;
            _settings = settings;

            // Quiet mode clamps the master bus; per-bus volumes stay relative to it.
            var masterScale = settings.quietMode ? 0.55f : 1f;
            SetBusVolume(AudioBus.Master, settings.masterVolume * masterScale);
            SetBusVolume(AudioBus.Music, settings.musicVolume);
            SetBusVolume(AudioBus.Sfx, settings.sfxVolume);
            SetBusVolume(AudioBus.Voice, settings.voiceVolume);
            SetBusVolume(AudioBus.Radio, settings.radioVolume);
            SetBusVolume(AudioBus.Ambience, settings.sfxVolume * 0.9f);
            SetBusVolume(AudioBus.UI, settings.sfxVolume);

            AudioListener.volume = 1f;
            if (settings.spatialAudio)
            {
                // The spatializer plugin itself is a project-level Audio setting
                // (AudioManager.asset); AudioConfiguration has no runtime field for
                // it and SetSpatializerPluginName is editor-only.
                var config = AudioSettings.GetConfiguration();
                config.dspBufferSize = 512;
                AudioSettings.Reset(config);
            }

            if (settings.quietMode) ApplyQuietLimiter(); else RestoreLimiter();
        }

        void ApplyQuietLimiter()
        {
            SetBusVolume(AudioBus.Sfx, Mathf.Min(_settings.sfxVolume, 0.8f));
            // The mixer's authored "StingerLimit" parameter drives an authored compressor on Sfx/Radio.
            SetMixerFloat("StingerLimitDb", QuietModeStingerLimitDb);
            SetMixerFloat("QuietModeActive", 1f);
        }

        void RestoreLimiter()
        {
            SetMixerFloat("StingerLimitDb", 0f);
            SetMixerFloat("QuietModeActive", 0f);
        }

        public void SetBusVolume(AudioBus bus, float linear01)
        {
            var value = Mathf.Clamp01(Guard.Finite(linear01, 1f));
            var db = value <= 0.0001f ? MinDb : Mathf.Log10(value) * 20f;
            SetMixerFloat(_parameterByBus[bus], db);
        }

        void SetMixerFloat(string parameter, float value)
        {
            if (_mixer == null || string.IsNullOrEmpty(parameter)) return;
            _mixer.SetFloat(parameter, value);
        }

        /// <summary>Ducks music/ambience while a voice line plays (used by dialogue and radio broadcasts).</summary>
        public void SetVoiceActive(bool active, bool duckMusic = true)
        {
            if (_voicePlaying == active) return;
            _voicePlaying = active;

            if (!duckMusic) return;

            SetBusVolume(AudioBus.Music, _settings.musicVolume * (active ? 0.45f : 1f));
            SetBusVolume(AudioBus.Ambience, _settings.sfxVolume * (active ? 0.6f : 0.9f));
            if (_mixer != null) _mixer.SetFloat("VoiceDuckDb", active ? VoiceOverDuckDb : 0f);
        }

        /// <summary>Plays a one-shot on the pooled sources, routing to the requested bus.</summary>
        public AudioSource PlayOneShot(AudioClip clip, Vector3 position, AudioBus bus = AudioBus.Sfx,
            float volume = 1f, float pitchJitter = 0.06f, float minDistance = 2f, float maxDistance = 40f)
        {
            if (clip == null) return null;

            var source = Rent();
            if (source == null) return null;

            source.transform.position = position;
            source.clip = clip;
            source.volume = Mathf.Clamp01(volume);
            source.pitch = 1f + UnityEngine.Random.Range(-pitchJitter, pitchJitter);
            source.minDistance = minDistance;
            source.maxDistance = maxDistance;
            source.rolloffMode = AudioRolloffMode.Linear;
            source.outputAudioMixerGroup = GetMixerGroup(bus);
            source.gameObject.SetActive(true);
            source.Play();
            ActiveOneShots++;
            return source;
        }

        public AudioMixerGroup GetMixerGroup(AudioBus bus)
        {
            if (_mixer == null) return null;
            var groups = _mixer.FindMatchingGroups(AudioBusNames.For(bus));
            return groups.Length > 0 ? groups[0] : null;
        }

        AudioSource Rent()
        {
            for (var i = 0; i < _oneShotPool.Count; i++)
            {
                var candidate = _oneShotPool[i];
                if (candidate == null) continue;
                if (candidate.isPlaying) continue;
                return candidate;
            }

            if (_oneShotPool.Count >= 24)
            {
                GameLog.Warn(GameLog.Channel.Audio, "One-shot pool exhausted; dropping a sound to protect the budget.");
                return null;
            }

            var host = new GameObject($"PooledAudio_{_oneShotPool.Count:00}");
            if (_poolRoot != null) host.transform.SetParent(_poolRoot, false);
            var source = host.AddComponent<AudioSource>();
            source.playOnAwake = false;
            source.spatialBlend = 1f;
            source.dopplerLevel = 0.1f;
            source.rolloffMode = AudioRolloffMode.Linear;
            _oneShotPool.Add(source);
            return source;
        }

        /// <summary>Stops every pooled source — used when unloading a zone or on scene teardown.</summary>
        public void StopAllOneShots()
        {
            for (var i = 0; i < _oneShotPool.Count; i++)
            {
                var source = _oneShotPool[i];
                if (source != null && source.isPlaying) source.Stop();
            }
            ActiveOneShots = 0;
        }

        public void Dispose()
        {
            StopAllOneShots();
            _oneShotPool.Clear();
            _mixer?.SetFloat("VoiceDuckDb", 0f);
        }
    }
}
