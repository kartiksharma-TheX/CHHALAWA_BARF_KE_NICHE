// Chhalawa.Player — first-person camera + full-body spine/neck follow + procedural head motion.
using Chhalawa.Core.Settings;
using Chhalawa.Player.Movement;
using Chhalawa.Player.Vitals;
using Chhalawa.Core.Gameplay;
using UnityEngine;

namespace Chhalawa.Player.FullBody
{
    /// <summary>
    /// Owns the camera transform and keeps the visible body coherent:
    ///   * yaw drives the body root, pitch is applied to the camera and distributed into spine/neck
    ///   * procedural head bob, shiver and lean are applied to the camera *after* look input
    ///   * the camera never clips inside the body because it is parented to the head bone
    /// </summary>
    [DefaultExecutionOrder(-100)]
    public sealed class FullBodyLookRig : MonoBehaviour
    {
        [Header("Transforms")]
        [SerializeField] Transform cameraTransform;
        [SerializeField] Transform bodyRoot;
        [SerializeField] Transform spineBone;
        [SerializeField] Transform neckBone;
        [SerializeField] Transform headBone;

        [Header("Look")]
        [SerializeField] float minPitch = -85f;
        [SerializeField] float maxPitch = 82f;
        [SerializeField] float smoothTime = 0.035f;

        [Header("Body follow")]
        [SerializeField, Range(0f, 0.6f)] float spineShare = 0.22f;
        [SerializeField, Range(0f, 0.4f)] float neckShare = 0.16f;
        [SerializeField] bool applyToBones = true;

        [Header("Procedural")]
        [SerializeField] float breathingAmplitude = 0.006f;
        [SerializeField] float landingDip = 0.05f;
        [SerializeField] float landingDipRecovery = 6f;

        SettingsService _settings;
        PlayerVitals _vitals;

        float _yaw;
        float _pitch;
        float _smoothedYaw;
        float _smoothedPitch;
        float _yawVelocity;
        float _pitchVelocity;
        float _bobPhase;
        float _dipOffset;
        float _breathTime;
        float _landingOffset;

        Quaternion _spineRest;
        Quaternion _neckRest;
        bool _boneRestsCaptured;

        public float Yaw => _smoothedYaw;
        public float Pitch => _smoothedPitch;
        public Transform CameraTransform => cameraTransform;
        public float CurrentFov { get; private set; } = 78f;

        public void Bind(SettingsService settings, PlayerVitals vitals)
        {
            _settings = settings;
            _vitals = vitals;
            if (_settings != null)
            {
                _settings.Changed += OnSettingsChanged;
                ApplySettings(_settings.Current);
            }
        }

        void OnDestroy()
        {
            if (_settings != null) _settings.Changed -= OnSettingsChanged;
        }

        void OnSettingsChanged(object sender, SettingsChangedEventArgs args) => ApplySettings(args.Settings);

        void ApplySettings(GameSettingsData data)
        {
            if (data == null || cameraTransform == null) return;
            var camera = cameraTransform.GetComponent<Camera>();
            if (camera == null) return;
            CurrentFov = Mathf.Clamp(data.fieldOfView, GameSettingsData.MinFov, GameSettingsData.MaxFov);
            camera.fieldOfView = CurrentFov;
        }

        void Awake()
        {
            if (cameraTransform == null && Camera.main != null) cameraTransform = Camera.main.transform;
            CaptureBoneRests();
        }

        void CaptureBoneRests()
        {
            if (_boneRestsCaptured) return;
            if (spineBone != null) _spineRest = spineBone.localRotation;
            if (neckBone != null) _neckRest = neckBone.localRotation;
            _boneRestsCaptured = spineBone != null || neckBone != null;
        }

