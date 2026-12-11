// Chhalawa.Interaction — physically constrained hinged door with latch, collision limits and peek.
using System;
using Chhalawa.Core;
using Chhalawa.Interaction;
using UnityEngine;

namespace Chhalawa.Interaction.Interactables
{
    public enum DoorLockKind
    {
        Unlocked = 0,
        LatchOnly = 1,
        KeyRequired = 2,
        BarredFromOtherSide = 3,
        Frozen = 4
    }

    /// <summary>
    /// Hinge-driven door. The opening angle is physically limited (stop at 92°, smash-resistant),
    /// the latch has its own interaction, and door-peek drives the controller's analog peek offsets.
    /// Everything the save system needs is one string.
    /// </summary>
    [RequireComponent(typeof(ConfigurableJoint))]
    public sealed class DoorInteractable : MonoBehaviour, IInteractable, ISaveableInteractable, IInteractableEvents
    {
        public const string DefaultPrompt = "prompt.door.open";
        public const string ClosePrompt = "prompt.door.close";
        public const string PeekPrompt = "prompt.door.peek";
        public const string LockedPrompt = "prompt.door.locked";
        public const string FrozenPrompt = "prompt.door.frozen";
        public const string LatchPrompt = "prompt.door.latch";

        [Header("Identity")]
        [SerializeField] string interactionId = "door.dhaba.main";

        [Header("Hinge")]
        [SerializeField] Transform hinge;
        [SerializeField] float openAngleDegrees = 92f;
        [SerializeField] float swingSpeedDegreesPerSecond = 165f;
        [SerializeField] float peekAngleDegrees = 24f;
        [SerializeField] DoorLockKind lockKind = DoorLockKind.LatchOnly;
        [SerializeField] string requiredKeyItemId = string.Empty;

        [Header("Audio")]
        [SerializeField] AudioClip openClip;
        [SerializeField] AudioClip closeClip;
        [SerializeField] AudioClip latchClip;
        [SerializeField] AudioClip lockedClip;
        [SerializeField] AudioClip creakClip;

        [Header("Peek")]
        [SerializeField] float peekPanLimit = 0.65f;
        [SerializeField] float peekPitchLimit = 0.35f;

        ConfigurableJoint _joint;
        Rigidbody _body;
        float _currentAngle;
        float _targetAngle;
        float _latchedAngle;
        float _peekYaw;
        float _peekPitch;
        bool _unlocked;
        bool _peeking;

        public string InteractionId => interactionId;
        public InteractionState State { get; private set; } = InteractionState.Available;

        /// <summary>0 = closed, 1 = fully open. Used by AI sightline checks and by validation.</summary>
        public float OpenFraction => Mathf.Clamp01(_currentAngle / Mathf.Max(1f, openAngleDegrees));
        public bool IsLocked => lockKind != DoorLockKind.Unlocked && !_unlocked;
        public Vector2 PeekOffset => new Vector2(_peekYaw, _peekPitch);

        public event Action<IInteractable> InteractionCompleted;
        public event Action<IInteractable, string> InteractionRefused;
        public event Action<DoorInteractable> DoorStateChanged;

        public string SaveKey => $"door.{interactionId}";
        public string CaptureState() => $"{(int)lockKind}|{(_unlocked ? 1 : 0)}|{_targetAngle:F2}";

        public void RestoreState(string state)
        {
            if (string.IsNullOrEmpty(state)) return;
            var parts = state.Split('|');
            if (parts.Length >= 1 && int.TryParse(parts[0], out var kind)) lockKind = (DoorLockKind)kind;
            if (parts.Length >= 2) _unlocked = parts[1] == "1";
            if (parts.Length >= 3 && float.TryParse(parts[2], out var angle))
            {
                _targetAngle = Mathf.Clamp(angle, 0f, openAngleDegrees);
                _currentAngle = _targetAngle;
                ApplyHinge();
            }
        }

        void Awake()
        {
            _joint = GetComponent<ConfigurableJoint>();
            _body = GetComponent<Rigidbody>();
            if (hinge == null) hinge = transform;

            ConfigureJoint();
            _latchedAngle = 0f;
            _targetAngle = 0f;
            ApplyHinge();
        }

        void ConfigureJoint()
        {
            if (_joint == null) return;

            // Physically constrained: limited angular Y drive, high spring, no free spin.
            _joint.angularXMotion = ConfigurableJointMotion.Locked;
            _joint.angularYMotion = ConfigurableJointMotion.Limited;
            _joint.angularZMotion = ConfigurableJointMotion.Locked;
            _joint.linearXMotion = ConfigurableJointMotion.Locked;
            _joint.linearYMotion = ConfigurableJointMotion.Locked;
            _joint.linearZMotion = ConfigurableJointMotion.Locked;

            _joint.lowAngularYLimit = 0f;
            _joint.highAngularYLimit = openAngleDegrees;
            _joint.angularYLimit = new SoftJointLimit { limit = openAngleDegrees, bounciness = 0f, contactDistance = 0.02f };
            _joint.angularYDrive = new JointDrive
            {
                positionSpring = 900f,
                positionDamper = 45f,
                maximumForce = 4000f
            };
            _joint.targetAngularVelocity = Vector3.zero;
            _joint.rotationDriveMode = RotationDriveMode.YDrive;
        }

