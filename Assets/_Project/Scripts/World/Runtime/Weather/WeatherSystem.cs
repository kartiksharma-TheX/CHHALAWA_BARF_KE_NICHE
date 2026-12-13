// Chhalawa.World — authored winter weather: snowfall, wind, mist, blizzard visibility ramp.
using System;
using Chhalawa.Audio;
using Chhalawa.Core;
using Chhalawa.Core.Settings;
using UnityEngine;
using UnityEngine.Rendering;

namespace Chhalawa.World.Weather
{
    public enum WeatherPreset
    {
        Clear = 0,
        FirstSnow = 1,
        SteadySnow = 2,
        Blizzard = 3,
        Whiteout = 4
    }

    [Serializable]
    public struct WeatherState
    {
        public float windIntensity01;
        public Vector3 windDirection;
        public float snowfallRate01;
        public float fogDensity;
        public float visibilityMeters;
        public Color fogColor;

        public static WeatherState For(WeatherPreset preset) => preset switch
        {
            WeatherPreset.Clear => new WeatherState
            {
                windIntensity01 = 0.18f, windDirection = Quaternion.Euler(0f, 210f, 0f) * Vector3.forward,
                snowfallRate01 = 0.05f, fogDensity = 0.004f, visibilityMeters = 90f,
                fogColor = new Color(0.72f, 0.78f, 0.86f)
            },
            WeatherPreset.FirstSnow => new WeatherState
            {
                windIntensity01 = 0.32f, windDirection = Quaternion.Euler(0f, 225f, 0f) * Vector3.forward,
                snowfallRate01 = 0.45f, fogDensity = 0.009f, visibilityMeters = 60f,
                fogColor = new Color(0.78f, 0.82f, 0.88f)
            },
            WeatherPreset.SteadySnow => new WeatherState
            {
                windIntensity01 = 0.48f, windDirection = Quaternion.Euler(0f, 240f, 0f) * Vector3.forward,
                snowfallRate01 = 0.62f, fogDensity = 0.014f, visibilityMeters = 45f,
                fogColor = new Color(0.74f, 0.79f, 0.85f)
            },
            WeatherPreset.Blizzard => new WeatherState
            {
                windIntensity01 = 0.86f, windDirection = Quaternion.Euler(0f, 265f, 0f) * Vector3.forward,
                snowfallRate01 = 1.0f, fogDensity = 0.05f, visibilityMeters = 25f,
                fogColor = new Color(0.68f, 0.72f, 0.78f)
            },
            _ => new WeatherState
            {
                windIntensity01 = 1.0f, windDirection = Quaternion.Euler(0f, 280f, 0f) * Vector3.forward,
                snowfallRate01 = 1.0f, fogDensity = 0.16f, visibilityMeters = 6f,
                fogColor = new Color(0.86f, 0.88f, 0.92f)
            }
        };
    }

    /// <summary>
    /// Blends authored weather presets over time and pushes the shared state to fog, snow particles,
    /// ambience and the snow shader. Blizzard visibility ramps from 25 m toward 6 m (GDD §6), which is
    /// expressed as exponential fog density so it stays resolution-independent.
    /// </summary>
    public sealed class WeatherSystem : MonoBehaviour
    {
        [Header("State")]
        [SerializeField] WeatherPreset preset = WeatherPreset.FirstSnow;
        [SerializeField] float blendSeconds = 12f;

        [Header("Renderers")]
        [SerializeField] ParticleSystem snowfall;
        [SerializeField] ParticleSystem groundMist;
        [SerializeField] ParticleSystem blizzardSheets;
        [SerializeField] WindZone windZone;
        [SerializeField] bool driveFog = true;

        [Header("Quality")]
        [SerializeField] int particlesHigh = 2400;
        [SerializeField] int particlesMedium = 1200;
        [SerializeField] int particlesLow = 500;

        SettingsService _settings;
        AmbienceDirector _ambience;

        WeatherState _from;
        WeatherState _to;
        WeatherState _current;
        float _blendTimer = 1f;
        ParticleSystem.EmissionModule _snowEmission;
        ParticleSystem.MainModule _snowMain;
        float _maxSnowRate = 320f;

        public WeatherState CurrentState => _current;
        public WeatherPreset Preset => preset;

        public event Action<WeatherPreset> WeatherChanged;

        public void Bind(SettingsService settings, AmbienceDirector ambience)
        {
            _settings = settings;
            _ambience = ambience;
            if (settings != null)
            {
                settings.Changed += OnSettingsChanged;
                ApplyQuality(settings.Current);
            }
        }

        void OnDestroy()
        {
            if (_settings != null) _settings.Changed -= OnSettingsChanged;
        }

        void OnSettingsChanged(object sender, SettingsChangedEventArgs args) => ApplyQuality(args.Settings);

        void Awake()
        {
            _current = WeatherState.For(preset);
            _from = _current;
            _to = _current;

            if (snowfall != null)
            {
                _snowEmission = snowfall.emission;
                _snowMain = snowfall.main;
                _maxSnowRate = Mathf.Max(60f, snowfall.main.maxParticles * 0.26f);
            }
        }

        void Start() => ApplyToRenderers(_current);

