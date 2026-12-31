using System.Text.Json;
using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    internal sealed record Refinement(int nodes,int elements,double balance,double plate,double membrane,
        double negative,double peak,double[] changes,double error);
    internal sealed record ContactResult(Refinement[] levels,double[][] x,double[] y,double[][] pads,double[][] tracks,
        int reason,bool converged,bool compression)
    {
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public ContactReview? nonlinear {get;init;}
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public LocalReview? local {get;init;}
    }
    internal sealed record SweepStep(int samples,int cases,double[] changes,double balance,double residual,int iterations,double loss,double peak,double negative,double plate,double membrane)
    {
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double[][]? stations {get;init;}
    }
    internal sealed record ContactReview(double[] loss,int meshReason,SweepStep[] steps,double[] coupled,bool sweepOK);
    private sealed record ContactPass(ShellResult Report,double[][] Pads,double[] Field,double[]? Loss=null,int Iterations=0,double Residual=0,JointBalance? Local=null)
    {
        public int[][]? Peaks {get;init;}
        public double[][]? EndRanges {get;init;}
    }
    private const int ContactLimit=720;

    private static void ContactInputs(Inputs s,JsonElement c,JsonElement r)
    {
        void Field(string key,double lo,double hi)
        {
            double x=Value(c,key);Check(x>=lo && x<=hi);s[key]=x;
        }
        if(c.TryGetProperty("order",out _)){Field("order",2,2);Check(c.TryGetProperty("cut",out _));}
        if(c.TryGetProperty("focus",out _)){Field("focus",0,5);Check(s.ContainsKey("order")&&s["focus"]%1==0);}
        if(c.TryGetProperty("submodel",out _)){Field("submodel",1,1);Check(s.ContainsKey("focus"));}
        Field("wheelL",0.08,1);
        Field("wheelW",0.08,0.65);
        Field("dualGap",0,0.4);
        Field("padL",0.08,1.5);
        Field("padW",0.08,1.5);
        Field("bedK",10000,1000000000);
        Field("samples",2,10);
        if(c.TryGetProperty("sweeps",out _)){Field("sweeps",2,4);Check(s["sweeps"]%1==0);}
        if(c.TryGetProperty("local",out _)){Field("local",5,30);Check(s.ContainsKey("sweeps") && s["local"]%1==0);}
        if(c.TryGetProperty("cut",out _)){Field("cut",.1,2);Check(s.ContainsKey("local"));}
        Field("passes",2,6);
        Field("tol",0.005,0.15);
        double tire=s["wheelW"]*(s["dualGap"]>0?2:1)+s["dualGap"];
        var p=r.GetProperty("spatial");var a=r.GetProperty("structure");
        double track=Value(p,"track");
        Check(s["samples"]%1==0 && s["passes"]%1==0 && tire<=2*Value(p,"edge") && tire<=track
            && (Value(a,"lanes")==1 || tire<=3-track)
            && s["padW"]<=Value(r.GetProperty("foundation"),"width")/Value(a,"girders"));
    }

    private static IEnumerable<(int i,double l,double h,double a,double d)> Bands(double[] axis,double start,double end)
    {
        for(int i=0;i<axis.Length-1;i++)
        {
            double l=Max(start,axis[i]),h=Min(end,axis[i+1]);
            if(h>l)yield return(i,l,h,axis[i],axis[i+1]-axis[i]);
        }
    }

    private static IEnumerable<(int i,double t,double weight)> Gauss(double[] axis,double start,double end)
    {
        foreach(var (i,l,h,a,d) in Bands(axis,start,end))
        for(int sign=-1;sign<=1;sign+=2)
            yield return(i,((l+h+sign*(h-l)/Sqrt(3))/2-a)/d,(h-l)/2);
    }

    // Integrate bilinear shape functions over the tire in developed deck coordinates.
    internal static Dictionary<int,double> Footprint(double[] xs,double[] ys,double at,double y,Inputs c,double k)
    {
        double length=c["wheelL"],width=c["wheelW"];
        var values=new Dictionary<int,double>();
        foreach(var (j,l,h,b,dy) in Bands(ys,y-width/2,y+width/2))
        {
            var cuts=new List<double>{l,h};
            if(k!=0)foreach(double station in xs)foreach(double u in new[]{-length/2,length/2})
            {
                double v=(at+u-station)/k;
                if(v>l && v<h)cuts.Add(v);
            }
            cuts.Sort();
            for(int z=1;z<cuts.Count;z++)for(int sign=-1;sign<=1;sign+=2)
            {
                double start=cuts[z-1],end=cuts[z],lateral=(start+end+sign*(end-start)/Sqrt(3))/2;
                double center=at-k*lateral,t=(lateral-b)/dy;
                foreach(var (i,left,right,a,dx) in Bands(xs,center-length/2,center+length/2))
                {
                    double s=((left+right)/2-a)/dx,f=(right-left)*(end-start)/(2*length*width);
                    for(int m=0;m<=1;m++)for(int n=0;n<=1;n++)
                    {
                        int id=((i+m)*ys.Length+j+n)*5+2;
                        values[id]=values.GetValueOrDefault(id)+f*(m==0?1-s:s)*(n==0?1-t:t);
                    }
                }
            }
        }
        return values;
    }

    private static IEnumerable<(double y,double share)> Tires(Inputs s,double center,double track,bool single)
    {
        double gap=s["dualGap"],split=(s["wheelW"]+gap)/2;
        foreach(int sign in new[]{-1,1})
        {
            double y=center+sign*track/2;
            if(single || gap==0)yield return(y,.5);
            else {yield return(y-split,.25);yield return(y+split,.25);}
        }
    }

    private static double[][] LaneCenters(Inputs a,Inputs p,double w)
    {
        double lo=p["edge"]+p["track"]/2,hi=w-lo-3*(a["lanes"]-1);
        return new[]{lo,(lo+hi)/2,hi}.Select(x=>Enumerable.Range(0,(int)a["lanes"]).Select(j=>x+3*j-w/2).ToArray()).ToArray();
    }

    private static double[][] DeckForces(Inputs s,Inputs a,Inputs p,double w,double dead,
        double[] loc,double[] xs,double[] ys,int[] webs,LocalMesh? mesh,double[][]? stations,double[]? batch=null)
    {
        int m=(int)s["samples"];
        var anchors=new List<double>();
        for(int i=0;i<loc.Length-1;i++)for(int j=0;j<m;j++)anchors.Add(loc[i]+(loc[i+1]-loc[i])*j/m);
        anchors.Add(loc[^1]);
        if(stations!=null)anchors=[..stations.SelectMany(line=>line.SkipLast(1)),loc[^1]];
        if(batch!=null)anchors=[..batch];
        bool fatigue=s.ContainsKey("_fatigue");
        int count=(fatigue?6:10)*anchors.Count;
        var f=Enumerable.Range(0,mesh?.Size??xs.Length*ys.Length*5).Select(_=>new double[4+3*count]).ToArray();
        double Length(int i)=>(xs[Min(xs.Length-1,i+1)]-xs[Max(0,i-1)])/2;
        double k=Tan(PI*s["skew"]/180);
        if(mesh!=null)mesh.Gravity(f,dead/webs.Length);
        else for(int i=0;i<xs.Length;i++)foreach(int j in webs)f[(i*ys.Length+j)*5+2][0]=dead*Length(i)/webs.Length;
        (double x,double load)[][] vehicles=[
            [(0,a["front"]),(a["firstGap"],a["rear"]),(a["firstGap"]+a["rearGap"],a["rear"])],
            [(0,a["tandem"]),(a["tandemGap"],a["tandem"])]];
        if(fatigue)vehicles=[vehicles[0]];
        var centers=LaneCenters(a,p,w);
        for(int band=0;band<3;band++)
        {
            foreach(double y in centers[band])
            {
                if(mesh!=null){mesh.Lane(f,y,band+1,a["lane"]);continue;}
                int j=0;
                while(j<ys.Length-2 && ys[j+1]<y)j++;
                double t=(y-ys[j])/(ys[j+1]-ys[j]);
                for(int i=0;i<xs.Length;i++)
                {
                    int id=(i*ys.Length+j)*5+2;
                    double weight=Length(i)*a["lane"];
                    f[id][band+1]+=weight*(1-t);f[id+5][band+1]+=weight*t;
                }
            }
            int col=4+band*count;
            var cache=new Dictionary<(double,bool),Dictionary<int,double>>();
            foreach(var v in vehicles)foreach(int sign in new[]{1,-1})foreach(var axle in v)foreach(double anchor in anchors)
            {
                foreach(var (u,load) in v)
                {
                    double at=anchor+sign*(u-axle.x);
                    bool single=v.Length==3 && u==0;
                    if(!cache.TryGetValue((at,single),out var values))
                    {
                        values=cache[(at,single)]=new();
                        if(at>=xs[0]-w && at<=xs[^1]+w)
                        foreach(double lane in centers[band])foreach(var (y,share) in Tires(s,lane,p["track"],single))
                        foreach(var (id,value) in mesh?.Wheel(at,y,s,k)??Footprint(xs,ys,at,y,s,k))
                            values[id]=values.GetValueOrDefault(id)+value*share;
                    }
                    foreach(var (id,value) in values)f[id][col]+=value*load*(1+a["impact"]);
                }
                col++;
            }
        }
        return f;
    }

    private sealed record Spring(int[] Id,double[] N,double K,int Pad);
    private sealed record BearingPatch(int Line,double X,double Y,Dictionary<int,double> Weights);
    private static List<BearingPatch> ElasticPads(Inputs s,double[] xs,double[] ys,double[] loc,int[] webs,double[,] k,List<Spring>? springs,LocalMesh? mesh)
    {
        double l=s["padL"],w=s["padW"];
        var pads=new List<BearingPatch>();
        for(int line=0;line<loc.Length;line++)
        {
            if(line>0)Check(loc[line]-loc[line-1]>=2*l);
            double x=Max(xs[0]+l/2,Min(xs[^1]-l/2,loc[line]));
            foreach(int j in webs)
            {
                double y=ys[j];var row=new Dictionary<int,double>();
                if(mesh!=null)mesh.Pad(x,y,l,w,s["bedK"],pads.Count,row,springs!);
                else foreach(var (i,t,dx) in Gauss(xs,x-l/2,x+l/2))
                foreach(var (b,u,dy) in Gauss(ys,y-w/2,y+w/2))
                {
                    int a=(i*ys.Length+b)*5+2,d=a+5*ys.Length;
                    int[] ids=[a,a+5,d,d+5];
                    double[] shapes=[(1-t)*(1-u),(1-t)*u,t*(1-u),t*u];
                    double factor=dx*dy*s["bedK"];
                    springs?.Add(new(ids,shapes,factor,pads.Count));
                    for(int v=0;v<4;v++)
                    {
                        int id=ids[v];
                        row[id]=row.GetValueOrDefault(id)+factor*shapes[v];
                        for(int z=0;z<4;z++)k[id,ids[z]]+=factor*shapes[v]*shapes[z];
                    }
                }
                pads.Add(new(line,x,y,row));
            }
        }
        return pads;
    }

    private static void AddScaled(double[] dst,double[] src,double a)
    {
        if(a==0)return;
        int i=0,n=System.Numerics.Vector<double>.Count;
        var scale=new System.Numerics.Vector<double>(a);
        for(;i+n<=src.Length;i+=n)
            (new System.Numerics.Vector<double>(dst,i)+scale*new System.Numerics.Vector<double>(src,i)).CopyTo(dst,i);
        for(;i<src.Length;i++)dst[i]+=a*src[i];
    }
    private static void ContactSolve(double[,] k,double[][] u,int ny,bool factored=false)
    {
        // Banded Cholesky with all vehicle positions as simultaneous load columns.
        int band=5*ny+9,n=u.Length;
        bool Fixed(int id)=>id==1 || (id<5*ny && id%5==0);
        for(int i=0;i<n;i++)
        {
            if(Fixed(i))continue;
            for(int j=Max(0,i-band);j<=i;j++)
            {
                if(Fixed(j))continue;
                double x=k[i,j];
                if(factored){if(i!=j)AddScaled(u[i],u[j],-x);continue;}
                for(int t=Max(0,i-band);t<j;t++)if(!Fixed(t))x-=k[i,t]*k[j,t];
                if(i==j){Check(x>0);k[i,i]=Sqrt(x);}
                else {k[i,j]=x/k[j,j];AddScaled(u[i],u[j],-k[i,j]);}
            }
            for(int c=0;c<u[i].Length;c++)u[i][c]/=k[i,i];
        }
        for(int i=n-1;i>=0;i--)
        {
            if(Fixed(i))continue;
            for(int j=i+1;j<Min(n,i+band+1);j++)if(!Fixed(j))AddScaled(u[i],u[j],-k[j,i]);
            for(int c=0;c<u[i].Length;c++)u[i][c]/=k[i,i];
        }
    }


    private static ShellBounds ContactBounds(double[] v,Inputs a)
    {
        double hi=0,lo=0,upper=0,lower=0;
        int count=(v.Length-4)/3;
        for(int band=0;band<3;band++)
        {
            double max=double.NegativeInfinity,min=double.PositiveInfinity;
            int start=4+band*count;
            for(int j=start;j<start+count;j++){max=Max(max,v[j]);min=Min(min,v[j]);}
            upper=Max(upper,max);lower=Min(lower,min);
            hi=Max(hi,v[band+1]+max);lo=Min(lo,v[band+1]+min);
        }
        double gd=v[0]*a["deadFactor"],gl=a["liveFactor"];
        return new(Max(0,gd+gl*hi),Max(0,-gd-gl*lo),upper-lower,hi,lo);
    }

    private static ContactPass ContactAnalysis(Inputs s,Inputs a,Inputs p,double w,double depth,double dead,
        double[][] lines,double[] ys,Tile[]? cells,double[][]? stations=null,double[]? transverse=null)
    {
        double[] loc=[..lines.Select(t=>t[0]),lines[^1][^1]];
        double[] xs=[..lines.SelectMany(t=>t.SkipLast(1)),loc[^1]];
        int ny=ys.Length,nx=xs.Length,n=(int)a["girders"],size=5*ny*nx;
        int[] webs=Enumerable.Range(0,n).Select(i=>Array.IndexOf(ys,w*((i+.5)/n-.5))).ToArray();
        var xy=xs.SelectMany(x=>ys.Select(y=>ShellPoint(s,x,y))).ToArray();
        var mesh=cells==null?null:new LocalMesh(cells,xs,ys,s,transverse);
        var k=mesh==null?new double[size,size]:new double[0,0];
        if(mesh!=null)size=mesh.Size;
        double e=4700*Sqrt(a["fc"])*1000*a["cracked"],h=a["slab"];
        var blocks=new List<ResponseMatrix>();
        int span=0;
        if(mesh!=null)mesh.Build(e,h,a["web"],depth,loc,blocks);
        else for(int i=0;i<nx-1;i++)
        {
            if(xs[i]>=loc[span+1])span++;
            for(int j=0;j<ny-1;j++)
            {
                int b=i*ny+j;
                int[] corners=[b,b+ny,b+ny+1,b+1];
                int[] ids=corners.SelectMany(t=>Enumerable.Range(5*t,5)).ToArray();
                var coords=new double[4,2];
                for(int t=0;t<4;t++)(coords[t,0],coords[t,1])=xy[corners[t]];
                var panel=ShellPanel(coords,e,h);
                Assemble(k,ids,panel.k);blocks.Add(new(ids,panel.result,-1));
                if(!webs.Contains(j))continue;
                var beam=ShellWeb(coords,e,a["web"],depth-h,depth/2);
                Assemble(k,ids[..10],beam.k);blocks.Add(new(ids[..10],beam.result,span));
            }
        }
        List<Spring>? springs=s.ContainsKey("sweeps")?new():null;
        var patches=ElasticPads(s,xs,ys,loc,webs,k,springs,mesh);
        var u=DeckForces(s,a,p,w,dead,loc,xs,ys,webs,mesh,stations);
        int cols=u[0].Length;
        var residual=new double[cols];
        for(int i=2;i<size;i+=5)AddScaled(residual,u[i],-1);
        void Solve(double[][] v,bool ready)
        {
            if(mesh!=null)mesh.Matrix.Solve(v);
            else ContactSolve(k,v,ny,ready);
        }
        if(mesh!=null)mesh.SolveLoads(u,springs!);
        else Solve(u,false);
        double[]? loss=null;int iterations=0;double nonlinearResidual=0;
        double[][]? forces=null;
        if(springs!=null)
        {
            loss=new double[patches.Count];
            if(HasOpening(u,springs,a)){
                u=u.Select(row=>Combinations(row,a)).ToArray();
                residual=Combinations(residual,a);
                forces=Release(v=>Solve(v,true),u,springs,loss,out iterations,out nonlinearResidual);
            }
        }
        ShellBounds Bounds(double[] v)=>forces==null?ContactBounds(v,a):CombinedBounds(v,a);
        var reactions=loc.Select(_=>new double[u[0].Length]).ToArray();
        var pads=new List<double[]>();
        double area=s["padW"]*s["padL"];
        foreach(var pad in patches)
        {
            var v=forces?[pads.Count]??new double[cols];
            if(forces==null)foreach(var (id,value) in pad.Weights)AddScaled(v,u[id],value);
            AddScaled(reactions[pad.Line],v,1);
            var z=Bounds(v);
            double low=(v[0]+z.lo)/area,high=(v[0]+z.hi)/area;
            if(transverse==null)pads.Add([pad.Line,pad.X,pad.Y,low,high]);
            else
            {
                double lo=double.PositiveInfinity,hi=double.NegativeInfinity,range=0;
                double[] point=new double[u[0].Length];
                foreach(var spring in springs!.Where(o=>o.Pad==pads.Count))
                {
                    Array.Clear(point);
                    for(int j=0;j<spring.Id.Length;j++)AddScaled(point,u[spring.Id[j]],spring.N[j]*s["bedK"]);
                    if(forces!=null)for(int j=0;j<point.Length;j++)point[j]=Max(0,point[j]);
                    var b=Bounds(point);
                    lo=Min(lo,point[0]+b.lo);
                    hi=Max(hi,point[0]+b.hi);
                    range=Max(range,b.hi-b.lo);
                }
                pads.Add([pad.Line,pad.X,pad.Y,low,high,lo,hi,range]);
            }
        }
        var bearings=reactions.Select(v=>{
            AddScaled(residual,v,1);
            var z=Bounds(v);
            return new ShellReaction(v[0],z.hi,v[0]+z.lo);
        }).ToArray();
        var girders=Enumerable.Repeat(new WebResponse(0,0,0,0,0,0,0),lines.Length).ToArray();
        double plate=0,twist=0,membrane=0,swing=0,torsion=0;
        var field=new double[cells?.Length??(nx-1)*(ny-1)];
        int panelId=0;
        int endCells=(int)s.GetValueOrDefault("_end")*UnitCell;
        double[][]? ranges=endCells>0?[new double[2],new double[2],new double[2]]:null;
        mesh?.StartCuts(u[0].Length);
        if(springs!=null && forces==null)residual=Combinations(residual,a);
        var response=new double[u[0].Length];
        foreach(var (ids,result,index) in blocks)
        {
            double indicator=0,maxTwist=0;
            for(int r=0;r<result.GetLength(0);r++)
            {
                Array.Clear(response);
                for(int j=0;j<ids.Length;j++)AddScaled(response,u[ids[j]],result[r,j]);
                if(index<0)mesh?.RecordPanel(panelId,r,response);
                if(index<0 && r>=54)continue;
                var z=Bounds(response);
                if(index<0)
                {
                    if(ranges!=null && r%6<3)
                    {
                        int component=r%6==2?1:0;
                        ranges[0][component]=Max(ranges[0][component],z.range);
                        if(cells![panelId].X<endCells)ranges[1][component]=Max(ranges[1][component],z.range);
                        if(cells[panelId].X>=(nx-1)*UnitCell-endCells)ranges[2][component]=Max(ranges[2][component],z.range);
                    }
                    if(r%6<2){plate=Max(plate,z.Peak);swing=Max(swing,z.range);indicator=Max(indicator,z.Peak);}
                    else if(r%6==2)
                    {
                        twist=Max(twist,z.Peak);torsion=Max(torsion,z.range);maxTwist=Max(maxTwist,z.Peak);
                        mesh?.RecordTwist(panelId,z);
                    }
                    else membrane=Max(membrane,z.Peak);
                    continue;
                }
                var g=girders[index];
                girders[index]=r switch
                {
                    2=>g with {shear=Max(g.shear,z.Peak)},
                    3=>g with {torque=Max(g.torque,z.Peak)},
                    4=>g with {axial=Max(g.axial,z.Peak),axialSwing=Max(g.axialSwing,z.range)},
                    _=>g with {positive=Max(g.positive,z.pos),negative=Max(g.negative,z.neg),swing=Max(g.swing,z.range)}
                };
            }
            if(index<0)field[panelId++]=indicator+maxTwist;
        }
        return new(new(mesh?.Count??nx*ny,field.Length,cols-4,residual.Max(t=>Abs(t)),plate+twist,membrane,swing+torsion,girders,bearings),
            pads.ToArray(),field,loss,iterations,nonlinearResidual,mesh?.Recover(u,Bounds,a["web"],depth-h))
        {
            EndRanges=ranges,
            Peaks=s.ContainsKey("focus")?mesh!.CriticalAnchors(depth-h,a["web"],(cols-4)/30,forces!=null,a):null
        };
    }

    private static ContactPass MeshPass(Inputs s,Inputs a,Inputs p,double w,double depth,double dead,
        double[][] lines,double[] ys,Tile[]? cells,double[][]? stations=null)
    {
        if(s["continuous"]!=0 || lines.Length==1)return ContactAnalysis(s,a,p,w,depth,dead,lines,ys,cells,stations);
        int step=(int)s["panels"]*UnitCell;
        var parts=lines.Select((line,i)=>ContactAnalysis(s,a,p,w,depth,dead,[line],ys,
            cells?.Where(v=>v.X/step==i).Select(v=>v with{X=v.X-i*step}).ToArray(),stations==null?null:[stations[i]])).ToArray();
        var items=parts.Select(t=>t.Report).ToArray();
        var reactions=Enumerable.Repeat(new ShellReaction(0,0,0),lines.Length+1).ToArray();
        for(int i=0;i<lines.Length;i++)
        {
            foreach(var patch in parts[i].Pads)patch[0]+=i;
            for(int j=0;j<2;j++)
            {
                var x=reactions[i+j];var y=items[i].bearings[j];
                reactions[i+j]=new(x.dead+y.dead,x.live+y.live,x.minimum+y.minimum);
            }
        }
        return new(new(items.Sum(x=>x.nodes),items.Sum(x=>x.elements),items.Sum(x=>x.cases),items.Max(x=>x.balance),
            items.Max(x=>x.plate),items.Max(x=>x.membrane),items.Max(x=>x.plateSwing),items.Select(x=>x.girders[0]).ToArray(),reactions),
            parts.SelectMany(t=>t.Pads).ToArray(),parts.SelectMany(t=>t.Field).ToArray(),parts[0].Loss==null?null:parts.SelectMany(t=>t.Loss!).ToArray(),parts.Max(t=>t.Iterations),parts.Max(t=>t.Residual),
            cells==null?null:new JointBalance(parts.Sum(t=>t.Local!.masters),parts.Max(t=>t.Local!.equilibrium),
                parts.SelectMany(t=>t.Local!.joints).ToArray())
            {
                cuts=parts[0].Local!.cuts is {} first?first with {
                    rows=parts.SelectMany(t=>t.Local!.cuts!.rows).ToArray(),
                    gauss=first.gauss==null?null:parts.SelectMany(t=>t.Local!.cuts!.gauss!).ToArray()}:null
            }) {Peaks=parts[0].Peaks==null?null:parts.SelectMany(p=>p.Peaks!).ToArray()};
    }

    private static double[] Refine(double[] axis,double[] values,double[] marks,int divisor,double[]? edges=null)
    {
        double peak=Max(1e-9,values.Max());
        long Score(int i)
        {
            double d=axis[i+1]-axis[i];
            double gradient=Max(Abs(values[i]-values[Max(0,i-1)]),Abs(values[i]-values[Min(values.Length-1,i+1)]));
            bool near=marks.Any(x=>axis[i]-1e-9<=x && x<=axis[i+1]+1e-9);
            bool edge=edges?.Any(z=>axis[i]+.2*d<=z && z<=axis[i+1]-.2*d)??false;
            return (long)(d*((edge?1:0)+.25+(values[i]+gradient)/peak+(near?.55:0))*1e6+.5);
        }
        double Cut(int i)
        {
            double mid=(axis[i]+axis[i+1])/2;
            return edges?.Where(z=>Abs(z-mid)<=.3*(axis[i+1]-axis[i]))
                .OrderBy(z=>Round(Abs(z-mid),9)).ThenBy(z=>z).FirstOrDefault(mid)??mid;
        }
        var extra=Enumerable.Range(0,values.Length).OrderByDescending(Score)
            .Take((values.Length+divisor-1)/divisor).Select(Cut);
        return axis.Concat(extra).Order().ToArray();
    }

    private static double[][] Metrics(ContactPass pass,double slope,double h)
    {
        var r=pass.Report;
        double[] Web(Func<WebResponse,double> f)=>r.girders.Select(f).ToArray();
        double[][] values=[[r.plate],[r.membrane],Web(g=>g.positive),Web(g=>g.negative),Web(g=>g.shear),Web(g=>g.torque),Web(g=>g.axial),
            r.bearings.Select(b=>b.dead).ToArray(),r.bearings.Select(b=>b.live).ToArray(),r.bearings.Select(b=>b.minimum).ToArray(),
            pass.Pads.Select(b=>b[3]).ToArray(),pass.Pads.Select(b=>b[4]).ToArray(),
            [Pow(r.plateSwing,slope)],Web(g=>Pow(g.swing+.4*h*g.axialSwing,slope))];
        if(pass.Local is not {} d)return values;
        values=[..values,d.joints.Select(x=>x[0]).ToArray(),d.joints.Select(x=>Pow(x[1],slope)).ToArray()];
        if(d.cuts is not {} cuts)return values;
        var metrics=values.ToList();
        metrics.AddRange(Enumerable.Range(3,10).Select(i=>cuts.rows.Select(r=>i is 9 or 12?Pow(r[i],slope):r[i]).ToArray()));
        if(cuts.gauss is {} gp)
        {
            int n=cuts.rows.Length/gp.Length;
            for(int j=0;j<gp.Length;j++)
            {
                var rows=cuts.rows[(j*n)..((j+1)*n)];
                foreach(int index in new[]{14,6,9,12,13,15})
                    metrics.Add(rows.Select(v=>index is 14 or 6?v[index]:Pow(v[index],slope)).ToArray());
                metrics.AddRange([[gp[j][2]],[gp[j][3]],[Pow(gp[j][4],slope)],[Pow(gp[j][5],slope)]]);
            }
        }
        return metrics.ToArray();
    }

    private static double[] Changes(double[][] x,double[][] y)
    {
        var e=x.Zip(y,RelativeChange).ToArray();
        if(e.Length==14)return e;
        e[2]=Max(e[2],e[14]);e[12]=Max(e[12],e[15]);
        if(e.Length>16)
        {
            e[0]=Max(e[0],Max(e[23],e[24]));
            e[2]=Max(e[2],e[16..22].Max());
            e[12]=Max(e[12],Max(e[22],e[25]));
        }
        for(int i=26;i<e.Length;i+=10)
        {
            e[0]=Max(e[0],Max(e[i],e[i+6]));
            e[2]=Max(e[2],Max(e[i+1],e[i+7]));
            e[12]=Max(e[12],Max(e[(i+2)..(i+6)].Max(),Max(e[i+8],e[i+9])));
        }
        return e[..14];
    }

    private static double RelativeChange(double[] x,double[] y)
    {
        double d=1e-6,delta=0;
        for(int i=0;i<x.Length;i++)
        {
            d=Max(d,Max(Abs(x[i]),Abs(y[i])));
            delta=Max(delta,Abs(x[i]-y[i]));
        }
        return delta/d;
    }

    private static ShellResult VehicleSweep(Inputs s,Inputs a,Inputs p,double w,double depth,double dead,
        List<(double[][] X,double[] Y,Tile[]? Cells)> grids,JointBalance[] history,Refinement[] levels,double[][] tracks,ContactPass current,int meshReason,TargetReview? target)
    {
        static bool Balanced(ContactPass v)=>v.Report.balance<=1e-5 && v.Residual<=1e-7 && (v.Local?.equilibrium??0)<=1e-5;
        double[] Compare(ContactPass left,ContactPass right)
        {
            double[][] Values(ContactPass item)=>Metrics(item,s["slope"],depth-a["slab"]);
            var e=Changes(Values(left),Values(right));
            double area=left.Loss!.Zip(right.Loss!,(x,y)=>Abs(x-y)).Max();
            return [e[..2].Max(),e[2..7].Max(),e[7..10].Max(),Max(area,e[10..12].Max()),e[12..].Max()];
        }
        var spec=new Inputs(s);
        var rows=new List<SweepStep>();
        var coupled=new List<double>();
        int streak=0;
        var (lines,ys,cells)=grids[^1];
        int focus=(int)s.GetValueOrDefault("focus",-1),normal=(int)s["sweeps"],cap=240/lines.Length;
        if(focus>lines.Length)focus=0;
        if(focus>=0)while(normal>0&&((int)s["samples"]<<normal)>cap-2)normal--;
        var hot=target?.hot.SelectMany(row=>row).ToHashSet()??new HashSet<int>();
        double[][] stations=[];
        int samples=0;
        int rounds=s.ContainsKey("transfer")?6:2;
        for(int i=0;i<=normal+(focus>=0?rounds:0);i++)
        {
            if(i<=normal)
            {
                samples=(int)s["samples"]<<i;
                if(i>0&&samples>cap)break;
                stations=lines.Select(line=>Enumerable.Range(0,samples).Select(j=>line[0]+(line[^1]-line[0])*j/samples).Append(line[^1]).ToArray()).ToArray();
            }
            else
            {
                if(i==normal+1)streak=0;
                int extra=i>normal+2?24/lines.Length:Min((samples+1)/2,(cap-samples+normal+2-i)/(normal+3-i));
                stations=InsertStations(stations,current.Peaks!,hot,focus,s["continuous"]!=0,extra);
                samples+=extra;
            }
            spec["samples"]=samples;
            var prev=current;
            if(i>0)current=MeshPass(spec,a,p,w,depth,dead,lines,ys,cells,i>normal?stations:null);
            double[] delta=i==0?new double[5]:Compare(prev,current);
            var r=current.Report;
            rows.Add(new(samples,r.cases,delta,r.balance,current.Residual,current.Iterations,
                current.Loss!.Max(),current.Pads.Max(t=>t[4]),r.girders.Max(g=>g.negative),r.plate,r.membrane){stations=i>normal?stations:null});
            streak=i>0 && delta.Max()<=s["tol"] && Balanced(current)?streak+1:0;
            if(!Balanced(current) || (streak>=2&&(focus<0||i>=normal+2)))break;
        }
        int reason=!Balanced(current)?4:meshReason!=0?meshReason:streak>=2?0:3;
        if(reason==0)
        {
            var prior=current;
            for(int j=2;j<=3;j++)
            {
                var (x,y,tiles)=grids[^j];
                var trial=MeshPass(spec,a,p,w,depth,dead,x,y,tiles,rows[^1].stations);
                double error=Compare(trial,prior).Max();
                coupled.Add(error);
                if(!Balanced(trial))reason=4;
                else if(error>s["tol"] && reason==0)reason=5;
                prior=trial;
            }
        }
        current.Report.contact=new(levels,lines,ys,current.Pads,tracks,reason,reason==0,current.Loss!.Max()==0)
        {
            local=cells==null?null:new(cells.Select(c=>new[]{c.X,c.Y,c.D}).ToArray(),
                grids.Zip(grids.Skip(1),(prior,next)=>{
                    var survivors=next.Cells!.ToHashSet();
                    return Enumerable.Range(0,prior.Cells!.Length).Where(i=>!survivors.Contains(prior.Cells[i])).ToArray();
                }).ToArray(),history,current.Local!){target=target},
            nonlinear=new(current.Loss!,meshReason,rows.ToArray(),coupled.ToArray(),streak>=2)
        };
        return current.Report;
    }

    internal static ShellResult AdaptiveShell(Inputs s,Inputs a,Inputs p,double w,double depth,double dead,double[] loc)
    {
        int m=(int)s["panels"],n=(int)a["girders"];
        var lines=Enumerable.Range(0,loc.Length-1).Select(i=>Enumerable.Range(0,m)
            .Select(j=>loc[i]+(loc[i+1]-loc[i])*j/m).Append(loc[i+1]).ToArray()).ToArray();
        double[] ys=[-w/2,..Enumerable.Range(0,n).Select(j=>w*((j+.5)/n-.5)),w/2];
        var marks=LaneCenters(a,p,w).SelectMany(v=>v).SelectMany(y=>Tires(s,y,p["track"],false)).Select(t=>t.y)
            .Concat(ys[1..^1]).ToArray();
        bool advanced=s.ContainsKey("sweeps");
        var wheels=LaneCenters(a,p,w).SelectMany(v=>v).SelectMany(y=>new[]{false,true}
            .SelectMany(single=>Tires(s,y,p["track"],single))).Select(t=>t.y).ToArray();
        var lateral=advanced?wheels.SelectMany(y=>new[]{y-s["wheelW"]/2,y+s["wheelW"]/2})
            .Concat(ys[1..^1].SelectMany(y=>new[]{y-s["padW"]/2,y+s["padW"]/2})).ToArray():null;
        var grids=new List<(double[][] X,double[] Y,Tile[]? Cells)>();
        var history=new List<JointBalance>();
        Tile[]? cells=s.ContainsKey("local")?Enumerable.Range(0,m*lines.Length).SelectMany(i=>
            Enumerable.Range(0,ys.Length-1).Select(j=>new Tile(i*UnitCell,j*UnitCell,UnitCell))).ToArray():null;
        TargetReview? target=null;
        int focus=(int)s.GetValueOrDefault("focus",-1);
        if(focus>lines.Length)focus=0;
        var backlog=new Dictionary<int,double>();
        var seeds=new HashSet<int>();
        int NodeCount(Tile[] tiles)=>tiles.SelectMany(t=>t.Points((int)s.GetValueOrDefault("order",1))
            .Select(v=>(s["continuous"]!=0?0:t.X/(m*UnitCell),v))).Distinct().Count();
        var visited=new HashSet<int>();
        double[]? lastLoss=null;
        var levels=new List<Refinement>();
        double[][]? previous=null;
        int streak=0;
        for(int step=0;;step++)
        {
            grids.Add((lines,ys,cells));
            var pass=MeshPass(s,a,p,w,depth,dead,lines,ys,cells);
            if(pass.Local!=null)history.Add(pass.Local);
            var r=pass.Report;
            var current=Metrics(pass,s["slope"],depth-a["slab"]);
            double[] errors=previous==null?new double[current.Length]:Changes(previous,current);
            previous=current;
            if(advanced && lastLoss!=null)errors[10]=Max(errors[10],pass.Loss!.Zip(lastLoss,(x,y)=>Abs(x-y)).Max());
            lastLoss=pass.Loss;
            double error=errors.Max();
            streak=step>0 && error<=s["tol"] && r.balance<=1e-5?streak+1:0;
            levels.Add(new(r.nodes,r.elements,r.balance,r.plate,r.membrane,r.girders.Max(g=>g.negative),
                pass.Pads.Max(t=>t[4]),[errors[..2].Max(),errors[2..7].Max(),errors[7..10].Max(),errors[10..12].Max(),errors[12..].Max()],error));
            ShellResult Finish(int reason)
            {
                var tracks=LaneCenters(a,p,w)[1].SelectMany(y=>Tires(s,y,p["track"],false)).Select(t=>new[]{t.share,t.y}).ToArray();
                if(advanced)
                {
                    if(target!=null && target.hot.Count==history.Count-target.@base-1)
                        target.hot.Add(CutErrors(history[^2].cuts!,history[^1].cuts!,focus).Keys.Order().ToArray());
                    return VehicleSweep(s,a,p,w,depth,dead,grids,history.ToArray(),levels.ToArray(),tracks,pass,reason,target);
                }
                r.contact=new(levels.ToArray(),lines,ys,pass.Pads,tracks,reason,reason==0,pass.Pads.Min(t=>t[3])>=-1e-5);
                return r;
            }
            if(advanced && (r.balance>1e-5 || pass.Residual>1e-7 || (pass.Local?.equilibrium??0)>1e-5))return Finish(4);
            if(streak>=2&&backlog.Count==0)return Finish(0);
            if(step==s["passes"]&&cells==null)return Finish(1);
            if(cells!=null)
            {
                double[] xs=[..lines.SelectMany(v=>v.SkipLast(1)),loc[^1]];
                Tile[]? refined=null;
                if(target==null && step<s["passes"])
                {
                    refined=Subdivide(cells,pass.Field,(int)s["local"],m,xs,ys,wheels);
                    if(NodeCount(refined)>LocalLimit)refined=null;
                }
                if(refined==null)
                {
                    int stop=step>=s["passes"]?1:2;
                    if(focus<0||step==0)return Finish(stop);
                    target??=new(focus,step,[],[]);
                    var residual=CutErrors(history[^2].cuts!,history[^1].cuts!,focus);
                    target.hot.Add(residual.Keys.Order().ToArray());
                    int remaining=3-(step-target.@base);
                    foreach(var (index,value) in residual)if(!visited.Contains(index))backlog[index]=value;
                    int room=(LocalLimit-r.nodes)/16;
                    int[] picks=[];
                    foreach(var (index,value) in backlog)residual.TryAdd(index,value);
                    if(remaining>0&&room>0&&residual.Count>0&&seeds.Count==0)
                        refined=TargetPanels(cells,xs,ys,history[^1].cuts!,residual,(room+remaining-1)/remaining,visited,out picks);
                    if(refined==null)
                    {
                        if(remaining>0&&room<=0&&residual.Count>0)stop=2;
                        if(!s.ContainsKey("submodel")||seeds.Count+residual.Count==0)return Finish(stop);
                        seeds.UnionWith(residual.Keys);
                        if(step-(target.patch??step)>=PatchSteps)return Finish(1);
                        refined=Submodel(cells,xs,ys,history[^1].cuts!,seeds,out picks);
                        if(refined==null||NodeCount(refined)>PatchLimit)return Finish(2);
                        if(target.patch==null){target.patch=step;streak=0;}
                    }
                    target.picks.Add(picks);
                    visited.UnionWith(picks);
                    foreach(int index in picks)backlog.Remove(index);
                }
                cells=refined;
                continue;
            }
            var next=new List<double[]>();int offset=0;
            var across=new double[ys.Length-1];
            foreach(var line in lines)
            {
                var along=new double[line.Length-1];
                for(int i=0;i<along.Length;i++)for(int j=0;j<across.Length;j++)
                {
                    double v=pass.Field[offset++];along[i]=Max(v,along[i]);across[j]=Max(v,across[j]);
                }
                var targets=new List<double>();
                if(advanced)
                {
                    targets.Add(line[0]+s["padL"]/(s["continuous"]==0 || line[0]==loc[0]?1:2));
                    targets.Add(line[^1]-s["padL"]/(s["continuous"]==0 || line[^1]==loc[^1]?1:2));
                    double k=Tan(PI*s["skew"]/180);
                    for(int j=0;j<=s["samples"];j++)
                    {
                        double x=line[0]+(line[^1]-line[0])*j/s["samples"];
                        foreach(double y in wheels){
                            targets.Add(x-k*y-s["wheelL"]/2);
                            targets.Add(x-k*y+s["wheelL"]/2);
                        }
                    }
                }
                next.Add(Refine(line,along,[line[0],line[^1]],3,targets.ToArray()));
            }
            var cuts=Refine(ys,across,marks,4,lateral);
            if((next.Sum(t=>t.Length)-(lines.Length-1)*s["continuous"])*cuts.Length>ContactLimit)return Finish(2);
            lines=next.ToArray();ys=cuts;
        }
    }
}

