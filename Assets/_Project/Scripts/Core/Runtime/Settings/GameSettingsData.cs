// Chhalawa.Core — versioned player settings model (graphics, audio, accessibility, input).
// Pure data + explicit clamping so it is testable without a Unity scene.
using System;
using Chhalawa.Core.Serialization;

namespace Chhalawa.Core.Settings
{
    public enum SubtitleLanguage
    {
        English = 0,
        Hinglish = 1,
        Hindi = 2
    }

    public enum QualityPreset
    {
        Low = 0,
        Medium = 1,
        High = 2,
        Ultra = 3
    }

    public enum RenderScaleMode
    {
        Fixed = 0,
        DynamicResolution = 1
    }

    [Serializable]
    public sealed class TouchLayoutSettings
    {
        public float moveStickX = 0.16f;
        public float moveStickY = 0.24f;
        public float lookZoneWidth = 0.6f;
        public bool leftHandedMirror;
        public float buttonScale = 1.0f;
        public float opacity = 0.72f;

        public void Clamp()
        {
            moveStickX = Clamp01Guard(moveStickX, 0.16f);
            moveStickY = Clamp01Guard(moveStickY, 0.24f);
            lookZoneWidth = Clamp01Guard(lookZoneWidth, 0.6f);
            buttonScale = ClampRange(buttonScale, 0.6f, 1.8f, 1.0f);
            opacity = ClampRange(opacity, 0.2f, 1.0f, 0.72f);
        }

        /// <summary>Mirrors the layout horizontally for left-handed players.</summary>
        public TouchLayoutSettings Mirror(bool mirror)
        {
            var copy = new TouchLayoutSettings
            {
                moveStickX = mirror ? 1f - moveStickX : moveStickX,
                moveStickY = moveStickY,
                lookZoneWidth = lookZoneWidth,
                leftHandedMirror = mirror,
                buttonScale = buttonScale,
                opacity = opacity
            };
            return copy;
        }

        public JsonValue ToJson() => JsonValue.NewObject()
            .Set("moveStickX", moveStickX)
            .Set("moveStickY", moveStickY)
            .Set("lookZoneWidth", lookZoneWidth)
            .Set("leftHandedMirror", leftHandedMirror)
            .Set("buttonScale", buttonScale)
            .Set("opacity", opacity);

        public static TouchLayoutSettings FromJson(JsonValue json)
        {
            var settings = new TouchLayoutSettings();
            if (json == null || json.Kind != JsonKind.Object) return settings;

            settings.moveStickX = json.GetFloat("moveStickX", settings.moveStickX);
            settings.moveStickY = json.GetFloat("moveStickY", settings.moveStickY);
            settings.lookZoneWidth = json.GetFloat("lookZoneWidth", settings.lookZoneWidth);
            settings.leftHandedMirror = json.GetBool("leftHandedMirror", settings.leftHandedMirror);
            settings.buttonScale = json.GetFloat("buttonScale", settings.buttonScale);
            settings.opacity = json.GetFloat("opacity", settings.opacity);
            settings.Clamp();
            return settings;
        }

        static float Clamp01Guard(float value, float fallback) => ClampRange(value, 0f, 1f, fallback);

        static float ClampRange(float value, float min, float max, float fallback)
        {
            if (float.IsNaN(value) || float.IsInfinity(value)) return fallback;
            return value < min ? min : value > max ? max : value;
        }
    }

    /// <summary>
    /// All persisted player preferences. Field defaults are the documented shipping defaults and
    /// <see cref="Clamp"/> is the single authority for legal ranges (FOV 65–95 etc.).
    /// </summary>
    [Serializable]
    public sealed class GameSettingsData
    {
        public const int CurrentVersion = 3;
        public const float MinFov = 65f;
        public const float MaxFov = 95f;
        public const int MaxFpsCap = 240;
        public const int DefaultFpsCap = 60;

        public int version = CurrentVersion;

