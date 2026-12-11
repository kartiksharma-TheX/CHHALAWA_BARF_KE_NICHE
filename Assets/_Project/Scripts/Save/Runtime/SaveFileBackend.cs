// Chhalawa.Save — atomic file writes, checksums, backups and corruption quarantine.
using System;
using System.IO;
using System.Text;
using Chhalawa.Core;

namespace Chhalawa.Save
{
    /// <summary>Storage abstraction so save logic is unit-testable without touching disk.</summary>
    public interface ISaveBackend
    {
        bool Exists(string logicalName);
        string ReadAllText(string logicalName);
        void WriteAllTextAtomic(string logicalName, string contents);
        void Move(string fromLogicalName, string toLogicalName);
        void Delete(string logicalName);
        string[] ListFiles(string prefix);
    }

    /// <summary>
    /// Disk backend. Writes go to a <c>.tmp</c> file, are flushed, then rotated onto the live file so a
    /// power loss during write can never destroy a good save. The previous good file is kept as <c>.bak</c>.
    /// </summary>
    public sealed class FileSaveBackend : ISaveBackend
    {
        readonly string _directory;

        public FileSaveBackend(string directory)
        {
            if (string.IsNullOrWhiteSpace(directory)) throw new ArgumentException("Directory required.", nameof(directory));
            _directory = directory;
            Directory.CreateDirectory(_directory);
        }

        public string Directory_ => _directory;

        public string PathFor(string logicalName) => Path.Combine(_directory, logicalName);

        public bool Exists(string logicalName) => File.Exists(PathFor(logicalName));

        public string ReadAllText(string logicalName)
        {
            var path = PathFor(logicalName);
            if (!File.Exists(path)) throw new FileNotFoundException($"Save file '{logicalName}' was not found.", path);
            return File.ReadAllText(path, Encoding.UTF8);
        }

        public void WriteAllTextAtomic(string logicalName, string contents)
        {
            var finalPath = PathFor(logicalName);
            var tempPath = finalPath + ".tmp";
            var backupPath = finalPath + ".bak";

            var bytes = new UTF8Encoding(false).GetBytes(contents ?? string.Empty);
            using (var stream = new FileStream(tempPath, FileMode.Create, FileAccess.Write, FileShare.None, 4096, FileOptions.WriteThrough))
            {
                stream.Write(bytes, 0, bytes.Length);
                stream.Flush(true);
            }

            if (File.Exists(finalPath))
            {
                if (File.Exists(backupPath)) File.Delete(backupPath);
                File.Replace(tempPath, finalPath, backupPath, true);
            }
            else
            {
                File.Move(tempPath, finalPath);
            }
        }

        public void Move(string fromLogicalName, string toLogicalName)
        {
            var from = PathFor(fromLogicalName);
            var to = PathFor(toLogicalName);
            if (File.Exists(to)) File.Delete(to);
            if (File.Exists(from)) File.Move(from, to);
        }

        public void Delete(string logicalName)
        {
            var path = PathFor(logicalName);
            if (File.Exists(path)) File.Delete(path);
        }

        public string[] ListFiles(string prefix)
        {
            if (!Directory.Exists(_directory)) return Array.Empty<string>();
            var files = Directory.GetFiles(_directory, prefix + "*", SearchOption.TopDirectoryOnly);
            for (var i = 0; i < files.Length; i++) files[i] = Path.GetFileName(files[i]);
            return files;
        }
    }

    /// <summary>In-memory backend for edit-mode tests and headless validation runs.</summary>
    public sealed class InMemorySaveBackend : ISaveBackend
    {
        readonly System.Collections.Generic.Dictionary<string, string> _files =
            new System.Collections.Generic.Dictionary<string, string>(StringComparer.Ordinal);

        public int WriteCount { get; private set; }

        /// <summary>When set, the next write throws to exercise the failure path.</summary>
        public bool FailNextWrite { get; set; }

        public bool Exists(string logicalName) => _files.ContainsKey(logicalName);

        public string ReadAllText(string logicalName) =>
            _files.TryGetValue(logicalName, out var contents)
                ? contents
                : throw new FileNotFoundException($"Save file '{logicalName}' was not found.");

        public void WriteAllTextAtomic(string logicalName, string contents)
        {
            if (FailNextWrite)
            {
                FailNextWrite = false;
                throw new IOException("Simulated write failure.");
            }

            _files[logicalName] = contents;
            WriteCount++;
        }

