// Chhalawa.Save — three manual slots + autosave + Bukhari/Mandir checkpoint, with corruption recovery.
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using Chhalawa.Core.Events;
using Chhalawa.Core.Serialization;

namespace Chhalawa.Save
{
    public enum SaveOutcome
    {
        Success = 0,
        WriteFailed = 1,
        InvalidSlot = 2,
        NullData = 3,
        VersionRejected = 4
    }

    public enum LoadOutcome
    {
        Success = 0,
        NotFound = 1,
        Corrupt = 2,
        RecoveredFromBackup = 3,
        VersionRejected = 4,
        InvalidSlot = 5
    }

    public readonly struct SaveResult
    {
        public SaveResult(SaveOutcome outcome, int slot, string message)
        {
            Outcome = outcome;
            Slot = slot;
            Message = message;
        }

        public SaveOutcome Outcome { get; }
        public int Slot { get; }
        public string Message { get; }
        public bool Success => Outcome == SaveOutcome.Success;
    }

    public readonly struct LoadResult
    {
        public LoadResult(LoadOutcome outcome, int slot, SaveGameData data, string message)
        {
            Outcome = outcome;
            Slot = slot;
            Data = data;
            Message = message;
        }

        public LoadOutcome Outcome { get; }
        public int Slot { get; }
        public SaveGameData Data { get; }
        public string Message { get; }
        public bool Success => Outcome == LoadOutcome.Success || Outcome == LoadOutcome.RecoveredFromBackup;
    }

    public readonly struct SaveSlotInfo
    {
        public SaveSlotInfo(int slot, bool exists, SaveSlotKind kind, SaveGameData summary, string problem)
        {
            Slot = slot;
            Exists = exists;
            Kind = kind;
            Summary = summary;
            Problem = problem;
        }

        public int Slot { get; }
        public bool Exists { get; }
        public SaveSlotKind Kind { get; }
        public SaveGameData Summary { get; }
        public string Problem { get; }
        public bool IsUsable => Exists && Problem == null;
    }

    /// <summary>
    /// Save orchestration. Three manual slots (1–3) plus slot 0 for autosave/checkpoint. Every write is
    /// atomic and enveloped; every read falls back to the .bak copy and quarantines corrupt payloads.
    /// </summary>
    public sealed class SaveService : IGameService, IDisposable
    {
        public const int ManualSlotCount = 3;
        public const int AutoSaveSlot = 0;
        public const int MinSlot = AutoSaveSlot;
        public const int MaxSlot = ManualSlotCount;

        readonly ISaveBackend _backend;
        readonly string _gameVersion;
        readonly string _buildGuid;
        readonly Func<long> _clock;

        public SaveService(ISaveBackend backend, string gameVersion = "0.1.0-foundation", string buildGuid = "dev", Func<long> clock = null)
        {
            _backend = backend ?? throw new ArgumentNullException(nameof(backend));
            _gameVersion = gameVersion;
            _buildGuid = buildGuid;
            _clock = clock ?? DefaultClock;
        }

        public string LastQuarantinedFile { get; private set; }
        public int TotalWrites { get; private set; }

        public event Action<SaveResult> Saved;
        public event Action<LoadResult> Loaded;

        public void OnServicesReady() { }

        public static string FileNameForSlot(int slot) => slot == AutoSaveSlot ? "slot_auto.sav" : $"slot_{slot}.sav";

        public static bool IsValidSlot(int slot) => slot >= MinSlot && slot <= MaxSlot;

        static long DefaultClock() => DateTimeOffset.UtcNow.ToUnixTimeSeconds();

        // ── Save ────────────────────────────────────────────────────────────────────────────────

        public SaveResult Save(int slot, SaveGameData data, string reason = "manual")
        {
            if (!IsValidSlot(slot))
            {
                var invalid = new SaveResult(SaveOutcome.InvalidSlot, slot, $"Slot {slot} is outside 0..{MaxSlot}.");
                GameLog.Error(GameLog.Channel.Save, invalid.Message);
                return invalid;
            }

            if (data == null)
            {
                var nullData = new SaveResult(SaveOutcome.NullData, slot, "Refusing to save null state.");
                GameLog.Error(GameLog.Channel.Save, nullData.Message);
                return nullData;
            }

            if (data.version > SaveGameData.CurrentVersion)
            {
                var versionRejected = new SaveResult(SaveOutcome.VersionRejected, slot,
                    $"Save schema v{data.version} cannot be written by this build (v{SaveGameData.CurrentVersion}).");
                GameLog.Error(GameLog.Channel.Save, versionRejected.Message);
                return versionRejected;
            }

            var now = _clock();
            data.version = SaveGameData.CurrentVersion;
            data.savedAtUnixSeconds = now;
            if (data.createdUnixSeconds <= 0) data.createdUnixSeconds = now;
            data.gameVersion = _gameVersion;
            data.buildGuid = _buildGuid;
            data.saveReason = string.IsNullOrEmpty(reason) ? "manual" : reason;

            var file = FileNameForSlot(slot);
            try
            {
                var payload = data.ToJson().ToJson(false);
                if (payload.Length > 4 * 1024 * 1024)
                    GameLog.Warn(GameLog.Channel.Save, $"Slot {slot} payload is {payload.Length} bytes; expected < 512 KB.");

                _backend.WriteAllTextAtomic(file, SaveEnvelope.Wrap(payload, data.version));
                TotalWrites++;

                var result = new SaveResult(SaveOutcome.Success, slot, $"{file} written ({payload.Length} bytes).");
                if (GameLog.IsEnabled(GameLog.Channel.Save)) GameLog.Info(GameLog.Channel.Save, result.Message);

                Publish(new SaveCompletedEvent(slot, data.saveReason, true));
                Saved?.Invoke(result);
                return result;
            }
            catch (Exception error)
            {
                var failed = new SaveResult(SaveOutcome.WriteFailed, slot, $"Writing {file} failed: {error.Message}");
                GameLog.Error(GameLog.Channel.Save, failed.Message);
                Publish(new SaveCompletedEvent(slot, data.saveReason, false));
                Saved?.Invoke(failed);
                return failed;
            }
        }

