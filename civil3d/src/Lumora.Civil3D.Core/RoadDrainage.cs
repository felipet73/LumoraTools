using System.Text.Json;
namespace Lumora.Civil3D;

public sealed partial class RoadProject
{
    private bool Coupled;
    private double ChannelScale=1;
    public sealed record Channel(Point3[] Points,double Bottom,double Height,double Bank);
    public sealed record Protection(Point3 A,Point3 B,double Offset,double Length,double StartWidth,
        double EndWidth,double Drop,double Depth,bool Stone);
    public List<Channel> Channels {get;}=[];
    public List<Protection> Protections {get;}=[];
    public List<(Point3[] Points,double Diameter)> Downpipes {get;}=[];
    public List<(Point3[] Corners,double Depth)> FloodCells {get;}=[];
    private readonly Dictionary<(int,double),Point3> invert=new();
    private static void Close(double a,double b)=>Check(Math.Abs(a-b)<1e-5);

    private void VerifyDrainage(JsonElement net,JsonElement config,JsonElement v,JsonElement report,
        JsonElement spec,JsonElement result,Func<JsonElement,string,Point3[]> path,double[] o,double[] x,double[] y)
    {
        var scale=ChannelScale=Value(net,"scale");
        var reserve=Value(config,"reserve");
        Check(scale>=1 && (scale-1)*4%1==0 && scale<=1+(Value(config,"scales")-1)*.25 && scale<=2 &&
            reserve>=1 && reserve<=4 && Value(config,"storm")>=reserve);
        double bottom=Value(v,"bottom")*scale, height=Value(v,"water")*scale, bank=Value(v,"bank");
        Close(Value(net,"bottom"),bottom);
        Close(Value(net,"height"),height+Value(config,"freeboard"));
        Close(Value(net,"bank"),bank);
        double area=height*(bottom+bank*height);
        double radius=area/(bottom+2*height*double.Hypot(bank,1));
        var rainfall=Value(v,"rain");
        var river=config.TryGetProperty("river",out var reach);
        Check(net.TryGetProperty("river",out var riverResult)==river);
        if(river)
        {
            var w=spec.GetProperty("works");
            foreach(var item in DesignCases(w))
                rainfall=Math.Max(rainfall,Rain(w.GetProperty("hydro"),Value(item,"period"),Value(reach,"roadMinutes")));
            Close(rainfall,Value(net,"roadRain"));
        }
        double road=Value(v,"runoff")*rainfall*Value(v,"basin")/360;
        Close(road,Value(report,"flow"));
        Close(road*reserve,Value(net,"road"));
        var balance=new Dictionary<(int,double),double>();
        var seen=new HashSet<(int,double,double)>();
        void Add(int side,double pk,double q)
        {
            Check(side==0 || side==-1);
            balance[(side,pk)]=balance.GetValueOrDefault((side,pk))+q;
        }
        double local=0;
        foreach(var edge in net.GetProperty("channels").EnumerateArray())
        {
            var pts=path(edge,"path");var a=pts[0];var b=pts[1];
            int side=edge.GetProperty("side").GetInt32();
            var start=edge.GetProperty("start").GetDouble();
            var end=edge.GetProperty("end").GetDouble();
            Check(pts.Length==2 && a.Z>=b.Z && end!=start && seen.Add((side,Math.Min(start,end),Math.Max(start,end))));
            var slope=(a.Z-b.Z)/double.Hypot(a.X-b.X,a.Y-b.Y);
            Close(slope,Value(edge,"slope"));
            var cap=area*Math.Pow(radius,2d/3)*Math.Sqrt(slope)/Value(v,"roughness");
            Close(cap,Value(edge,"capacity"));
            var flow=Value(edge,"flow");
            Check(flow<=cap+1e-7 && Value(edge,"speed")<=Value(spec,"maxVelocity")+1e-6);
            local+=Value(edge,"local");
            Add(side,start,Value(edge,"local")-flow);
            Add(side,end,flow);
            invert[(side,end)]=b;
        }
        Close(local,road*reserve);
        foreach(var side in new[]{0,-1})
        {
            var nodes=new SortedDictionary<double,Point3>();
            foreach(var e in net.GetProperty("channels").EnumerateArray())
            {
                if(e.GetProperty("side").GetInt32()!=side)continue;
                var pts=path(e,"path");
                nodes[e.GetProperty("start").GetDouble()]=pts[0];
                nodes[e.GetProperty("end").GetDouble()]=pts[1];
            }
            Check(nodes.Count>=2 && nodes.Count<=2000);
            Channels.Add(new(nodes.Values.ToArray(),bottom,Value(net,"height"),bank));
        }
        foreach(var tail in net.GetProperty("terminal").EnumerateArray())
            Add(tail.GetProperty("side").GetInt32(),tail.GetProperty("pk").GetDouble(),-Value(tail,"flow"));
        var streams=spec.GetProperty("works").GetProperty("crossings").EnumerateArray().ToDictionary(r=>r.GetProperty("pk").GetDouble());
        double baseFlow=road*reserve;
        foreach(var row in result.GetProperty("culverts").EnumerateArray())
        {
            var pk=row.GetProperty("pk").GetDouble();
            var q=Value(row.GetProperty("outfall"),"incoming");
            Add(streams[pk].GetProperty("reverse").GetBoolean()?-1:0,pk,-q);
            baseFlow+=Value(row,"flow")-q;
        }
        Check(balance.Values.All(n=>Math.Abs(n)<1e-6));
        var flood=net.GetProperty("flood");
        var minutes=Value(config,"minutes");
        var series=flood.GetProperty("series");
        Check(minutes is >=1 and <=360 && series.GetArrayLength()==24);
        double volume=0,total=0;
        for(int i=0;i<24;i++)
        {
            var row=Vector(series[i]);
            Check(row.Length==4 && row.All(a=>a>=0));
            Close(row[0],minutes*(i+.5)/24);
            Close(row[1],baseFlow*(1-Math.Abs((i+.5)/12-1))*Value(config,"storm")/reserve);
            Close(row[1],row[2]+row[3]);
            // Replay capacities in elevation order. Only pass the portion that each
            // upstream reach actually conveys to the next station.
            double factor=(1-Math.Abs((i+.5)/12-1))*Value(config,"storm")/reserve;
            var pending=new Dictionary<(int,double),double>();
            double spilled=0;
            foreach(var edge in net.GetProperty("channels").EnumerateArray())
            {
                var side=edge.GetProperty("side").GetInt32();
                var first=edge.GetProperty("start").GetDouble();
                var last=edge.GetProperty("end").GetDouble();
                bool captured=streams.TryGetValue(first,out var stream) && stream.GetProperty("gutter").GetBoolean()
                    && side==(stream.GetProperty("reverse").GetBoolean()?-1:0);
                double amount=factor*Value(edge,"local");
                if(!captured && pending.Remove((side,first),out var upstream)) amount+=upstream;
                var through=Math.Min(amount,Value(edge,"capacity"));
                spilled+=amount-through;
                pending[(side,last)]=pending.GetValueOrDefault((side,last))+through;
            }
            foreach(var culvert in result.GetProperty("culverts").EnumerateArray())
            {
                var pk=culvert.GetProperty("pk").GetDouble();
                var stream=streams[pk];
                var outlet=culvert.GetProperty("outfall");
                var input=stream.GetProperty("gutter").GetBoolean()?
                    pending.GetValueOrDefault((stream.GetProperty("reverse").GetBoolean()?-1:0,pk)):0;
                var tube=outlet.GetProperty("downpipe");
                if(tube.ValueKind!=JsonValueKind.Null)
                {
                    var channeled=Math.Min(input,Value(tube,"capacity"));
                    spilled+=input-channeled;
                    input=channeled;
                }
                var direct=(Value(culvert,"flow")-Value(outlet,"incoming"))*factor;
                spilled+=Math.Max(0,input+direct-Value(outlet,"rated"));
            }
            Close(row[3],spilled);
            total+=row[1]*minutes*60/24;
            volume+=row[3]*minutes*60/24;
        }
        Close(total,Value(flood,"inflow"));
        Close(total-volume,Value(flood,"outflow"));
        Close(volume,Value(flood,"volume"));
        Close(volume,Value(flood,"storage")+Value(flood,"unmapped"));
        var wet=flood.GetProperty("wet");
        var step=Value(flood,"step");
        Close(step,Value(spec.GetProperty("works").GetProperty("hydro"),"grid"));
        var origin=Vector(flood.GetProperty("origin"));
        Check(wet.GetArrayLength()<=12000 && origin.Length==2 && step>=.25 && step<=100);
        Close(wet.GetArrayLength()*step*step,Value(flood,"area"));
        var cells=new HashSet<(int,int)>();
        double peak=0;
        foreach(var cell in wet.EnumerateArray())
        {
            int i=cell[0].GetInt32(),j=cell[1].GetInt32();
            double z=cell[2].GetDouble(),d=cell[3].GetDouble();
            Check(i is >=0 and <160000 && j is >=0 and <160000 && cells.Add((i,j)) && d>=.01 &&
                double.IsFinite(d) && Math.Abs(z)<1e8);
            Point3 Corner(double u,double t)
            {
                var a=origin[0]+step*u;var b=origin[1]+step*t;
                return new(o[0]+x[0]*a+y[0]*b,o[1]+x[1]*a+y[1]*b,o[2]+z+d);
            }
            peak=Math.Max(peak,d);
            FloodCells.Add(([Corner(i,j),Corner(i+1,j),Corner(i+1,j+1),Corner(i,j+1)],d));
        }
        if(cells.Count>0)Close(peak,Value(flood,"maxDepth"));
        else Check(Value(flood,"maxDepth")<.01);
        if(river) VerifyRiver(spec.GetProperty("works"),net,result,reach,riverResult,step,minutes,road,rainfall,o,x,y);
        HydraulicResults.Add($"Cunetas × {scale:0.##} · desborde {volume:0.#} m³ · huella {Value(flood,"area"):0.#} m² · máxima {Value(flood,"maxDepth"):0.###} m");
    }

