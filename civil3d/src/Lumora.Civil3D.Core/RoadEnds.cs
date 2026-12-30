using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    internal sealed record BeamTerms(double ea,double ei,double gj,double offset);
    internal sealed record EndStep(int divisions,int nodes,int cases,double balance,double residual,double loss,
        double equilibrium,double[][] peaks,double change);
    internal sealed record EndStudy(BeamTerms section,EndStep[] steps,bool limited,bool stable);

    // Repeat the actual final truck stations with the transverse grid, steel and end lengths held fixed.
    internal static EndStudy ReviewEnds(Inputs spec,Inputs a,Inputs p,double width,double depth,
        BridgeStructure model,ShellResult report)
    {
        var contact=report.contact!;
        var final=contact.nonlinear!.steps[^1];
        double e=4700000*Sqrt(a["fc"])*a["cracked"],b=a["web"],h=depth-a["slab"];
        var section=new BeamTerms(e*b*h,e*b*Pow(h,3)/12,e/2.4*TwistJ(b,h),depth/2);
        double[] loc=[..contact.x.Select(x=>x[0]),contact.x[^1][^1]];
        int middle=((int)spec["panels"]+1)/2;
        int spans=spec["continuous"]!=0?loc.Length-1:1;
        var steps=new List<EndStep>();
        int streak=0;
        for(int n=1;n<=spec["ends"];n++)
        {
            int size=middle*spans+2*n;
            if((4*size+1)*(4*(contact.y.Length-1)+1)>PatchLimit)break;
            var cells=Enumerable.Range(0,size).SelectMany(i=>Enumerable.Range(0,contact.y.Length-1)
                .Select(j=>new Tile(i*UnitCell,j*UnitCell,UnitCell))).ToArray();
            cells=SplitCells(cells,cells.ToHashSet());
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
                var state=new Inputs(spec){["_end"]=n,["samples"]=final.samples};
                var pass=ContactAnalysis(state,a,p,width,depth,model.dead,lines,contact.y,cells,
                    final.stations?.Skip(start).Take(spans).ToArray());
                nodes+=pass.Report.nodes;
                cases+=pass.Report.cases;
                balance=Max(balance,pass.Report.balance);
                residual=Max(residual,pass.Residual);
                loss=Max(loss,pass.Loss!.Max());
                equilibrium=Max(equilibrium,pass.Local!.equilibrium);
                foreach(var pair in pass.EndRanges!)
                {
                    var life=ServiceLife(spec,report.traffic,pair.Sum(),0,a["slab"],model.slab.area);
                    peaks.Add([pair[0],pair[1],life.stress,life.damage]);
                }
            }
            double change=n==1?0:steps[^1].peaks.SelectMany(v=>v).Zip(peaks.SelectMany(v=>v),
                (x,y)=>Abs(x-y)/Max(1e-12,Max(x,y))).Max();
            steps.Add(new(n,nodes,cases,balance,residual,loss,equilibrium,peaks.ToArray(),change));
            bool Valid(EndStep z)=>z.loss==0 && z.balance<=1e-5 && z.residual<=1e-7 && z.equilibrium<=1e-5;
            streak=n>1&&Valid(steps[^2])&&Valid(steps[^1])&&change<=spec["tol"]?streak+1:0;
        }
        bool limited=steps.Count<spec["ends"];
        return new(section,steps.ToArray(),limited,!limited && streak>=2);
    }
}