        public void Move(string fromLogicalName, string toLogicalName)
        {
            if (!_files.TryGetValue(fromLogicalName, out var contents)) return;
            _files[toLogicalName] = contents;
            _files.Remove(fromLogicalName);
        }

        public void Delete(string logicalName) => _files.Remove(logicalName);

        public string[] ListFiles(string prefix)
        {
            var results = new System.Collections.Generic.List<string>();
            foreach (var key in _files.Keys)
                if (key.StartsWith(prefix, StringComparison.Ordinal))
                    results.Add(key);
            results.Sort(StringComparer.Ordinal);
            return results.ToArray();
        }

        public void Seed(string logicalName, string contents) => _files[logicalName] = contents;
    }

    /// <summary>
    /// Wraps a backend with the on-disk envelope: magic header, schema version, payload length and a
    /// FNV-1a 64 checksum. Detects truncation and bit rot before the payload ever reaches gameplay code.
    /// </summary>
    public static class SaveEnvelope
    {
        public const string Magic = "CBLSAVE";
        const char Separator = '\n';

        public static string Wrap(string payload, int schemaVersion)
        {
            var body = payload ?? string.Empty;
            var checksum = Checksum(body);
            var builder = new StringBuilder(body.Length + 96);
            builder.Append(Magic).Append(Separator);
            builder.Append("v=").Append(schemaVersion).Append(Separator);
            builder.Append("len=").Append(Encoding.UTF8.GetByteCount(body)).Append(Separator);
            builder.Append("sum=").Append(checksum.ToString("x16", System.Globalization.CultureInfo.InvariantCulture)).Append(Separator);
            builder.Append(Separator);
            builder.Append(body);
            return builder.ToString();
        }

        public static bool TryUnwrap(string envelope, out string payload, out int schemaVersion, out string error)
        {
            payload = null;
            schemaVersion = 0;
            error = null;

            if (string.IsNullOrEmpty(envelope))
            {
                error = "Save file is empty.";
                return false;
            }

            var headerEnd = envelope.IndexOf("\n\n", StringComparison.Ordinal);
            if (headerEnd < 0)
            {
                error = "Save file header is truncated.";
                return false;
            }

            var header = envelope.Substring(0, headerEnd).Split(Separator);
            if (header.Length < 4 || header[0] != Magic)
            {
                error = "Save file magic header is invalid (not a Chhalawa save).";
                return false;
            }

            if (!int.TryParse(header[1].Substring(Math.Min(2, header[1].Length)), out schemaVersion))
            {
                error = "Save file schema version is unreadable.";
                return false;
            }

            var body = envelope.Substring(headerEnd + 2);
            var expectedLength = ParseHeaderNumber(header[2], "len=", -1);
            var expectedChecksum = ParseHeaderNumber(header[3], "sum=", 0);

            var byteLength = Encoding.UTF8.GetByteCount(body);
            if (expectedLength >= 0 && byteLength != expectedLength)
            {
                error = $"Save file is truncated or padded (expected {expectedLength} bytes, found {byteLength}).";
                return false;
            }

            var actual = Checksum(body);
            if (expectedChecksum != 0 && (ulong)expectedChecksum != actual)
            {
                error = "Save file checksum mismatch (corruption detected).";
                return false;
            }

            payload = body;
            return true;
        }

        static long ParseHeaderNumber(string header, string prefix, long fallback)
        {
            if (!header.StartsWith(prefix, StringComparison.Ordinal)) return fallback;
            var digits = header.Substring(prefix.Length);
            if (prefix == "sum=")
            {
                return ulong.TryParse(digits, System.Globalization.NumberStyles.HexNumber,
                    System.Globalization.CultureInfo.InvariantCulture, out var hex)
                    ? unchecked((long)hex)
                    : fallback;
            }

            return long.TryParse(digits, System.Globalization.NumberStyles.Integer,
                System.Globalization.CultureInfo.InvariantCulture, out var value)
                ? value
                : fallback;
        }

        /// <summary>FNV-1a 64-bit. Fast, dependency-free and adequate for corruption (not tamper) detection.</summary>
        public static ulong Checksum(string text)
        {
            const ulong offset = 14695981039346656037UL;
            const ulong prime = 1099511628211UL;
            var hash = offset;
            var bytes = Encoding.UTF8.GetBytes(text ?? string.Empty);
            for (var i = 0; i < bytes.Length; i++)
            {
                hash ^= bytes[i];
                hash *= prime;
            }
            return hash;
        }
    }
}
