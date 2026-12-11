// Chhalawa.Interaction — one interaction contract for every object in the game (GDD §8).
using System;
using UnityEngine;

namespace Chhalawa.Interaction
{
    public enum InteractionState
    {
        Idle = 0,
        Available = 1,
        Busy = 2,
        Locked = 3,
        Disabled = 4
    }

    /// <summary>Result of an interaction attempt. Failure states are authored, not null returns.</summary>
    public readonly struct InteractionResult
    {
        public InteractionResult(bool success, string promptKey, string failReasonKey = null)
        {
            Success = success;
            PromptKey = promptKey;
            FailReasonKey = failReasonKey;
        }

        public readonly bool Success;
        public readonly string PromptKey;
        public readonly string FailReasonKey;

        public static InteractionResult Ok(string promptKey = "prompt.interact") => new InteractionResult(true, promptKey);
        public static InteractionResult Failed(string reasonKey) => new InteractionResult(false, null, reasonKey);
    }

    /// <summary>Everything the HUD needs to draw a prompt without knowing the object's type.</summary>
    public readonly struct InteractionPrompt
    {
        public InteractionPrompt(string verbKey, string targetKey, float holdSeconds, bool requirementsMet, string lockedReasonKey)
        {
            VerbKey = verbKey;
            TargetKey = targetKey;
            HoldSeconds = holdSeconds;
            RequirementsMet = requirementsMet;
            LockedReasonKey = lockedReasonKey;
        }

        public readonly string VerbKey;
        public readonly string TargetKey;
        public readonly float HoldSeconds;
        public readonly bool RequirementsMet;
        public readonly string LockedReasonKey;

        public static readonly InteractionPrompt None = new InteractionPrompt(null, null, 0f, false, null);
    }

    /// <summary>
    /// Contract shared by doors, drawers, the chai station, Bukhari, radio, evidence props and hiding spots.
    /// Every interactable must implement all four members and have a tested failure state.
    /// </summary>
    public interface IInteractable
    {
        /// <summary>Stable id used by saves, dialogue conditions and validation.</summary>
        string InteractionId { get; }

        InteractionState State { get; }

        /// <summary>Prompt for the focused state. Must be allocation-light (called every frame while focused).</summary>
        InteractionPrompt GetPrompt(InteractionContext context);

        /// <summary>Begins the interaction. Return <see cref="InteractionResult.Failed"/> for authored refusals.</summary>
        InteractionResult BeginInteract(InteractionContext context);

        /// <summary>Called while the interact button is held (hold-to-use objects).</summary>
        void TickInteract(InteractionContext context, float deltaTime, float progress01);

        /// <summary>Called when the button is released or focus is lost before completion.</summary>
        void CancelInteract(InteractionContext context);
    }

    /// <summary>Per-interaction actor context: who is looking, from where, with what in hand.</summary>
    public readonly struct InteractionContext
    {
        public InteractionContext(GameObject actor, Transform view, float holdProgress01, int carriedItemCount, bool isCrouching, bool hasFlashlight)
        {
            Actor = actor;
            View = view;
            HoldProgress01 = holdProgress01;
            CarriedItemCount = carriedItemCount;
            IsCrouching = isCrouching;
            HasFlashlight = hasFlashlight;
        }

        public readonly GameObject Actor;
        public readonly Transform View;
        public readonly float HoldProgress01;
        public readonly int CarriedItemCount;
        public readonly bool IsCrouching;
        public readonly bool HasFlashlight;
    }

    /// <summary>Optional: interactables that can report their persistent state to the save system.</summary>
    public interface ISaveableInteractable
    {
        string SaveKey { get; }
        string CaptureState();
        void RestoreState(string state);
    }

    /// <summary>Optional: interactables that react to being cancelled (door mid-swing, drawer half open).</summary>
    public interface IInteractableEvents
    {
        event Action<IInteractable> InteractionCompleted;
        event Action<IInteractable, string> InteractionRefused;
    }
}
