// Chhalawa.Player — immutable per-frame input snapshot. One struct, one consumer, zero allocations.
using UnityEngine;

namespace Chhalawa.Player.Input
{
    /// <summary>
    /// Player-facing alias of <see cref="Chhalawa.Core.Gameplay.Gait"/>. Audio and AI consume the Core
    /// enum so they never need to reference the player assembly.
    /// </summary>
    public enum PlayerGait
    {
        Idle = 0,
        Walk = 1,
        Sprint = 2,
        Crouch = 3,
        Prone = 4
    }

    public enum InputDeviceKind
    {
        KeyboardMouse = 0,
        Gamepad = 1,
        Touch = 2
    }

    /// <summary>
    /// Frame input. Controller code never touches Input System types directly, which keeps the
    /// movement math testable in edit mode with synthetic frames.
    /// </summary>
    public readonly struct PlayerInputFrame
    {
        public PlayerInputFrame(
            Vector2 move,
            Vector2 lookDelta,
            bool sprintHeld,
            bool sprintPressed,
            bool crouchHeld,
            bool pronePressed,
            bool interactHeld,
            bool interactPressed,
            float leanAxis,
            bool doorPeekHeld,
            bool flashlightPressed,
            bool radioPressed,
            bool polaroidPressed,
            bool pausePressed,
            float doorPeekYaw,
            float doorPeekPitch,
            InputDeviceKind device,
            bool hasInput)
        {
            Move = Vector2.ClampMagnitude(move, 1f);
            LookDelta = lookDelta;
            SprintHeld = sprintHeld;
            SprintPressed = sprintPressed;
            CrouchHeld = crouchHeld;
            PronePressed = pronePressed;
            InteractHeld = interactHeld;
            InteractPressed = interactPressed;
            LeanAxis = Mathf.Clamp(leanAxis, -1f, 1f);
            DoorPeekHeld = doorPeekHeld;
            FlashlightPressed = flashlightPressed;
            RadioPressed = radioPressed;
            PolaroidPressed = polaroidPressed;
            PausePressed = pausePressed;
            DoorPeekYaw = doorPeekYaw;
            DoorPeekPitch = doorPeekPitch;
            Device = device;
            HasInput = hasInput;
        }

        public readonly Vector2 Move;
        public readonly Vector2 LookDelta;
        public readonly bool SprintHeld;
        public readonly bool SprintPressed;
        public readonly bool CrouchHeld;
        public readonly bool PronePressed;
        public readonly bool InteractHeld;
        public readonly bool InteractPressed;
        /// <summary>-1 = lean left (Q), +1 = lean right (E).</summary>
        public readonly float LeanAxis;
        public readonly bool DoorPeekHeld;
        public readonly bool FlashlightPressed;
        public readonly bool RadioPressed;
        public readonly bool PolaroidPressed;
        public readonly bool PausePressed;
        public readonly float DoorPeekYaw;
        public readonly float DoorPeekPitch;
        public readonly InputDeviceKind Device;
        public readonly bool HasInput;

        public static readonly PlayerInputFrame None = new PlayerInputFrame(
            Vector2.zero, Vector2.zero, false, false, false, false, false, false, 0f, false,
            false, false, false, false, 0f, 0f, InputDeviceKind.KeyboardMouse, false);
    }

    /// <summary>Anything that can produce a frame: desktop input, synthetic tests, or a recorded replay.</summary>
    public interface IInputSource
    {
        PlayerInputFrame Poll(float deltaTime);
        bool IsAvailable { get; }
        InputDeviceKind PreferredDevice { get; }
    }

    /// <summary>Scriptable test/replay source so movement can be verified without a player.</summary>
    public sealed class ScriptedInputSource : IInputSource
    {
        PlayerInputFrame _frame = PlayerInputFrame.None;

        public bool IsAvailable => true;
        public InputDeviceKind PreferredDevice => _frame.Device;

        public void SetFrame(PlayerInputFrame frame) => _frame = frame;
        public void Clear() => _frame = PlayerInputFrame.None;

        public PlayerInputFrame Poll(float deltaTime) => _frame;
    }
}
