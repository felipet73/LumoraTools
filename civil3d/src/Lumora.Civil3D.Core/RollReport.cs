using System.Text.Json;

namespace Lumora.Civil3D;

public record BankStation(double Station, double Left, double Right, double LeftWidth, double RightWidth);
public sealed partial class RollReport
{
    public List<BankStation> Edges { get; } = new();
    public AlternativeAxis? Alignment { get; }
    public int Count => arcs.Count;
    private readonly List<Arc> arcs = new();
    private record Arc(double PC, double PT, double Radius, int Side, double E, double Run, double Start, double End,
        double Width, double In, double Out, double Entry, double Exit);
    private readonly double left, right;
    private static readonly JsonElement Table = Load();

    private static JsonElement Load(string key="road_roll.json")
    {
        using var stream = typeof(RollReport).Assembly.GetManifestResourceStream(key)!;
        using var json = JsonDocument.Parse(stream);
        return json.RootElement.Clone();
    }

    static double D(JsonElement obj, string key) => obj.GetProperty(key).GetDouble();
    static void Check(bool ok)
    {
        if (!ok) throw new InvalidDataException("Revisa las secciones, radios, transiciones y drenaje de la propuesta de peralte.");
    }
    static bool Near(double a, double b) => Math.Abs(a-b) < .00001;

