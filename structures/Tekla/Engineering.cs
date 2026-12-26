using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization.Json;
using System.Text;
using Tekla.Structures.Geometry3d;
using Tekla.Structures.Model;
using Lumora.Structures;

namespace LumoraTekla
{
    public partial class ExchangeForm
    {
        static ILookup<int, LineLoad> Loads(Model m)
        {
            var list = new List<KeyValuePair<int, LineLoad>>();
            var all = m.GetModelObjectSelector().GetAllObjectsWithType(ModelObject.ModelObjectEnum.LOAD_LINE);
            while (all.MoveNext())
            {
                if (!(all.Current is LoadLine line) || line.LoadForm != LoadLine.LineLoadFormEnum.LOAD_FORM_LINE_1 ||
                    line.FatherId == null || line.FatherId.ID <= 0 || string.IsNullOrWhiteSpace(line.Group?.GroupName)) continue;
                var p = line.P1;
                var components = new[] { p.X, p.Y, p.Z };
                if (components.Count(v => v != 0) != 1) continue;
                var i = Array.FindIndex(components, v => v != 0);
                list.Add(new KeyValuePair<int, LineLoad>(line.FatherId.ID, new LineLoad
                {
                    key = m.GetGUIDByIdentifier(line.Identifier),
                    pattern = line.Group.GroupName,
                    axis = new[] { "LX", "LY", "LZ" }[i],
                    value = components[i]
                }));
            }
            return list.ToLookup(x => x.Key, x => x.Value);
        }
        static void Assign(Model m, Member before, Member after)
        {
            foreach (var t in after.loads ?? Array.Empty<LineLoad>())
            {
                if (Math.Abs(before.loads.Single(x => x.key == t.key).value - t.value) <= 1e-7) continue;
                if (!(m.SelectModelObject(m.GetIdentifierByGUID(t.key)) is LoadLine load) || load.LoadForm != LoadLine.LineLoadFormEnum.LOAD_FORM_LINE_1)
                    throw new InvalidDataException("Cambió la carga de línea.");
                load.P1 = new Vector(t.axis == "LX" ? t.value : 0, t.axis == "LY" ? t.value : 0, t.axis == "LZ" ? t.value : 0);
                if (!load.Modify()) throw new InvalidOperationException("Tekla rechazó la carga.");
            }
        }
        // Tekla Structures Model API exposes project properties, not solver combinations.
        const string Reference = "LUMORA_LINEAR_V1";
        static Factor[] Factors()
        {
            string text = "";
            if (!Active().GetProjectInfo().GetDynamicStringProperty(Reference, ref text) || string.IsNullOrEmpty(text)) return Array.Empty<Factor>();
            using (var stream = new MemoryStream(Encoding.UTF8.GetBytes(text)))
                return (Factor[])new DataContractJsonSerializer(typeof(Factor[])).ReadObject(stream);
        }
        static void WriteReference(Factor[] terms)
        {
            var model = Active();
            var info = model.GetProjectInfo();
            using (var stream = new MemoryStream())
            {
                new DataContractJsonSerializer(typeof(Factor[])).WriteObject(stream, terms);
                if (!info.SetDynamicStringProperty(Reference, Encoding.UTF8.GetString(stream.ToArray())) || !info.Modify() || !model.CommitChanges())
                    throw new InvalidOperationException("No se confirmó la referencia.");
            }
            Factor.Match(terms, Factors());
        }
        static void ApplyFactors(Factor[] before, Factor[] after)
        {
            Factor.Match(before, Factors());
            Factor.Validate(after);
            if (before.Length > 0) Factor.Match(before, after, false);
            try { WriteReference(after); }
            catch (Exception ex)
            {
                try { WriteReference(before); } catch { throw new InvalidOperationException("Reversión incompleta. Revisa la referencia del proyecto.", ex); }
                throw;
            }
        }
    }
}
