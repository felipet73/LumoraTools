using System.Text.Json;
using static System.Math;
using Inputs=System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;
public sealed partial class RoadProject
{
    internal sealed record ServiceDetail(double moment,double axial,double stress,double rangeRatio,double damage,double years);
    internal sealed record ServiceStep(int samples,int cases,double balance,double residual,double loss,double change,
        double equilibrium,ServiceDetail[] details);
    internal sealed record Resistance(double flexure,double shear,double axial,double ratio,bool ok);
    internal sealed record SupportCheck(double stem,double head,double pile,double punching);
    internal sealed record Endurance(Resistance[] strength,SupportCheck[] supports,double peak,ServiceStep[] steps,bool stable,bool within);

    private static void ReviewInputs(Inputs s,JsonElement review)
    {
        Check(s.ContainsKey("sweeps"));
        void Read(string key,double min,double max)
        {
            double x=Value(review,key);
            Check(x>=min && x<=max);
            s[key]=x;
        }
        Read("gap",1,15);
        Read("dynamic",0,1);
        Read("factor",.1,3);
        Read("events",.1,20);
        Read("limit",1,500);
    }

    internal static ServiceDetail ServiceLife(Inputs s,double traffic,double m,double n,double height,double area)
    {
        double stress=area>0?s["factor"]*(1250*m/height+500*n)/area:1e6;
        double rate=Pow(stress/s["stress"],s["slope"])/s["cycles"];
        double first=365*s["trucks"]*s["events"]*rate,damage=traffic*s["events"]*rate;
        double used=0,life=120;
        for(int year=0;year<120;year++)
        {
            double increment=first*Pow(1+s["growth"],year);
            if(used+increment>=1){life=year+(1-used)/increment;break;}
            used+=increment;
        }
        return new(m,n,stress,stress/s["limit"],damage,life);
    }

    internal static Endurance ReviewLife(Inputs s,Inputs initial,Inputs p,double width,double depth,
        BridgeStructure model,ShellResult report,BridgeSupport[] supports)
    {
        var contact=report.contact!;
        var spec=new Inputs(s){["_fatigue"]=1};
        spec.Remove("focus");
        var a=new Inputs(initial){["slab"]=model.slabDepth,["web"]=model.web,["lanes"]=1,["lane"]=0,
            ["rearGap"]=s["gap"],["impact"]=s["dynamic"],["liveFactor"]=1,["deadFactor"]=1};
        var cells=contact.local?.cells.Select(t=>new Tile(t[0],t[1],t[2])).ToArray();
        static double Ratio(double demand,double capacity)=>capacity>0?demand/capacity:1e6;
        static Resistance Strength(BarSet x)=>new(Ratio(x.moment,x.mr),Ratio(x.shear,x.vr),Ratio(x.axial,x.pn),x.ratio,x.ok);
        Resistance[] checks=[Strength(model.slab),..model.beams.Select(b=>Strength(b.steel))];
        var foundations=model.actions.Select((x,i)=>new SupportCheck(x.steel.ratio,x.header?.ratio??0,
            supports[i].ratio,report.punching[i])).ToArray();
        double peak=Max(checks.Max(x=>x.ratio),foundations.Max(x=>Max(Max(x.stem,x.head),Max(x.pile,x.punching))));
        var steps=new List<ServiceStep>();
        foreach(var step in contact.nonlinear!.steps.TakeLast(2))
        {
            spec["samples"]=step.samples;
            var pass=MeshPass(spec,a,p,width,depth,model.dead,contact.x,contact.y,cells,step.stations);
            var load=pass.Report;
            ServiceDetail Detail(double m,double n,double h,BarSet bars)=>ServiceLife(s,report.traffic,m,n,h,bars.area);
            ServiceDetail[] rows=[Detail(load.plateSwing,0,a["slab"],model.slab),
                ..load.girders.Select((g,i)=>Detail(g.swing,g.axialSwing,depth-a["slab"],model.beams[i].steel))];
            double change=steps.Count==0?0:rows.Zip(steps[^1].details,
                (x,y)=>Abs(x.damage-y.damage)/Max(1e-12,Max(x.damage,y.damage))).Max();
            steps.Add(new(step.samples,load.cases,load.balance,pass.Residual,pass.Loss!.Max(),change,
                pass.Local?.equilibrium??0,rows));
        }
        bool stable=steps.Count==2 && steps[^1].change<=s["tol"] &&
            steps.All(x=>x.balance<=1e-5 && x.residual<=1e-7 && x.equilibrium<=1e-5 && x.loss==0);
        bool within=stable && contact.converged && contact.compression && peak<=1 && checks.All(x=>x.ok)
            && model.ok && steps[^1].details.All(x=>Max(x.damage,x.rangeRatio)<=1);
        return new(checks,foundations,peak,steps.ToArray(),stable,within);
    }
}
