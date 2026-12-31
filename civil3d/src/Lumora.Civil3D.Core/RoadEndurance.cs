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
    internal sealed record Endurance(Resistance[] strength,SupportCheck[] supports,double peak,ServiceStep[] steps,bool stable,bool within)
    {
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public CutComparison? transfer {get;init;}
        [System.Text.Json.Serialization.JsonIgnore(Condition=System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull)]
        public EndStudy? ends {get;init;}
    }
    internal sealed record CutComparison(double[][] cuts,double[][] prior,double[][] vehicle,double spatial,double sweep,bool balanced);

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
        if(review.TryGetProperty("wheel",out _)){
            Read("wheel",1,1);
            Check(review.TryGetProperty("faceEnd",out var target)&&target.GetDouble()>=6);
        }
        if(review.TryGetProperty("faceEnd",out _)){
            Read("faceEnd",4,8);
            Check(s["faceEnd"]%1==0 && review.TryGetProperty("transverse",out _));
        }
        if(review.TryGetProperty("transverse",out _)){Read("transverse",1,1);Check(review.TryGetProperty("ends",out _));}
        if(review.TryGetProperty("ends",out _)){Read("ends",3,6);Check(s["ends"]%1==0 && review.TryGetProperty("transfer",out _));}
        if(review.TryGetProperty("transfer",out _)){Read("transfer",1,1);Check(s.GetValueOrDefault("order")==2);}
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
        var truck=new List<double[][]>();
        double[][] Gauges(JointBalance strength,JointBalance fatigue)
        {
            Check(strength.cuts!.rows.Length==fatigue.cuts!.rows.Length);
            return strength.cuts.rows.Zip(fatigue.cuts.rows,(x,y)=>{
                Check(x.Take(3).SequenceEqual(y.Take(3)));
                var life=ServiceLife(s,report.traffic,y[12],0,a["slab"],model.slab.area);
                return new[]{x[0],x[1],x[2],x[6],x[14],y[13],y[15],y[12],life.damage};
            }).ToArray();
        }
        foreach(var step in contact.nonlinear!.steps.TakeLast(2))
        {
            spec["samples"]=step.samples;
            var pass=MeshPass(spec,a,p,width,depth,model.dead,contact.x,contact.y,cells,step.stations);
            var load=pass.Report;
            if(s.ContainsKey("transfer"))truck.Add(Gauges(contact.local!.final,pass.Local!));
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
        CutComparison? transfer=null;
        if(truck.Count>0)
        {
            var local=contact.local!;
            double[][] prior=[];
            bool closed=false;
            if(local.splits.Length>0)
            {
                var parent=Enumerable.Range(0,contact.x.Sum(t=>t.Length-1)).SelectMany(i=>
                    Enumerable.Range(0,contact.y.Length-1).Select(j=>new Tile(i*UnitCell,j*UnitCell,UnitCell))).ToArray();
                foreach(var split in local.splits.SkipLast(1))
                    parent=SplitCells(parent,split.Select(i=>parent[i]).ToHashSet());
                var basic=new Inputs(spec);
                basic.Remove("_fatigue");
                var design=new Inputs(initial){["slab"]=a["slab"],["web"]=a["web"]};
                ContactPass Solve(Inputs state,Inputs vehicle)=>MeshPass(state,vehicle,p,width,depth,model.dead,
                    contact.x,contact.y,parent,contact.nonlinear.steps[^1].stations);
                var st=Solve(basic,design);
                var ft=Solve(spec,a);
                closed=new[]{st,ft}.All(z=>z.Report.balance<=1e-5 && z.Residual<=1e-7 && z.Loss!.Max()==0
                    && z.Local!.equilibrium<=1e-5);
                prior=Gauges(st.Local!,ft.Local!);
            }
            double Error(double[][] before,int start)=>before.Length==0?1:
                before.Zip(truck[^1],(v,w)=>v.Skip(start).Zip(w.Skip(start),(x,y)=>Abs(x-y)/Max(1e-12,Max(x,y))).Max()).Max();
            double[][] earlier=truck.Count==2?truck[0]:[];
            transfer=new(truck[^1],prior,earlier,Error(prior,3),Error(earlier,5),closed);
            within=within && closed && Max(transfer.spatial,transfer.sweep)<=s["tol"];
        }
        var ends=s.ContainsKey("ends")?ReviewEnds(spec,a,p,width,depth,model,report):null;
        if(ends?.transverse is {} y)
            within=within && y.stable && y.steps[^1].peaks.All(q=>q[2]<=s["limit"]&&q[3]<=1);
        return new(checks,foundations,peak,steps.ToArray(),stable,within && (ends==null || (ends.stable && ends.steps[^1].peaks.All(q=>q[2]<=s["limit"]&&q[3]<=1)))){transfer=transfer,ends=ends};
    }
}
