using System.Text.Json;

namespace Lumora.Civil3D;

// Independent replay of the staggered local-inertia scheme in the DWG frame.
public sealed partial class RoadProject
{
    private sealed record ReachGrid(double[] Z,double[] N,int Rows,int Columns);

    private ReachGrid Survey(JsonElement r,JsonElement data,JsonElement flood,double[] c,double[] dir,
        double step,int m,int n,double[] o,double[] x,double[] y)
    {
        var origin=Vector(flood.GetProperty("origin"));
        var samples=data.GetProperty("samples");
        Check(samples.GetArrayLength()<=16*m*n);
        var raw=new Dictionary<(int,int),double>();
        foreach(var point in samples.EnumerateArray())
        {
            int i=point[0].GetInt32(),j=point[1].GetInt32();
            double z=point[2].GetDouble();
            Check(i>=0 && j>=0 && i<160000 && j<160000 && Math.Abs(z)<1e8 && raw.TryAdd((i,j),z));
            double a=origin[0]+step*(i+.5),b=origin[1]+step*(j+.5);
            TerrainChecks.Add(new(o[0]+x[0]*a+y[0]*b,o[1]+x[1]*a+y[1]*b,o[2]+z));
        }
        var used=new HashSet<(int,int)>();
        var bed=Vector(data.GetProperty("bed"));
        var rough=new double[4*m*n];
        Check(bed.Length==rough.Length);
        double width=Value(r,"width"),bend=r.GetProperty("bend").GetDouble(),incise=Value(r,"depth");
        double core=Value(r,"channelN"),bank=Value(r,"bankN");
        Check(core is >=.01 and <=.2 && bank is >=.01 and <=.3 && width>=2*step &&
            width+2*Math.Abs(bend)<2*n*step && incise<=50);
        for(int i=0;i<2*m;i++)
        for(int j=0;j<2*n;j++)
        {
            double s=(i-m+.5)*step,t=(j-n+.5)*step;
            double a=(c[0]+s*dir[0]-t*dir[1]-origin[0])/step-.5;
            double b=(c[1]+s*dir[1]+t*dir[0]-origin[1])/step-.5;
            int u=(int)Math.Floor(a),v=(int)Math.Floor(b);
            double z=0;
            for(int k=u;k<=u+1;k++)
            for(int l=v;l<=v+1;l++)
            {
                Check(raw.TryGetValue((k,l),out var level));
                used.Add((k,l));
                z+=level*(1-Math.Abs(a-k))*(1-Math.Abs(b-l));
            }
            double d=Math.Abs(t-bend*Math.Sin(Math.PI*s/(m*step)))/(width/2);
            int cell=i*2*n+j;
            Check(Math.Abs(z-incise*Math.Max(0,1-d*d)-bed[cell])<=.0000501);
            rough[cell]=d<1?core:bank;
        }
        Check(used.Count==raw.Count);
        return new(bed,rough,2*m,2*n);
    }

