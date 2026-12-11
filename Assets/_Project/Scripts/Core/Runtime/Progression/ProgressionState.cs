// Chhalawa.Core — default story progression implementation.
using System;
using System.Collections.Generic;

namespace Chhalawa.Core.Progression
{
    /// <summary>Default <see cref="IProgressionState"/>. Dependency-free, allocation-light, serialisable.</summary>
    public sealed class ProgressionState : IProgressionState, IDisposable
    {
        readonly HashSet<string> _flags = new HashSet<string>(StringComparer.Ordinal);
        readonly HashSet<string> _clues = new HashSet<string>(StringComparer.Ordinal);
        readonly HashSet<string> _radio = new HashSet<string>(StringComparer.Ordinal);
        readonly HashSet<string> _zones = new HashSet<string>(StringComparer.Ordinal);
        readonly List<string> _orderedFlags = new List<string>(32);
        readonly List<string> _orderedClues = new List<string>(32);

        public string ChapterId { get; private set; } = "ch01";
        public string CurrentZoneId { get; private set; } = "z1_highway";

        public event Action<string> FlagSet;
        public event Action<string> ClueDiscovered;
        public event Action<string> ZoneEntered;

        public void OnServicesReady() { }

        public bool HasFlag(string flag) => !string.IsNullOrEmpty(flag) && _flags.Contains(flag);
        public bool HasClue(string clue) => !string.IsNullOrEmpty(clue) && _clues.Contains(clue);
        public bool HasHeardRadio(string id) => !string.IsNullOrEmpty(id) && _radio.Contains(id);

        public IReadOnlyList<string> Flags => _orderedFlags;
        public IReadOnlyList<string> Clues => _orderedClues;
        public IReadOnlyCollection<string> VisitedZones => _zones;
        public IReadOnlyCollection<string> RadioHeard => _radio;

        public bool SetFlag(string flag)
        {
            if (string.IsNullOrEmpty(flag) || !_flags.Add(flag)) return false;
            _orderedFlags.Add(flag);
            FlagSet?.Invoke(flag);
            if (GameLog.IsEnabled(LogChannel.Core)) GameLog.Info(LogChannel.Core, $"Flag set: {flag}");
            return true;
        }

        public bool DiscoverClue(string clueId)
        {
            if (string.IsNullOrEmpty(clueId) || !_clues.Add(clueId)) return false;
            _orderedClues.Add(clueId);
            ClueDiscovered?.Invoke(clueId);
            return true;
        }

        public void MarkRadioHeard(string broadcastId)
        {
            if (!string.IsNullOrEmpty(broadcastId)) _radio.Add(broadcastId);
        }

        public bool EnterZone(string zoneId)
        {
            if (string.IsNullOrEmpty(zoneId) || zoneId == CurrentZoneId) return false;
            CurrentZoneId = zoneId;
            _zones.Add(zoneId);
            ZoneEntered?.Invoke(zoneId);
            return true;
        }

        public void SetChapter(string chapterId)
        {
            if (string.IsNullOrEmpty(chapterId)) return;
            ChapterId = chapterId;
        }

        public void Clear()
        {
            _flags.Clear();
            _clues.Clear();
            _radio.Clear();
            _zones.Clear();
            _orderedFlags.Clear();
            _orderedClues.Clear();
            ChapterId = "ch01";
            CurrentZoneId = "z1_highway";
        }

        public void Dispose()
        {
            FlagSet = null;
            ClueDiscovered = null;
            ZoneEntered = null;
        }
    }
}
