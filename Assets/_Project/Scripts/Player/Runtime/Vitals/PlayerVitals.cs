// Chhalawa.Player — stamina, body warmth/cold exposure, flashlight battery, shiver and breath.
using System;
using Chhalawa.Core.Events;
using UnityEngine;
using Chhalawa.Core;

namespace Chhalawa.Player.Vitals
{
    /// <summary>
    /// Survival variables from GDD §8. Cold exposure is driven by weather, shelter, clothing and heat
    /// sources; the resulting hand tremor is capped so interaction timing stays fair.
    /// </summary>
    public sealed class PlayerVitals : MonoBehaviour
    {
        [Header("Warmth")]
        [SerializeField, Range(0f, 1f)] float warmth = 1f;
        [SerializeField] float coldExposurePerSecondOutdoors = 0.0075f;
        [SerializeField] float windAmplifiesCold = 1.6f;
        [SerializeField] float warmingPerSecondNearFire = 0.085f;
        [SerializeField] float shelterInsulation = 0.45f;

        [Header("Stamina")]
        [SerializeField] float staminaRecoveryDelay = 1.4f;

        [Header("Flashlight")]
        [SerializeField, Range(0f, 1f)] float battery = 1f;
        [SerializeField] float batteryDrainPerSecond = 0.0018f;
        [SerializeField] bool flashlightOn;

        [Header("Shiver")]
        [SerializeField] float shiverThreshold = 0.45f;
        [SerializeField] float maxHandTremor01 = 0.6f;
        [SerializeField] float maxInteractionSlowdown = 0.25f;

        float _lastStaminaSpend;
        float _publishAccumulator;
        float _breathPhase;
        float _shiverPhase;
        bool _sheltered;
        float _windIntensity;
        float _nearestFireWarmth;

        public float Warmth01 => warmth;
        public float Stamina01 { get; private set; } = 1f;
        public float Battery01 => battery;
        public bool FlashlightOn => flashlightOn;

        /// <summary>0 = steady hands, 1 = maximum tremor. Used by interaction hold timers and view sway.</summary>
        public float HandTremor01 { get; private set; }

        /// <summary>Multiplier applied to interaction hold durations (1.0 = normal).</summary>
        public float InteractionSpeedScale => 1f - maxInteractionSlowdown * HandTremor01;

        public float BreathRateHz { get; private set; } = 0.28f;
        public bool IsFreezing => warmth < 0.2f;
        public float ShiverAmount => Mathf.Clamp01((shiverThreshold - warmth) / Mathf.Max(0.01f, shiverThreshold));

        /// <summary>Camera-space shiver offset, applied by the view rig so it never fights mouse look.</summary>
        public Vector3 ShiverOffset { get; private set; }

        public event Action<float> WarmthChanged;
        public event Action<bool> FlashlightToggled;
        public event Action BatteryDepleted;

        public void SetEnvironment(bool sheltered, float windIntensity01, float nearestFireWarmth01)
        {
            _sheltered = sheltered;
            _windIntensity = Mathf.Clamp01(windIntensity01);
            _nearestFireWarmth = Mathf.Clamp01(nearestFireWarmth01);
        }

        public void SpendStamina(float amount)
        {
            if (amount <= 0f) return;
            Stamina01 = Mathf.Max(0f, Stamina01 - amount);
            _lastStaminaSpend = Time.time;
        }

        public void SetStamina(float value01)
        {
            Stamina01 = Mathf.Clamp01(value01);
        }

        public void TriggerFlashlight()
        {
            if (!flashlightOn && battery <= 0.001f)
            {
                BatteryDepleted?.Invoke();
                return;
            }

            flashlightOn = !flashlightOn;
            FlashlightToggled?.Invoke(flashlightOn);
        }

        public void SetFlashlight(bool on)
        {
            if (flashlightOn == on) return;
            if (on && battery <= 0.001f) return;
            flashlightOn = on;
            FlashlightToggled?.Invoke(flashlightOn);
        }

