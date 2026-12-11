// Chhalawa.AI — installs the tension director and binds the stalker to the world bridge.
using Chhalawa.Audio;
using Chhalawa.Core;
using Chhalawa.Core.Bootstrap;
using Chhalawa.Core.Progression;
using Chhalawa.World.Streaming;
using UnityEngine;

namespace Chhalawa.AI
{
    [DefaultExecutionOrder(-700)]
    public sealed class AIServicesInstaller : MonoBehaviour, IServiceInstaller
    {
        [SerializeField] TensionDirector tensionDirector;
        [SerializeField] StalkerStateMachine stalker;
        [SerializeField] StalkerEncounterHandler encounterHandler;
        [SerializeField] StalkerBridge worldBridge;
        [SerializeField] RadioAudio radio;
        [SerializeField] Transform player;
        [SerializeField] Transform playerView;

        public int Order => -700;

        public void Install(GameServices services)
        {
            if (tensionDirector == null) tensionDirector = FindObjectOfType<TensionDirector>();
            if (stalker == null) stalker = FindObjectOfType<StalkerStateMachine>();
            if (encounterHandler == null) encounterHandler = FindObjectOfType<StalkerEncounterHandler>();
            if (worldBridge == null) worldBridge = FindObjectOfType<StalkerBridge>();

            if (player == null)
            {
                var tagged = GameObject.FindGameObjectWithTag("Player");
                if (tagged != null) player = tagged.transform;
            }

            services.TryGet(out IProgressionState progression);
            services.TryGet(out AudioService audio);

            if (encounterHandler != null)
            {
                encounterHandler.Bind(stalker, radio, tensionDirector, progression, player, playerView);
                worldBridge?.RegisterHandler(encounterHandler);
            }

            if (tensionDirector != null)
            {
                tensionDirector.Configure(player, playerView, stalker);
                tensionDirector.RestoreFiredEvents(progression != null ? progression.Flags : null);
                tensionDirector.PlayCue = definition => encounterHandler?.PlayScareCue(definition, audio);
            }

            GameLog.Info(GameLog.Channel.AI,
                $"AI wired: stalker={(stalker != null)} director={(tensionDirector != null)} bridge={(worldBridge != null)}");
        }
    }
}
