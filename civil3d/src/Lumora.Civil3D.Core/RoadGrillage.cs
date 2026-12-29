using System.Text.Json;
using static System.Math;
using Inputs = System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;

public sealed partial class RoadProject
{
    internal sealed record SpanEnvelope(double moment,double shear,double torque,double deflection,double twist,
        int positions,int panels,double change);
    internal sealed record ResizeStep(double web,double head,double beam,double cap,double pile,double extra,bool ok)
    {
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double? slab {get;init;}
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double? wall {get;init;}
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double? punch {get;init;}
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double? damage {get;init;}
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double? wallAdd {get;init;}
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double? capAdd {get;init;}
    }
    internal sealed record SpatialResult(SpanEnvelope[] transverse,ModalReport spectrum,bool meshOK,bool massOK,
        bool driftOK,int selected,ResizeStep[] history,double extra);

    private static Inputs SpatialInputs(JsonElement spec, Inputs a, Inputs f)
    {
        var p=new Inputs();
        void Field(string key,double min,double max)
        {
            double v=Value(spec,key);
            Check(v>=min && v<=max);
            p[key]=v;
        }
        Field("panels",4,10);
        Field("tolerance",0.005,0.4);
        Field("track",1,2.6);
        Field("edge",0.1,3);
        Field("eccentric",0,0.2);
        Field("damping",0.01,0.2);
        Field("target",0.7,0.999);
        Field("modes",1,18);
        Field("steps",0,8);
        Field("increment",0.01,0.15);
        Check(p["panels"]%1==0 && p["steps"]%1==0 && p["modes"]%1==0 && p["panels"]*a["girders"]<=60
            && (a["lanes"]-1)*3+p["track"]+2*p["edge"]<=f["width"]);
        return p;
    }

    private static double[,] Bend(double ei,double l)
    {
        double c=ei/(l*l*l);
        double[,] b={{12,6*l,-12,6*l},{6*l,4*l*l,-6*l,2*l*l},{-12,-6*l,12,-6*l},{6*l,2*l*l,-6*l,4*l*l}};
        for(int i=0;i<4;i++)for(int j=0;j<4;j++)b[i,j]*=c;
        return b;
    }
    private static void Assemble(double[,] k,int[] indices,double[,] block)
    {
        for(int i=0;i<indices.Length;i++)for(int j=0;j<indices.Length;j++)k[indices[i],indices[j]]+=block[i,j];
    }
    private static double TwistJ(double b,double h)
    {
        double a=Max(b,h),t=Min(b,h);
        return a*Pow(t,3)*(1d/3-.21*t/a*(1-Pow(t/a,4)/12));
    }
    // Cholesky on the free submatrix. Reuse the factorization for the entire vehicle sweep.
    private static void Factor(double[,] k,int[] free)
    {
        foreach(int i in free)foreach(int j in free)
        {
            if(j>i)break;
            double x=k[i,j];
            foreach(int p in free){if(p>=j)break;x-=k[i,p]*k[j,p];}
            if(i==j)Check(x>0);
            k[i,j]=i==j?Sqrt(x):x/k[j,j];
        }
    }
    private static double[] Displacements(double[,] k,int[] free,double[] f)
    {
        double[] u=new double[f.Length];
        foreach(int i in free)
        {
            double x=f[i];
            foreach(int j in free){if(j>=i)break;x-=k[i,j]*u[j];}
            u[i]=x/k[i,i];
        }
        for(int a=free.Length-1;a>=0;a--)
        {
            int i=free[a];
            double x=u[i];
            for(int b=a+1;b<free.Length;b++){int j=free[b];x-=k[j,i]*u[j];}
            u[i]=x/k[i,i];
        }
        return u;
    }

