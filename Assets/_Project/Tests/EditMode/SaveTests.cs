// G2 — save/load gate. Versioned 3-slot + autosave + checkpoint durability, corruption recovery.
using Chhalawa.Save;
using NUnit.Framework;
using System.Collections.Generic;

namespace Chhalawa.Tests.EditMode
{
    public sealed class SaveTests
    {
        static SaveGameData Sample(string zone = "z1_highway")
        {
            var data = new SaveGameData();
            data.player.positionX = 1.5f;
            data.player.positionY = 1.02f;
            data.player.positionZ = 258.4f;
            data.player.yaw = 187.5f;
            data.player.stamina01 = 0.62f;
            data.player.warmth01 = 0.71f;
            data.narrative.zoneId = zone;
            data.narrative.chapterId = "ch01";
            data.narrative.AddFlag("flag.ch01.stalker_seen");
            data.narrative.AddClue("clue.radio.devpani");
            return data;
        }

        static SaveService Service(out InMemorySaveBackend backend)
        {
            backend = new InMemorySaveBackend();
            long clock = 1_700_000_000;
            return new SaveService(backend, "0.2.0-slice", "test-build", () => clock++);
        }

        [Test]
        public void ManualSlotsRoundTripExactPlayerState()
        {
            var service = Service(out var backend);
            var data = Sample();

            var write = service.Save(2, data, "manual");
            Assert.IsTrue(write.Success, write.Message);

            var read = service.Load(2);
            Assert.IsTrue(read.Success, read.Message);
            Assert.AreEqual(1.5f, read.Data.player.positionX, 1e-4f);
            Assert.AreEqual(258.4f, read.Data.player.positionZ, 1e-4f);
            Assert.AreEqual(187.5f, read.Data.player.yaw, 1e-4f);
            Assert.AreEqual(0.62f, read.Data.player.stamina01, 1e-4f);
            Assert.AreEqual(0.71f, read.Data.player.warmth01, 1e-4f);
        }

        [Test]
        public void NarrativeFlagsAndCluesSurviveRoundTrip()
        {
            var service = Service(out _);
            service.Save(1, Sample(), "manual");

            var read = service.Load(1);
            Assert.IsTrue(read.Success);
            Assert.IsTrue(read.Data.narrative.HasFlag("flag.ch01.stalker_seen"));
            Assert.IsTrue(read.Data.narrative.HasClue("clue.radio.devpani"));
            Assert.IsFalse(read.Data.narrative.HasFlag("flag.ch01.forest_passed"));
        }

        [Test]
        public void AllFourSlotsAreWritableAndIndependent()
        {
            var service = Service(out _);
            Assert.AreEqual(0, SaveService.AutoSaveSlot);
            Assert.AreEqual(3, SaveService.ManualSlotCount);

            for (int slot = SaveService.MinSlot; slot <= SaveService.MaxSlot; slot++)
            {
                var data = Sample();
                data.player.positionZ = 100f + slot;
                Assert.IsTrue(service.Save(slot, data, "manual").Success, $"slot {slot}");
            }

            for (int slot = SaveService.MinSlot; slot <= SaveService.MaxSlot; slot++)
            {
                var read = service.Load(slot);
                Assert.IsTrue(read.Success);
                Assert.AreEqual(100f + slot, read.Data.player.positionZ, 1e-4f,
                    $"slot {slot} read back its own position");
            }
        }

        [Test]
        public void OutOfRangeSlotsAreRejectedWithoutWriting()
        {
            var service = Service(out var backend);
            Assert.AreEqual(SaveOutcome.InvalidSlot, service.Save(-1, Sample(), "manual").Outcome);
            Assert.AreEqual(SaveOutcome.InvalidSlot, service.Save(4, Sample(), "manual").Outcome);
            Assert.AreEqual(0, service.TotalWrites, "A rejected slot must not touch the backend.");
            Assert.IsFalse(SaveService.IsValidSlot(-1));
            Assert.IsTrue(SaveService.IsValidSlot(0));
            Assert.IsTrue(SaveService.IsValidSlot(3));
        }

        [Test]
        public void NullStateIsRefusedRatherThanWritten()
        {
            var service = Service(out _);
            var result = service.Save(1, null, "manual");
            Assert.AreEqual(SaveOutcome.NullData, result.Outcome);
            Assert.IsFalse(result.Success);
        }

        [Test]
        public void AutoSaveUsesSlotZeroAndSaysSo()
        {
            var service = Service(out var backend);
            var result = service.AutoSave(Sample(), "zone-transition");

            Assert.IsTrue(result.Success);
            Assert.AreEqual(0, result.Slot);
            Assert.IsTrue(backend.Exists("slot_auto.sav"), "Autosave file name is stable across builds.");
        }

