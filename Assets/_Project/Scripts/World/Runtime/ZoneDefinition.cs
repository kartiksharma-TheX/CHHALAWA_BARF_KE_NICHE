// Chhalawa.World — authored zone definition consumed by streaming, saves and validation.
using System;
using System.Collections.Generic;
using UnityEngine;

namespace Chhalawa.World
{
    public enum ZoneId
    {
        HighwayBusStop = 0,
        Dhaba = 1,
        DeodarForest = 2,
        FrozenNala = 3,
        KathKuniMansion = 4,
        OrchardTempleTrail = 5,
        Bootstrap = 6,
        MainMenu = 7,
        VisualTarget = 8
    }

    /// <summary>
    /// One streaming zone. Scenes referenced here are added to the Addressables Chapter01/Shared groups
    /// by the editor pipeline; the validator asserts every zone has a real scene and a nav surface.
    /// </summary>
    [CreateAssetMenu(menuName = "Chhalawa/World/Zone Definition", fileName = "Zone_")]
    public sealed class ZoneDefinition : ScriptableObject
    {
        [Header("Identity")]
        [SerializeField] ZoneId zoneId = ZoneId.HighwayBusStop;
        [SerializeField] string chapterId = "ch01";
        [SerializeField] string displayNameKey = "zone.highway";
        [SerializeField] string sceneName = "Ch01_Highway";

        [Header("Streaming")]
        [SerializeField] bool streamedAdditively = true;
        [SerializeField] string[] neighbourZoneSceneNames = Array.Empty<string>();
        [SerializeField] float loadRadiusMeters = 90f;
        [SerializeField] float unloadRadiusMeters = 120f;
        [SerializeField] Vector3 streamingAnchor;

        [Header("Content")]
        [SerializeField] bool hasNavSurface = true;
        [SerializeField] bool hasAudioIdentity = true;
        [SerializeField] string ambienceProfileId = "amb_highway_wind";
        [SerializeField] string[] requiredGameplayPurpose = Array.Empty<string>();

        [Header("Safety")]
        [SerializeField] Vector3 playerSpawnPoint;
        [SerializeField] float playerSpawnYaw = 180f;
        [SerializeField] string checkpointOnEnterId = string.Empty;

        public ZoneId Id => zoneId;
        public string ChapterId => chapterId;
        public string DisplayNameKey => displayNameKey;
        public string SceneName => sceneName;
        public bool StreamedAdditively => streamedAdditively;
        public IReadOnlyList<string> NeighbourZoneSceneNames => neighbourZoneSceneNames;
        public float LoadRadiusMeters => loadRadiusMeters;
        public float UnloadRadiusMeters => unloadRadiusMeters;
        public Vector3 StreamingAnchor => streamingAnchor;
        public bool HasNavSurface => hasNavSurface;
        public bool HasAudioIdentity => hasAudioIdentity;
        public string AmbienceProfileId => ambienceProfileId;
        public IReadOnlyList<string> RequiredGameplayPurpose => requiredGameplayPurpose;
        public Vector3 PlayerSpawnPoint => playerSpawnPoint;
        public float PlayerSpawnYaw => playerSpawnYaw;
        public string CheckpointOnEnterId => checkpointOnEnterId;

        public string ZoneKey => zoneId.ToString();

        public void ConfigureForTests(ZoneId id, string scene, string chapter, bool nav, bool audio, Vector3 spawn)
        {
            zoneId = id;
            sceneName = scene;
            chapterId = chapter;
            hasNavSurface = nav;
            hasAudioIdentity = audio;
            playerSpawnPoint = spawn;
        }
    }

    /// <summary>Runtime zone identity on a scene root, used by triggers and the streaming director.</summary>
    public sealed class ZoneRuntime : MonoBehaviour
    {
        [SerializeField] ZoneDefinition definition;
        [SerializeField] ZoneId fallbackId = ZoneId.HighwayBusStop;

        public ZoneDefinition Definition => definition;
        public string ZoneId => definition != null ? definition.ZoneKey : fallbackId.ToString();
        public string SceneName => definition != null ? definition.SceneName : gameObject.scene.name;

        public void Bind(ZoneDefinition zone) => definition = zone;

        void OnDrawGizmos()
        {
            Gizmos.color = new Color(0.2f, 0.9f, 0.6f, 0.2f);
            var center = definition != null ? definition.StreamingAnchor : transform.position;
            Gizmos.DrawWireSphere(center, 4f);
        }
    }
}
