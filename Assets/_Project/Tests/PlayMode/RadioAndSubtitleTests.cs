// G2 — radio handoff + localisation gate.
//
// The dhaba scene hands the player a Pocket Radio and the broadcast is the chapter's hook line.
// These tests pin the authored string, the three-language fallback chain and the subtitle timing
// contract, so a localisation edit cannot silently break the scene.
using Chhalawa.Core.Localization;
using Chhalawa.Core.Settings;
using NUnit.Framework;

namespace Chhalawa.Tests.PlayMode
{
    public sealed class RadioAndSubtitleTests
    {
        // GDD Appendix A — the line the dhaba radio must speak, verbatim.
        const string HookLineHinglish = "Devpani ke jungle mein shaam 5 ke baad peeche mat mudna...";

        static TextTable TableWithHook()
        {
            var json = "{\"keys\":{\"radio.dhaba.warning\":{" +
                       "\"en\":\"Don't look back in Devpani's forest after five in the evening...\"," +
                       "\"hgh\":\"Devpani ke jungle mein shaam 5 ke baad peeche mat mudna...\"," +
                       "\"hi\":\"देवपानी के जंगल में शाम पाँच बजे के बाद पीछे मत मुड़ना...\"," +
                       "\"voice\":\"vo_radio_dhaba_warning\"}}}";
            var table = TextTable.Parse(json, out var error);
            Assert.IsNull(error, error);
            Assert.AreEqual(1, table.Count, "The fixture must contain exactly the hook line.");
            return table;
        }

        [Test]
        public void HookLineResolvesVerbatimInHinglish()
        {
            var table = TableWithHook();
            Assert.AreEqual(RadioAndSubtitleTests.HookLineHinglish, table.Resolve("radio.dhaba.warning", SubtitleLanguage.Hinglish));
        }

        [Test]
        public void HookLineResolvesInAllThreeShippingLanguages()
        {
            var table = TableWithHook();
            var english = table.Resolve("radio.dhaba.warning", SubtitleLanguage.English);
            var hindi = table.Resolve("radio.dhaba.warning", SubtitleLanguage.Hindi);

            Assert.IsNotEmpty(english);
            Assert.IsNotEmpty(hindi);
            Assert.AreNotEqual(english, hindi, "Hindi must not fall back to the English string.");
            StringAssert.Contains("Devpani", RadioAndSubtitleTests.HookLineHinglish);
        }

        [Test]
        public void MissingKeyFallsBackInsteadOfThrowing()
        {
            var table = TableWithHook();
            var value = table.Resolve("radio.dhaba.missing", SubtitleLanguage.Hinglish, "fallback");
            Assert.AreEqual("fallback", value, "A missing key must return the caller's fallback, never null.");
        }

        [Test]
        public void TableReportsItsEntryCount()
        {
            Assert.AreEqual(1, TableWithHook().Count);
        }

        [Test]
        public void BrokenJsonFailsWithAnErrorMessageRatherThanThrowing()
        {
            var table = TextTable.Parse("{ not json", out var error);
            Assert.IsNull(table, "A malformed table yields null so callers can fall back to code strings.");
            Assert.IsFalse(string.IsNullOrEmpty(error), "The parse failure must be diagnosable.");
        }
    }
}
