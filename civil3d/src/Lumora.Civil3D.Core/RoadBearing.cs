using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    // Gravity, gravity + each lane band, service traffic, factored traffic.
    private static double[] Combinations(double[] v,Inputs a)
    {
        int n=(v.Length-4)/3;
        var result=new double[4+6*n];
        result[0]=v[0];
        for(int b=0;b<3;b++)
        {
            result[1+b]=v[0]+v[1+b];
            for(int j=4+n*b;j<4+n*(b+1);j++)
            {
                double load=v[1+b]+v[j];
                result[j]=v[0]+load;
                result[j+3*n]=v[0]*a["deadFactor"]+load*a["liveFactor"];
            }
        }
        return result;
    }

    private static ShellBounds CombinedBounds(double[] v,Inputs a)
    {
        int n=(v.Length-4)/6;
        double gd=v[0]*a["deadFactor"],pos=Max(0,gd),neg=Max(0,-gd),hi=0,lo=0,upper=0,lower=0;
        for(int b=0;b<3;b++)for(int j=4+n*b;j<4+n*(b+1);j++)
        {
            pos=Max(pos,v[j+3*n]);neg=Max(neg,-v[j+3*n]);
            hi=Max(hi,v[j]-v[0]);lo=Min(lo,v[j]-v[0]);
            double swing=v[j]-v[b+1];
            upper=Max(upper,swing);lower=Min(lower,swing);
        }
        return new(pos,neg,upper-lower,hi,lo);
    }

    private static bool HasOpening(double[][] u,List<Spring> springs,Inputs a)
    {
        var row=new double[u[0].Length];
        foreach(var q in springs)
        {
            Array.Clear(row);
            for(int j=0;j<q.Id.Length;j++)AddScaled(row,u[q.Id[j]],q.N[j]);
            if(Combinations(row,a).Any(t=>t< -1e-13))return true;
        }
        return false;
    }

    // Pivot the condensed (I - G C) system. C contains only released Gauss springs.
    private static bool SolveReleased(double[,] system,double[][] rhs)
    {
        for(int i=0;i<rhs.Length;i++)
        {
            int pivot=i;
            for(int j=i+1;j<rhs.Length;j++)if(Abs(system[j,i])>Abs(system[pivot,i]))pivot=j;
            if(Abs(system[pivot,i])<1e-14)return false;
            if(pivot!=i)
            {
                for(int j=i;j<rhs.Length;j++)(system[i,j],system[pivot,j])=(system[pivot,j],system[i,j]);
                (rhs[i],rhs[pivot])=(rhs[pivot],rhs[i]);
            }
            double scale=system[i,i];
            for(int j=i;j<rhs.Length;j++)system[i,j]/=scale;
            for(int c=0;c<rhs[i].Length;c++)rhs[i][c]/=scale;
            for(int j=0;j<rhs.Length;j++)
            {
                if(j==i)continue;
                double weight=system[j,i];
                for(int t=i;t<rhs.Length;t++)system[j,t]-=weight*system[i,t];
                AddScaled(rhs[j],rhs[i],-weight);
            }
        }
        return true;
    }

    private static double[][] Release(Action<double[][]> solve,double[][] u,List<Spring> springs,double[] loss,
                                      out int iterations,out double residual)
    {
        // For K=Kdeck+N'kN solve K u = F + N'k min(Nu,0). Each open set
        // reuses the full-contact factors, including for simultaneous axle positions.
        int columns=u[0].Length;
        static double Gap(double[][] v,Spring q,int col)
        {
            double z=0;
            for(int t=0;t<q.Id.Length;t++)z+=v[q.Id[t]][col]*q.N[t];
            return z;
        }
        int[] Open(double[][] v,int c)=>Enumerable.Range(0,springs.Count).Where(i=>Gap(v,springs[i],c)<-1e-13).ToArray();
        var pending=Enumerable.Range(0,columns).Select(c=>(Col:c,Set:Open(u,c))).Where(x=>x.Set.Length>0).ToList();
        var influence=new Dictionary<int,double[]>();
        iterations=0; residual=0;
        while(pending.Count>0 && iterations<16)
        {
            iterations++;
            int[] missing=pending.SelectMany(x=>x.Set).Distinct().SelectMany(i=>springs[i].Id)
                .Distinct().Where(i=>!influence.ContainsKey(i)).Order().ToArray();
            if(missing.Length>0)
            {
                var unit=u.Select(_=>new double[missing.Length]).ToArray();
                for(int j=0;j<missing.Length;j++)unit[missing[j]][j]=1;
                solve(unit);
                for(int j=0;j<missing.Length;j++)influence[missing[j]]=unit.Select(row=>row[j]).ToArray();
            }
            var next=new List<(int Col,int[] Set)>();
            foreach(var group in pending.GroupBy(x=>string.Join(",",x.Set)))
            {
                int[] set=group.First().Set,cols=group.Select(x=>x.Col).ToArray();
                int[] nodes=set.SelectMany(i=>springs[i].Id).Distinct().Order().ToArray();
                int n=nodes.Length;
                var C=new double[n,n];var system=new double[n,n];
                foreach(int id in set)
                {
                    var q=springs[id];
                    for(int i=0;i<q.Id.Length;i++)for(int j=0;j<q.Id.Length;j++)
                        C[Array.BinarySearch(nodes,q.Id[i]),Array.BinarySearch(nodes,q.Id[j])]+=q.K*q.N[i]*q.N[j];
                }
                for(int i=0;i<n;i++)for(int j=0;j<n;j++)
                {
                    double value=i==j?1:0;
                    for(int z=0;z<n;z++)value-=influence[nodes[z]][nodes[i]]*C[z,j];
                    system[i,j]=value;
                }
                var local=nodes.Select(node=>cols.Select(c=>u[node][c]).ToArray()).ToArray();
                if(!SolveReleased(system,local)){residual=Max(1,residual);continue;}
                var attempt=u.Select(row=>cols.Select(c=>row[c]).ToArray()).ToArray();
                for(int j=0;j<n;j++)
                {
                    var load=new double[cols.Length];
                    for(int z=0;z<n;z++)AddScaled(load,local[z],C[j,z]);
                    for(int t=0;t<u.Length;t++)AddScaled(attempt[t],load,influence[nodes[j]][t]);
                }
                for(int j=0;j<cols.Length;j++)
                {
                    double error=0;
                    for(int i=0;i<springs.Count;i++)
                    {
                        double z=Gap(attempt,springs[i],j);
                        error+=springs[i].K*(Array.BinarySearch(set,i)>=0?Max(z,0):Max(-z,0));
                    }
                    if(error>1e-7 && iterations<16)next.Add((cols[j],Open(attempt,j)));
                    else
                    {
                        residual=Max(residual,error);
                        for(int t=0;t<u.Length;t++)u[t][cols[j]]=attempt[t][j];
                    }
                }
            }
            pending=next;
        }
        var result=loss.Select(_=>new double[columns]).ToArray();
        foreach(var g in springs.GroupBy(q=>q.Pad))
        {
            var open=new double[columns];
            foreach(var q in g)for(int c=0;c<columns;c++)
            {
                double z=Gap(u,q,c);
                result[g.Key][c]+=q.K*Max(z,0);
                if(z< -1e-11)open[c]+=q.K;
            }
            loss[g.Key]=open.Max()/g.Sum(q=>q.K);
        }
        return result;
    }
}
