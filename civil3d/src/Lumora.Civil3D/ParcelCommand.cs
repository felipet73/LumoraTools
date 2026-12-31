using System.Text.Json;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.EditorInput;
using Autodesk.AutoCAD.Runtime;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace Lumora.Civil3D;

public sealed partial class CivilApplication
{
    static double[][] Ring(DBObject obj,double unit)
    {
        if(obj is not Polyline p || !p.Closed || p.NumberOfVertices is <3 or >256)
            throw new InvalidOperationException("Selecciona polilíneas 2D cerradas de 3 a 256 vértices.");
        var points=new List<double[]>();
        for(int j=0;j<p.NumberOfVertices;j++)
        {
            if(Math.Abs(p.GetBulgeAt(j))>1e-10)
                throw new InvalidOperationException("Discretiza los arcos de los linderos antes de exportar.");
            var xyz=p.GetPoint3dAt(j);
            points.Add([xyz.X*unit,xyz.Y*unit]);
        }
        points.Add(points[0]);
        return points.ToArray();
    }

    [CommandMethod("LUMORAPREDIOS",CommandFlags.Modal)]
    public static void Parcels()
    {
        var doc=Acad.DocumentManager.MdiActiveDocument;
        if(doc==null) return;
        var db=doc.Database;
        var selection=doc.Editor.GetSelection(new PromptSelectionOptions{
            MessageForAdding="\nSelecciona los linderos cerrados en planta: "},
            new SelectionFilter([new TypedValue((int)DxfCode.Start,"LWPOLYLINE")]));
        if(selection.Status!=PromptStatus.OK)return;
        try
        {
            var unit=db.Insunits==UnitsValue.Undefined?1d:UnitsConverter.GetConversionFactor(db.Insunits,UnitsValue.Meters);
            var features=new List<object>();
            using(var tx=db.TransactionManager.StartTransaction())
            {
                foreach(var id in selection.Value.GetObjectIds().Distinct())
                {
                    var ring=Ring(tx.GetObject(id,OpenMode.ForRead),unit);
                    features.Add(new { type="Feature",properties=new {id="DWG-"+id.Handle,use="acquire",price=0,improvements=0},
                        geometry=new {type="Polygon",coordinates=new[]{ring}}});
                }
            }
            var file=new Microsoft.Win32.SaveFileDialog{Filter="Predios del DWG en metros|*.geojson",FileName="Predios.geojson"};
            var json=JsonSerializer.SerializeToUtf8Bytes(new {type="FeatureCollection",features});
            if(features.Count>500 || json.Length>1000000)
                throw new InvalidOperationException("Reduce la selección a 500 predios y 1 MB.");
            if(file.ShowDialog()!=true)return;
            System.IO.File.WriteAllBytes(file.FileName,json);
            doc.Editor.WriteMessage($"\n{features.Count} predios. Define el uso y el avalúo en Lumora antes de calcular.");
        }
        catch(System.Exception e){doc.Editor.WriteMessage("\nLumora · "+e.GetBaseException().Message);}
    }

    static void VerifyParcels(Database db,Transaction tx,RoadProject project,double unit)
    {
        foreach(var (key,saved) in project.Boundaries)
        {
            var id=db.GetObjectId(false,new Handle(Convert.ToInt64(key[4..],16)),0);
            var current=Ring(tx.GetObject(id,OpenMode.ForRead),unit);
            if(current.Length!=saved.Length || current.Where((xy,i)=>
                !(double.Hypot(xy[0]-saved[i][0],xy[1]-saved[i][1])<=.005)).Any())
                throw new InvalidOperationException($"Cambió el predio {key}. Vuelve a exportar los linderos.");
        }
    }
}
