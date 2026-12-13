// Chhalawa.World — binding point between authored triggers and the AI assembly.
// World owns the trigger vocabulary; AI owns behaviour. This bridge keeps the dependency one-way.
using System;
using Chhalawa.Core;
using Chhalawa.Core.Save;
using Chhalawa.Core.Progression;
using UnityEngine;
using Chhalawa.Save;

namespace Chhalawa.World.Streaming
{
    /// <summary>
    /// Translates authored encounters into calls on the registered stalker. The concrete stalker is
    /// supplied by the AI assembly at runtime through <see cref="RegisterHandler"/>.
    /// </summary>
    public sealed class StalkerBridge : MonoBehaviour
    {
        /// <summary>Implemented by the AI layer's stalker controller.</summary>
        public interface IEncounterHandler
        {
            bool HandleEncounter(EncounterHook hook);
            void SetDormant(bool dormant);
            bool IsPresent { get; }
        }

        IEncounterHandler _handler;
        IProgressionState _progression;
        SaveService _saves;

        public int HandledCount { get; private set; }
        public string LastEncounterId { get; private set; }

        public event Action<EncounterHook, bool> EncounterHandled;

        public void Bind(IProgressionState progression, SaveService saves)
        {
            _progression = progression;
            _saves = saves;
        }

        public void RegisterHandler(IEncounterHandler handler)
        {
            _handler = handler;
            GameLog.Info(GameLog.Channel.World, $"Stalker bridge bound: {(handler != null ? handler.GetType().Name : "none")}");
        }

        public void OnEncounterTrigger(EncounterHook hook)
        {
            if (hook == null) return;

            if (_handler == null)
            {
                GameLog.Warn(GameLog.Channel.World,
                    $"Encounter '{hook.TriggerId}' fired but no stalker handler is bound. AI assembly must register one.");
                EncounterHandled?.Invoke(hook, false);
                return;
            }

            var accepted = _handler.HandleEncounter(hook);
            if (accepted)
            {
                HandledCount++;
                LastEncounterId = hook.TriggerId;
                WriteEncounterCheckpoint(hook);
            }

            EncounterHandled?.Invoke(hook, accepted);
        }

        /// <summary>
        /// Saves progress the moment an authored encounter begins, so a death during the chase does not
        /// send the player back before the (already witnessed) scare.
        /// </summary>
        void WriteEncounterCheckpoint(EncounterHook hook)
        {
            if (_saves == null) return;
            var snapshotter = FindObjectOfType<Chhalawa.Interaction.Interactables.ProgressionSnapshotter>();
            if (snapshotter == null) return;

            var data = snapshotter.Capture();
            if (!string.IsNullOrEmpty(hook.TriggerId))
            {
                var flags = data.narrative.flags;
                if (!flags.Contains(hook.TriggerId)) flags.Add(hook.TriggerId);
            }

            _saves.WriteCheckpoint(data, hook.TriggerId, hook.TriggerId, data.narrative.zoneId, "encounter");
        }

        public void SetDormant(bool dormant) => _handler?.SetDormant(dormant);

        public bool StalkerPresent => _handler != null && _handler.IsPresent;
    }
}
