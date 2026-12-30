using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    internal sealed record JointBalance(int masters,double equilibrium,double[][] joints)
    {
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public CutReview? cuts {get;init;}
    }
    internal sealed record LocalReview(int[][] cells,int[][] splits,JointBalance[] history,JointBalance final)
    {
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public TargetReview? target {get;init;}
    }
    private const int UnitCell=64;
    private const int LocalLimit=1800;
    private readonly record struct Tile(int X,int Y,int D)
    {
        public (int x,int y)[] Points(int order)
        {
            if(order==1)return Corners();
            var nodes=new (int,int)[9];
            for(int i=0;i<9;i++)nodes[i]=(2*X+D*(i/3),2*Y+D*(i%3));
            return nodes;
        }
        public (int x,int y)[] Corners()=>[(X,Y),(X+D,Y),(X+D,Y+D),(X,Y+D)];
    }

    private static double AtCell(double[] axis,int i,int order=1)
    {
        int scale=UnitCell*order,k=i/scale,r=i%scale;
        return r==0?axis[k]:axis[k]+(axis[k+1]-axis[k])*r/scale;
    }

    private static Tile[] Subdivide(Tile[] cells,double[] field,int share,int m,double[] xs,double[] ys,double[] tracks)
    {
        double peak=Max(1e-9,field.Max());
        long Score(Tile v,int index)
        {
            var (i,j,d)=v;
            bool pad=i%(m*UnitCell)==0 || (i+d)%(m*UnitCell)==0;
            double y=AtCell(ys,j),z=AtCell(ys,j+d);
            double area=(AtCell(xs,i+d)-AtCell(xs,i))*(z-y);
            double value=area*(.12+field[index]/peak+(pad?.5:0)+(tracks.Any(t=>y<=t && t<=z)?.18:0));
            return (long)(value*1e6+.5);
        }
        var chosen=cells.Select((v,i)=>(v,score:Score(v,i))).OrderByDescending(t=>t.score)
            .ThenBy(t=>t.v.X).ThenBy(t=>t.v.Y).Take((cells.Length*share+99)/100).Select(t=>t.v).ToHashSet();
        return SplitCells(cells,chosen);
    }

    private static Tile[] SplitCells(Tile[] cells,HashSet<Tile> chosen)
    {
        var result=new List<Tile>();
        foreach(var v in cells)
        {
            if(!chosen.Contains(v)){result.Add(v);continue;}
            var (i,j,d)=v;
            int h=d/2;
            result.AddRange([new(i,j,h),new(i,j+h,h),new(i+h,j,h),new(i+h,j+h,h)]);
        }
        return result.ToArray();
    }

    // Sparse symmetric skyline. Store only the lower profile and reuse its
    // Cholesky factor for all vehicle cases and released bearing springs.
    private sealed class ProfileMatrix(int size,HashSet<int> fixedDofs)
    {
        private readonly double[][] rows=Enumerable.Range(0,size).Select(_=>new double[1]).ToArray();
        private bool ready;
        public void Add(int i,int j,double value)
        {
            if(j>i || fixedDofs.Contains(i) || fixedDofs.Contains(j) || value==0)return;
            if(rows[i].Length<=i-j)Array.Resize(ref rows[i],i-j+1);
            rows[i][i-j]+=value;
        }

        private void Factor()
        {
            foreach(int i in fixedDofs)rows[i][0]=1;
            for(int i=0;i<size;i++)
            {
                var a=rows[i];
                for(int d=a.Length-1;d>=0;d--)
                {
                    var b=rows[i-d];
                    double v=a[d];
                    int stop=Min(a.Length-d,b.Length);
                    for(int t=1;t<stop;t++)v-=a[t+d]*b[t];
                    if(d==0)Check(v>0 && double.IsFinite(v));
                    a[d]=d==0?Sqrt(v):v/b[0];
                }
            }
            ready=true;
        }
        public void Solve(double[][] u)
        {
            if(!ready)Factor();
            foreach(int i in fixedDofs)Array.Clear(u[i]);
            for(int i=0;i<size;i++)
            {
                var a=rows[i];
                for(int d=1;d<a.Length;d++)if(a[d]!=0)AddScaled(u[i],u[i-d],-a[d]);
                for(int t=0;t<u[i].Length;t++)u[i][t]/=a[0];
            }
            for(int i=size-1;i>=0;i--)
            {
                var a=rows[i];
                for(int t=0;t<u[i].Length;t++)u[i][t]/=a[0];
                for(int d=1;d<a.Length;d++)if(a[d]!=0)AddScaled(u[i-d],u[i],-a[d]);
            }
        }
    }

    private sealed partial class LocalMesh
    {
        private sealed record Box(double[] X,double[] Y,int[] Nodes,double[,] T);
        private readonly List<Box> boxes=new();
        private readonly List<(int g,double x,double z,int i,int j)> segments=new();
        private readonly List<(int span,int g,ResponseMatrix beam,double length,int i,int j,double start,double end,double dx,double dy)> joints=new();
        private readonly Dictionary<int,int> degree=new();
        private readonly Dictionary<int,Dictionary<int,double>> moments=new();
        private readonly (double x,double y)[] xy;
        private readonly List<(int[] ids,double[,] stiffness)>? elements;
        public int Count {get;}
        public int Size=>5*xy.Length;
        public ProfileMatrix Matrix {get;}
        public LocalMesh(Tile[] cells,double[] xs,double[] ys,Inputs s,double[]? transverse=null)
        {
            spec=s;offsets=ys;
            // Only the physical centrelines have webs, loads and bearing pads.
            if(transverse!=null)ys=transverse;
            order=(int)s.GetValueOrDefault("order",1);
            var nodes=cells.SelectMany(t=>t.Points(order)).ToHashSet();
            Count=nodes.Count;
            if((s.ContainsKey("wheel")&&transverse!=null)||s.ContainsKey("submodel")&&(Count>LocalLimit||cells.Any(t=>t.D<=4)))elements=[];
            var slaves=new Dictionary<(int,int),List<((int,int) node,double w)>>();
            foreach(var cell in cells)
            {
                int i=cell.X*order,j=cell.Y*order,d=cell.D;
                for(int r=1;r<d*order;r++)
                {
                    if(r==d)continue;
                    double q=(double)r/(d*order);
                    double[] coeff=order==2?Basis9(q):[1-q,q];
                    foreach(int a in new[]{0,d*order})
                    {
                        if(nodes.Contains((i+r,j+a)))slaves[(i+r,j+a)]=coeff.Select((v,k)=>((i+k*d,j+a),v)).ToList();
                        if(nodes.Contains((i+a,j+r)))slaves[(i+a,j+r)]=coeff.Select((v,k)=>((i+a,j+k*d),v)).ToList();
                    }
                }
            }
            var free=nodes.Where(p=>!slaves.ContainsKey(p)).Order().ToArray();
            xy=free.Select(p=>ShellPoint(s,AtCell(xs,p.x,order),AtCell(ys,p.y,order))).ToArray();
            var locks=Enumerable.Range(0,free.Length).Where(i=>free[i].x==0).Select(i=>5*i).ToArray();
            // Remove only in-plane rigid motion during the matched end study.
            if(s.ContainsKey("_end"))locks=[locks[0],locks[^1]];
            Matrix=new(Size,locks.Append(1).ToHashSet());
            var weights=Enumerable.Range(0,free.Length).ToDictionary(i=>free[i],i=>new Dictionary<int,double>{{i,1}});
            Dictionary<int,double> Expand((int,int) p)
            {
                if(weights.TryGetValue(p,out var known))return known;
                var result=new Dictionary<int,double>();
                foreach(var (parent,w) in slaves[p])
                foreach(var (k,v) in Expand(parent))result[k]=result.GetValueOrDefault(k)+w*v;
                return weights[p]=result;
            }
            foreach(var c in cells)
            {
                var (i,j,d)=c;
                var coeff=c.Points(order).Select(Expand).ToArray();
                int[] ids=coeff.SelectMany(v=>v.Keys).Distinct().Order().ToArray();
                var t=new double[coeff.Length,ids.Length];
                for(int r=0;r<coeff.Length;r++)for(int z=0;z<ids.Length;z++)t[r,z]=coeff[r].GetValueOrDefault(ids[z]);
                boxes.Add(new([AtCell(xs,i),AtCell(xs,i+d)],[AtCell(ys,j),AtCell(ys,j+d)],ids,t));
            }
            for(int g=1;g<offsets.Length-1;g++)
            {
                int at=Array.IndexOf(ys,offsets[g]);
                Check(at>0);
                int prior=-1;
                for(int j=0;j<free.Length;j++)if(free[j].y==at*UnitCell*order)
                {
                    if(prior>=0)
                    {
                        segments.Add((g,AtCell(xs,free[prior].x,order),AtCell(xs,free[j].x,order),prior,j));
                        foreach(int i in new[]{prior,j})
                        {
                            degree[i]=degree.GetValueOrDefault(i)+1;
                        }
                    }
                    prior=j;
                }
            }
        }

        // Short web segments amplify round-off (EI/L³). Form the residual
        // from element forces in a translating frame, retaining absolute spring
        // displacements. Solve the correction with the same skyline factors.
        public void SolveLoads(double[][] loads,List<Spring> springs)
        {
            if(elements==null){Matrix.Solve(loads);return;}
            int cols=loads[0].Length;
            int batch=Min(512, Max(64,6000000/Size));
            for(int offset=0;offset<cols;offset+=batch)
            {
                int n=Min(batch,cols-offset);
                var u=loads.Select(v=>v[offset..(offset+n)]).ToArray();
                var residual=loads.Select(v=>v[offset..(offset+n)]).ToArray();
                Matrix.Solve(u);
                var force=new double[n];
                var local=Enumerable.Range(0,elements.Max(v=>v.ids.Length)).Select(_=>new double[n]).ToArray();
                foreach(var (ids,k) in elements)
                {
                    for(int i=0;i<ids.Length;i++)
                    {
                        Array.Copy(u[ids[i]],local[i],n);
                        if(i%5==2)AddScaled(local[i],u[ids[2]],-1);
                    }
                    for(int i=0;i<ids.Length;i++)
                    {
                        if(i==2)continue;
                        Array.Clear(force);
                        for(int j=0;j<ids.Length;j++)AddScaled(force,local[j],k[i,j]);
                        AddScaled(residual[ids[i]],force,-1);
                        if(i%5==2)AddScaled(residual[ids[2]],force,1);
                    }
                }
                foreach(var spring in springs)
                {
                    Array.Clear(force);
                    for(int j=0;j<spring.Id.Length;j++)AddScaled(force,u[spring.Id[j]],spring.N[j]);
                    for(int j=0;j<spring.Id.Length;j++)AddScaled(residual[spring.Id[j]],force,-spring.K*spring.N[j]);
                }
                Matrix.Solve(residual);
                for(int i=0;i<u.Length;i++)
                {
                    AddScaled(u[i],residual[i],1);
                    Array.Copy(u[i],0,loads[i],offset,n);
                }
            }
        }

        private void Add(int[] ids,double[,] k)
        {
            elements?.Add((ids,k));
            for(int i=0;i<ids.Length;i++)
            for(int j=0;j<ids.Length;j++)
            {
                Matrix.Add(ids[i],ids[j],k[i,j]);
                if(moments.TryGetValue(ids[i],out var row))
                    row[ids[j]]=row.GetValueOrDefault(ids[j])+k[i,j];
            }
        }

        public void Build(double e,double h,double width,double depth,double[] loc,List<ResponseMatrix> blocks)
        {
            webWidth=width;
            Prepare(width,loc);
            // Panel corners and web end sections both use the same work-conjugate mapping.
            double[,] Coordinates(int[] nodes,double[,] t)
            {
                var coords=new double[t.GetLength(0),2];
                for(int r=0;r<coords.GetLength(0);r++)for(int i=0;i<nodes.Length;i++)
                {
                    coords[r,0]+=t[r,i]*xy[nodes[i]].x;coords[r,1]+=t[r,i]*xy[nodes[i]].y;
                }
                return coords;
            }
            ResponseMatrix Assemble(int[] nodes,double[,] t,(double[,] k,double[,] response) block,int span)
            {
                int[] ids=nodes.SelectMany(i=>Enumerable.Range(5*i,5)).ToArray();
                double[,] Project(double[,] src)
                {
                    var v=new double[src.GetLength(0),ids.Length];
                    for(int r=0;r<v.GetLength(0);r++)for(int j=0;j<ids.Length;j++)
                    for(int a=0;a<t.GetLength(0);a++)v[r,j]+=src[r,a*5+j%5]*t[a,j/5];
                    return v;
                }
                var kt=Project(block.k);
                var local=new double[ids.Length,ids.Length];
                for(int i=0;i<ids.Length;i++)for(int j=0;j<ids.Length;j++)
                for(int a=0;a<t.GetLength(0);a++)local[i,j]+=t[a,i/5]*kt[5*a+i%5,j];
                Add(ids,local);
                var result=new ResponseMatrix(ids,Project(block.response),span);
                blocks.Add(result);
                return result;
            }
            for(int id=0;id<boxes.Count;id++)
            {
                var (_,_,nodes,t)=boxes[id];
                var coords=Coordinates(nodes,t);
                Assemble(nodes,t,order==2?ShellPanel9(coords,e,h,regions[id]):ShellPanel(coords,e,h),-1);
            }
            foreach(var (g,x,z,i,j) in segments)
            {
                var nodes=trace[i].Keys.Union(trace[j].Keys).Order().ToArray();
                var t=new double[2,nodes.Length];
                for(int a=0;a<nodes.Length;a++)
                {
                    t[0,a]=trace[i].GetValueOrDefault(nodes[a]);
                    t[1,a]=trace[j].GetValueOrDefault(nodes[a]);
                }
                var coords=Coordinates(nodes,t);
                int span=Array.FindLastIndex(loc,y=>y<=x);
                var block=Assemble(nodes,t,ShellWeb(coords,e,width,depth-h,depth/2),span);
                double dx=coords[1,0]-coords[0,0],dy=coords[1,1]-coords[0,1];
                joints.Add((span,g,block,Sqrt(dx*dx+dy*dy),i,j,x,z,dx,dy));
            }
        }

        public void Gravity(double[][] f,double weight)
        {
            foreach(var (_,x,z,i,j) in segments)
            {
                foreach(var (id,w) in trace[i])f[5*id+2][0]+=w*weight*(z-x)/2;
                foreach(var (id,w) in trace[j])f[5*id+2][0]+=w*weight*(z-x)/2;
            }
        }

        public void Lane(double[][] f,double y,int col,double load)
        {
            foreach(var (xs,ys,nodes,t) in boxes)if(ys[0]<=y && y<ys[1])
            {
                double u=(y-ys[0])/(ys[1]-ys[0]);
                if(order==2)
                {
                    var values=Nodal(Average9(0,1),Basis9(u),t);
                    for(int i=0;i<nodes.Length;i++)f[5*nodes[i]+2][col]+=values[i]*load*(xs[1]-xs[0]);
                    continue;
                }
                for(int i=0;i<nodes.Length;i++)
                    f[5*nodes[i]+2][col]+=((1-u)*(t[0,i]+t[1,i])+u*(t[2,i]+t[3,i]))*load*(xs[1]-xs[0])/2;
            }
        }

        public Dictionary<int,double> Wheel(double at,double y,Inputs s,double k)
        {
            var result=new Dictionary<int,double>();
            double width=s["wheelW"]/2,reach=s["wheelL"]/2+Abs(k)*width,center=at-k*y;
            int[] corners=[0,3,1,2];
            foreach(var (xs,ys,nodes,t) in boxes)
            {
                if(xs[1]<=center-reach || xs[0]>=center+reach || ys[1]<=y-width || ys[0]>=y+width)continue;
                if(order==2){Tire9(result,xs,ys,nodes,t,at,y,s,k);continue;}
                foreach(var (id,v) in Footprint(xs,ys,at,y,s,k))
                for(int i=0;i<nodes.Length;i++)
                {
                    double q=t[corners[id/5],i];
                    int key=5*nodes[i]+2;
                    if(q!=0)result[key]=result.GetValueOrDefault(key)+v*q;
                }
            }
            return result;
        }

        private double webWidth;
        // A rigid transverse seat follows the mean and first moment of w over
        // the web. The same projection transposed returns force and torque.
        private void FacePad(double x,double y,double l,double w,double bed,int index,Dictionary<int,double> weights,List<Spring> springs)
        {
            double width=webWidth;
            var parts=boxes.Where(b=>b.X[0]<x+l/2 && b.X[1]>x-l/2 && b.Y[0]<y+width/2 && b.Y[1]>y-width/2).ToArray();
            var knots=parts.SelectMany(b=>b.X).Where(a=>a>x-l/2 && a<x+l/2)
                .Append(x-l/2).Append(x+l/2).Distinct().Order().ToArray();
            for(int q=1;q<knots.Length;q++)
            foreach(var (station,dx) in Rule9(knots[q-1],knots[q]))
            {
                var rows=new SortedDictionary<int,(double mean,double slope)>();
                foreach(var (xx,yy,nodes,t) in parts)
                {
                    if(station<xx[0] || station>=xx[1])continue;
                    foreach(var (z,dz) in Rule9(Max(yy[0],y-width/2),Min(yy[1],y+width/2)))
                    {
                        var shape=Nodal(Basis9((station-xx[0])/(xx[1]-xx[0])),Basis9((z-yy[0])/(yy[1]-yy[0])),t);
                        for(int k=0;k<nodes.Length;k++)
                        {
                            if(shape[k]==0)continue;
                            int id=nodes[k]*5+2;
                            var (m,r)=rows.GetValueOrDefault(id);
                            rows[id]=(m+shape[k]*dz/width,r+shape[k]*dz*12*(z-y)/Pow(width,3));
                        }
                    }
                }
                Check(Abs(rows.Values.Sum(v=>v.mean)-1)<1e-8 && Abs(rows.Values.Sum(v=>v.slope))<1e-8);
                var ids=rows.Keys.ToArray();
                foreach(var (dy,weight) in Rule9(-w/2,w/2))
                {
                    var n=rows.Values.Select(r=>r.mean+dy*r.slope).ToArray();
                    double factor=bed*dx*weight;
                    for(int i=0;i<ids.Length;i++)
                    {
                        weights[ids[i]]=weights.GetValueOrDefault(ids[i])+factor*n[i];
                        for(int j=0;j<=i;j++)Matrix.Add(ids[i],ids[j],factor*n[i]*n[j]);
                    }
                    springs.Add(new(ids,n,factor,index));
                }
            }
        }

        public void Pad(double x,double y,double l,double w,double bed,int index,Dictionary<int,double> weights,List<Spring> springs)
        {
            if(spec.ContainsKey("transfer")){FacePad(x,y,l,w,bed,index,weights,springs);return;}
            foreach(var (xs,ys,nodes,t) in boxes)
            {
                if(xs[1]<=x-l/2 || xs[0]>=x+l/2 || ys[1]<=y-w/2 || ys[0]>=y+w/2)continue;
                IEnumerable<(double t,double w)> Rule(double[] axis,double center,double size)
                {
                    if(order==1)return Gauss(axis,center-size/2,center+size/2).Select(q=>(q.t,q.weight));
                    return Rule9(Max(axis[0],center-size/2),Min(axis[1],center+size/2))
                        .Select(q=>((q.t-axis[0])/(axis[1]-axis[0]),q.w));
                }
                foreach(var (a,dx) in Rule(xs,x,l))
                foreach(var (b,dy) in Rule(ys,y,w))
                {
                    var ids=nodes.Select(i=>5*i+2).ToArray();
                    var n=order==2?Nodal(Basis9(a),Basis9(b),t):new double[ids.Length];
                    double factor=bed*dx*dy;
                    for(int i=0;i<ids.Length;i++)
                    {
                        if(order==1)n[i]=(1-a)*(1-b)*t[0,i]+a*(1-b)*t[1,i]+a*b*t[2,i]+(1-a)*b*t[3,i];
                        weights[ids[i]]=weights.GetValueOrDefault(ids[i])+factor*n[i];
                    }
                    for(int i=0;i<ids.Length;i++)for(int j=0;j<=i;j++)Matrix.Add(ids[i],ids[j],factor*n[i]*n[j]);
                    springs.Add(new(ids,n,factor,index));
                }
            }
        }


        // Rotational test functions give slab + eccentric web balance on each
        // shared node. Project onto the web, then impose M0 - M1 = V L.
        public JointBalance Recover(double[][] u,Func<double[],ShellBounds> bounds,double width,double h)
        {
            double error=0;
            // Project each nodal residual immediately. A full copy at every
            // face node would consume hundreds of MB for a truck sweep.
            int n=u[0].Length;
            var projected=new Dictionary<int,double[]>();
            var targets=moments.Keys.ToDictionary(k=>k,_=>new List<(double[] row,double weight)>());
            foreach(var (node,weights) in trace)
            for(int d=3;d<=4;d++)
            {
                var row=projected[5*node+d]=new double[n];
                foreach(var (id,w) in weights)targets[5*id+d].Add((row,w));
            }
            var values=new double[n];
            foreach(var (id,row) in moments)
            {
                Array.Clear(values);
                foreach(var (j,v) in row)AddScaled(values,u[j],v);
                foreach(double v in values)error=Max(error,Abs(v));
                foreach(var (output,w) in targets[id])AddScaled(output,values,w);
            }
            var result=new SortedDictionary<(int,int),double[]>();
            var stress=new double[n];
            double[][] r=Enumerable.Range(0,5).Select(_=>new double[n]).ToArray();
            foreach(var (span,g,beam,l,i,j,start,end,dx,dy) in joints)
            {
                double x=dx/l,y=dy/l;
                if(!result.TryGetValue((span,g),out var pair))pair=result[(span,g)]=new double[2];
                for(int a=0;a<5;a++)
                {
                    Array.Clear(r[a]);
                    for(int b=0;b<beam.ids.Length;b++)AddScaled(r[a],u[beam.ids[b]],beam.result[a,b]);
                }
                for(int q=0;q<n;q++)
                {
                    error=Max(error,Abs(r[0][q]-r[1][q]-r[2][q]*l));
                    double Gap(int v)=>(x*projected[5*v+3][q]+y*projected[5*v+4][q])/degree[v];
                    r[0][q]=(r[0][q]-Gap(i)+r[1][q]+Gap(j))/2;
                }
                RecordWeb(span,g,start,end,l,r);
                if(gauss!=null)
                {
                    var t=bounds(r[3]);var gp=gauss[span];
                    gp[3]=Max(gp[3],t.Peak);gp[5]=Max(gp[5],t.range);
                }
                foreach(int sign in new[]{1,-1})
                {
                    for(int q=0;q<n;q++)
                    {
                        double m=r[0][q]+sign*r[2][q]*l/2;
                        stress[q]=(r[4][q]+6*m/h)/(1000*width*h);
                    }
                    var envelope=bounds(stress);
                    pair[0]=Max(pair[0],envelope.Peak);
                    pair[1]=Max(pair[1],envelope.range);
                }
            }
            return new(xy.Length,error,result.Values.ToArray()){cuts=FinishCuts(bounds,width,h)};
        }
    }
}

