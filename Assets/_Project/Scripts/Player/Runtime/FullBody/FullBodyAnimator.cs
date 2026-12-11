// Chhalawa.Player — body animation bridge: locomotion blend, hand IK targets, foot IK, contextual poses.
// Animation Rigging components are created/configured in code so the rig works even before the authored
// Art/Characters/Aarav rig arrives, and are removed from the build path when the package is absent.
using Chhalawa.Player.Input;
using Chhalawa.Player.Movement;
using Chhalawa.Core.Gameplay;
using UnityEngine;

#if CBL_ANIMATION_RIGGING
using UnityEngine.Animations.Rigging;
#endif

namespace Chhalawa.Player.FullBody
{
    /// <summary>
    /// Owns the Animator parameters and the Animation Rigging constraints for hands and feet.
    /// Interaction poses are authored as additive states; this class only picks the state and the IK target.
    /// </summary>
    public sealed class FullBodyAnimator : MonoBehaviour
    {
        static readonly int SpeedId = Animator.StringToHash("Speed");
        static readonly int GaitId = Animator.StringToHash("Gait");
        static readonly int GroundedId = Animator.StringToHash("Grounded");
        static readonly int LeanId = Animator.StringToHash("Lean");
        static readonly int CrouchId = Animator.StringToHash("Crouch");
        static readonly int HoldingFlashlightId = Animator.StringToHash("HoldingFlashlight");
        static readonly int InteractLayer = 1;

        [Header("References")]
        [SerializeField] Animator targetAnimator;
        [SerializeField] Transform leftFootTarget;
        [SerializeField] Transform rightFootTarget;
        [SerializeField] Transform leftHandTarget;
        [SerializeField] Transform rightHandTarget;

        [Header("Foot IK")]
        [SerializeField] LayerMask groundMask = ~0;
        [SerializeField] float footRaycastHeight = 0.6f;
        [SerializeField] float footRaycastDistance = 1.2f;
        [SerializeField] float footOffset = 0.08f;
        [SerializeField] float footIkWeightSpeed = 6f;

        [Header("Hand IK")]
        [SerializeField] float handIkBlendSpeed = 7f;
        [SerializeField] Vector3 flashlightHandLocalOffset = new Vector3(0.06f, -0.04f, 0.12f);

        Vector3 _leftFootDefault;
        Vector3 _rightFootDefault;
        float _footIkWeight;
        float _handIkWeight;
        bool _holdingFlashlight;
        Transform _handAnchor;
        float _speed;
        Gait _gait;

        public float EstimatedSpeed { get; private set; }
        public bool HandIkActive => _handIkWeight > 0.01f;

#if CBL_ANIMATION_RIGGING
        TwoBoneIKConstraint _leftHandIk;
        TwoBoneIKConstraint _rightHandIk;
#endif

        void Awake()
        {
            if (targetAnimator == null) targetAnimator = GetComponent<Animator>();
            if (leftFootTarget != null) _leftFootDefault = leftFootTarget.localPosition;
            if (rightFootTarget != null) _rightFootDefault = rightFootTarget.localPosition;

            BuildRiggingConstraints();
        }

        void BuildRiggingConstraints()
        {
#if CBL_ANIMATION_RIGGING
            if (leftHandTarget == null || rightHandTarget == null) return;
            if (targetAnimator == null || !targetAnimator.isHuman) return;

            var leftHandBone = targetAnimator.GetBoneTransform(HumanBodyBones.LeftHand);
            var rightHandBone = targetAnimator.GetBoneTransform(HumanBodyBones.RightHand);
            var leftLowerArm = targetAnimator.GetBoneTransform(HumanBodyBones.LeftLowerArm);
            var rightLowerArm = targetAnimator.GetBoneTransform(HumanBodyBones.RightLowerArm);
            if (leftHandBone == null || rightHandBone == null) return;

            var rigRoot = new GameObject("HandIK_Rig").transform;
            rigRoot.SetParent(transform, false);
            var rig = rigRoot.gameObject.AddComponent<Rig>();
            rig.weight = 0f;

            _leftHandIk = CreateTwoBone(rig, leftLowerArm, leftHandBone, leftHandTarget);
            _rightHandIk = CreateTwoBone(rig, rightLowerArm, rightHandBone, rightHandTarget);

            _handAnchor = rigRoot;
#else
            // Package absent: hand targets still exist for authored additive poses; IK simply stays off.
            _handAnchor = leftHandTarget;
#endif
        }

#if CBL_ANIMATION_RIGGING
        static TwoBoneIKConstraint CreateTwoBone(Rig rig, Transform root, Transform tip, Transform target)
        {
            if (root == null || tip == null || target == null) return null;

            var host = new GameObject($"IK_{tip.name}").transform;
            host.SetParent(rig.transform, false);
            var constraint = host.gameObject.AddComponent<TwoBoneIKConstraint>();

            var data = constraint.data;
            data.root = root;
            data.mid = tip.parent;
            data.tip = tip;
            data.target = target;
            data.hint = null;
            constraint.data = data;
            constraint.weight = 0f;
            return constraint;
        }
#endif

