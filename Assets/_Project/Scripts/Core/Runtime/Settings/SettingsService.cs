// Chhalawa.Core — settings service with a swappable persistence store (PlayerPrefs in runtime, memory in tests).
using System;
using Chhalawa.Core.Serialization;

namespace Chhalawa.Core.Settings
{
    /// <summary>Storage backend for settings. Implemented by PlayerPrefs at runtime and in-memory in tests.</summary>
    public interface ISettingsStore
    {
        bool TryRead(out string payload);
        void Write(string payload);
        void Delete();
    }

    public sealed class InMemorySettingsStore : ISettingsStore
    {
        string _payload;

        public bool TryRead(out string payload)
        {
            payload = _payload;
            return !string.IsNullOrEmpty(_payload);
        }

        public void Write(string payload) => _payload = payload;
        public void Delete() => _payload = null;
    }

    public sealed class SettingsChangedEventArgs : EventArgs
    {
        public SettingsChangedEventArgs(GameSettingsData settings, string changeSource)
        {
            Settings = settings;
            ChangeSource = changeSource;
        }

        public GameSettingsData Settings { get; }
        public string ChangeSource { get; }
    }

    /// <summary>
    /// Owns the live settings object. Mutate through <see cref="Update"/>/<see cref="GetMutableCopy"/>
    /// so clamping and change notification always run. Never throws at runtime; corrupt payloads fall
    /// back to defaults and are reported through <see cref="LastLoadError"/>.
    /// </summary>
    public sealed class SettingsService : IGameService, IDisposable
    {
        public const string StorageKey = "cbl.settings";

        readonly ISettingsStore _store;
        GameSettingsData _current;

        public SettingsService(ISettingsStore store = null)
        {
            _store = store ?? new InMemorySettingsStore();
            _current = new GameSettingsData();
            _current.Clamp();
        }

        public GameSettingsData Current => _current;

        public string LastLoadError { get; private set; }

        public event EventHandler<SettingsChangedEventArgs> Changed;

        public void OnServicesReady() { }

        public bool Load()
        {
            LastLoadError = null;
            if (!_store.TryRead(out var payload) || string.IsNullOrWhiteSpace(payload))
            {
                _current = new GameSettingsData();
                _current.Clamp();
                return false;
            }

            if (!JsonValue.TryParse(payload, out var json, out var parseError))
            {
                LastLoadError = $"Settings JSON invalid: {parseError}";
                GameLog.Warn(GameLog.Channel.Core, LastLoadError + " — reverting to defaults.");
                _current = new GameSettingsData();
                _current.Clamp();
                return false;
            }

            try
            {
                _current = GameSettingsData.Migrate(json);
            }
            catch (Exception error)
            {
                LastLoadError = $"Settings migration failed: {error.Message}";
                GameLog.Warn(GameLog.Channel.Core, LastLoadError + " — reverting to defaults.");
                _current = new GameSettingsData();
                _current.Clamp();
                return false;
            }

            RaiseChanged("load");
            return true;
        }

        public bool Save()
        {
            try
            {
                _current.Clamp();
                _store.Write(_current.ToJson().ToJson(false));
                return true;
            }
            catch (Exception error)
            {
                GameLog.Error(GameLog.Channel.Core, $"Settings save failed: {error.Message}");
                return false;
            }
        }

        /// <summary>Applies a mutation to a clone, clamps it, then commits and persists.</summary>
        public GameSettingsData Update(Action<GameSettingsData> mutation, string changeSource = "runtime", bool persist = true)
        {
            if (mutation == null) return _current;

            var working = _current.Clone();
            try
            {
                mutation(working);
            }
            catch (Exception error)
            {
                GameLog.Error(GameLog.Channel.Core, $"Settings mutation threw: {error.Message}");
                return _current;
            }

            working.Clamp();
            _current = working;
            RaiseChanged(changeSource);
            if (persist) Save();
            return _current;
        }

        public GameSettingsData GetMutableCopy() => _current.Clone();

        /// <summary>Commits an externally prepared (already clamped) settings object.</summary>
        public void Commit(GameSettingsData settings, string changeSource = "commit", bool persist = true)
        {
            if (settings == null) return;
            settings.Clamp();
            _current = settings;
            RaiseChanged(changeSource);
            if (persist) Save();
        }

        public void ResetToDefaults(string changeSource = "reset")
        {
            _current = new GameSettingsData();
            _current.Clamp();
            RaiseChanged(changeSource);
            Save();
        }

        void RaiseChanged(string source)
        {
            try
            {
                Changed?.Invoke(this, new SettingsChangedEventArgs(_current, source));
            }
            catch (Exception error)
            {
                GameLog.Error(GameLog.Channel.Core, $"Settings Changed handler threw: {error.Message}");
            }
        }

        public void Dispose()
        {
            Changed = null;
        }
    }
}
