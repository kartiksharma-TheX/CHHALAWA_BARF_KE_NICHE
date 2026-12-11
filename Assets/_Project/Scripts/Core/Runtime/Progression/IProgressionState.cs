// Chhalawa.Core — story progression state shared by narrative, world, AI and save systems.
using System;
using System.Collections.Generic;

namespace Chhalawa.Core.Progression
{
    /// <summary>
    /// Single source of truth for story state: flags, discovered clues, heard radio broadcasts, visited
    /// zones and the current chapter/zone. It lives in Core so no assembly has to depend on another
    /// gameplay assembly just to read a flag.
    /// </summary>
    public interface IProgressionState : IGameService
    {
        string ChapterId { get; }
        string CurrentZoneId { get; }
        IReadOnlyList<string> Flags { get; }
        IReadOnlyList<string> Clues { get; }
        IReadOnlyCollection<string> VisitedZones { get; }

        bool HasFlag(string flag);
        bool HasClue(string clue);
        bool HasHeardRadio(string id);
        bool SetFlag(string flag);
        bool DiscoverClue(string clueId);
        void MarkRadioHeard(string broadcastId);
        bool EnterZone(string zoneId);
        void SetChapter(string chapterId);
        void Clear();

        event Action<string> FlagSet;
        event Action<string> ClueDiscovered;
        event Action<string> ZoneEntered;
    }
}