        public InteractionPrompt GetPrompt(InteractionContext context)
        {
            if (State == InteractionState.Disabled) return InteractionPrompt.None;

            if (lockKind == DoorLockKind.Frozen) return new InteractionPrompt(FrozenPrompt, interactionId, 1.2f, false, FrozenPrompt);
            if (IsLocked && lockKind == DoorLockKind.KeyRequired && !HasKey(context))
                return new InteractionPrompt(LockedPrompt, interactionId, 0f, false, "prompt.needs_key");

            if (_peeking) return new InteractionPrompt(PeekPrompt, interactionId, 0f, true, null);
            if (_currentAngle > 8f) return new InteractionPrompt(ClosePrompt, interactionId, 0f, true, null);
            if (lockKind == DoorLockKind.LatchOnly && !_unlocked)
                return new InteractionPrompt(LatchPrompt, interactionId, 0f, true, null);

            return new InteractionPrompt(DefaultPrompt, interactionId, 0f, true, null);
        }

        static bool HasKey(InteractionContext context) => context.CarriedItemCount > 0;

        public InteractionResult BeginInteract(InteractionContext context)
        {
            if (lockKind == DoorLockKind.Frozen)
            {
                Play(lockedClip);
                InteractionRefused?.Invoke(this, FrozenPrompt);
                return InteractionResult.Failed(FrozenPrompt);
            }

            if (IsLocked)
            {
                if (lockKind == DoorLockKind.KeyRequired && HasKey(context))
                {
                    _unlocked = true;
                    Play(latchClip);
                }
                else
                {
                    Play(lockedClip);
                    InteractionRefused?.Invoke(this, LockedPrompt);
                    return InteractionResult.Failed(LockedPrompt);
                }
            }

            if (lockKind == DoorLockKind.LatchOnly && !_unlocked)
            {
                _unlocked = true;
                Play(latchClip);
                InteractionCompleted?.Invoke(this);
                return InteractionResult.Ok(LatchPrompt);
            }

            if (_peeking)
            {
                StopPeek();
                InteractionCompleted?.Invoke(this);
                return InteractionResult.Ok(PeekPrompt);
            }

            var opening = _targetAngle < openAngleDegrees * 0.5f;
            _targetAngle = opening ? openAngleDegrees : 0f;
            Play(opening ? openClip : closeClip);
            DoorStateChanged?.Invoke(this);
            InteractionCompleted?.Invoke(this);
            return InteractionResult.Ok(opening ? DefaultPrompt : ClosePrompt);
        }

        public void TickInteract(InteractionContext context, float deltaTime, float progress01) { }

        public void CancelInteract(InteractionContext context) { }

        /// <summary>Starts the analog peek from the player rig (space held while facing the door).</summary>
        public bool BeginPeek()
        {
            if (_peeking || _currentAngle > 20f) return false;
            _peeking = true;
            _targetAngle = peekAngleDegrees;
            Play(creakClip);
            return true;
        }

        public void UpdatePeek(Vector2 lookDelta)
        {
            if (!_peeking) return;
            _peekYaw = Mathf.Clamp(_peekYaw + lookDelta.x * 0.35f, -peekPanLimit, peekPanLimit);
            _peekPitch = Mathf.Clamp(_peekPitch + lookDelta.y * 0.25f, -peekPitchLimit, peekPitchLimit);
        }

        public void StopPeek()
        {
            if (!_peeking) return;
            _peeking = false;
            _peekYaw = 0f;
            _peekPitch = 0f;
            _targetAngle = 0f;
        }

        void Update()
        {
            if (Mathf.Abs(_currentAngle - _targetAngle) < 0.05f) return;
            var step = swingSpeedDegreesPerSecond * Time.deltaTime * (_peeking ? 0.35f : 1f);
            _currentAngle = Mathf.MoveTowards(_currentAngle, _targetAngle, step);
            ApplyHinge();
        }

        void ApplyHinge()
        {
            if (_joint != null && _body != null)
            {
                _joint.targetRotation = Quaternion.Euler(0f, _currentAngle, 0f);
                return;
            }

            if (hinge != null) hinge.localRotation = Quaternion.Euler(0f, _currentAngle, 0f);
        }

        void Play(AudioClip clip)
        {
            if (clip == null) return;
            var source = GetComponent<AudioSource>();
            if (source == null) source = gameObject.AddComponent<AudioSource>();
            source.spatialBlend = 1f;
            source.PlayOneShot(clip);
        }

        /// <summary>Opens the door to a scripted angle (narrative beats, AI door bash, validation).</summary>
        public void SetOpenFraction(float fraction01)
        {
            _targetAngle = Mathf.Clamp01(fraction01) * openAngleDegrees;
            _currentAngle = _targetAngle;
            ApplyHinge();
            DoorStateChanged?.Invoke(this);
        }

        public void SetInteractionId(string id) => interactionId = id;
        public void SetLockKind(DoorLockKind kind) => lockKind = kind;

        void OnDrawGizmosSelected()
        {
            Gizmos.color = new Color(0.4f, 0.8f, 1f, 0.35f);
            var origin = hinge != null ? hinge.position : transform.position;
            Gizmos.DrawWireSphere(origin, 0.15f);
        }
    }
}
