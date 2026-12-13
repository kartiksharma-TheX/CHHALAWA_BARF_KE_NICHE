// Chhalawa.Save — versioned save schema. Every field is explicitly migrated; no reflection.
using System;
using System.Collections.Generic;
using Chhalawa.Core.Serialization;

namespace Chhalawa.Save
{
    public enum SaveSlotKind
    {
        Manual = 0,
        Auto = 1,
        Checkpoint = 2
    }

    [Serializable]
    public sealed class CheckpointState
    {
        public string checkpointId = string.Empty;
        public string displayNameKey = string.Empty;
        public string zoneId = string.Empty;
        public float positionX;
        public float positionY;
        public float positionZ;
        public float yaw;
        public long unixSeconds;

        public JsonValue ToJson() => JsonValue.NewObject()
            .Set("id", checkpointId)
            .Set("nameKey", displayNameKey)
            .Set("zone", zoneId)
            .Set("x", positionX)
            .Set("y", positionY)
            .Set("z", positionZ)
            .Set("yaw", yaw)
            .Set("at", unixSeconds);

        public static CheckpointState FromJson(JsonValue json)
        {
            var state = new CheckpointState();
            if (json == null || json.Kind != JsonKind.Object) return state;
            state.checkpointId = json.GetString("id");
            state.displayNameKey = json.GetString("nameKey");
            state.zoneId = json.GetString("zone");
            state.positionX = json.GetFloat("x");
            state.positionY = json.GetFloat("y");
            state.positionZ = json.GetFloat("z");
            state.yaw = json.GetFloat("yaw");
            state.unixSeconds = json.GetLong("at");
            return state;
        }
    }

    [Serializable]
    public sealed class PlayerSaveState
    {
        public float positionX;
        public float positionY = 1f;
        public float positionZ;
        public float yaw = 180f;
        public float pitch;
        public float stamina01 = 1f;
        public float warmth01 = 1f;
        public float flashlightBattery01 = 1f;
        public bool flashlightOn;
        public bool crouching;
        public int carriedItemCount;

        public JsonValue ToJson() => JsonValue.NewObject()
            .Set("pos", JsonValue.NewArray().Add(JsonValue.Of(positionX)).Add(JsonValue.Of(positionY)).Add(JsonValue.Of(positionZ)))
            .Set("yaw", yaw)
            .Set("pitch", pitch)
            .Set("stamina", stamina01)
            .Set("warmth", warmth01)
            .Set("battery", flashlightBattery01)
            .Set("flashlightOn", flashlightOn)
            .Set("crouch", crouching)
            .Set("carried", carriedItemCount);

        public static PlayerSaveState FromJson(JsonValue json)
        {
            var state = new PlayerSaveState();
            if (json == null || json.Kind != JsonKind.Object) return state;

            var position = json["pos"];
            if (position.Kind == JsonKind.Array && position.Count >= 3)
            {
                state.positionX = position[0].AsFloat();
                state.positionY = position[1].AsFloat(1f);
                state.positionZ = position[2].AsFloat();
            }

            state.yaw = json.GetFloat("yaw", 180f);
            state.pitch = json.GetFloat("pitch");
            state.stamina01 = json.GetFloat("stamina", 1f);
            state.warmth01 = json.GetFloat("warmth", 1f);
            state.flashlightBattery01 = json.GetFloat("battery", 1f);
            state.flashlightOn = json.GetBool("flashlightOn");
            state.crouching = json.GetBool("crouch");
            state.carriedItemCount = json.GetInt("carried");
            return state;
        }
    }

    [Serializable]
    public sealed class NarrativeSaveState
    {
        public string chapterId = "ch01";
        public string zoneId = "z1_highway";
        public string currentNodeId = string.Empty;
        public List<string> flags = new List<string>(16);
        public List<string> discoveredClues = new List<string>(16);
        public List<string> heardRadioBroadcasts = new List<string>(8);
        public List<string> visitedZones = new List<string>(8);
        public List<string> triggeredScares = new List<string>(8);