    private static double[] ReplayReach(ReachGrid grid,JsonElement r,JsonElement result,double deck,double dx,double interval,BridgeTrial? coupling=null)
    {
        const double g=9.81;
        var z=grid.Z;var rough=grid.N;
        int cols=grid.Columns,size=z.Length,mid=size/2;
        var h=new double[size];var crest=new double[size];var peak=new double[size];
        var q=new double[size+cols];var p=new double[size+1];var limiter=new double[size];
        var opening=new double[cols];var inflow=new double[cols];var bypass=new double[cols];var gate=new double[cols];
        var bridge=r.GetProperty("bridge").GetBoolean();
        double span=Value(r,"span"),width=Value(r,"width"),clear=1-Value(r,"piers")/span;
        double soffit=deck-Value(r,"beam"),tail=Value(r,"tail");
        for(int j=0;j<cols;j++)
        {
            double t=Math.Abs((j-cols/2+.5)*dx);
            opening[j]=coupling?.Layout.Opening((j-cols/2+.5)*dx,dx) ?? Math.Clamp((span/2-t)/dx+.5,0,1)*clear;
            inflow[j]=Math.Clamp((width/2-t)/dx+.5,0,1);
        }
        Check(!bridge || Enumerable.Range(0,cols).Any(j=>opening[j]>0 && Math.Max(z[mid+j],z[mid+j-cols])<soffit));
        double full=inflow.Sum()*dx;
        double speed=0,stage=double.NegativeInfinity,head=0;
        int count=0;
        static double Face(double flux,double a,double b,double depth,double n,double dt,double dx)
        {
            if(depth<=1e-5)return 0;
            return (flux+9.81*dt/dx*depth*(a-b))/(1+9.81*n*n*dt*Math.Abs(flux)/Math.Pow(depth,7d/3));
        }
        int index=0;
        foreach(var row in result.GetProperty("series").EnumerateArray())
        {
            double remaining=interval,over=0,outflow=0;
            double vin=(coupling==null?row[3].GetDouble():0)+row[4].GetDouble();
            for(int j=0;j<cols;j++)q[j]=vin*inflow[j]/full;
            double front=Math.Pow(Math.Pow(vin*inflow.Max()/full,2)/g,1d/3);
            while(remaining>1e-9)
            {
                Check(++count<=60000);
                double dt=Math.Min(remaining,.42*dx/Math.Sqrt(g*Math.Max(.01,Math.Max(head,front))));
                remaining-=dt;
                for(int i=0;i<size;i++)crest[i]=z[i]+h[i];
                for(int i=0;i<size;i++)
                {
                    double a=crest[i];
                    if(i%cols!=0)
                        p[i]=Face(p[i],crest[i-1],a,Math.Max(a,crest[i-1])-Math.Max(z[i],z[i-1]),(rough[i]+rough[i-1])*.5,dt,dx);
                    if(i<cols)continue;
                    int j=i-mid;
                    double b=crest[i-cols],high=Math.Max(a,b),sill=Math.Max(z[i],z[i-cols]);
                    double n=(rough[i]+rough[i-cols])*.5;
                    if(!bridge || j<0 || j>=cols)
                    {
                        q[i]=Face(q[i],b,a,high-sill,n,dt,dx);
                        continue;
                    }
                    double delta=Math.Max(0,high-Math.Max(sill,Math.Min(a,b)));
                    double area=Math.Max(0,high-sill)*opening[j];
                    double trial=gate[j]+g*dt/dx*area*(b-a);
                    gate[j]=high>soffit?
                        opening[j]*Math.Sign(b-a)*.62*Math.Max(0,soffit-sill)*Math.Sqrt(2*g*delta):
                        area>1e-5?trial/(1+g*n*n*dt*Math.Abs(trial)/Math.Pow(area,7d/3)):0;
                    bypass[j]=Math.Sign(b-a)*1.65*Math.Pow(Math.Min(delta,Math.Max(0,high-deck)),1.5);
                    q[i]=gate[j]+bypass[j];
                }
                for(int j=0;j<cols;j++)q[size+j]=1.65*Math.Pow(Math.Max(h[size-cols+j]-tail,0),1.5);
                for(int i=0;i<size;i++)
                {
                    double draw=Math.Max(q[i+cols],0)-Math.Min(q[i],0)+Math.Max(p[i+1],0)-Math.Min(p[i],0);
                    limiter[i]=Math.Min(1,h[i]*dx/(dt*Math.Max(draw,1e-25)));
                }
                for(int i=0;i<size;i++)
                {
                    if(i%cols!=0)p[i]*=limiter[p[i]>=0?i-1:i];
                    if(i<cols)continue;
                    double scale=limiter[q[i]>=0?i-cols:i];
                    q[i]*=scale;
                    if(bridge && i>=mid && i<mid+cols)
                    {
                        gate[i-mid]*=scale;
                        over+=Math.Abs(bypass[i-mid])*scale*dx*dt;
                    }
                }
                for(int j=0;j<cols;j++)
                {
                    q[size+j]*=limiter[size-cols+j];
                    outflow+=q[size+j]*dx*dt;
                }
                if(coupling?.Abutment is {} abutment)Approach(h,q,mid,cols,dx,coupling.Layout.Span,abutment);
                coupling?.Transport(gate,opening,crest,grid,mid,soffit,dt);
                for(int i=0;i<size;i++)
                    h[i]=Math.Max(0,h[i]+dt/dx*(q[i]-q[i+cols]+p[i]-p[i+1]));
                coupling?.Exchange(h,index,dt);
                head=0;
                for(int i=0;i<size;i++)
                {
                    peak[i]=Math.Max(peak[i],h[i]);
                    head=Math.Max(head,h[i]);
                    if(h[i]>=.05)
                        speed=Math.Max(speed,double.Hypot(q[i]+q[i+cols],p[i]+p[i+1])*.5/h[i]);
                    int j=i-mid+cols;
                    if(j>=0 && j<cols && h[i]>=.001 && (bridge?opening[j]:inflow[j])>0)
                        stage=Math.Max(stage,z[i]+h[i]);
                }
            }
            coupling?.Interval(index++,row,interval,over);
            if(coupling is {Verify:false}) continue;
            Close(outflow,row[5].GetDouble());
            Close(h.Sum()*dx*dx,row[6].GetDouble());
            Close(over,row[7].GetDouble());
        }
        coupling?.Finish(result,stage,soffit,speed,peak.Max(),Enumerable.Range(0,grid.Rows).Any(i=>
            peak[i*cols]>=.01 || peak[(i+1)*cols-1]>=.01));
        if(coupling is {Verify:false}) return peak;
        bool reached=double.IsFinite(stage);
        Check(count==result.GetProperty("steps").GetInt32() && reached==result.GetProperty("reached").GetBoolean());
        Close(reached?stage:z.Skip(mid-cols).Take(cols).Min(),result.GetProperty("stage").GetDouble());
        Close(speed,Value(result,"speed"));
        Close(peak.Max(),Value(result,"maxDepth"));
        Check(peak.Count(d=>d>=.01)==result.GetProperty("wet").GetArrayLength());
        Check(result.GetProperty("edge").GetBoolean()==Enumerable.Range(0,grid.Rows).Any(i=>
            peak[i*cols]>=.01 || peak[(i+1)*cols-1]>=.01));
        return peak;
    }
}
