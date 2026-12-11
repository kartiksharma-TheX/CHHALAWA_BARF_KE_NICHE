// Chhalawa.UI — settings menu view-model: the complete settings surface from GDD §14.
// Pure C# (no uGUI types) so the whole menu can be asserted in edit-mode tests.
using System;
using System.Collections.Generic;
using Chhalawa.Core.Settings;

namespace Chhalawa.UI
{
    public enum SettingsPage
    {
        Graphics = 0,
        Audio = 1,
        Accessibility = 2,
        Controls = 3,
        System = 4
    }

    public enum SettingControlKind
    {
        Toggle = 0,
        Slider = 1,
        Enum = 2,
        Action = 3,
        ReadOnly = 4
    }

    /// <summary>One row in the settings menu with its label, control type, current value and apply.</summary>
    public sealed class SettingRow
    {
        public SettingRow(string id, string labelKey, SettingControlKind kind, SettingsPage page,
            Func<GameSettingsData, float> read, Action<GameSettingsData, float> write,
            float min = 0f, float max = 1f, bool wholeNumbers = false, string[] enumKeys = null,
            string helpKey = null, Func<bool> isEnabled = null)
        {
            Id = id;
            LabelKey = labelKey;
            Kind = kind;
            Page = page;
            Read = read;
            Write = write;
            Min = min;
            Max = max;
            WholeNumbers = wholeNumbers;
            EnumKeys = enumKeys;
            HelpKey = helpKey;
            IsEnabled = isEnabled;
        }

        public string Id { get; }
        public string LabelKey { get; }
        public SettingControlKind Kind { get; }
        public SettingsPage Page { get; }
        public Func<GameSettingsData, float> Read { get; }
        public Action<GameSettingsData, float> Write { get; }
        public float Min { get; }
        public float Max { get; }
        public bool WholeNumbers { get; }
        public string[] EnumKeys { get; }
        public string HelpKey { get; }
        public Func<bool> IsEnabled { get; }

        public float GetValue(GameSettingsData settings) => Read?.Invoke(settings) ?? 0f;

        public void SetValue(GameSettingsData settings, float value)
        {
            if (settings == null) return;
            var clamped = value < Min ? Min : value > Max ? Max : value;
            if (WholeNumbers) clamped = (float)Math.Round(clamped);
            Write?.Invoke(settings, clamped);
        }
    }

    /// <summary>
    /// Builds every settings row. The UI renders whatever this returns, so the menu cannot drift from
    /// the persisted schema — a missing row is a failing test, not a silent gap in the product.
    /// </summary>
    public static class SettingsMenuModel
    {
        static float Bool(bool value) => value ? 1f : 0f;
        static bool FromBool(float value) => value >= 0.5f;

        /// <summary>
        /// Opting into microphone detection also records that the disclosure was shown. Kept as a named
        /// method (not an inline lambda) because it is the one setting with a consent side effect, and
        /// that deserves a name a reviewer can search for.
        /// </summary>
        public static void WriteMicOptIn(GameSettingsData settings, float value)
        {
            if (settings == null) return;
            settings.micDetectionOptIn = FromBool(value);
            if (settings.micDetectionOptIn) settings.micDisclosureAcknowledged = true;
        }

