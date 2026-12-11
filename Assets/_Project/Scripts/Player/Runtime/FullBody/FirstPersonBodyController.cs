// Chhalawa.Player — the full-body first-person controller (GDD §7).
// Walk, sprint, crouch/prone, Q/E lean, analog door peek, foot IK, hand targets and cold shiver.
using System;
using Chhalawa.Audio;
using Chhalawa.Core;
using Chhalawa.Core.Settings;
using Chhalawa.Interaction;
using Chhalawa.Interaction.Interactables;
using Chhalawa.Player.Input;
using Chhalawa.Player.Movement;
using Chhalawa.Player.Vitals;
using Chhalawa.Core.Gameplay;
using UnityEngine;

namespace Chhalawa.Player.FullBody
{
    /// <summary>
    /// Single owner of player movement. Reads an <see cref="IInputSource"/>, integrates through the pure
    /// <see cref="PlayerMotor"/>, then feeds the look rig, foot IK, hand animator and gameplay systems.
    /// </summary>
    [RequireComponent(typeof(CharacterController))]
    public sealed class FirstPersonBodyController : MonoBehaviour
    {
        [Header("Tuning")]
        [SerializeField] MovementTuning tuning = new MovementTuning();
        [SerializeField] LayerMask groundMask = ~0;
        [SerializeField] float groundSnapDistance = 0.35f;
        [SerializeField] float coyoteSeconds = 0.12f;

        [Header("References")]
        [SerializeField] FullBodyLookRig lookRig;
        [SerializeField] PlayerVitals vitals;
        [SerializeField] FootstepSystem footsteps;
        [SerializeField] InteractionFocus interactionFocus;
        [SerializeField] FullBodyAnimator animator;

        [Header("Behaviour")]
        [SerializeField] bool enableLean = true;
        [SerializeField] bool enableDoorPeek = true;
        [SerializeField] bool drawDebugState;

        CharacterController _controller;
        IInputSource _inputSource;
        SettingsService _settings;

        MovementState _state;
        Gait _gait = Gait.Idle;
        float _verticalVelocity;
        float _coyoteTimer;
        float _bobPhase;
        float _landingOffset;
        DoorInteractable _peekDoor;
        bool _peeking;

        public MovementState MovementState => _state;
        public Gait Gait => _gait;
        public bool IsGrounded => _state.isGrounded;
        public bool IsPeeking => _peeking;
        public MovementTuning Tuning => tuning;
        public Vector3 HorizontalVelocity => _state.horizontalVelocity;

        public event Action<Gait> GaitChanged;
        public event Action<bool> PeekChanged;

        void Awake()
        {
            _controller = GetComponent<CharacterController>();
            ConfigureController();
            _state = MovementState.Initial(tuning);

            if (vitals == null) vitals = GetComponentInChildren<PlayerVitals>();
            if (lookRig == null) lookRig = GetComponentInChildren<FullBodyLookRig>();
            if (footsteps == null) footsteps = GetComponentInChildren<FootstepSystem>();
            if (interactionFocus == null) interactionFocus = GetComponentInChildren<InteractionFocus>();
        }

        void ConfigureController()
        {
            _controller.height = tuning.standHeight;
            _controller.radius = 0.31f;
            _controller.center = new Vector3(0f, tuning.standHeight * 0.5f, 0f);
            _controller.slopeLimit = tuning.maxSlopeAngle;
            _controller.stepOffset = 0.42f;
            _controller.skinWidth = 0.03f;
            _controller.minMoveDistance = 0f;
        }

        public void Bind(IInputSource source, SettingsService settings)
        {
            _inputSource = source;
            _settings = settings;
        }

        /// <summary>Swaps the input source (tests, replays, cutscene takeover).</summary>
        public void SetInputSource(IInputSource source) => _inputSource = source;

