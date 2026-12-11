// Chhalawa.Core — deterministic startup order, null-safe initialization, clean teardown.
using System;
using System.Collections.Generic;
using Chhalawa.Core.Events;
using UnityEngine;

namespace Chhalawa.Core.Bootstrap
{
    /// <summary>Implemented by one MonoBehaviour per assembly that owns services for that assembly.</summary>
    public interface IServiceInstaller
    {
        /// <summary>Registration order across components: lower values run first.</summary>
        int Order { get; }

        /// <summary>Registers services into the registry. Must not resolve other services.</summary>
        void Install(GameServices services);
    }

    [DefaultExecutionOrder(-1000)]
    public sealed class GameBootstrap : MonoBehaviour
    {
        const int MaxOrderRetries = 4;

        [SerializeField] bool persistAcrossScenes = true;
        [SerializeField] bool logStartupTimings = true;
        [SerializeField] bool autoRunStartupValidation = true;

        static GameBootstrap s_active;

        readonly List<IServiceInstaller> _installers = new List<IServiceInstaller>(16);
        FloatTimings _timings;
        bool _installed;
        bool _teardownRegistered;

        public static GameBootstrap Active => s_active;
        public bool IsReady { get; private set; }
        public string StartupFailure { get; private set; }
        public GameServices Services { get; private set; }

        /// <summary>Startup timing snapshot for the build validator and the load-time budget check.</summary>
        public readonly struct FloatTimings
        {
            public FloatTimings(float installMs, float readyMs, int serviceCount)
            {
                InstallMs = installMs;
                ReadyMs = readyMs;
                ServiceCount = serviceCount;
            }

            public float InstallMs { get; }
            public float ReadyMs { get; }
            public int ServiceCount { get; }
        }

        public FloatTimings Timings => _timings;

        void Awake()
        {
            if (s_active != null && s_active != this)
            {
                // A second bootstrap (e.g. additive sub-scene) defers to the existing one.
                GameLog.Warn(GameLog.Channel.Core, $"Duplicate GameBootstrap on '{name}' ignored.");
                enabled = false;
                return;
            }

            s_active = this;
            if (persistAcrossScenes && transform.parent == null) DontDestroyOnLoad(gameObject);

            Initialize();
        }

        /// <summary>Runs the deterministic startup pipeline. Safe to call twice (idempotent).</summary>
        public void Initialize()
        {
            if (_installed) return;

            var startedAt = Time.realtimeSinceStartup;

            if (Services == null) Services = new GameServices();

            CollectInstallers();
            SortInstallers();

            try
            {
                for (var i = 0; i < _installers.Count; i++)
                {
                    var installer = _installers[i];
                    if (installer == null) continue;
                    installer.Install(Services);
                }
            }
            catch (Exception error)
            {
                StartupFailure = error.Message;
                GameLog.Exception(GameLog.Channel.Core, error, "Service installation");
                return;
            }

            var installDoneAt = Time.realtimeSinceStartup;
            _installed = true;

            Services.MarkReady();
            IsReady = true;

            var readyAt = Time.realtimeSinceStartup;
            _timings = new FloatTimings(
                (installDoneAt - startedAt) * 1000f,
                (readyAt - startedAt) * 1000f,
                Services.Count);

            if (logStartupTimings && GameLog.IsEnabled(GameLog.Channel.Core))
                GameLog.Info(GameLog.Channel.Core,
                    $"Bootstrap ready: {_timings.ServiceCount} services, install {_timings.InstallMs:F2} ms, ready {_timings.ReadyMs:F2} ms.");

            if (autoRunStartupValidation) ValidateInstallers();
        }

        void CollectInstallers()
        {
            _installers.Clear();
            var candidates = GetComponentsInChildren<IServiceInstaller>(true);
            for (var i = 0; i < candidates.Length; i++)
            {
                if (candidates[i] is MonoBehaviour behaviour && !behaviour.isActiveAndEnabled) continue;
                _installers.Add(candidates[i]);
            }

            if (_installers.Count == 0)
                GameLog.Warn(GameLog.Channel.Core,
                    "No IServiceInstaller components found on the bootstrap object. " +
                    "The bootstrap scene must carry one installer per assembly.");
        }

        void SortInstallers()
        {
            // Stable insertion sort by Order so authored component order breaks ties predictably.
            for (var i = 1; i < _installers.Count; i++)
            {
                var key = _installers[i];
                var j = i - 1;
                while (j >= 0 && _installers[j].Order > key.Order)
                {
                    _installers[j + 1] = _installers[j];
                    j--;
                }
                _installers[j + 1] = key;
            }
        }

        void ValidateInstallers()
        {
            for (var i = 0; i < _installers.Count; i++)
            {
                if (_installers[i] == null)
                    GameLog.Error(GameLog.Channel.Core, $"Service installer at index {i} is null after installation.");
            }
        }

        void OnDestroy()
        {
            if (!ReferenceEquals(s_active, this)) return;
            Shutdown();
        }

        public void Shutdown()
        {
            if (!ReferenceEquals(s_active, this) && s_active != null) return;

            EventBus.ClearAll();
            Services?.Dispose();
            Services = null;
            _installers.Clear();
            _installed = false;
            IsReady = false;
            _teardownRegistered = false;
            if (ReferenceEquals(s_active, this)) s_active = null;
            GameServices.ResetInstance();
        }

        /// <summary>
        /// Test/editor entry point: builds a bootstrap-less registry. Used by edit-mode tests that
        /// verify service contracts without loading the bootstrap scene.
        /// </summary>
        public static GameServices CreateHeadlessServices(IEnumerable<IServiceInstaller> installers)
        {
            GameServices.ResetInstance();
            var services = new GameServices();
            if (installers != null)
            {
                var ordered = new List<IServiceInstaller>(installers);
                ordered.Sort((a, b) => a.Order.CompareTo(b.Order));
                for (var i = 0; i < ordered.Count; i++) ordered[i].Install(services);
            }

            services.MarkReady();
            return services;
        }
    }
}
