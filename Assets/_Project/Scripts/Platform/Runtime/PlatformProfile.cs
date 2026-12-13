// Chhalawa.Platform — supported device classes, honest capability reporting, storage paths.
using System;
using UnityEngine;
using Chhalawa.Core;

namespace Chhalawa.Platform
{
    public enum PlatformKind
    {
        Windows = 0,
        Android = 1,
        Editor = 2,
        Unsupported = 3
    }

    /// <summary>Supported device classes from GDD §2. Below-minimum hardware is reported, never silently degraded.</summary>
    public enum DeviceClass
    {
        Unsupported = 0,
        MinimumHighEndAndroid = 1,
        FlagshipAndroid = 2,
        WindowsBaseline = 3,
        WindowsHigh = 4
    }

    [Serializable]
    public sealed class DeviceCapabilities
    {
        public PlatformKind kind;
        public DeviceClass deviceClass;
        public string deviceModel = "unknown";
        public string graphicsDevice = "unknown";
        public int systemMemoryMb;
        public int processorCount;
        public int graphicsMemoryMb;
        public int maxTextureSize;
        public bool supportsCompute;
        public bool supportsInstancing;
        public bool supportsAsyncGpuReadback;
        public bool isThermalThrottling;
        public string operatingSystem = "unknown";

        public bool SupportsAstc => kind == PlatformKind.Android;
        public bool IsHandheld => kind == PlatformKind.Android;

        public string Describe() =>
            $"{kind}/{deviceClass} '{deviceModel}' gpu='{graphicsDevice}' ram={systemMemoryMb}MB " +
            $"vram={graphicsMemoryMb}MB cores={processorCount} astc={SupportsAstc}";
    }

    /// <summary>
    /// Static capability probe. Values are cached once per session; anything that can change at runtime
    /// (thermal state) is exposed as a separate query.
    /// </summary>
    public static class PlatformProfile
    {
        const int MinimumAndroidRamMb = 6144;
        const int FlagshipAndroidRamMb = 8192;

        static DeviceCapabilities s_cached;

        public static DeviceCapabilities Current => s_cached ??= Probe();

        public static PlatformKind DetectKind()
        {
#if UNITY_ANDROID && !UNITY_EDITOR
            return PlatformKind.Android;
#elif UNITY_STANDALONE_WIN && !UNITY_EDITOR
            return PlatformKind.Windows;
#elif UNITY_EDITOR
            return PlatformKind.Editor;
#else
            return PlatformKind.Unsupported;
#endif
        }

        static DeviceCapabilities Probe()
        {
            var kind = DetectKind();
            var capabilities = new DeviceCapabilities
            {
                kind = kind,
                deviceModel = SystemInfo.deviceModel ?? "unknown",
                graphicsDevice = SystemInfo.graphicsDeviceName ?? "unknown",
                systemMemoryMb = SystemInfo.systemMemorySize,
                processorCount = Mathf.Max(1, SystemInfo.processorCount),
                graphicsMemoryMb = SystemInfo.graphicsMemorySize,
                maxTextureSize = SystemInfo.maxTextureSize,
                supportsCompute = SystemInfo.supportsComputeShaders,
                supportsInstancing = SystemInfo.supportsInstancing,
                supportsAsyncGpuReadback = SystemInfo.supportsAsyncGPUReadback,
                operatingSystem = SystemInfo.operatingSystem ?? "unknown"
            };

            capabilities.deviceClass = Classify(kind, capabilities.systemMemoryMb);
            return capabilities;
        }

        public static DeviceClass Classify(PlatformKind kind, int systemMemoryMb)
        {
            switch (kind)
            {
                case PlatformKind.Android:
                    if (systemMemoryMb >= FlagshipAndroidRamMb) return DeviceClass.FlagshipAndroid;
                    if (systemMemoryMb >= MinimumAndroidRamMb) return DeviceClass.MinimumHighEndAndroid;
                    return DeviceClass.Unsupported;
                case PlatformKind.Windows:
                    return systemMemoryMb >= 12288 ? DeviceClass.WindowsHigh : DeviceClass.WindowsBaseline;
                case PlatformKind.Editor:
                    return DeviceClass.WindowsHigh;
                default:
                    return DeviceClass.Unsupported;
            }
        }

        /// <summary>True when the title is supported on this device; the UI must show an honest warning otherwise.</summary>
        public static bool IsSupported => Current.deviceClass != DeviceClass.Unsupported;