        public void AddWarmth(float amount01)
        {
            warmth = Mathf.Clamp01(warmth + amount01);
            WarmthChanged?.Invoke(warmth);
        }

        public void RestoreBattery(float amount01)
        {
            battery = Mathf.Clamp01(battery + amount01);
        }

        void Update()
        {
            var delta = Time.deltaTime;

            UpdateWarmth(delta);
            UpdateStamina(delta);
            UpdateBattery(delta);
            UpdateShiver(delta, out var tremor);
            HandTremor01 = tremor;
            UpdateBreath(delta);
            PublishVitals(delta);
        }

        void UpdateWarmth(float delta)
        {
            if (_nearestFireWarmth > 0.01f)
            {
                warmth = Mathf.Min(1f, warmth + warmingPerSecondNearFire * _nearestFireWarmth * delta);
            }
            else
            {
                var exposure = coldExposurePerSecondOutdoors;
                exposure *= Mathf.Lerp(1f, windAmplifiesCold, _windIntensity);
                if (_sheltered) exposure *= 1f - shelterInsulation;
                warmth = Mathf.Max(0f, warmth - exposure * delta);
            }

            WarmthChanged?.Invoke(warmth);
        }

        void UpdateStamina(float delta)
        {
            if (Time.time - _lastStaminaSpend < staminaRecoveryDelay) return;
            Stamina01 = Mathf.Min(1f, Stamina01 + 0.11f * delta);
        }

        void UpdateBattery(float delta)
        {
            if (!flashlightOn) return;
            battery = Mathf.Max(0f, battery - batteryDrainPerSecond * delta);
            if (battery > 0f) return;
            flashlightOn = false;
            FlashlightToggled?.Invoke(false);
            BatteryDepleted?.Invoke();
        }

        void UpdateShiver(float delta, out float tremor)
        {
            var shiver = ShiverAmount;
            _shiverPhase += delta * Mathf.Lerp(2.4f, 7.5f, shiver);
            var amplitude = 0.0016f * shiver;
            ShiverOffset = new Vector3(
                Mathf.Sin(_shiverPhase * 1.7f) * amplitude,
                Mathf.Sin(_shiverPhase * 2.3f) * amplitude * 1.4f,
                0f);

            // Tremor blends cold hands with the flashlight running low so both read as "cold".
            var lowBattery = flashlightOn ? Mathf.Clamp01((0.2f - battery) / 0.2f) * 0.25f : 0f;
            tremor = Mathf.Clamp01(shiver * maxHandTremor01 + lowBattery);
        }

        void UpdateBreath(float delta)
        {
            var baseRate = Mathf.Lerp(0.24f, 0.62f, 1f - Stamina01);
            BreathRateHz = baseRate * Mathf.Lerp(1f, 1.5f, ShiverAmount);
            _breathPhase += delta * BreathRateHz;
            if (_breathPhase > 1f) _breathPhase -= 1f;
        }

        /// <summary>0..1 within the current breath cycle; drives cold-breath VFX emission.</summary>
        public float BreathCycle01 => _breathPhase;

        void PublishVitals(float delta)
        {
            _publishAccumulator += delta;
            if (_publishAccumulator < 0.1f) return;
            _publishAccumulator = 0f;

            try
            {
                EventBus.Publish(new PlayerVitalsEvent(Stamina01, warmth, battery));
            }
            catch (Exception error)
            {
                GameLog.Exception(LogChannel.Player, error, "Vitals publish");
            }
        }

        public float SaveWarmth() => warmth;
        public void LoadWarmth(float value01) { warmth = Mathf.Clamp01(value01); WarmthChanged?.Invoke(warmth); }
        public void LoadBattery(float value01) { battery = Mathf.Clamp01(value01); }
        public void LoadStamina(float value01) => SetStamina(value01);
    }
}