        void Update()
        {
            var delta = Time.deltaTime;
            if (delta <= 0f) return;

            var frame = _inputSource?.Poll(delta) ?? PlayerInputFrame.None;

            UpdateLook(frame, delta);
            UpdateGaitAndMove(frame, delta);
            UpdateInteraction(frame, delta);
            UpdatePeek(frame, delta);
            UpdateRig(frame, delta);
            UpdateVitalsEnvironment();
        }

        void UpdateLook(PlayerInputFrame frame, float delta)
        {
            lookRig?.ApplyLook(frame.LookDelta);
            if (_peeking && _peekDoor != null) _peekDoor.UpdatePeek(frame.LookDelta);
        }

        void UpdateGaitAndMove(PlayerInputFrame frame, float delta)
        {
            var yaw = lookRig != null ? lookRig.Yaw : transform.eulerAngles.y;
            var warmth = vitals?.Warmth01 ?? 1f;

            var result = PlayerMotor.Step(
                ref _state,
                tuning,
                frame.Move,
                frame.SprintHeld,
                frame.CrouchHeld,
                frame.PronePressed,
                yaw,
                delta,
                warmth);

            if (result.Gait != _gait)
            {
                _gait = result.Gait;
                GaitChanged?.Invoke(_gait);
            }

            var motion = new Vector3(result.HorizontalVelocity.x, _state.velocity.y, result.HorizontalVelocity.z) * delta;
            _controller.Move(motion);

            UpdateGrounding(delta);
            ApplyHeight(result.CurrentHeight, delta);

            if (result.Stamina01 <= 0f && frame.SprintHeld)
                vitals?.SpendStamina(0f);

            if (vitals != null && _gait == Gait.Sprint && result.HorizontalVelocity.sqrMagnitude > 0.04f)
                vitals.SetStamina(result.Stamina01);

            if (footsteps != null)
            {
                if (!_state.isGrounded) footsteps.enabled = false;
                else
                {
                    footsteps.enabled = true;
                    footsteps.AccumulateMovement(result.HorizontalDistance, _gait);
                }
            }

            if (result.Landed && lookRig != null) lookRig.NotifyLanded(_state.velocity.y);
            if (lookRig != null) lookRig.NotifyFootstep(_gait, result.HorizontalVelocity.magnitude, tuning, delta);
            animator?.SetLocomotion(result.HorizontalVelocity.magnitude, _gait, _state.isGrounded);
        }

        void UpdateGrounding(float delta)
        {
            var wasGrounded = _state.isGrounded;
            _state.isGrounded = _controller.isGrounded;

            if (!_state.isGrounded)
            {
                // Ground snap keeps the player glued to descending slopes and stairs.
                if (Physics.Raycast(transform.position + Vector3.up * 0.4f, Vector3.down, out var hit,
                        groundSnapDistance + 0.4f, groundMask, QueryTriggerInteraction.Ignore))
                {
                    _state.groundNormalY = hit.normal.y;
                    if (PlayerMotor.IsWalkable(hit.normal.y, tuning)) _coyoteTimer = coyoteSeconds;
                }
            }
            else
            {
                _coyoteTimer = coyoteSeconds;
                if (Physics.Raycast(transform.position + Vector3.up * 0.3f, Vector3.down, out var hit, 1.2f, groundMask,
                        QueryTriggerInteraction.Ignore))
                    _state.groundNormalY = hit.normal.y;
            }

            if (!wasGrounded && _state.isGrounded && _verticalVelocity < -4f) lookRig?.NotifyLanded(_verticalVelocity);
            _coyoteTimer = Mathf.Max(0f, _coyoteTimer - delta);
            _state.isGrounded |= _coyoteTimer > 0f && Mathf.Abs(_state.velocity.y) < 0.1f;
        }

        void ApplyHeight(float targetHeight, float delta)
        {
            if (Mathf.Abs(_controller.height - targetHeight) < 0.005f) return;

            _controller.height = Mathf.MoveTowards(_controller.height, targetHeight, tuning.heightChangeSpeed * delta);
            _controller.center = new Vector3(0f, _controller.height * 0.5f, 0f);

            if (lookRig == null) return;
            var eye = tuning.EyeHeightFor(_gait);
            if (lookRig.CameraTransform != null)
                lookRig.CameraTransform.localPosition = new Vector3(0f, eye - _controller.height, 0f);
        }

