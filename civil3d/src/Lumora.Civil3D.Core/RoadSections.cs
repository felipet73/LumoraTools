using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    internal sealed record CutReview(double width,double length,double[][] rows)
    {
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double[][]? gauss {get;init;}
    }

    private sealed partial class LocalMesh
    {
        private readonly Inputs spec;
        private readonly double[] offsets;
        private readonly Dictionary<int,Dictionary<int,double>> trace=new();
        private readonly List<(double left,double right,double y)> windows=new();
        private readonly Dictionary<int,List<(int index,double weight)>> panels=new();
        private double[][][] values=[];
        private double[] coverage=[];

        // Integral of condensed Q4 or Q9 interpolation over one physical web width.
        // Select a single side of a shared edge, including at the end station.
        private Dictionary<int,double> Trace(double station,double center,double width,double last)
        {
            var weights=new Dictionary<int,double>();
            foreach(var (x,y,nodes,t) in boxes)
            {
                if(!(x[0]<=station && (station<x[1] || station==last && x[1]==last)))continue;
                double lo=Max(y[0],center-width/2),hi=Min(y[1],center+width/2);
                if(hi<=lo)continue;
                double r=(station-x[0])/(x[1]-x[0]),u=((lo+hi)/2-y[0])/(y[1]-y[0]);
                var projected=order==2?Nodal(Basis9(r),Average9((lo-y[0])/(y[1]-y[0]),(hi-y[0])/(y[1]-y[0])),t):null;
                for(int i=0;i<nodes.Length;i++)
                {
                    double v=projected!=null?projected[i]:(1-r)*(1-u)*t[0,i]+r*(1-u)*t[1,i]+r*u*t[2,i]+(1-r)*u*t[3,i];
                    if(v!=0)weights[nodes[i]]=weights.GetValueOrDefault(nodes[i])+v*(hi-lo)/width;
                }
            }
            Check(Abs(weights.Values.Sum()-1)<1e-8);
            return weights;
        }

        private void Prepare(double width,double[] loc)
        {
            bool active=spec.TryGetValue("cut",out double length);
            void End(int node,double x,double y)
            {
                if(trace.ContainsKey(node))return;
                var weights=trace[node]=active?Trace(x,y,width,loc[^1]):new(){{node,1}};
                foreach(int i in weights.Keys)
                {
                    moments[5*i+3]=new();moments[5*i+4]=new();
                }
            }
            foreach(var (g,x,z,i,j) in segments)
            {
                End(i,x,offsets[g]);End(j,z,offsets[g]);
            }
            if(!active)return;
            if(order==2)
            {
                gauss=loc.Skip(1).Select(_=>new[]{spec["slope"],spec["tol"],0d,0d,0d,0d}).ToArray();
                panelSpans=boxes.Select(b=>Array.FindLastIndex(loc,a=>a<=b.X[0])).ToArray();
                foreach(var box in boxes)regions.Add(new());
            }
            double r=spec["radius"],k=Tan(spec["skew"]*PI/180),slope=r==0?0:(1+k*k)/r;
            for(int span=0;span<loc.Length-1;span++)
            for(int g=1;g<offsets.Length-1;g++)
            {
                double y=offsets[g],u=r==0?0:y/r;
                // Arc length along the offset web, not the centerline station increment.
                double dx=length/Sqrt((1-u)*(1-u)+k*k*u*u);
                Check(dx<loc[span+1]-loc[span]);
                for(int n=0;n<5;n++)
                {
                    double left=loc[span]+(loc[span+1]-loc[span]-dx)*n/4,right=n==4?loc[span+1]:left+dx;
                    int index=windows.Count;
                    windows.Add((left,right,y));
                    double area=(right-left)*width*(1-slope*y),sum=0;
                    for(int i=0;i<boxes.Count;i++)
                    {
                        var (xs,ys,_,_)=boxes[i];
                        double l=Min(right,xs[1])-Max(left,xs[0]);
                        double lo=Max(ys[0],y-width/2),hi=Min(ys[1],y+width/2);
                        if(l<=0 || hi<=lo)continue;
                        double weight=l*(hi-lo)*(1-slope*(lo+hi)/2)/area;
                        if(!panels.TryGetValue(i,out var entries))entries=panels[i]=new();
                        entries.Add((index,weight));
                        if(order==2)
                        {
                            double dx0=xs[1]-xs[0],dy=ys[1]-ys[0];
                            regions[i].Add(new((Max(left,xs[0])-xs[0])/dx0,(Min(right,xs[1])-xs[0])/dx0,
                                (lo-ys[0])/dy,(hi-ys[0])/dy,slope,area,dx0,dy,ys[0]));
                        }
                        sum+=weight;
                    }
                    Check(Abs(sum-1)<1e-8);
                }
            }
        }

        public void StartCuts(int n)
        {
            values=windows.Select(_=>Enumerable.Range(0,10).Select(_=>new double[n]).ToArray()).ToArray();
            coverage=new double[windows.Count];
        }
        public void RecordPanel(int id,int component,double[] response)
        {
            if(!panels.TryGetValue(id,out var entries))return;
            if(order==2)
            {
                if(component>=54)AddScaled(values[entries[(component-54)/6].index][4+component%6],response,1);
                return;
            }
            foreach(var (index,w) in entries)AddScaled(values[index][4+component],response,w);
        }

        private void RecordWeb(int span,int g,double start,double end,double l,double[][] r)
        {
            if(windows.Count==0)return;
            int first=5*(span*(offsets.Length-2)+g-1);
            for(int i=first;i<first+5;i++)
            {
                var (left,right,_)=windows[i];
                double lo=Max(left,start),hi=Min(right,end);
                if(hi<=lo)continue;
                double w=(hi-lo)/(right-left),t=((lo+hi)/2-start)/(end-start);
                coverage[i]+=w;
                var v=values[i];
                AddScaled(v[0],r[0],w);
                AddScaled(v[0],r[2],w*l*(.5-t));
                for(int j=1;j<=3;j++)AddScaled(v[j],r[j+1],w);
            }
        }

        private CutReview? FinishCuts(Func<double[],ShellBounds> bounds,double width,double h)
        {
            if(windows.Count==0)return null;
            var rows=new double[windows.Count][];
            for(int i=0;i<rows.Length;i++)
            {
                Check(Abs(coverage[i]-1)<1e-8);
                var (left,right,y)=windows[i];
                var v=values[i];
                // Combine signed actions case by case before taking extrema and ranges.
                var stress=bounds(v[3].Zip(v[0],(n,m)=>(n+6*m/h)/(1000*width*h)).ToArray());
                var b=v.Select(bounds).ToArray();
                rows[i]=[left,right,y,b[0].pos,b[0].neg,b[1].Peak,b[2].Peak,b[3].Peak,stress.Peak,stress.range,
                    Max(b[4].Peak,b[5].Peak)+b[6].Peak,b.Skip(7).Max(z=>z.Peak),Max(b[4].range,b[5].range)+b[6].range];
                if(order==2)rows[i]=[..rows[i],b[2].range,b[6].Peak,b[6].range];
            }
            return new(width,spec["cut"],rows){gauss=this.gauss};
        }
    }
}