        public static List<SettingRow> BuildAll()
        {
            var rows = new List<SettingRow>(48);

            // ── Graphics ───────────────────────────────────────────────────────────────────
            rows.Add(new SettingRow("graphics.preset", "settings.graphics.preset", SettingControlKind.Enum,
                SettingsPage.Graphics, d => (float)d.qualityPreset, (d, v) => QualityProfiles.ApplyTo(d, (QualityPreset)v),
                min: 0, max: (float)QualityPreset.Ultra, wholeNumbers: true,
                enumKeys: new[] { "quality.low", "quality.medium", "quality.high", "quality.ultra" }));

            rows.Add(new SettingRow("graphics.fpsCap", "settings.graphics.fps_cap", SettingControlKind.Slider,
                SettingsPage.Graphics, d => d.fpsCap, (d, v) => d.fpsCap = (int)v,
                min: 30, max: GameSettingsData.MaxFpsCap, wholeNumbers: true,
                helpKey: "settings.graphics.fps_cap.help"));

            rows.Add(new SettingRow("graphics.fov", "settings.graphics.fov", SettingControlKind.Slider,
                SettingsPage.Graphics, d => d.fieldOfView, (d, v) => d.fieldOfView = v,
                min: GameSettingsData.MinFov, max: GameSettingsData.MaxFov,
                helpKey: "settings.graphics.fov.help"));

            rows.Add(new SettingRow("graphics.renderScale", "settings.graphics.render_scale", SettingControlKind.Slider,
                SettingsPage.Graphics, d => d.renderScale, (d, v) => d.renderScale = v, min: 0.5f, max: 1.25f));

            rows.Add(new SettingRow("graphics.vhs", "settings.graphics.vhs_filter", SettingControlKind.Toggle,
                SettingsPage.Graphics, d => Bool(d.vhsFilter), (d, v) => d.vhsFilter = FromBool(v)));

            rows.Add(new SettingRow("graphics.vhsIntensity", "settings.graphics.vhs_intensity", SettingControlKind.Slider,
                SettingsPage.Graphics, d => d.vhsIntensity, (d, v) => d.vhsIntensity = v,
                isEnabled: () => true));

            rows.Add(new SettingRow("graphics.motionBlur", "settings.graphics.motion_blur", SettingControlKind.Toggle,
                SettingsPage.Graphics, d => Bool(d.motionBlur), (d, v) => d.motionBlur = FromBool(v)));

            rows.Add(new SettingRow("graphics.shadows", "settings.graphics.shadows", SettingControlKind.Slider,
                SettingsPage.Graphics, d => d.shadowQuality, (d, v) => d.shadowQuality = (int)v,
                min: 0, max: 3, wholeNumbers: true));

            rows.Add(new SettingRow("graphics.shadowDistance", "settings.graphics.shadow_distance", SettingControlKind.Slider,
                SettingsPage.Graphics, d => d.shadowDistance, (d, v) => d.shadowDistance = v, min: 10f, max: 120f));

            rows.Add(new SettingRow("graphics.fog", "settings.graphics.fog_quality", SettingControlKind.Slider,
                SettingsPage.Graphics, d => d.fogQuality, (d, v) => d.fogQuality = v, min: 0f, max: 2f));

            rows.Add(new SettingRow("graphics.reflections", "settings.graphics.reflections", SettingControlKind.Toggle,
                SettingsPage.Graphics, d => Bool(d.reflectionsEnabled), (d, v) => d.reflectionsEnabled = FromBool(v)));

            rows.Add(new SettingRow("graphics.snowDensity", "settings.graphics.snow_density", SettingControlKind.Slider,
                SettingsPage.Graphics, d => d.snowDensity, (d, v) => d.snowDensity = v, min: 0f, max: 1f));

            // ── Audio ─────────────────────────────────────────────────────────────────────
            rows.Add(new SettingRow("audio.master", "settings.audio.master", SettingControlKind.Slider,
                SettingsPage.Audio, d => d.masterVolume, (d, v) => d.masterVolume = v));
            rows.Add(new SettingRow("audio.voice", "settings.audio.voice", SettingControlKind.Slider,
                SettingsPage.Audio, d => d.voiceVolume, (d, v) => d.voiceVolume = v));
            rows.Add(new SettingRow("audio.sfx", "settings.audio.sfx", SettingControlKind.Slider,
                SettingsPage.Audio, d => d.sfxVolume, (d, v) => d.sfxVolume = v));
            rows.Add(new SettingRow("audio.music", "settings.audio.music", SettingControlKind.Slider,
                SettingsPage.Audio, d => d.musicVolume, (d, v) => d.musicVolume = v));
            rows.Add(new SettingRow("audio.radio", "settings.audio.radio", SettingControlKind.Slider,
                SettingsPage.Audio, d => d.radioVolume, (d, v) => d.radioVolume = v));

            rows.Add(new SettingRow("audio.quietMode", "settings.audio.quiet_mode", SettingControlKind.Toggle,
                SettingsPage.Audio, d => Bool(d.quietMode), (d, v) => d.quietMode = FromBool(v),
                helpKey: "settings.audio.quiet_mode.help"));

            rows.Add(new SettingRow("audio.spatial", "settings.audio.spatial", SettingControlKind.Toggle,
                SettingsPage.Audio, d => Bool(d.spatialAudio), (d, v) => d.spatialAudio = FromBool(v)));

            // ── Accessibility ─────────────────────────────────────────────────────────────
            rows.Add(new SettingRow("a11y.subtitles", "settings.a11y.subtitles", SettingControlKind.Toggle,
                SettingsPage.Accessibility, d => Bool(d.subtitlesEnabled), (d, v) => d.subtitlesEnabled = FromBool(v)));

            rows.Add(new SettingRow("a11y.language", "settings.a11y.subtitle_language", SettingControlKind.Enum,
                SettingsPage.Accessibility, d => (float)d.subtitleLanguage, (d, v) => d.subtitleLanguage = (SubtitleLanguage)v,
                min: 0, max: 2, wholeNumbers: true,
                enumKeys: new[] { "language.english", "language.hinglish", "language.hindi" },
                helpKey: "settings.a11y.subtitle_language.help"));

            rows.Add(new SettingRow("a11y.subtitleScale", "settings.a11y.subtitle_size", SettingControlKind.Slider,
                SettingsPage.Accessibility, d => d.subtitleScale, (d, v) => d.subtitleScale = v, min: 0.75f, max: 2f));

            rows.Add(new SettingRow("a11y.speakerLabels", "settings.a11y.speaker_labels", SettingControlKind.Toggle,
                SettingsPage.Accessibility, d => Bool(d.speakerLabels), (d, v) => d.speakerLabels = FromBool(v)));

            rows.Add(new SettingRow("a11y.cameraShake", "settings.a11y.camera_shake", SettingControlKind.Slider,
                SettingsPage.Accessibility, d => d.cameraShakeScale, (d, v) => d.cameraShakeScale = v));

            // ── Controls ──────────────────────────────────────────────────────────────────
            rows.Add(new SettingRow("input.sensitivity", "settings.input.sensitivity", SettingControlKind.Slider,
                SettingsPage.Controls, d => d.lookSensitivity, (d, v) => d.lookSensitivity = v, min: 0.2f, max: 3f));
            rows.Add(new SettingRow("input.gamepadSensitivity", "settings.input.gamepad_sensitivity", SettingControlKind.Slider,
                SettingsPage.Controls, d => d.gamepadLookSensitivity, (d, v) => d.gamepadLookSensitivity = v, min: 0.2f, max: 3f));
            rows.Add(new SettingRow("input.invertY", "settings.input.invert_y", SettingControlKind.Toggle,
                SettingsPage.Controls, d => Bool(d.invertY), (d, v) => d.invertY = FromBool(v)));
            rows.Add(new SettingRow("input.vibration", "settings.input.vibration", SettingControlKind.Slider,
                SettingsPage.Controls, d => d.vibrationScale, (d, v) => d.vibrationScale = v));

            rows.Add(new SettingRow("input.touchEnabled", "settings.input.touch_controls", SettingControlKind.Toggle,
                SettingsPage.Controls, d => Bool(d.touchControlsEnabled), (d, v) => d.touchControlsEnabled = FromBool(v)));

            rows.Add(new SettingRow("input.leftHanded", "settings.input.left_handed", SettingControlKind.Toggle,
                SettingsPage.Controls,
                d => Bool(d.touch.leftHandedMirror),
                (d, v) => d.touch.leftHandedMirror = FromBool(v),
                helpKey: "settings.input.left_handed.help"));

            rows.Add(new SettingRow("input.touchScale", "settings.input.touch_scale", SettingControlKind.Slider,
                SettingsPage.Controls, d => d.touch.buttonScale, (d, v) => d.touch.buttonScale = v, min: 0.6f, max: 1.8f));

            rows.Add(new SettingRow("input.touchOpacity", "settings.input.touch_opacity", SettingControlKind.Slider,
                SettingsPage.Controls, d => d.touch.opacity, (d, v) => d.touch.opacity = v, min: 0.2f, max: 1f));

            // ── System (mic consent lives here, explicitly disclosed) ─────────────────────
            rows.Add(new SettingRow("system.micOptIn", "settings.system.mic_opt_in", SettingControlKind.Toggle,
                SettingsPage.System, d => Bool(d.micDetectionOptIn), WriteMicOptIn,
                helpKey: "settings.system.mic_opt_in.help"));

            rows.Add(new SettingRow("system.micSensitivity", "settings.system.mic_sensitivity", SettingControlKind.Slider,
                SettingsPage.System, d => d.micSensitivity, (d, v) => d.micSensitivity = v,
                isEnabled: () => true));

            return rows;
        }

        public static List<SettingRow> ForPage(SettingsPage page)
        {
            var all = BuildAll();
            var result = new List<SettingRow>(16);
            for (var i = 0; i < all.Count; i++)
                if (all[i].Page == page)
                    result.Add(all[i]);
            return result;
        }

        /// <summary>Steps an enum-style control, wrapping at the ends (gamepad-friendly).</summary>
        public static void CycleEnum(SettingRow row, GameSettingsData settings, int direction)
        {
            if (row == null || settings == null || row.Kind != SettingControlKind.Enum) return;
            var count = (int)(row.Max - row.Min) + 1;
            if (count <= 0) return;

            var current = (int)Math.Round(row.GetValue(settings)) - (int)row.Min;
            current = ((current + direction) % count + count) % count;
            row.SetValue(settings, row.Min + current);
        }
    }
}
