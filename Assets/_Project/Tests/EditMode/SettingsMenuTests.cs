// G2 — settings menu gate. Asserts the whole settings surface against GDD §14, headlessly.
//
// SettingsMenuModel and SettingsScreenController are pure C#, so every one of these runs in the
// headless harness: no scene, no canvas, no Input System. They are the tests that stop a setting from
// being persisted-but-unreachable, or reachable-but-not-persisted.
using System.Collections.Generic;
using Chhalawa.Core.Localization;
using Chhalawa.Core.Settings;
using Chhalawa.UI;
using NUnit.Framework;

namespace Chhalawa.Tests.EditMode
{
    public sealed class SettingsMenuTests
    {
        static SettingsService Service()
        {
            var service = new SettingsService(new InMemorySettingsStore());
            service.Load();
            return service;
        }

        static SettingRow Row(string id)
        {
            var rows = SettingsMenuModel.BuildAll();
            for (var i = 0; i < rows.Count; i++)
                if (rows[i].Id == id)
                    return rows[i];
            Assert.Fail($"Settings row '{id}' does not exist.");
            return null;
        }

        [Test]
        public void EveryPageHasRowsAndEveryRowBelongsToAPage()
        {
            var all = SettingsMenuModel.BuildAll();
            Assert.Greater(all.Count, 30, "The menu must expose the full GDD §14 surface.");

            var ids = new HashSet<string>();
            for (var i = 0; i < all.Count; i++)
                Assert.IsTrue(ids.Add(all[i].Id), $"Duplicate settings row id '{all[i].Id}'.");

            for (var page = SettingsPage.Graphics; page <= SettingsPage.System; page++)
            {
                var rows = SettingsMenuModel.ForPage(page);
                Assert.Greater(rows.Count, 0, $"Page '{page}' renders no rows.");
                for (var i = 0; i < rows.Count; i++)
                    Assert.AreEqual(page, rows[i].Page);
            }
        }

        [Test]
        public void EveryRowRoundTripsThroughThePersistedSchema()
        {
            var settings = new GameSettingsData();
            var rows = SettingsMenuModel.BuildAll();

            for (var i = 0; i < rows.Count; i++)
            {
                var row = rows[i];
                var original = row.GetValue(settings);
                var probe = original <= row.Min + 0.0001f ? row.Max : row.Min;

                row.SetValue(settings, probe);
                Assert.AreEqual(probe, row.GetValue(settings), 1e-3f,
                    $"Row '{row.Id}' cannot be written.");

                row.SetValue(settings, original);
            }

            // Values survive a save/load cycle, which is the only thing a player actually relies on.
            var reloaded = GameSettingsData.Migrate(settings.ToJson());
            for (var i = 0; i < rows.Count; i++)
            {
                var row = rows[i];
                Assert.AreEqual(row.GetValue(settings), row.GetValue(reloaded), 1e-3f,
                    $"Row '{row.Id}' does not survive persistence.");
            }
        }

        [Test]
        public void RowValuesAreClampedToTheirDeclaredRange()
        {
            var settings = new GameSettingsData();
            var fov = Row("graphics.fov");

            fov.SetValue(settings, -500f);
            Assert.AreEqual(fov.Min, settings.fieldOfView, 1e-3f);

            fov.SetValue(settings, 500f);
            Assert.AreEqual(fov.Max, settings.fieldOfView, 1e-3f);
        }

        [Test]
        public void QualityPresetWritesThroughToTheConcreteGraphicsSettings()
        {
            var settings = new GameSettingsData();
            var preset = Row("graphics.preset");

            preset.SetValue(settings, (float)QualityPreset.Low);
            var lowScale = settings.renderScale;
            var lowShadows = settings.shadowDistance;

            preset.SetValue(settings, (float)QualityPreset.Ultra);
            Assert.AreEqual((float)QualityPreset.Ultra, (float)settings.qualityPreset, 1e-3f);
            Assert.Greater(settings.renderScale, lowScale, "Ultra renders above Low.");
            Assert.Greater(settings.shadowDistance, lowShadows, "Ultra draws shadows further.");
        }

