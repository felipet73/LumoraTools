using System.Text.Json;
using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    internal sealed record WebResponse(double positive,double negative,double shear,double torque,double axial,double swing,double axialSwing);
    internal sealed record ShellReaction(double dead,double live,double minimum);
    internal sealed record FatigueResult(double stress,double damage);
    internal sealed record ShellResult(int nodes,int elements,int cases,double balance,double plate,double membrane,
        double plateSwing,WebResponse[] girders,ShellReaction[] bearings)
    {
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public ContactResult? contact {get;set;}
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public Endurance? review {get;set;}
        public double traffic {get;set;}
        public FatigueResult[] fatigue {get;set;}=[];
        public FatigueResult deck {get;set;}=null!;
        public double damage {get;set;}
        public double[] punching {get;set;}=[];
        public double wallAdd {get;set;}
        public double capAdd {get;set;}
        public bool ok {get;set;}
    }

    internal static Inputs ShellInputs(JsonElement r,JsonElement spec)
    {
        var a=r.GetProperty("structure");var search=r.GetProperty("search");
        double width=Value(r.GetProperty("foundation"),"width");
        var s=new Inputs();
        void Field(string key,double lo,double hi)
        {
            double x=Value(spec,key); Check(x>=lo && x<=hi);s[key]=x;
        }
        Field("continuous",0,1);
        Field("radius",-50000,50000);
        Field("skew",-35,35);
        Field("panels",2,8);
        Field("pierSteps",0,2);
        Field("pierStep",0.05,0.5);
        Field("slabStep",0.01,0.1);
        Field("seatStep",0.05,0.3);
        Field("trucks",1,50000);
        Field("years",1,120);
        Field("growth",0,0.08);
        Field("stress",20,500);
        Field("cycles",10000,100000000);
        Field("slope",2,8);
        double length=Value(r,"span")+Value(search,"increment")*(Value(search,"sizes")-1);
        Check(r.TryGetProperty("spatial",out _) && new[]{"panels","pierSteps","continuous","years"}.All(k=>s[k]%1==0)
            && (s["radius"]==0||Abs(s["radius"])>=Max(2*width,length))
            && Value(search,"diameter")+s["pierSteps"]*s["pierStep"]<=Min(width-.05,6)
            && (Value(a,"girders")+2)*(Value(search,"maxPiers")+1)*(s["panels"]+1)<=200);
        if(spec.TryGetProperty("contact",out var c))ContactInputs(s,c,r);
        if(spec.TryGetProperty("review",out var review))ReviewInputs(s,review);
        return s;
    }
    internal static (double x,double y) ShellPoint(Inputs s,double x,double y)
    {
        double r=s["radius"],k=Tan(s["skew"]*PI/180);
        if(r==0)return(x+y*k,y);
        double u=x/r;
        return ((r-y)*Sin(u)+y*k*Cos(u),2*r*Pow(Sin(u/2),2)+y*(Cos(u)+k*Sin(u)));
    }

    private sealed record ResponseMatrix(int[] ids,double[,] result,int span);
    private static double[,] ShellProduct(double[,] a,double[,] b)
    {
        int n=a.GetLength(0),m=b.GetLength(1);
        var c=new double[n,m];
        for(int i=0;i<n;i++)for(int j=0;j<m;j++)for(int k=0;k<b.GetLength(0);k++)c[i,j]+=a[i,k]*b[k,j];
        return c;
    }
    private static void AddEnergy(double[,] k,double[,] strain,double[,] stress,double weight)
    {
        for(int i=0;i<k.GetLength(0);i++)for(int j=0;j<k.GetLength(1);j++)
            for(int q=0;q<strain.GetLength(0);q++)k[i,j]+=weight*strain[q,i]*stress[q,j];
    }
    // Four-node membrane and Mindlin bending, shear tied at the midpoints of opposite sides.
    internal static (double[,] k,double[,] result) ShellPanel(double[,] xy,double e,double h)
    {
        (double[] n,double[,] d,double[,] jac) Shape(double x,double y)
        {
            double[,] d={{y-1,1-y,1+y,-1-y},{x-1,-1-x,1+x,1-x}};
            for(int i=0;i<2;i++)for(int j=0;j<4;j++)d[i,j]/=4;
            return ([(1-x)*(1-y)/4,(1+x)*(1-y)/4,(1+x)*(1+y)/4,(1-x)*(1+y)/4],d,ShellProduct(d,xy));
        }
        double[] Edge(double x,double y,int i)
        {
            var (n,d,jac)=Shape(x,y);
            var v=new double[20];
            for(int j=0;j<4;j++)
            {
                v[5*j+2]=d[i,j];v[5*j+3]=-n[j]*jac[i,0];v[5*j+4]=-n[j]*jac[i,1];
            }
            return v;
        }
        var ex=Edge(0,-1,0);var fx=Edge(0,1,0);var ey=Edge(-1,0,1);var fy=Edge(1,0,1);
        double[,] c={{1,.2,0},{.2,1,0},{0,0,.4}},dmat=new double[3,3];
        for(int i=0;i<3;i++)for(int j=0;j<3;j++){c[i,j]*=e/.96;dmat[i,j]=c[i,j]*Pow(h,3)/12;}
        double[,] k=new double[20,20],result=new double[6,20];
        double area=0;double[] points=[-1/Sqrt(3),1/Sqrt(3)];
        foreach(double x in points)foreach(double y in points)
        {
            var (_,d,jac)=Shape(x,y);
            double det=jac[0,0]*jac[1,1]-jac[1,0]*jac[0,1];
            Check(det>1e-9);
            double[,] inv={{jac[1,1]/det,-jac[0,1]/det},{-jac[1,0]/det,jac[0,0]/det}};
            var grad=ShellProduct(inv,d);
            double[,] Gradient(int shift)
            {
                var g=new double[3,20];
                for(int j=0;j<4;j++)
                {
                    int i=5*j+shift;
                    g[0,i]=g[2,i+1]=grad[0,j];g[1,i+1]=g[2,i]=grad[1,j];
                }
                return g;
            }
            var b=Gradient(0);var r=Gradient(3);
            var shear=new double[2,20];
            for(int j=0;j<20;j++)
            {
                shear[0,j]=((1-y)*ex[j]+(1+y)*fx[j])/2;
                shear[1,j]=((1-x)*ey[j]+(1+x)*fy[j])/2;
            }
            shear=ShellProduct(inv,shear);
            var cb=ShellProduct(c,b);var dr=ShellProduct(dmat,r);
            AddEnergy(k,b,cb,h*det);AddEnergy(k,r,dr,det);AddEnergy(k,shear,shear,5*e*h*det/6/2.4);
            for(int i=0;i<3;i++)for(int j=0;j<20;j++)
            {
                result[i,j]+=det*dr[i,j];result[i+3,j]+=det*h*cb[i,j];
            }
            area+=det;
        }
        for(int i=0;i<6;i++)for(int j=0;j<20;j++)result[i,j]/=area;
        return(k,result);
    }

    private static (double[,] k,double[,] result) ShellWeb(double[,] xy,double e,double b,double h,double offset)
    {
        double x=xy[1,0]-xy[0,0],y=xy[1,1]-xy[0,1],l=Sqrt(x*x+y*y);
        x/=l;y/=l;
        var r=new double[4,10];
        r[0,2]=r[2,7]=1;r[1,3]=r[3,8]=x;r[1,4]=r[3,9]=y;
        var moment=ShellProduct(Bend(e*b*Pow(h,3)/12,l),r);
        double[] twist=[0,0,0,-y,x,0,0,0,y,-x],axial=[-x,-y,0,-offset*x,-offset*y,x,y,0,offset*x,offset*y];
        var result=new double[5,10];var k=new double[10,10];
        AddEnergy(k,r,moment,1);
        for(int j=0;j<10;j++)
        {
            result[0,j]=moment[1,j];result[1,j]=-moment[3,j];result[2,j]=moment[0,j];
            result[3,j]=e/2.4*TwistJ(b,h)/l*twist[j];result[4,j]=e*b*h/l*axial[j];
            for(int i=0;i<10;i++)k[i,j]+=twist[i]*result[3,j]+axial[i]*result[4,j];
        }
        return(k,result);
    }


    private static List<double[]> WheelPatterns(Inputs a,double[] stations)
    {
        (double x,double w)[][] vehicles=[
            [(0,a["front"]),(a["firstGap"],a["rear"]),(a["firstGap"]+a["rearGap"],a["rear"])],
            [(0,a["tandem"]),(a["tandemGap"],a["tandem"])]];
        var moves=new List<double[]>();
        foreach(var truck in vehicles)foreach(int sign in new[]{1,-1})
        foreach(var axle in truck)foreach(double anchor in stations)
        {
            double[] f=new double[stations.Length];
            foreach(var (x,w) in truck)
            {
                double t=anchor+sign*(x-axle.x);
                if(t<stations[0]-1e-9 || t>stations[^1]+1e-9)continue;
                int j=0;
                while(j<stations.Length-2 && stations[j+1]<t)j++;
                double k=Clamp((t-stations[j])/(stations[j+1]-stations[j]),0,1);
                f[j]+=w*(1-k);f[j+1]+=w*k;
            }
            moves.Add(f.Select(v=>v*(1+a["impact"])).ToArray());
        }
        return moves;
    }
    private readonly record struct ShellBounds(double pos,double neg,double range,double hi,double lo)
    {
        public double Peak=>Max(pos,neg);
    }
    internal static ShellResult ShellSolve(Inputs s,Inputs a,Inputs p,double w,double depth,double dead,double[] loc)
    {
        if(s.ContainsKey("padL"))return AdaptiveShell(s,a,p,w,depth,dead,loc);
        int spans=loc.Length-1;
        if(s["continuous"]==0 && spans>1)
        {
            var parts=Enumerable.Range(0,spans).Select(i=>ShellSolve(s,a,p,w,depth,dead,[loc[i],loc[i+1]])).ToArray();
            var reactions=Enumerable.Repeat(new ShellReaction(0,0,0),loc.Length).ToArray();
            for(int i=0;i<spans;i++)for(int j=0;j<2;j++)
            {
                var x=reactions[i+j];var y=parts[i].bearings[j];
                reactions[i+j]=new(x.dead+y.dead,x.live+y.live,x.minimum+y.minimum);
            }
            return new(parts.Sum(x=>x.nodes),parts.Sum(x=>x.elements),parts.Sum(x=>x.cases),parts.Max(x=>x.balance),
                parts.Max(x=>x.plate),parts.Max(x=>x.membrane),parts.Max(x=>x.plateSwing),parts.Select(x=>x.girders[0]).ToArray(),reactions);
        }
        int m=(int)s["panels"],n=(int)a["girders"],ny=n+2,nx=spans*m+1,size=nx*ny*5;
        var stations=new double[nx];stations[^1]=loc[^1];
        for(int i=0;i<nx-1;i++)stations[i]=loc[i/m]+(loc[i/m+1]-loc[i/m])*(i%m)/m;
        double[] cuts=[-w/2,..Enumerable.Range(0,n).Select(j=>w*((j+.5)/n-.5)),w/2];
        var xy=stations.SelectMany(x=>cuts.Select(y=>ShellPoint(s,x,y))).ToArray();
        double e=4700*Sqrt(a["fc"])*1000*a["cracked"],h=a["slab"];
        var k=new double[size,size];
        var blocks=new List<(int span,int[] ids,double[,] result)>();
        for(int i=0;i<nx-1;i++)for(int j=0;j<ny-1;j++)
        {
            int b=i*ny+j;
            int[] corners=[b,b+ny,b+ny+1,b+1];
            int[] ids=corners.SelectMany(t=>Enumerable.Range(5*t,5)).ToArray();
            var coords=new double[4,2];
            for(int t=0;t<4;t++)(coords[t,0],coords[t,1])=xy[corners[t]];
            var panel=ShellPanel(coords,e,h);
            Assemble(k,ids,panel.k);blocks.Add((-1,ids,panel.result));
            if(j==0)continue;
            var beam=ShellWeb(coords,e,a["web"],depth-h,depth/2);
            Assemble(k,ids[..10],beam.k);blocks.Add((i/m,ids[..10],beam.result));
        }
        var locked=Enumerable.Range(0,ny).Select(t=>5*t).ToHashSet();locked.Add(1);
        int[][] lines=Enumerable.Range(0,loc.Length).Select(i=>Enumerable.Range(1,n).Select(j=>5*(i*m*ny+j)+2).ToArray()).ToArray();
        foreach(var line in lines)locked.UnionWith(line);
        int[] free=Enumerable.Range(0,size).Where(t=>!locked.Contains(t)).ToArray();
        int cols=1+3*(nx+1);
        var rhs=Enumerable.Range(0,cols).Select(_=>new double[size]).ToArray();
        double left=p["edge"]+p["track"]/2,right=w-left-3*(a["lanes"]-1);
        void Load(int i,double y,int col,double weight)
        {
            int j=0;
            while(j<ny-2 && cuts[j+1]<y)j++;
            double u=(y-cuts[j])/(cuts[j+1]-cuts[j]);
            int id=(i*ny+j)*5+2;
            rhs[col][id]+=weight*(1-u);rhs[col][id+5]+=weight*u;
        }
        for(int i=0;i<nx;i++)
        {
            double l=(stations[Min(nx-1,i+1)]-stations[Max(0,i-1)])/2;
            for(int j=0;j<n;j++)Load(i,cuts[j+1],0,dead*l/n);
            for(int band=0;band<3;band++)for(int j=0;j<a["lanes"];j++)
            {
                double y=left+band*(right-left)/2+3*j-w/2;
                int col=1+band*(nx+1);
                Load(i,y,col,l*a["lane"]);
                Load(i,y-p["track"]/2,col+i+1,.5);Load(i,y+p["track"]/2,col+i+1,.5);
            }
        }
        Factor(k,free);
        var u=rhs.Select(f=>Displacements(k,free,f)).ToArray();
        var moves=WheelPatterns(a,stations);
        ShellBounds Extrema(double[] v)
        {
            double pos=0,neg=0,hi=0,lo=0,upper=0,lower=0;
            for(int col=1;col<cols;col+=nx+1)foreach(var move in moves)
            {
                double effect=0;
                for(int i=0;i<nx;i++)effect+=move[i]*v[col+1+i];
                upper=Max(upper,effect);lower=Min(lower,effect);
                double live=effect+v[col],fact=a["deadFactor"]*v[0]+a["liveFactor"]*live;
                hi=Max(hi,live);lo=Min(lo,live);pos=Max(pos,fact);neg=Max(neg,-fact);
            }
            return new(pos,neg,upper-lower,hi,lo);
        }
        var bearings=new ShellReaction[loc.Length];
        var residual=rhs.Select(f=>-Enumerable.Range(0,nx*ny).Sum(i=>f[5*i+2])).ToArray();
        for(int i=0;i<lines.Length;i++)
        {
            var v=new double[cols];
            for(int c=0;c<cols;c++)
            {
                foreach(int id in lines[i])
                {
                    v[c]+=rhs[c][id];
                    foreach(int t in free)v[c]-=k[id,t]*u[c][t];
                }
                residual[c]+=v[c];
            }
            var env=Extrema(v);bearings[i]=new(v[0],env.hi,v[0]+env.lo);
        }
        var girders=Enumerable.Repeat(new WebResponse(0,0,0,0,0,0,0),spans).ToArray();
        double plate=0,twist=0,membrane=0,swing=0,torsion=0;
        foreach(var (span,ids,result) in blocks)
        for(int r=0;r<result.GetLength(0);r++)
        {
            var v=new double[cols];
            for(int c=0;c<cols;c++)for(int j=0;j<ids.Length;j++)v[c]+=result[r,j]*u[c][ids[j]];
            var z=Extrema(v);
            if(span<0)
            {
                if(r<2){plate=Max(plate,z.Peak);swing=Max(swing,z.range);}
                else if(r==2){twist=Max(twist,z.Peak);torsion=Max(torsion,z.range);}
                else membrane=Max(membrane,z.Peak);
                continue;
            }
            var g=girders[span];
            girders[span]=r switch
            {
                2=>g with {shear=Max(g.shear,z.Peak)},
                3=>g with {torque=Max(g.torque,z.Peak)},
                4=>g with {axial=Max(g.axial,z.Peak),axialSwing=Max(g.axialSwing,z.range)},
                _=>g with {positive=Max(g.positive,z.pos),negative=Max(g.negative,z.neg),swing=Max(g.swing,z.range)}
            };
        }
        return new(nx*ny,(nx-1)*(ny-1),3*moves.Count,residual.Max(x=>Abs(x)),plate+twist,membrane,swing+torsion,girders,bearings);
    }

    private static void CheckFatigue(Inputs s,Inputs a,double depth,ShellResult report,BeamResult[] beams,BarSet slab)
    {
        double years=0;
        for(int i=0;i<s["years"];i++)years+=Pow(1+s["growth"],i);
        report.traffic=365*s["trucks"]*years;
        FatigueResult Damage(double moment,double axial,double h,BarSet steel)
        {
            if(steel.count==0)return new(1e6,1e6);
            double stress=(moment*1e6/(.8*h*1000)+axial*500)/steel.area;
            return new(stress,Min(1e6,report.traffic/s["cycles"]*Pow(stress/s["stress"],s["slope"])));
        }
        report.deck=Damage(report.plateSwing,0,a["slab"],slab);
        report.fatigue=report.girders.Select((g,i)=>Damage(g.swing,g.axialSwing,depth-a["slab"],beams[i].steel)).ToArray();
        report.damage=Max(report.deck.damage,report.fatigue.Max(t=>t.damage));
        report.ok=(report.contact==null || report.contact is {converged:true,compression:true}) && report.damage<=1 && report.balance<=1e-5 && report.bearings.All(x=>x.minimum>=-1e-5);
    }
}