        // Graphics
        public QualityPreset qualityPreset = QualityPreset.High;
        public RenderScaleMode renderScaleMode = RenderScaleMode.Fixed;
        public float renderScale = 1.0f;
        public int fpsCap = DefaultFpsCap;
        public bool vSync;
        public float fieldOfView = 78f;
        public bool motionBlur;
        public bool vhsFilter;
        public float vhsIntensity = 0.35f;
        public int shadowQuality = 2;
        public float shadowDistance = 45f;
        public float fogQuality = 1f;
        public bool reflectionsEnabled = true;
        public float snowDensity = 1f;

        // Audio
        public float masterVolume = 1f;
        public float voiceVolume = 1f;
        public float sfxVolume = 1f;
        public float musicVolume = 0.8f;
        public float radioVolume = 1f;
        public bool quietMode;
        public bool spatialAudio = true;

        // Accessibility
        public SubtitleLanguage subtitleLanguage = SubtitleLanguage.Hinglish;
        public bool subtitlesEnabled = true;
        public float subtitleScale = 1f;
        public bool speakerLabels = true;
        public bool cameraShake = true;
        public float cameraShakeScale = 1f;

        // Input
        public float lookSensitivity = 1f;
        public float gamepadLookSensitivity = 1f;
        public bool invertY;
        public float vibrationScale = 1f;
        public bool touchControlsEnabled;
        public TouchLayoutSettings touch = new TouchLayoutSettings();

        // Microphone detection is strictly opt-in, disclosed, and never required for progression.
        public bool micDetectionOptIn;
        public float micSensitivity = 0.5f;
        public bool micDisclosureAcknowledged;

        public GameSettingsData Clone()
        {
            var copy = (GameSettingsData)MemberwiseClone();
            copy.touch = TouchLayoutSettings.FromJson(touch.ToJson());
            return copy;
        }

        /// <summary>
        /// Copies every persisted field from <paramref name="other"/> into this instance.
        /// Implemented through the serialiser so a newly added field is copied automatically — a
        /// hand-written copy would silently drop it, and nothing would fail until a player noticed
        /// their setting reverting.
        /// </summary>
        public void CopyFrom(GameSettingsData other)
        {
            if (other == null || ReferenceEquals(other, this)) return;

            var copy = Migrate(other.ToJson());
            var fields = typeof(GameSettingsData).GetFields(
                System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Instance);
            for (var i = 0; i < fields.Length; i++)
            {
                var field = fields[i];
                // `touch` is a nested object; copying the reference would alias the two settings.
                if (field.Name == nameof(touch)) continue;
                field.SetValue(this, field.GetValue(copy));
            }
            touch = TouchLayoutSettings.FromJson(copy.touch.ToJson());
        }

        /// <summary>Constrains every field to its documented legal range. Safe on untrusted save data.</summary>
        public void Clamp()
        {
            version = CurrentVersion;
            renderScale = ClampRange(renderScale, 0.5f, 1.25f, 1f);
            fpsCap = fpsCap <= 0 ? 0 : ClampInt(fpsCap, 30, MaxFpsCap, DefaultFpsCap);
            fieldOfView = ClampRange(fieldOfView, MinFov, MaxFov, 78f);
            vhsIntensity = ClampRange(vhsIntensity, 0f, 1f, 0.35f);
            shadowQuality = ClampInt(shadowQuality, 0, 3, 2);
            shadowDistance = ClampRange(shadowDistance, 10f, 120f, 45f);
            fogQuality = ClampRange(fogQuality, 0f, 2f, 1f);
            snowDensity = ClampRange(snowDensity, 0f, 1f, 1f);

            masterVolume = ClampRange(masterVolume, 0f, 1f, 1f);
            voiceVolume = ClampRange(voiceVolume, 0f, 1f, 1f);
            sfxVolume = ClampRange(sfxVolume, 0f, 1f, 1f);
            musicVolume = ClampRange(musicVolume, 0f, 1f, 0.8f);
            radioVolume = ClampRange(radioVolume, 0f, 1f, 1f);

            subtitleScale = ClampRange(subtitleScale, 0.75f, 2f, 1f);
            if (subtitleLanguage < SubtitleLanguage.English || subtitleLanguage > SubtitleLanguage.Hindi)
                subtitleLanguage = SubtitleLanguage.Hinglish;

            cameraShakeScale = ClampRange(cameraShakeScale, 0f, 1f, 1f);
            lookSensitivity = ClampRange(lookSensitivity, 0.2f, 3f, 1f);
            gamepadLookSensitivity = ClampRange(gamepadLookSensitivity, 0.2f, 3f, 1f);
            vibrationScale = ClampRange(vibrationScale, 0f, 1f, 1f);
            micSensitivity = ClampRange(micSensitivity, 0f, 1f, 0.5f);

            if (qualityPreset < QualityPreset.Low || qualityPreset > QualityPreset.Ultra)
                qualityPreset = QualityPreset.High;

            touch ??= new TouchLayoutSettings();
            touch.Clamp();
        }

