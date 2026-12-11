// Chhalawa.Player — pure movement kernel. No Unity API calls, so G2 movement tests run in edit mode.
using Chhalawa.Core.Gameplay;
using UnityEngine;

namespace Chhalawa.Player.Movement
{
    /// <summary>Authored movement tuning. One asset per difficulty/perception profile.</summary>
    [System.Serializable]
    public sealed class MovementTuning
    {
        public float walkSpeed = 1.55f;
        public float sprintSpeed = 3.6f;
        public float crouchSpeed = 0.85f;
        public float proneSpeed = 0.45f;
        public float acceleration = 12f;
        public float deceleration = 16f;
        public float airControl = 0.35f;
        public float gravity = -19.6f;
        public float standHeight = 1.78f;
        public float crouchHeight = 1.12f;
        public float proneHeight = 0.62f;
        public float heightChangeSpeed = 4.5f;
        public float maxSlopeAngle = 47f;
        public float sprintStaminaPerSecond = 0.16f;
        public float staminaRecoveryPerSecond = 0.11f;
        public float staminaRecoveryDelay = 1.4f;
        public float coldShiverSpeedPenalty = 0.22f;
        public float leanMaxDegrees = 16f;
        public float leanSpeed = 3.2f;
        public float bobbingAmplitude = 0.021f;
        public float bobbingFrequency = 8.4f;

        public float SpeedFor(Gait gait) => gait switch
        {
            Gait.Sprint => sprintSpeed,
            Gait.Crouch => crouchSpeed,
            Gait.Prone => proneSpeed,
            Gait.Walk => walkSpeed,
            _ => 0f
        };

        public float EyeHeightFor(Gait gait) => gait switch
        {
            Gait.Crouch => crouchHeight * 0.92f,
            Gait.Prone => proneHeight * 0.75f,
            _ => standHeight * 0.94f
        };
    }

    /// <summary>Mutable per-frame movement state owned by the controller.</summary>
    public struct MovementState
    {
        public MovementState(Vector3 velocity, Vector3 horizontalVelocity, Gait gait, float currentHeight,
            float stamina01, bool isGrounded)
        {
            this.velocity = velocity;
            this.horizontalVelocity = horizontalVelocity;
            this.gait = gait;
            this.currentHeight = currentHeight;
            this.stamina01 = stamina01;
            this.isGrounded = isGrounded;
            this.groundNormalY = 1f;
            this.shiver = 0f;
            this.staminaRecoveryTimer = 0f;
        }


        public Vector3 velocity;
        public Vector3 horizontalVelocity;
        public bool isGrounded;
        public float groundNormalY;
        public Gait gait;
        public float stamina01;
        public float shiver;
        public float currentHeight;
        /// <summary>Seconds elapsed since stamina was last drained; gates regeneration.</summary>
        public float staminaRecoveryTimer;

        public static MovementState Initial(MovementTuning tuning) => new MovementState
        {
            velocity = Vector3.zero,
            horizontalVelocity = Vector3.zero,
            isGrounded = true,
            groundNormalY = 0f,
            gait = Gait.Idle,
            stamina01 = 1f,
            shiver = 0f,
            currentHeight = tuning.standHeight
        };
    }

    /// <summary>Output of one movement step, including the events other systems react to.</summary>
    public readonly struct MovementResult
    {
        public MovementResult(Vector3 velocity, Vector3 horizontalVelocity, Gait gait,
            float currentHeight, float stamina01, bool sprintExhausted, bool landed, float horizontalDistance)
        {
            Velocity = velocity;
            HorizontalVelocity = horizontalVelocity;
            Gait = gait;
            CurrentHeight = currentHeight;
            Stamina01 = stamina01;
            SprintExhausted = sprintExhausted;
            Landed = landed;
            HorizontalDistance = horizontalDistance;
        }

        public readonly Vector3 Velocity;
        public readonly Vector3 HorizontalVelocity;
        public readonly Gait Gait;
        public readonly float CurrentHeight;
        public readonly float Stamina01;
        public readonly bool SprintExhausted;
        public readonly bool Landed;
        public readonly float HorizontalDistance;
    }