        [Test]
        public void CycleEnumWrapsInBothDirections()
        {
            var settings = new GameSettingsData();
            var language = Row("a11y.language");

            language.SetValue(settings, 2f);
            SettingsMenuModel.CycleEnum(language, settings, 1);
            Assert.AreEqual(0f, language.GetValue(settings), 1e-3f, "Forward wraps past the last option.");

            SettingsMenuModel.CycleEnum(language, settings, -1);
            Assert.AreEqual(2f, language.GetValue(settings), 1e-3f, "Backward wraps before the first option.");
        }

        [Test]
        public void MicOptInAcknowledgesItsDisclosure()
        {
            var settings = new GameSettingsData();
            Assert.IsFalse(settings.micDetectionOptIn, "Microphone detection must default to off.");

            var mic = Row("system.micOptIn");
            mic.SetValue(settings, 1f);

            Assert.IsTrue(settings.micDetectionOptIn);
            Assert.IsTrue(settings.micDisclosureAcknowledged, "Opting in records that the risk was disclosed.");
        }

        [Test]
        public void ControllerOpensOnAnEnabledRowOfTheFirstPage()
        {
            var controller = new SettingsScreenController(Service());
            controller.Open();

            Assert.AreEqual(SettingsPage.Graphics, controller.CurrentPage);
            Assert.IsNotNull(controller.FocusedRow);
            Assert.IsTrue(controller.RowIndex >= 0 && controller.RowIndex < controller.RowCount);
        }

        [Test]
        public void PagingWrapsAndAlwaysLandsOnARow()
        {
            var controller = new SettingsScreenController(Service());
            controller.Open();

            controller.PreviousPage();
            Assert.AreEqual(SettingsPage.System, controller.CurrentPage, "Paging back from the first wraps to the last.");
            Assert.IsNotNull(controller.FocusedRow);

            controller.NextPage();
            Assert.AreEqual(SettingsPage.Graphics, controller.CurrentPage, "Paging forward from the last wraps to the first.");
        }

        [Test]
        public void EditsAreStagedUntilApplied()
        {
            var service = Service();
            var before = service.Current.fieldOfView;

            var controller = new SettingsScreenController(service);
            controller.Open();
            controller.SetPage(SettingsPage.Graphics);
            Assert.IsTrue(controller.FocusedRow.Id == "graphics.preset", "Focus opens on the first row.");

            controller.MoveRow(1);
            Assert.AreEqual("graphics.fpsCap", controller.FocusedRow.Id);

            controller.SetPage(SettingsPage.Graphics);
            // Stage through the controller: focus the fov row and edit it there so the change
            // is flagged. A bare SettingRow.SetValue writes the staging data, but the row has
            // no back-reference to the controller, so it cannot set the dirty flag this test
            // (and Apply) depend on.
            Row("graphics.fov");
            controller.MoveRow(1); // graphics.fpsCap -> graphics.fov
            controller.SetFocusedValue(before + 6f);
            Assert.IsTrue(controller.HasUnsavedChanges, "A staged edit must be flagged.");
            Assert.AreEqual(before, service.Current.fieldOfView, 1e-3f, "Staged edits never reach live settings.");

            controller.Apply();
            Assert.IsFalse(controller.HasUnsavedChanges);
            Assert.AreEqual(before + 6f, service.Current.fieldOfView, 1e-3f, "Apply commits the staged edit.");
        }

        [Test]
        public void RevertDiscardsStagedEdits()
        {
            var service = Service();
            var before = service.Current.fieldOfView;

            var controller = new SettingsScreenController(service);
            controller.Open();
            Row("graphics.fov").SetValue(controller.Staging, before + 10f);
            controller.Revert();

            Assert.IsFalse(controller.HasUnsavedChanges);
            Assert.AreEqual(before, controller.Staging.fieldOfView, 1e-3f);
            Assert.AreEqual(before, service.Current.fieldOfView, 1e-3f);
        }

