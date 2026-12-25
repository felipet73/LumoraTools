using System;
using System.IO;
using System.Linq;

namespace Lumora.Structures
{
    // Source local axes and signs are preserved. Forces in kN, moments in kN m.
    public sealed class ForcePoint
    {
        public string id, caseName, step;
        public double station;
        public double?[] values;
        public static void Check(ForcePoint[] samples, string[] ids)
        {
            if (samples == null || samples.Length == 0 || samples.Length > 5000 || samples.Any(x =>
                x == null || !ids.Contains(x.id) || !Factor.Label(x.caseName) || !Factor.Label(x.step) ||
                !(x.station >= 0 && x.station <= 1) || x.values == null || x.values.Length != 6 || x.values.All(v => !v.HasValue)
                || x.values.Any(v => v.HasValue && !(Math.Abs(v.Value) <= 1e10))))
                throw new InvalidDataException("Revisa los resultados y reduce la selección a un máximo de 5000 estaciones.");
            if (ids.Except(samples.Select(x => x.id)).Any())
                throw new InvalidDataException("Faltan resultados en una de las barras seleccionadas. Revisa casos y selección.");
        }
        public static void Match(ForcePoint[] first, ForcePoint[] second, string[] ids)
        {
            Check(first, ids); Check(second, ids);
            if (first.Length != second.Length || first.Where((p, i) => p.id != second[i].id || p.caseName != second[i].caseName ||
                p.step != second[i].step || p.station != second[i].station || !p.values.SequenceEqual(second[i].values)).Any())
                throw new InvalidDataException("Cambiaron los resultados. Vuelve a comparar.");
        }
    }
    public sealed class Reading
    {
        public string id, name, host, model, caseName, step, stamp;
        public double station;
        public double?[] values;
    }
    public sealed class ForceSheet
    {
        public string proof;
        public string[] notes;
        public Reading[] items;
    }
}
