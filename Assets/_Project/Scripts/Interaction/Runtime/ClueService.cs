// Chhalawa.Interaction — the clue/evidence flow: what the player can learn, and what it unlocks.
//
// The chapter's story is carried by objects: Bhim's radio, the ledger under the dhaba counter, the
// radio tag in the forest, the shrine jar at the mansion gate. Each of those used to set its own flag
// and nothing recorded that the *player now knows something*. ProgressionState already had
// `DiscoverClue`/`Clues`, but no code ever called it — the save format carried a clue list that could
// only ever be empty.
//
// This service is the one place that turns a world object into knowledge:
//   clue discovered  -> progression.clues grows (and is therefore saved)
//                    -> a flag may be set, which is what dialogue/inventory gates read
//                    -> ClueDiscovered is raised once, so a HUD can flash "new evidence"
//
// Discovery is idempotent. A player who re-opens the same drawer ten times must not get ten
// notifications or ten save-state writes, so the second call is a no-op that reports `false`.
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using Chhalawa.Core.Progression;
using UnityEngine;

namespace Chhalawa.Interaction
{
    /// <summary>What a piece of evidence is, for filtering, journal grouping and HUD styling.</summary>
    public enum ClueCategory
    {
        Document = 0,
        Object = 1,
        Recording = 2,
        Sighting = 3,
        Testimony = 4
    }

    /// <summary>One authored clue. Data lives here; the world only references it by id.</summary>
    [Serializable]
    public sealed class ClueDefinition
    {
        public string Id;
        public string TitleKey;
        public string BodyKey;
        public ClueCategory Category;
        /// <summary>Flag set when this clue is first discovered; empty for none.</summary>
        public string GrantsFlag;
        /// <summary>Clues that must be known before this one can be found. Empty for none.</summary>
        public string[] Requires = new string[0];

        public bool IsValid => !string.IsNullOrEmpty(Id);
    }

    /// <summary>
    /// Owns the clue catalogue and applies discoveries to <see cref="IProgressionState"/>.
    /// Registered as a game service so world objects, the journal and the save path share one source.
    /// </summary>
    public sealed class ClueService : MonoBehaviour, IGameService, IDisposable
    {
        [Header("Catalogue")]
        [SerializeField] ClueDefinition[] clues = new ClueDefinition[0];

        [Header("Behaviour")]
        [Tooltip("When on, discovering a clue also sets its GrantsFlag if it has one.")]
        [SerializeField] bool applyGrantedFlags = true;

        readonly Dictionary<string, ClueDefinition> _byId = new Dictionary<string, ClueDefinition>(32);
        IProgressionState _progression;
        bool _built;

        /// <summary>Raised once per clue, with the definition, after it has entered progression state.</summary>
        public event Action<ClueDefinition> ClueDiscovered;
        /// <summary>Raised when a discovery is refused because a prerequisite is missing.</summary>
        public event Action<ClueDefinition, string> ClueLocked;

        public int ClueCount => _byId.Count;

        public IReadOnlyCollection<ClueDefinition> AllClues
        {
            get
            {
                Build();
                return _byId.Values;
            }
        }

        public void OnServicesReady()
        {
            Build();
        }

        /// <summary>Binds progression. The installer passes the instance it registered.</summary>
        public void Bind(IProgressionState progression)
        {
            _progression = progression;
            Build();
        }

        void Build()
        {
            if (_built) return;
            _built = true;

            for (var i = 0; i < clues.Length; i++)
            {
                var clue = clues[i];
                if (clue == null || !clue.IsValid) continue;
                if (_byId.ContainsKey(clue.Id))
                {
                    GameLog.Warn(GameLog.Channel.Interaction, $"Duplicate clue id '{clue.Id}'.");
                    continue;
                }
                _byId.Add(clue.Id, clue);
            }
        }

        public ClueDefinition Find(string clueId)
        {
            Build();
            if (string.IsNullOrEmpty(clueId)) return null;
            return _byId.TryGetValue(clueId, out var clue) ? clue : null;
        }

