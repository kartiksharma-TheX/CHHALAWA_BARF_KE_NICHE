// Chhalawa.Interaction — focus acquisition: sphere-cast + cone scoring, occlusion-aware, allocation-free.
using Chhalawa.Core;
using Chhalawa.Core.Events;
using UnityEngine;

namespace Chhalawa.Interaction
{
    /// <summary>
    /// Selects the focused interactable each frame. Uses a NonAlloc sphere cast plus a short sorted
    /// candidate list so crowded scenes (dhaba bench, Bukhari alcove) resolve the intended target.
    /// </summary>
    public sealed class InteractionFocus : MonoBehaviour
    {
        [Header("Probe")]
        [SerializeField] float reachDistance = 2.4f;
        [SerializeField] float probeRadius = 0.16f;
        [SerializeField] LayerMask interactableMask = ~0;
        [SerializeField] float minimumDot = 0.72f;
        [SerializeField] float holdToUseSeconds = 0.45f;

        [Header("References")]
        [SerializeField] Transform viewTransform;

        readonly Collider[] _hits = new Collider[16];
        readonly float[] _scores = new float[16];
        IInteractable _focused;
        Collider _focusedCollider;
        float _holdTimer;
        IInteractable _holdTarget;

        public IInteractable Focused => _focused;
        public InteractionPrompt CurrentPrompt { get; private set; } = InteractionPrompt.None;
        public float HoldProgress01 => _holdTarget == null ? 0f
            : Mathf.Clamp01(_holdTimer / Mathf.Max(0.01f, holdToUseSeconds));
        public bool IsHolding => _holdTarget != null;

        public void SetView(Transform view) => viewTransform = view;

        void Awake()
        {
            if (viewTransform == null && Camera.main != null) viewTransform = Camera.main.transform;
        }

        void Update()
        {
            if (viewTransform == null) return;

            var previous = _focused;
            _focused = FindBest(out _focusedCollider);

            if (!ReferenceEquals(previous, _focused))
            {
                if (previous != null) CancelHold(previous);
                PublishFocusChanged();
            }

            if (_focused == null)
            {
                CurrentPrompt = InteractionPrompt.None;
                return;
            }

            var context = BuildContext(0f);
            CurrentPrompt = _focused.GetPrompt(context);
        }

        public InteractionContext BuildContext(float holdProgress, int carriedItems = 0, bool crouching = false, bool flashlight = false) =>
            new InteractionContext(gameObject, viewTransform, holdProgress, carriedItems, crouching, flashlight);

        IInteractable FindBest(out Collider bestCollider)
        {
            bestCollider = null;

            var origin = viewTransform.position;
            var forward = viewTransform.forward;
            var count = Physics.OverlapSphereNonAlloc(origin, reachDistance, _hits, interactableMask, QueryTriggerInteraction.Collide);
            if (count == 0) return null;

            var best = -1;
            var bestScore = float.MinValue;

            for (var i = 0; i < count; i++)
            {
                var collider = _hits[i];
                if (collider == null) continue;

                var interactable = collider.GetComponentInParent<IInteractable>();
                if (interactable == null || interactable.State == InteractionState.Disabled) continue;

                var point = collider.ClosestPoint(origin);
                var toTarget = point - origin;
                var distance = toTarget.magnitude;
                if (distance > reachDistance || distance < 0.0001f) continue;

                var dot = Vector3.Dot(forward, toTarget / distance);
                if (dot < minimumDot) continue;

                // Reject candidates occluded by level geometry, unless the blocker is the target itself.
                if (Physics.Raycast(origin, toTarget / distance, out var hit, distance - 0.02f, ~0, QueryTriggerInteraction.Ignore)
                    && hit.collider != collider && !hit.collider.transform.IsChildOf(collider.transform))
                {
                    continue;
                }

                var score = dot * 2f - distance * 0.35f + (interactable.State == InteractionState.Available ? 0.4f : 0f);
                if (score <= bestScore) continue;

                bestScore = score;
                best = i;
            }

            if (best < 0) return null;
            bestCollider = _hits[best];
            return _hits[best].GetComponentInParent<IInteractable>();
        }

        /// <summary>Called by the controller when the interact button goes down.</summary>
        public InteractionResult PressInteract(int carriedItems = 0, bool crouching = false, bool flashlight = false)
        {
            if (_focused == null) return InteractionResult.Failed("prompt.nothing_to_use");

            var prompt = _focused.GetPrompt(BuildContext(0f, carriedItems, crouching, flashlight));
            if (!prompt.RequirementsMet)
                return InteractionResult.Failed(prompt.LockedReasonKey ?? "prompt.locked");

            if (prompt.HoldSeconds <= 0.01f)
            {
                var result = _focused.BeginInteract(BuildContext(1f, carriedItems, crouching, flashlight));
                if (!result.Success) GameLog.Info(GameLog.Channel.Interaction,
                    $"Interaction '{_focused.InteractionId}' refused: {result.FailReasonKey}");
                return result;
            }

            _holdTarget = _focused;
            _holdTimer = 0f;
            return InteractionResult.Ok(prompt.VerbKey);
        }

        /// <summary>Called every frame while the interact button is held.</summary>
        public InteractionResult TickInteract(float deltaTime, int carriedItems = 0, bool crouching = false, bool flashlight = false)
        {
            if (_holdTarget == null) return InteractionResult.Ok();

            if (!ReferenceEquals(_holdTarget, _focused))
            {
                CancelHold(_holdTarget);
                return InteractionResult.Failed("prompt.focus_lost");
            }

            var prompt = _focused.GetPrompt(BuildContext(0f, carriedItems, crouching, flashlight));

            _holdTimer += deltaTime / HoldSpeedScale;
            var progress = Mathf.Clamp01(_holdTimer / Mathf.Max(0.01f, Mathf.Max(prompt.HoldSeconds, 0.01f)));
            _focused.TickInteract(BuildContext(progress, carriedItems, crouching, flashlight), deltaTime, progress);

            if (progress < 1f) return InteractionResult.Ok();

            var target = _holdTarget;
            _holdTarget = null;
            _holdTimer = 0f;
            return target.BeginInteract(BuildContext(1f, carriedItems, crouching, flashlight));
        }

        /// <summary>
        /// Progress rate for held interactions. The player rig writes
        /// <c>PlayerVitals.InteractionSpeedScale</c> here: frozen hands slow a hold down but never make it
        /// impossible (clamped to a 4× ceiling).
        /// </summary>
        public float HoldSpeedScale
        {
            get => _holdSpeedScale;
            set => _holdSpeedScale = Mathf.Clamp(value, 0.25f, 1f);
        }

        float _holdSpeedScale = 1f;

        public void ReleaseInteract()
        {
            if (_holdTarget != null) CancelHold(_holdTarget);
        }

        void CancelHold(IInteractable target)
        {
            if (target == null) return;
            target.CancelInteract(BuildContext(0f));
            _holdTarget = null;
            _holdTimer = 0f;
        }

        void PublishFocusChanged()
        {
            try
            {
                if (_focused == null)
                {
                    EventBus.Publish(new InteractableFocusLostEvent());
                    return;
                }

                var prompt = _focused.GetPrompt(BuildContext(0f));
                EventBus.Publish(new InteractableFocusedEvent(prompt.VerbKey, prompt.HoldSeconds, _focused.InteractionId));
            }
            catch (System.Exception error)
            {
                GameLog.Exception(LogChannel.Interaction, error, "Focus event publish");
            }
        }

        /// <summary>Validators assert every interactable in a scene is reachable from this probe distance.</summary>
        public float ReachDistance => reachDistance;
    }
}
