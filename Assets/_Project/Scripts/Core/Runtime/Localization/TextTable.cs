// Chhalawa.Core — trilingual text table (English / Hinglish / Hindi).
// Hindi and Hinglish are first-class shipping languages, not fallbacks (GDD §11).
using System;
using System.Collections.Generic;
using Chhalawa.Core.Serialization;
using Chhalawa.Core.Settings;

namespace Chhalawa.Core.Localization
{
    /// <summary>One localisable line with per-language text and optional voice-over clip key.</summary>
    public sealed class TextEntry
    {
        public TextEntry(string key, string english, string hinglish, string hindi, string voiceKey = null)
        {
            Key = key ?? throw new ArgumentNullException(nameof(key));
            English = Fallback(english, key);
            Hinglish = Fallback(hinglish, English);
            Hindi = Fallback(hindi, Hinglish);
            VoiceKey = voiceKey;
        }

        public string Key { get; }
        public string English { get; }
        public string Hinglish { get; }
        public string Hindi { get; }
        public string VoiceKey { get; }

        public string For(SubtitleLanguage language) => language switch
        {
            SubtitleLanguage.English => English,
            SubtitleLanguage.Hindi => Hindi,
            _ => Hinglish
        };

        static string Fallback(string value, string fallback) => string.IsNullOrWhiteSpace(value) ? fallback : value;
    }

    /// <summary>Immutable key → <see cref="TextEntry"/> table parsed from a JSON asset.</summary>
    public sealed class TextTable
    {
        readonly Dictionary<string, TextEntry> _entries;

        TextTable(Dictionary<string, TextEntry> entries)
        {
            _entries = entries;
        }

        public int Count => _entries.Count;

        public static TextTable Empty() => new TextTable(new Dictionary<string, TextEntry>());

        /// <summary>
        /// Parses <c>{"keys": {"id": {"en": "...", "hi": "...", "hgh": "...", "voice": "..."}}}</c>.
        /// Unknown members are ignored so content can grow without breaking old builds.
        /// </summary>
        public static TextTable Parse(string json, out string error)
        {
            error = null;
            if (!JsonValue.TryParse(json, out var root, out var parseError))
            {
                // Unparseable JSON is not a table at all, so there is nothing to hand back: return null
                // and let the caller fall back to code strings. A table that parses but has the wrong
                // shape is a different case — that one comes back empty *with* an error, because the
                // document was readable and the diagnostic is what the author needs.
                error = parseError;
                return null;
            }

            var keys = root["keys"];
            if (keys.Kind != JsonKind.Object)
            {
                error = "TextTable JSON is missing the 'keys' object.";
                return Empty();
            }

            var entries = new Dictionary<string, TextEntry>(keys.Count, StringComparer.Ordinal);
            foreach (var member in keys.Members)
            {
                var value = member.Value;
                if (value.Kind != JsonKind.Object)
                {
                    error = $"TextTable key '{member.Key}' is not an object.";
                    continue;
                }

                entries[member.Key] = new TextEntry(
                    member.Key,
                    value.GetString("en"),
                    value.GetString("hgh"),
                    value.GetString("hi"),
                    value.GetString("voice"));
            }

            return new TextTable(entries);
        }

        public bool TryGet(string key, out TextEntry entry)
        {
            if (string.IsNullOrEmpty(key)) { entry = null; return false; }
            return _entries.TryGetValue(key, out entry);
        }

        public string Resolve(string key, SubtitleLanguage language, string fallback = null)
        {
            if (TryGet(key, out var entry)) return entry.For(language);
            if (!string.IsNullOrEmpty(fallback)) return fallback;
#if UNITY_EDITOR
            GameLog.Warn(GameLog.Channel.UI, $"Missing localisation key '{key}'.");
#endif
            return $"[{key}]";
        }

        public IEnumerable<string> Keys => _entries.Keys;
    }

    /// <summary>Runtime language state, driven by settings and broadcast through <see cref="LanguageChanged"/>.</summary>
    public sealed class LocaleService : IGameService, IDisposable
    {
        public static readonly SubtitleLanguage[] ShippingLanguages =
        {
            SubtitleLanguage.English,
            SubtitleLanguage.Hinglish,
            SubtitleLanguage.Hindi
        };

        TextTable _table = TextTable.Empty();

        public LocaleService(SubtitleLanguage initial = SubtitleLanguage.Hinglish)
        {
            Language = initial;
        }

        public SubtitleLanguage Language { get; private set; }
        public bool HasTable => _table.Count > 0;

        public event EventHandler LanguageChanged;

        public void OnServicesReady() { }

        public void SetTable(TextTable table)
        {
            _table = table ?? TextTable.Empty();
            LanguageChanged?.Invoke(this, EventArgs.Empty);
        }

        public bool TryLoadFromJson(string json, out string error)
        {
            var table = TextTable.Parse(json, out error);
            if (error != null) return false;
            SetTable(table);
            return true;
        }

        public void SetLanguage(SubtitleLanguage language)
        {
            var next = Normalise(language);
            if (next == Language) return;
            Language = next;
            LanguageChanged?.Invoke(this, EventArgs.Empty);
        }

        public static SubtitleLanguage Normalise(SubtitleLanguage language) => language switch
        {
            SubtitleLanguage.English => SubtitleLanguage.English,
            SubtitleLanguage.Hindi => SubtitleLanguage.Hindi,
            _ => SubtitleLanguage.Hinglish
        };

        public string Get(string key, string fallback = null) => _table.Resolve(key, Language, fallback);

        public string Get(TextEntry entry) => entry?.For(Language) ?? string.Empty;

        /// <summary>Formats with invariant culture so numerals behave identically across locales.</summary>
        public string GetFormatted(string key, params object[] arguments) =>
            string.Format(System.Globalization.CultureInfo.InvariantCulture, Get(key), arguments);

        public void Dispose()
        {
            LanguageChanged = null;
            _table = TextTable.Empty();
        }
    }
}
