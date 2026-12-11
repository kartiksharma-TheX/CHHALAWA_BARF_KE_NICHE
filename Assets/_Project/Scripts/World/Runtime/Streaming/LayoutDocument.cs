// Chhalawa.World — typed reader for the authored layout documents produced by Tools/layout/design_level.py.
using System;
using System.Collections.Generic;
using Chhalawa.Core;
using Chhalawa.Core.Serialization;
using UnityEngine;

namespace Chhalawa.World.Streaming
{
    public readonly struct PlacedObject
    {
        public PlacedObject(string asset, string name, Vector3 position, Vector3 rotation, Vector3 scale,
            string[] lodGroup, float[] lodScreenHeights)
        {
            Asset = asset;
            Name = name;
            Position = position;
            Rotation = rotation;
            Scale = scale;
            LodGroup = lodGroup;
            LodScreenHeights = lodScreenHeights;
        }

        public readonly string Asset;
        public readonly string Name;
        public readonly Vector3 Position;
        public readonly Vector3 Rotation;
        public readonly Vector3 Scale;
        public readonly string[] LodGroup;
        public readonly float[] LodScreenHeights;
        public bool HasLods => LodGroup != null && LodGroup.Length > 1;
    }

    public readonly struct PlacedLight
    {
        public PlacedLight(string name, string kind, Vector3 position, Vector3 rotation, Color color,
            float intensity, float range, bool shadows)
        {
            Name = name;
            Kind = kind;
            Position = position;
            Rotation = rotation;
            Color = color;
            Intensity = intensity;
            Range = range;
            Shadows = shadows;
        }

        public readonly string Name;
        public readonly string Kind;
        public readonly Vector3 Position;
        public readonly Vector3 Rotation;
        public readonly Color Color;
        public readonly float Intensity;
        public readonly float Range;
        public readonly bool Shadows;
    }

    /// <summary>One authored trigger volume. Kind selects the runtime behaviour installed in the scene.</summary>
    public sealed class PlacedTrigger
    {
        public string Id;
        public string TriggerKind;
        public Vector3 Position;
        public Vector3 Size;
        public readonly Dictionary<string, string> Fields = new Dictionary<string, string>(8);
    }

    /// <summary>A single zone layout: what to place, where, and with which behaviours.</summary>
    public sealed class ZoneLayout
    {
        public string ZoneId;
        public string DisplayNameKey;
        public string SceneName;
        public string ChapterId;
        public Vector3 SpawnPosition;
        public float SpawnYaw;
        public string WeatherPreset = "FirstSnow";
        public float WindIntensity = 0.4f;
        public float VisibilityMeters = 45f;
        public string AmbienceProfileId;
        public string ReverbZone;
        public readonly List<PlacedObject> Objects = new List<PlacedObject>(64);
        public readonly List<PlacedLight> Lights = new List<PlacedLight>(8);
        public readonly List<PlacedTrigger> Triggers = new List<PlacedTrigger>(8);
        public readonly List<JsonValue> Interactions = new List<JsonValue>(8);
        public JsonValue Raw;

        public static ZoneLayout Empty(string zoneId = "unloaded") => new ZoneLayout
        {
            ZoneId = zoneId,
            DisplayNameKey = zoneId,
            SceneName = zoneId,
            ChapterId = "ch01"
        };
    }

