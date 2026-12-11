// Chhalawa.Audio — surface-aware footsteps with stride sync for the full-body controller.
using System;
using System.Collections.Generic;
using Chhalawa.Core.Gameplay;
using UnityEngine;

namespace Chhalawa.Audio
{
    [Serializable]
    public sealed class FootstepSet
    {
        public SurfaceKind surface;
        public AudioClip[] clips = Array.Empty<AudioClip>();
        [Range(0.6f, 1.4f)] public float pitchMin = 0.92f;
        [Range(0.6f, 1.4f)] public float pitchMax = 1.08f;
        [Range(0f, 1.5f)] public float volume = 0.75f;
        public float snowCompressionLayers;
    }

    /// <summary>
    /// Publishes footsteps from the controller's distance accumulator, so footfalls land on the
    /// actual animation contact rather than a timer. Surfaces resolve by physics layer + tag.
    /// </summary>
    public sealed class FootstepSystem : MonoBehaviour
    {
        [SerializeField] FootstepSet[] sets = Array.Empty<FootstepSet>();
        [SerializeField] LayerMask surfaceMask = ~0;
        [SerializeField] float strideLengthWalk = 0.78f;
        [SerializeField] float strideLengthSprint = 1.18f;
        [SerializeField] float strideLengthCrouch = 0.52f;
        [SerializeField] float raycastDistance = 1.6f;
        [SerializeField] float defaultVolume = 0.8f;

        readonly Dictionary<SurfaceKind, FootstepSet> _bySurface = new Dictionary<SurfaceKind, FootstepSet>(16);
        readonly RaycastHit[] _hits = new RaycastHit[4];
        AudioService _audio;
        int _nextFoot;
        float _distanceAccumulator;
        float _currentStride = 0.78f;

        public SurfaceKind CurrentSurface { get; private set; } = SurfaceKind.Snow;
        public int FootstepCount { get; private set; }

        public event Action<SurfaceKind, int> FootstepPlayed;

        public void Bind(AudioService audio) => _audio = audio;

        void Awake()
        {
            _bySurface.Clear();
            for (var i = 0; i < sets.Length; i++)
            {
                if (sets[i] == null) continue;
                _bySurface[sets[i].surface] = sets[i];
            }
        }

        void Update()
        {
            DetectSurface();
        }

        void DetectSurface()
        {
            if (!Physics.Raycast(transform.position + Vector3.up * 0.35f, Vector3.down, out var hit, raycastDistance, surfaceMask,
                    QueryTriggerInteraction.Ignore))
                return;
            CurrentSurface = SurfaceFromCollider(hit.collider);
        }

        /// <summary>Reads <c>SurfaceTag</c> components first, then layer fallbacks.</summary>
        public static SurfaceKind SurfaceFromCollider(Collider collider)
        {
            if (collider == null) return SurfaceKind.Snow;
            var tag = collider.GetComponentInParent<SurfaceTag>();
            if (tag != null) return tag.Surface;

            return collider.gameObject.layer switch
            {
                LayerIds.Wood => SurfaceKind.Wood,
                LayerIds.Stone => SurfaceKind.Stone,
                LayerIds.Snow => SurfaceKind.PackedSnow,
                LayerIds.Ice => SurfaceKind.Ice,
                _ => SurfaceKind.Snow
            };
        }

        /// <summary>Called by the player controller each frame with horizontal distance travelled.</summary>
        public void AccumulateMovement(float horizontalDistance, Gait gait)
        {
            if (horizontalDistance <= 0f) return;

            _currentStride = gait switch
            {
                Gait.Sprint => strideLengthSprint,
                Gait.Crouch => strideLengthCrouch,
                Gait.Prone => strideLengthCrouch * 1.4f,
                _ => strideLengthWalk
            };

            _distanceAccumulator += horizontalDistance;
            if (_distanceAccumulator < _currentStride) return;

            _distanceAccumulator -= _currentStride;
            PlayFootstep(gait);
        }

        /// <summary>Forces a footstep now (landing from a jump, or the first step after a stop).</summary>
        public void ForceFootstep(Gait gait = Gait.Walk, float volumeScale = 1f)
        {
            _distanceAccumulator = 0f;
            PlayFootstep(gait, volumeScale);
        }

        void PlayFootstep(Gait gait, float volumeScale = 1f)
        {
            if (!_bySurface.TryGetValue(CurrentSurface, out var set) || set.clips.Length == 0) return;

            _nextFoot = (_nextFoot + 1) % Mathf.Max(1, set.clips.Length);
            var clip = set.clips[_nextFoot];
            if (clip == null) return;

            var gaitScale = gait switch
            {
                Gait.Sprint => 1.15f,
                Gait.Crouch => 0.45f,
                Gait.Prone => 0.3f,
                _ => 1f
            };

            var source = _audio?.PlayOneShot(clip, transform.position, AudioBus.Sfx,
                set.volume * gaitScale * volumeScale * defaultVolume,
                0f,
                1.2f,
                18f);
            if (source != null) source.pitch = UnityEngine.Random.Range(set.pitchMin, set.pitchMax);

            FootstepCount++;
            FootstepPlayed?.Invoke(CurrentSurface, _nextFoot);
        }
    }

    /// <summary>Marks a collider's surface identity for footsteps, snow deformation and reverb choice.</summary>
    public sealed class SurfaceTag : MonoBehaviour
    {
        [SerializeField] SurfaceKind surface = SurfaceKind.Snow;
        public SurfaceKind Surface => surface;

        public void SetSurface(SurfaceKind kind) => surface = kind;
    }

    /// <summary>Central layer indices. Must stay in sync with ProjectSettings/TagManager.asset.</summary>
    public static class LayerIds
    {
        public const int Default = 0;
        public const int TransparentFX = 1;
        public const int IgnoreRaycast = 2;
        public const int Water = 4;
        public const int UI = 5;
        public const int Player = 8;
        public const int Interactable = 9;
        public const int Snow = 10;
        public const int Wood = 11;
        public const int Stone = 12;
        public const int Ice = 13;
        public const int StalkerEntity = 14;
        public const int HidingSpot = 15;
        public const int Occluder = 16;
        public const int DeferredProp = 17;
        public const int Terrain = 18;
    }
}