        public JsonValue ToJson()
        {
            var json = JsonValue.NewObject()
                .Set("chapter", chapterId)
                .Set("zone", zoneId)
                .Set("node", currentNodeId);
            json.Set("flags", ToArray(flags));
            json.Set("clues", ToArray(discoveredClues));
            json.Set("radio", ToArray(heardRadioBroadcasts));
            json.Set("zones", ToArray(visitedZones));
            json.Set("scares", ToArray(triggeredScares));
            return json;
        }

        public static NarrativeSaveState FromJson(JsonValue json)
        {
            var state = new NarrativeSaveState();
            if (json == null || json.Kind != JsonKind.Object) return state;
            state.chapterId = json.GetString("chapter", "ch01");
            state.zoneId = json.GetString("zone", "z1_highway");
            state.currentNodeId = json.GetString("node");
            ReadInto(json["flags"], state.flags);
            ReadInto(json["clues"], state.discoveredClues);
            ReadInto(json["radio"], state.heardRadioBroadcasts);
            ReadInto(json["zones"], state.visitedZones);
            ReadInto(json["scares"], state.triggeredScares);
            return state;
        }

        public bool HasFlag(string flag) => !string.IsNullOrEmpty(flag) && flags.Contains(flag);
        public bool HasClue(string clue) => !string.IsNullOrEmpty(clue) && discoveredClues.Contains(clue);

        public bool AddFlag(string flag)
        {
            if (string.IsNullOrEmpty(flag) || flags.Contains(flag)) return false;
            flags.Add(flag);
            return true;
        }

        public bool AddClue(string clue)
        {
            if (string.IsNullOrEmpty(clue) || discoveredClues.Contains(clue)) return false;
            discoveredClues.Add(clue);
            return true;
        }

        static JsonValue ToArray(List<string> values)
        {
            var array = JsonValue.NewArray();
            for (var i = 0; i < values.Count; i++) array.Add(JsonValue.Of(values[i]));
            return array;
        }

        static void ReadInto(JsonValue array, List<string> target)
        {
            target.Clear();
            if (array.Kind != JsonKind.Array) return;
            for (var i = 0; i < array.Count; i++)
            {
                var value = array[i].AsString();
                if (!string.IsNullOrEmpty(value) && !target.Contains(value)) target.Add(value);
            }
        }
    }

    /// <summary>
    /// Root save document. The envelope (version, checksum, savedAt) is written by the store; this
    /// type owns only gameplay state so schema migration stays readable.
    /// </summary>
    [Serializable]
    public sealed class SaveGameData
    {
        public const int CurrentVersion = 2;
        public const int MinimumSupportedVersion = 1;

        public int version = CurrentVersion;
        public long createdUnixSeconds;
        public long savedAtUnixSeconds;
        public string gameVersion = string.Empty;
        public string buildGuid = string.Empty;
        public float playtimeSeconds;
        public SaveSlotKind slotKind = SaveSlotKind.Manual;
        public string saveReason = "manual";

        public PlayerSaveState player = new PlayerSaveState();
        public NarrativeSaveState narrative = new NarrativeSaveState();
        public CheckpointState checkpoint = new CheckpointState();

        public readonly List<string> inventoryItems = new List<string>(8);
        public readonly List<string> openContainers = new List<string>(8);

        public JsonValue ToJson()
        {
            var json = JsonValue.NewObject();
            json.Set("version", version);
            json.Set("created", createdUnixSeconds);
            json.Set("savedAt", savedAtUnixSeconds);
            json.Set("gameVersion", gameVersion ?? string.Empty);
            json.Set("buildGuid", buildGuid ?? string.Empty);
            json.Set("playtime", playtimeSeconds);
            json.Set("slotKind", (int)slotKind);
            json.Set("reason", saveReason ?? string.Empty);
            json.Set("player", player.ToJson());
            json.Set("narrative", narrative.ToJson());
            json.Set("checkpoint", checkpoint.ToJson());

            var inventory = JsonValue.NewArray();
            for (var i = 0; i < inventoryItems.Count; i++) inventory.Add(JsonValue.Of(inventoryItems[i]));
            json.Set("inventory", inventory);

            var containers = JsonValue.NewArray();
            for (var i = 0; i < openContainers.Count; i++) containers.Add(JsonValue.Of(openContainers[i]));
            json.Set("containers", containers);
            return json;
        }

