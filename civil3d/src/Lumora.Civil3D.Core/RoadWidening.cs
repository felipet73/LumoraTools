using System.Text.Json;

namespace Lumora.Civil3D;

public sealed partial class RollReport
{
    private static readonly JsonElement WidthTable = Load("road_widen.json");
    public bool HasTruck { get; private set; }
    public bool NeedsWidth => arcs.Any(c=>c.Width>0);
    public int SpiralCount => arcs.Count(c=>c.In>0)*2;

    private static void VerifyTruck(JsonElement truck, JsonElement report, double start, double end)
    {
        Check(truck.GetProperty("roadClass").GetString() is "C1" or "C2" or "C3" &&
            D(truck,"width") is >=1 and <=4 && D(truck,"base") is >=2 and <=14 &&
            D(truck,"nose") is >=0 and <=4 && D(truck,"tail") is >=0 and <=6 &&
            D(truck,"base")+D(truck,"nose")+D(truck,"tail")<=20 &&
            D(truck,"steer") is >=5 and <=65 && D(truck,"margin") is >=0 and <=1 && D(truck,"minimum") is >=0 and <=6);
        var paths=report.GetProperty("sweeps");
        Check(paths.GetArrayLength()==2 && report.GetProperty("widths").GetArrayLength()==report.GetProperty("stations").GetArrayLength());
        int dir=1;
        foreach(var path in paths.EnumerateArray())
        {
            var pk=D(path,"pk");
            var turn=D(path,"turnPk");
            double angle=D(path,"angle"), gap=D(path,"gap");
            Check(D(path,"direction")==dir && gap+1e-6>=D(truck,"margin") && double.IsFinite(gap)
                && angle>=0 && angle<=D(truck,"steer")+1e-6 && pk>=start-1e-6 && pk<=end+1e-6
                && turn>=start-1e-6 && turn<=end+1e-6);
            var track=path.GetProperty("track");
            Check(track.GetArrayLength() is >=2 and <=3001);
            double last=dir==1 ? start : end;
            foreach(var row in track.EnumerateArray())
            {
                var station=row[0].GetDouble();
                Check((station-last)*dir>=-1e-7 && Math.Abs(station-last)<=2.00001 &&
                    double.IsFinite(row[1].GetDouble()) && row[2].GetDouble()>=gap-1e-7);
                last=station;
            }
            Check(Near(last,dir==1?end:start));
            dir=-dir;
        }
    }

    private static double Widen(JsonElement c, JsonElement truck, int speed, double left, double right)
    {
        double radius=D(c,"radius"), minimum=D(truck,"minimum");
        var col=(speed-50)/10;
        var values=WidthTable.GetProperty(truck.GetProperty("roadClass").GetString()!);
        var radii=WidthTable.GetProperty("radius");
        double? table=null;
        if (col>=0 && radius<=1500.0001)
            for(int i=0;i<radii.GetArrayLength();i++)
            {
                if (radii[i].GetDouble()>radius+.0001) continue;
                if(values[i].GetArrayLength()>col) table=values[i][col].GetDouble()/10;
                break;
            }
        if(table.HasValue) Check(Near(D(c,"table"),table.Value));
        else Check(minimum>0 && c.GetProperty("table").ValueKind==JsonValueKind.Null);
        double inside=radius-Math.Max(left,right), axle=D(truck,"base"), half=D(truck,"width")/2;
        Check(inside>axle+half);
        var rear=Math.Sqrt(inside*inside-axle*axle);
        var need=double.Hypot(rear+half,axle+D(truck,"nose"))-rear+half+2*D(truck,"margin");
        var width=Math.Max(Math.Max(table??0,minimum),Math.Ceiling(20*(need-Math.Min(left,right)))/10);
        Check(width<=6 && Near(width,D(c,"width")));
        return width;
    }

    private (double Left, double Right) WidthAt(double pk)
    {
        foreach (var a in arcs)
        {
            if (a.Width<=0 || pk<a.PC-a.Entry || pk>a.PT+a.Exit) continue;
            double add=a.Width*Math.Min(1,Math.Min(1+(pk-a.PC)/a.Entry,1+(a.PT-pk)/a.Exit));
            if(a.In>0) return (left+add/2,right+add/2);
            return a.Side>0 ? (left+add,right) : (left,right+add);
        }
        return (left,right);
    }

    // Independent Simpson integration of curvature over each observed station interval.
    internal static (double X,double Y,double Angle) Spiral(double t,double length,double k0,double k1)
    {
        double x=0,y=0;
        const int n=128;
        for(int i=0;i<=n;i++)
        {
            double f=(double)i/n, angle=t+length*f*(k0+f*(k1-k0)/2);
            int w=(i==0||i==n) ? 1 : (i%2==0?2:4);
            x-=w*Math.Sin(angle);
            y+=w*Math.Cos(angle);
        }
        return (x*length/(3*n),y*length/(3*n),length*(k0+k1)/2);
    }
}
