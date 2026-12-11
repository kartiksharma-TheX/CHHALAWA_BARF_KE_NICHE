// Chhalawa.Core — interfaces that let Core-level systems participate in saving without
// Chhalawa.Core depending on Chhalawa.Save (which would create a cycle).
using System;
using System.Collections.Generic;

namespace Chhalawa.Core.Services
{
    /// <summary>Anything that contributes state to a save document (serialised as opaque key/value pairs).</summary>
    public interface ISaveParticipant
    {
        /// <summary>Stable id; duplicates are rejected by the save aggregator.</summary>
        string SaveKey { get; }

        /// <summary>Writes this participant's state into the provided buffer.</summary>
        void CaptureSaveState(IDictionary<string, string> buffer);

        /// <summary>Restores state. Called only after the save document has been validated.</summary>
        void RestoreSaveState(IReadOnlyDictionary<string, string> buffer);
    }

    /// <summary>Minimal contract the UI/save UI needs from the save system without referencing Chhalawa.Save.</summary>
    public interface ISaveGateway
    {
        bool IsBusy { get; }
        event Action<int, bool, string> SaveFinished; // slot, success, message
        event Action<int, bool, string> LoadFinished; // slot, success, message
    }
}
