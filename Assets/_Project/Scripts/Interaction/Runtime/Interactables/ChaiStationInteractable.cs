// Chhalawa.Interaction — the dhaba chai station: hold-to-pour, warmth and a rescued ritual.
using System;
using Chhalawa.Core;
using UnityEngine;

namespace Chhalawa.Interaction.Interactables
{
    /// <summary>
    /// Chai station (GDD §7). The GDD's one peaceful beat in chapter one: hold the interact button to
    /// pour, and the cup slowly restores warmth while the blizzard outside does not. The hold is the
    /// interaction — letting go mid-pour loses the cup and only half the warmth, so the player has to
    /// commit for <see cref="holdSeconds"/>.
    /// </summary>
    public sealed class ChaiStationInteractable : MonoBehaviour, IInteractable, ISaveableInteractable
    {
        public const string PourPrompt = "prompt.chai.pour";
        public const string PouredPrompt = "prompt.chai.poured";
        public const string InterruptedKey = "prompt.chai.spilled";

        [Header("Identity")]
        [SerializeField] string interactionId = "station.dhaba.chai";

        [Header("Pour")]
        [Tooltip("Seconds the button must be held. Matches the layout's holdSeconds.")]
        [SerializeField] float holdSeconds = 1.4f;

        [Tooltip("Warmth granted by a completed cup (0..1 of the layer).")]
        [SerializeField, Range(0f, 1f)] float warmthPerCup = 0.34f;

        [Tooltip("Fraction of the warmth granted when the pour is interrupted.")]
        [SerializeField, Range(0f, 1f)] float interruptedFraction = 0.45f;

        [Tooltip("Cups the kettle holds before it must be refilled at the bukhari.")]
        [SerializeField, Min(1)] int cupsPerKettle = 3;

        [Tooltip("Progression flag set on the first completed cup.")]
        [SerializeField] string firstCupFlag = "flag.ch01.chai_shared";

        [Header("Visuals")]
        [SerializeField] Transform streamVfx;
        [SerializeField] ParticleSystem steam;
        [Tooltip("Steam rises after a pour and fades over this many seconds.")]
        [SerializeField] float steamSeconds = 6f;

        [Header("Audio")]
        [SerializeField] AudioClip pourLoop;
        [SerializeField] AudioClip cupSet;
        [SerializeField] AudioClip emptyKettle;

        int _cupsLeft;
        float _holdProgress;
        float _steamTimer;
        Vector3 _streamBaseScale = Vector3.one;
        bool _hasPouredOnce;
        bool _holding;
        AudioSource _source;

        public string InteractionId => interactionId;
        public InteractionState State => _cupsLeft > 0 ? InteractionState.Available : InteractionState.Locked;
        public float HoldSeconds => holdSeconds;
        public float HoldProgress01 => _holdProgress;
        public int CupsLeft => _cupsLeft;
        public bool KettleEmpty => _cupsLeft <= 0;

        /// <summary>Raised with the warmth fraction granted (completed or interrupted).</summary>
        public event Action<float> WarmthGranted;

        void Awake()
        {
            _cupsLeft = Mathf.Max(1, cupsPerKettle);
            _source = GetComponent<AudioSource>();
            if (streamVfx != null) _streamBaseScale = streamVfx.localScale;
            SetVisuals(false, 0f);
        }

        public InteractionPrompt GetPrompt(InteractionContext context)
        {
            if (_cupsLeft <= 0)
                return new InteractionPrompt(PourPrompt, interactionId, 0f, false, "prompt.chai.kettle_empty");
            return new InteractionPrompt(PourPrompt, interactionId, holdSeconds, true, null);
        }

        public InteractionResult BeginInteract(InteractionContext context)
        {
            if (_cupsLeft <= 0) return InteractionResult.Failed("prompt.chai.kettle_empty");

            _holding = true;
            _holdProgress = 0f;
            SetVisuals(true, 0f);
            if (_source != null && pourLoop != null)
            {
                _source.clip = pourLoop;
                _source.loop = true;
                _source.Play();
            }
            return InteractionResult.Ok(PourPrompt);
        }

        public void TickInteract(InteractionContext context, float deltaTime, float progress01)
        {
            if (!_holding) return;

            _holdProgress = Mathf.Clamp01(progress01);
            SetVisuals(true, _holdProgress);

            if (_holdProgress < 0.999f) return;

            _holding = false;
            CompletePour(full: true);
        }

        public void CancelInteract(InteractionContext context)
        {
            if (!_holding) return;
            _holding = false;
            if (_holdProgress < 0.15f)
            {
                SetVisuals(false, 0f);
                StopPourLoop();
                _holdProgress = 0f;
                return;
            }

            CompletePour(full: false);
        }

        void CompletePour(bool full)
        {
            StopPourLoop();
            SetVisuals(false, full ? 1f : 0.4f);

            if (full)
            {
                _cupsLeft--;
                _steamTimer = steamSeconds;
                if (steam != null) steam.Play();
                if (_source != null && cupSet != null) _source.PlayOneShot(cupSet);
                if (!_hasPouredOnce)
                {
                    _hasPouredOnce = true;
                    SetFlag(firstCupFlag);
                }
            }

            if (full && _cupsLeft == 0 && _source != null && emptyKettle != null)
                _source.PlayOneShot(emptyKettle);

            var warmth = full ? warmthPerCup : warmthPerCup * interruptedFraction;
            WarmthGranted?.Invoke(warmth);
            _holdProgress = 0f;
        }

        void Update()
        {
            if (_steamTimer <= 0f) return;
            _steamTimer -= Time.deltaTime;
            if (_steamTimer <= 0f && steam != null) steam.Stop(true, ParticleSystemStopBehavior.StopEmitting);
        }

        void SetVisuals(bool pouring, float progress01)
        {
            if (streamVfx == null) return;
            // The stream grows out of the spout as the pour progresses; the authored scale is the
            // "full stream" reference, so nothing has to be re-tuned per station.
            var visible = pouring && progress01 > 0.02f;
            streamVfx.gameObject.SetActive(visible);
            if (!visible) return;
            streamVfx.localScale = _streamBaseScale * Mathf.Lerp(0.25f, 1f, Mathf.Clamp01(progress01));
        }

        void StopPourLoop()
        {
            if (_source == null) return;
            _source.loop = false;
            if (_source.isPlaying) _source.Stop();
            _source.clip = null;
        }

        static void SetFlag(string flag)
        {
            if (string.IsNullOrEmpty(flag)) return;
            if (GameServices.Instance.TryGet<Chhalawa.Core.Progression.IProgressionState>(out var progression))
                progression.SetFlag(flag);
        }

        public string SaveKey => $"chai.{interactionId}";
        public string CaptureState() => $"{_cupsLeft}|{(_hasPouredOnce ? 1 : 0)}";

        public void RestoreState(string state)
        {
            if (string.IsNullOrEmpty(state)) return;
            var parts = state.Split('|');
            if (parts.Length >= 1 && int.TryParse(parts[0], out var cups)) _cupsLeft = Mathf.Max(0, cups);
            if (parts.Length >= 2) _hasPouredOnce = parts[1] == "1";
        }

        public void SetInteractionId(string id) => interactionId = id;
    }
}
