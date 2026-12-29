using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.Runtime;
using System.Text.Json;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace Lumora.Civil3D;

public sealed partial class CivilApplication
{
    [CommandMethod("LUMORAVISIBILIDAD", CommandFlags.Modal)]
    public static void Sight()
    {
        var doc=Acad.DocumentManager.MdiActiveDocument;
        if (doc==null) return;
        var db=doc.Database;
        var editor=doc.Editor;
        var dialog=new Microsoft.Win32.OpenFileDialog {Title="Visuales de Lumora",Filter="Lumora Masas|*.json"};
        if (dialog.ShowDialog()!=true) return;
        try
        {
            if (new System.IO.FileInfo(dialog.FileName).Length>4194304)
                throw new InvalidOperationException("Archivo demasiado grande.");
            using var file=JsonDocument.Parse(System.IO.File.ReadAllText(dialog.FileName));
            var report=SightReport.Parse(file.RootElement,Guid.Parse(db.FingerprintGuid));
            using var tx=db.TransactionManager.StartTransaction();
            var obj=tx.GetObject(db.GetObjectId(false,new Handle(report.Handle),0),OpenMode.ForRead);
            if (obj.GetType().Name!="Corridor" ||
                CivilGeometry.Corridor(obj,report.Handle.ToString("X")) is not { } data)
                throw new InvalidOperationException("Falta el corredor de origen.");
            double unit=db.Insunits==UnitsValue.Undefined ? 1 :
                UnitsConverter.GetConversionFactor(db.Insunits,UnitsValue.Meters);
            report.VerifySections(data.Sections,unit);
            Point3d Point(Point3 p)=>new(p.X/unit,p.Y/unit,p.Z/unit);
            editor.Regen();
            foreach (var ray in report.Rays)
            {
                short color=(short)(ray.Hit!=null ? 1 : ray.Partial || !ray.Covered ? 2 : 3);
                editor.DrawVector(Point(ray.Eye),Point(ray.Hit ?? ray.End),color,false);
                if (ray.Hit.HasValue)
                    editor.WriteMessage($"\nPK {ray.Station:0.###} → {ray.Target:0.###} · {ray.Obstacle}");
            }
            editor.WriteMessage($"\nRevisión {report.Revision} · {report.Rays.Length} visuales de Blender. Rojo bloqueada, amarillo parcial o sin cobertura, verde libre. REGEN limpia las líneas.");
        }
        catch (System.Exception ex)
        {
            editor.WriteMessage("\nLumora · No se completó la revisión. "+ex.GetBaseException().Message);
        }
    }
}
