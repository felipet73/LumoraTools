using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Globalization;
using Lumora.Structures;
using ETABSv1;

namespace LumoraETABS
{
    internal partial class Frames
    {
        public ForcePoint[] ReadForces(Member[] members)
        {
            if (!m.GetModelIsLocked()) throw new InvalidDataException("Calcula y bloquea la copia de ETABS antes de leer resultados.");
            var rows = new List<ForcePoint>();
            double mm = Millimetres(), force = LoadScale(mm) * mm / 1000, moment = force * mm / 1000;
            foreach (var row in members)
            {
                string[] objects = null, elements = null, cases = null, types = null;
                double[] stations = null, local = null, steps = null, p = null, y = null, z = null, t = null, my = null, mz = null;
                int n = 0;
                // Keep the user's selected output cases and combinations. Never run analysis here.
                Check(m.Results.FrameForce(row.name, eItemTypeElm.ObjectElm, ref n, ref objects, ref stations,
                    ref elements, ref local, ref cases, ref types, ref steps, ref p, ref y, ref z, ref t, ref my, ref mz));
                if (n > 5000 - rows.Count) throw new InvalidDataException("Reduce las barras o los casos de salida en ETABS.");
                double length = Member.Length(Member.Sub(row.end, row.start));
                for (int i = 0; i < n; i++)
                {
                    double x = stations[i] * mm / length;
                    if (objects[i] != row.name || !(x >= -1e-7 && x <= 1.0000001) || !(Math.Abs(steps[i]) < 1e20))
                        throw new InvalidDataException("Estación o paso de ETABS incompatible.");
                    rows.Add(new ForcePoint
                    {
                        id = row.id,
                        caseName = cases[i],
                        station = Math.Min(1, Math.Max(0, x)),
                        step = string.Format(CultureInfo.InvariantCulture, "{0} {1:R} · {2} · {3} mm · {4}", types[i], steps[i], elements[i], local[i] * mm, i + 1).Trim(),
                        values = new double?[] { p[i] * force, y[i] * force, z[i] * force, t[i] * moment, my[i] * moment, mz[i] * moment }
                    });
                }
            }
            return rows.ToArray();
        }
    }
}
