using System.Text.Json;
namespace Lumora.Civil3D;

public sealed partial class RoadProject
{
    private static IEnumerable<JsonElement> DesignCases(JsonElement w)
    {
        if(w.TryGetProperty("network",out var n) && n.TryGetProperty("river",out var r))
            foreach(var e in r.GetProperty("cases").EnumerateArray())
                if(e.GetProperty("design").GetBoolean()) yield return e;
    }

    private static bool Applies(JsonElement e,double pk) =>
        !e.TryGetProperty("pk",out var at) || at.ValueKind==JsonValueKind.Null || at.GetDouble()==pk;

    internal static double Obstruction(JsonElement w,JsonElement stream)
    {
        var b=Value(w,"blockage");
        foreach(var e in DesignCases(w))
            if(Applies(e,stream.GetProperty("pk").GetDouble())) b=Math.Max(b,Value(e,"blockage"));
        Check(b<100);
        return b;
    }

    internal static double DesignPeriod(JsonElement w,JsonElement stream)
    {
        var p=Value(stream,"period");
        foreach(var e in DesignCases(w))
        {
            var h=w.GetProperty("hydro");
            var t=Value(stream,"duration");
            var period=Value(e,"period");
            if(Rain(h,period,t)>Rain(h,p,t)) p=period;
        }
        return p;
    }

