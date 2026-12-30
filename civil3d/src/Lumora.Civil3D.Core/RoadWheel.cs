using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    internal static double[] WheelGrid(double[] ys,double web,Inputs s,Inputs p,int passes)
    {
        var knots=FaceGrid(ys,web,4).ToList();
        double half=s["wheelW"]/2,dual=half+s["dualGap"]/2;
        double side=(ys[^1]-ys[0])/2-p["edge"]-p["track"]/2;
        double[] offsets=s["dualGap"]>0?[-dual,0,dual]:[0];
        var tyres=(from lane in new[]{-side,0,side} from sign in new[]{-1,1} from t in offsets
                   select lane+sign*p["track"]/2+t).ToArray();
        var centers=ys[1..^1];
        for(int k=0;k<passes;k++)
        {
            var candidates=new List<(long score,int j)>();
            for(int j=0;j<knots.Count-1;j++)
            {
                double lo=knots[j],hi=knots[j+1],mid=(lo+hi)/2;
                if(mid>=-1e-9 || centers.Any(y=>Abs(mid-y)<web/2))continue;
                double overlap=tyres.Sum(t=>Max(0,Min(hi,t+half)-Max(lo,t-half)));
                candidates.Add(((long)((hi-lo+4*overlap)*1e9+.5),j));
            }
            var add=new List<double>();
            foreach(var (_,j) in candidates.OrderByDescending(q=>q.score).Take((centers.Length+1)/2))
                add.AddRange([(knots[j]+knots[j+1])/2,(knots[^(j+1)]+knots[^(j+2)])/2]);
            knots.AddRange(add);
            knots.Sort();
        }
        return knots.ToArray();
    }

    internal static double[] WheelAxis(double[] line,bool left,bool right,int count,double length,int passes)
    {
        for(int k=0;k<passes;k++)
        {
            double Split(double[] z)
            {
                int i=Enumerable.Range(0,2*count+k).MaxBy(j=>(long)(1e9*Abs(z[j+1]-z[j])*length/(length+Abs(z[j]-z[0]))+.5));
                return (z[i]+z[i+1])/2;
            }
            var next=line.ToList();
            if(left)next.Add(Split(line));
            if(right)next.Add(Split(line.Reverse().ToArray()));
            line=next.Order().ToArray();
        }
        return line;
    }

    private sealed partial class LocalMesh
    {
        // Check equilibrium before projection, as in Recover. The end sweep
        // only needs these residuals, not a second full set of cut histories.
        public double EndResidual(double[][] u)
        {
            double error=0;
            var v=new double[u[0].Length];
            foreach(var row in moments.Values)
            {
                Array.Clear(v);
                foreach(var (id,k) in row)AddScaled(v,u[id],k);
                foreach(double x in v)error=Max(error,Abs(x));
            }
            foreach(var (_,_,beam,length,_,_,_,_,_,_) in joints)
            {
                Array.Clear(v);
                for(int j=0;j<beam.ids.Length;j++)
                    AddScaled(v,u[beam.ids[j]],beam.result[0,j]-beam.result[1,j]-length*beam.result[2,j]);
                foreach(double x in v)error=Max(error,Abs(x));
            }
            return error;
        }
    }

    private struct PointEnvelope
    {
        private double min,max;
        public double Include(ShellBounds b)
        {
            min=Min(min,b.lo);
            max=Max(max,b.hi);
            return max-min;
        }
    }

    // Fatigue only. Zero distributed live load, unit factors. Keep a signed
    // envelope at every physical station even when the extrema span batches.
    private static EndStep WheelSweep(Inputs s,Inputs a,Inputs p,double w,double depth,double dead,
        double[][] lines,double[] ys,Tile[] cells,double[][]? stations,double[] grid)
    {
        Check(a["lane"]==0 && a["liveFactor"]==1 && a["deadFactor"]==1 && s.ContainsKey("_fatigue"));
        double[] loc=[..lines.Select(t=>t[0]),lines[^1][^1]];
        double[] xs=[..lines.SelectMany(t=>t.SkipLast(1)),loc[^1]];
        int[] webs=Enumerable.Range(1,ys.Length-2).ToArray();
        var mesh=new LocalMesh(cells,xs,ys,s,grid);
        var blocks=new List<ResponseMatrix>();
        mesh.Build(4700000*Sqrt(a["fc"])*a["cracked"],a["slab"],a["web"],depth,loc,blocks);
        var springs=new List<Spring>();
        var pads=ElasticPads(s,xs,ys,loc,webs,new double[0,0],springs,mesh);
        var pressure=pads.Select(b=>new[]{b.X,b.Y,double.PositiveInfinity,double.NegativeInfinity,
            double.PositiveInfinity,double.NegativeInfinity,0d}).ToArray();
        double[][] ranges=[new double[2],new double[2],new double[2]];
        var sample=new PointEnvelope[springs.Count];
        var gp=new PointEnvelope[cells.Length*27];
        double balance=0,residual=0,loss=0,equilibrium=0;
        int cases=0;
        var anchors=stations??lines.Select(line=>Enumerable.Range(0,(int)s["samples"]+1)
            .Select(j=>line[0]+(line[^1]-line[0])*j/s["samples"]).ToArray()).ToArray();
        var all=anchors.SelectMany(line=>line.SkipLast(1)).Append(loc[^1]);
        int batch=Clamp(16000000/(mesh.Size*18),8,64);
        foreach(var positions in all.Chunk(batch))
        {
            var u=DeckForces(s,a,p,w,dead,loc,xs,ys,webs,mesh,null,positions);
            int cols=u[0].Length;
            cases+=cols-4;
            var error=new double[cols];
            for(int i=2;i<u.Length;i+=5)AddScaled(error,u[i],-1);
            mesh.SolveLoads(u,springs);
            double[][]? forces=null;
            if(HasOpening(u,springs,a))
            {
                var lost=new double[pads.Count];
                u=u.Select(row=>Combinations(row,a)).ToArray();
                forces=Release(mesh.Matrix.Solve,u,springs,lost,out _,out double r);
                residual=Max(residual,r);
                loss=Max(loss,lost.Max());
                error=Combinations(error,a);
            }
            ShellBounds Bounds(double[] v)=>forces==null?ContactBounds(v,a):CombinedBounds(v,a);
            var row=new double[u[0].Length];
            for(int i=0;i<pads.Count;i++)
            {
                Array.Clear(row);
                if(forces==null)foreach(var (id,value) in pads[i].Weights)AddScaled(row,u[id],value);
                var v=forces?[i]??row;
                AddScaled(error,v,1);
                var z=Bounds(v);
                var q=pressure[i];
                double area=s["padL"]*s["padW"];
                q[2]=Min(q[2],(v[0]+z.lo)/area);
                q[3]=Max(q[3],(v[0]+z.hi)/area);
            }
            if(forces==null)error=Combinations(error,a);
            balance=Max(balance,error.Max(v=>Abs(v)));
            for(int i=0;i<springs.Count;i++)
            {
                var spring=springs[i];
                Array.Clear(row);
                for(int j=0;j<spring.Id.Length;j++)AddScaled(row,u[spring.Id[j]],spring.N[j]*s["bedK"]);
                if(forces!=null)for(int j=0;j<row.Length;j++)row[j]=Max(row[j],0);
                var q=pressure[spring.Pad];
                var z=Bounds(row);
                q[4]=Min(q[4],row[0]+z.lo);
                q[5]=Max(q[5],row[0]+z.hi);
                q[6]=Max(q[6],sample[i].Include(z));
            }
            int index=0,end=(int)s["_end"]*UnitCell;
            foreach(var (ids,result,span) in blocks)
            {
                if(span>=0)continue;
                int x=cells[index].X;
                for(int j=0;j<27;j++)
                {
                    int r=j/3*6+j%3,component=j%3==2?1:0;
                    Array.Clear(row);
                    for(int m=0;m<ids.Length;m++)AddScaled(row,u[ids[m]],result[r,m]);
                    double range=gp[27*index+j].Include(Bounds(row));
                    ranges[0][component]=Max(ranges[0][component],range);
                    if(x<end)ranges[1][component]=Max(ranges[1][component],range);
                    if(x>=(xs.Length-1)*UnitCell-end)ranges[2][component]=Max(ranges[2][component],range);
                }
                index++;
            }
            equilibrium=Max(equilibrium,mesh.EndResidual(u));
        }
        return new(0,mesh.Count,cases,balance,residual,loss,equilibrium,ranges,0){pressure=pressure};
    }
}