        /// <summary>Applies a look delta delivered by the input frame (already device- and sensitivity-scaled).</summary>
        public void ApplyLook(Vector2 lookDelta)
        {
            if (lookDelta.sqrMagnitude <= 0f) return;
            _yaw += lookDelta.x;
            _pitch = Mathf.Clamp(_pitch - lookDelta.y, minPitch, maxPitch);
        }

        /// <summary>Directly sets orientation (used when loading a save or teleporting between zones).</summary>
        public void SetLook(float yawDegrees, float pitchDegrees)
        {
            _yaw = yawDegrees;
            _pitch = Mathf.Clamp(pitchDegrees, minPitch, maxPitch);
            _smoothedYaw = _yaw;
            _smoothedPitch = _pitch;
        }

        public void NotifyFootstep(Gait gait, float horizontalSpeed, MovementTuning tuning, float deltaTime)
        {
            _bobPhase += deltaTime * Mathf.Lerp(1f, 1.8f, horizontalSpeed / Mathf.Max(0.01f, tuning.sprintSpeed));
            var target = PlayerMotor.ComputeHeadBob(_bobPhase, gait, tuning, horizontalSpeed);
            _landingOffset = Mathf.Lerp(_landingOffset, target.y, 1f - Mathf.Exp(-14f * deltaTime));
        }

        public void NotifyLanded(float verticalSpeed)
        {
            _landingOffset -= Mathf.Clamp(verticalSpeed * 0.012f, 0f, landingDip);
        }

        public void UpdateRig(float deltaTime, float leanAxis, float doorPeekYaw, float doorPeekPitch, MovementTuning tuning)
        {
            _smoothedYaw = Mathf.SmoothDampAngle(_smoothedYaw, _yaw, ref _yawVelocity, smoothTime);
            _smoothedPitch = Mathf.SmoothDampAngle(_smoothedPitch, _pitch, ref _pitchVelocity, smoothTime);

            if (bodyRoot != null)
                bodyRoot.rotation = Quaternion.Euler(0f, _smoothedYaw, 0f);

            if (cameraTransform == null) return;

            var leanRoll = PlayerMotor.ComputeLeanRoll(leanAxis, doorPeekYaw, 0f, tuning);
            var peekPitch = PlayerMotor.ComputePeekPitch(doorPeekPitch);

            _breathTime += deltaTime;
            var breath = Mathf.Sin(_breathTime * Mathf.PI * 2f * Mathf.Max(0.05f, _vitals?.BreathRateHz ?? 0.28f)) * breathingAmplitude;
            var shiver = _vitals != null ? _vitals.ShiverOffset : Vector3.zero;

            var baseRotation = Quaternion.Euler(_smoothedPitch + peekPitch, _smoothedYaw, leanRoll);
            cameraTransform.rotation = baseRotation;

            var headOffset = new Vector3(shiver.x, breath + shiver.y + _landingOffset, 0f);
            cameraTransform.localPosition = new Vector3(0f, 0f, 0f);

            _dipOffset = Mathf.Lerp(_dipOffset, 0f, 1f - Mathf.Exp(-landingDipRecovery * deltaTime));
            cameraTransform.position += cameraTransform.rotation * headOffset;

            if (!applyToBones) return;

            var remainingPitch = _smoothedPitch * (1f - spineShare - neckShare);
            if (spineBone != null)
                spineBone.localRotation = _spineRest * Quaternion.Euler(_smoothedPitch * spineShare, 0f, leanRoll * 0.5f);
            if (neckBone != null)
                neckBone.localRotation = _neckRest * Quaternion.Euler(_smoothedPitch * neckShare, 0f, 0f);
            if (headBone != null)
                headBone.localRotation = Quaternion.Euler(remainingPitch, 0f, 0f);
        }

        /// <summary>Camera-relative forward used by interaction raycasts and door peeking.</summary>
        public Ray GetViewRay(Vector3 originOffset = default) =>
            new Ray(cameraTransform.position + cameraTransform.rotation * originOffset, cameraTransform.forward);
    }
}
