// Chhalawa.World — runtime zone identity on a scene root, used by triggers and streaming.
using UnityEngine;

namespace Chhalawa.World
{
    /// <summary>Runtime zone identity on a scene root, used by triggers and the streaming director.</summary>
    public sealed class ZoneRuntime : MonoBehaviour
    {
        [SerializeField] ZoneDefinition definition;
        [SerializeField] global::Chhalawa.World.ZoneId fallbackId = global::Chhalawa.World.ZoneId.HighwayBusStop;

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
    }}