    public static class LayoutParser
    {
        /// <summary>Parses a zone layout JSON document. Returns null and reports an error when malformed.</summary>
        public static ZoneLayout Parse(string json, out string error)
        {
            error = null;
            if (!JsonValue.TryParse(json, out var root, out var parseError))
            {
                error = parseError;
                return null;
            }

            if (root.Kind != JsonKind.Object)
            {
                error = "Layout document root is not an object.";
                return null;
            }

            var layout = new ZoneLayout
            {
                ZoneId = root.GetString("zoneId"),
                DisplayNameKey = root.GetString("displayNameKey"),
                SceneName = root.GetString("scene"),
                ChapterId = root.GetString("chapter", "ch01"),
                Raw = root
            };

            if (string.IsNullOrEmpty(layout.ZoneId))
            {
                error = "Layout document is missing 'zoneId'.";
                return null;
            }

            var spawn = root["spawn"];
            if (spawn.Kind == JsonKind.Object)
            {
                layout.SpawnPosition = ReadVector(spawn["position"], Vector3.zero);
                layout.SpawnYaw = spawn.GetFloat("yaw", 180f);
            }

            var weather = root["weather"];
            if (weather.Kind == JsonKind.Object)
            {
                layout.WeatherPreset = weather.GetString("preset", "FirstSnow");
                layout.WindIntensity = weather.GetFloat("windIntensity", 0.4f);
                layout.VisibilityMeters = weather.GetFloat("visibilityMeters", 45f);
            }

            var audio = root["audioIdentity"];
            if (audio.Kind == JsonKind.Object)
            {
                layout.AmbienceProfileId = audio.GetString("ambience");
                layout.ReverbZone = audio.GetString("reverb");
            }

            foreach (var member in root["objects"].Items)
            {
                if (member.Kind != JsonKind.Object) continue;
                var lodGroup = ReadStringArray(member["lodGroup"]);
                var lodHeights = ReadFloatArray(member["lodScreenHeights"]);
                layout.Objects.Add(new PlacedObject(
                    member.GetString("asset"),
                    member.GetString("name", member.GetString("asset")),
                    ReadVector(member["position"], Vector3.zero),
                    ReadVector(member["rotation"], Vector3.zero),
                    ReadVector(member["scale"], Vector3.one),
                    lodGroup,
                    lodHeights));
            }

            foreach (var member in root["lights"].Items)
            {
                if (member.Kind != JsonKind.Object) continue;
                layout.Lights.Add(new PlacedLight(
                    member.GetString("name"),
                    member.GetString("type", "Point"),
                    ReadVector(member["position"], Vector3.zero),
                    ReadVector(member["rotation"], Vector3.zero),
                    ReadColor(member["color"], Color.white),
                    member.GetFloat("intensity", 1f),
                    member.GetFloat("range", 8f),
                    member.GetString("shadows", "Soft") != "None"));
            }

            foreach (var member in root["triggers"].Items)
            {
                if (member.Kind != JsonKind.Object) continue;
                var placed = new PlacedTrigger
                {
                    Id = member.GetString("id"),
                    TriggerKind = member.GetString("triggerKind", "NarrativeBeat"),
                    Position = ReadVector(member["position"], Vector3.zero),
                    Size = ReadVector(member["size"], Vector3.one)
                };

                // Any extra string/number fields are passed through for the trigger behaviour.
                foreach (var field in member.Members)
                {
                    if (field.Key is "kind" or "name" or "id" or "triggerKind" or "position" or "size") continue;
                    placed.Fields[field.Key] = field.Value.AsString();
                }

                layout.Triggers.Add(placed);
            }

            foreach (var member in root["interactions"].Items)
                if (member.Kind == JsonKind.Object)
                    layout.Interactions.Add(member);

            if (layout.Objects.Count == 0)
                GameLog.Warn(GameLog.Channel.World, $"Layout '{layout.ZoneId}' contains no objects.");

            return layout;
        }

        static Vector3 ReadVector(JsonValue value, Vector3 fallback)
        {
            if (value.Kind != JsonKind.Array || value.Count < 3) return fallback;
            return new Vector3(value[0].AsFloat(fallback.x), value[1].AsFloat(fallback.y), value[2].AsFloat(fallback.z));
        }

        static Color ReadColor(JsonValue value, Color fallback)
        {
            if (value.Kind != JsonKind.Array || value.Count < 3) return fallback;
            return new Color(
                value[0].AsFloat(fallback.r), value[1].AsFloat(fallback.g), value[2].AsFloat(fallback.b),
                value.Count > 3 ? value[3].AsFloat(1f) : 1f);
        }

        static string[] ReadStringArray(JsonValue value)
        {
            if (value.Kind != JsonKind.Array) return null;
            var result = new string[value.Count];
            for (var i = 0; i < value.Count; i++) result[i] = value[i].AsString();
            return result;
        }

        static float[] ReadFloatArray(JsonValue value)
        {
            if (value.Kind != JsonKind.Array) return null;
            var result = new float[value.Count];
            for (var i = 0; i < value.Count; i++) result[i] = value[i].AsFloat();
            return result;
        }
    }
}
