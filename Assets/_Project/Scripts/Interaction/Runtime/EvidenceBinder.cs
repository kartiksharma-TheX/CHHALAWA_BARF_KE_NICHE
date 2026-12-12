// Chhalawa.Interaction — connects evidence-bearing world objects to the clue service.
//
// Every evidence object in the chapter used to end at "the drawer opened". ContainerInteractable
// already exposes `IsEvidence`/`EvidenceClueId`, but nothing consumed them, so the clue list in the
// save file could only ever be empty and dialogue gates that read clues could never unlock.
//
// The binder is deliberately dumb and central: one component per scene scans for evidence
// interactables, waits for the clue service, and forwards discoveries. Keeping the wiring here (rather
// than inside each interactable) means an object does not need to know that a clue system exists, and
// adding a clue is a data change, not a code change in every interactable type.
using System.Collections.Generic;
using Chhalawa.Core;
using Chhalawa.Core.Bootstrap;
using UnityEngine;

namespace Chhalawa.Interaction
{
    /// <summary>
    /// Subscribes to every evidence interactable in the scene and reports discoveries to
    /// <see cref="ClueService"/>. Install order puts it after the interaction installer.
    /// </summary>
    [DefaultExecutionOrder(-400)]
    public sealed class EvidenceBinder : MonoBehaviour, IServiceInstaller
    {
        [Header("Sources")]
        [Tooltip("Containers whose EvidenceClueId should be discovered when they are opened.")]
        [SerializeField] ContainerInteractable[] containers = new ContainerInteractable[0];

        [Tooltip("Discover every evidence container found in the scene at startup.")]
        [SerializeField] bool autoCollect = true;

        [Header("Behaviour")]
        [Tooltip("Also set the clue's grants-flag. Off for read-only props that must not advance story.")]
        [SerializeField] bool discoverOnOpen = true;

        public int Order => -400;

        ClueService _clues;
        readonly List<ContainerInteractable> _bound = new List<ContainerInteractable>();

        public IReadOnlyList<ContainerInteractable> Bound => _bound;

        public void Install(GameServices services)
        {
            services.TryGet(out _clues);

            if (_clues == null)
            {
                GameLog.Warn(GameLog.Channel.Interaction,
                    "EvidenceBinder found no ClueService; evidence objects will not record clues.");
                return;
            }

            if (autoCollect && (containers == null || containers.Length == 0))
                containers = FindObjectsOfType<ContainerInteractable>();

            if (containers == null) return;

            var wired = 0;
            for (var i = 0; i < containers.Length; i++)
            {
                var container = containers[i];
                if (container == null) continue;
                if (!container.IsEvidence) continue;
                if (string.IsNullOrEmpty(container.EvidenceClueId)) continue;

                // `-=` first: a scene reload re-installs, and a double subscription would report two
                // discoveries for one open (harmless to the state, but wrong for HUD notifications).
                container.Opened -= OnContainerOpened;
                container.Opened += OnContainerOpened;

                if (!_bound.Contains(container)) _bound.Add(container);
                wired++;
            }

            GameLog.Info(GameLog.Channel.Interaction,
                $"Evidence binder wired {wired} container(s) to {_clues.ClueCount} authored clue(s).");
        }

        void OnDestroy()
        {
            for (var i = 0; i < _bound.Count; i++)
            {
                if (_bound[i] != null) _bound[i].Opened -= OnContainerOpened;
            }
            _bound.Clear();
        }

        void OnContainerOpened(ContainerInteractable container, bool openState)
        {
            if (!discoverOnOpen || _clues == null) return;
            if (container == null || !container.IsEvidence) return;

            // The event fires on both open and close; only the open direction discovers.
            if (!openState) return;

            _clues.Discover(container.EvidenceClueId);
        }

        /// <summary>
        /// Manual entry point for evidence that has no container (a body, a wall marking, a note
        /// picked up by a different interactable type).
        /// </summary>
        public bool Discover(string clueId) => _clues != null && _clues.Discover(clueId);
    }
}