        public static SaveGameData FromJson(JsonValue json)
        {
            var data = new SaveGameData();
            if (json == null || json.Kind != JsonKind.Object) return data;

            data.version = json.GetInt("version", MinimumSupportedVersion);
            data.createdUnixSeconds = json.GetLong("created");
            data.savedAtUnixSeconds = json.GetLong("savedAt");
            data.gameVersion = json.GetString("gameVersion");
            data.buildGuid = json.GetString("buildGuid");
            data.playtimeSeconds = json.GetFloat("playtime");
            // The fallback mirrors the field initialiser (`slotKind = SaveSlotKind.Manual`): a save
            // written before the key existed loads as a manual slot. The bare `SlotKind` this
            // replaced does not resolve anywhere in the project and would not compile.
            data.slotKind = (SaveSlotKind)json.GetInt("slotKind", (int)SaveSlotKind.Manual);
            data.saveReason = json.GetString("reason", "load");
            data.player = PlayerSaveState.FromJson(json["player"]);
            data.narrative = NarrativeSaveState.FromJson(json["narrative"]);
            data.checkpoint = CheckpointState.FromJson(json["checkpoint"]);

            ReadList(json["inventory"], data.inventoryItems);
            ReadList(json["containers"], data.openContainers);

            if (data.createdUnixSeconds <= 0) data.createdUnixSeconds = data.savedAtUnixSeconds;
            return data;
        }

        /// <summary>
        /// Forward-migration entry point. Returns false for saves from a newer schema, which the UI
        /// must surface as "save from a newer version" instead of silently loading garbage.
        /// </summary>
        public static bool TryMigrate(JsonValue json, out SaveGameData data, out string error)
        {
            data = null;
            error = null;

            if (json == null || json.Kind != JsonKind.Object)
            {
                error = "Save payload is not a JSON object.";
                return false;
            }

            var version = json.GetInt("version", 0);
            if (version <= 0)
            {
                error = "Save payload has no schema version.";
                return false;
            }

            if (version > CurrentVersion)
            {
                error = $"Save schema v{version} is newer than supported v{CurrentVersion}.";
                return false;
            }

            if (version < MinimumSupportedVersion)
            {
                error = $"Save schema v{version} is below the supported minimum v{MinimumSupportedVersion}.";
                return false;
            }

            data = FromJson(json);

            if (version == 1)
            {
                // v1 had no slot kind or checkpoint block; manual is the safest interpretation and the
                // checkpoint falls back to the player position so loading never spawns at the origin.
                data.slotKind = SaveSlotKind.Manual;
                if (string.IsNullOrEmpty(data.checkpoint.checkpointId))
                {
                    data.checkpoint.positionX = data.player.positionX;
                    data.checkpoint.positionY = data.player.positionY;
                    data.checkpoint.positionZ = data.player.positionZ;
                    data.checkpoint.yaw = data.player.yaw;
                    data.checkpoint.zoneId = data.narrative.zoneId;
                }
            }

            data.version = CurrentVersion;
            return true;
        }

        static void ReadList(JsonValue array, List<string> target)
        {
            target.Clear();
            if (array.Kind != JsonKind.Array) return;
            for (var i = 0; i < array.Count; i++)
            {
                var value = array[i].AsString();
                if (!string.IsNullOrEmpty(value)) target.Add(value);
            }
        }

        public SaveGameData Clone() => FromJson(ToJson());
    }
}
