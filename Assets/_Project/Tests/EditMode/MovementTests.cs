// G2 — movement gate. Asserts the movement kernel against GDD §7 numbers.
using Chhalawa.Core.Gameplay;
using Chhalawa.Player.Movement;
using NUnit.Framework;
using UnityEngine;

namespace Chhalawa.Tests.EditMode
{
    public sealed class MovementTests
    {
        static MovementTuning Tuning() => new MovementTuning();

        static MovementState Fresh(float stamina01 = 1f) => new MovementState
        {
            velocity = Vector3.zero,
            horizontalVelocity = Vector3.zero,
            gait = Gait.Idle,
            currentHeight = Tuning().standHeight,
            stamina01 = stamina01,
            isGrounded = true
        };

        [Test]
        public void ForwardInputAtRestYawMovesTowardPositiveZ()
        {
            var direction = PlayerMotor.DesiredDirection(new Vector2(0f, 1f), 0f);
            Assert.AreEqual(0f, direction.x, 1e-4f, "No lateral drift on pure forward input.");
            Assert.AreEqual(1f, direction.z, 1e-4f, "Yaw 0 faces +Z.");
            Assert.AreEqual(0f, direction.y, 1e-4f, "Wish direction stays horizontal.");
        }

        [Test]
        public void StrafingRightAtYawZeroMovesTowardPositiveX()
        {
            var direction = PlayerMotor.DesiredDirection(new Vector2(1f, 0f), 0f);
            Assert.AreEqual(1f, direction.x, 1e-4f);
            Assert.AreEqual(0f, direction.z, 1e-4f);
        }

        [Test]
        public void DiagonalInputIsNormalisedSoSprintCannotBeFasterDiagonally()
        {
            var direction = PlayerMotor.DesiredDirection(new Vector2(1f, 1f), 0f);
            Assert.AreEqual(1f, direction.magnitude, 1e-4f, "Diagonal wish direction must be unit length.");
        }

        [Test]
        public void YawNinetyTurnsForwardIntoPositiveX()
        {
            var direction = PlayerMotor.DesiredDirection(new Vector2(0f, 1f), 90f);
            Assert.AreEqual(1f, direction.x, 1e-3f);
            Assert.AreEqual(0f, direction.z, 1e-3f);
        }

        [Test]
        public void DeadZoneInputProducesNoDirection()
        {
            var direction = PlayerMotor.DesiredDirection(new Vector2(0.01f, 0.01f), 0f);
            Assert.AreEqual(0f, direction.magnitude, "Sub-threshold stick noise must not move the player.");
        }

        [Test]
        public void WalkSpeedReachesAuthoredValueWithinHalfASecond()
        {
            var tuning = Tuning();
            var state = Fresh();
            var move = new Vector2(0f, 1f);
            float dt = 1f / 60f;

            for (int i = 0; i < 30; i++)
                PlayerMotor.Step(ref state, tuning, move, false, false, false, 0f, dt, 1f);

            Assert.AreEqual(tuning.walkSpeed, state.horizontalVelocity.magnitude, 0.05f,
                "Walk should settle at the authored speed.");
            Assert.AreEqual(Gait.Walk, state.gait);
        }

        [Test]
        public void SprintIsFasterThanWalk()
        {
            var tuning = Tuning();
            var walker = Fresh();
            var sprinter = Fresh();
            var move = new Vector2(0f, 1f);
            float dt = 1f / 60f;

            for (int i = 0; i < 60; i++)
            {
                PlayerMotor.Step(ref walker, tuning, move, false, false, false, 0f, dt, 1f);
                PlayerMotor.Step(ref sprinter, tuning, move, true, false, false, 0f, dt, 1f);
            }

            Assert.AreEqual(Gait.Sprint, sprinter.gait, "Sprint input should select the sprint gait.");
            Assert.Greater(sprinter.horizontalVelocity.magnitude, walker.horizontalVelocity.magnitude + 1f,
                "Sprint must be meaningfully faster than walk.");
        }

        [Test]
        public void SprintDrainsStaminaAndExhaustionFallsBackToWalk()
        {
            var tuning = Tuning();
            var state = Fresh(stamina01: PlayerMotor.MinStaminaToSprint + 0.01f);
            var move = new Vector2(0f, 1f);
            float dt = 1f / 60f;
            bool exhaustedEver = false;

            for (int i = 0; i < 240; i++)
            {
                var result = PlayerMotor.Step(ref state, tuning, move, true, false, false, 0f, dt, 1f);
                exhaustedEver |= result.SprintExhausted;
                if (exhaustedEver) break;
            }

            Assert.IsTrue(exhaustedEver, "Sprinting until empty should report exhaustion once.");
            Assert.GreaterOrEqual(state.stamina01, 0f, "Stamina can never go negative.");

            // The dropout happens on the following step: the frame stamina empties still counts as a
            // sprint, which is what keeps the transition from stuttering.
            PlayerMotor.Step(ref state, tuning, move, true, false, false, 0f, dt, 1f);
            Assert.AreEqual(Gait.Walk, state.gait, "After exhaustion the player drops to walk.");

            // Recovery is delayed, so a four-second burst cannot chain straight into another sprint.
            var immediate = Fresh(stamina01: 0.02f);
            for (int i = 0; i < 10; i++)
                PlayerMotor.Step(ref immediate, tuning, move, true, false, false, 0f, dt, 1f);
            Assert.AreEqual(Gait.Walk, immediate.gait,
                "With stamina under the sprint floor and no recovery yet, the player walks.");
        }