    internal static SpanEnvelope Grillage(Inputs a,Inputs p,double w,double depth,double dead,double l,int m)
    {
        int n=(int)a["girders"],N=3*n*(m+1);
        double dx=l/m,pitch=w/n,E=4700*Sqrt(a["fc"])*1000*a["cracked"];
        var k=new double[N,N];
        var elements=new List<(int[] d,int[] t,double[,] b,double r)>();
        void Member(int i,int j,double web,double h,double length,int axis)
        {
            int[] d=[i,i+axis,j,j+axis],t=[i+3-axis,j+3-axis];
            var b=Bend(E*web*Pow(h,3)/12,length);
            double r=E/2.4*TwistJ(web,h)/length;
            Assemble(k,d,b);Assemble(k,t,new double[,]{{r,-r},{-r,r}});
            if(axis==1)elements.Add((d,t,b,r));
        }
        for(int s=0;s<=m;s++)for(int g=0;g<n;g++)
        {
            int i=3*(s*n+g);
            if(s<m)Member(i,i+3*n,a["web"],depth-a["slab"],dx,1);
            if(g+1<n)Member(i,i+3,dx*(s==0||s==m?.5:1),a["slab"],pitch,2);
        }
        var free=Enumerable.Range(0,N).Where(i=>i%3==1 || (i>=3*n && i<N-3*n)).ToArray();
        Factor(k,free);
        var gravity=new double[N];
        for(int i=0;i<N;i+=3)gravity[i]=dead*dx/n*(i<3*n||i>=N-3*n?.5:1);
        var permanent=Displacements(k,free,gravity);
        double[] peaks=new double[3],u=new double[N];
        double torque=0,deflection=0,twist=0;
        int positions=0;
        void Solve(double[] loads)
        {
            positions++;
            var live=Displacements(k,free,loads);
            for(int i=0;i<N;i++)
            {
                double v=Abs(permanent[i]+live[i])*1000;
                if(i%3==0)deflection=Max(deflection,v);
                if(i%3==2)twist=Max(twist,v);
                u[i]=a["deadFactor"]*permanent[i]+a["liveFactor"]*live[i];
            }
            foreach(var (d,t,b,r) in elements)
            {
                for(int i=0;i<3;i++)
                {
                    double force=0;
                    for(int j=0;j<4;j++)force+=b[i,j]*u[d[j]];
                    peaks[i]=Max(peaks[i],Abs(force));
                }
                torque=Max(torque,Abs(r*(u[t[0]]-u[t[1]])));
            }
        }
        double lo=p["edge"]+p["track"]/2,hi=w-lo-3*(a["lanes"]-1);
        (double x,double force)[][] vehicles=[
            [(0,a["front"]),(a["firstGap"],a["rear"]),(a["firstGap"]+a["rearGap"],a["rear"])],
            [(0,a["tandem"]),(a["tandemGap"],a["tandem"])]];
        void Load(double[] v,double y,double force)
        {
            double x=y/pitch-.5;
            int j=Clamp((int)x,0,n-1);
            if(x<0 || x>=n-1){v[3*j]+=force;v[3*j+2]+=force*(x-j)*pitch;}
            else{v[3*j]+=force*(1-(x-j));v[3*(j+1)]+=force*(x-j);}
        }
        foreach(double shift in new[]{lo,(lo+hi)/2,hi})
        {
            var wheels=new double[3*n];var lanes=new double[3*n];
            for(int lane=0;lane<a["lanes"];lane++)
            {
                double center=shift+lane*3;
                Load(wheels,center-p["track"]/2,.5);Load(wheels,center+p["track"]/2,.5);
                Load(lanes,center,a["lane"]);
            }
            var uniform=new double[N];
            for(int i=0;i<N;i++)uniform[i]=lanes[i%(3*n)]*dx*(i<3*n||i>=N-3*n?.5:1);
            foreach(var vehicle in vehicles)
            foreach(int sign in new[]{1,-1})
            foreach(var (x,_) in vehicle)
            for(int j=0;j<=m;j++)
            {
                var loads=(double[])uniform.Clone();
                foreach(var (y,force) in vehicle)
                {
                    double pos=j+sign*(y-x)/dx;
                    if(pos<=0 || pos>=m)continue;
                    int i=(int)pos;
                    for(int q=0;q<3*n;q++)
                    {
                        double v=force*(1+a["impact"])*wheels[q];
                        loads[i*3*n+q]+=v*(1-(pos-i));
                        loads[(i+1)*3*n+q]+=v*(pos-i);
                    }
                }
                Solve(loads);
            }
        }
        return new(Max(peaks[1],peaks[2]),peaks[0],torque,deflection,twist,positions,m,0);
    }
    internal static SpanEnvelope Envelope(Inputs a,Inputs p,double w,double h,double dead,double l)
    {
        int m=(int)p["panels"];
        var c=Grillage(a,p,w,h,dead,l,m);
        var b=Grillage(a,p,w,h,dead,l,m*2);
        static double Diff(double x,double y)=>Abs(x-y)/Max(Max(x,y),1e-6);
        double gap=Max(Diff(c.moment,b.moment),Max(Diff(c.torque,b.torque),Diff(c.deflection,b.deflection)));
        return new(Max(c.moment,b.moment),Max(c.shear,b.shear),Max(c.torque,b.torque),Max(c.deflection,b.deflection),
            Max(c.twist,b.twist),b.positions,b.panels,gap);
    }
}

