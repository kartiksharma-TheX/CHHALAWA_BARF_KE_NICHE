// Chhalawa.Narrative — installs progression state and binds the dialogue runner + zone director hooks.
using Chhalawa.Core;
using Chhalawa.Core.Bootstrap;
using Chhalawa.Core.Localization;
using Chhalawa.Core.Progression;
using Chhalawa.Core.Settings;
using Chhalawa.World.Streaming;
using UnityEngine;

namespace Chhalawa.Narrative
{
    [DefaultExecutionOrder(-750)]
    public sealed class NarrativeServicesInstaller : MonoBehaviour, IServiceInstaller
    {
        [SerializeField] ProgressionState progression;
        [SerializeField] DialogueRunner dialogueRunner;
        [SerializeField] DialogueAsset[] authoredDialogues = new DialogueAsset[0];
        [SerializeField] ZoneDirector zoneDirector;

        public int Order => -750;

        public ProgressionState Progression => progression;

        public void Install(GameServices services)
        {
            services.TryGet(out LocaleService locale);
            services.TryGet(out SettingsService settings);

            progression = new ProgressionState();
            services.Register(progression);

            if (locale != null && settings != null)
                locale.SetLanguage(settings.Current.subtitleLanguage);

            if (dialogueRunner == null) dialogueRunner = FindObjectOfType<DialogueRunner>();
            if (dialogueRunner != null)
            {
                dialogueRunner.Bind(locale, progression);
            }

            if (zoneDirector == null) zoneDirector = FindObjectOfType<ZoneDirector>();
            if (zoneDirector != null)
            {
                zoneDirector.DialogueRequested -= OnDialogueRequested;
                zoneDirector.DialogueRequested += OnDialogueRequested;
            }

            GameLog.Info(GameLog.Channel.Narrative,
                $"Narrative wired: runner={(dialogueRunner != null)} dialogues={authoredDialogues?.Length ?? 0}");
        }

        void OnDestroy()
        {
            if (zoneDirector != null) zoneDirector.DialogueRequested -= OnDialogueRequested;
        }

        void OnDialogueRequested(string dialogueId)
        {
            if (dialogueRunner == null || string.IsNullOrEmpty(dialogueId)) return;

            if (authoredDialogues != null)
            {
                for (var i = 0; i < authoredDialogues.Length; i++)
                {
                    var dialogue = authoredDialogues[i];
                    if (dialogue == null || dialogue.dialogueId != dialogueId) continue;
                    dialogueRunner.Start(dialogue);
                    return;
                }
            }

            GameLog.Warn(GameLog.Channel.Narrative, $"Dialogue '{dialogueId}' was requested but not registered.");
        }

        public bool StartDialogue(string dialogueId)
        {
            if (dialogueRunner == null) return false;
            if (authoredDialogues == null) return false;

            for (var i = 0; i < authoredDialogues.Length; i++)
            {
                var dialogue = authoredDialogues[i];
                if (dialogue == null || dialogue.dialogueId != dialogueId) continue;
                return dialogueRunner.Start(dialogue);
            }
            return false;
        }
    }
}
