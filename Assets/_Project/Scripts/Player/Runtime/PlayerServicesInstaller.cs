// Chhalawa.Player — installs the player-side services and wires the controller to input + settings.
using Chhalawa.Core;
using Chhalawa.Core.Bootstrap;
using Chhalawa.Core.Settings;
using Chhalawa.Player.FullBody;
using Chhalawa.Player.Input;
using Chhalawa.Player.Vitals;
using UnityEngine;

namespace Chhalawa.Player
{
    /// <summary>
    /// Runs after the platform installer (settings/saves exist) and before the world installer.
    /// Player assembly owns no long-lived IGameService of its own yet; it wires components instead.
    /// </summary>
    [DefaultExecutionOrder(-800)]
    public sealed class PlayerServicesInstaller : MonoBehaviour, IServiceInstaller
    {
        [SerializeField] FirstPersonBodyController controller;
        [SerializeField] PlayerInputReader inputReader;
        [SerializeField] FullBodyLookRig lookRig;
        [SerializeField] PlayerVitals vitals;

        public int Order => -800;

        public void Install(GameServices services)
        {
            services.TryGet(out SettingsService settings);

            if (controller == null) controller = FindObjectOfType<FirstPersonBodyController>();
            if (inputReader == null) inputReader = FindObjectOfType<PlayerInputReader>();
            if (lookRig == null) lookRig = FindObjectOfType<FullBodyLookRig>();
            if (vitals == null) vitals = FindObjectOfType<PlayerVitals>();

            if (inputReader != null)
            {
                inputReader.Build();
                inputReader.Bind(settings);
                inputReader.RestoreSavedBindings();
            }

            if (lookRig != null) lookRig.Bind(settings, vitals);

            if (controller != null && inputReader != null)
                controller.Bind(inputReader, settings);

            GameLog.Info(GameLog.Channel.Player,
                $"Player wired: controller={(controller != null)} input={(inputReader != null)} lookRig={(lookRig != null)}");
        }
    }
}