        public bool IsKnown(string clueId)
        {
            if (_progression == null || string.IsNullOrEmpty(clueId)) return false;
            return _progression.HasClue(clueId);
        }

        /// <summary>
        /// True when every prerequisite for `clueId` is already known. A clue that is not in the
        /// catalogue is never available — the world referencing a typo'd id must fail loudly, not
        /// silently hand out story progress.
        /// </summary>
        public bool IsAvailable(string clueId)
        {
            var clue = Find(clueId);
            if (clue == null) return false;
            if (IsKnown(clueId)) return false;
            if (clue.Requires == null) return true;

            for (var i = 0; i < clue.Requires.Length; i++)
            {
                var required = clue.Requires[i];
                if (string.IsNullOrEmpty(required)) continue;
                if (!IsKnown(required)) return false;
            }
            return true;
        }

        /// <summary>
        /// Records a discovery. Returns true only on the first successful discovery, which is what
        /// callers use to decide whether to show a notification or play a sting.
        /// </summary>
        public bool Discover(string clueId)
        {
            var clue = Find(clueId);
            if (clue == null)
            {
                GameLog.Warn(GameLog.Channel.Interaction,
                    $"Clue '{clueId}' is not in the catalogue; ignoring discovery.");
                return false;
            }

            if (_progression == null)
            {
                GameLog.Warn(GameLog.Channel.Interaction,
                    $"Clue '{clueId}' discovered before progression was bound; it cannot be recorded.");
                return false;
            }

            if (_progression.HasClue(clueId)) return false;

            if (!IsAvailable(clueId))
            {
                var missing = FirstMissingPrerequisite(clue);
                ClueLocked?.Invoke(clue, missing);
                GameLog.Info(GameLog.Channel.Interaction,
                    $"Clue '{clueId}' is locked behind '{missing}'.");
                return false;
            }

            if (!_progression.DiscoverClue(clueId)) return false;

            if (applyGrantedFlags && !string.IsNullOrEmpty(clue.GrantsFlag))
                _progression.SetFlag(clue.GrantsFlag);

            ClueDiscovered?.Invoke(clue);
            GameLog.Info(GameLog.Channel.Interaction,
                $"Clue discovered: {clueId} ({clue.Category}){(string.IsNullOrEmpty(clue.GrantsFlag) ? string.Empty : $" -> {clue.GrantsFlag}")}");
            return true;
        }

        string FirstMissingPrerequisite(ClueDefinition clue)
        {
            if (clue.Requires == null) return string.Empty;
            for (var i = 0; i < clue.Requires.Length; i++)
            {
                var required = clue.Requires[i];
                if (!string.IsNullOrEmpty(required) && !IsKnown(required)) return required;
            }
            return string.Empty;
        }

        /// <summary>Fills a caller's list with every known clue, in discovery order.</summary>
        public void KnownClues(List<ClueDefinition> into)
        {
            if (into == null) return;
            into.Clear();
            if (_progression == null) return;

            var discovered = _progression.Clues;
            for (var i = 0; i < discovered.Count; i++)
            {
                var clue = Find(discovered[i]);
                if (clue != null) into.Add(clue);
            }
        }

        /// <summary>Fraction of the catalogue the player has found, for the journal's progress bar.</summary>
        public float CompletionFraction()
        {
            Build();
            if (_byId.Count == 0) return 0f;
            if (_progression == null) return 0f;

            var found = 0;
            var discovered = _progression.Clues;
            for (var i = 0; i < discovered.Count; i++)
            {
                if (_byId.ContainsKey(discovered[i])) found++;
            }
            return Mathf.Clamp01(found / (float)_byId.Count);
        }

        /// <summary>
        /// Injects the catalogue from code. The authored path is a serialized array in the scene; this
        /// exists so the flow can be asserted without a Unity serialization round-trip.
        /// </summary>
        public void SetCatalogueForTests(ClueDefinition[] definitions)
        {
            clues = definitions ?? new ClueDefinition[0];
            _byId.Clear();
            _built = false;
            Build();
        }

        public void Dispose()
        {
            ClueDiscovered = null;
            ClueLocked = null;
            _progression = null;
        }
    }
}
