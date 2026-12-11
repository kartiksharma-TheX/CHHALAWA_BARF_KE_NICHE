// Chhalawa.Platform — sustained performance + thermal sampling used by the G7 test protocol.
using System;
using System.Text;
using Chhalawa.Core;
using UnityEngine;
using UnityEngine.Profiling;

namespace Chhalawa.Platform
{
    [Serializable]
    public struct PerformanceSample
    {
        public float elapsedSeconds;
        public float fpsAverage;
        public float fpsOnePercentLow;
        public float frameMsP95;
        public long managedHeapBytes;
        public long totalAllocatedBytes;
        public long gfxDriverBytes;
        public float batteryLevel01;
        public float batteryTemperatureCelsius;
        public int thermalStatus;
        public int renderScalePercent;

        public string ToCsvRow() => string.Join(",",
            elapsedSeconds.ToString("F2", System.Globalization.CultureInfo.InvariantCulture),
            fpsAverage.ToString("F2", System.Globalization.CultureInfo.InvariantCulture),
            fpsOnePercentLow.ToString("F2", System.Globalization.CultureInfo.InvariantCulture),
            frameMsP95.ToString("F2", System.Globalization.CultureInfo.InvariantCulture),
            managedHeapBytes,
            totalAllocatedBytes,
            gfxDriverBytes,
            batteryLevel01.ToString("F3", System.Globalization.CultureInfo.InvariantCulture),
            batteryTemperatureCelsius.ToString("F1", System.Globalization.CultureInfo.InvariantCulture),
            thermalStatus,
            renderScalePercent);

        public const string CsvHeader =
            "elapsed_s,fps_avg,fps_1pct_low,frame_ms_p95,managed_heap_bytes,total_alloc_bytes,gfx_driver_bytes,battery_01,battery_temp_c,thermal_status,render_scale_pct";
    }

    /// <summary>
    /// Records 20–30 minute sustained performance runs (GDD §2/§17) into a CSV next to the player log,
    /// including thermals, RAM pressure and render-scale response. Only active when explicitly started.
    /// </summary>
    public sealed class PerformanceTelemetry : MonoBehaviour
    {
        [SerializeField] float sampleIntervalSeconds = 5f;
        [SerializeField] int frameWindow = 300;

        readonly float[] _frameTimes = new float[1024];
        readonly float[] _sortedScratch = new float[1024];
        int _frameCursor;
        int _frameCount;

        float _startTime;
        float _nextSampleAt;
        int _sampleCount;
        StringBuilder _csv;
        string _outputPath;
        bool _recording;

        public bool IsRecording => _recording;
        public string OutputPath => _outputPath;

        public void BeginRecording(string label = null)
        {
            if (_recording) return;

            var tag = string.IsNullOrEmpty(label) ? DateTime.UtcNow.ToString("yyyyMMdd_HHmmss") : label;
            _outputPath = System.IO.Path.Combine(PlatformPaths.LogDirectory, $"perf_{tag}.csv");
            _csv = new StringBuilder(64 * 1024);
            _csv.AppendLine(PerformanceSample.CsvHeader);
            _startTime = Time.realtimeSinceStartup;
            _nextSampleAt = sampleIntervalSeconds;
            _sampleCount = 0;
            _frameCursor = 0;
            _frameCount = 0;
            _recording = true;
            GameLog.Info(GameLog.Channel.Platform, $"Performance telemetry started → {_outputPath}");
        }

        void Update()
        {
            if (!_recording) return;

            RecordFrame(Time.unscaledDeltaTime);

            var elapsed = Time.realtimeSinceStartup - _startTime;
            if (elapsed < _nextSampleAt) return;

            _nextSampleAt += sampleIntervalSeconds;
            var sample = BuildSample(elapsed);
            _csv.AppendLine(sample.ToCsvRow());
            _sampleCount++;

            // Flush every 12 samples (~1 minute) so a crash still leaves usable data.
            if (_sampleCount % 12 == 0) Flush();

#if UNITY_ANDROID && !UNITY_EDITOR
            if (sample.thermalStatus >= 3 && PlatformProfile.Current.isThermalThrottling)
            {
                var limiter = FindObjectOfType<FpsLimiter>();
                limiter?.ForceMinimumRenderScale();
            }
#endif
        }

        void RecordFrame(float deltaSeconds)
        {
            if (deltaSeconds <= 0f) return;
            _frameTimes[_frameCursor] = deltaSeconds;
            _frameCursor = (_frameCursor + 1) % _frameTimes.Length;
            _frameCount = Math.Min(_frameCount + 1, _frameTimes.Length);
        }

        PerformanceSample BuildSample(float elapsed)
        {
            var count = Math.Min(_frameCount, Math.Min(frameWindow, _sortedScratch.Length));
            Array.Copy(_frameTimes, _sortedScratch, count);
            Array.Sort(_sortedScratch, 0, count);

            var average = 0f;
            for (var i = 0; i < count; i++) average += _sortedScratch[i];
            average = count > 0 ? average / count : 0f;

            var p95Index = Mathf.Clamp((int)(count * 0.95f), 0, Mathf.Max(0, count - 1));
            var onePercentIndex = Mathf.Clamp((int)(count * 0.99f), 0, Mathf.Max(0, count - 1));

            PlatformProfile.TrySampleBattery(out var battery, out var temperature);

            return new PerformanceSample
            {
                elapsedSeconds = elapsed,
                fpsAverage = average > 0f ? 1f / average : 0f,
                fpsOnePercentLow = count > 0 ? 1f / Mathf.Max(0.0001f, _sortedScratch[onePercentIndex]) : 0f,
                frameMsP95 = count > 0 ? _sortedScratch[p95Index] * 1000f : 0f,
                managedHeapBytes = GC.GetTotalMemory(false),
                totalAllocatedBytes = Profiler.GetTotalAllocatedMemoryLong(),
                gfxDriverBytes = Profiler.GetAllocatedMemoryForGraphicsDriver(),
                batteryLevel01 = battery,
                batteryTemperatureCelsius = temperature,
                thermalStatus = PlatformProfile.GetAndroidThermalStatus(),
                renderScalePercent = Mathf.RoundToInt(ScalableBufferManager.widthScaleFactor * 100f)
            };
        }

        public void Flush()
        {
            if (_csv == null || string.IsNullOrEmpty(_outputPath)) return;
            try
            {
                System.IO.File.WriteAllText(_outputPath, _csv.ToString());
            }
            catch (Exception error)
            {
                GameLog.Error(GameLog.Channel.Platform, $"Telemetry flush failed: {error.Message}");
            }
        }

        public void EndRecording()
        {
            if (!_recording) return;
            Flush();
            _recording = false;
            GameLog.Info(GameLog.Channel.Platform,
                $"Performance telemetry stopped: {_sampleCount} samples, {(Time.realtimeSinceStartup - _startTime) / 60f:F1} min → {_outputPath}");
        }

        void OnApplicationPause(bool paused)
        {
            if (paused) Flush();
        }

        void OnApplicationQuit()
        {
            EndRecording();
        }
    }
}