    internal static double Stone(double d,double q,double tail)=>
        .2*d*Math.Pow(q/(Math.Sqrt(9.81)*Math.Pow(d,2.5)),4d/3)*d/Math.Clamp(tail,.4*d,d);

    private double VerifyOutlet(JsonElement n,JsonElement w,JsonElement stream,JsonElement row,JsonElement result,
        Point3 a,Point3 b,Func<JsonElement,string,Point3[]> path,double limit)
    {
        double d=Value(row,"diameter"),count=Value(row,"count"),q=Value(row,"flow")/count;
        var tube=result.GetProperty("downpipe");
        var feed=Value(result,"incoming");
        var pk=row.GetProperty("pk").GetDouble();
        double cost=0;
        Check(Value(result,"rated")>=Value(row,"flow")-1e-6 && Value(result,"rated")<=Value(row,"capacity")+1e-6);
        if(feed>0)
        {
            var axis=path(tube,"path");
            var u=axis[0];
            Check(axis.Length==2 && axis[1]==a && u==invert[(stream.GetProperty("reverse").GetBoolean()?-1:0,pk)]);
            var length=double.Hypot(double.Hypot(u.X-a.X,u.Y-a.Y),u.Z-a.Z);
            var diameter=Value(tube,"diameter");
            Check(diameter is >=.15 and <=1.2);
            Close(length,Value(tube,"length"));
            var k=(1+Value(w,"inletK"))/19.62+length*Math.Pow(Value(w,"manning")/Math.Pow(diameter/4,2d/3),2);
            var cap=Math.PI*diameter*diameter/4*Math.Min(limit,Math.Sqrt((u.Z-a.Z-Value(row,"head"))/k));
            Check(cap>=feed-1e-6);
            Close(cap,Value(tube,"capacity"));
            cost=Value(n,"dropRate")*diameter*length;
            Match(cost,Value(tube,"cost"));
            Downpipes.Add((axis,diameter));
        }
        else Check(tube.ValueKind==JsonValueKind.Null);
        var report=row.GetProperty("hydrology");
        var p=result.GetProperty("apron");
        var effective=Value(row,"depth")<Value(report,"critical") && report.GetProperty("control").GetString()=="inlet"?
            (d+Value(row,"depth"))/2:d;
        var required=Stone(effective,q,Value(stream,"tail"));
        Close(required,Value(p,"required"));
        (double size,int factor,double depth)[] sizes=[(.125,4,3.5),(.15,4,3.3),(.25,5,2.4),(.35,6,2.2),(.5,7,2),(.55,8,2)];
        var stone=sizes.FirstOrDefault(s=>s.size>=required);
        Check(stone.size>0);
        Close(stone.size,Value(p,"d50"));
        double span=count*(d+2*Value(row,"thickness")+.3)-.3;
        double lengthRock=stone.factor*d,width=span+2*d,depth=stone.depth*stone.size;
        double rock=(width+lengthRock/3)*lengthRock*depth;
        Close(lengthRock,Value(p,"length")); Close(depth,Value(p,"thickness"));
        Close(width,Value(p,"width")); Close(rock,Value(p,"rock"));
        var drop=Value(stream,"drop");
        var velocity=double.Hypot(Value(row,"velocity"),Math.Sqrt(19.62*drop));
        var jet=q/(velocity*d);
        var fr=velocity/Math.Sqrt(9.81*jet);
        var conjugate=fr>1?jet*(Math.Sqrt(1+8*fr*fr)-1)/2:jet;
        var pool=velocity>=Value(n,"trigger") && fr>1?220*jet*Math.Tanh((fr-1)/22):0;
        var slab=pool*span*Value(n,"slab");
        Close(fr,Value(p,"froude"));Close(pool,Value(p,"pool"));Close(slab,Value(p,"slab"));
        Close(conjugate,Value(p,"conjugate"));
        Check((Value(stream,"tail")+drop>=conjugate)==p.GetProperty("tailOK").GetBoolean());
        var extra=rock*Value(n,"rockRate")+slab*Value(n,"slabRate");
        Match(extra,Value(p,"cost"));
        if(pool>0)Protections.Add(new(a,b,0,pool,span,span,drop,Value(n,"slab"),false));
        Protections.Add(new(a,b,pool,lengthRock,width,width+2*lengthRock/3,drop,depth,true));
        HydraulicResults.Add($"PK {pk:0.##} · bajante {feed:0.###} m³/s · roca D50 {stone.size*1000} mm · disipador {pool:0.##} m · protección USD {extra:0.00}");
        return cost+extra;
    }
}

