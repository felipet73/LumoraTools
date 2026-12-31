using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    internal sealed record TargetReview(int span,int @base,List<int[]> hot,List<int[]> picks)
    {
        // Parent level of the first embedded Q9 patch.
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public int? patch {get;set;}
    }
    private const int PatchLimit=3200,PatchSteps=6;

    // The patch replaces its parent panels in the same system. The Q9 edge
    // transformation in LocalMesh transfers all five DOFs and their conjugate loads.
    private static Tile[]? Submodel(Tile[] cells,double[] xs,double[] ys,CutReview cuts,
        HashSet<int> seeds,out int[] active)
    {
        var chosen=new HashSet<Tile>();
        var ids=new List<int>();
        foreach(int index in seeds.Order())
        {
            var row=cuts.rows[index];
            double left=row[0],right=row[1],center=row[2],width=cuts.width;
            bool found=false;
            foreach(var tile in cells)
            {
                var (i,j,d)=tile;
                if(d<2)continue;
                double x=AtCell(xs,i),z=AtCell(xs,i+d),y=AtCell(ys,j),t=AtCell(ys,j+d);
                if(Min(z,right)-Max(x,left)<=1e-10 || Min(t,center+width/2)-Max(y,center-width/2)<=1e-10)continue;
                if(d<UnitCell/8)
                {
                    double u=((x+z)/2-left)/(right-left);
                    double along=index%5==0?u:index%5==4?1-u:Abs(2*u-1);
                    if(Max(along,Abs(y+t-2*center)/width)>=d*8.0/UnitCell-1e-10)continue;
                }
                chosen.Add(tile);
                found=true;
            }
            if(found)ids.Add(index);
        }
        active=ids.ToArray();
        return chosen.Count==0?null:SplitCells(cells,chosen);
    }

    // Maximum relative residual over six homologous fields, normalized independently per span.
    internal static Dictionary<int,double> CutErrors(CutReview before,CutReview after,int span)
    {
        var result=new Dictionary<int,double>();
        int per=after.rows.Length/after.gauss!.Length;
        for(int j=0;j<after.gauss.Length;j++)
        {
            if(span!=0 && span!=j+1)continue;
            int start=j*per;
            foreach(int field in new[]{6,14,9,12,13,15})
            {
                double power=field is 6 or 14 ? 1 : after.gauss[j][0];
                double A(int i)=>Pow(before.rows[i][field],power);
                double B(int i)=>Pow(after.rows[i][field],power);
                double den=1e-6;
                for(int i=start;i<start+per;i++)den=Max(den,Max(A(i),B(i)));
                for(int i=start;i<start+per;i++)
                {
                    double change=Abs(B(i)-A(i))/den;
                    if(change>after.gauss[j][1])result[i]=Max(change,result.GetValueOrDefault(i));
                }
            }
        }
        return result;
    }

    private static Tile[]? TargetPanels(Tile[] cells,double[] xs,double[] ys,CutReview cuts,
        Dictionary<int,double> residual,int budget,HashSet<int> visited,out int[] picks)
    {
        var candidates=new List<(bool seen,long priority,int index,int x,int y,int d)>();
        foreach(var (i,error) in residual)
        {
            var row=cuts.rows[i];
            double w=cuts.width;
            foreach(var (x,j,d) in cells)
            {
                if(d<2)continue;
                double dx=Min(row[1],AtCell(xs,x+d))-Max(row[0],AtCell(xs,x));
                double dy=Min(row[2]+w/2,AtCell(ys,j+d))-Max(row[2]-w/2,AtCell(ys,j));
                if(Min(dx,dy)<=1e-10)continue;
                double score=error*dx*dy/((row[1]-row[0])*w);
                candidates.Add((visited.Contains(i),-(long)(score*1e9+.5),i,x,j,d));
            }
        }
        candidates.Sort();
        var selected=new HashSet<Tile>();
        var chosen=new SortedSet<int>();
        foreach(var candidate in candidates)
        {
            if(selected.Count>=budget)break;
            if(!chosen.Contains(candidate.index)&&selected.Add(new(candidate.x,candidate.y,candidate.d)))
                chosen.Add(candidate.index);
        }
        picks=chosen.ToArray();
        return picks.Length==0?null:SplitCells(cells,selected);
    }

    private sealed partial class LocalMesh
    {
        // Case order in DeckForces is band, vehicle, direction, reference axle, station.
        public int[][] CriticalAnchors(double h,double width,int stations,bool opened,Inputs a)
        {
            return values.Select(v=>{
                var peaks=new List<int>();
                void Locate(double[] row,bool design)
                {
                    int n=(row.Length-4)/(opened?6:3);
                    double high=0,low=0;
                    int upper=-1,lower=-1;
                    for(int i=0;i<3*n;i++)
                    {
                        double lane=row[1+i/n],value=row[4+i];
                        if(design)value=opened?row[4+3*n+i]:a["deadFactor"]*row[0]+a["liveFactor"]*(value+lane);
                        else if(opened)value-=lane;
                        double rank=Floor(value*1e7+.5);
                        if(rank>high){high=rank;upper=i%stations;}
                        if(rank<low){low=rank;lower=i%stations;}
                    }
                    if(upper>=0)peaks.Add(upper);
                    if(lower>=0)peaks.Add(lower);
                }
                Locate(v[2],false);Locate(v[2],true);
                Locate(v[6],false);Locate(v[6],true);
                Locate(v[3].Zip(v[0],(n,m)=>(n+6*m/h)/(1000*width*h)).ToArray(),false);
                Locate(v[4],false);Locate(v[5],false);
                return peaks.ToArray();
            }).ToArray();
        }
    }

    internal static double[][] InsertStations(double[][] lines,int[][] peaks,HashSet<int> hot,int span,bool continuous,int extra)
    {
        int per=peaks.Length/lines.Length,m=lines[0].Length-1;
        var scores=new int[m*lines.Length+(continuous?1:lines.Length)];
        for(int i=0;i<peaks.Length;i++)
        {
            int j=i/per,weight=1+(span==0||span==j+1?3:0)+(hot.Contains(i)?8:0);
            foreach(int k in peaks[i])scores[(continuous?0:j*(m+1))+k]+=weight;
        }
        return lines.Select((line,j)=>{
            int offset=j*(m+(continuous?0:1));
            long Score(int i)=>(long)((line[i+1]-line[i])*(1+scores[offset+i]+scores[offset+i+1])*1e8+.5);
            var mids=Enumerable.Range(0,m).OrderByDescending(Score).ThenBy(i=>i).Take(extra)
                .Select(i=>(line[i]+line[i+1])/2);
            return line.Concat(mids).Order().ToArray();
        }).ToArray();
    }
}