        [Test]
        public void StepFocusedChangesTheValueAndCommitsOnApply()
        {
            var service = Service();
            var controller = new SettingsScreenController(service);
            controller.Open();
            controller.SetPage(SettingsPage.Audio);

            var row = controller.FocusedRow;
            var before = row.GetValue(controller.Staging);
            controller.StepFocused(-1);
            Assert.Less(row.GetValue(controller.Staging), before, "Stepping left lowers a slider or toggles it off.");

            controller.Apply();
            Assert.AreEqual(row.GetValue(controller.Staging), row.GetValue(service.Current), 1e-6f);
        }

        [Test]
        public void ResetPageRestoresShippedDefaults()
        {
            var controller = new SettingsScreenController(Service());
            controller.Open();
            controller.SetPage(SettingsPage.Audio);

            var rows = SettingsMenuModel.ForPage(SettingsPage.Audio);
            for (var i = 0; i < rows.Count; i++) rows[i].SetValue(controller.Staging, rows[i].Min);

            controller.ResetPageToDefaults();

            var defaults = new GameSettingsData();
            for (var i = 0; i < rows.Count; i++)
                Assert.AreEqual(rows[i].GetValue(defaults), rows[i].GetValue(controller.Staging), 1e-4f,
                    $"'{rows[i].Id}' was not reset.");
        }

        [Test]
        public void ApplyLanguageAlsoSwitchesTheLocaleService()
        {
            var service = Service();
            var locale = new LocaleService(SubtitleLanguage.English);
            var controller = new SettingsScreenController(service, locale);
            controller.Open();
            controller.SetPage(SettingsPage.Accessibility);
            controller.SetPage(SettingsPage.Accessibility);

            // Stage through the controller: after SetPage the focus sits on the first
            // Accessibility row (a11y.subtitles), so one MoveRow lands on a11y.language and a
            // single StepFocused cycles the shipped default Hinglish -> Hindi — flagging the
            // edit so Apply actually commits it (a bare SettingRow.SetValue would leave Apply
            // as a no-op).
            controller.MoveRow(1);
            controller.StepFocused(1);
            controller.Apply();

            Assert.AreEqual(SubtitleLanguage.Hindi, service.Current.subtitleLanguage);
            Assert.AreEqual(SubtitleLanguage.Hindi, locale.Language,
                "Applying a subtitle language must move the locale service with it.");
        }

        [Test]
        public void ViewsExposeLabelsValuesAndModifiedFlags()
        {
            var controller = new SettingsScreenController(Service());
            controller.Open();
            controller.SetPage(SettingsPage.Graphics);

            var views = controller.BuildViews();
            Assert.Greater(views.Count, 0);
            for (var i = 0; i < views.Count; i++)
            {
                Assert.IsNotEmpty(views[i].Label, "Every row renders a label.");
                Assert.IsTrue(views[i].NormalizedValue >= 0f && views[i].NormalizedValue <= 1f,
                    $"'{views[i].Row.Id}' normalized value is out of range.");
            }

            var preset = views[0];
            Assert.AreEqual("quality.high", preset.OptionText, "The preset row shows its localised option.");
            Assert.IsTrue(controller.DescribeFocusedRow().Contains(":"), "Focus narration includes the value.");
        }

        [Test]
        public void TextTableParsesTheChapterOneTableInAllThreeLanguages()
        {
            var json = "{\"keys\":{\"prompt.interact\":{\"en\":\"Interact\",\"hgh\":\"Chalao\",\"hi\":\"इस्तेमाल करें\"}}}";
            var table = TextTable.Parse(json, out var error);

            Assert.IsNull(error);
            Assert.AreEqual(1, table.Count);
            Assert.AreEqual("Interact", table.Resolve("prompt.interact", SubtitleLanguage.English));
            Assert.AreEqual("Chalao", table.Resolve("prompt.interact", SubtitleLanguage.Hinglish));
            Assert.AreEqual("इस्तेमाल करें", table.Resolve("prompt.interact", SubtitleLanguage.Hindi));
        }

        [Test]
        public void CorruptTextTableFallsBackToEmptyAndReportsAnError()
        {
            var table = TextTable.Parse("{\"nope\":true}", out var error);
            Assert.IsNotNull(error, "A malformed table must report why.");
            Assert.AreEqual(0, table.Count, "A malformed table is empty, never null.");
        }
    }
}