    internal RollReport(JsonElement criteria, JsonElement report, GradeProposal proposal)
    {
        var points = proposal.Points;
        var p = criteria.GetProperty("roll");
        var r = report.GetProperty("roll");
        int speed = criteria.GetProperty("speed").GetInt32(), i = speed / 10 - 4;
        var cap = p.GetProperty("zone").GetString() switch
        {
            "urban" => 4, "suburban" => 6, "plain" => 8, "mountain" => 10, _ => 0
        };
        var factor = p.GetProperty("lanes").GetInt32() switch
        {
            2 => 1, 3 => 1.2, 4 => 1.5, 6 => 2, _ => 0
        };
        double crown = D(p,"crown"), minRun = D(p,"minRun");
        left = D(r,"left");
        right = D(r,"right");
        Check(i is >= 0 and <= 5 && speed % 10 == 0 && cap > 0 && cap == D(r,"cap")
            && factor > 0 && minRun is >= 0 and <= 2000 && left > .1 && right > .1
            && crown is >= 1.5 and <= 3 && crown == D(r,"crown") && r.GetProperty("applied").GetBoolean()
            && r.GetProperty("drain").GetArrayLength() == 0);
        HasTruck=p.TryGetProperty("truck",out var truck);
        if(HasTruck)
        {
            Check(p.GetProperty("lanes").GetInt32()==2);
            VerifyTruck(truck,r,points[0].Station,points[^1].Station);
        }
        else Check(!r.TryGetProperty("widths",out _) && !r.TryGetProperty("sweeps",out _));
        var limit = Table.GetProperty("friction")[i].GetDouble();
        double q = speed * speed / 127d;
        var minimum = Math.Max(Table.GetProperty("radii").GetProperty(cap.ToString())[i].GetDouble(), q/(limit+cap/100d));
        var required = points.Select(pt=>pt.Station).ToList();
        foreach (var c in r.GetProperty("curves").EnumerateArray())
        {
            double radius = D(c,"radius"), e = cap;
            if (cap == 4)
                e = q/radius+crown/100 <= limit ? -crown : cap;
            else
            {
                var row = Table.GetProperty("tenths").GetProperty(cap.ToString())[i];
                for (int j = 0; j < row.GetArrayLength(); j++)
                {
                    if (Table.GetProperty("radius")[j].GetDouble() > radius + .0001) continue;
                    e = row[j].GetInt32() == 0 ? -crown : Math.Max(crown,row[j].GetDouble()/10);
                    break;
                }
            }
            double f = q/radius-e/100;
            Check(radius+1e-6 >= minimum && Math.Abs(f) <= limit+1e-8 && Near(D(c,"minimum"),minimum)
                && Near(D(c,"e"),e) && Near(D(c,"f"),f) && Near(D(c,"limit"),limit)
                && Near(D(c,"speedLimit"),Math.Sqrt(127*radius*(limit+e/100))));
            double pc = D(c,"pc"), pt = D(c,"pt");
            int side = c.GetProperty("side").GetInt32();
            var key = (2*(int)Math.Ceiling(e/2)).ToString();
            double width=HasTruck ? Widen(c,truck,speed,left,right) : 0;
            double si=HasTruck ? D(c,"spiralIn") : 0, so=HasTruck ? D(c,"spiralOut") : 0;
            double half=Math.Max(left,right)+(si>0?width/2:width);
            double run = e <= 0 ? 0 : Math.Max(minRun, Table.GetProperty("run").GetProperty(key)[i].GetDouble()
                * Math.Max(factor, half/3.65));
            double entry=si>0 ? si : Math.Max(run,width>0 ? 30 : 0);
            double exit=so>0 ? so : Math.Max(run,width>0 ? 30 : 0);
            double ratio=run>0 ? crown/e : 0, start=pc-entry*(1+ratio), end=pt+exit*(1+ratio);
            if(HasTruck)
                Check(si>=0 && so>=0 && (si==0)==(so==0) && entry+1e-6>=run && exit+1e-6>=run &&
                    Near(pc-si,D(c,"ts")) && Near(pt+so,D(c,"st")) &&
                    Near(Math.Sqrt(si*radius),D(c,"Ain")) && Near(Math.Sqrt(so*radius),D(c,"Aout")) &&
                    Near(entry,D(c,"inLength")) && Near(exit,D(c,"outLength")) &&
                    Near(pc-entry,D(c,"wideStart")) && Near(pt+exit,D(c,"wideEnd")));
            Check(pt>pc && side is 1 or -1 && start+1e-6 >= (arcs.Count>0 ? arcs[^1].End : points[0].Station)
                && end<=points[^1].Station+1e-6 && Near(run,D(c,"run")) && Near(start,D(c,"begin"))
                && Near(end,D(c,"end")) && Near(pc-entry,D(c,"zeroIn")) && Near(pt+exit,D(c,"zeroOut")));
            arcs.Add(new(pc,pt,radius,side,e,run,start,end,width,si,so,entry,exit));
            required.AddRange([start,pc-entry,pc-entry*(1-ratio),pc,pt,pt+exit*(1-ratio),pt+exit,end]);
        }

        var rows = r.GetProperty("stations");
        Check(rows.GetArrayLength() is >=3 and <=2000);
        double[] prior = [double.NaN,double.NaN];
        var capture = D(criteria,"capture");
        var outlets = criteria.GetProperty("outlets").EnumerateArray().Select(x=>x.GetDouble())
            .Where(x=>x>=points[0].Station && x<=points[^1].Station).ToArray();
        Check(capture is >=0 and <=100);
        bool ice = p.GetProperty("ice").GetBoolean();
        foreach (var (idx,len) in proposal.Curves)
            required.AddRange([points[idx].Station-len/2,points[idx].Station+len/2]);
        double[]? before = null;
        foreach (var row in rows.EnumerateArray())
        {
            var a = row.EnumerateArray().Select(x=>x.GetDouble()).ToArray();
            Check(a.Length==6 && a.All(double.IsFinite));
            double pk = a[0], l = -crown, h = -crown;
            Check(pk>=points[0].Station-1e-6 && pk<=points[^1].Station+1e-6);
            var arc = arcs.Find(c=>c.Run>0 && pk>=c.Start-1e-6 && pk<=c.End+1e-6);
            if (arc != null)
            {
                double outside = Math.Max(-crown,arc.E*Math.Min(1, Math.Min((pk-arc.PC+arc.Entry)/arc.Entry,(arc.PT+arc.Exit-pk)/arc.Exit)));
                double inside = -Math.Max(crown,outside);
                (l,h) = arc.Side>0 ? (inside,outside) : (outside,inside);
            }
            double Z(int k) => points[k].Original + points[k].Offset;
            double G(int k) => (Z(k+1)-Z(k))/(points[k+1].Station-points[k].Station);
            int index = Math.Clamp(points.FindLastIndex(x=>x.Station<=pk),0,points.Count-2);
            double z = Z(index)+(pk-points[index].Station)*G(index);
            foreach (var (k,len) in proposal.Curves)
            {
                double distance = pk-points[k].Station+len/2;
                if (distance>=0 && distance<=len)
                    z = Z(k)+(distance-len/2)*G(k-1)+(G(k)-G(k-1))*distance*distance/(2*len);
            }
            var (wl,wr)=WidthAt(pk);
            if (HasTruck)
            {
                var widths=r.GetProperty("widths")[Edges.Count];
                Check(Near(wl,widths[0].GetDouble()) && Near(wr,widths[1].GetDouble()));
            }
            Check(Near(a[1],l) && Near(a[2],h) && Near(a[3],z)
                && Near(a[4],z+l*wl/100) && Near(a[5],z+h*wr/100));
            if (before != null)
            {
                double length = pk-before[0], g = 100*(z-before[3])/length, change=0;
                Check(length>0);
                foreach (var (k,len) in proposal.Curves)
                    if (Math.Abs((pk+before[0])/2-points[k].Station)<len/2)
                        change = 100*(G(k)-G(k-1))*length/len;
                for (int j=0;j<2;j++)
                {
                    double u=before[j+1], w=a[j+1];
                    double w0=j==0?Edges[^1].LeftWidth:Edges[^1].RightWidth, w1=j==0?wl:wr;
                    double d0=(w0*(w-u)+u*(w1-w0))/length, d1=(w1*(w-u)+w*(w1-w0))/length;
                    foreach (var (cross,grade,delta) in new[]{(u,g-change/2,d0),(w,g+change/2,d1)})
                    {
                        var edge = grade+delta;
                        if (ice) Check(double.Hypot(cross,Math.Max(Math.Abs(edge),Math.Abs(grade)))<=10.000001);
                        if (Math.Abs(cross)<1e-5) Check(grade*edge>0 && Math.Min(Math.Abs(edge),Math.Abs(grade))>=.499999);
                    }
                    double first=g-change/2+d0, last=g+change/2+d1;
                    double t = prior[j]<-1e-7 && first>=-1e-7 ? 0 : first<0 && last>0 ? -first/(last-first) : -1;
                    if (t>=0 && u+(w-u)*t<=0)
                        Check(outlets.Any(x=>Math.Abs(x-before[0]-t*length)<=capture));
                    prior[j]=last;
                }
            }
            Edges.Add(new(pk,z+l*wl/100,z+h*wr/100,wl,wr));
            before=a;
        }
        Check(p.TryGetProperty("alignment",out var spec)==r.TryGetProperty("alignment",out var generated));
        if (generated.ValueKind!=JsonValueKind.Undefined)
        {
            Check(HasTruck && arcs.Count is >=1 and <=12 && points[^1].Station-points[0].Station<=6000);
            double jerk=D(spec,"jerk"), step=D(spec,"step");
            Check(jerk is >=.3 and <=1 && step is >=1 and <=50 && D(spec,"shift") is >=.01 and <=50);
            foreach(var c in arcs)
                Check(c.In>0 && Near(c.In,c.Out) && Near(c.In/step,Math.Round(c.In/step)) &&
                    c.In+1e-6>=Math.Max(minRun,Math.Pow(speed/3.6,3)/(jerk*c.Radius)) &&
                    (c.Width==0 || c.In>=30-1e-6) && (c.PT-c.PC+c.In)/c.Radius<=Math.PI/2+1e-6);
            Alignment = new AlternativeAxis(generated,D(spec,"shift"),
                arcs.Select(c=>new AxisBend(c.PC-c.In,c.PC,c.PT,c.PT+c.Out,c.Side/c.Radius)).ToArray());
        }
        Check(required.All(pk=>Edges.Any(x=>Near(x.Station,pk))));
    }

