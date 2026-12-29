using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

namespace Lumora.Civil3D;

public sealed partial class CivilApplication
{
    // All dimensions in the exchange file are metres. Stay in the profile transaction.
    static void DrawBodies(Database db,Transaction tx,RoadProject project,string? tin,double unit)
    {
        if(project.Conduits.Count+project.Supports.Count==0) return;
        var table=(BlockTable)tx.GetObject(db.BlockTableId,OpenMode.ForRead);
        var space=(BlockTableRecord)tx.GetObject(table[BlockTableRecord.ModelSpace],OpenMode.ForWrite);
        Point3d Point(Point3 p,double shift=0)=>new(p.X/unit,p.Y/unit,(p.Z+shift)/unit);
        void Add(Entity e,short color)
        {
            e.SetDatabaseDefaults(db);
            e.ColorIndex=color;
            space.AppendEntity(e);
            tx.AddNewlyCreatedDBObject(e,true);
        }
        if(project.TerrainChecks.Count>0)
        {
            if(tin==null || !tin.StartsWith("TIN/")) throw new InvalidOperationException("Se requiere la superficie de origen.");
            var id=db.GetObjectId(false,new Handle(Convert.ToInt64(tin[4..],16)),0);
            var surface=tx.GetObject(id,OpenMode.ForRead);
            double? Level(Point3 p)=>CivilGeometry.Invoke(surface,"FindElevationAtXY",p.X/unit,p.Y/unit) as double?;
            foreach(var p in project.TerrainChecks)
                if(Level(p) is not double z || !double.IsFinite(z) || Math.Abs(z*unit-p.Z)>.01)
                    throw new InvalidOperationException("El TIN cambió o no cubre la cuenca. Vuelve a delimitar en Blender.");
            Point3d Border(Point3 p)=>new(p.X/unit,p.Y/unit,(Level(p)??p.Z/unit)+.1/unit);
            foreach(var edge in project.Divides)
            {
                using var line=new Line(Border(edge.A),Border(edge.B));
                Add(line,4);
            }
        }
        void Tube(Point3d a,Point3d b,double inside,double outside,double header,double cutoff)
        {
            var axis=(b-a).GetNormal();
            var side=Vector3d.ZAxis.CrossProduct(axis).GetNormal();
            var up=axis.CrossProduct(side);
            double len=a.DistanceTo(b);
            void Body(Point3d center,double length,double r,double bore,double extra,bool box)
            {
                using var solid=new Solid3d();
                using var hole=new Solid3d();
                if(box)
                {
                    solid.CreateBox(2*r,2*r+extra,length);
                    solid.TransformBy(Matrix3d.Displacement(-Vector3d.YAxis*(extra/2)));
                }
                else solid.CreateFrustum(length,r,r,r);
                hole.CreateFrustum(length*1.1,bore,bore,bore);
                solid.BooleanOperation(BooleanOperationType.BoolSubtract,hole);
                solid.TransformBy(Matrix3d.AlignCoordinateSystem(Point3d.Origin,Vector3d.XAxis,Vector3d.YAxis,Vector3d.ZAxis,
                    center,side,up,axis));
                Add(solid,box?(short)30:(short)4);
            }
            Body(a+axis*(len/2),len,outside,inside,0,false);
            if(header<=0)return;
            var thickness=header*len/double.Hypot(b.X-a.X,b.Y-a.Y);
            Body(a+axis*(thickness/2),thickness,outside+.15/unit,outside,0,true);
            Body(b-axis*(thickness/2),thickness,outside+.15/unit,outside,cutoff,true);
        }
        foreach(var pipe in project.Conduits)
        {
            var r=pipe.Diameter/2;
            Tube(Point(pipe.A,r),Point(pipe.B,r),r/unit,(r+pipe.Thickness)/unit,pipe.Header/unit,pipe.Cutoff/unit);
        }
        foreach(var item in project.Supports)
        {
            for(int i=1;i<item.Toe.Length;i++)
            {
                var a=Point(item.Toe[i-1]); var b=Point(item.Toe[i]);
                var c=Point(item.Crest[i-1]); var d=Point(item.Crest[i]);
                if(item.Kind=="wall")
                {
                    Point3d Rear(Point3d p,Point3d q)=>p+new Vector3d(q.X-p.X,q.Y-p.Y,0).GetNormal()*(item.Width/unit);
                    void Prism(Point3d u,Point3d v,Point3d w)
                    {
                        using var ring=new Polyline3d(Poly3dType.SimplePoly,new Point3dCollection([u,v,w]),true);
                        using var solid=new Solid3d();
                        var sweep=new SweepOptionsBuilder();
                        sweep.Align=SweepOptionsAlignOption.NoAlignment;
                        solid.CreateExtrudedSolid(ring,Vector3d.ZAxis*(item.Height/unit),sweep.ToSweepOptions());
                        Add(solid,30);
                    }
                    Prism(a,b,Rear(b,d));
                    Prism(a,Rear(b,d),Rear(a,c));
                }
                if(item.Kind is "mesh" or "both")
                {
                    using var face=new Face(a,b,d,c,true,true,true,true);
                    Add(face,3);
                }
                if(item.Kind is "drain" or "both")
                {
                    var shift=Vector3d.ZAxis*(item.Width/unit);
                    Tube(a-shift,b-shift,.45*item.Width/unit,.5*item.Width/unit,0,0);
                }
            }
        }
    }
}

