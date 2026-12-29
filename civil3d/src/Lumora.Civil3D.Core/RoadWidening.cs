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
        bool articulated = truck.TryGetProperty("trailer",out var trailer);
        if (articulated)
        {
            var kind=trailer.GetProperty("kind").GetString();
            Check(D(trailer,"base") is >=2 and <=15 && D(trailer,"width") is >=1 and <=4 &&
                D(trailer,"nose") is >=0 and <=4 && D(trailer,"tail") is >=0 and <=6 &&
                D(trailer,"joint") is >=5 and <=85 && D(trailer,"hitch") is >=-1.5 and <=5 &&
                (kind=="semi" && D(trailer,"hitch")<=D(truck,"tail") ||
                 kind=="drawbar" && D(trailer,"hitch")>=D(truck,"tail")));
        }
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
            Check(articulated==path.TryGetProperty("rearTrack",out var rear));
            if (articulated)
            {
                double joint=D(path,"joint"), station=D(path,"jointPk");
                Check(joint>=0 && joint<=D(trailer,"joint")+1e-6 && station>=start-1e-6 && station<=end+1e-6 &&
                    rear.GetArrayLength()==track.GetArrayLength() && path.GetProperty("rearFootprint").GetArrayLength()==4);
                for(int i=0; i<rear.GetArrayLength(); i++)
                {
                    var a=rear[i];
                    var front=track[i];
                    Check(front.GetArrayLength()==5);
                    Check(a.GetArrayLength()==4 && a.EnumerateArray().All(x=>double.IsFinite(x.GetDouble())) &&
                          Near(a[0].GetDouble(),track[i][0].GetDouble()) && a[3].GetDouble()>=0 && a[3].GetDouble()<=joint+1e-6);
                    // Recover the hitch triangle from both axle paths independently.
                    double tractor=D(truck,"base")+D(trailer,"hitch"), wheelbase=D(trailer,"base");
                    double chord=double.Hypot(a[1].GetDouble()-front[3].GetDouble(),a[2].GetDouble()-front[4].GetDouble());
                    Check(Near(chord,Math.Sqrt(tractor*tractor+wheelbase*wheelbase+
                        2*tractor*wheelbase*Math.Cos(a[3].GetDouble()*Math.PI/180))));
                }
            }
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
        if (truck.TryGetProperty("trailer",out var trailer))
        {
            double len=D(trailer,"base"), w=D(trailer,"width")/2;
            double axle2=inside*inside-axle*axle+Math.Pow(D(trailer,"hitch"),2)-len*len;
            Check(axle2>0);
            var inner=Math.Sqrt(axle2);
            var outer=double.Hypot(inner+w,Math.Max(len+D(trailer,"nose"),D(trailer,"tail")));
            need=Math.Max(need,2*(D(truck,"margin")+Math.Max(inside-inner+w,outer-inside)));
        }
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
