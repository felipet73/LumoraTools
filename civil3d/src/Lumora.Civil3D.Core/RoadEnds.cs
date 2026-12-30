using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    internal sealed record BeamTerms(double ea,double ei,double gj,double offset);
    internal sealed record EndStep(int divisions,int nodes,int cases,double balance,double residual,double loss,
        double equilibrium,double[][] peaks,double change)
    {
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public double[][]? pressure {get;init;}
    }
    internal sealed record FaceStudy(EndStep[] steps,bool limited,bool stable);
    internal sealed record EndStudy(BeamTerms section,EndStep[] steps,bool limited,bool stable)
    {
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public FaceStudy? transverse {get;init;}
    }

    internal static double[] FaceGrid(double[] ys,double web,int divisions)
    {
        Check(divisions is >=2 and <=8 && web>0 && web<(ys[^1]-ys[0])/(ys.Length-2));
        var grid=new List<double>{ys[0]};
        int edge=(divisions+1)/2;
        for(int i=1;i<ys.Length-1;i++)
        {
            double start=grid[^1],y=ys[i];
            int m=i==1?edge:divisions;
            for(int j=1;j<m;j++)grid.Add(start+(y-web/2-start)*j/m);
            grid.AddRange([y-web/2,y,y+web/2]);
        }
        double last=grid[^1];
        for(int j=1;j<edge;j++)grid.Add(last+(ys[^1]-last)*j/edge);
        return [..grid,ys[^1]];
    }

    // Repeat the actual final truck stations with the transverse grid, steel and end lengths held fixed.
    internal static EndStudy ReviewEnds(Inputs spec,Inputs a,Inputs p,double width,double depth,
        BridgeStructure model,ShellResult report)
    {

        double e=4700000*Sqrt(a["fc"])*a["cracked"],b=a["web"],h=depth-a["slab"];
        var section=new BeamTerms(e*b*h,e*b*Pow(h,3)/12,e/2.4*TwistJ(b,h),depth/2);
        var axis=EndSeries(spec,a,p,width,depth,model,report,false);
        FaceStudy? transverse=spec.ContainsKey("transverse")?
            axis.limited?new([],true,false):EndSeries(spec,a,p,width,depth,model,report,true):null;
        return new(section,axis.steps,axis.limited,axis.stable){transverse=transverse};
    }

    internal static FaceStudy EndSeries(Inputs spec,Inputs a,Inputs p,double width,double depth,
        BridgeStructure model,ShellResult report,bool transverse)
    {
        var contact=report.contact!;
        var final=contact.nonlinear!.steps[^1];
        double[] loc=[..contact.x.Select(x=>x[0]),contact.x[^1][^1]];
        int middle=((int)spec["panels"]+1)/2;
        int spans=spec["continuous"]!=0?loc.Length-1:1;
        var steps=new List<EndStep>();
        int streak=0;
        int count=(int)spec["ends"],last=(int)spec.GetValueOrDefault("faceEnd",4);
        for(int level=transverse?last-2:1;level<=(transverse?last:count);level++)
        {
            int n=transverse?count:level;
            int size=middle*spans+2*n;
            bool wheel=transverse&&spec.ContainsKey("wheel");
            int passes=wheel?level-4:0;
            var grid=wheel?WheelGrid(contact.y,a["web"],spec,p,passes):transverse?FaceGrid(contact.y,a["web"],level):null;
            int ny=grid==null?4*(contact.y.Length-1)+1:2*grid.Length-1;
            if((4*size+1+4*passes)*ny>(transverse?12000:PatchLimit))break;
            var cells=Enumerable.Range(0,transverse?size*2+2*passes:size).SelectMany(i=>Enumerable.Range(0,(grid??contact.y).Length-1)
                .Select(j=>new Tile(i*UnitCell,j*UnitCell,UnitCell))).ToArray();
            if(!transverse)cells=SplitCells(cells,cells.ToHashSet());
            var pressure=new List<double[]>();
            int nodes=0,cases=0;
            double balance=0,residual=0,loss=0,equilibrium=0;
            var peaks=new List<double[]>();
            for(int start=0;start<loc.Length-1;start+=spans)
            {
                double[][] lines=new double[spans][];
                for(int i=0;i<spans;i++)
                {
                    double x=loc[start+i],z=loc[start+i+1],zone=Min(2*spec["padL"],(z-x)/4);
                    double l=i==0?x+zone:x,r=i==spans-1?z-zone:z;
                    var line=new List<double>();
                    if(i==0)for(int j=0;j<n;j++)line.Add(x+(l-x)*j/n);
                    for(int j=0;j<middle;j++)line.Add(l+(r-l)*j/middle);
                    if(i==spans-1)for(int j=0;j<n;j++)line.Add(r+(z-r)*j/n);
                    lines[i]=[..line,z];
                }
                if(transverse)lines=lines.Select(line=>line.Zip(line.Skip(1),(x,y)=>new[]{x,(x+y)/2})
                    .SelectMany(v=>v).Append(line[^1]).ToArray()).ToArray();
                if(wheel)for(int i=0;i<spans;i++)
                    lines[i]=WheelAxis(lines[i],i==0,i==spans-1,n,spec["wheelL"],passes);
                var state=new Inputs(spec){["_end"]=transverse?2*n+passes:n,["samples"]=final.samples};
                var stations=final.stations?.Skip(start).Take(spans).ToArray();
                double[][] ranges;
                if(wheel)
                {
                    var audit=WheelSweep(state,a,p,width,depth,model.dead,lines,contact.y,cells,stations,grid!);
                    pressure.AddRange(audit.pressure!);
                    nodes+=audit.nodes;
                    cases+=audit.cases;
                    balance=Max(balance,audit.balance);
                    residual=Max(residual,audit.residual);
                    loss=Max(loss,audit.loss);
                    equilibrium=Max(equilibrium,audit.equilibrium);
                    ranges=audit.peaks;
                }
                else
                {
                    var pass=ContactAnalysis(state,a,p,width,depth,model.dead,lines,contact.y,cells,stations,grid);
                    if(transverse)pressure.AddRange(pass.Pads.Select(row=>row[1..]));
                    nodes+=pass.Report.nodes;
                    cases+=pass.Report.cases;
                    balance=Max(balance,pass.Report.balance);
                    residual=Max(residual,pass.Residual);
                    loss=Max(loss,pass.Loss!.Max());
                    equilibrium=Max(equilibrium,pass.Local!.equilibrium);
                    ranges=pass.EndRanges!;
                }
                foreach(var pair in ranges)
                {
                    var life=ServiceLife(spec,report.traffic,pair.Sum(),0,a["slab"],model.slab.area);
                    peaks.Add([pair[0],pair[1],life.stress,life.damage]);
                }
            }
            static IEnumerable<double> Measures(IEnumerable<double[]> values,IEnumerable<double[]>? pads)=>
                values.SelectMany(v=>v).Concat((pads??[]).SelectMany(v=>v.Skip(2)));
            double change=steps.Count==0?0:Measures(steps[^1].peaks,steps[^1].pressure).Zip(Measures(peaks,pressure),
                (x,y)=>Abs(x-y)/Max(1e-12,Max(x,y))).Max();
            steps.Add(new(level,nodes,cases,balance,residual,loss,equilibrium,peaks.ToArray(),change)
                {pressure=transverse?pressure.ToArray():null});
            bool Valid(EndStep z)=>z.loss==0 && z.balance<=1e-5 && z.residual<=1e-7 && z.equilibrium<=1e-5;
            streak=steps.Count>1&&Valid(steps[^2])&&Valid(steps[^1])&&change<=spec["tol"]?streak+1:0;
        }
        bool limited=steps.Count<(transverse?3:count);
        return new(steps.ToArray(),limited,!limited && streak>=2);
    }
}
