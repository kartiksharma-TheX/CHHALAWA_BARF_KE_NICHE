// Chhalawa.Audio — a trigger volume that crossfades the ambience reverb preset.
using UnityEngine;

namespace Chhalawa.Audio
{
    /// <summary>Trigger volume that switches ambience filtering and the mixer reverb snapshot.</summary>
    [RequireComponent(typeof(Collider))]
    public sealed class ReverbZoneTrigger : MonoBehaviour
    {
        [SerializeField] ReverbZone zone = ReverbZone.MansionRoom;
        [SerializeField] AudioReverbPreset indoorPreset = AudioReverbPreset.Room;
        [SerializeField] AmbienceDirector director;
        [SerializeField] AudioReverbZone reverbZone;

        int _occupants;

        void Reset()
        {
            var collider = GetComponent<Collider>();
            collider.isTrigger = true;
            if (director == null) director = FindObjectOfType<AmbienceDirector>();
        }

        void OnTriggerEnter(Collider other)
        {
            if (!IsPlayer(other)) return;
            _occupants++;
            ApplyEntered();
        }

        void OnTriggerExit(Collider other)
        {
            if (!IsPlayer(other)) return;
            _occupants = Mathf.Max(0, _occupants - 1);
            if (_occupants == 0) ApplyExited();
        }

        static bool IsPlayer(Collider other) => other.CompareTag("Player");

        void ApplyEntered()
        {
            // The forest zone is outdoors; every other reverb zone is an enclosed space.
            if (director != null) director.SetIndoors(zone != ReverbZone.OpenAirForest);
            if (reverbZone != null) reverbZone.enabled = true;
        }

        void ApplyExited()
        {
            if (director != null) director.SetIndoors(false);
            if (reverbZone != null) reverbZone.enabled = false;
        }
    }}
