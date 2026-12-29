using System.Text.Json;
namespace Lumora.Civil3D;

public sealed partial class RoadProject
{
    public sealed record Conduit(Point3 A, Point3 B, double Diameter, double Thickness, double Header, double Cutoff);
    public sealed record Support(string Kind, Point3[] Toe, Point3[] Crest, double Height, double Width);
    public List<Conduit> Conduits { get; } = [];
    public List<Support> Supports { get; } = [];
    public List<Point3> TerrainChecks { get; } = [];
    public List<(Point3 A,Point3 B)> Divides { get; } = [];
    public List<string> HydraulicResults { get; } = [];
    private readonly HashSet<(int,int)> outlets = [];

    internal static double Rain(JsonElement h,double period,double minutes)
    {
        var rows=h.GetProperty("idf").EnumerateArray().Where(x=>Value(x,"period")==period)
            .Select(x=>(t:Value(x,"minutes"),i:Value(x,"rain"))).OrderBy(x=>x.t).ToArray();
        Check(rows.Length>=2 && rows[0].t>0 && minutes>=rows[0].t && minutes<=rows[^1].t);
        double value=0;
        for(int j=1;j<rows.Length;j++)
        {
            var a=rows[j-1]; var b=rows[j];
            Check(a.t<b.t && a.i>=b.i && b.i>0);
            if(minutes>=a.t && minutes<=b.t)
                value=a.i*Math.Pow(b.i/a.i,Math.Log(minutes/a.t)/Math.Log(b.t/a.t));
        }
        return value;
    }

    private double Runoff(JsonElement h,JsonElement stream,JsonElement result, Point3 inlet,
        double[] o,double[] x,double[] y)
    {
        var t=Value(stream,"duration");
        var rain=Rain(h,Value(stream,"period"),t);
        Check(!string.IsNullOrWhiteSpace(h.GetProperty("source").GetString()) &&
              h.GetProperty("source").GetString()==result.GetProperty("source").GetString());
        Match(t,Value(result,"duration"));
        Match(rain,Value(result,"rain"));
        var basin=result.GetProperty("basin");
        double area;
        if(stream.GetProperty("auto").GetBoolean())
        {
            var start=Vector(basin.GetProperty("origin"));
            var step=Value(h,"grid");
            Match(step,Value(basin,"step"));
            Check(step>=.25 && step<=100);
            Point3 World(double i,double j,double z)
            {
                Check(Math.Abs(i)<=160001 && Math.Abs(j)<=160001);
                var a=start[0]+step*i; var b=start[1]+step*j;
                return new Point3(o[0]+x[0]*a+y[0]*b,o[1]+x[1]*a+y[1]*b,z);
            }
            var outlet=basin.GetProperty("pour");
            int cx=outlet[0].GetInt32(), cy=outlet[1].GetInt32();
            Check(outlets.Add((cx,cy)));
            var snapped=World(cx+.5,cy+.5,inlet.Z);
            var offset=double.Hypot(inlet.X-snapped.X,inlet.Y-snapped.Y);
            Match(offset,Value(basin,"offset"));
            Check(offset<=Math.Max(step*.71,Value(h,"snap"))+1e-5);
            var probes=basin.GetProperty("probes");
            Check(probes.GetArrayLength() is >0 and <=64);
            foreach(var probe in probes.EnumerateArray())
                TerrainChecks.Add(World(probe[0].GetInt32()+.5,probe[1].GetInt32()+.5,o[2]+probe[2].GetDouble()));
            var contour=basin.GetProperty("outline");
            Check(contour.GetArrayLength() is >=4 and <=12000);
            long twice=0;
            var limits=new Dictionary<(int,int),int>();
            var used=new HashSet<(int,int,int,int)>();
            foreach(var line in contour.EnumerateArray())
            {
                var a=(line[0].GetInt32(),line[1].GetInt32());
                var b=(line[2].GetInt32(),line[3].GetInt32());
                Check(Math.Abs(a.Item1-b.Item1)+Math.Abs(a.Item2-b.Item2)==1 &&
                    used.Add((a.Item1,a.Item2,b.Item1,b.Item2)) && !used.Contains((b.Item1,b.Item2,a.Item1,a.Item2)));
                limits[a]=limits.GetValueOrDefault(a)+1;
                limits[b]=limits.GetValueOrDefault(b)-1;
                twice+=(long)a.Item1*b.Item2-(long)a.Item2*b.Item1;
                Divides.Add((World(a.Item1,a.Item2,inlet.Z),World(b.Item1,b.Item2,inlet.Z)));
            }
            var cells=basin.GetProperty("cells").GetInt32();
            Check(cells is >0 and <=160000 && twice==2L*cells && limits.Values.All(n=>n==0));
            area=cells*step*step/10000;
            Check(Math.Abs(area-Value(basin,"area"))<1e-8);
        }
        else
        {
            Check(basin.ValueKind==JsonValueKind.Null);
            area=Value(stream,"area");
        }
        Check(Math.Abs(area-Value(result,"area"))<1e-8);
        return rain*area*Value(stream,"runoff")/360;
    }