        [Test]
        public void CrouchLowersCapsuleHeightAndSlowsMovement()
        {
            var tuning = Tuning();
            var state = Fresh();
            var move = new Vector2(0f, 1f);
            float dt = 1f / 60f;

            for (int i = 0; i < 90; i++)
                PlayerMotor.Step(ref state, tuning, move, false, true, false, 0f, dt, 1f);

            Assert.AreEqual(Gait.Crouch, state.gait);
            Assert.AreEqual(tuning.crouchHeight, state.currentHeight, 0.02f,
                "Capsule height should converge on the crouch height.");
            Assert.Less(state.horizontalVelocity.magnitude, tuning.walkSpeed,
                "Crouch walk is slower than standing walk.");
        }

        [Test]
        public void ProneIsLowerAndSlowerThanCrouch()
        {
            var tuning = Tuning();
            var crouched = Fresh();
            var prone = Fresh();
            var move = new Vector2(0f, 1f);
            float dt = 1f / 60f;

            for (int i = 0; i < 120; i++)
            {
                // Prone is a latch driven by the press edge, so pass `true` on the first frame only.
                PlayerMotor.Step(ref crouched, tuning, move, false, true, false, 0f, dt, 1f);
                PlayerMotor.Step(ref prone, tuning, move, false, false, i == 0, 0f, dt, 1f);
            }

            Assert.AreEqual(Gait.Prone, prone.gait);
            Assert.Less(prone.currentHeight, crouched.currentHeight);
            Assert.Less(prone.horizontalVelocity.magnitude, crouched.horizontalVelocity.magnitude);
        }

        [Test]
        public void ColdWarmthPenalisesMovementSpeed()
        {
            var tuning = Tuning();
            var warm = Fresh();
            var cold = Fresh();
            var move = new Vector2(0f, 1f);
            float dt = 1f / 60f;

            for (int i = 0; i < 60; i++)
            {
                PlayerMotor.Step(ref warm, tuning, move, false, false, false, 0f, dt, 1f);
                PlayerMotor.Step(ref cold, tuning, move, false, false, false, 0f, dt, 0.1f);
            }

            Assert.Less(cold.horizontalVelocity.magnitude, warm.horizontalVelocity.magnitude,
                "Freezing movement must be slower than warm movement.");
        }

        [Test]
        public void ZeroDeltaTimeIsANoOp()
        {
            var tuning = Tuning();
            var state = Fresh();
            state.horizontalVelocity = new Vector3(1f, 0f, 1f);
            var before = state.horizontalVelocity;

            var result = PlayerMotor.Step(ref state, tuning, new Vector2(0f, 1f), true, false, false, 0f, 0f, 1f);

            Assert.AreEqual(before.x, result.HorizontalVelocity.x, 1e-6f);
            Assert.AreEqual(before.z, result.HorizontalVelocity.z, 1e-6f);
        }

        [Test]
        public void ReleasingInputDeceleratesToRest()
        {
            var tuning = Tuning();
            var state = Fresh();
            float dt = 1f / 60f;

            for (int i = 0; i < 60; i++)
                PlayerMotor.Step(ref state, tuning, new Vector2(0f, 1f), false, false, false, 0f, dt, 1f);

            for (int i = 0; i < 120; i++)
                PlayerMotor.Step(ref state, tuning, Vector2.zero, false, false, false, 0f, dt, 1f);

            Assert.Less(state.horizontalVelocity.magnitude, 0.02f, "Player must come to a full stop.");
        }

        [Test]
        public void GaitNoiseRadiusOrdersSprintLoudestAndProneQuietest()
        {
            Assert.Greater(Gait.Sprint.NoiseRadius(), Gait.Walk.NoiseRadius());
            Assert.Greater(Gait.Walk.NoiseRadius(), Gait.Crouch.NoiseRadius());
            Assert.Greater(Gait.Crouch.NoiseRadius(), Gait.Prone.NoiseRadius());
            Assert.AreEqual(0f, Gait.Idle.NoiseRadius());
        }
    }
}