        /// <summary>Writes slot 0 as an autosave. Used on chapter transitions and zone loads.</summary>
        public SaveResult AutoSave(SaveGameData data, string reason = "autosave")
        {
            if (data != null) data.slotKind = SaveSlotKind.Auto;
            return Save(AutoSaveSlot, data, reason);
        }

        /// <summary>Physical checkpoint (Bukhari / Mandir Diya). Writes slot 0 and stamps the checkpoint id.</summary>
        public SaveResult WriteCheckpoint(SaveGameData data, string checkpointId, string displayNameKey, string zoneId, string reason = "checkpoint")
        {
            if (data == null) return new SaveResult(SaveOutcome.NullData, AutoSaveSlot, "Refusing to save null state.");
            if (string.IsNullOrEmpty(checkpointId))
                return new SaveResult(SaveOutcome.NullData, AutoSaveSlot, "Checkpoint id is required.");

            data.slotKind = SaveSlotKind.Checkpoint;
            data.checkpoint.checkpointId = checkpointId;
            data.checkpoint.displayNameKey = displayNameKey ?? checkpointId;
            data.checkpoint.zoneId = zoneId ?? data.narrative.zoneId;
            data.checkpoint.positionX = data.player.positionX;
            data.checkpoint.positionY = data.player.positionY;
            data.checkpoint.positionZ = data.player.positionZ;
            data.checkpoint.yaw = data.player.yaw;
            data.checkpoint.unixSeconds = _clock();

            var result = Save(AutoSaveSlot, data, reason);
            if (result.Success)
                Publish(new CheckpointReachedEvent(checkpointId, data.checkpoint.zoneId));
            return result;
        }

        // ── Load ────────────────────────────────────────────────────────────────────────────────

        public LoadResult Load(int slot)
        {
            if (!IsValidSlot(slot))
                return new LoadResult(LoadOutcome.InvalidSlot, slot, null, $"Slot {slot} is outside 0..{MaxSlot}.");

            var file = FileNameForSlot(slot);
            var read = ReadSlotFile(file, out var data, out var problem);
            if (read == LoadOutcome.Success || read == LoadOutcome.RecoveredFromBackup)
            {
                var result = new LoadResult(read, slot, data, $"{file} loaded (schema v{data.version}).");
                Loaded?.Invoke(result);
                return result;
            }

            var failed = new LoadResult(read, slot, null, problem ?? $"{file} could not be loaded.");
            if (read == LoadOutcome.Corrupt) GameLog.Error(GameLog.Channel.Save, failed.Message);
            else if (GameLog.IsEnabled(GameLog.Channel.Save)) GameLog.Info(GameLog.Channel.Save, failed.Message);
            Loaded?.Invoke(failed);
            return failed;
        }

        LoadOutcome ReadSlotFile(string file, out SaveGameData data, out string problem)
        {
            data = null;
            problem = null;

            if (!_backend.Exists(file)) return LoadOutcome.NotFound;

            var primaryError = TryReadFile(file, out data, out var rejected);
            if (primaryError == LoadOutcome.Success) return LoadOutcome.Success;
            if (primaryError == LoadOutcome.VersionRejected)
            {
                problem = $"Save '{file}' was made by a newer build.";
                return LoadOutcome.VersionRejected;
            }

            // Primary failed → attempt the rotated backup before declaring corruption.
            var backupFile = file + ".bak";
            if (_backend.Exists(backupFile))
            {
                var backupOutcome = TryReadFile(backupFile, out data, out _);
                if (backupOutcome == LoadOutcome.Success)
                {
                    Quarantine(file);
                    problem = $"Primary save was unreadable ({primaryError}); recovered from backup.";
                    GameLog.Warn(GameLog.Channel.Save, problem);
                    return LoadOutcome.RecoveredFromBackup;
                }
            }

            Quarantine(file);
            problem = $"Save '{file}' is corrupt and could not be recovered.";
            return LoadOutcome.Corrupt;
        }

