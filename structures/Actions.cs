using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace Lumora.Structures
{
    public sealed class LineLoad
    {
        public string key, pattern, axis;
        public double value;
        public static void Validate(LineLoad[] rows)
        {
            if (rows == null) return;
            if (rows.Length > 64 || rows.Any(r => r == null || !Factor.Label(r.key) || !Factor.Label(r.pattern) ||
                !new[] { "Z", "G", "LX", "LY", "LZ" }.Contains(r.axis) || !(Math.Abs(r.value) <= 1e7)) ||
                rows.Select(r => r.key).Distinct(StringComparer.OrdinalIgnoreCase).Count() != rows.Length)
                throw new InvalidDataException("Carga no válida o repetida.");
        }
        public static bool Same(LineLoad[] left, LineLoad[] right, bool values = true)
        {
            var a = left ?? Array.Empty<LineLoad>();
            var b = right ?? Array.Empty<LineLoad>();
            return a.Length == b.Length && a.All(r => b.Any(x => x.key == r.key && x.pattern == r.pattern && x.axis == r.axis &&
                (!values || Math.Abs(x.value - r.value) <= 1e-7)));
        }
    }

    public sealed class Factor
    {
        public string combo, caseName;
        public double factor;
        internal static bool Label(string v) => !string.IsNullOrWhiteSpace(v) && v.Length <= 128 && !v.Any(char.IsControl);
        public static void Validate(Factor[] terms)
        {
            if (terms == null || terms.Length > 1000 || terms.Any(t => t == null || !Label(t.combo) || !Label(t.caseName) ||
               !(Math.Abs(t.factor) <= 100)) || terms.Select(t => t.combo + "\n" + t.caseName)
               .Distinct(StringComparer.OrdinalIgnoreCase).Count() != terms.Length)
                throw new InvalidDataException("Revisa las combinaciones lineales. Se admiten hasta 1000 términos sin repeticiones.");
        }
        public static void Match(Factor[] expected, Factor[] actual, bool values = true)
        {
            Validate(expected); Validate(actual);
            if (expected.Length != actual.Length || expected.Any(t => !actual.Any(x => x.combo == t.combo && x.caseName == t.caseName &&
               (!values || Math.Abs(t.factor - x.factor) <= 1e-9)))) throw new InvalidDataException("Cambiaron los casos o factores. Vuelve a comparar.");
        }
    }
    public sealed class FactorBook
    {
        public Factor[] native, blender;
        public string state;
    }

    internal static class Assignment
    {
        internal static bool AxisChanged(Member a, Member b) => Member.Length(Member.Sub(a.start, b.start)) > 0.05 || Member.Length(Member.Sub(a.end, b.end)) > 0.05;
        public static void Check(Member a, Member b, Member[] batch, string host)
        {
            a.Validate(); b.Validate();
            if (!LineLoad.Same(a.loads, b.loads, false)) throw new InvalidDataException("Solo se admite cambiar magnitudes de cargas compatibles ya asignadas.");
            bool sameSection = a.profile == b.profile && EqualSection(a.section, b.section);
            bool sameMaterial = a.material == b.material && a.overrideName == b.overrideName;
            if (sameSection && sameMaterial)
            {
                Sync.CheckAxis(a, b);
                return;
            }
            if (a.id != b.id || a.sourceGroup != b.sourceGroup || a.name != b.name || a.section == null || b.section == null || AxisChanged(a, b) ||
                Member.Length(Member.Sub(a.normal, b.normal)) > 1e-5)
                throw new InvalidDataException("Actualiza los ejes y el perfil en operaciones separadas.");
            if (!sameSection && !batch.Any(x => x.profile == b.profile && EqualSection(x.section, b.section)))
                throw new InvalidDataException("Selecciona también el perfil de referencia en " + host);
            if (!sameMaterial && (!Factor.Label(b.material) || !batch.Any(x => x.material == b.material)))
                throw new InvalidDataException("Selecciona también el material de referencia en " + host);
            if (!string.IsNullOrEmpty(b.overrideName) && (host != "ETABS" || b.overrideName != b.material))
                throw new InvalidDataException("Sustitución de material incompatible.");
        }
        static bool EqualSection(double[] a, double[] b) => a == null ? b == null : b != null && Member.Length(Member.Sub(a, b)) <= 0.001;
    }
}
