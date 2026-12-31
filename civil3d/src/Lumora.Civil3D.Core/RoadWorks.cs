using System.Text.Json;
namespace Lumora.Civil3D;

public sealed partial class RoadProject
{
    public List<(string Label,Point3[] Points)> Guides { get; } = [];
    public double WorksCost { get; private set; }
    private sealed class Quantities
    {
        public double Pipes, Walls, Stabilization;
        public double Slopes => Walls + Stabilization;
    }

    private bool Covers(JsonElement critical, JsonElement parts,double fs)
    {
        if (!data.TryGetProperty("works", out var works)) return false;
        var pk = critical.GetProperty("pk").GetDouble();
        return works.GetProperty("treatments").EnumerateArray().Any(row =>
        {
            var part = parts[row.GetProperty("index").GetInt32()];
            return row.GetProperty("side").GetInt32() == critical.GetProperty("side").GetInt32()
                && part.GetProperty("start").GetDouble() <= pk && pk <= part.GetProperty("end").GetDouble()
                && Math.Abs(Value(row,"initial")-fs)<1e-6;
        });
    }

    private Quantities[] VerifyWorks(JsonElement spec,JsonElement report,JsonElement parts,JsonElement criteria)
    {
        var q=Enumerable.Range(0,parts.GetArrayLength()).Select(_=>new Quantities()).ToArray();
        if (!spec.TryGetProperty("works",out var w))
        {
            Check(!data.TryGetProperty("works",out _));
            return q;
        }
        var result=data.GetProperty("works");
        Check(result.GetProperty("failed").GetArrayLength()==0);
        var frame=data.GetProperty("frame");
        var o=Vector(frame.GetProperty("origin"));
        var x=Vector(frame.GetProperty("x"));
        var y=Vector(frame.GetProperty("y"));
        double W(string key)=>Value(w,key);
        double P(string key)=>Value(spec,key);
        Point3[] Path(JsonElement row,string key="path")
        {
            var path=row.GetProperty(key).EnumerateArray().Select(Vector).ToArray();
            Check(path.Length is >=2 and <=4000);
            return path.Select(v=>{
                Check(v.Length==3 && v.All(a=>Math.Abs(a)<1e8));
                return new Point3(o[0]+v[0]*x[0]+v[1]*y[0],o[1]+v[0]*x[1]+v[1]*y[1],o[2]+v[2]);
            }).ToArray();
        }
        static double Length(Point3 a, Point3 b) => double.Hypot(a.X-b.X,a.Y-b.Y);
        var advanced=w.TryGetProperty("hydro",out var hydroSpec);
        Coupled=w.TryGetProperty("network",out var config);
        Check(result.TryGetProperty("network",out var network)==Coupled);
        if(Coupled)
        {
            Check(advanced);
            VerifyDrainage(network,config,criteria,report,spec,result,Path,o,x,y);
        }
        var streams=w.GetProperty("crossings").EnumerateArray().ToDictionary(e=>e.GetProperty("pk").GetDouble());
        foreach(var row in result.GetProperty("culverts").EnumerateArray())
        {
            int i=row.GetProperty("index").GetInt32(), count=row.GetProperty("count").GetInt32();
            double pk=row.GetProperty("pk").GetDouble(), d=Value(row,"diameter");
            Check(streams.Remove(pk,out var stream));
            Check(i>=0 && i<q.Length && parts[i].GetProperty("start").GetDouble()-1e-6<=pk &&
                pk<=parts[i].GetProperty("end").GetDouble()+1e-6 && count>=1 && count<=W("barrels") && count<=5);
            var pipes=w.GetProperty("pipes").EnumerateArray().Where(p=>Value(p,"diameter")==d).ToArray();
            Check(pipes.Length==1);
            var pipe=pipes[0];
            var path=Path(row);
            var a=path[0]; var b=path[1];
            Check(path.Length==2 && a.Z>b.Z && d>0 && W("manning")>0 && W("blockage")<100);
            Match(a.Z,stream.GetProperty("inlet").GetDouble());
            Match(b.Z,stream.GetProperty("outlet").GetDouble());
            Match(Value(row,"period"),DesignPeriod(w,stream));
            var length=double.Hypot(Length(a,b),a.Z-b.Z);
            Match(length,Value(row,"length"));
            Match(Value(pipe,"thickness"),Value(row,"thickness"));
            Match(Value(row,"cover"),Value(row,"bury")-d-Value(pipe,"thickness"));
            Check(Value(row,"cover")+1e-8>=W("cover"));
            Check(row.TryGetProperty("hydrology",out var hydro)==advanced);
            Check(row.TryGetProperty("outfall",out var outfall)==Coupled);
            double incoming=Coupled?Value(outfall,"incoming"):Value(report,"flow");
            if(Coupled && !stream.GetProperty("gutter").GetBoolean()) Check(incoming==0);
            var flow=(advanced?Runoff(hydroSpec,stream,hydro,a,o,x,y,Value(row,"period")):Value(stream,"rain")*Value(stream,"area")*Value(stream,"runoff")/360)
                *(Coupled?Value(config,"reserve"):1)+(stream.GetProperty("gutter").GetBoolean()?incoming:0);
            var slope=(a.Z-b.Z)/Length(a,b);
            double Capacity(double ratio,out double velocity)
            {
                var theta=2*Math.Acos(1-2*ratio);
                var area=d*d*(theta-Math.Sin(theta))/8;
                velocity=Math.Pow(2*area/(theta*d),2d/3)*Math.Sqrt(slope)/W("manning");
                return velocity*area*count*(1-Obstruction(w,stream)/100);
            }
            var capacity=Capacity(.8,out _);
            var depth=Value(row,"depth");
            Check(flow>0 && flow<=capacity+1e-8 && depth>0 && depth<=.8*d+1e-8);
            Match(Value(row,"capacity"),capacity);
            Match(flow,Value(row,"flow"));
            Match(flow,Capacity(depth/d,out var velocity));
            Match(velocity,Value(row,"velocity"));
            double extra=0,cutoff=0;
            var head=advanced?CheckHeads(w,stream,row,flow,Length(a,b),slope,d,count,out extra,out cutoff):Math.Max(depth,Value(stream,"tail"))+(1+W("inletK"))*velocity*velocity/19.62;
            Match(head,Value(row,"head"));
            Check(velocity<=P("maxVelocity")+1e-6 && head<=Value(stream,"head")+1e-6 && head<Value(row,"bury"));
            var cost=(length*Value(pipe,"rate")+W("headwalls"))*count+extra;
            if(Coupled) cost+=VerifyOutlet(config,w,stream,row,outfall,a,b,Path,P("maxVelocity"));
            Match(cost,Value(row,"cost"));
            q[i].Pipes+=cost;
            for (int j=0;j<count;j++)
            {
                var f=(j-(count-1)/2d)*(d+2*Value(pipe,"thickness")+.3)/Length(a,b);
                Guides.Add(($"PK {pk:0.##} · Ø {d:0.##} m · Q {flow:0.###} m³/s",
                    path.Select(p=>new Point3(p.X-f*(b.Y-a.Y),p.Y+f*(b.X-a.X),p.Z)).ToArray()));
                var axis=Guides[^1].Points;
                if(advanced) Conduits.Add(new(axis[0],axis[1],d,Value(row,"thickness"),Value(hydroSpec,"headWidth"),cutoff));
            }
        }
        Check(streams.Count==0);
        var seen=new HashSet<(int,int)>();
        foreach (var row in result.GetProperty("treatments").EnumerateArray())
        {
            int i=row.GetProperty("index").GetInt32(),side=row.GetProperty("side").GetInt32();
            Check(i>=0 && i<q.Length && (side==0 || side==-1) && seen.Add((i,side)));
            var path=Path(row);
            var length=path.Zip(path.Skip(1),Length).Sum();
            Match(length,Value(row,"length"));
            double h=Value(row,"height"), area=Value(row,"area"), extra=0;
            var kind=row.GetProperty("kind").GetString();
            bool wall=kind=="wall", drain=kind is "drain" or "both", mesh=kind is "mesh" or "both";
            Check(h>0 && length>0 && area>0 && (wall || drain || mesh));
            double cost;
            if (wall)
            {
                var b=Value(row,"base");
                extra=Value(row,"extra");
                var ka=Math.Pow(Math.Tan(Math.PI/4-P("phi")*Math.PI/360),2);
                var water=h*W("waterRatio");
                var soil=.5*ka*P("gamma")*h*h;
                var live=ka*W("surcharge")*h;
                var hydro=4.905*water*water;
                var force=soil+live+hydro+extra;
                var moment=soil*h/3+live*h/2+hydro*water/3+extra*h;
                var unit=W("wallGamma")*h-9.81*water;
                Check(h<=W("wallLimit") && W("wallCost")>0 && b>=.4 && b<=1.5*h && unit>0);
                Match(Value(row,"sliding"),b*unit*W("friction")/force);
                Match(Value(row,"overturn"),unit*b*b/(2*moment));
                Match(Value(row,"pressure"),unit+6*moment/(b*b));
                Check(b*unit*W("friction")>=W("slide")*force-1e-7 && unit*b*b>=2*moment*W("turn")-1e-7
                    && unit*b*b>=6*moment-1e-7 && unit+6*moment/(b*b)<=W("bearing")+1e-7);
                cost=b*h*length*W("wallCost");
                q[i].Walls+=cost;
            }
            else
            {
                Check((W("wallAbove")==0 || h<W("wallAbove")) && (!drain || W("drainedRu")<P("ru")));
                cost=(drain?length*W("drainCost"):0)+(mesh?area*W("meshCost"):0);
                q[i].Stabilization+=cost;
            }
            var samples=row.GetProperty("checks").EnumerateArray().Select(Vector).ToArray();
            Match(samples.Max(z=>z[1]),h);
            double Factor(double[] z,bool treated)
            {
                var m=z[0];
                var tau=P("gamma")*Math.Min(z[1],P("slip"))*m/(1+m*m);
                var ru=treated && drain?W("drainedRu"):P("ru");
                var support=treated?extra*m/(z[1]*(1+m*m))+(mesh?W("shear"):0):0;
                return (P("cohesion")+support)/tau+(1-ru)*m*Math.Tan(P("phi")*Math.PI/180);
            }
            var factor=samples.Min(z=>Factor(z,true));
            Check(factor+1e-7>=P("fs") && cost>0);
            Match(Value(row,"initial"),samples.Min(z=>Factor(z,false)));
            Match(Value(row,"fs"),factor);
            Match(cost,Value(row,"cost"));
            if(advanced)
            {
                var crest=Path(row,"crest");
                Check(crest.Length==path.Length);
                Supports.Add(new(kind!,path,crest,h,wall?Value(row,"base"):Value(hydroSpec,"drainDiameter")));
            }
            Guides.Add(($"{(wall?"Muro":"Estabilización")} · {length:0.#} m · USD {cost:0.00}",path));
        }
        Match(q.Sum(v=>v.Pipes),Value(result,"pipes"));
        Match(q.Sum(v=>v.Walls),Value(result,"walls"));
        Match(q.Sum(v=>v.Stabilization),Value(result,"stabilization"));
        WorksCost=q.Sum(v=>v.Pipes+v.Slopes);
        return q;
    }
}
