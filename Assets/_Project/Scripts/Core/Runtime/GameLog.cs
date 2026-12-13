// Chhalawa.Core — guarded logging + assertions.
// Editor-only diagnostics compile out of the player build unless CBL_DEV_LOG is defined.
using System;
using System.Diagnostics;
using UnityEngine;
// System.Diagnostics also ships a Debug class - pin the Unity one (CS0104).
using Debug = UnityEngine.Debug;

namespace Chhalawa.Core
{
    public enum LogChannel
    {
        Core = 0,
        Player = 1,
        Interaction = 2,
        World = 3,
        AI = 4,
        Narrative = 5,
        Audio = 6,
        UI = 7,
        Save = 8,
        Platform = 9,
        Editor = 10,
        Test = 11
    }

    /// <summary>
    /// Channel-aware logging. Hot paths call <see cref="IsEnabled"/> before building strings so
    /// disabled channels cost a boolean test and no allocation.
    /// </summary>
    public static class GameLog
    {
        public const string PrefKey = "cbl.log.channels";

        static readonly bool[] s_enabled = CreateDefaults();

        /// <summary>Channel enum alias so call sites read as <c>GameLog.Channel.Player</c>.</summary>
        public static class Channel
        {
            public const LogChannel Core = LogChannel.Core;
            public const LogChannel Player = LogChannel.Player;
            public const LogChannel Interaction = LogChannel.Interaction;
            public const LogChannel World = LogChannel.World;
            public const LogChannel AI = LogChannel.AI;
            public const LogChannel Narrative = LogChannel.Narrative;
            public const LogChannel Audio = LogChannel.Audio;
            public const LogChannel UI = LogChannel.UI;
            public const LogChannel Save = LogChannel.Save;
            public const LogChannel Platform = LogChannel.Platform;
            public const LogChannel Editor = LogChannel.Editor;
            public const LogChannel Test = LogChannel.Test;
        }

        static bool[] CreateDefaults()
        {
            var values = new bool[Enum.GetValues(typeof(LogChannel)).Length];
            values[(int)LogChannel.Core] = true;
            values[(int)LogChannel.Save] = true;
            values[(int)LogChannel.Platform] = true;
            values[(int)LogChannel.Editor] = true;
            values[(int)LogChannel.Test] = true;
            values[(int)LogChannel.Player] = false;
            values[(int)LogChannel.Interaction] = false;
            values[(int)LogChannel.World] = false;
            values[(int)LogChannel.AI] = false;
            values[(int)LogChannel.Narrative] = false;
            values[(int)LogChannel.Audio] = false;
            values[(int)LogChannel.UI] = false;
            return values;
        }

        public static bool IsEnabled(LogChannel channel)
        {
            var index = (int)channel;
            return index >= 0 && index < s_enabled.Length && s_enabled[index];
        }

        public static void SetChannel(LogChannel channel, bool enabled)
        {
            var index = (int)channel;
            if (index < 0 || index >= s_enabled.Length) return;
            s_enabled[index] = enabled;
        }

        public static void Info(LogChannel channel, string message)
        {
            if (!IsEnabled(channel)) return;
            Debug.Log(Format(channel, message));
        }

        public static void Warn(LogChannel channel, string message)
        {
            Debug.LogWarning(Format(channel, message));
        }

        public static void Error(LogChannel channel, string message)
        {
            Debug.LogError(Format(channel, message));
        }

        public static void Exception(LogChannel channel, Exception exception, string context = null)
        {
            var prefix = string.IsNullOrEmpty(context) ? string.Empty : context + " → ";
            Debug.LogError(Format(channel, prefix + exception));
        }

        static string Format(LogChannel channel, string message) => $"[CBL/{channel}] {message}";
    }

    /// <summary>Cheap guards used at dependency boundaries instead of silent null dereferences.</summary>
    public static class Guard
    {
        [Conditional("UNITY_EDITOR")]
        [Conditional("CBL_DEV_LOG")]
        public static void NotNull(object value, string name, UnityEngine.Object context = null)
        {
            if (value == null) GameLog.Error(LogChannel.Core, $"Guard.NotNull failed: '{name}' is null.");
        }

        public static bool TryGet<T>(T value, out T result) where T : class
        {
            result = value;
            if (value == null) return false;
            if (value is UnityEngine.Object unityObject && unityObject == null) { result = null; return false; }
            return true;
        }

        public static float Finite(float value, float fallback) =>
            float.IsNaN(value) || float.IsInfinity(value) ? fallback : value;
    }
}
