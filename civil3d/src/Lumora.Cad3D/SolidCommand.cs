using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.Runtime;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;

[assembly: CommandClass(typeof(Lumora.Cad3D.SolidCommand))]
namespace Lumora.Cad3D;

public static class SolidCommand
{
    [CommandMethod("LUMORASOLIDOS", CommandFlags.Modal)]
    public static void Export()
    {
        var doc = Acad.DocumentManager.MdiActiveDocument;
        if (doc == null) return;
        var ed = doc.Editor;
        var db = doc.Database;
        try
        {
            var options = new PromptSaveFileOptions("Guardar para Blender")
                { Filter = "Lumora CAD 3D (*.lmcad)|*.lmcad", DialogCaption = "Sólidos y referencias" };
            var target = ed.GetFileNameForSave(options);
            if (target.Status != PromptStatus.OK) return;
            if (!target.StringResult.EndsWith(".lmcad", StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Elige la extensión .lmcad");
            double scale = db.Insunits switch
            {
                UnitsValue.Meters => 1, UnitsValue.Millimeters => .001, UnitsValue.Centimeters => .01,
                UnitsValue.Inches => .0254, UnitsValue.Feet => .3048, UnitsValue.USSurveyFeet => 1200d / 3937,
                _ => throw new InvalidDataException("Comprueba INSUNITS del dibujo antes de exportar")
            };
            var package = new CadPackage(Guid.Parse(db.FingerprintGuid));
            int visited = 0;

            void Visit(Database source, ObjectId block, Matrix3d world, string prefix, string[] refs, int depth)
            {
                if (depth > 24) throw new InvalidDataException("Revisa referencias circulares");
                using var tr = source.TransactionManager.StartOpenCloseTransaction();
                var entities = (BlockTableRecord)tr.GetObject(block, OpenMode.ForRead);
                foreach (ObjectId id in entities)
                {
                    if (++visited > 1000000) throw new InvalidDataException("Divide el dibujo por zonas");
                    var entity = tr.GetObject(id, OpenMode.ForRead);
                    var path = prefix + id.Handle;
                    if (entity is BlockReference insert)
                    {
                        if (insert is MInsertBlock)
                        {
                            package.Missing.Add(path + " · MINSERT");
                            continue;
                        }
                        var record = (BlockTableRecord)tr.GetObject(insert.BlockTableRecord, OpenMode.ForRead);
                        var next = world * insert.BlockTransform;
                        if (!record.IsFromExternalReference)
                            Visit(source, record.ObjectId, next, path+"/", refs, depth+1);
                        else
                        {
                            // Use only already loaded references. Never read a path from an exchange file.
                            var external = record.XrefStatus == XrefStatus.Resolved ? record.GetXrefDatabase(false) : null;
                            if (external == null || !Guid.TryParse(external.FingerprintGuid, out var guid) || guid == Guid.Empty)
                            {
                                package.Missing.Add(path + " · " + record.Name);
                                continue;
                            }
                            Visit(external, SymbolUtilityServices.GetBlockModelSpaceId(external), next, path+"/",
                                [..refs, guid.ToString("D")], depth+1);
                        }
                    }
                    else if (entity is Solid3d solid)
                    {
                        var settings = new MeshFaceterData { FaceterMeshType = 2 };
                        var mesh = SubDMesh.GetObjectMesh(solid, settings);
                        using var vertices = mesh.VertexArray;
                        var indices = mesh.FaceArray;
                        var xyz = new double[vertices.Count][];
                        for (int i=0; i<xyz.Length; i++)
                        {
                            var p = vertices[i].TransformBy(world);
                            xyz[i] = [p.X * scale, p.Y * scale, p.Z * scale];
                        }
                        var axes = world.CoordinateSystem3d;
                        bool mirror = axes.Xaxis.CrossProduct(axes.Yaxis).DotProduct(axes.Zaxis) < 0;
                        package.Add(path, solid.Layer, refs, xyz, indices.Cast<int>().ToArray(), mirror);
                    }
                }
                tr.Commit();
            }

            Visit(db, SymbolUtilityServices.GetBlockModelSpaceId(db), Matrix3d.Identity, "", [], 0);
            foreach (var missing in package.Missing.Take(15)) ed.WriteMessage("\nPendiente · " + missing);
            var bytes = package.Export();
            var temp = target.StringResult + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                File.WriteAllBytes(temp, bytes);
                File.Move(temp, target.StringResult, true);
            }
            finally { File.Delete(temp); }
            ed.WriteMessage($"\nLumora · {package.Solids.Count} sólidos · {package.Missing.Count} referencias pendientes");
        }
        catch (System.Exception e) { ed.WriteMessage("\nNo se exportó el paquete · " + e.Message); }
    }
}