        public JsonValue ToJson()
        {
            var json = JsonValue.NewObject();
            json.Set("version", CurrentVersion);
            json.Set("graphics", JsonValue.NewObject()
                .Set("qualityPreset", (int)qualityPreset)
                .Set("renderScaleMode", (int)renderScaleMode)
                .Set("renderScale", renderScale)
                .Set("fpsCap", fpsCap)
                .Set("vSync", vSync)
                .Set("fieldOfView", fieldOfView)
                .Set("motionBlur", motionBlur)
                .Set("vhsFilter", vhsFilter)
                .Set("vhsIntensity", vhsIntensity)
                .Set("shadowQuality", shadowQuality)
                .Set("shadowDistance", shadowDistance)
                .Set("fogQuality", fogQuality)
                .Set("reflectionsEnabled", reflectionsEnabled)
                .Set("snowDensity", snowDensity));
            json.Set("audio", JsonValue.NewObject()
                .Set("master", masterVolume)
                .Set("voice", voiceVolume)
                .Set("sfx", sfxVolume)
                .Set("music", musicVolume)
                .Set("radio", radioVolume)
                .Set("quietMode", quietMode)
                .Set("spatialAudio", spatialAudio));
            json.Set("accessibility", JsonValue.NewObject()
                .Set("subtitleLanguage", (int)subtitleLanguage)
                .Set("subtitlesEnabled", subtitlesEnabled)
                .Set("subtitleScale", subtitleScale)
                .Set("speakerLabels", speakerLabels)
                .Set("cameraShake", cameraShake)
                .Set("cameraShakeScale", cameraShakeScale));
            json.Set("input", JsonValue.NewObject()
                .Set("lookSensitivity", lookSensitivity)
                .Set("gamepadLookSensitivity", gamepadLookSensitivity)
                .Set("invertY", invertY)
                .Set("vibrationScale", vibrationScale)
                .Set("touchControlsEnabled", touchControlsEnabled)
                .Set("touch", touch.ToJson()));
            json.Set("microphone", JsonValue.NewObject()
                .Set("optIn", micDetectionOptIn)
                .Set("sensitivity", micSensitivity)
                .Set("disclosureAcknowledged", micDisclosureAcknowledged));
            return json;
        }

