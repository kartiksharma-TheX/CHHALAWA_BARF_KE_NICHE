// Chhalawa.Platform — FPS cap + dynamic render-scale governor shared by Windows and Android.
using System;
using Chhalawa.Core;
using Chhalawa.Core.Settings;
using UnityEngine;

namespace Chhalawa.Platform
{
    /// <summary>
    /// Applies <c>fpsCap</c> to <see cref="Application.targetFrameRate"/> and drives a bounded dynamic
    /// resolution scale so sustained 30/60 FPS targets hold without changing authored art direction.
    /// </summary>
    [DefaultExecutionOrder(-500)]
    public sealed class FpsLimiter : MonoBehaviour
    {
        [Header("Dynamic resolution governor")]
        [SerializeField] bool enableDynamicResolution = true;
        [SerializeField] float targetFrameMsLow = 16.7f;
        [SerializeField] float targetFrameMsHigh = 18.5f;
        [SerializeField] float minRenderScale = 0.7f;
        [SerializeField] float maxRenderScale = 1.0f;
        [SerializeField] float adjustStep = 0.02f;
        [SerializeField] float sampleWindowSeconds = 1.0f;

        SettingsService _settings;
        float _windowStart;
        int _framesInWindow;
        float _appliedRenderScale = 1f;
        int _appliedFpsCap = -1;

        public float CurrentRenderScale => _appliedRenderScale;
        public float AverageFrameMs { get; private set; }

        public void Bind(SettingsService settings)
        {
            _settings = settings;
            if (_settings == null) return;
            _settings.Changed += OnSettingsChanged;
            ApplyFromSettings(_settings.Current);
        }

        void OnDestroy()
        {
            if (_settings != null) _settings.Changed -= OnSettingsChanged;
        }

        void OnSettingsChanged(object sender, SettingsChangedEventArgs args)
        {
            ApplyFromSettings(args.Settings);
        }

        void ApplyFromSettings(GameSettingsData data)
        {
            if (data == null) return;

            maxRenderScale = data.renderScale;
            minRenderScale = Mathf.Min(0.6f, data.renderScale);
            enableDynamicResolution = data.renderScaleMode == RenderScaleMode.DynamicResolution;

            if (_appliedFpsCap != data.fpsCap)
            {
                _appliedFpsCap = data.fpsCap;
                Application.targetFrameRate = data.fpsCap <= 0 ? -1 : data.fpsCap;
                QualitySettings.vSyncCount = data.vSync ? 1 : 0;
            }

            _appliedRenderScale = Mathf.Clamp(_appliedRenderScale, minRenderScale, maxRenderScale);
            ApplyRenderScale(_appliedRenderScale);
        }

        void Update()
        {
            if (!enableDynamicResolution) return;

            _framesInWindow++;
            var elapsed = Time.unscaledTime - _windowStart;
            if (elapsed < sampleWindowSeconds) return;

            AverageFrameMs = elapsed * 1000f / Mathf.Max(1, _framesInWindow);
            _framesInWindow = 0;
            _windowStart = Time.unscaledTime;

            var next = _appliedRenderScale;
            if (AverageFrameMs > targetFrameMsHigh) next -= adjustStep;
            else if (AverageFrameMs < targetFrameMsLow) next += adjustStep * 0.5f;

            next = Mathf.Clamp(next, minRenderScale, maxRenderScale);
            if (Mathf.Abs(next - _appliedRenderScale) < 0.001f) return;

            _appliedRenderScale = next;
            ApplyRenderScale(next);
        }

        static void ApplyRenderScale(float scale)
        {
            // The URP asset owns render scale; set it through ScalableBufferManager so we never
            // reimport the pipeline asset at runtime.
            ScalableBufferManager.ResizeBuffers(scale, scale);
        }

        /// <summary>Thermal-aware safety valve called by the performance telemetry on throttling events.</summary>
        public void ForceMinimumRenderScale()
        {
            _appliedRenderScale = minRenderScale;
            ApplyRenderScale(minRenderScale);
            GameLog.Warn(GameLog.Channel.Platform, "Thermal throttling detected: render scale pinned to minimum.");
        }
    }
}
