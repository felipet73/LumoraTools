using System;
using System.IO;
using System.Collections.Generic;
using System.Linq;
using Lumora.Structures;
using R = Tekla.Structures.Analysis.AnalysisResult;

namespace LumoraTekla
{
    public partial class ExchangeForm
    {
        static ForcePoint[] ReadForces(Member[] members)
        {
            var m = Active();
            var data = new List<ForcePoint>();
            var channels = new[]{R.ValueTypeEnum.VALUETYPE_AXIAL,R.ValueTypeEnum.VALUETYPE_SHEAR_Y,
                R.ValueTypeEnum.VALUETYPE_SHEAR_Z,R.ValueTypeEnum.VALUETYPE_TORSION_MOMENT,
                R.ValueTypeEnum.VALUETYPE_MOMENT_Y,R.ValueTypeEnum.VALUETYPE_MOMENT_Z};
            foreach (var row in members)
            {
                int part = m.GetIdentifierByGUID(row.id).ID;
                // Inserting AnalysisResult would remove previous results on the part.
                // Use the physical part id and only unambiguous start/mid/end stations.
                var rows = R.GetResults(R.ObjectTypeEnum.OBJECT_TYPE_PART, part, null, null, null, true);
                if (rows == null) continue;
                var seen = new Dictionary<Tuple<int, string, double>, ForcePoint>();
                foreach (R value in rows)
                {
                    int channel = Array.IndexOf(channels, value.ValueType);
                    if (channel < 0 || value.LoadCase <= 0 || value.ObjectId != part) continue;
                    double x;
                    switch (value.Position)
                    {
                        case R.ResultPositionEnum.POSITION_BEAM_START_POINT: x = 0; break;
                        case R.ResultPositionEnum.POSITION_BEAM_END_POINT: x = 1; break;
                        case R.ResultPositionEnum.POSITION_BEAM_MID_POINT: x = 0.5; break;
                        default: continue;
                    }
                    string name = string.IsNullOrWhiteSpace(value.LoadCaseName) ? "Caso " + value.LoadCase : value.LoadCaseName;
                    string step = value.LoadCaseType + " · " + value.LoadCase + " · " + value.ModId;
                    var key = Tuple.Create(value.LoadCase, step + "\n" + name, x);
                    if (!seen.TryGetValue(key, out var item))
                    {
                        item = new ForcePoint { id = row.id, caseName = name, step = step, station = x, values = new double?[6] };
                        seen.Add(key, item);
                        if (data.Count >= 5000) throw new InvalidDataException("Reduce la selección de resultados en Tekla.");
                        data.Add(item);
                    }
                    if (item.values[channel].HasValue) throw new InvalidDataException("Componente duplicada en Tekla. Revisa el modelo de análisis.");
                    item.values[channel] = value.Value / 1000d; // N and Nm in Tekla.Structures.Analysis
                }
            }
            return data.ToArray();
        }
    }
}
