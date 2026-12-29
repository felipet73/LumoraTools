using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

namespace Lumora.Civil3D;

public sealed partial class CivilApplication
{
    // Civil 3D 2027 API, resolved in the host. No tessellated fallback in the DWG.
    private static ObjectId CreateDesignAxis(Transaction tx,object civil,object source,
        string name,RollReport roll,double unit)
    {
        var design=roll.Alignment!;
        var labels=CivilGeometry.Property(CivilGeometry.Property(CivilGeometry.Property(civil,"Styles"),
            "LabelSetStyles"),"AlignmentLabelSetStyles");
        var axisType=Type.GetType("Autodesk.Civil.DatabaseServices.Alignment, AeccDbMgd",true)!;
        var id=typeof(ObjectId);
        var create=axisType.GetMethod("Create",new[]{civil.GetType(),typeof(string),id,id,id,id});
        if (CivilGeometry.Property(source,"StyleId") is not ObjectId style ||
            CivilGeometry.Property(source,"LayerId") is not ObjectId layer ||
            labels?.GetType().GetProperty("Item",new[]{typeof(int)})?.GetValue(labels,new object[]{0}) is not ObjectId labelSet ||
            create?.Invoke(null,new object[]{civil,name,ObjectId.Null,layer,style,labelSet}) is not ObjectId axisId)
            throw new InvalidOperationException("Revisa la plantilla y las etiquetas de alineamiento.");
        var axis=tx.GetObject(axisId,OpenMode.ForWrite);
        var entities=CivilGeometry.Property(axis,"Entities") ??
            throw new InvalidOperationException("No se encontraron las entidades del eje.");
        Point3d Point(AxisFrame f) => new(f.X/unit,f.Y/unit,0);
        int? previous=null;
        var scs=entities.GetType().GetMethods().Single(m=>m.Name=="AddFreeSCS" && m.GetParameters().Length==8);
        var args=scs.GetParameters();
        var length=Enum.Parse(args[4].ParameterType,"Length");
        var clothoid=Enum.Parse(args[7].ParameterType,"Clothoid");
        for(int i=0;i<design.Lines.Count;i++)
        {
            var (a,b)=design.Lines[i];
            var line=Call(entities,"AddFixedLine",Point(a),Point(b));
            if (CivilGeometry.Property(line,"EntityId") is not int next)
                throw new InvalidOperationException("No se pudo crear la tangente.");
            if(previous is int prior)
            {
                var c=design.Bends[i-1];
                if(scs.Invoke(entities,new object[]{prior,next,(c.PC-c.TS)/unit,(c.ST-c.PT)/unit,
                    length,1/Math.Abs(c.K)/unit,false,clothoid})==null)
                    throw new InvalidOperationException("Civil 3D rechazó una clotoide.");
            }
            previous=next;
        }
        axisType.GetProperty("ReferencePointStation")!.SetValue(axis,design.Lines[0].Start.Station/unit);
        var locate=axis.GetType().GetMethods().Single(x=>x.Name=="PointLocation" && x.GetParameters().Length==4);
        foreach(var row in roll.Edges)
        {
            object[] at=[row.Station/unit,0d,0d,0d];
            locate.Invoke(axis,at);
            var target=design.At(row.Station);
            if(!(double.Hypot((double)at[2]*unit-target.X,(double)at[3]*unit-target.Y)<=.005))
                throw new InvalidOperationException($"El eje nativo difiere en PK {row.Station:0.###}. Operación revertida.");
        }
        return axisId;
    }
}
