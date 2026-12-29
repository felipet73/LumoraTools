using System.Text.Json;

namespace Lumora.Civil3D;

/// Verify geometry provenance, feasibility and quantity × rate before native creation.
public sealed partial class RoadProject
{
    private readonly JsonElement data;
    public double Acquisition {get;}
    public double Earth {get;}
    public int Conflicts {get;}
    public double? Safety {get;}
    public double Unmapped {get;}
    public string[] Warnings {get;}
    public Dictionary<string,double[][]> Boundaries {get;} = new();

    static void Check(bool ok)
    {
        if (!ok) throw new InvalidDataException("Revisa el catastro, redes, costos y restricciones del eje. Recalcula en Blender.");
    }
    static double Value(JsonElement e,string key)
    {
        var x=e.GetProperty(key).GetDouble();
        Check(x>=0 && double.IsFinite(x));
        return x;
    }
    static void Match(double a,double b) => Check(Math.Abs(a-b)<.005);
    static double[] Vector(JsonElement row) => row.EnumerateArray().Select(x=>x.GetDouble()).ToArray();

    internal RoadProject(JsonElement spec,JsonElement report,JsonElement parts,double total,JsonElement criteria=default)
    {
        data=report.GetProperty("project").Clone();
        Warnings=report.GetProperty("warnings").EnumerateArray().Select(x=>x.GetString()!).ToArray();
        Unmapped=Value(data,"uncovered");
        var quantities=VerifyWorks(spec,report,parts,criteria);
        var fs=data.GetProperty("fs");
        if (fs.ValueKind!=JsonValueKind.Null)
        {
            Safety=fs.GetDouble();
            var critical=data.GetProperty("critical");
            var hv=Value(critical,"hv");
            var depth=Math.Min(Value(critical,"height"), Value(spec,"slip"));
            var expected=Value(spec,"cohesion")*(1+hv*hv)/(Value(spec,"gamma")*depth*hv)
                +(1-Value(spec,"ru"))*hv*Math.Tan(Value(spec,"phi")*Math.PI/180);
            Check(Math.Abs(Safety.Value-expected)<1e-6 && (Safety.Value+1e-7>=Value(spec,"fs") || Covers(critical,parts,Safety.Value)) && Value(spec,"fs")>=1);
        }
        foreach(var key in new[]{"capacities","velocities"})
        {
            Check(data.GetProperty(key).GetArrayLength()==2);
            foreach(var item in data.GetProperty(key).EnumerateArray())
                Check(key=="capacities" ? item.GetDouble()+1e-8>=(Coupled?0:Value(report,"flow")) :
                    item.GetDouble()>=0 && item.GetDouble()<=Value(spec,"maxVelocity")+1e-6);
        }
        var lots=spec.GetProperty("parcels").EnumerateArray().ToDictionary(x=>x.GetProperty("id").GetString()!);
        foreach(var (id,p) in lots)
            if(id.StartsWith("DWG-",StringComparison.Ordinal))
                Boundaries.Add(id,p.GetProperty("ring").EnumerateArray().Select(Vector).ToArray());
        var used=new HashSet<string>();
        foreach(var item in data.GetProperty("lots").EnumerateArray())
        {
            string id=item.GetProperty("id").GetString()!;
            Check(used.Add(id) && lots.ContainsKey(id));
            var p=lots[id];
            var kind=p.GetProperty("use").GetString();
            Check(kind is "acquire" or "public" && kind==item.GetProperty("use").GetString());
            var amount=kind=="public"?0:Value(p,"price")*Value(item,"area")+Value(p,"improvements");
            Match(amount,Value(item,"cost"));
            Acquisition+=amount;
        }
        var hits=data.GetProperty("hits").EnumerateArray().ToArray();
        Conflicts=hits.Length;
        var ids=data.GetProperty("source").EnumerateArray().Select(x=>x.GetProperty("id").GetString()).ToHashSet();
        Check(!spec.GetProperty("avoid").GetBoolean() || hits.Length==0);
        Check(hits.Select(h=>h.GetProperty("id").GetString()).Distinct().Count()==Conflicts &&
            hits.All(h=>ids.Contains(h.GetProperty("id").GetString())));
        string[] keys=["earth","paving","drainage","protection","utilities","acquisition","fixed","contingency"];
        var sums=keys.ToDictionary(k=>k,k=>0d);
        var spans=data.GetProperty("parts");
        Check(spans.GetArrayLength()==parts.GetArrayLength());
        for(int i=0;i<spans.GetArrayLength();i++)
        {
            var d=spans[i];
            var costs=d.GetProperty("costs");
            Match(Value(costs,"paving"),Value(d,"paved")*Value(spec,"paving"));
            Match(Value(costs,"drainage"),Value(d,"channel")*Value(spec,"ditch")*ChannelScale*ChannelScale+quantities[i].Pipes);
            Match(Value(costs,"protection"),Value(d,"slope")*Value(spec,"protection")+quantities[i].Slopes);
            Match(Value(costs,"fixed"),i==0?Value(spec,"fixed"):0);
            Match(Value(costs,"utilities"),Value(spec,"utility")*hits.Count(h=>h.GetProperty("index").GetInt32()==i));
            Match(Value(costs,"acquisition"),Value(d,"land"));
            var subtotal=keys.Sum(k=>Value(costs,k));
            Match(Value(costs,"contingency"),(subtotal-Value(costs,"contingency"))*Value(spec,"contingency")/100);
            Match(subtotal,Value(parts[i],"cost"));
            foreach(var key in keys) sums[key]+=Value(costs,key);
        }
        foreach(var key in keys) Match(sums[key],Value(data.GetProperty("costs"),key));
        Match(sums["acquisition"],Acquisition);
        Match(sums["utilities"],Conflicts*Value(spec,"utility"));
        Match(sums.Values.Sum(),total);
        Earth=sums["earth"];
    }

    public void VerifyNetworks(IEnumerable<CivilItem> items,double unit)
    {
        var frame=data.GetProperty("frame");
        var o=Vector(frame.GetProperty("origin"));
        var x=Vector(frame.GetProperty("x"));
        var y=Vector(frame.GetProperty("y"));
        void Compare(Point3 p,JsonElement point)
        {
            var q=Vector(point);
            var a=p.X*unit-o[0];
            var b=p.Y*unit-o[1];
            Match(a*x[0]+b*x[1],q[0]);
            Match(a*y[0]+b*y[1],q[1]);
            Match(p.Z*unit-o[2],q[2]);
        }
        var lines=data.GetProperty("source").EnumerateArray().Where(x=>x.GetProperty("civil").GetBoolean())
            .GroupBy(x=>x.GetProperty("id").GetString()!).ToDictionary(g=>g.Key,g=>g.ToArray());
        foreach(var item in items.Where(x=>x.Kind!="corridor"))
        {
            Check(lines.Remove("NETWORK/"+item.Handle,out var segments));
            var path=item.Paths.Single();
            Check(path.Count>0 && segments!.Length==Math.Max(1,path.Count-1));
            for(int i=0;i<segments!.Length;i++)
            {
                Match(item.Diameter*unit/2,Value(segments[i],"radius"));
                Compare(path[i],segments[i].GetProperty("a"));
                Compare(path[Math.Min(i+1,path.Count-1)],segments[i].GetProperty("b"));
            }
        }
        Check(lines.Count==0);
    }
}
