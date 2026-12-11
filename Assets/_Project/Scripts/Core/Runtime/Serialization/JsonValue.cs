// Chhalawa.Core — dependency-free JSON DOM used by saves, settings and content manifests.
// Culture-invariant parsing/serialisation, deterministic key order, no reflection, no allocations
// beyond the parsed tree, and no Unity editor dependency so every assembly (and the gate tool) can use it.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace Chhalawa.Core.Serialization
{
    public enum JsonKind
    {
        Null = 0,
        Bool = 1,
        Number = 2,
        String = 3,
        Array = 4,
        Object = 5
    }

    /// <summary>Minimal JSON value. Objects preserve insertion order so diffs stay readable.</summary>
    public sealed class JsonValue
    {
        JsonKind _kind;
        bool _bool;
        double _number;
        string _string;
        List<JsonValue> _array;
        List<KeyValuePair<string, JsonValue>> _object;

        public JsonKind Kind => _kind;
        public bool IsNull => _kind == JsonKind.Null;

        public static JsonValue Null() => new JsonValue { _kind = JsonKind.Null };
        public static JsonValue Of(bool value) => new JsonValue { _kind = JsonKind.Bool, _bool = value };
        public static JsonValue Of(double value) => new JsonValue { _kind = JsonKind.Number, _number = value };
        public static JsonValue Of(float value) => Of((double)value);
        public static JsonValue Of(int value) => Of((double)value);
        public static JsonValue Of(long value) => Of((double)value);
        public static JsonValue Of(string value) => value == null
            ? Null()
            : new JsonValue { _kind = JsonKind.String, _string = value };

        public static JsonValue NewObject() => new JsonValue
        {
            _kind = JsonKind.Object,
            _object = new List<KeyValuePair<string, JsonValue>>(8)
        };

        public static JsonValue NewArray() => new JsonValue
        {
            _kind = JsonKind.Array,
            _array = new List<JsonValue>(4)
        };

        public JsonValue Set(string key, JsonValue value)
        {
            if (_kind != JsonKind.Object) throw new InvalidOperationException("Set() requires an object JsonValue.");
            if (string.IsNullOrEmpty(key)) throw new ArgumentException("Key must not be empty.", nameof(key));
            var actual = value ?? Null();
            for (var i = 0; i < _object.Count; i++)
            {
                if (_object[i].Key != key) continue;
                _object[i] = new KeyValuePair<string, JsonValue>(key, actual);
                return this;
            }
            _object.Add(new KeyValuePair<string, JsonValue>(key, actual));
            return this;
        }

        public JsonValue Set(string key, string value) => Set(key, Of(value));
        public JsonValue Set(string key, bool value) => Set(key, Of(value));
        public JsonValue Set(string key, int value) => Set(key, Of(value));
        public JsonValue Set(string key, long value) => Set(key, Of(value));
        public JsonValue Set(string key, float value) => Set(key, Of(value));

        public JsonValue Add(JsonValue value)
        {
            if (_kind != JsonKind.Array) throw new InvalidOperationException("Add() requires an array JsonValue.");
            _array.Add(value ?? Null());
            return this;
        }

        public bool TryGet(string key, out JsonValue value)
        {
            if (_kind == JsonKind.Object)
            {
                for (var i = 0; i < _object.Count; i++)
                {
                    if (_object[i].Key != key) continue;
                    value = _object[i].Value;
                    return true;
                }
            }

            value = null;
            return false;
        }

        public bool Has(string key) => TryGet(key, out _);
        public int Count => _kind == JsonKind.Array ? _array.Count : _kind == JsonKind.Object ? _object.Count : 0;
        public JsonValue this[int index] => _kind == JsonKind.Array && index >= 0 && index < _array.Count
            ? _array[index]
            : Null();
        public JsonValue this[string key] => TryGet(key, out var value) ? value : Null();
        public IReadOnlyList<JsonValue> Items => _array;
        public IReadOnlyList<KeyValuePair<string, JsonValue>> Members => _object;

        public string AsString(string fallback = "") =>
            _kind == JsonKind.String ? _string : _kind == JsonKind.Number
                ? _number.ToString("R", CultureInfo.InvariantCulture)
                : fallback;

        public bool AsBool(bool fallback = false) => _kind switch
        {
            JsonKind.Bool => _bool,
            JsonKind.Number => Math.Abs(_number) > double.Epsilon,
            _ => fallback
        };

        public int AsInt(int fallback = 0) => _kind == JsonKind.Number && !double.IsNaN(_number)
            ? (int)Math.Round(_number, MidpointRounding.AwayFromZero)
            : _kind == JsonKind.Bool ? (_bool ? 1 : 0) : fallback;

        public long AsLong(long fallback = 0) => _kind == JsonKind.Number ? (long)Math.Round(_number) : fallback;

        public float AsFloat(float fallback = 0f) =>
            _kind == JsonKind.Number && !double.IsNaN(_number) && !double.IsInfinity(_number)
                ? (float)_number
                : fallback;

        public double AsDouble(double fallback = 0.0) => _kind == JsonKind.Number ? _number : fallback;

        public string GetString(string key, string fallback = "") => this[key].AsString(fallback);
        public bool GetBool(string key, bool fallback = false) => this[key].AsBool(fallback);
        public int GetInt(string key, int fallback = 0) => this[key].AsInt(fallback);
        public long GetLong(string key, long fallback = 0) => this[key].AsLong(fallback);
        public float GetFloat(string key, float fallback = 0f) => this[key].AsFloat(fallback);

        public JsonValue SetIfChanged(string key, string value, string fallback)
            => Set(key, value ?? fallback);

        // ── Serialisation ───────────────────────────────────────────────────────────────────────

        public string ToJson(bool indented = false) => JsonSerializer.Serialize(this, indented);

        public static JsonValue Parse(string json)
        {
            if (json == null) throw new JsonParseException("JSON input was null.");
            return new JsonParser(json).ParseDocument();
        }

        public static bool TryParse(string json, out JsonValue value, out string error)
        {
            try
            {
                value = Parse(json);
                error = null;
                return true;
            }
            catch (JsonParseException exception)
            {
                value = null;
                error = exception.Message;
                return false;
            }
        }

        public override string ToString() => ToJson(false);
    }

    public sealed class JsonParseException : Exception
    {
        public JsonParseException(string message) : base(message) { }
    }

    public static class JsonSerializer
    {
        public static string Serialize(JsonValue value, bool indented = false)
        {
            var builder = new StringBuilder(256);
            Write(builder, value ?? JsonValue.Null(), indented, 0);
            return builder.ToString();
        }

        static void Write(StringBuilder builder, JsonValue value, bool indented, int depth)
        {
            switch (value.Kind)
            {
                case JsonKind.Null:
                    builder.Append("null");
                    return;
                case JsonKind.Bool:
                    builder.Append(value.AsBool() ? "true" : "false");
                    return;
                case JsonKind.Number:
                    WriteNumber(builder, value.AsDouble());
                    return;
                case JsonKind.String:
                    WriteString(builder, value.AsString());
                    return;
                case JsonKind.Array:
                    WriteArray(builder, value, indented, depth);
                    return;
                case JsonKind.Object:
                    WriteObject(builder, value, indented, depth);
                    return;
                default:
                    builder.Append("null");
                    return;
            }
        }

        static void WriteNumber(StringBuilder builder, double number)
        {
            if (double.IsNaN(number) || double.IsInfinity(number)) { builder.Append('0'); return; }
            if (Math.Abs(number - Math.Round(number)) < double.Epsilon && Math.Abs(number) < 1e15)
                builder.Append(((long)Math.Round(number)).ToString(CultureInfo.InvariantCulture));
            else
                builder.Append(number.ToString("R", CultureInfo.InvariantCulture));
        }

        static void WriteArray(StringBuilder builder, JsonValue value, bool indented, int depth)
        {
            builder.Append('[');
            var items = value.Items;
            for (var i = 0; i < items.Count; i++)
            {
                if (i > 0) builder.Append(',');
                if (indented) NewLine(builder, depth + 1);
                Write(builder, items[i], indented, depth + 1);
            }
            if (indented && items.Count > 0) NewLine(builder, depth);
            builder.Append(']');
        }

        static void WriteObject(StringBuilder builder, JsonValue value, bool indented, int depth)
        {
            builder.Append('{');
            var members = value.Members;
            for (var i = 0; i < members.Count; i++)
            {
                if (i > 0) builder.Append(',');
                if (indented) NewLine(builder, depth + 1);
                WriteString(builder, members[i].Key);
                builder.Append(indented ? ": " : ":");
                Write(builder, members[i].Value, indented, depth + 1);
            }
            if (indented && members.Count > 0) NewLine(builder, depth);
            builder.Append('}');
        }

        static void NewLine(StringBuilder builder, int depth)
        {
            builder.Append('\n');
            for (var i = 0; i < depth; i++) builder.Append("  ");
        }

        static void WriteString(StringBuilder builder, string text)
        {
            builder.Append('"');
            for (var i = 0; i < text.Length; i++)
            {
                var character = text[i];
                switch (character)
                {
                    case '"': builder.Append("\\\""); break;
                    case '\\': builder.Append("\\\\"); break;
                    case '\n': builder.Append("\\n"); break;
                    case '\r': builder.Append("\\r"); break;
                    case '\t': builder.Append("\\t"); break;
                    case '\b': builder.Append("\\b"); break;
                    case '\f': builder.Append("\\f"); break;
                    default:
                        if (character < ' ')
                            builder.Append("\\u").Append(((int)character).ToString("x4", CultureInfo.InvariantCulture));
                        else
                            builder.Append(character);
                        break;
                }
            }
            builder.Append('"');
        }
    }

    sealed class JsonParser
    {
        const int MaxDepth = 64;

        readonly string _text;
        int _index;

        public JsonParser(string text)
        {
            _text = text;
            _index = 0;
        }

        public JsonValue ParseDocument()
        {
            SkipWhitespace();
            var value = ParseValue(0);
            SkipWhitespace();
            if (_index < _text.Length)
                throw Error("Trailing characters after JSON document");
            return value;
        }

        JsonValue ParseValue(int depth)
        {
            if (depth > MaxDepth) throw Error("JSON nesting depth exceeded");
            SkipWhitespace();
            if (_index >= _text.Length) throw Error("Unexpected end of JSON");

            var character = _text[_index];
            switch (character)
            {
                case '{': return ParseObject(depth);
                case '[': return ParseArray(depth);
                case '"': return JsonValue.Of(ParseString());
                case 't': Expect("true"); return JsonValue.Of(true);
                case 'f': Expect("false"); return JsonValue.Of(false);
                case 'n': Expect("null"); return JsonValue.Null();
                default:
                    if (character == '-' || (character >= '0' && character <= '9')) return ParseNumber();
                    throw Error($"Unexpected character '{character}'");
            }
        }

        JsonValue ParseObject(int depth)
        {
            _index++; // '{'
            var result = JsonValue.NewObject();
            SkipWhitespace();
            if (Peek() == '}') { _index++; return result; }

            while (true)
            {
                SkipWhitespace();
                if (Peek() != '"') throw Error("Expected property name");
                var key = ParseString();
                SkipWhitespace();
                if (Peek() != ':') throw Error("Expected ':' after property name");
                _index++;
                result.Set(key, ParseValue(depth + 1));
                SkipWhitespace();
                var next = Peek();
                if (next == ',') { _index++; continue; }
                if (next == '}') { _index++; return result; }
                throw Error("Expected ',' or '}' in object");
            }
        }

        JsonValue ParseArray(int depth)
        {
            _index++; // '['
            var result = JsonValue.NewArray();
            SkipWhitespace();
            if (Peek() == ']') { _index++; return result; }

            while (true)
            {
                result.Add(ParseValue(depth + 1));
                SkipWhitespace();
                var next = Peek();
                if (next == ',') { _index++; continue; }
                if (next == ']') { _index++; return result; }
                throw Error("Expected ',' or ']' in array");
            }
        }

        JsonValue ParseNumber()
        {
            var start = _index;
            if (Peek() == '-') _index++;
            while (_index < _text.Length)
            {
                var character = _text[_index];
                if ((character >= '0' && character <= '9') || character == '.' || character == 'e' ||
                    character == 'E' || character == '+' || character == '-')
                {
                    _index++;
                    continue;
                }
                break;
            }

            var slice = _text.Substring(start, _index - start);
            if (!double.TryParse(slice, NumberStyles.Float, CultureInfo.InvariantCulture, out var number))
                throw Error($"Malformed number '{slice}'");
            return JsonValue.Of(number);
        }

        string ParseString()
        {
            _index++; // opening quote
            var builder = new StringBuilder(32);
            while (true)
            {
                if (_index >= _text.Length) throw Error("Unterminated string");
                var character = _text[_index++];
                if (character == '"') return builder.ToString();
                if (character != '\\') { builder.Append(character); continue; }

                if (_index >= _text.Length) throw Error("Unterminated escape sequence");
                var escape = _text[_index++];
                switch (escape)
                {
                    case '"': builder.Append('"'); break;
                    case '\\': builder.Append('\\'); break;
                    case '/': builder.Append('/'); break;
                    case 'b': builder.Append('\b'); break;
                    case 'f': builder.Append('\f'); break;
                    case 'n': builder.Append('\n'); break;
                    case 'r': builder.Append('\r'); break;
                    case 't': builder.Append('\t'); break;
                    case 'u':
                        if (_index + 4 > _text.Length) throw Error("Truncated unicode escape");
                        var hex = _text.Substring(_index, 4);
                        if (!int.TryParse(hex, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var code))
                            throw Error($"Invalid unicode escape '{hex}'");
                        builder.Append((char)code);
                        _index += 4;
                        break;
                    default: throw Error($"Invalid escape '\\{escape}'");
                }
            }
        }

        void Expect(string literal)
        {
            if (_index + literal.Length > _text.Length ||
                string.CompareOrdinal(_text, _index, literal, 0, literal.Length) != 0)
                throw Error($"Expected '{literal}'");
            _index += literal.Length;
        }

        char Peek() => _index < _text.Length ? _text[_index] : '\0';

        void SkipWhitespace()
        {
            while (_index < _text.Length)
            {
                var character = _text[_index];
                if (character == ' ' || character == '\t' || character == '\n' || character == '\r') _index++;
                else break;
            }
        }

        JsonParseException Error(string message) => new JsonParseException($"{message} at character {_index}.");
    }
}
