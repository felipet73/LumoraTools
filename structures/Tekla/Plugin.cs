using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using Tekla.Structures.Dialog;
using Tekla.Structures.Geometry3d;
using Tekla.Structures.Model;
using Tekla.Structures.Plugins;
using Lumora.Structures;
using Selector = Tekla.Structures.Model.UI.ModelObjectSelector;

namespace LumoraTekla
{
    public class Settings { }

    [Plugin("LumoraBlender")]
    [PluginUserInterface("LumoraTekla.ExchangeForm")]
    [InputObjectDependency(PluginBase.InputObjectDependency.NOT_DEPENDENT)]
    public sealed class ExchangePlugin : PluginBase
    {
        public ExchangePlugin(Settings data) { }
        public override List<InputDefinition> DefineInput() => new List<InputDefinition>();
        // Only the confirmed button in the independent dialog may modify a beam.
        public override bool Run(List<InputDefinition> input) => true;
    }

    public partial class ExchangeForm : PluginFormBase
    {
        public ExchangeForm()
        {
            Name = "LumoraBlender";
            Lumora.Structures.Panel.Bind(this, "Tekla", NameOfModel, Export, SelectMembers, () => Active().GetInfo().ModelPath, Apply, Factors, ApplyFactors, ReadForces);
        }

        static Model Active()
        {
            var m = new Model();
            if (!m.GetConnectionStatus()) throw new InvalidOperationException("Abre el modelo de Tekla Structures.");
            return m;
        }
        static string NameOfModel() => Active().GetInfo().ModelName;
        static double[] Point3(Point p) => new[] { p.X, p.Y, p.Z };
        static Member Read(Model m, Beam beam, TransformationPlane plane, ILookup<int, LineLoad> loads = null)
        {
            var line = beam.GetCenterLine(false);
            if (line == null || line.Count != 2)
                throw new InvalidDataException("Selecciona vigas o columnas rectas de un tramo.");
            // Read in the active work plane and transform back, without changing the user's plane.
            var toGlobal = plane.TransformationMatrixToGlobal;
            var row = new Member
            {
                id = m.GetGUIDByIdentifier(beam.Identifier),
                name = beam.Name,
                start = Point3(toGlobal.Transform((Point)line[0])),
                end = Point3(toGlobal.Transform((Point)line[1])),
                profile = beam.Profile.ProfileString,
                loads = (loads ?? Loads(m))[beam.Identifier.ID].ToArray(),
                material = beam.Material.MaterialString
            };
            if (beam.GetPhase(out Phase phase) && phase != null)
                row.sourceGroup = phase.PhaseNumber.ToString(System.Globalization.CultureInfo.InvariantCulture);
            string kind = "";
            double h = 0, w = 0, tf = 0, tw = 0;
            if (beam.GetReportProperty("PROFILE_TYPE", ref kind) && kind.Trim() == "I" &&
                beam.GetReportProperty("PROFILE.HEIGHT", ref h) && beam.GetReportProperty("PROFILE.WIDTH", ref w) &&
                beam.GetReportProperty("PROFILE.FLANGE_THICKNESS", ref tf) && beam.GetReportProperty("PROFILE.WEB_THICKNESS", ref tw)
                && Math.Min(Math.Min(h, w), Math.Min(tf, tw)) > 0)
            {
                var axes = beam.GetCoordinateSystem();
                var y = Member.Sub(Point3(toGlobal.Transform(new Point(axes.AxisY))), Point3(toGlobal.Transform(new Point())));
                row.normal = Member.Unit(Member.Cross(Member.Sub(row.end, row.start), y));
                row.section = new[] { h, w, tw, tf };
            }
            return row;
        }
        static Member[] Export()
        {
            var model = Active();
            var plane = model.GetWorkPlaneHandler().GetCurrentTransformationPlane();
            var items = new Selector().GetSelectedObjects();
            var members = new List<Member>();
            var loads = Loads(model);
            while (items.MoveNext())
            {
                if (!(items.Current is Beam beam) || members.Count >= 5000)
                    throw new InvalidDataException("Selecciona hasta 5000 vigas o columnas rectas de Tekla.");
                members.Add(Read(model, beam, plane, loads));
            }
            return members.ToArray();
        }
        static Member[] Apply(Change[] changes)
        {
            var m = Active();
            var plane = m.GetWorkPlaneHandler().GetCurrentTransformationPlane();
            var local = plane.TransformationMatrixToLocal;
            var originals = new Dictionary<string, Tuple<Point, Point>>();
            Beam Get(string id) => m.SelectModelObject(m.GetIdentifierByGUID(id)) as Beam ??
                throw new InvalidDataException("No se encontró la barra.");
            foreach (var change in changes)
            {
                var beam = Get(change.id);
                Sync.Match(change.native, Read(m, beam, plane));
                originals.Add(change.id, Tuple.Create(new Point(beam.StartPoint), new Point(beam.EndPoint)));
            }
            Point Move(Point p, double[] from, double[] to)
            {
                var a = local.Transform(new Point(from[0], from[1], from[2]));
                var b = local.Transform(new Point(to[0], to[1], to[2]));
                return new Point(p.X + b.X - a.X, p.Y + b.Y - a.Y, p.Z + b.Z - a.Z);
            }
            Sync.Apply(changes, (change, undo) =>
            {
                var beam = Get(change.id);
                var pair = originals[change.id];
                var row = undo ? change.native : change.blender;
                var before = undo ? change.blender : change.native;
                if (Assignment.AxisChanged(before, row) || row.profile != before.profile || row.material != before.material)
                {
                    if (row.profile != before.profile) beam.Profile.ProfileString = row.profile;
                    if (row.material != before.material) beam.Material.MaterialString = row.material;
                    beam.StartPoint = Move(pair.Item1, change.native.start, row.start);
                    beam.EndPoint = Move(pair.Item2, change.native.end, row.end);
                    if (!beam.Modify()) throw new InvalidOperationException("Tekla rechazó " + row.name);
                }
                Assign(m, before, row);
                Sync.Match(row, Read(m, Get(row.id), plane));
            }, () => { if (!m.CommitChanges()) throw new InvalidOperationException("Tekla no confirmó el lote."); }, change => Sync.Match(change.native, Read(m, Get(change.id), plane)));
            return changes.Select(change => Read(m, Get(change.id), plane)).ToArray();
        }
        static void SelectMembers(Member[] rows)
        {
            var model = Active();
            var plane = model.GetWorkPlaneHandler().GetCurrentTransformationPlane();
            var selection = new ArrayList();
            var loads = Loads(model);
            foreach (var row in rows)
            {
                var id = model.GetIdentifierByGUID(row.id);
                if (id == null || !(model.SelectModelObject(id) is Beam beam))
                    throw new InvalidDataException("No se encuentra " + row.name + ".");
                Packet.Match(row, Read(model, beam, plane, loads));
                selection.Add(beam);
            }
            if (!new Selector().Select(selection)) throw new InvalidOperationException("Tekla rechazó la selección.");
        }
    }
}