        public static string SupportStatement() => Current.deviceClass switch
        {
            DeviceClass.FlagshipAndroid => "Android flagship ARM64 class: full visual experience, 60 FPS target.",
            DeviceClass.MinimumHighEndAndroid => "Minimum supported high-end ARM64 class: same assets, 30 FPS target.",
            DeviceClass.WindowsHigh => "Windows x64 high tier: full quality presets including Ultra.",
            DeviceClass.WindowsBaseline => "Windows x64 baseline: High preset recommended.",
            _ => "This device is below the minimum supported specification."
        };

        /// <summary>Battery/thermal sampling for the sustained-performance test harness.</summary>
        public static bool TrySampleBattery(out float level01, out float temperatureCelsius)
        {
            level01 = -1f;
            temperatureCelsius = -1f;
#if UNITY_ANDROID && !UNITY_EDITOR
            try
            {
                using var status = new AndroidJavaClass("android.os.BatteryManager");
                using var context = new AndroidJavaClass("com.unity3d.player.UnityPlayer")
                    .GetStatic<AndroidJavaObject>("currentActivity")
                    .Call<AndroidJavaObject>("getApplicationContext");
                using var intent = context.Call<AndroidJavaObject>("registerReceiver", null,
                    new AndroidJavaObject("android.content.IntentFilter", AndroidJavaIntentActionBatteryChanged));
                if (intent == null) return false;

                var level = intent.Call<int>("getIntExtra", "level", -1);
                var scale = intent.Call<int>("getIntExtra", "scale", 100);
                var temp = intent.Call<int>("getIntExtra", BatteryManagerExtraTemperature, -1);
                if (level >= 0 && scale > 0) level01 = level / (float)scale;
                if (temp > 0) temperatureCelsius = temp / 10f;
                return level01 >= 0f;
            }
            catch (Exception error)
            {
                GameLog.Warn(GameLog.Channel.Platform, $"Battery probe failed: {error.Message}");
                return false;
            }
#else
            return false;
#endif
        }

#if UNITY_ANDROID && !UNITY_EDITOR
        const string AndroidJavaIntentActionBatteryChanged = "android.intent.action.BATTERY_CHANGED";
        const string BatteryManagerExtraTemperature = "temperature";
#endif

        /// <summary>
        /// Android thermal status. Values follow PowerManager.THERMAL_STATUS_* (0 none … 6 shutdown).
        /// Returns -1 when the platform cannot report it.
        /// </summary>
        public static int GetAndroidThermalStatus()
        {
#if UNITY_ANDROID && !UNITY_EDITOR
            try
            {
                using var version = new AndroidJavaClass("android.os.Build$VERSION");
                if (version.GetStatic<int>("SDK_INT") < 29) return -1;
                using var activity = new AndroidJavaClass("com.unity3d.player.UnityPlayer").GetStatic<AndroidJavaObject>("currentActivity");
                using var powerManager = activity.Call<AndroidJavaObject>("getSystemService", "power");
                var status = powerManager.Call<int>("getCurrentThermalStatus");
                Current.isThermalThrottling = status >= 3;
                return status;
            }
            catch (Exception error)
            {
                GameLog.Warn(GameLog.Channel.Platform, $"Thermal probe failed: {error.Message}");
                return -1;
            }
#else
            return -1;
#endif
        }
    }

    /// <summary>Writable locations. Android uses persistentDataPath; Windows uses LocalLow via the same API.</summary>
    public static class PlatformPaths
    {
        public static string SaveDirectory => EnsureDirectory(Combine(Application.persistentDataPath, "saves"));
        public static string SettingsDirectory => EnsureDirectory(Combine(Application.persistentDataPath, "settings"));
        public static string LogDirectory => EnsureDirectory(Combine(Application.persistentDataPath, "logs"));
        public static string PhotoDirectory => EnsureDirectory(Combine(Application.persistentDataPath, "photos"));
        public static string CacheDirectory => Combine(Application.persistentDataPath, "cache");

        static string Combine(string root, string child) =>
            string.IsNullOrEmpty(root) ? child : root.TrimEnd('/', '\\') + "/" + child;

        static string EnsureDirectory(string path)
        {
            try
            {
                System.IO.Directory.CreateDirectory(path);
            }
            catch (Exception error)
            {
                GameLog.Error(GameLog.Channel.Platform, $"Could not create '{path}': {error.Message}");
            }
            return path;
        }
    }
}
