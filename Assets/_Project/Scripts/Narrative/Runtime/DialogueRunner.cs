// Chhalawa.Narrative — plays dialogue, publishes subtitles, sets flags, handles interruption.
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using Chhalawa.Core.Events;
using Chhalawa.Core.Localization;
using Chhalawa.Core.Progression;
using Chhalawa.Core.Settings;
using UnityEngine;

namespace Chhalawa.Narrative
{
    /// <summary>
    /// Owns the active conversation. Subtitles are published on the event bus so the UI assembly can
    /// render them without Narrative depending on UI. Radio lines additionally push a broadcast id
    /// that the audio layer consumes.
    /// </summary>
    public sealed class DialogueRunner : MonoBehaviour
    {
        [SerializeField] LocaleServiceHandle localeHandle;
        [SerializeField] AudioSource voiceSource;
        [SerializeField] float minLineDuration = 1.2f;
        [SerializeField] float charactersPerSecond = 14f;

        DialogueAsset _active;
        DialogueLine _current;
        float _lineTimer;
        float _lineDuration;
        bool _awaitingChoice;
        int _playedCount;

        LocaleService _locale;
        IProgressionState _progression;

        public bool IsPlaying => _active != null;
        public DialogueAsset ActiveDialogue => _active;
        public DialogueLine CurrentLine => _current;
        public bool AwaitingChoice => _awaitingChoice;
        public IReadOnlyList<DialogueChoice> AvailableChoices { get; private set; } = Array.Empty<DialogueChoice>();
        public int PlayedCount => _playedCount;

        public event Action<DialogueAsset> DialogueStarted;
        public event Action<DialogueAsset> DialogueFinished;
        public event Action<DialogueLine> LinePresented;
        public event Action<string> FlagSet;

        public void Bind(LocaleService locale, IProgressionState progression)
        {
            _locale = locale;
            _progression = progression;
        }

        public bool CanStart(DialogueAsset dialogue)
        {
            if (dialogue == null || dialogue.root == null) return false;
            if (_active != null) return false;
            if (_progression == null) return true;

            if (!string.IsNullOrEmpty(dialogue.requiredFlag) && !_progression.HasFlag(dialogue.requiredFlag))
                return false;
            if (!string.IsNullOrEmpty(dialogue.absentIfFlagSet) && _progression.HasFlag(dialogue.absentIfFlagSet))
                return false;
            return true;
        }

        /// <summary>Starts a conversation. Returns false when a conversation is already active.</summary>
        public bool Start(DialogueAsset dialogue)
        {
            if (!CanStart(dialogue))
            {
                if (dialogue != null)
                    GameLog.Info(GameLog.Channel.Narrative, $"Dialogue '{dialogue.dialogueId}' not startable yet.");
                return false;
            }

            _active = dialogue;
            DialogueStarted?.Invoke(dialogue);
            Present(dialogue.root);
            return true;
        }

        /// <summary>Interrupts the conversation (player pulled away by a scare, death, cutscene).</summary>
        public void Interrupt()
        {
            if (_active == null) return;
            if (!_active.interruptible) return;

            GameLog.Info(GameLog.Channel.Narrative, $"Dialogue '{_active.dialogueId}' interrupted.");
            Finish(false);
        }

        void Present(DialogueLine line)
        {
            _current = line;
            if (line == null)
            {
                Finish(true);
                return;
            }

            _lineTimer = 0f;
            _lineDuration = ResolveDuration(line);
            _awaitingChoice = false;

            if (!string.IsNullOrEmpty(line.setsFlag)) SetFlag(line.setsFlag);

            if (line.kind == DialogueLineKind.RadioBroadcast && !string.IsNullOrEmpty(line.radioBroadcastId))
                RadioBroadcastRequested?.Invoke(line.radioBroadcastId);

            if (line.voiceClip != null && voiceSource != null)
            {
                voiceSource.Stop();
                voiceSource.clip = line.voiceClip;
                voiceSource.Play();
                _lineDuration = Mathf.Max(minLineDuration, line.voiceClip.length);
            }

            if (line.choices.Count > 0)
            {
                _awaitingChoice = true;
                AvailableChoices = BuildAvailableChoices(line);
            }
            else
            {
                AvailableChoices = Array.Empty<DialogueChoice>();
            }

            PublishSubtitle(line);
            LinePresented?.Invoke(line);
            _playedCount++;
        }

