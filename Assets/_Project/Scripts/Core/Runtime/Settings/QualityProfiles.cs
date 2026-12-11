// Chhalawa.Core — quality preset table shared by runtime apply logic and editor validation.
using System;
using System.Collections.Generic;

namespace Chhalawa.Core.Settings
{
    /// <summary>
    /// Authored quality tiers. Android never receives different assets — only these scalars change,
    /// per GDD §2 "Quality settings may scale GPU-heavy effects".
    /// </summary>
    public readonly struct QualityProfile
    {
        public QualityProfile(
            QualityPreset preset,
            float renderScale,
            int shadowQuality,
            float shadowDistance,
            float fogQuality,
            float snowDensity,
            float reflectionUpdateHz,
            int particleDensityPercent,
            int targetFps,
            bool motionBlurAllowed,
            bool planarReflections)
        {
            Preset = preset;
            RenderScale = renderScale;
            ShadowQuality = shadowQuality;
            ShadowDistance = shadowDistance;
            FogQuality = fogQuality;
            SnowDensity = snowDensity;
            ReflectionUpdateHz = reflectionUpdateHz;
            ParticleDensityPercent = particleDensityPercent;
            TargetFps = targetFps;
            MotionBlurAllowed = motionBlurAllowed;
            PlanarReflections = planarReflections;
        }

        public QualityPreset Preset { get; }
        public float RenderScale { get; }
        public int ShadowQuality { get; }
        public float ShadowDistance { get; }
        public float FogQuality { get; }
        public float SnowDensity { get; }
        public float ReflectionUpdateHz { get; }
        public int ParticleDensityPercent { get; }
        public int TargetFps { get; }
        public bool MotionBlurAllowed { get; }
        public bool PlanarReflections { get; }

        public string Label => Preset switch
        {
            QualityPreset.Low => "Low",
            QualityPreset.Medium => "Medium",
            QualityPreset.High => "High",
            QualityPreset.Ultra => "Ultra",
            _ => "High"
        };
    }

    public static class QualityProfiles
    {
        // Windows x64 Ultra intentionally exceeds the Android tiers; Android flagships map to High.
        static readonly Dictionary<QualityPreset, QualityProfile> s_profiles = new Dictionary<QualityPreset, QualityProfile>
        {
            [QualityPreset.Low] = new QualityProfile(QualityPreset.Low, 0.70f, 1, 24f, 0.5f, 0.4f, 0f, 40, 30, false, false),
            [QualityPreset.Medium] = new QualityProfile(QualityPreset.Medium, 0.85f, 2, 35f, 0.75f, 0.7f, 15f, 70, 30, false, false),
            [QualityPreset.High] = new QualityProfile(QualityPreset.High, 1.0f, 3, 50f, 1f, 1f, 30f, 100, 60, true, true),
            [QualityPreset.Ultra] = new QualityProfile(QualityPreset.Ultra, 1.0f, 4, 70f, 1.5f, 1f, 60f, 100, 60, true, true)
        };

        public static QualityProfile Get(QualityPreset preset) =>
            s_profiles.TryGetValue(preset, out var profile) ? profile : s_profiles[QualityPreset.High];

        /// <summary>Recommended tier for the current runtime platform and device memory class.</summary>
        public static QualityPreset RecommendForDevice(bool isAndroid, int systemMemoryMb)
        {
            if (!isAndroid) return systemMemoryMb >= 0 ? QualityPreset.Ultra : QualityPreset.High;

            // Minimum supported high-end ARM64 class is >= 6 GB; flagships >= 8 GB.
            if (systemMemoryMb >= 8192) return QualityPreset.High;
            if (systemMemoryMb >= 6144) return QualityPreset.Medium;
            return QualityPreset.Low;
        }

        public static IReadOnlyCollection<QualityProfile> All => s_profiles.Values;

        /// <summary>Applies a preset's authored scalars onto a settings object (used by the UI and by tests).</summary>
        public static void ApplyTo(GameSettingsData settings, QualityPreset preset)
        {
            if (settings == null) return;
            var profile = Get(preset);
            settings.qualityPreset = profile.Preset;
            settings.renderScale = profile.RenderScale;
            settings.shadowQuality = profile.ShadowQuality;
            settings.shadowDistance = profile.ShadowDistance;
            settings.fogQuality = profile.FogQuality;
            settings.snowDensity = profile.SnowDensity;
            settings.reflectionsEnabled = profile.PlanarReflections;
            settings.fpsCap = profile.TargetFps;
            if (!profile.MotionBlurAllowed) settings.motionBlur = false;
            settings.Clamp();
        }
    }
}