    internal static double Scour(double d,double q,double slope,double drop,double d16,double d84,double minutes)
    {
        Check(d>0 && q>0 && d16>0 && d84>=d16 && minutes>=30 && drop<=4*d && drop>=0);
        double ratio=drop/d;
        double ch=ratio<1?1+.22*ratio:ratio<2?1.22+.04*(ratio-1):1.26+.04*(ratio-2);
        double cs=slope<.02?1+1.5*slope:slope<.05?1.03+(slope-.02)*5/3:slope<.07?1.08+2*(slope-.05):1.12;
        double r=d/4;
        return r*cs*ch*2.27/Math.Pow(d84/d16,1d/6)*Math.Pow(q/(Math.Sqrt(9.81)*Math.Pow(r,2.5)),.39)*Math.Pow(minutes/316,.06);
    }

    private static (double Depth,double V) Critical(double d,double q)
    {
        double lo=0,hi=Math.PI,theta=0,area=0;
        for(int i=0;i<50;i++)
        {
            theta=(lo+hi)/2;
            area=d*d*(theta-Math.Sin(theta)*Math.Cos(theta))/4;
            if(9.81*area*area*area<q*q*d*Math.Sin(theta))lo=theta;
            else hi=theta;
        }
        return (d*(1-Math.Cos(theta))/2,q/area);
    }

    private static double Backwater(double d,double q,double slope,double length,double n,double k,double tail,double dc)
    {
        (double vh,double sf) Section(double z)
        {
            var angle=2*Math.Acos(1-2*z/d);
            var area=d*d*(angle-Math.Sin(angle))/8;
            var v=q/area;
            return (v*v/19.62,Math.Pow(n*v/Math.Pow(2*area/(d*angle),2d/3),2));
        }
        var depth=Math.Max(tail,dc);
        Check(depth<d);
        int steps=(int)Math.Clamp(Math.Ceiling(length/d),12,80);
        for(int j=0;j<steps;j++)
        {
            var (vh,sf)=Section(depth);
            double Residual(double z)
            {
                var state=Section(z);
                return z+state.vh-depth-vh+length/steps*(slope-(state.sf+sf)/2);
            }
            if(Residual(dc)>=0) return dc+Section(dc).vh;
            Check(Residual(d)>=0);
            double lo=dc,hi=d;
            for(int i=0;i<28;i++)
            {
                var mid=(lo+hi)/2;
                if(Residual(mid)<0)lo=mid;else hi=mid;
            }
            depth=hi;
        }
        return depth+(1+k)*Section(depth).vh;
    }

    private double CheckHeads(JsonElement w,JsonElement stream,JsonElement row,double flow,double span,double slope,
        double d,int count,out double extra,out double cutoff)
    {
        var h=w.GetProperty("hydro");
        var result=row.GetProperty("hydrology");
        var q=flow/count/(1-Value(w,"blockage")/100);
        var area=Math.PI*d*d/4;
        var f=q/(area*Math.Sqrt(d));
        var k=Value(w,"inletK");
        var n=Value(w,"manning");
        var tail=Value(stream,"tail");
        var (dc,vc)=Critical(d,q);
        Match(dc,Value(result,"critical"));
        double Free(double factor,double z,double speed)=>z+speed*speed/19.62+d*(.0098*Math.Pow(1.811*factor,2)-.5*slope);
        double Drowned(double factor)=>d*(.0398*Math.Pow(1.811*factor,2)+.67-.5*slope);
        double hi;
        if(f<=1.93)hi=Free(f,dc,vc);
        else if(f>=2.21)hi=Drowned(f);
        else {
            var end=Critical(d,1.93*area*Math.Sqrt(d));
            var t=(f-1.93)/.28;
            hi=(1-t)*Free(1.93,end.Depth,end.V)+t*Drowned(2.21);
        }
        var v=q/area;
        var ho=Math.Max(tail,(dc+d)/2)+(1+k)*v*v/19.62+span*(Math.Pow(n*v/Math.Pow(d/4,2d/3),2)-slope);
        if(ho<.75*d)ho=Backwater(d,q,slope,span,n,k,tail,dc);
        Match(hi,Value(result,"inletHead"));
        Match(ho,Value(result,"outletHead"));
        Check((hi>=ho?"inlet":"outlet")==result.GetProperty("control").GetString());
        var drop=Value(stream,"drop");
        var scour=result.GetProperty("scour");
        cutoff=0;
        string risk="socavación pendiente";
        if(stream.GetProperty("granular").GetBoolean() && drop<=4*d)
        {
            var depth=Scour(d,flow/count,slope,drop,Value(stream,"d16"),Value(stream,"d84"),Value(stream,"peak"));
            Match(depth,Value(scour,"depth"));
            cutoff=Math.Max(0,drop+depth-Value(row,"thickness")-.15);
            risk=$"socavación {depth:0.###} m";
        }
        else Check(scour.ValueKind==JsonValueKind.Null);
        Match(cutoff,Value(result,"cutoff"));
        var concrete=cutoff*Value(h,"headWidth")*(d+2*Value(row,"thickness")+.3)*count;
        extra=concrete*Value(h,"footRate");
        Match(concrete,Value(result,"concrete"));
        Match(extra,Value(result,"extra"));
        HydraulicResults.Add($"PK {row.GetProperty("pk").GetDouble():0.##} · {Value(result,"area"):0.###} ha · Q {flow:0.###} m³/s · entrada {hi:0.###} m · salida {ho:0.###} m · {risk}");
        return Math.Max(hi,ho);
    }
}
