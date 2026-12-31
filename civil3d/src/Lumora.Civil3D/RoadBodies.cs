using Autodesk.AutoCAD.DatabaseServices;
using Autodesk.AutoCAD.Geometry;

namespace Lumora.Civil3D;

public sealed partial class CivilApplication
{
    // All dimensions in the exchange file are metres. Stay in the profile transaction.
    static void DrawBodies(Database db,Transaction tx,RoadProject project,string? tin,double unit)
    {
        if(project.Conduits.Count+project.Supports.Count+project.BridgeBodies.Count==0) return;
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
        foreach(var pipe in project.Downpipes)
        {
            var r=pipe.Diameter/2;
            Tube(Point(pipe.Points[0],r),Point(pipe.Points[1],r),r/unit,r*1.1/unit,0,0);
        }
        foreach(var channel in project.Channels)
        {
            var pts=channel.Points;
            Point3d[]? previous=null;
            for(int i=0;i<pts.Length;i++)
            {
                var delta=Point(pts[Math.Min(i+1,pts.Length-1)])-Point(pts[Math.Max(0,i-1)]);
                var normal=Vector3d.ZAxis.CrossProduct(delta).GetNormal();
                Point3d At(double offset,double rise)=>Point(pts[i],rise)+normal*(offset/unit);
                double h=channel.Height,b=channel.Bottom/2,w=b+h*channel.Bank;
                Point3d[] ring=b>0?[At(-w,h),At(-b,0),At(b,0),At(w,h)]:[At(-w,h),At(0,0),At(w,h)];
                if(previous!=null)
                {
                    for(int k=1;k<ring.Length;k++)
                    {
                        using var face=new Face(previous[k-1],previous[k],ring[k],ring[k-1],true,true,true,true);
                        Add(face,4);
                    }
                }
                previous=ring;
            }
        }
        foreach(var body in project.BridgeBodies)
        {
            var center=Point(body.Center);
            var axis=(Point(body.Axis)-center).GetNormal();
            using var solid=new Solid3d();
            if(body.Round)
            {
                double radius=body.Width/(2*unit);
                solid.CreateFrustum(body.Height/unit,radius,radius,radius);
            }
            else solid.CreateBox(body.Length/unit,body.Width/unit,body.Height/unit);
            solid.TransformBy(Matrix3d.AlignCoordinateSystem(Point3d.Origin,Vector3d.XAxis,Vector3d.YAxis,Vector3d.ZAxis,
                center,axis,Vector3d.ZAxis.CrossProduct(axis),Vector3d.ZAxis));
            Add(solid,body.Color);
        }
        foreach(var (corners,depth) in project.DeckPanels)
        {
            using var ring=new Polyline3d(Poly3dType.SimplePoly,new Point3dCollection(corners.Select(x=>Point(x)).ToArray()),true);
            using var solid=new Solid3d();
            var options=new SweepOptionsBuilder { Align=SweepOptionsAlignOption.NoAlignment };
            solid.CreateExtrudedSolid(ring,-Vector3d.ZAxis*(depth/unit),options.ToSweepOptions());
            Add(solid,9);
        }
        foreach(var piece in project.Protections)
        {
            var delta=Point(piece.B)-Point(piece.A);
            var direction=new Vector3d(delta.X,delta.Y,0).GetNormal();
            var side=Vector3d.ZAxis.CrossProduct(direction);
            Point3d Edge(double f,double t)=>Point(piece.B,-piece.Drop)+direction*(f/unit)+side*(t/unit);
            var start=piece.Offset;
            var end=start+piece.Length;
            using var ring=new Polyline3d(Poly3dType.SimplePoly,new Point3dCollection([
                Edge(start,-piece.StartWidth/2),Edge(start,piece.StartWidth/2),
                Edge(end,piece.EndWidth/2),Edge(end,-piece.EndWidth/2)]),true);
            using var solid=new Solid3d();
            var options=new SweepOptionsBuilder { Align=SweepOptionsAlignOption.NoAlignment };
            solid.CreateExtrudedSolid(ring,-Vector3d.ZAxis*(piece.Depth/unit),options.ToSweepOptions());
            Add(solid,piece.Stone?(short)32:(short)9);
        }
        foreach(var (corners,depth) in project.FloodCells)
        {
            using var face=new Face(Point(corners[0]),Point(corners[1]),Point(corners[2]),Point(corners[3]),true,true,true,true);
            Add(face,depth>=.3?(short)6:depth>=.1?(short)5:(short)4);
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