        [Test]
        public void BukhariCheckpointStampsIdPositionAndZone()
        {
            var service = Service(out _);
            var data = Sample("z2_dhaba");

            var result = service.WriteCheckpoint(data, "bukhari.dhaba", "ui.checkpoint.bukhari", "z2_dhaba");
            Assert.IsTrue(result.Success);
            Assert.AreEqual(0, result.Slot, "Checkpoints always land in the autosave slot.");

            var read = service.Load(0);
            Assert.IsTrue(read.Success);
            Assert.AreEqual("bukhari.dhaba", read.Data.checkpoint.checkpointId);
            Assert.AreEqual("z2_dhaba", read.Data.checkpoint.zoneId);
            Assert.AreEqual(1.5f, read.Data.checkpoint.positionX, 1e-4f,
                "Checkpoint position must match the player, not the level origin.");
            Assert.AreEqual(SaveSlotKind.Checkpoint, read.Data.slotKind);
        }

        [Test]
        public void CheckpointRequiresAnId()
        {
            var service = Service(out _);
            var result = service.WriteCheckpoint(Sample(), "", "ui.checkpoint", "z1_highway");
            Assert.IsFalse(result.Success, "A checkpoint with no id cannot be restored.");
        }

        [Test]
        public void LoadingAnEmptySlotReportsNotFound()
        {
            var service = Service(out _);
            var result = service.Load(2);
            Assert.AreEqual(LoadOutcome.NotFound, result.Outcome);
            Assert.IsNull(result.Data);
        }

        [Test]
        public void CorruptPrimaryRecoversFromBackupAndQuarantinesTheBadFile()
        {
            var service = Service(out var backend);
            service.Save(1, Sample(), "manual");
            var good = backend.ReadAllText("slot_1.sav");

            // Simulate a half-written file plus the rotated backup the service keeps.
            backend.WriteAllTextAtomic("slot_1.sav.bak", good);
            backend.WriteAllTextAtomic("slot_1.sav", "{ this is not json");

            var result = service.Load(1);
            Assert.AreEqual(LoadOutcome.RecoveredFromBackup, result.Outcome, result.Message);
            Assert.IsTrue(result.Success);
            Assert.AreEqual(258.4f, result.Data.player.positionZ, 1e-4f);
            Assert.IsNotNull(service.LastQuarantinedFile, "The unreadable primary must be set aside, never deleted.");
        }

        [Test]
        public void TrulyCorruptSlotReportsCorruptAndKeepsTheFile()
        {
            var service = Service(out var backend);
            backend.WriteAllTextAtomic("slot_2.sav", "garbage");

            var result = service.Load(2);
            Assert.AreEqual(LoadOutcome.Corrupt, result.Outcome);
            Assert.IsNull(result.Data);
            Assert.IsTrue(backend.Exists("slot_2.sav") || service.LastQuarantinedFile != null,
                "Corrupt data must be preserved for diagnosis, not silently dropped.");
        }

        [Test]
        public void SaveFromANewerBuildIsRejectedRatherThanMisread()
        {
            var service = Service(out var backend);
            service.Save(1, Sample(), "manual");
            // The envelope header is `v=<schema>` (not JSON): bump it past CurrentVersion so the
            // file looks like it came from a future build. The `"v":1` pattern this replaces never
            // matched the `v=2` header, so the test could not fail the load it asserts on.
            var raw = backend.ReadAllText("slot_1.sav").Replace("v=2", "v=99");

            backend.WriteAllTextAtomic("slot_1.sav", raw);
            backend.Delete("slot_1.sav.bak");

            var result = service.Load(1);
            Assert.IsTrue(result.Outcome == LoadOutcome.VersionRejected || result.Outcome == LoadOutcome.Corrupt,
                $"A future schema must not load silently (got {result.Outcome}).");
            Assert.IsNull(result.Data);
        }

        [Test]
        public void FailNextWriteSurfacesAsAnErrorInsteadOfThrowing()
        {
            var service = Service(out var backend);
            backend.FailNextWrite = true;

            var result = service.Save(3, Sample(), "manual");
            Assert.AreEqual(SaveOutcome.WriteFailed, result.Outcome);
            Assert.IsFalse(result.Success);
            Assert.IsFalse(string.IsNullOrEmpty(result.Message), "Failures must carry a diagnosable message.");
        }

        [Test]
        public void SaveFileNameForSlotIsStable()
        {
            Assert.AreEqual("slot_auto.sav", SaveService.FileNameForSlot(0));
            Assert.AreEqual("slot_1.sav", SaveService.FileNameForSlot(1));
            Assert.AreEqual("slot_3.sav", SaveService.FileNameForSlot(3));
        }

        [Test]
        public void SavingStampsVersionBuildAndReason()
        {
            var service = Service(out _);
            var data = Sample();
            service.Save(1, data, "chapter-transition");

            var read = service.Load(1);
            Assert.AreEqual(SaveGameData.CurrentVersion, read.Data.version);
            Assert.AreEqual("test-build", read.Data.buildGuid);
            Assert.AreEqual("chapter-transition", read.Data.saveReason);
            Assert.Greater(read.Data.savedAtUnixSeconds, 0);
        }
    }
}
