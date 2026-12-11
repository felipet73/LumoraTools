using System;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;

namespace Lumora.Navisworks
{
    /// <summary>Checks and stores the models the panel sends to append (IFC from Blender, Revit, DWG…).</summary>
    public static class ModelFiles
    {
        /// <summary>200 MB, the Lumora Files limit for models.</summary>
        public const long MaxBytes = 200L * 1024 * 1024;

        /// <summary>Formats Navisworks reads natively or with its file readers.</summary>
        public static readonly string[] Appendable =
        {
            ".nwd", ".nwc", ".nwf", ".ifc", ".rvt", ".rfa", ".dwg", ".dxf", ".fbx", ".obj",
            ".stp", ".step", ".iges", ".igs", ".sat", ".skp", ".dgn", ".3ds",
        };

        public static bool IsAppendable(string? name) =>
            !string.IsNullOrWhiteSpace(name)
            && Appendable.Contains(Path.GetExtension(name!).ToLowerInvariant());

        /// <summary>A file name without folders or characters Windows does not accept.</summary>
        public static string SafeName(string name)
        {
            var file = name.Replace('\\', '/');
            file = file.Substring(file.LastIndexOf('/') + 1);
            file = Regex.Replace(file, "[<>:\"|?*\\x00-\\x1f]", "_").Trim().TrimEnd('.', ' ');
            if (file.Length == 0 || file.StartsWith(".", StringComparison.Ordinal)) file = "modelo" + file;
            if (file.Length > 120)
            {
                var ext = Path.GetExtension(file);
                file = file.Substring(0, 120 - ext.Length) + ext;
            }
            return file;
        }

        /// <summary>Decodes base64 refusing anything over <see cref="MaxBytes"/>.</summary>
        public static byte[] Decode(string? base64)
        {
            if (string.IsNullOrEmpty(base64)) throw new NavisException("INVALID_FILE");
            if (base64!.Length / 4L * 3 > MaxBytes + 3) throw new NavisException("FILE_TOO_LARGE");
            try
            {
                var bytes = Convert.FromBase64String(base64);
                if (bytes.Length == 0) throw new NavisException("INVALID_FILE");
                if (bytes.Length > MaxBytes) throw new NavisException("FILE_TOO_LARGE");
                return bytes;
            }
            catch (FormatException)
            {
                throw new NavisException("INVALID_FILE");
            }
        }

        /// <summary>
        /// Writes the model to <paramref name="folder"/> (a stable folder, so Navisworks can refresh it later)
        /// and returns its path. A file with the same name is replaced: sending a newer export updates it.
        /// </summary>
        public static string Store(string folder, string name, byte[] bytes)
        {
            if (!IsAppendable(name)) throw new NavisException("FORMAT_UNSUPPORTED");
            Directory.CreateDirectory(folder);
            var path = Path.Combine(folder, SafeName(name));
            var full = Path.GetFullPath(path);
            if (!full.StartsWith(Path.GetFullPath(folder), StringComparison.OrdinalIgnoreCase))
                throw new NavisException("INVALID_FILE");
            var temp = full + ".part";
            File.WriteAllBytes(temp, bytes);
            if (File.Exists(full)) File.Delete(full);
            File.Move(temp, full);
            return full;
        }
    }

    /// <summary>An error the panel shows with a known code.</summary>
    public sealed class NavisException : Exception
    {
        public NavisException(string code) : base(code) => Code = code;
        public string Code { get; }
    }
}
