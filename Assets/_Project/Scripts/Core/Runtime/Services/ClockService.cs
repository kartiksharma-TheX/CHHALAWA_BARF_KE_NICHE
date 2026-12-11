// Chhalawa.Core — game clock, pause ownership and time-scale authority.
using System;
using System.Collections.Generic;
using Chhalawa.Core.Events;
using UnityEngine;

namespace Chhalawa.Core.Services
{
    public enum PauseOwner
    {
        None = 0,
        Menu = 1,
        Cutscene = 2,
        Loading = 3,
        PhotoMode = 4,
        System = 5
    }

    /// <summary>
    /// Single owner of <see cref="Time.timeScale"/>. Multiple systems can request a pause; the clock
    /// only unpauses when every owner has released, which prevents the classic "menu closed but game
    /// still frozen" bug. Also exposes the in-fiction clock used for the 2024 chapter timings.
    /// </summary>
    public sealed class ClockService : IGameService, IDisposable
    {
        readonly HashSet<PauseOwner> _pauseOwners = new HashSet<PauseOwner>();
        float _unscaledElapsed;
        float _lastRealTime;

        public ClockService()
        {
            _lastRealTime = Time.realtimeSinceStartup;
        }

        public bool IsPaused => _pauseOwners.Count > 0;
        public float UnscaledElapsed => _unscaledElapsed;
        public float DeltaTime => IsPaused ? 0f : Time.deltaTime;
        public float UnscaledDeltaTime => Time.unscaledDeltaTime;

        /// <summary>In-fiction minutes since 15:30 (the bus strand), used for dialogue timing and the 1:40 AM chapter.</summary>
        public float FictionMinutes { get; private set; }

        public event Action<PauseOwner, bool> PauseChanged;

        public void OnServicesReady() { }

        /// <summary>Advances the unscaled clock. Called by <see cref="ClockTicker"/> once per frame.</summary>
        public void Tick(float realtimeSinceStartup)
        {
            var delta = realtimeSinceStartup - _lastRealTime;
            if (delta < 0f) delta = 0f; // realtimeSinceStartup can reset between play sessions
            _lastRealTime = realtimeSinceStartup;
            _unscaledElapsed += delta;

            if (!IsPaused) FictionMinutes += delta / 60f;
        }

        public void RequestPause(PauseOwner owner)
        {
            if (owner == PauseOwner.None) return;
            if (!_pauseOwners.Add(owner)) return;
            Apply();
            PauseChanged?.Invoke(owner, true);
        }

        public void ReleasePause(PauseOwner owner)
        {
            if (owner == PauseOwner.None) return;
            if (!_pauseOwners.Remove(owner)) return;
            Apply();
            PauseChanged?.Invoke(owner, false);
        }

        public bool IsPausedBy(PauseOwner owner) => _pauseOwners.Contains(owner);

        void Apply()
        {
            var paused = IsPaused;
            Time.timeScale = paused ? 0f : 1f;
            AudioListener.pause = paused;
            try
            {
                EventBus.Publish(new GamePauseChangedEvent(paused));
            }
            catch (Exception error)
            {
                GameLog.Exception(LogChannel.Core, error, "Pause event publish");
            }
        }

        public void SetFictionMinutes(float minutes) => FictionMinutes = Mathf.Max(0f, minutes);

        /// <summary>Formats the fiction clock as a 24h HH:MM string starting from 15:30.</summary>
        public string FormatFictionClock()
        {
            var totalMinutes = 15 * 60 + 30 + (int)FictionMinutes;
            var hours = (totalMinutes / 60) % 24;
            var minutes = totalMinutes % 60;
            return $"{hours:00}:{minutes:00}";
        }

        public void Dispose()
        {
            _pauseOwners.Clear();
            PauseChanged = null;
            Time.timeScale = 1f;
            AudioListener.pause = false;
        }
    }

    /// <summary>Drives <see cref="ClockService.Tick"/>. One instance lives on the bootstrap object.</summary>
    public sealed class ClockTicker : MonoBehaviour
    {
        ClockService _clock;

        public void Bind(ClockService clock) => _clock = clock;

        void Update()
        {
            _clock?.Tick(Time.realtimeSinceStartup);
        }
    }
}