    /// <summary>
    /// Deterministic movement integration. Called with explicit inputs each FixedUpdate, so the same
    /// math can be asserted in tests without a Rigidbody.
    /// </summary>
    public static class PlayerMotor
    {
        public const float MinStaminaToSprint = 0.08f;

        /// <summary>Radial dead zone applied to the move axis before it becomes a wish direction.</summary>
        public const float AnalogDeadZone = 0.18f;

        /// <summary>Wish direction in world space from a camera-relative move axis.</summary>
        public static Vector3 DesiredDirection(Vector2 move, float yawDegrees)
        {
            // Analog dead zone first: stick drift must never move the player. 0.18 matches the
            // Input System default processed dead zone and the GDD's "no unintended drift" rule.
            if (move.sqrMagnitude < AnalogDeadZone * AnalogDeadZone) return Vector3.zero;

            var yaw = Quaternion.Euler(0f, yawDegrees, 0f);
            var direction = (yaw * Vector3.forward) * move.y + (yaw * Vector3.right) * move.x;
            return direction.sqrMagnitude > 1e-6f ? direction.normalized : Vector3.zero;
        }

        /// <summary>Integrates one fixed step and returns the new velocity plus derived state.</summary>
        public static MovementResult Step(
            ref MovementState state,
            MovementTuning tuning,
            Vector2 move,
            bool sprintHeld,
            bool crouchHeld,
            bool proneToggled,
            float yawDegrees,
            float deltaTime,
            float warmth01 = 1f)
        {
            if (deltaTime <= 0f)
                return new MovementResult(state.velocity, state.horizontalVelocity, state.gait,
                    state.currentHeight, state.stamina01, false, false, 0f);

            var desired = DesiredDirection(move, yawDegrees);
            var wantsSprint = sprintHeld && !crouchHeld && desired.sqrMagnitude > 0.01f;
            // Hysteresis: once sprinting the player may run themselves dry, but restarting a sprint
            // after exhaustion requires climbing back to MinStaminaToSprint.
            var canSprint = state.stamina01 > 0f
                            && (state.gait == Gait.Sprint || state.stamina01 > MinStaminaToSprint);
            var wasGrounded = state.isGrounded;

            var gait = ResolveGait(state.gait, move, sprintHeld, crouchHeld, proneToggled, state.stamina01);
            if (gait == Gait.Sprint && (!canSprint || !wantsSprint)) gait = Gait.Walk;

            var targetSpeed = tuning.SpeedFor(gait);
            if (warmth01 < 0.35f) targetSpeed *= 1f - tuning.coldShiverSpeedPenalty * (1f - warmth01 / 0.35f);

            var control = state.isGrounded ? 1f : tuning.airControl;
            var targetVelocity = desired * targetSpeed;

            var rate = targetVelocity.sqrMagnitude > state.horizontalVelocity.sqrMagnitude
                ? tuning.acceleration
                : tuning.deceleration;

            state.horizontalVelocity = Vector3.MoveTowards(
                state.horizontalVelocity,
                targetVelocity,
                rate * control * deltaTime);

            var vertical = state.velocity.y + tuning.gravity * deltaTime;
            state.velocity = new Vector3(state.horizontalVelocity.x, vertical, state.horizontalVelocity.z);

            // Stamina: sprinting drains, everything else recovers after a short delay.
            var sprintExhausted = false;
            if (gait == Gait.Sprint && state.horizontalVelocity.sqrMagnitude > 0.04f)
            {
                var drain = tuning.sprintStaminaPerSecond * deltaTime;
                var before = state.stamina01;
                state.stamina01 = Mathf.Max(0f, state.stamina01 - drain);
                state.staminaRecoveryTimer = 0f;
                sprintExhausted = before > 0f && state.stamina01 <= 0f;
            }
            else
            {
                state.staminaRecoveryTimer += deltaTime;
                if (state.staminaRecoveryTimer >= tuning.staminaRecoveryDelay)
                {
                    // Breathing beats before the player can rebuild wind: no instant re-sprint.
                    state.stamina01 = Mathf.Min(1f,
                        state.stamina01 + tuning.staminaRecoveryPerSecond * deltaTime);
                }
            }

            state.currentHeight = Mathf.MoveTowards(state.currentHeight,
                targetHeightFor(gait, tuning), tuning.heightChangeSpeed * deltaTime);
            state.gait = gait;

            var landed = !wasGrounded && state.isGrounded;
            var horizontalDistance = state.horizontalVelocity.magnitude * deltaTime;

            return new MovementResult(
                state.velocity,
                state.horizontalVelocity,
                gait,
                state.currentHeight,
                state.stamina01,
                sprintExhausted,
                landed,
                horizontalDistance);
        }

