using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using ETABSv1;
using Lumora.Structures;

namespace LumoraETABS
{
    internal partial class Frames
    {
        double LoadScale(double mm)
        {
            eForce force = 0; eLength length = 0; eTemperature temp = 0;
            Check(m.GetPresentUnits_2(ref force, ref length, ref temp));
            double n;
            switch (force)
            {
                case eForce.N: n = 1; break;
                case eForce.kN: n = 1000; break;
                case eForce.kgf: n = 9.80665; break;
                case eForce.tonf: n = 9806.65; break;
                case eForce.lb: n = 4.4482216152605; break;
                case eForce.kip: n = 4448.2216152605; break;
                default: throw new InvalidDataException("Unidad de fuerza desconocida.");
            }
            return n / mm; // N/mm = kN/m
        }
        LineLoad[] Loads(string name, double scale)
        {
            int n = 0;
            string[] ids = null, patterns = null, systems = null;
            int[] kinds = null, dirs = null;
            double[] a = null, b = null, x = null, y = null, p = null, q = null;
            Check(m.FrameObj.GetLoadDistributed(name, ref n, ref ids, ref patterns, ref kinds, ref systems, ref dirs, ref a, ref b, ref x, ref y, ref p, ref q, eItemType.Objects));
            var rows = new List<LineLoad>();
            if (n == 0) return rows.ToArray();
            double k = LoadScale(scale);
            // Replace=true affects the entire pattern. Never expose part of a group.
            foreach (var group in Enumerable.Range(0, n).GroupBy(i => patterns[i], StringComparer.OrdinalIgnoreCase))
            {
                int i = group.First();
                if (group.Count() != 1 || ids[i] != name || kinds[i] != 1 || !string.Equals(systems[i], "Global", StringComparison.OrdinalIgnoreCase)
                    || (dirs[i] != 6 && dirs[i] != 10) || a[i] != 0 || b[i] != 1 || p[i] != q[i]) continue;
                rows.Add(new LineLoad { key = patterns[i], pattern = patterns[i], axis = dirs[i] == 6 ? "Z" : "G", value = p[i] * k });
            }
            return rows.ToArray();
        }
        void Assign(Member before, Member row, double mm)
        {
            if (before.profile != row.profile)
                Check(m.FrameObj.SetSection(row.name, row.profile, eItemType.Objects, 0, 0));
            if (before.overrideName != row.overrideName || before.profile != row.profile && row.overrideName != null)
                Check(m.FrameObj.SetMaterialOverwrite(row.name, row.overrideName ?? "None", eItemType.Objects));
            foreach (var load in row.loads ?? Array.Empty<LineLoad>())
            {
                if (Math.Abs(before.loads.Single(t => t.key == load.key).value - load.value) <= 1e-7) continue;
                double p = load.value / LoadScale(mm);
                Check(m.FrameObj.SetLoadDistributed(row.name, load.pattern, 1, load.axis == "Z" ? 6 : 10, 0, 1, p, p, "Global", true, true, eItemType.Objects));
            }
        }
        bool StaticCase(string name)
        {
            eLoadCaseType type = 0;
            int sub = 0;
            Check(m.LoadCases.GetTypeOAPI(name, ref type, ref sub));
            return type == eLoadCaseType.LinearStatic;
        }
        public Factor[] Factors()
        {
            int count = 0;
            string[] names = null;
            Check(m.RespCombo.GetNameList(ref count, ref names));
            var items = new List<Factor>();
            foreach (string combo in names ?? Array.Empty<string>())
            {
                int type = 0, n = 0;
                Check(m.RespCombo.GetTypeOAPI(combo, ref type));
                if (type != 0) continue;
                eCNameType[] kinds = null;
                string[] cases = null;
                double[] values = null;
                Check(m.RespCombo.GetCaseList(combo, ref n, ref kinds, ref cases, ref values));
                if (n == 0 || kinds.Any(x => x != eCNameType.LoadCase) || !cases.All(StaticCase)) continue;
                for (int i = 0; i < n; i++) items.Add(new Factor { combo = combo, caseName = cases[i], factor = values[i] });
            }
            return items.ToArray();
        }
        public void ApplyFactors(Factor[] before, Factor[] after)
        {
            if (m.GetModelIsLocked()) throw new InvalidOperationException("Usa una copia editable de ETABS.");
            Factor.Match(before, Factors());
            Factor.Match(before, after, false);
            void Set(Factor t)
            {
                var kind = eCNameType.LoadCase;
                Check(m.RespCombo.SetCaseList(t.combo, ref kind, t.caseName, t.factor));
            }
            var undo = new Stack<Factor>();
            try
            {
                foreach (var t in after)
                {
                    var old = before.Single(x => x.combo == t.combo && x.caseName == t.caseName);
                    if (old.factor == t.factor) continue;
                    if (t.factor == 0) throw new InvalidDataException("No se permite quitar casos.");
                    undo.Push(old);
                    Set(t);
                }
                Factor.Match(after, Factors());
            }
            catch (Exception ex)
            {
                bool failed = false;
                foreach (var old in undo) try { Set(old); } catch { failed = true; }
                try { Factor.Match(before, Factors()); } catch { failed = true; }
                throw new InvalidOperationException((failed ? "Reversión incompleta. Revisa las combinaciones. " : "Se conservaron los factores. ") + ex.Message, ex);
            }
        }
    }
}
