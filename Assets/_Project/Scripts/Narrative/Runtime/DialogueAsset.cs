// Chhalawa.Narrative — authored dialogue graph (ScriptableObject) + runtime evaluation.
using System;
using System.Collections.Generic;
using UnityEngine;

namespace Chhalawa.Narrative
{
    public enum DialogueSpeaker
    {
        Aarav = 0,
        BhimChacha = 1,
        Radio = 2,
        Dadi = 3,
        Tara = 4,
        Tantrik = 5,
        Driver = 6,
        Narrator = 7
    }

    public enum DialogueLineKind
    {
        Speech = 0,
        RadioBroadcast = 1,
        MemoryEcho = 2,
        ThoughtNarration = 3
    }

    [Serializable]
    public sealed class DialogueLine
    {
        [Tooltip("Localisation key resolved through LocaleService (en/hgh/hi).")]
        public string textKey = "dialogue.dhaba.greet.01";
        public string speakerOverrideKey = string.Empty;
        public DialogueLineKind kind = DialogueLineKind.Speech;

        [Tooltip("Seconds the line stays on screen when no voice clip is present.")]
        public float fallbackDuration = 4.2f;

        [Tooltip("Authored voice-over; subtitles and audio must ship as a pair (validated by G4).")]
        public AudioClip voiceClip;

        [Tooltip("Optional radio broadcast id resolved by RadioAudio.")]
        public string radioBroadcastId = string.Empty;

        [Tooltip("Narrative flag set when this line finishes. Used by clue and gate logic.")]
        public string setsFlag = string.Empty;

        [Tooltip("Earliest fiction time (minutes since 15:30) when this line may play.")]
        public float earliestFictionMinutes;

        public DialogueLine Next;
        public List<DialogueChoice> choices = new List<DialogueChoice>(0);
    }

    [Serializable]
    public sealed class DialogueChoice
    {
        public string textKey = "dialogue.choice.ask_about_tara";
        public string requiredFlag = string.Empty;
        public string setsFlag = string.Empty;
        public DialogueLine next;
    }

    /// <summary>
    /// A conversation. Nodes are authored as a linked structure so writers can branch without a
    /// separate graph editor, and the validator can walk every node to check localisation coverage.
    /// </summary>
    [CreateAssetMenu(menuName = "Chhalawa/Narrative/Dialogue", fileName = "DLG_")]
    public sealed class DialogueAsset : ScriptableObject
    {
        [Header("Identity")]
        public string dialogueId = "dlg.dhaba.arrival";
        public string chapterId = "ch01";
        public string zoneId = "z2_dhaba";
        public string speakerRootKey = "speaker.bhim_chacha";

        [Header("Trigger")]
        public string requiredFlag = string.Empty;
        public string absentIfFlagSet = string.Empty;
        public string setsCompletionFlag = "flag.ch01.dhaba_met_bhim";

        [Header("Content")]
        public DialogueLine root;
        public bool interruptible = true;

        /// <summary>Walks every reachable node once. Used by narrative validation and subtitle coverage.</summary>
        public List<DialogueLine> EnumerateLines()
        {
            var result = new List<DialogueLine>(16);
            var visited = new HashSet<DialogueLine>(16);
            var stack = new Stack<DialogueLine>();

            if (root != null) stack.Push(root);
            while (stack.Count > 0)
            {
                var line = stack.Pop();
                if (line == null || !visited.Add(line)) continue;
                result.Add(line);

                for (var i = 0; i < line.choices.Count; i++)
                    if (line.choices[i]?.next != null)
                        stack.Push(line.choices[i].next);
                if (line.Next != null) stack.Push(line.Next);
            }

            result.Reverse();
            return result;
        }

        public void ConfigureForTests(string id, DialogueLine rootLine, string completionFlag)
        {
            dialogueId = id;
            root = rootLine;
            setsCompletionFlag = completionFlag;
        }
    }
}
