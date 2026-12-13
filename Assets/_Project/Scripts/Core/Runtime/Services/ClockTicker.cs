// Chhalawa.Core — the bootstrap object's per-frame driver for ClockService.Tick.
using UnityEngine;

namespace Chhalawa.Core.Services
{
    /// <summary>Drives <see cref="ClockService.Tick"/>. One instance lives on the bootstrap object.</summary>
    public sealed class ClockTicker : MonoBehaviour
    {
        ClockService _clock;

        public void Bind(ClockService clock) => _clock = clock;

        void Update()
        {
            _clock?.Tick(Time.realtimeSinceStartup);
        }
    }}