        void UpdateInteraction(PlayerInputFrame frame, float delta)
        {
            if (interactionFocus == null) return;

            if (vitals != null) interactionFocus.HoldSpeedScale = vitals.InteractionSpeedScale;

            var crouching = _gait == Gait.Crouch || _gait == Gait.Prone;
            var flashlight = vitals != null && vitals.FlashlightOn;
            var carried = 0;

            if (frame.InteractPressed)
                interactionFocus.PressInteract(carried, crouching, flashlight);
            else if (frame.InteractHeld)
                interactionFocus.TickInteract(delta, carried, crouching, flashlight);
            else
                interactionFocus.ReleaseInteract();

            if (frame.FlashlightPressed && vitals != null) vitals.TriggerFlashlight();
        }

        void UpdatePeek(PlayerInputFrame frame, float delta)
        {
            if (!enableDoorPeek) return;

            var interactable = interactionFocus?.Focused;
            var door = interactable as DoorInteractable;

            if (frame.DoorPeekHeld && door != null && !_peeking)
            {
                if (door.BeginPeek())
                {
                    _peeking = true;
                    _peekDoor = door;
                    PeekChanged?.Invoke(true);
                }
            }
            else if (!frame.DoorPeekHeld && _peeking)
            {
                _peekDoor?.StopPeek();
                _peeking = false;
                _peekDoor = null;
                PeekChanged?.Invoke(false);
            }
        }

        void UpdateRig(PlayerInputFrame frame, float delta)
        {
            if (lookRig == null) return;

            var leanAxis = enableLean ? frame.LeanAxis : 0f;
            var peekYaw = _peeking && _peekDoor != null ? _peekDoor.PeekOffset.x : 0f;
            var peekPitch = _peeking && _peekDoor != null ? _peekDoor.PeekOffset.y : 0f;

            lookRig.UpdateRig(delta, leanAxis, peekYaw, peekPitch, tuning);
            animator?.SetStance(_gait, leanAxis, _state.isGrounded, _state.horizontalVelocity.magnitude);
        }

        void UpdateVitalsEnvironment()
        {
            if (vitals == null) return;
            var sheltered = Physics.Raycast(transform.position + Vector3.up, Vector3.up, out var hit, 12f,
                ~0, QueryTriggerInteraction.Ignore);
            vitals.SetEnvironment(sheltered, 0.4f, 0f);
        }

        /// <summary>Restores a loaded save into the controller and look rig.</summary>
        public void ApplySaveState(float x, float y, float z, float yaw, float pitch, float stamina01, float warmth01, float battery01)
        {
            _controller.enabled = false;
            transform.position = new Vector3(x, y, z);
            _controller.enabled = true;

            lookRig?.SetLook(yaw, pitch);
            vitals?.LoadStamina(stamina01);
            vitals?.LoadWarmth(warmth01);
            vitals?.LoadBattery(battery01);
            _state = MovementState.Initial(tuning);
            _state.stamina01 = stamina01;
        }

        void OnDrawGizmosSelected()
        {
            if (!drawDebugState) return;
            Gizmos.color = _state.isGrounded ? Color.green : Color.red;
            Gizmos.DrawWireCube(transform.position + Vector3.up * 0.1f, new Vector3(0.6f, 0.1f, 0.6f));
        }

        /// <summary>Teleports without physics interpolation (zone transitions, cutscene hand-off).</summary>
        public void Teleport(Vector3 position, float yaw)
        {
            _controller.enabled = false;
            transform.position = position;
            _controller.enabled = true;
            lookRig?.SetLook(yaw, 0f);
            _state.velocity = Vector3.zero;
            _state.horizontalVelocity = Vector3.zero;
        }
    }
}
