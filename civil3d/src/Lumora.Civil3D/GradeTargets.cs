using System.Collections;
using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;
using Autodesk.AutoCAD.EditorInput;

namespace Lumora.Civil3D;

public sealed partial class CivilApplication
{
    private static object Call(object item,string method,params object[] args)
    {
        var member=item.GetType().GetMethod(method,args.Select(x=>x.GetType()).ToArray())
            ?? throw new InvalidOperationException($"Civil 3D no ofrece {method} para este objeto.");
        return member.Invoke(item,args) ?? item;
    }

    private static ObjectId CreateOffset(Database db,Transaction tx,object axis,RollReport report,
        bool left, double unit,double dz)
    {
        var locate=axis.GetType().GetMethods().Single(x=>x.Name=="PointLocation" && x.GetParameters().Length==4);
        var pts=new Point3dCollection();
        foreach(var row in report.Edges)
        {
            object[] args=[row.Station/unit,(left?-row.LeftWidth:row.RightWidth)/unit,0d,0d];
            locate.Invoke(axis,args);
            var p=new Point3d((double)args[2],(double)args[3],((left?row.Left:row.Right)+dz)/unit);
            if(!double.IsFinite(p.X) || !double.IsFinite(p.Y))
                throw new InvalidOperationException("El eje no cubre la trayectoria.");
            pts.Add(p);
        }
        var model=(BlockTableRecord)tx.GetObject(((BlockTable)tx.GetObject(db.BlockTableId,OpenMode.ForRead))
            [BlockTableRecord.ModelSpace],OpenMode.ForWrite);
        var line=new Polyline3d(Poly3dType.SimplePoly,pts,false);
        var id=model.AppendEntity(line);
        tx.AddNewlyCreatedDBObject(line,true);
        return id;
    }

    private static void ConnectEdges(Database db,Editor editor,ObjectId corridorId,ObjectId axisId,
        ObjectId profileId,ObjectId[] edges,GradeProposal proposal,double unit,double dz)
    {
        var roll=proposal.Roll!;
        // Start a separate transaction so profiles remain available for manual review on failure.
        using var tx=db.TransactionManager.StartTransaction();
        var corridor=tx.GetObject(corridorId,OpenMode.ForWrite);
        var indices=proposal.Chart.Region.Split('/').Select(x=>int.Parse(x)-1).ToArray();
        object[] Items(object owner,string key) =>
            CivilGeometry.Property(owner,key) is IEnumerable list ? list.Cast<object>().ToArray() : [];
        var baseline=Items(corridor,"Baselines")[indices[0]];
        var regions=Items(baseline,"BaselineRegions");
        var region=regions[indices[1]];
        if(regions.Length!=1 || CivilGeometry.Property(baseline,"AlignmentId") is not ObjectId id || id!=axisId)
            throw new InvalidOperationException("Para asignar el eje automáticamente usa una sola región en la línea base.");
        var axis=tx.GetObject(axisId,OpenMode.ForRead);
        var collection=Call(region,"GetTargets");
        var selected=EdgeTargets.Select(((IEnumerable)collection).Cast<object>(),roll.NeedsWidth);
        foreach(var item in selected)
        {
            if(CivilGeometry.Property(item.Target,"TargetIds") is not ObjectIdCollection ids || ids.Count>0)
                throw new InvalidOperationException("Se mantienen los objetivos existentes. Revisa "+item.Name);
            editor.WriteMessage($"\n{item.Name} → {(item.Offset?"ancho":"perfil")} {(item.Left?"izquierdo":"derecho")}");
        }
        var choice=editor.GetKeywords("\n¿Asignar la rasante y ambos bordes al corredor de origen y reconstruirlo? [Si/No] <No>: ","Si No");
        if(choice.Status!=PromptStatus.OK || choice.StringResult!="Si") return;
        foreach(var item in selected)
        {
            var target=item.Offset ? CreateOffset(db,tx,axis,roll,item.Left,unit,dz) : edges[item.Left?0:1];
            var targetIds=item.Target.GetType().GetProperty("TargetIds")!;
            targetIds.SetValue(item.Target,new ObjectIdCollection(new[]{target}));
        }
        Call(region,"SetTargets",collection);
        Call(baseline,"SetAlignmentAndProfile",axisId,profileId);
        Call(corridor,"Rebuild");
        var updated= CivilGeometry.Corridor(corridor,proposal.Chart.Handle.ToString("X"))
            ?? throw new InvalidOperationException("No se pudo comprobar la obra lineal.");
        EdgeTargets.Verify(roll.Edges,updated.Sections.Where(s=>s.Region==proposal.Chart.Region),unit,dz);
        tx.Commit();
        editor.WriteMessage("\nPerfiles y objetivos de borde asignados. Se comprobaron los anchos y las cotas de las secciones.");
    }
}
