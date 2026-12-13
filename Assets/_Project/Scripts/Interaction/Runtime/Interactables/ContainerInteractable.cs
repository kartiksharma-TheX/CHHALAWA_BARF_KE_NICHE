// Chhalawa.Interaction — drawers, trunks and chests with constrained slide and authored open states.
using System;
using UnityEngine;

namespace Chhalawa.Interaction.Interactables
{
    public enum ContainerKind
    {
        Drawer = 0,
        Trunk = 1,
        Chest = 2,
        Sandook = 3,
        Cupboard = 4
    }

    /// <summary>
    /// Sliding container. Slide distance and axis are authored per instance; the lid/box uses a
    /// bounded rotation instead of translation. Contents are revealed on open and persisted by key.
    /// </summary>
    public sealed class ContainerInteractable : MonoBehaviour, IInteractable, ISaveableInteractable
    {
        public const string OpenPrompt = "prompt.drawer.open";
        public const string ClosePrompt = "prompt.drawer.close";
        public const string LockedPrompt = "prompt.drawer.locked";

        [Header("Identity")]
        [SerializeField] string interactionId = "drawer.dhaba.counter";
        [SerializeField] ContainerKind kind = ContainerKind.Drawer;

        [Header("Motion")]
        [SerializeField] Transform movingPart;
        [SerializeField] Vector3 slideAxis = Vector3.forward;
        [SerializeField] float slideDistance = 0.42f;
        [SerializeField] float slideSeconds = 0.55f;
        [SerializeField] float openAngleDegrees = 78f;

        [Header("Rules")]
        [SerializeField] bool startsLocked;
        [SerializeField] string contentsItemId = string.Empty;
        [SerializeField] bool isEvidence;
        [SerializeField] string evidenceClueId = string.Empty;

        [Header("Audio")]
        [SerializeField] AudioClip openClip;
        [SerializeField] AudioClip closeClip;
        [SerializeField] AudioClip lockedClip;

        Vector3 _closedPosition;
        Quaternion _closedRotation;
        float _progress;
        float _target = -1f;
        bool _locked;
        bool _contentsTaken;

        public string InteractionId => interactionId;
        public InteractionState State => InteractionState.Available;
        public float Progress => Mathf.Clamp01(_progress);
        public bool IsOpen => _target > 0.5f;
        public string ContentsItemId => contentsItemId;
        public bool IsEvidence => isEvidence;
        public string EvidenceClueId => evidenceClueId;

        public event Action<ContainerInteractable, bool> Opened;

        public string SaveKey => $"container.{interactionId}";
        public string CaptureState() => $"{(_locked ? 1 : 0)}|{(_contentsTaken ? 1 : 0)}|{(IsOpen && Progress > 0.99f ? 1 : 0)}";

        public void RestoreState(string state)
        {
            if (string.IsNullOrEmpty(state)) return;
            var parts = state.Split('|');
            if (parts.Length >= 1) _locked = parts[0] == "1";
            if (parts.Length >= 2) _contentsTaken = parts[1] == "1";
            if (parts.Length >= 3 && parts[2] == "1")
            {
                _target = 1f;
                _progress = 1f;
                Apply();
            }
        }

        void Awake()
        {
            if (movingPart == null) movingPart = transform;
            _closedPosition = movingPart.localPosition;
            _closedRotation = movingPart.localRotation;
            _locked = startsLocked;
            _target = -1f;
        }

        public InteractionPrompt GetPrompt(InteractionContext context)
        {
            if (_locked) return new InteractionPrompt(LockedPrompt, interactionId, 0f, false, LockedPrompt);
            return new InteractionPrompt(IsOpen ? ClosePrompt : OpenPrompt, interactionId, 0f, true, null);
        }

        public InteractionResult BeginInteract(InteractionContext context)
        {
            if (_locked)
            {
                Play(lockedClip);
                return InteractionResult.Failed(LockedPrompt);
            }

            _target = IsOpen ? 0f : 1f;
            Play(IsOpen ? closeClip : openClip);
            Opened?.Invoke(this, IsOpen);
            return InteractionResult.Ok(IsOpen ? ClosePrompt : OpenPrompt);
        }

        public void TickInteract(InteractionContext context, float deltaTime, float progress01) { }
        public void CancelInteract(InteractionContext context) { }

        void Update()
        {
            if (_target < 0f) return;
            var step = Time.deltaTime / Mathf.Max(0.05f, kind == ContainerKind.Trunk ? slideSeconds * 1.6f : slideSeconds);
            _progress = Mathf.MoveTowards(_progress, _target, step);
            Apply();
        }

        void Apply()
        {
            if (movingPart == null) return;

            if (kind is ContainerKind.Drawer or ContainerKind.Sandook)
            {
                var axis = slideAxis.sqrMagnitude < 0.0001f ? Vector3.forward : slideAxis.normalized;
                movingPart.localPosition = _closedPosition + axis * (slideDistance * _progress);
            }
            else
            {
                movingPart.localRotation = _closedRotation * Quaternion.Euler(openAngleDegrees * _progress, 0f, 0f);
            }
        }

        /// <summary>Takes the authored contents once; returns false when empty or already taken.</summary>
        public bool TryTakeContents(out string itemId)
        {
            itemId = contentsItemId;
            if (string.IsNullOrEmpty(contentsItemId) || _contentsTaken) return false;
            _contentsTaken = true;
            return true;
        }

        public void Unlock() => _locked = false;
        public void Lock() => _locked = true;

        void Play(AudioClip clip)
        {
            if (clip == null) return;
            var source = GetComponent<AudioSource>();
            if (source == null) source = gameObject.AddComponent<AudioSource>();
            source.spatialBlend = 1f;
            source.PlayOneShot(clip);
        }

        public void SetInteractionId(string id) => interactionId = id;
    }
}
