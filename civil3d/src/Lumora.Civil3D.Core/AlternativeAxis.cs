using System.Text.Json;

namespace Lumora.Civil3D;

public record AxisBend(double TS, double PC, double PT, double ST, double K);
public record AxisFrame(double Station, double X, double Y, double Angle);

/// Reintegrate in drawing coordinates, never trust XY in the JSON to locate a new alignment.
public sealed class AlternativeAxis
{
    private readonly JsonElement data;
    private readonly double limit;
    public IReadOnlyList<AxisBend> Bends { get; }
    public int Option { get; }
    public double Shift { get; private set; }
    public List<(AxisFrame Start, AxisFrame End)> Lines { get; } = [];
    private readonly List<(AxisFrame Start,double End,double K0,double K1)> pieces = [];

    internal AlternativeAxis(JsonElement value,double shift,AxisBend[] curves)
    {
        data=value.Clone();
        limit=shift;
        Bends=curves;
        Option=data.GetProperty("option").GetInt32();
        Require(Option is >=0 and <5);
    }

    private static void Require(bool pass)
    {
        if(!pass) throw new InvalidDataException("El alineamiento no coincide con la propuesta, los empalmes o el desplazamiento permitido.");
    }

    private static AxisFrame Step(AxisFrame f,double end,double k0,double k1)
    {
        var delta=RollReport.Spiral(f.Angle,end-f.Station,k0,k1);
        return new(end,f.X+delta.X,f.Y+delta.Y,f.Angle+delta.Angle);
    }

    private static double Distance(AxisFrame a,AxisFrame b) => double.Hypot(b.X-a.X,b.Y-a.Y);

    public AxisFrame At(double station)
    {
        var s=pieces.First(p=>p.End>=station-1e-7);
        var k=s.K0+(s.K1-s.K0)*(station-s.Start.Station)/(s.End-s.Start.Station);
        return Step(s.Start,station,s.K0,k);
    }

    internal void Verify((double pk,double x,double y,double t)[] frames)
    {
        pieces.Clear();
        Lines.Clear();
        Shift=0;
        var begin=frames.First();
        var end=frames.Last();
        var current=new AxisFrame(begin.pk,begin.x,begin.y,begin.t);
        void Add(double to,double k0=0,double k1=0)
        {
            Require(to>current.Station);
            var after=Step(current,to,k0,k1);
            if(k0==0 && k1==0) Lines.Add((current,after));
            pieces.Add((current,to,k0,k1));
            current=after;
        }
        foreach(var c in Bends)
        {
            Add(c.TS);
            Add(c.PC,0,c.K);
            Add(c.PT,c.K,c.K);
            Add(c.ST,c.K,0);
        }
        Add(end.pk);
        var supplied=data.GetProperty("segments");
        Require(supplied.GetArrayLength()==pieces.Count);
        for(int i=0;i<pieces.Count;i++)
        {
            var a=supplied[i];
            var p=pieces[i];
            Require(Math.Abs(a[0].GetDouble()-p.Start.Station)<1e-5 && Math.Abs(a[1].GetDouble()-p.End)<1e-5 &&
                    Math.Abs(a[2].GetDouble()-p.K0)<1e-8 && Math.Abs(a[3].GetDouble()-p.K1)<1e-8);
        }
        var source=data.GetProperty("source");
        Require(source.GetArrayLength()==Bends.Count);
        var original=new List<AxisBend>();
        for(int i=0;i<Bends.Count;i++)
        {
            var a=source[i].EnumerateArray().Select(v=>v.GetDouble()).ToArray();
            Require(a.Length==6 && a.All(double.IsFinite) && a[4]>0 && Math.Abs(a[5])==1 &&
                a[0]<=a[1] && a[1]<a[2] && a[2]<=a[3] &&
                a[0]>=(i==0?begin.pk:original[^1].ST) && a[3]<=end.pk &&
                a.Take(4).All(pk=>frames.Any(f=>Math.Abs(pk-f.pk)<1e-5)));
            var c=Bends[i];
            Require(Math.Abs(a[1]-a[0]-a[3]+a[2])<1e-5 && Math.Abs(a[0]+a[3]-c.TS-c.ST)<1e-5 &&
                Math.Abs((a[2]-a[0])*a[5]/a[4]-(c.PT-c.TS)*c.K)<1e-6);
            original.Add(new(a[0],a[1],a[2],a[3],a[5]/a[4]));
        }

        // Check every original chord and local offset on the same <=1 m grid as Blender.
        int count=(int)Math.Ceiling(end.pk-begin.pk), j=0;
        Require(count is >=1 and <=6000);
        double Grid(int n) => begin.pk+n*(end.pk-begin.pk)/count;
        for(int i=1;i<frames.Length;i++)
        {
            var a=frames[i-1];
            var b=frames[i];
            Require(b.pk>a.pk);
            var from=new AxisFrame(a.pk,a.x,a.y,a.t);
            var to=new AxisFrame(b.pk,b.x,b.y,b.t);
            var c=original.Find(x=>a.pk>=x.TS-1e-6 && b.pk<=x.ST+1e-6);
            double K(double pk) => c==null ? 0 :
                c.K*Math.Clamp(pk<c.PC-1e-6?(pk-c.TS)/(c.PC-c.TS):pk>c.PT+1e-6?(c.ST-pk)/(c.ST-c.PT):1,0,1);
            var actual=Step(from,b.pk,K(a.pk),K(b.pk));
            Require(Distance(actual,to)<=.005 && Math.Abs(Math.IEEERemainder(actual.Angle-b.t,Math.Tau))<1e-6);
            Shift=Math.Max(Shift,Distance(At(b.pk),to));
            while(j<count && Grid(j)<b.pk)
            {
                var pk=Grid(j++);
                Shift=Math.Max(Shift,Distance(At(pk),Step(from,pk,K(a.pk),K(pk))));
            }
        }
        Require(Shift<=limit+1e-6 && Math.Abs(Shift-data.GetProperty("shift").GetDouble())<.005 &&
            double.Hypot(current.X-end.x,current.Y-end.y)<=.005 &&
            Math.Abs(Math.IEEERemainder(current.Angle-end.t,Math.Tau))<1e-6);
    }
}