        /// <summary>Blends to a preset. Instant when <paramref name="blendSeconds"/> is zero.</summary>
        public void SetPreset(WeatherPreset next, float blendOverrideSeconds = -1f)
        {
            if (preset == next && _blendTimer >= 1f) return;

            preset = next;
            _from = _current;
            _to = WeatherState.For(next);
            _blendTimer = 0f;
            if (blendOverrideSeconds >= 0f) blendSeconds = blendOverrideSeconds;
            if (blendSeconds <= 0.001f) _blendTimer = 1f;

            WeatherChanged?.Invoke(next);
            GameLog.Info(GameLog.Channel.World, $"Weather → {next} (visibility target {_to.visibilityMeters:F0} m)");
        }

        void Update()
        {
            if (_blendTimer < 1f)
            {
                _blendTimer = Mathf.Min(1f, _blendTimer + Time.deltaTime / Mathf.Max(0.01f, blendSeconds));
                var t = Mathf.SmoothStep(0f, 1f, _blendTimer);
                _current = Lerp(_from, _to, t);
            }
            else
            {
                _current = _to;
            }

            ApplyToRenderers(_current);
        }

        static WeatherState Lerp(WeatherState a, WeatherState b, float t) => new WeatherState
        {
            windIntensity01 = Mathf.Lerp(a.windIntensity01, b.windIntensity01, t),
            windDirection = Vector3.Slerp(a.windDirection, b.windDirection, t),
            snowfallRate01 = Mathf.Lerp(a.snowfallRate01, b.snowfallRate01, t),
            fogDensity = Mathf.Lerp(a.fogDensity, b.fogDensity, t),
            visibilityMeters = Mathf.Lerp(a.visibilityMeters, b.visibilityMeters, t),
            fogColor = Color.Lerp(a.fogColor, b.fogColor, t)
        };

        void ApplyToRenderers(WeatherState state)
        {
            if (driveFog && RenderSettings.fogMode != FogMode.ExponentialSquared)
                RenderSettings.fogMode = FogMode.ExponentialSquared;

            if (driveFog && RenderSettings.fog)
            {
                RenderSettings.fogDensity = state.fogDensity;
                RenderSettings.fogColor = state.fogColor;
            }

            if (windZone != null)
            {
                windZone.windMain = state.windIntensity01 * 4.2f;
                windZone.windTurbulence = state.windIntensity01 * 2.2f;
                windZone.windPulseMagnitude = state.windIntensity01 * 0.6f;
                windZone.transform.rotation = Quaternion.LookRotation(state.windDirection);
            }

            if (snowfall != null)
            {
                _snowEmission.rateOverTime = state.snowfallRate01 * _maxSnowRate;
                var velocity = _snowMain.startSpeed;
                velocity.constant = Mathf.Lerp(0.8f, 3.4f, state.snowfallRate01);
                _snowMain.startSpeed = velocity;
                var rotation = _snowMain.startRotation;
                rotation.constant = state.windIntensity01 * 0.6f;
                _snowMain.startRotation = rotation;
            }

            if (blizzardSheets != null)
                SetEmissionActive(blizzardSheets, state.windIntensity01 > 0.7f);

            if (groundMist != null)
                SetEmissionActive(groundMist, state.fogDensity > 0.006f);

            if (_ambience != null) _ambience.SetWindIntensity(state.windIntensity01);
        }

        static void SetEmissionActive(ParticleSystem system, bool active)
        {
            if (system == null) return;
            var emission = system.emission;
            emission.enabled = active;
        }

        void ApplyQuality(GameSettingsData data)
        {
            if (data == null || snowfall == null) return;

            var target = data.qualityPreset switch
            {
                QualityPreset.Low => particlesLow,
                QualityPreset.Medium => particlesMedium,
                _ => particlesHigh
            };

            // MainModule is a write-through wrapper: assigning properties on it
            // mutates the particle system directly; ParticleSystem.main itself
            // is get-only (CS0200).
            var main = snowfall.main;
            main.maxParticles = Mathf.RoundToInt(target * Mathf.Clamp01(data.snowDensity == 0f ? 1f : data.snowDensity));
        }

        /// <summary>Snow accumulation amount used by the snow shader's global mask.</summary>
        public float Accumulation01 { get; private set; } = 0.35f;

        void LateUpdate()
        {
            // Accumulation grows with steady snowfall and decays only in clear weather.
            var target = Mathf.Clamp01(_current.snowfallRate01);
            Accumulation01 = Mathf.MoveTowards(Accumulation01, target, Time.deltaTime * 0.01f);
            Shader.SetGlobalFloat(ShaderIds.SnowAccumulation, Accumulation01);
            Shader.SetGlobalFloat(ShaderIds.WindIntensity, _current.windIntensity01);
            Shader.SetGlobalVector(ShaderIds.WindDirection, _current.windDirection.normalized);
            Shader.SetGlobalFloat(ShaderIds.VisibilityMeters, _current.visibilityMeters);
        }
    }

    /// <summary>Global shader property ids shared by the snow, wind and mist shaders.</summary>
    public static class ShaderIds
    {
        public static readonly int SnowAccumulation = Shader.PropertyToID("_SnowAccumulation");
        public static readonly int WindIntensity = Shader.PropertyToID("_WindIntensity");
        public static readonly int WindDirection = Shader.PropertyToID("_WindDirection");
        public static readonly int VisibilityMeters = Shader.PropertyToID("_VisibilityMeters");
        public static readonly int SnowFootprintMap = Shader.PropertyToID("_SnowFootprintMap");
        public static readonly int SnowFootprintTexelSize = Shader.PropertyToID("_SnowFootprintTexelSize");
        public static readonly int SnowDeformationStrength = Shader.PropertyToID("_SnowDeformationStrength");
        public static readonly int GlobalSnowDepth = Shader.PropertyToID("_GlobalSnowDepth");
    }
}