        /// <summary>Feeds locomotion blending from the controller.</summary>
        public void SetLocomotion(float horizontalSpeed, Gait gait, bool grounded)
        {
            _speed = horizontalSpeed;
            _gait = gait;
            EstimatedSpeed = horizontalSpeed;

            if (targetAnimator == null) return;
            targetAnimator.SetFloat(SpeedId, Mathf.Clamp01(horizontalSpeed / 3.6f));
            targetAnimator.SetInteger(GaitId, (int)gait);
            targetAnimator.SetBool(GroundedId, grounded);
            targetAnimator.SetBool(CrouchId, gait is Gait.Crouch or Gait.Prone);
        }

        /// <summary>Feeds stance, lean and grounding for the spine/lean layer.</summary>
        public void SetStance(Gait gait, float leanAxis, bool grounded, float speed)
        {
            if (targetAnimator == null) return;
            targetAnimator.SetFloat(LeanId, leanAxis, 0.12f, Time.deltaTime);
            targetAnimator.SetBool(GroundedId, grounded);
            _groundedForIk = grounded;
            targetAnimator.SetFloat(SpeedId, Mathf.Clamp01(speed / 3.6f));
        }

        public void SetHoldingFlashlight(bool holding)
        {
            _holdingFlashlight = holding;
            if (targetAnimator != null) targetAnimator.SetBool(HoldingFlashlightId, holding);
        }

        /// <summary>When true, the right hand IK target snaps to the flashlight grip offset.</summary>
        public void SetInteractionTarget(Transform anchor)
        {
            _handAnchor = anchor;
        }

        void LateUpdate()
        {
            UpdateFootIk();
            UpdateHandIk();
        }

        void UpdateFootIk()
        {
            var targetWeight = _groundedForIk ? 1f : 0f;
            _footIkWeight = Mathf.MoveTowards(_footIkWeight, targetWeight, footIkWeightSpeed * Time.deltaTime);

            if (leftFootTarget != null) leftFootTarget.localPosition = SolveFoot(leftFootTarget, _leftFootDefault);
            if (rightFootTarget != null) rightFootTarget.localPosition = SolveFoot(rightFootTarget, _rightFootDefault);

            // Hand IK fades in only when the hands have something authored to hold.
            var handTarget = _holdingFlashlight ? 1f : 0f;
            SetHandWeight(Mathf.MoveTowards(_handIkWeight, handTarget, handIkBlendSpeed * Time.deltaTime));
        }

        bool _groundedForIk = true;

        /// <summary>Grounding is mirrored here because LateUpdate ordering across components is not guaranteed.</summary>
        public void SetGroundedForIk(bool grounded) => _groundedForIk = grounded;

        Vector3 SolveFoot(Transform foot, Vector3 fallback)
        {
            var origin = foot.position + Vector3.up * footRaycastHeight;
            if (!Physics.Raycast(origin, Vector3.down, out var hit, footRaycastDistance, groundMask, QueryTriggerInteraction.Ignore))
                return Vector3.Lerp(foot.localPosition, fallback, Mathf.Max(0.01f, footIkWeightSpeed * _footIkWeight) * Time.deltaTime);

            var desiredWorld = hit.point + Vector3.up * footOffset;
            var local = foot.parent != null ? foot.parent.InverseTransformPoint(desiredWorld) : desiredWorld;
            return Vector3.Lerp(foot.localPosition, local, footIkWeightSpeed * _footIkWeight * Time.deltaTime);
        }

        void UpdateHandIk()
        {
            if (rightHandTarget == null) return;

            var target = _holdingFlashlight
                ? (rightHandTarget.parent != null
                    ? rightHandTarget.parent.TransformPoint(flashlightHandLocalOffset)
                    : rightHandTarget.position + flashlightHandLocalOffset)
                : rightHandTarget.position;

            rightHandTarget.position = Vector3.Lerp(rightHandTarget.position, target, handIkBlendSpeed * Time.deltaTime);
        }

        void SetHandWeight(float weight)
        {
            _handIkWeight = Mathf.Clamp01(weight);
#if CBL_ANIMATION_RIGGING
            if (_leftHandIk != null) _leftHandIk.weight = _handIkWeight;
            if (_rightHandIk != null) _rightHandIk.weight = _handIkWeight;
#endif
        }

        /// <summary>Plays a one-shot authored interaction pose on the upper-body layer (door, drawer, stove).</summary>
        public void PlayInteractionPose(string stateName, float normalizedTime = 0f)
        {
            if (targetAnimator == null || string.IsNullOrEmpty(stateName)) return;
            targetAnimator.CrossFadeInFixedTime(stateName, 0.18f, InteractLayer, normalizedTime);
        }
    }
}
