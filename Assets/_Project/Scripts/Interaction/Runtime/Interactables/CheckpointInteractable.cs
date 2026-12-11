// Chhalawa.Interaction — physical checkpoint: Bukhari (dhaba) and Mandir Diya (temple).
using System;
using Chhalawa.Core;
using Chhalawa.Save;
using UnityEngine;

namespace Chhalawa.Interaction.Interactables
{
    public enum CheckpointKind
    {
        Bukhari = 0,
        MandirDiya = 1,
        RadioBench = 2
    }

    /// <summary>
    /// Save checkpoint with a short authored animation. Writes slot 0 through <see cref="SaveService"/>
    /// and publishes <see cref="CheckpointReachedEvent"/> so the HUD can show the journal summary.
    /// The animation is a simple authored pose blend plus the flame/diya light bloom.
    /// </summary>
    public sealed class CheckpointInteractable : MonoBehaviour, IInteractable
    {
        public const string UsePrompt = "prompt.checkpoint.use";
        public const string WarmPrompt = "prompt.checkpoint.warm";

        [Header("Identity")]
        [SerializeField] string checkpointId = "cp.dhaba.bukhari";
        [SerializeField] string displayNameKey = "checkpoint.dhaba.bukhari";
        [SerializeField] string zoneId = "z2_dhaba";
        [SerializeField] CheckpointKind kind = CheckpointKind.Bukhari;

        [Header("Effect")]
        [SerializeField, Range(0f, 1f)] float warmthRestore = 0.6f;
        [SerializeField] float animationSeconds = 1.35f;

        [Header("Visuals")]
        [SerializeField] ParticleSystem flame;
        [SerializeField] Light glowLight;

        float _animationTimer;
        bool _animating;
        float _baseGlowIntensity = 1f;

        public string InteractionId => checkpointId;
        public InteractionState State => InteractionState.Available;
        public float WarmthRestore => warmthRestore;
        public bool IsAnimating => _animating;

        public event Action<string> CheckpointUsed;

        void Awake()
        {
            if (glowLight != null) _baseGlowIntensity = glowLight.intensity;
        }

        public InteractionPrompt GetPrompt(InteractionContext context)
        {
            var verb = kind == CheckpointKind.Bukhari ? WarmPrompt : UsePrompt;
            return new InteractionPrompt(verb, displayNameKey, 0.6f, true, null);
        }

        public InteractionResult BeginInteract(InteractionContext context)
        {
            _animating = true;
            _animationTimer = 0f;
            if (flame != null) flame.Emit(24);

            var saved = TrySaveCheckpoint();
            CheckpointUsed?.Invoke(checkpointId);

            return saved
                ? InteractionResult.Ok(UsePrompt)
                : InteractionResult.Failed("prompt.checkpoint.save_failed");
        }

        /// <summary>Writes the checkpoint through the registered save service. Returns false when unavailable.</summary>
        bool TrySaveCheckpoint()
        {
            try
            {
                if (!GameServices.Instance.TryGet<SaveService>(out var saves))
                {
                    GameLog.Warn(GameLog.Channel.Save, $"Checkpoint '{checkpointId}' used without a registered SaveService.");
                    return false;
                }

                if (!GameServices.Instance.TryGet<ProgressionSnapshotter>(out var snapshotter))
                {
                    GameLog.Warn(GameLog.Channel.Save, "No ProgressionSnapshotter registered; writing an empty checkpoint.");
                    return false;
                }

                var data = snapshotter.Capture();
                var result = saves.WriteCheckpoint(data, checkpointId, displayNameKey, zoneId);
                return result.Success;
            }
            catch (Exception error)
            {
                GameLog.Exception(LogChannel.Save, error, "Checkpoint save");
                return false;
            }
        }

        public void TickInteract(InteractionContext context, float deltaTime, float progress01) { }
        public void CancelInteract(InteractionContext context) { }

        void Update()
        {
            if (glowLight != null)
            {
                var flicker = 0.92f + Mathf.PerlinNoise(Time.time * 3.1f, 0.37f) * 0.16f;
                var boost = _animating ? 1.6f : 1f;
                glowLight.intensity = _baseGlowIntensity * flicker * boost;
            }

            if (!_animating) return;
            _animationTimer += Time.deltaTime;
            if (_animationTimer < animationSeconds) return;
            _animating = false;
        }
    }
}
