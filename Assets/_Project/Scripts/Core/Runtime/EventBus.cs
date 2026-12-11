// Chhalawa.Core — typed, allocation-light event bus with explicit unsubscription.
using System;
using System.Collections.Generic;
using System.Runtime.CompilerServices;
using UnityEngine;

namespace Chhalawa.Core.Events
{
    public interface IGameEvent { }

    /// <summary>
    /// Static-typed pub/sub keyed on struct/class event types. Handlers are removed in
    /// <c>OnDisable</c>/<c>OnDestroy</c> by every subscriber; <see cref="ClearAll"/> is called by the
    /// bootstrap teardown so play-mode re-entry never leaks handlers between sessions.
    /// </summary>
    public static class EventBus
    {
        static readonly Dictionary<Type, Delegate> s_handlers = new Dictionary<Type, Delegate>(32);

        public static void Subscribe<T>(Action<T> handler) where T : IGameEvent
        {
            if (handler == null) return;
            var key = typeof(T);
            s_handlers[key] = s_handlers.TryGetValue(key, out var existing)
                ? Delegate.Combine(existing, handler)
                : handler;
        }

        public static void Unsubscribe<T>(Action<T> handler) where T : IGameEvent
        {
            if (handler == null) return;
            var key = typeof(T);
            if (!s_handlers.TryGetValue(key, out var existing)) return;

            var remaining = Delegate.Remove(existing, handler);
            if (remaining == null) s_handlers.Remove(key);
            else s_handlers[key] = remaining;
        }

        [MethodImpl(MethodImplOptions.AggressiveInlining)]
        public static void Publish<T>(T gameEvent) where T : IGameEvent
        {
            if (!s_handlers.TryGetValue(typeof(T), out var handlers)) return;

            // Copy-on-publish is avoided: unsubscribing inside a handler mutates the dictionary entry,
            // so we snapshot the invocation list only when a handler is actually attached.
            var invocationList = handlers.GetInvocationList();
            for (var i = 0; i < invocationList.Length; i++)
            {
                try
                {
                    ((Action<T>)invocationList[i]).Invoke(gameEvent);
                }
                catch (Exception error)
                {
                    GameLog.Exception(LogChannel.Core, error, $"EventBus handler for {typeof(T).Name}");
                }
            }
        }

        public static void ClearAll() => s_handlers.Clear();

        public static int HandlerCountFor<T>() where T : IGameEvent =>
            s_handlers.TryGetValue(typeof(T), out var handlers) ? handlers.GetInvocationList().Length : 0;

#if UNITY_EDITOR
        /// <summary>Editor-only diagnostics; compiled out of player builds.</summary>
        public static string DebugDump()
        {
            var builder = new System.Text.StringBuilder();
            foreach (var pair in s_handlers)
                builder.AppendLine($"{pair.Key.Name}: {pair.Value.GetInvocationList().Length} handler(s)");
            return builder.ToString();
        }
#endif
    }

    // ── Core gameplay events shared across assemblies ────────────────────────────────────────────

    public readonly struct InteractableFocusedEvent : IGameEvent
    {
        public InteractableFocusedEvent(string promptVerbKey, float holdSeconds, string targetName)
        {
            PromptVerbKey = promptVerbKey;
            HoldSeconds = holdSeconds;
            TargetName = targetName;
        }

        public readonly string PromptVerbKey;
        public readonly float HoldSeconds;
        public readonly string TargetName;
    }

    public readonly struct InteractableFocusLostEvent : IGameEvent { }

    public readonly struct CheckpointReachedEvent : IGameEvent
    {
        public CheckpointReachedEvent(string checkpointId, string zoneId)
        {
            CheckpointId = checkpointId;
            ZoneId = zoneId;
        }

        public readonly string CheckpointId;
        public readonly string ZoneId;
    }

    public readonly struct PlayerVitalsEvent : IGameEvent
    {
        public PlayerVitalsEvent(float stamina01, float warmth01, float battery01)
        {
            Stamina = stamina01;
            Warmth = warmth01;
            Battery = battery01;
        }

        public readonly float Stamina;
        public readonly float Warmth;
        public readonly float Battery;
    }

    public readonly struct SubtitleEvent : IGameEvent
    {
        public SubtitleEvent(string speakerKey, string lineKey, float durationSeconds, bool isRadio)
        {
            SpeakerKey = speakerKey;
            LineKey = lineKey;
            Duration = durationSeconds;
            IsRadio = isRadio;
        }

        public readonly string SpeakerKey;
        public readonly string LineKey;
        public readonly float Duration;
        public readonly bool IsRadio;
    }

    public readonly struct ZoneChangedEvent : IGameEvent
    {
        public ZoneChangedEvent(string zoneId, string chapterId)
        {
            ZoneId = zoneId;
            ChapterId = chapterId;
        }

        public readonly string ZoneId;
        public readonly string ChapterId;
    }

    public readonly struct GamePauseChangedEvent : IGameEvent
    {
        public GamePauseChangedEvent(bool isPaused) => IsPaused = isPaused;
        public readonly bool IsPaused;
    }

    public readonly struct SaveCompletedEvent : IGameEvent
    {
        public SaveCompletedEvent(int slot, string reason, bool success)
        {
            Slot = slot;
            Reason = reason;
            Success = success;
        }

        public readonly int Slot;
        public readonly string Reason;
        public readonly bool Success;
    }

    /// <summary>Screen fade request (zone transitions, chapter breaks, blackouts).</summary>
    public readonly struct ScreenFadeEvent : IGameEvent
    {
        public ScreenFadeEvent(float alpha) => Alpha = Mathf.Clamp01(alpha);
        public readonly float Alpha;
    }

    /// <summary>MonoBehaviour base that guarantees symmetric event unsubscription.</summary>
    public abstract class EventBehaviour : MonoBehaviour
    {
        protected virtual void OnEnable() => SubscribeEvents();
        protected virtual void OnDisable() => UnsubscribeEvents();

        protected abstract void SubscribeEvents();
        protected abstract void UnsubscribeEvents();
    }
}
