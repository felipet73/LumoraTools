using System;
using System.IO;
using System.Collections.Generic;
using System.Linq;
using System.Windows.Forms;
using ETABSv1;
using Lumora.Structures;

namespace LumoraETABS
{
    // ETABS discovers <assembly>.cPlugin. Keep the dialog and API calls on the host thread.
    public class cPlugin : cPluginContract
    {
        public int Info(ref string Text) { Text = "Lumora · Intercambio de barras con Blender"; return 0; }

        public void Main(ref cSapModel SapModel, ref cPluginCallback ISapPlugin)
        {
            int result = 1;
            try
            {
                var api = new Frames(SapModel);
                using (var form = new Form())
                {
                    Lumora.Structures.Panel.Bind(form, "ETABS", api.Model, api.Export, api.Select, api.PathOfModel, api.Apply, api.Factors, api.ApplyFactors, api.ReadForces);
                    form.ShowDialog();
                }
                result = 0;
            }
            catch (Exception ex) { MessageBox.Show(ex.Message, "Lumora"); }
            finally { ISapPlugin.Finish(result); }
        }
    }

    internal partial class Frames
    {
        readonly cSapModel m;
        public Frames(cSapModel model) { m = model; }
        public string PathOfModel() => m.GetModelFilename(true);
        public string Model() => Path.GetFileName(m.GetModelFilename(true));
        static void Check(int code)
        {
            if (code != 0) throw new InvalidOperationException("ETABS devolvió el código " + code + ".");
        }
        double Millimetres()
        {
            eForce force = 0; eLength length = 0; eTemperature temp = 0;
            Check(m.GetPresentUnits_2(ref force, ref length, ref temp));
            switch (length)
            {
                case eLength.inch: return 25.4;
                case eLength.ft: return 304.8;
                case eLength.micron: return 0.001;
                case eLength.mm: return 1;
                case eLength.cm: return 10;
                case eLength.m: return 1000;
                default: throw new InvalidDataException("Unidad de longitud desconocida.");
            }
        }
        double[] Point(string name, double scale)
        {
            double x = 0, y = 0, z = 0;
            Check(m.PointObj.GetCoordCartesian(name, ref x, ref y, ref z, "Global"));
            return new[] { x * scale, y * scale, z * scale };
        }
        Member Read(string name, double scale)
        {
            string i = "", j = "", section = "", auto = "", id = "";
            Check(m.FrameObj.GetGUID(name, ref id));
            Check(m.FrameObj.GetPoints(name, ref i, ref j));
            Check(m.FrameObj.GetSection(name, ref section, ref auto));
            var row = new Member { id = id, name = name, loads = Loads(name, scale), profile = section, start = Point(i, scale), end = Point(j, scale) };
            string label = "", story = "";
            if (m.FrameObj.GetLabelFromName(name, ref label, ref story) == 0 && !string.IsNullOrWhiteSpace(story))
                row.sourceGroup = story;
            eFramePropType type = 0;
            double angle = 0;
            bool advanced = false;
            if (m.PropFrame.GetTypeOAPI(section, ref type) != 0 || type != eFramePropType.I ||
               m.FrameObj.GetLocalAxes(name, ref angle, ref advanced) != 0 || advanced) return row;
            string file = "", mat = "", notes = "", guid = "";
            double d = 0, w = 0, tf = 0, tw = 0, wb = 0, tb = 0;
            int color = 0;
            Check(m.PropFrame.GetISection(section, ref file, ref mat, ref d, ref w, ref tf, ref tw, ref wb, ref tb, ref color, ref notes, ref guid));
            string overwrite = "";
            Check(m.FrameObj.GetMaterialOverwrite(name, ref overwrite));
            if (!string.IsNullOrWhiteSpace(overwrite) && !string.Equals(overwrite, "None", StringComparison.OrdinalIgnoreCase))
                row.overrideName = overwrite;
            row.material = row.overrideName ?? mat;
            if (!string.IsNullOrWhiteSpace(auto) && auto != "N/A" && auto != "None") return row;
            if (Math.Max(Math.Abs(w - wb), Math.Abs(tf - tb)) * scale < 0.001)
            {
                row.section = new[] { d * scale, w * scale, tw * scale, tf * scale };
                row.normal = row.CsiNormal(angle);
            }
            return row;
        }
        public Member[] Export()
        {
            int count = 0;
            int[] kinds = null;
            string[] ids = null;
            Check(m.SelectObj.GetSelected(ref count, ref kinds, ref ids));
            if (count > 5000 || count == 0 || kinds.Any(k => k != 2))
                throw new InvalidOperationException("Selecciona únicamente objetos Frame, entre 1 y 5000.");
            var scale = Millimetres();
            return ids.Select(id => Read(id, scale)).ToArray();
        }
        public Member[] Apply(Change[] changes)
        {
            if (m.GetModelIsLocked()) throw new InvalidOperationException("El modelo está bloqueado. Revisa una copia editable.");
            var scale = Millimetres();
            int count = 0;
            string[] names = null;
            double[] x = null, y = null, z = null;
            if (changes.Any(c => Assignment.AxisChanged(c.native, c.blender))) Check(m.PointObj.GetAllPoints(ref count, ref names, ref x, ref y, ref z, "Global"));
            string Joint(double[] point)
            {
                var matches = Enumerable.Range(0, count).Where(i =>
                  Math.Abs(x[i] * scale - point[0]) <= 0.05 && Math.Abs(y[i] * scale - point[1]) <= 0.05 &&
                  Math.Abs(z[i] * scale - point[2]) <= 0.05 &&
                  Member.Length(Member.Sub(new[] { x[i] * scale, y[i] * scale, z[i] * scale }, point)) <= 0.05).Take(2).ToArray();
                if (matches.Length != 1) throw new InvalidDataException("Cada extremo debe coincidir con un único nudo existente de ETABS (0,05 mm).");
                return names[matches[0]];
            }
            var original = new Dictionary<string, string[]>();
            var target = new Dictionary<string, string[]>();
            var occupied = new HashSet<Tuple<string, string>>();
            foreach (var change in changes)
            {
                var a = change.native;
                var b = change.blender;
                Sync.Match(a, Read(a.name, scale));
                if (!Assignment.AxisChanged(a, b)) continue;
                string i = "", j = "";
                Check(m.FrameObj.GetPoints(a.name, ref i, ref j));
                original[a.id] = new[] { i, j };
                string first = Joint(b.start), last = Joint(b.end);
                target[a.id] = new[] { first, last };
                if (first == last || !occupied.Add(Tuple.Create(first, last)) || !occupied.Add(Tuple.Create(last, first)))
                    throw new InvalidDataException("Extremos coincidentes o barras duplicadas.");
                int n = 0;
                int[] kinds = null, ends = null;
                string[] attached = null;
                Check(m.PointObj.GetConnectivity(first, ref n, ref kinds, ref attached, ref ends));
                for (int k = 0; k < n; k++) if (kinds[k] == 2 && attached[k] != a.name)
                {
                    string u = "", v = "";
                    Check(m.FrameObj.GetPoints(attached[k], ref u, ref v));
                    if (u == last || v == last) throw new InvalidDataException("Ya existe otra barra entre los nudos elegidos.");
                }
            }
            Sync.Apply(changes, (change, undo) =>
            {
                var row = undo ? change.native : change.blender;
                if ((undo ? original : target).TryGetValue(row.id, out var pair))
                    Check(m.EditFrame.ChangeConnectivity(row.name, pair[0], pair[1]));
                Assign(undo ? change.blender : change.native, row, scale);
                Sync.Match(row, Read(row.name, scale));
            }, () => Check(m.View.RefreshView()), change => Sync.Match(change.native, Read(change.native.name, scale)));
            return changes.Select(change => Read(change.native.name, scale)).ToArray();
        }
        public void Select(Member[] rows)
        {
            var scale = Millimetres();
            foreach (var row in rows) Packet.Match(row, Read(row.name, scale));
            foreach (var row in rows) Check(m.FrameObj.SetSelected(row.name, true, eItemType.Objects));
            Check(m.View.RefreshView());
        }
    }
}