        /// <summary>Raised when a line asks the audio layer to play an authored radio broadcast.</summary>
        public event Action<string> RadioBroadcastRequested;

        IReadOnlyList<DialogueChoice> BuildAvailableChoices(DialogueLine line)
        {
            var available = new List<DialogueChoice>(line.choices.Count);
            for (var i = 0; i < line.choices.Count; i++)
            {
                var choice = line.choices[i];
                if (choice == null) continue;
                if (!string.IsNullOrEmpty(choice.requiredFlag) && _progression != null &&
                    !_progression.HasFlag(choice.requiredFlag))
                    continue;
                available.Add(choice);
            }
            return available;
        }

        float ResolveDuration(DialogueLine line)
        {
            var text = ResolveText(line.textKey);
            var typing = text.Length / Mathf.Max(1f, charactersPerSecond);
            return Mathf.Max(minLineDuration, Mathf.Max(line.fallbackDuration, typing * 0.5f));
        }

        string ResolveText(string key)
        {
            if (_locale != null) return _locale.Get(key, key);
            return key;
        }

        void PublishSubtitle(DialogueLine line)
        {
            try
            {
                var speakerKey = string.IsNullOrEmpty(line.speakerOverrideKey)
                    ? _active?.speakerRootKey ?? "speaker.narrator"
                    : line.speakerOverrideKey;

                EventBus.Publish(new SubtitleEvent(speakerKey, line.textKey, _lineDuration,
                    line.kind == DialogueLineKind.RadioBroadcast));
            }
            catch (Exception error)
            {
                GameLog.Exception(LogChannel.Narrative, error, "Subtitle publish");
            }
        }

        void SetFlag(string flag)
        {
            if (string.IsNullOrEmpty(flag)) return;
            _progression?.SetFlag(flag);
            FlagSet?.Invoke(flag);
        }

        void Update()
        {
            if (_active == null || _current == null) return;

            _lineTimer += Time.deltaTime;
            if (_awaitingChoice) return;          // choices wait for player input
            if (_lineTimer < _lineDuration) return;

            Advance();
        }

        /// <summary>Advances past the current line (auto after duration, or on player input).</summary>
        public void Advance()
        {
            if (_active == null || _current == null) return;

            if (_awaitingChoice)
            {
                var choices = AvailableChoices;
                if (choices.Count > 0) SelectChoice(0);
                return;
            }

            var next = _current.Next;
            if (next == null)
            {
                Finish(true);
                return;
            }

            Present(next);
        }

        public bool SelectChoice(int index)
        {
            if (!_awaitingChoice || index < 0 || index >= AvailableChoices.Count) return false;

            var choice = AvailableChoices[index];
            if (!string.IsNullOrEmpty(choice.setsFlag)) SetFlag(choice.setsFlag);

            _awaitingChoice = false;
            AvailableChoices = Array.Empty<DialogueChoice>();
            Present(choice.next);
            return true;
        }

        void Finish(bool completed)
        {
            var finished = _active;
            if (completed && finished != null && !string.IsNullOrEmpty(finished.setsCompletionFlag))
                SetFlag(finished.setsCompletionFlag);

            _active = null;
            _current = null;
            _awaitingChoice = false;
            AvailableChoices = Array.Empty<DialogueChoice>();

            if (voiceSource != null) voiceSource.Stop();
            if (finished != null) DialogueFinished?.Invoke(finished);

            // Hide the subtitle when the conversation ends.
            try
            {
                EventBus.Publish(new SubtitleEvent(null, null, 0f, false));
            }
            catch (Exception error)
            {
                GameLog.Exception(LogChannel.Narrative, error, "Subtitle clear");
            }
        }

        /// <summary>Serialisable marker for the component reference (kept separate to avoid circular asmdef refs).</summary>
        [Serializable]
        public sealed class LocaleServiceHandle
        {
            [SerializeField] bool resolveFromServices = true;
        }
    }
}