        LoadOutcome TryReadFile(string file, out SaveGameData data, out bool rejected)
        {
            data = null;
            rejected = false;

            string raw;
            try
            {
                raw = _backend.ReadAllText(file);
            }
            catch (Exception error)
            {
                GameLog.Warn(GameLog.Channel.Save, $"Read failed for '{file}': {error.Message}");
                return LoadOutcome.Corrupt;
            }

            if (!SaveEnvelope.TryUnwrap(raw, out var payload, out var envelopeVersion, out var envelopeError))
            {
                GameLog.Warn(GameLog.Channel.Save, $"Envelope invalid for '{file}': {envelopeError}");
                return LoadOutcome.Corrupt;
            }

            if (envelopeVersion > SaveGameData.CurrentVersion)
            {
                rejected = true;
                return LoadOutcome.VersionRejected;
            }

            if (!JsonValue.TryParse(payload, out var json, out var jsonError))
            {
                GameLog.Warn(GameLog.Channel.Save, $"JSON invalid in '{file}': {jsonError}");
                return LoadOutcome.Corrupt;
            }

            if (!SaveGameData.TryMigrate(json, out data, out var migrateError))
            {
                GameLog.Warn(GameLog.Channel.Save, $"Migration failed for '{file}': {migrateError}");
                return rejected ? LoadOutcome.VersionRejected : LoadOutcome.Corrupt;
            }

            return LoadOutcome.Success;
        }

        void Quarantine(string file)
        {
            var stamp = DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            var target = $"{file}.corrupt-{stamp}";
            try
            {
                _backend.Move(file, target);
                LastQuarantinedFile = target;
                GameLog.Warn(GameLog.Channel.Save, $"Quarantined corrupt save as '{target}'.");
            }
            catch (Exception error)
            {
                GameLog.Error(GameLog.Channel.Save, $"Could not quarantine '{file}': {error.Message}");
            }
        }

        // ── Slot metadata ───────────────────────────────────────────────────────────────────────

        public SaveSlotInfo GetSlotInfo(int slot)
        {
            if (!IsValidSlot(slot))
                return new SaveSlotInfo(slot, false, SaveSlotKind.Manual, null, "Invalid slot.");

            var file = FileNameForSlot(slot);
            if (!_backend.Exists(file))
                return new SaveSlotInfo(slot, false, slot == AutoSaveSlot ? SaveSlotKind.Auto : SaveSlotKind.Manual, null, null);

            string raw;
            try
            {
                raw = _backend.ReadAllText(file);
            }
            catch (Exception error)
            {
                return new SaveSlotInfo(slot, true, SaveSlotKind.Manual, null, error.Message);
            }

            if (!SaveEnvelope.TryUnwrap(raw, out var payload, out _, out var envelopeError))
                return new SaveSlotInfo(slot, true, SaveSlotKind.Manual, null, envelopeError);
            if (!JsonValue.TryParse(payload, out var json, out var jsonError))
                return new SaveSlotInfo(slot, true, SaveSlotKind.Manual, null, jsonError);
            if (!SaveGameData.TryMigrate(json, out var data, out var migrateError))
                return new SaveSlotInfo(slot, true, SaveSlotKind.Manual, null, migrateError);

            return new SaveSlotInfo(slot, true, data.slotKind, data, null);
        }

        public SaveSlotInfo[] GetAllSlotInfo()
        {
            var slots = new SaveSlotInfo[MaxSlot + 1];
            for (var slot = MinSlot; slot <= MaxSlot; slot++) slots[slot] = GetSlotInfo(slot);
            return slots;
        }

        public bool HasAnySave()
        {
            for (var slot = MinSlot; slot <= MaxSlot; slot++)
                if (_backend.Exists(FileNameForSlot(slot)))
                    return true;
            return false;
        }

        public bool DeleteSlot(int slot)
        {
            if (!IsValidSlot(slot)) return false;
            var file = FileNameForSlot(slot);
            try
            {
                _backend.Delete(file);
                _backend.Delete(file + ".bak");
                return true;
            }
            catch (Exception error)
            {
                GameLog.Error(GameLog.Channel.Save, $"Delete failed for slot {slot}: {error.Message}");
                return false;
            }
        }

        /// <summary>Finds the most recent loadable slot, preferring checkpoints, then autosave, then manuals.</summary>
        public int FindMostRecentSlot()
        {
            var best = -1;
            long bestStamp = 0;
            for (var slot = MinSlot; slot <= MaxSlot; slot++)
            {
                var info = GetSlotInfo(slot);
                if (!info.IsUsable) continue;
                var stamp = info.Summary.savedAtUnixSeconds;
                var weight = info.Kind == SaveSlotKind.Checkpoint ? 2 : info.Kind == SaveSlotKind.Auto ? 1 : 0;
                var score = weight * 1_000_000_000_000L + stamp;
                if (score > bestStamp) { bestStamp = score; best = slot; }
            }
            return best;
        }

        static void Publish<T>(T gameEvent) where T : IGameEvent
        {
            try { EventBus.Publish(gameEvent); }
            catch (Exception error) { GameLog.Exception(LogChannel.Save, error, "Event publish"); }
        }

        public void Dispose()
        {
            Saved = null;
            Loaded = null;
        }
    }
}
