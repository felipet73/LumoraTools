using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.Runtime;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace Lumora.Civil3D;

public sealed partial class CivilApplication
{
    [CommandMethod("LUMORAMASAS", CommandFlags.Modal)]
    public static void MassDiagram()
    {
        var doc=Acad.DocumentManager.MdiActiveDocument;
        if (doc==null) return;
        var editor=doc.Editor;
        var db=doc.Database;
        var dialog=new Microsoft.Win32.OpenFileDialog { Title="Diagrama de masas de Blender", Filter="Lumora Masas|*.json" };
        if (dialog.ShowDialog()!=true) return;
        try
        {
            if (new System.IO.FileInfo(dialog.FileName).Length>4194304) throw new System.IO.InvalidDataException("Archivo demasiado grande.");
            var chart=MassChart.Parse(System.IO.File.ReadAllText(dialog.FileName),Guid.Parse(db.FingerprintGuid));
            using var tx=db.TransactionManager.StartTransaction();
            var obj=tx.GetObject(db.GetObjectId(false,new Handle(chart.Handle),0),OpenMode.ForRead);
            if (obj.GetType().Name!="Corridor") throw new InvalidOperationException("El corredor no está disponible.");
            var table=(BlockTable)tx.GetObject(db.BlockTableId,OpenMode.ForRead);
            string key=$"LUMORA_MASAS_{chart.Handle:X}_{chart.Region.Replace('/','_')}";
            BlockTableRecord block;
            if (table.Has(key))
            {
                block=(BlockTableRecord)tx.GetObject(table[key],OpenMode.ForWrite);
                if (block.Comments?.StartsWith("Lumora.Mass.1 ")!=true)
                    throw new InvalidOperationException("Nombre de bloque ocupado.");
                var answer=editor.GetKeywords($"\nReemplazar el gráfico y sus ediciones en todas las referencias de {key} [Si/No] <No>: ","Si No");
                if (answer.Status!=PromptStatus.OK || answer.StringResult!="Si") return;
                foreach (ObjectId id in block.Cast<ObjectId>().ToArray())
                    tx.GetObject(id,OpenMode.ForWrite).Erase();
            }
            else
            {
                var anchor=editor.GetPoint("\nOrigen del diagrama de masas: ");
                if (anchor.Status!=PromptStatus.OK) return;
                block=new BlockTableRecord { Name=key };
                table.UpgradeOpen();
                table.Add(block);
                tx.AddNewlyCreatedDBObject(block,true);
                var space=(BlockTableRecord)tx.GetObject(db.CurrentSpaceId,OpenMode.ForWrite);
                var reference=new BlockReference(anchor.Value.TransformBy(editor.CurrentUserCoordinateSystem),block.ObjectId);
                space.AppendEntity(reference);
                tx.AddNewlyCreatedDBObject(reference,true);
            }
            block.Comments=$"Lumora.Mass.1 R{chart.Revision} {chart.Fingerprint}";
            double x0=chart.Points[0].Station;
            double unit=db.Insunits==UnitsValue.Undefined ? 1 : UnitsConverter.GetConversionFactor(UnitsValue.Meters,db.Insunits);
            double length=(chart.Points[^1].Station-x0)*unit;
            double scale=length*.20/Math.Max(.001,chart.Points.Max(p=>Math.Abs(p.Balance)));
            void Add(Entity entity)
            {
                block.AppendEntity(entity);
                tx.AddNewlyCreatedDBObject(entity,true);
            }
            void Label(double x,double y,string text) => Add(new DBText {
                TextString=text, Height=length*.013, Position=new Point3d(x,y,0)
            });
            Add(new Line(Point3d.Origin,new Point3d(length,0,0)) { ColorIndex=8 });
            var path=new Polyline { ColorIndex=4 };
            for (int i=0;i<chart.Points.Count;i++)
            {
                var p=chart.Points[i];
                double x=(p.Station-x0)*unit, y=p.Balance*scale;
                path.AddVertexAt(i,new Point2d(x,y),0,0,0);
                if (i%Math.Ceiling(chart.Points.Count/5d)==0 || i==chart.Points.Count-1)
                    Label(x,y+length*.012,$"PK {p.Station:0.###} / {p.Balance:0.##} m³");
            }
            Add(path);
            Label(0,length*.29,$"Lumora · Masas en banco · {chart.Region} · R{chart.Revision} · XML {chart.Fingerprint[..10]}");
            Label(0,length*.25,$"Préstamo {chart.Borrow:0.##} m³ · Botadero {chart.Dump:0.##} m³ · USD {chart.Cost:0.00}");
            tx.Commit();
            editor.Regen();
        }
        catch (System.Exception ex)
        {
            editor.WriteMessage($"\nLumora · No se insertó el diagrama. {ex.Message}");
        }
    }
}
