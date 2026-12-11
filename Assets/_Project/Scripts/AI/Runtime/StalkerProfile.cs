// Chhalawa.AI — ScriptableObject tuning for one entity variant / one authored encounter.
using UnityEngine;

namespace Chhalawa.AI
{
    [CreateAssetMenu(menuName = "Chhalawa/AI/Stalker Profile", fileName = "Stalker_")]
    public sealed class StalkerProfile : ScriptableObject
    {
        [Header("Identity")]
        public string profileId = "stalker.deodar.ch01";
        public string displayNameKey = "entity.chhalawa.name";
        public string chapterId = "ch01";

        [Header("Encounter")]
        [Tooltip("Distance at which the authored encounter can begin.")]
        public float encounterTriggerDistance = 9f;
        [Tooltip("How close the entity stands during the confrontation beat.")]
        public float confrontDistance = 3.4f;
        public float encounterHoldSeconds = 4.2f;
        public float stalkGiveUpSeconds = 7f;

        [Header("Tension")]
        [Range(0f, 1f)] public float baseStress = 0.35f;
        [Range(0f, 1f)] public float proximityStress = 0.55f;
        public float stressRampSeconds = 12f;
        public float stressDecayPerSecond = 0.05f;

        [Header("Presentation")]
        public float breathVolume = 0.55f;
        public float footfallVolume = 0.4f;
        public float radioDistortionRadius = 24f;

        [Header("Fairness")]
        [Tooltip("Never spawn closer than this to the player's view.")]
        public float minimumSpawnDistance = 18f;
        public float spawnBehindPlayerAngle = 55f;
        public bool allowIndoorChase = false;

        /// <summary>Clamps authored values to sane ranges so a bad asset can't make the entity unfair.</summary>
        public void OnValidate()
        {
            encounterTriggerDistance = Mathf.Clamp(encounterTriggerDistance, 3f, 40f);
            confrontDistance = Mathf.Clamp(confrontDistance, 1.5f, encounterTriggerDistance);
            encounterHoldSeconds = Mathf.Clamp(encounterHoldSeconds, 0.5f, 20f);
            stalkGiveUpSeconds = Mathf.Clamp(stalkGiveUpSeconds, 2f, 60f);
            minimumSpawnDistance = Mathf.Clamp(minimumSpawnDistance, 8f, 80f);
            spawnBehindPlayerAngle = Mathf.Clamp(spawnBehindPlayerAngle, 10f, 180f);
            stressDecayPerSecond = Mathf.Clamp(stressDecayPerSecond, 0.001f, 0.5f);
        }
    }
}