        public static GameSettingsData FromJson(JsonValue json)
        {
            var settings = new GameSettingsData();
            if (json == null || json.Kind != JsonKind.Object) return settings;

            settings.version = json.GetInt("version", 1);

            var graphics = json["graphics"];
            if (graphics.Kind == JsonKind.Object)
            {
                settings.qualityPreset = (QualityPreset)graphics.GetInt("qualityPreset", (int)settings.qualityPreset);
                settings.renderScaleMode = (RenderScaleMode)graphics.GetInt("renderScaleMode", 0);
                settings.renderScale = graphics.GetFloat("renderScale", settings.renderScale);
                settings.fpsCap = graphics.GetInt("fpsCap", settings.fpsCap);
                settings.vSync = graphics.GetBool("vSync", settings.vSync);
                settings.fieldOfView = graphics.GetFloat("fieldOfView", settings.fieldOfView);
                settings.motionBlur = graphics.GetBool("motionBlur", settings.motionBlur);
                settings.vhsFilter = graphics.GetBool("vhsFilter", settings.vhsFilter);
                settings.vhsIntensity = graphics.GetFloat("vhsIntensity", settings.vhsIntensity);
                settings.shadowQuality = graphics.GetInt("shadowQuality", settings.shadowQuality);
                settings.shadowDistance = graphics.GetFloat("shadowDistance", settings.shadowDistance);
                settings.fogQuality = graphics.GetFloat("fogQuality", settings.fogQuality);
                settings.reflectionsEnabled = graphics.GetBool("reflectionsEnabled", settings.reflectionsEnabled);
                settings.snowDensity = graphics.GetFloat("snowDensity", settings.snowDensity);
            }

            var audio = json["audio"];
            if (audio.Kind == JsonKind.Object)
            {
                settings.masterVolume = audio.GetFloat("master", settings.masterVolume);
                settings.voiceVolume = audio.GetFloat("voice", settings.voiceVolume);
                settings.sfxVolume = audio.GetFloat("sfx", settings.sfxVolume);
                settings.musicVolume = audio.GetFloat("music", settings.musicVolume);
                settings.radioVolume = audio.GetFloat("radio", settings.radioVolume);
                settings.quietMode = audio.GetBool("quietMode", settings.quietMode);
                settings.spatialAudio = audio.GetBool("spatialAudio", settings.spatialAudio);
            }

            var accessibility = json["accessibility"];
            if (accessibility.Kind == JsonKind.Object)
            {
                settings.subtitleLanguage = (SubtitleLanguage)accessibility.GetInt("subtitleLanguage", (int)settings.subtitleLanguage);
                settings.subtitlesEnabled = accessibility.GetBool("subtitlesEnabled", settings.subtitlesEnabled);
                settings.subtitleScale = accessibility.GetFloat("subtitleScale", settings.subtitleScale);
                settings.speakerLabels = accessibility.GetBool("speakerLabels", settings.speakerLabels);
                settings.cameraShake = accessibility.GetBool("cameraShake", settings.cameraShake);
                settings.cameraShakeScale = accessibility.GetFloat("cameraShakeScale", settings.cameraShakeScale);
            }

            var input = json["input"];
            if (input.Kind == JsonKind.Object)
            {
                settings.lookSensitivity = input.GetFloat("lookSensitivity", settings.lookSensitivity);
                settings.gamepadLookSensitivity = input.GetFloat("gamepadLookSensitivity", settings.gamepadLookSensitivity);
                settings.invertY = input.GetBool("invertY", settings.invertY);
                settings.vibrationScale = input.GetFloat("vibrationScale", settings.vibrationScale);
                settings.touchControlsEnabled = input.GetBool("touchControlsEnabled", settings.touchControlsEnabled);
                settings.touch = TouchLayoutSettings.FromJson(input["touch"]);
            }

            var microphone = json["microphone"];
            if (microphone.Kind == JsonKind.Object)
            {
                settings.micDetectionOptIn = microphone.GetBool("optIn", false);
                settings.micSensitivity = microphone.GetFloat("sensitivity", settings.micSensitivity);
                settings.micDisclosureAcknowledged = microphone.GetBool("disclosureAcknowledged", false);
            }

            settings.Clamp();
            return settings;
        }

        /// <summary>
        /// Forward-migrates older settings payloads. Version 1 had flat keys; version 2 lacked
        /// microphone disclosure; version 3 is the current grouped layout.
        /// </summary>
        public static GameSettingsData Migrate(JsonValue json)
        {
            var settings = FromJson(json);
            if (settings.version >= CurrentVersion) return settings;

            if (settings.version <= 1)
            {
                // v1 never recorded touch mirroring or mic consent; both default to safe values.
                settings.touch.leftHandedMirror = false;
                settings.micDetectionOptIn = false;
                settings.micDisclosureAcknowledged = false;
            }

            if (settings.version <= 2)
            {
                settings.micDisclosureAcknowledged &= settings.micDetectionOptIn;
                settings.renderScaleMode = RenderScaleMode.Fixed;
            }

            settings.Clamp();
            return settings;
        }

        static float ClampRange(float value, float min, float max, float fallback)
        {
            if (float.IsNaN(value) || float.IsInfinity(value)) return fallback;
            return value < min ? min : value > max ? max : value;
        }

        static int ClampInt(int value, int min, int max, int fallback) =>
            value < min ? min : value > max ? max : value;
    }
}
