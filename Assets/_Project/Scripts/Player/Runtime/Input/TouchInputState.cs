// Chhalawa.Player — virtual touch state written by the UI overlay, merged into the same input frame.
using UnityEngine;

namespace Chhalawa.Player.Input
{
    /// <summary>
    /// Shared mutable touch state. The UI assembly's on-screen controls write here; the player reads it
    /// in <see cref="CompositeInputSource"/>. Keeping it in Chhalawa.Player avoids a UI ⇄ Player cycle.
    /// </summary>
    public sealed class TouchInputState
    {
        public Vector2 MoveAxis;
        public Vector2 LookDelta;
        public bool SprintHeld;
        public bool CrouchHeld;
        public bool InteractHeld;
        public bool InteractPressed;
        public bool FlashlightPressed;
        public bool RadioPressed;
        public bool PolaroidPressed;
        public bool PausePressed;
        public bool DoorPeekHeld;
        public float DoorPeekYaw;
        public float DoorPeekPitch;
        public float LeanAxis;
        public bool Active;

        /// <summary>Mirroring swaps the visual layout only; the axis values are already screen-relative.</summary>
        public void ApplyLeftHandedMirror(bool mirrored)
        {
            if (!mirrored) return;
            // A mirror flips the horizontal component of both sticks so "left" means the same on screen.
            MoveAxis.x = -MoveAxis.x;
            LookDelta.x = -LookDelta.x;
            LeanAxis = -LeanAxis;
        }

        public void ClearTransient()
        {
            InteractPressed = false;
            FlashlightPressed = false;
            RadioPressed = false;
            PolaroidPressed = false;
            PausePressed = false;
        }

        public void Reset()
        {
            MoveAxis = Vector2.zero;
            LookDelta = Vector2.zero;
            SprintHeld = false;
            CrouchHeld = false;
            InteractHeld = false;
            DoorPeekHeld = false;
            DoorPeekYaw = 0f;
            DoorPeekPitch = 0f;
            LeanAxis = 0f;
            Active = false;
            ClearTransient();
        }
    }
}