    private void VerifyRiver(JsonElement w,JsonElement net,JsonElement result,JsonElement r,JsonElement data,
        double step,double minutes,double road,double rain,double[] o,double[] x,double[] y)
    {
        var cases=r.GetProperty("cases");
        var outputs=data.GetProperty("cases");
        int selected=data.GetProperty("selected").GetInt32(),m=r.GetProperty("along").GetInt32(),n=r.GetProperty("across").GetInt32();
        Check(cases.GetArrayLength() is >=1 and <=8 && cases.GetArrayLength()==outputs.GetArrayLength() &&
              DesignCases(w).Any() && m is >=4 and <=60 && n is >=4 and <=40 &&
              m==data.GetProperty("along").GetInt32() && n==data.GetProperty("across").GetInt32());
        Close(step,Value(data,"step"));
        var c=Vector(data.GetProperty("center"));
        var dir=Vector(data.GetProperty("axis"));
        var bridge=r.GetProperty("bridge").GetBoolean();
        Check(c.Length==3 && dir.Length==2 && bridge==data.GetProperty("bridge").GetBoolean());
        var pk=r.GetProperty("pk").GetDouble();
        var sides=new Dictionary<int,double[]>();
        foreach(var e in net.GetProperty("channels").EnumerateArray())
        {
            double start=e.GetProperty("start").GetDouble(),end=e.GetProperty("end").GetDouble();
            var t=(pk-start)/(end-start);
            if(t<0 || t>1)continue;
            var line=e.GetProperty("path");
            sides[e.GetProperty("side").GetInt32()]=Vector(line[0]).Zip(Vector(line[1]),(a,b)=>a+t*(b-a)).ToArray();
        }
        Check(sides.Count==2);
        var left=sides[0];var right=sides[-1];
        if(r.GetProperty("reverse").GetBoolean())(left,right)=(right,left);
        double len=double.Hypot(right[0]-left[0],right[1]-left[1]);
        for(int k=0;k<2;k++)
        {
            Close(c[k],(left[k]+right[k])/2);
            Check(Math.Abs(dir[k]-(right[k]-left[k])/len)<1e-8);
        }
        Close(c[2],Math.Min(left[2],right[2])+Value(net,"height"));
        double half=Value(r,"span")/2,beam=Value(r,"beam");
        var streams=w.GetProperty("crossings").EnumerateArray().ToDictionary(a=>a.GetProperty("pk").GetDouble());
        bool optimize=r.TryGetProperty("search",out _);
        var foundation=r.TryGetProperty("foundation",out var fSpec)?FoundationInputs(fSpec):null;
        var structural=r.TryGetProperty("structure",out var spec);
        Check(!structural || foundation!=null);
        var designInputs=structural?StructuralInputs(r,spec,foundation!,beam):null;
        var spatial=r.TryGetProperty("spatial",out var spatialSpec);
        Check(!spatial || structural);
        Check(!r.TryGetProperty("shell",out _) || spatial);
        var spatialInputs=spatial?SpatialInputs(spatialSpec,designInputs!,foundation!):null;
        Check(foundation==null || optimize);
        Check(optimize==data.TryGetProperty("search",out var search));
        List<BridgeLayout> options=optimize?BridgeOptions(r,step,streams.Keys):[];
        int winner=optimize?search.GetProperty("winner").GetInt32():-1;
        if(optimize)
        {
            Check(winner>=0 && winner<options.Count && search.GetProperty("rows").GetArrayLength()==options.Count);
            half=options[winner].Span/2;
        }
        Close(2*half,Value(data,"span"));Close(beam,Value(data,"beam"));
        Check(half<n*step && (optimize || 2*half-Value(r,"piers")>=step) && beam>0);
        Point3 World(double s,double t,double z)
        {
            var u=c[0]+dir[0]*s-dir[1]*t;
            var v=c[1]+dir[1]*s+dir[0]*t;
            return new(o[0]+u*x[0]+v*y[0],o[1]+u*x[1]+v*y[1],o[2]+z);
        }
        if(bridge)
            foreach(double z in new[]{c[2],c[2]-beam})
                Guides.Add(("Puente · sección de control",[World(0,-half,z),World(0,half,z)]));

        var receiving=Vector(r.GetProperty("receivers"));
        Check(receiving.All(streams.ContainsKey) && receiving.Distinct().Count()==receiving.Length);
        var h=w.GetProperty("hydro");
        double dt=minutes*60/24;
        Close(minutes,Value(data,"minutes"));
        Close(Value(r,"free"),Value(data,"free"));
        var grid=Survey(r,data,net.GetProperty("flood"),c,dir,step,m,n,o,x,y);
        var seen=new HashSet<(double,double?,double)>();
        var governing=-1;
        (bool,double,double) worst=default;
        for(int k=0;k<cases.GetArrayLength();k++)
        {
            var test=cases[k];var res=outputs[k];
            var period=Value(test,"period");var block=Value(test,"blockage");
            double? target=test.TryGetProperty("pk",out var t) && t.ValueKind!=JsonValueKind.Null?t.GetDouble():null;
            Check(seen.Add((period,target,block)) && (target==null || streams.ContainsKey(target.Value)) &&
                block<=100 && (!test.GetProperty("design").GetBoolean() || block<100));
            Close(period,Value(res,"period"));
            var qs=road*Rain(h,period,Value(r,"roadMinutes"))/rain;
            var culverts=result.GetProperty("culverts");
            var inlets=res.GetProperty("inlets");
            var series=res.GetProperty("series");
            Check(inlets.GetArrayLength()==culverts.GetArrayLength() && series.GetArrayLength()==24);
            var loads=new List<(double At,double Q,double Cap,double Drop)>();
            for(int j=0;j<culverts.GetArrayLength();j++)
            {
                var a=culverts[j];var inlet=inlets[j];
                double at=a.GetProperty("pk").GetDouble();
                var stream=streams[at];var outlet=a.GetProperty("outfall");
                Close(at,inlet.GetProperty("pk").GetDouble());
                var obstruction=Applies(test,at)?block:Value(w,"blockage");
                var cap=Value(outlet,"rated")*(100-obstruction)/(100-Obstruction(w,stream));
                var peak=Rain(h,period,Value(stream,"duration"))*Value(stream,"runoff")*Value(a.GetProperty("hydrology"),"area")/360;
                Close(cap,Value(inlet,"capacity"));Close(peak,Value(inlet,"peak"));Close(obstruction,Value(inlet,"blockage"));
                var tube=outlet.GetProperty("downpipe");
                loads.Add((at,peak,cap,tube.ValueKind==JsonValueKind.Null?0:Value(tube,"capacity")));
            }
            var spill=new double[loads.Count];
            var supplies=new double[24,loads.Count];var losses=new double[24];
            double held=0;
            double input=0,output=0,over=0,lost=0;
            for(int i=0;i<24;i++)
            {
                var values=Vector(series[i]);
                Check(values.Length==(optimize?11:8) && values.All(double.IsFinite) &&
                    values.Where((_,col)=>!optimize || col!=3).All(a=>a>=0));
                var f=1-Math.Abs((i+.5)/12-1);
                double scale=f*qs/Value(net,"road"),excess=0,toRiver=0;
                var nodes=new Dictionary<(int,double),double>();
                bool Captured(int side,double a)=>streams.TryGetValue(a,out var s) && s.GetProperty("gutter").GetBoolean()
                    && side==(s.GetProperty("reverse").GetBoolean()?-1:0);
                foreach(var e in net.GetProperty("channels").EnumerateArray())
                {
                    int side=e.GetProperty("side").GetInt32();
                    var first=e.GetProperty("start").GetDouble();var last=e.GetProperty("end").GetDouble();
                    var q=scale*Value(e,"local");
                    if(!Captured(side,first) && nodes.Remove((side,first),out var up))q+=up;
                    excess+=Math.Max(q-Value(e,"capacity"),0);
                    nodes[(side,last)]=nodes.GetValueOrDefault((side,last))+Math.Min(q,Value(e,"capacity"));
                }
                for(int j=0;j<loads.Count;j++)
                {
                    var (at,peak,cap,drop)=loads[j];
                    int side=streams[at].GetProperty("reverse").GetBoolean()?-1:0;
                    var q=Captured(side,at)?nodes.GetValueOrDefault((side,at)):0;
                    var through=Math.Min(cap,peak*f+Math.Min(q,drop));
                    if(optimize && receiving.Contains(at))
                        through=supplies[i,j]=peak*f+Math.Min(q,drop);
                    excess+=q+peak*f-through;
                    spill[j]+=(q+peak*f-through)*dt;
                    if(receiving.Contains(at))toRiver+=through;
                }
                Close(values[0],f*(qs+loads.Sum(a=>a.Q)));
                Close(values[0],values[1]+excess+toRiver);
                Close(values[4],f*Value(test,"peak"));
                if(optimize)
                {
                    losses[i]=excess;
                    Close(held+dt*(values[0]-values[1]-values[2]-values[3]),values[8]);
                    held=values[8];
                    input+=values[9]+values[4]*dt;output+=values[10];
                }
                else
                {
                    Close(values[2],excess);Close(values[3],toRiver);
                    input+=dt*(values[3]+values[4]);
                }
                lost+=dt*values[2];output+=values[5];over+=values[7];
                Close(input-output,values[6]);
            }
            if(!optimize)for(int j=0;j<loads.Count;j++) Close(spill[j],Value(inlets[j],"spill"));
            Close(input,Value(res,"inflow"));Close(output,Value(res,"outflow"));
            Close(input-output,Value(res,"storage"));Close(over,Value(res,"overtopped"));Close(lost,Value(res,"spill"));
            double[] peakDepth=[];
            if(!optimize)peakDepth=ReplayReach(grid,r,res,c[2],step,dt);
            else
            {
                var blocks=loads.Select(a=>Applies(test,a.At)?block:Value(w,"blockage")).ToArray();
                var caps=loads.Select(a=>a.Cap).ToArray();
                for(int b=0;b<options.Count;b++)
                {
                    var trial=new BridgeTrial(options[b],b==winner,test.GetProperty("design").GetBoolean(),grid,r,step,
                        culverts,streams,receiving,caps,blocks,supplies,losses,spill);
                    if(foundation!=null)trial.Abutment=new double[2];
                    var peaks=ReplayReach(grid,r,res,c[2],step,dt,trial);
                    if(b==winner)peakDepth=peaks;
                }
                var sed=res.GetProperty("sediment");
                HydraulicResults.Add($"T {period:g} · bloqueo {block:g}% · socavación {Value(sed,"scour"):0.###} m · sólidos salientes {Value(sed,"exported"):0.##} m³ · retorno {series.EnumerateArray().Sum(v=>v[10].GetDouble()):0.##} m³");
            }
            var wet=res.GetProperty("wet");
            var area=Value(res,"area");var stage=res.GetProperty("stage").GetDouble();
            Check(double.IsFinite(stage) && res.GetProperty("steps").GetInt32() is >=24 and <=60000 && (bridge || over==0));
            var score=(res.GetProperty("reached").GetBoolean(),stage,area);
            if(k==0 || score.CompareTo(worst)>0){worst=score;governing=k;}
            Close(area,wet.GetArrayLength()*step*step);
            var seenCells=new HashSet<(int,int)>();
            double max=0;
            foreach(var cell in wet.EnumerateArray())
            {
                int i=cell[0].GetInt32(),j=cell[1].GetInt32();
                double z=cell[2].GetDouble(),d=cell[3].GetDouble();
                Check(i>=0 && i<2*m && j>=0 && j<2*n && seenCells.Add((i,j)) && d>=.01 && d<1e4 && Math.Abs(z)<1e8);
                Close(d,peakDepth[i*grid.Columns+j]);
                Close(z,grid.Z[i*grid.Columns+j]);
                max=Math.Max(max,d);
                if(k==selected)
                {
                    Point3 At(int a,int b)=>World((a-m)*step,(b-n)*step,z+d);
                    FloodCells.Add(([At(i,j),At(i+1,j),At(i+1,j+1),At(i,j+1)],d));
                }
            }
            if(max>0)Close(max,Value(res,"maxDepth"));else Check(Value(res,"maxDepth")<.01);
            var gap=bridge && score.Item1?$" · gálibo {c[2]-beam-stage:0.##} m":"";
            HydraulicResults.Add($"Cauce 2D T {period:g} años · bloqueo {block:g}% · desborde {lost:0.#} m³ · rebase {over:0.#} m³ · huella {area:0.#} m²{gap}");
        }
        Check(selected==governing);
        if(!optimize)return;
        for(int b=0;b<options.Count;b++)
        {
            var row=options[b];
            if(foundation!=null)row.Sub=SizeFoundation(foundation,row,grid,c[2]-beam,step,designInputs,beam,spatialInputs);
            row.Verify(search.GetProperty("rows")[b]);
            if(row.Spatial is {} sp)
            {
                var q=sp.spectrum;
                if(row.Shell is {} sh)
                    HydraulicResults.Add($"Lámina {sh.elements} paneles · Ø pila {row.Diameter:g} m · losa {row.Structure!.slabDepth:g} m · M− {sh.girders.Max(g=>g.negative):0.##} kNm · fatiga D {sh.damage:0.###} · punzonamiento {sh.punching.Max():0.###} · {(sh.ok?"preliminar":"revisar")}");
                HydraulicResults.Add($"MEF {row.Span:g} m · CQC {q.modes.Length} modos · masa X/Y {q.massX:P1}/{q.massY:P1} · corte {q.baseX:0.#}/{q.baseY:0.#} kN · malla {(sp.meshOK?"estable":"revisar")} · intento {sp.selected+1}/{sp.history.Length} · adicional USD {sp.extra:0.##}");
                for(int j=0;j<sp.transverse.Length;j++)
                {
                    var e=sp.transverse[j];
                    HydraulicResults.Add($"Vano {j+1} · {e.positions} casos · M {e.moment:0.#} · torsión {e.torque:0.#} kNm · giro {e.twist:0.###} mrad · cambio {e.change:P1}");
                }
            }
            if(row.Structure is {} st)
                HydraulicResults.Add($"Estructura {row.Span:g} m · T {st.quake.period:0.###} s · corte {st.quake.@base:0.#} kN · desplazamiento {st.quake.drift:0.##} mm · {(st.ok?"filtro preliminar":"revisar estructura")}");
            HydraulicResults.Add($"{(b==winner?"Propuesta":"Alternativa")} · {row.Span:g} m · {row.Offsets.Length} pilas · luz {row.Bay:0.##} m · socavación {row.Scour:0.###} m · USD {row.Total:0.##} · {(row.Ok?"filtro preliminar":"revisar")}");
        }
        Check(winner==Enumerable.Range(0,options.Count).MinBy(b=>options[b].Rank));
        var best=options[winner];
        if(best.Sub!=null)BridgeGeometry(best.Sub,best,grid,c[2],beam,step,World);
        foreach(double offset in best.Offsets)
        {
            int j=n+(int)Math.Floor(offset/step);
            double bottom=Math.Min(grid.Z[2*n*m+j],grid.Z[2*n*(m-1)+j])-best.Scour;
            Guides.Add(("Eje de pila · cota de socavación",[World(0,offset,bottom),World(0,offset,c[2]-beam)]));
            foreach(double z in new[]{bottom,c[2]-beam})
                Guides.Add(("Pila · contorno",Enumerable.Range(0,17).Select(i=>World(best.Diameter/2*Math.Cos(i*Math.PI/8),
                    offset+best.Diameter/2*Math.Sin(i*Math.PI/8),z)).ToArray()));
        }
    }
}