    internal void VerifySections(CrossSection[] sections, double unit)
    {
        // Reconstruct each chord from the original cross sections. Reject stale
        // horizontal geometry even if all PVI elevations stayed the same.
        var frames = sections.Select(s=>{
            var a=s.Top.First();
            var b=s.Top.Last();
            double w=b.Offset-a.Offset;
            Check(Math.Abs(a.Offset*unit+left)<.001 && Math.Abs(b.Offset*unit-right)<.001);
            double dx=(b.XYZ.X-a.XYZ.X)/w, dy=(b.XYZ.Y-a.XYZ.Y)/w;
            Check(Math.Abs(double.Hypot(dx,dy)-1)<.001);
            return (pk:s.Station!.Value*unit,x:(a.XYZ.X-dx*a.Offset)*unit,
                y:(a.XYZ.Y-dy*a.Offset)*unit,t:Math.Atan2(dy,dx));
        }).ToArray();
        if (Alignment!=null)
        {
            Alignment.Verify(frames);
            return;
        }
        foreach (var c in arcs)
            Check(frames.Any(x=>Near(x.pk,c.PC)) && frames.Any(x=>Near(x.pk,c.PT)) &&
                frames.Any(x=>Near(x.pk,c.PC-c.In)) && frames.Any(x=>Near(x.pk,c.PT+c.Out)));
        for (int j=1;j<frames.Length;j++)
        {
            var a=frames[j-1];
            var b=frames[j];
            double turn=Math.IEEERemainder(b.t-a.t,2*Math.PI), length=b.pk-a.pk;
            double mid=a.t+turn/2;
            var c=arcs.Find(x=>a.pk>=x.PC-x.In-1e-6 && b.pk<=x.PT+x.Out+1e-6);
            if(c!=null && (a.pk<c.PC-1e-6 || b.pk>c.PT+1e-6))
            {
                double K(double pk) => c.Side/c.Radius*Math.Clamp(pk<c.PC-1e-6 ? 1+(pk-c.PC)/c.In :
                    pk>c.PT+1e-6 ? 1+(c.PT-pk)/c.Out : 1,0,1);
                var s=Spiral(a.t,length,K(a.pk),K(b.pk));
                Check(Math.Abs(turn)<=Math.PI/2 && Math.Abs(turn-s.Angle)<=1e-6 &&
                    double.Hypot(b.x-a.x-s.X,b.y-a.y-s.Y)<=.005);
                continue;
            }
            var d=length;
            if (c==null) Check(Math.Abs(turn)<1e-7);
            else
            {
                var radius=length/Math.Abs(turn);
                Check(Math.Sign(turn)==c.Side && Math.Abs(turn)<=Math.PI/2 &&
                    radius>=c.Radius-.0001 && radius-c.Radius<=Math.Max(.01,radius*.001));
                d*=2*Math.Sin(turn/2)/turn;
            }
            Check(double.Hypot(b.x-a.x+d*Math.Sin(mid),b.y-a.y-d*Math.Cos(mid))<=.005);
        }
    }
}
