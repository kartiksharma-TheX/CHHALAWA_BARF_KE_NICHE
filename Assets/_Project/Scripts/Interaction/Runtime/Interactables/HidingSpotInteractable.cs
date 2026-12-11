// Chhalawa.Interaction — hiding spots: the hollow deodar, the wood store, under the bus seats.
using System;
using Chhalawa.Core;
using UnityEngine;

namespace Chhalawa.Interaction.Interactables
{
    public enum HidingSpotKind
    {
        HollowTree = 0,
        Cart = 1,
        Cupboard = 2,
        UnderStructure = 3
    }

    /// <summary>
    /// Hiding spot (GDD §7 stalker beat). Entering teleports the body rig to the spot's anchor, disables
    /// the character controller and collapses the camera to the authored exit pose; leaving restores the
    /// player at the exit transform. Both transitions are deliberately slow enough to be a commitment:
    /// the stalker keeps its last known position while the player is hidden.
    /// </summary>
    public sealed class HidingSpotInteractable : MonoBehaviour, IInteractable, ISaveableInteractable
    {
        public const string EnterPrompt = "prompt.hide.enter";
        public const string ExitPrompt = "prompt.hide.exit";
        public const string OccupiedKey = "prompt.hide.occupied";

        [Header("Identity")]
        [SerializeField] string interactionId = "hide.forest.hollow_tree";
        [SerializeField] HidingSpotKind kind = HidingSpotKind.HollowTree;

        [Header("Transforms")]
        [Tooltip("Where the player is parked while hidden (inside the cavity / behind the cart).")]
        [SerializeField] Transform hideAnchor;
        [Tooltip("Where the player is put back on exit. Authored, so you never exit into geometry.")]
        [SerializeField] Transform exitPoint;

        [Header("Rules")]
        [Tooltip("Seconds for the enter/exit transition. Long enough that hiding is a real decision.")]
        [SerializeField] float transitionSeconds = 0.55f;

        [Tooltip("The player is visible to the stalker from this distance even while hidden.")]
        [SerializeField] float concealmentLimitMeters = 2.5f;

        [Tooltip("Progression flag set the first time the player hides here.")]
        [SerializeField] string firstHideFlag = "flag.ch01.hid_in_hollow_tree";

        [Header("References")]
        [Tooltip("Character controller disabled while hidden (usually the player rig's).")]
        [SerializeField] Collider playerCollider;
        [Tooltip("Camera rig whose pose is driven while hidden.")]
        [SerializeField] Transform cameraRig;

        bool _hidden;
        bool _transitioning;
        float _transitionTimer;
        Transform _actorRoot;
        Vector3 _restorePosition;
        Quaternion _restoreRotation;

        public string InteractionId => interactionId;
        public HidingSpotKind Kind => kind;
        public bool IsHidden => _hidden;
        public bool IsTransitioning => _transitioning;
        public InteractionState State => InteractionState.Available;
        public float ConcealmentLimitMeters => concealmentLimitMeters;

        /// <summary>True when the stalker is close enough that this spot no longer conceals.</summary>
        public bool IsCompromised(float stalkerDistanceMeters) =>
            _hidden && stalkerDistanceMeters < concealmentLimitMeters;

        /// <summary>Raised on entering (true) and leaving (false) the spot.</summary>
        public event Action<bool> HiddenChanged;

        public InteractionPrompt GetPrompt(InteractionContext context)
        {
            if (_hidden) return new InteractionPrompt(ExitPrompt, interactionId, 0f, true, null);
            if (_transitioning) return new InteractionPrompt(EnterPrompt, interactionId, 0f, false, OccupiedKey);
            return new InteractionPrompt(EnterPrompt, interactionId, 0f, true, null);
        }

        public InteractionResult BeginInteract(InteractionContext context)
        {
            if (_transitioning) return InteractionResult.Failed(OccupiedKey);

            if (!_hidden)
            {
                _actorRoot = context.Actor != null ? context.Actor.transform : null;
                if (_actorRoot == null) return InteractionResult.Failed("prompt.hide.no_actor");

                _restorePosition = _actorRoot.position;
                _restoreRotation = _actorRoot.rotation;
                Enter();
                return InteractionResult.Ok(EnterPrompt);
            }

            Leave();
            return InteractionResult.Ok(ExitPrompt);
        }

        void Enter()
        {
            _hidden = true;
            _transitioning = true;
            _transitionTimer = transitionSeconds;

            var anchor = hideAnchor != null ? hideAnchor : transform;
            if (_actorRoot != null)
            {
                _actorRoot.SetPositionAndRotation(anchor.position, anchor.rotation);
            }

            if (playerCollider != null) playerCollider.enabled = false;
            if (cameraRig != null)
            {
                cameraRig.localPosition = new Vector3(0f, 0.62f, 0.08f);
                cameraRig.localRotation = Quaternion.Euler(6f, 0f, 0f);
            }

            HiddenChanged?.Invoke(true);
            SetFlag(firstHideFlag);
        }

        void Leave()
        {
            _hidden = false;
            _transitioning = true;
            _transitionTimer = transitionSeconds;

            var targetPosition = exitPoint != null ? exitPoint.position : _restorePosition;
            var targetRotation = exitPoint != null ? exitPoint.rotation : _restoreRotation;
            if (_actorRoot != null) _actorRoot.SetPositionAndRotation(targetPosition, targetRotation);

            if (playerCollider != null) playerCollider.enabled = true;
            if (cameraRig != null)
            {
                cameraRig.localPosition = new Vector3(0f, 1.62f, 0f);
                cameraRig.localRotation = Quaternion.identity;
            }

            HiddenChanged?.Invoke(false);
        }

        public void TickInteract(InteractionContext context, float deltaTime, float progress01) { }
        public void CancelInteract(InteractionContext context) { }

        void Update()
        {
            if (!_transitioning) return;
            _transitionTimer -= Time.deltaTime;
            if (_transitionTimer > 0f) return;
            _transitioning = false;
        }

        void OnDisable()
        {
            // Never leave the player trapped inside a spot whose scene is being unloaded.
            if (_hidden) Leave();
            if (playerCollider != null) playerCollider.enabled = true;
        }

        static void SetFlag(string flag)
        {
            if (string.IsNullOrEmpty(flag)) return;
            if (GameServices.Instance.TryGet<Chhalawa.Core.Progression.IProgressionState>(out var progression))
                progression.SetFlag(flag);
        }

        public string SaveKey => $"hide.{interactionId}";
        public string CaptureState() => _hidden ? "1" : "0";

        public void RestoreState(string state)
        {
            // Checkpoints are always outside a hiding spot, so a persisted "hidden" flag can only come
            // from a corrupt or mid-transition write. Fail safe to visible rather than restoring a
            // player into a cavity with their controller switched off.
            if (!string.IsNullOrEmpty(state) && state[0] == '1')
                GameLog.Warn(GameLog.Channel.Interaction,
                    $"Hiding spot '{interactionId}' was saved as occupied; restoring the player as visible.");
        }

        public void SetInteractionId(string id) => interactionId = id;
    }
}