        static float targetHeightFor(Gait gait, MovementTuning tuning) => gait switch
        {
            Gait.Crouch => tuning.crouchHeight,
            Gait.Prone => tuning.proneHeight,
            _ => tuning.standHeight
        };

        /// <summary>
        /// Resolves the next gait. Crouch is hold-to-crouch, prone is a latch toggled by
        /// <paramref name="proneToggled"/> (callers pass the press edge, not the held level), and
        /// standing up from prone always passes through crouch so the capsule cannot pop under geometry.
        /// </summary>
        static Gait ResolveGait(Gait current, Vector2 move, bool sprintHeld, bool crouchHeld,
            bool proneToggled, float stamina01)
        {
            if (proneToggled) return current == Gait.Prone ? Gait.Crouch : Gait.Prone;
            if (current == Gait.Prone) return Gait.Prone;   // latched until toggled off
            if (crouchHeld) return Gait.Crouch;
            if (current == Gait.Crouch) return Gait.Crouch; // releasing crouch stands up on the next step

            if (move.sqrMagnitude < 0.01f) return Gait.Idle;
            if (sprintHeld && stamina01 > 0f) return Gait.Sprint;
            return Gait.Walk;
        }

        /// <summary>
        /// Ground snapping. The controller passes the downward hit normal, and slopes steeper than
        /// <see cref="MovementTuning.maxSlopeAngle"/> reject the move so the player slides instead of walking up walls.
        /// </summary>
        public static bool IsWalkable(float groundNormalY, MovementTuning tuning)
        {
            var angle = Mathf.Acos(Mathf.Clamp(groundNormalY, -1f, 1f)) * Mathf.Rad2Deg;
            return angle <= tuning.maxSlopeAngle;
        }

        /// <summary>Head bob offset for the camera. Amplitude is scaled by gait and stamina.</summary>
        public static Vector3 ComputeHeadBob(float phase, Gait gait, MovementTuning tuning, float horizontalSpeed)
        {
            if (gait == Gait.Idle) return Vector3.zero;

            var speedFactor = Mathf.Clamp01(horizontalSpeed / Mathf.Max(0.01f, tuning.sprintSpeed));
            var amplitude = tuning.bobbingAmplitude * (gait == Gait.Sprint ? 1.35f : 1f) * speedFactor;
            var vertical = Mathf.Sin(phase * tuning.bobbingFrequency) * amplitude;
            var lateral = Mathf.Cos(phase * tuning.bobbingFrequency * 0.5f) * amplitude * 0.6f;
            return new Vector3(lateral, vertical, 0f);
        }

        /// <summary>Lean roll in degrees for Q/E and analog door peek.</summary>
        public static float ComputeLeanRoll(float leanAxis, float doorPeekYaw, float doorPeekPitch, MovementTuning tuning)
        {
            var axis = Mathf.Clamp(leanAxis + doorPeekYaw, -1f, 1f);
            return axis * tuning.leanMaxDegrees;
        }

        /// <summary>Camera pitch offset when peeking through a partially open door.</summary>
        public static float ComputePeekPitch(float doorPeekPitch, float maxDegrees = 12f) =>
            Mathf.Clamp(doorPeekPitch, -1f, 1f) * maxDegrees;
    }
}
