// Chhalawa.Interaction — the pocket radio handoff: pick up, tune, and it will not switch off.
using System;
using Chhalawa.Audio;
using Chhalawa.Core;
using UnityEngine;

namespace Chhalawa.Interaction.Interactables
{
    /// <summary>
    /// The dhaba radio beat (GDD §7). Bhim Chacha's radio is picked up once, then always carried:
    /// the pickup plays the authored warning broadcast on its own, so the hook line lands before the
    /// player can touch a single tuning dial. Tuning afterwards cycles the three authored bands.
    /// </summary>
    public sealed class RadioPickupInteractable : MonoBehaviour, IInteractable, ISaveableInteractable
    {
        public const string PickupPrompt = "prompt.radio.pickup";
        public const string TunePrompt = "prompt.radio.tune";
        public const string CarriedPrompt = "prompt.radio.carried";

        [Header("Identity")]
        [SerializeField] string interactionId = "radio.pocket.handoff";

        [Header("Broadcast")]
        [Tooltip("Authored broadcast id played automatically the moment the radio is picked up.")]
        [SerializeField] string handoffBroadcastId = "rd_dhaba_warning";

        [Tooltip("Broadcast id played from the first tuning interaction; leave empty to skip.")]
        [SerializeField] string firstTuneBroadcastId = "rd_forest_caller";

        [Tooltip("Progression flag set on pickup. Narrative gates and dialogue conditions read this.")]
        [SerializeField] string pickupFlag = "flag.ch01.radio_carried";

        [Header("References")]
        [Tooltip("Radio on the shelf. Disabled on pickup once the carried radio is bound.")]
        [SerializeField] RadioAudio shelfRadio;
        [Tooltip("Radio parented to the player rig. Enabled on pickup.")]
        [SerializeField] RadioAudio carriedRadio;
        [SerializeField] GameObject visualRoot;

        bool _pickedUp;
        bool _tunedOnce;

        public string InteractionId => interactionId;
        public bool IsCarried => _pickedUp;
        public string HandoffBroadcastId => handoffBroadcastId;
        public string PickupFlag => pickupFlag;

        public InteractionState State => InteractionState.Available;

        /// <summary>Raised once, on pickup, with the broadcast id that must now play.</summary>
        public event Action<string> RadioPickedUp;
        /// <summary>Raised on every tuning step with the band reached.</summary>
        public event Action<RadioBand> RadioTuned;

        public InteractionPrompt GetPrompt(InteractionContext context)
        {
            var verb = _pickedUp ? TunePrompt : PickupPrompt;
            return new InteractionPrompt(verb, interactionId, 0f, true, null);
        }

        public InteractionResult BeginInteract(InteractionContext context)
        {
            if (!_pickedUp)
            {
                _pickedUp = true;
                HandOverVisuals();
                SetFlag(pickupFlag);
                RadioPickedUp?.Invoke(handoffBroadcastId);
                PlayOnCarriedRadio(handoffBroadcastId);
                return InteractionResult.Ok(CarriedPrompt);
            }

            var radio = ActiveRadio();
            if (radio == null)
                return InteractionResult.Failed("prompt.radio.no_signal");

            // First tune after pickup is authored, not random: the caller tells Aarav the time.
            if (!_tunedOnce && !string.IsNullOrEmpty(firstTuneBroadcastId))
            {
                _tunedOnce = true;
                PlayOnCarriedRadio(firstTuneBroadcastId);
                RadioTuned?.Invoke(radio.Band);
                return InteractionResult.Ok(TunePrompt);
            }

            var band = radio.CycleBand();
            RadioTuned?.Invoke(band);
            return InteractionResult.Ok(TunePrompt);
        }

        public void TickInteract(InteractionContext context, float deltaTime, float progress01) { }
        public void CancelInteract(InteractionContext context) { }

        /// <summary>Restores the authored state from a save without replaying the pickup broadcast.</summary>
        public void RestorePickedUp(bool pickedUp)
        {
            _pickedUp = pickedUp;
            if (pickedUp) HandOverVisuals();
        }

        void HandOverVisuals()
        {
            if (shelfRadio != null) shelfRadio.SetPowered(false);
            if (carriedRadio != null)
            {
                carriedRadio.gameObject.SetActive(true);
                carriedRadio.SetPowered(true);
            }
            if (visualRoot != null) visualRoot.SetActive(false);
        }

        void PlayOnCarriedRadio(string broadcastId)
        {
            if (string.IsNullOrEmpty(broadcastId)) return;
            var radio = ActiveRadio();
            if (radio == null)
            {
                GameLog.Warn(GameLog.Channel.Interaction,
                    $"Radio '{interactionId}' has no bound RadioAudio; broadcast '{broadcastId}' will not play.");
                return;
            }

            if (radio.PlayBroadcast(broadcastId))
            {
                if (GameServices.Instance.TryGet<Chhalawa.Core.Progression.IProgressionState>(out var progression))
                    progression.MarkRadioHeard(broadcastId);
                return;
            }

            GameLog.Warn(GameLog.Channel.Interaction,
                $"Radio '{interactionId}' could not resolve broadcast '{broadcastId}'.");
        }

        RadioAudio ActiveRadio()
        {
            if (carriedRadio != null) return carriedRadio;
            return shelfRadio;
        }

        static void SetFlag(string flag)
        {
            if (string.IsNullOrEmpty(flag)) return;
            if (GameServices.Instance.TryGet<Chhalawa.Core.Progression.IProgressionState>(out var progression))
                progression.SetFlag(flag);
        }

        public string SaveKey => $"radio.{interactionId}";
        public string CaptureState() => _pickedUp ? "1" : "0";

        public void RestoreState(string state)
        {
            if (string.IsNullOrEmpty(state)) return;
            RestorePickedUp(state[0] == '1');
        }

        public void SetInteractionId(string id) => interactionId = id;
    }
}
