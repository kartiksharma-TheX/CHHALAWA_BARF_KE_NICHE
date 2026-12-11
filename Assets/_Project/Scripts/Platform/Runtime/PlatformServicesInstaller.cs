// Chhalawa.Platform — device profile + save backend selection for the running platform.
using Chhalawa.Core;
using Chhalawa.Core.Bootstrap;
using Chhalawa.Core.Settings;
using Chhalawa.Save;
using UnityEngine;

namespace Chhalawa.Platform
{
    /// <summary>
    /// Registers the platform profile and the disk-backed settings/save stores. Runs before gameplay
    /// installers (Order -900) so saves and settings are available to everything else.
    /// </summary>
    public sealed class PlatformServicesInstaller : MonoBehaviour, IServiceInstaller
    {
        [SerializeField] bool verboseStartupLog = true;

        public int Order => -900;

        /// <summary>Populated after installation; exposed for the boot validation and the settings menu.</summary>
        public DeviceCapabilities Capabilities { get; private set; }

        /// <summary>Settings service backed by PlayerPrefs. Kept for the UI and tests.</summary>
        public SettingsService Settings { get; private set; }

        /// <summary>Save service backed by the persistent data path.</summary>
        public SaveService Saves { get; private set; }

        public void Install(GameServices services)
        {
            Capabilities = PlatformProfile.Current;

            Settings = new SettingsService(new PlayerPrefsSettingsStore());
            var hadPersistedSettings = Settings.Load();
            ApplyRecommendedDefaults(Settings, hadPersistedSettings, Capabilities);
            services.Register(Settings);

            Saves = new SaveService(
                new FileSaveBackend(PlatformPaths.SaveDirectory),
                gameVersion: Application.version,
                buildGuid: BuildStamp());
            services.Register(Saves);

            if (verboseStartupLog)
                GameLog.Info(GameLog.Channel.Platform,
                    $"Platform ready: {Capabilities.Describe()} | {PlatformProfile.SupportStatement()} | saves at {PlatformPaths.SaveDirectory}");
        }

        /// <summary>
        /// On first run only, seeds a quality tier appropriate for the device. Existing players keep
        /// their authored settings — we never silently downgrade a deliberate choice.
        /// </summary>
        static void ApplyRecommendedDefaults(SettingsService settings, bool hadPersistedSettings, DeviceCapabilities capabilities)
        {
            // Existing players keep their authored settings — we never silently downgrade a choice.
            if (settings == null || hadPersistedSettings || capabilities == null) return;

            var recommended = QualityProfiles.RecommendForDevice(capabilities.IsHandheld, capabilities.systemMemoryMb);

            settings.Update(data =>
            {
                QualityProfiles.ApplyTo(data, recommended);
                data.touchControlsEnabled = capabilities.IsHandheld;
            }, "first-run-recommendation", persist: true);
        }

        static string BuildStamp()
        {
#if UNITY_EDITOR
            return "editor";
#else
            var buildGuid = Application.buildGUID;
            return string.IsNullOrEmpty(buildGuid) ? "unknown" : buildGuid;
#endif
        }
    }

    /// <summary>PlayerPrefs-backed settings storage. On Android this lands in the app's private prefs.</summary>
    public sealed class PlayerPrefsSettingsStore : ISettingsStore
    {
        readonly string _key;

        public PlayerPrefsSettingsStore(string key = SettingsService.StorageKey)
        {
            _key = string.IsNullOrEmpty(key) ? SettingsService.StorageKey : key;
        }

        public bool TryRead(out string payload)
        {
            payload = PlayerPrefs.GetString(_key, string.Empty);
            return !string.IsNullOrEmpty(payload);
        }

        public void Write(string payload)
        {
            PlayerPrefs.SetString(_key, payload ?? string.Empty);
            PlayerPrefs.Save();
        }

        public void Delete()
        {
            PlayerPrefs.DeleteKey(_key);
            PlayerPrefs.Save();
        }
    }
}
