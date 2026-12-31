using System.Text.Json;
using static System.Math;
using Inputs = System.Collections.Generic.Dictionary<string,double>;

namespace Lumora.Civil3D;

public sealed partial class RoadProject
{
    internal sealed record BarSet(double moment,double shear,double axial,double mr,double vr,double pn,double ratio,
        double area,double minimum,int count,int bar,int links,bool ok);
    internal sealed record BeamResult(double length,double truck,double tandem,BarSet steel,double deflection);
    internal sealed record BearingLoad(double dead,double live,bool tandem,double headWeight)
    {
        public double used {get;set;}
        public BarSet steel {get;set;}=null!;
        public BarSet? header {get;set;}
    }
    internal sealed record SpringNode(double stiffness,double weight,double settlement)
    {
        public double force {get;set;}
    }
    internal sealed record QuakeResult(SpringNode[] nodes,double weight,double period,double @base,double drift,double differential);
    internal sealed record BridgeStructure(BarSet slab,BeamResult[] beams,BearingLoad[] actions,QuakeResult quake,
        double dead,int iterations,bool settled,bool ok,double cover,double web,double slabDepth,double head,int girders);
    private sealed record BedSection(int Side,double At,double Bed,double Scour);

    internal static Inputs StructuralInputs(JsonElement r,JsonElement spec,Inputs f,double beam)
    {
        var a=new Inputs();
        void Field(string key,double lo,double hi)
        {
            double x=Value(spec,key);
            Check(x>=lo && x<=hi);
            a[key]=x;
        }
        Field("slab",0.14,0.8);
        Field("girders",2,16);
        Field("web",0.2,2);
        Field("head",0.35,3);
        Field("finish",0,30);
        Field("fc",18,60);
        Field("fy",280,550);
        Field("cover",25,100);
        Field("lanes",1,6);
        Field("front",1,500);
        Field("rear",1,750);
        Field("firstGap",1,15);
        Field("rearGap",1,15);
        Field("tandem",1,500);
        Field("tandemGap",0.5,5);
        Field("lane",0,100);
        Field("impact",0,2);
        Field("share",0.05,1);
        Field("deadFactor",1,3);
        Field("liveFactor",1,3);
        Field("sa",0.01,3);
        Field("corner",0.05,5);
        Field("cracked",0.1,1);
        Field("kh",100,100000000);
        Field("kv",100,1000000000);
        Field("bearing",100,1000000000);
        Field("drift",1,500);
        Field("differential",1,300);
        Field("stripWidth",0.5,4);
        var s=r.GetProperty("search");
        double w=f["width"],c=a["cover"]/1000,d=Value(s,"diameter");
        Check(a["girders"]%1==0 && a["lanes"]%1==0 && w>=3*a["lanes"] && a["web"]<w/a["girders"]
            && a["slab"]>=2*c+.065 && beam-a["slab"]>=Max(.25,2*c+.12) && d<w && a["stripWidth"]<=w/2
            && Value(r,"span")+(Value(s,"sizes")-1)*Value(s,"increment")<=150 && d>=.4 && a["web"]>=2*c+.1);
        return a;
    }

    // The moment below the critical axle is quadratic between entry and exit events.
    internal static double TrainMoment(double length,(double x,double p)[] train)
    {
        double best=0;
        foreach(var (anchor,_) in train)
        {
            var shifts=train.Select(t=>(d:t.x-anchor,t.p)).ToArray();
            var breaks=shifts.SelectMany(t=>new[]{-t.d,length-t.d}).Where(b=>b>0 && b<length)
                .Append(0).Append(length).Distinct().Order().ToArray();
            for(int i=1;i<breaks.Length;i++)
            {
                double l=breaks[i-1],r=breaks[i];
                var live=shifts.Where(t=>(l+r)/2+t.d>=0 && (l+r)/2+t.d<=length).ToArray();
                double x=Clamp((length-live.Sum(t=>t.d*t.p)/live.Sum(t=>t.p))/2,l,r);
                best=Max(best,live.Sum(t=>t.p*Min(x,x+t.d)*(length-Max(x,x+t.d))/length));
            }
        }
        return best;
    }

    internal static double TrainReaction(double left,double right,(double x,double p)[] train)
    {
        double result=0;
        foreach(int direction in new[]{1,-1})
        foreach(var (x,_) in train)
        foreach(double corner in new[]{-left,0,right})
        {
            double value=0;
            foreach(var (y,p) in train)
            {
                double t=corner+direction*(y-x);
                if(Abs(t)<1e-9)value+=p;
                else if(-left<t && t<0)value+=p*(1+t/left);
                else if(t>0 && t<right)value+=p*(1-t/right);
            }
            result=Max(result,value);
        }
        return result;
    }

    internal static BarSet DesignBars(Inputs a,double width,double height,double mu,double vu,double axial=0,string kind="beam")
    {
        double b=width*1000,h=height*1000,fc=a["fc"],fy=a["fy"],c=a["cover"];
        bool pier=kind=="pier",sheet=kind is "slab" or "wall";
        BarSet? best=null;
        (bool,double,double) rank=default;
        foreach(int db in new[]{12,16,20,25,32})
        {
            if(sheet && db>20)continue;
            double edge=c+(sheet?0:10)+db/2d,d=pier?.75*h-edge/2:h-edge;
            if(d<=0)continue;
            double length=(pier?PI:1)*(b-2*edge);
            int limit=Min(120,(int)Floor(length/(Max(25,db)+db))+(pier?0:1));
            int min=Max(pier?8:2,(int)Ceiling(length/(sheet||pier?200:300))+(pier?0:1));
            for(int n=min;n<=limit;n++)
            {
                if(pier && n%2==1)continue;
                double area=n*PI*db*db/4,tension=pier?area/2:area,gross=pier?PI*b*b/4:b*h;
                double amin=pier?.01*gross:sheet?.0018*b*h:Max(.25*Sqrt(fc),1.4)*b*d/fy;
                double block=tension*fy/(.85*fc*b);
                if(block>=.45*d)continue;
                double mr=.9*tension*fy*(d-block/2)/1e6,pn=.52*(.85*fc*(gross-area)+fy*area)/1000;
                double vc=.17*Sqrt(fc)*b*d/1000;
                int spacing=0;
                if(!sheet)
                foreach(int trial in new[]{200,175,150,125,100,75,50})
                {
                    if(trial>d/2)continue;
                    spacing=trial;
                    if(.75*(vc+2*PI*25*fy*d/trial/1000)>=vu)break;
                }
                double vs=spacing==0?0:2*PI*25*fy*d/spacing/1000;
                double vr=.75*(vc+Min(vs,.66*Sqrt(fc)*b*d/1000));
                double ratio=Max(Max(mu/mr+axial/pn,vu/vr),amin/area);
                bool ok=ratio<=1+1e-8 && (sheet || spacing>0);
                var key=(!ok,Round(Max(1,ratio),7),Round(area,4));
                if(best!=null && key.CompareTo(rank)>=0)continue;
                rank=key;
                best=new(mu,vu,axial,mr,vr,pn,ratio,area,amin,n,db,spacing,ok);
            }
        }
        return best??new(mu,vu,axial,0,0,0,1e6,0,0,0,0,0,false);
    }


    internal static QuakeResult Seismic(Inputs a,Inputs f,BridgeSupport[] supports,BearingLoad[] actions)
    {
        double E=4700*Sqrt(a["fc"])*1000*a["cracked"];
        var nodes=new SpringNode[supports.Length];
        for(int i=0;i<nodes.Length;i++)
        {
            var s=supports[i];var load=actions[i];
            double h=s.height,b=s.stem,w=f["width"];
            double inertia=s.side!=0?w*Pow(b,3)/12:PI*Pow(b,4)/64;
            double volume=h*(s.side!=0?w*b:PI*b*b/4);
            double group=s.count*f["efficiency"],kx=a["kh"]*group,kz=a["kv"]*group;
            double rot=kz*Pow(1.5*s.diameter,2);
            double stiffness=1/(1/a["bearing"]+Pow(h,3)/(3*E*inertia)+1/kx+Pow(h+s.capDepth,2)/rot);
            double cap=s.capLength*s.capWidth*s.capDepth;
            nodes[i]=new(stiffness,load.dead+load.headWeight+12*volume,1000*(s.reaction+24*(cap+volume))/kz);
        }
        double weight=nodes.Sum(v=>v.weight),K=nodes.Sum(v=>v.stiffness);
        double period=2*PI*Sqrt(weight/(9.81*K)),force=weight*a["sa"]*Min(1,a["corner"]/period);
        foreach(var node in nodes)node.force=force*node.stiffness/K;
        return new(nodes,weight,period,force,1000*force/K,nodes.Max(v=>v.settlement)-nodes.Min(v=>v.settlement));
    }

    private static void SizeStructure(Inputs initial,Inputs f,BridgeLayout row,double h,double soffit,Armor armor,
        double[] stations,BedSection[] sections,BridgeSupport[] supports,Inputs? p)
    {
        if(p==null)
        {
            SizeOnce(initial,f,row,h,soffit,armor,stations,sections,supports,null);
            return;
        }
        Inputs a=new(initial);f=new(f);
        var shell=row.ShellSpec;
        var history=new List<ResizeStep>();
        (bool,bool,bool,double,double) rank=default;
        double w=f["width"],step=p["increment"];
        for(int i=0;i<=p["steps"];i++)
        {
            var trial=row with {};
            var group=new BridgeSupport[stations.Length];
            SizeOnce(a,f,trial,h,soffit,armor,stations,sections,group,p);
            var st=trial.Structure!;var sp=trial.Spatial!;
            double beam=st.beams.Max(b=>Max(b.steel.ratio,b.deflection/(b.length*2)));
            double head=st.actions.Max(b=>b.header?.ratio??0),pile=group.Max(x=>x.ratio);
            double extra=f["concreteRate"]*(((a["web"]-initial["web"])*a["girders"]*(h-a["slab"])
                +(a["slab"]-initial["slab"])*(w-initial["web"]*a["girders"]))*row.Span+
                (a["head"]-initial["head"])*(w*row.Diameter-PI*row.Diameter*row.Diameter/4)*row.Offsets.Length);
            bool subOK=pile<=1+1e-8 && group.Zip(group.Skip(1)).All(t=>t.Second.at-t.First.at>=(t.First.capWidth+t.Second.capWidth)/2+.15-1e-8);
            bool ok=st.ok && subOK;
            double ratio=new[]{beam,head,pile,st.slab.ratio,st.actions.Max(x=>x.steel.ratio)}.Max();
            history.Add(new(a["web"],a["head"],beam,head,pile,extra,ok));
            double wall=0,punch=0,fatigue=0;
            if(trial.Shell is {} report)
            {
                wall=Max(st.actions[0].steel.ratio,st.actions[^1].steel.ratio);
                punch=report.punching.Max();fatigue=report.fatigue.Max(x=>x.damage);
                ratio=Max(ratio,Max(punch,report.damage));
                history[^1]=history[^1] with {slab=a["slab"],wall=wall,punch=punch,
                    damage=report.damage,wallAdd=report.wallAdd,capAdd=report.capAdd};
            }
            var score=(!ok,!subOK,!sp.meshOK,Round(ratio,6),extra);
            if(i==0 || score.CompareTo(rank)<0)
            {
                rank=score;
                group.CopyTo(supports,0);
                row.Structure=st;row.Shell=trial.Shell;row.Spatial=sp with {selected=i,extra=extra};
            }
            if(ok || !sp.massOK)break;
            bool changed=false;
            if(shell!=null)
            {
                if((st.slab.ratio>1 || trial.Shell!.deck.damage>1) && a["slab"]+shell["slabStep"]<=Min(.8,h-Max(.25,a["cover"]*.002+.12)))
                {a["slab"]+=shell["slabStep"];changed=true;}
                if(wall>1){f["wallAdd"]=trial.Shell!.wallAdd+shell["seatStep"];changed=true;}
                if(punch>1){f["capAdd"]=trial.Shell!.capAdd+shell["seatStep"];changed=true;}
            }
            if((beam>1 || fatigue>1) && a["web"]+step<=Min(2,w/a["girders"]-.05)){a["web"]+=step;changed=true;}
            if(head>1 && a["head"]+step<=3 && group.All(x=>x.side!=0 || x.height>a["head"]+step+.15))
            {a["head"]+=step;changed=true;}
            if(!changed)break;
        }
        row.Spatial=row.Spatial! with {history=history.ToArray()};
        if(shell!=null && shell.ContainsKey("events"))
            row.Shell!.review=ReviewLife(shell,initial,p,w,h,row.Structure!,row.Shell,supports);
    }

    private static void SizeOnce(Inputs a,Inputs f,BridgeLayout row,double h,double soffit,Armor armor,
        double[] stations,BedSection[] sections,BridgeSupport[] supports,Inputs? p)
    {
        var spatial=new List<SpanEnvelope>();
        ModalReport? modal=null;
        int n=(int)a["girders"];
        double w=f["width"],d=row.Diameter,pitch=w/n,web=a["web"],slabDepth=a["slab"],depth=h-slabDepth;
        double dead=(24*slabDepth+a["finish"])*w+24*web*depth*n;
        double gd=a["deadFactor"],gl=a["liveFactor"],impact=1+a["impact"],share=Max(a["share"],1d/n)*a["lanes"];
        (double,double)[] truck=[(0,a["front"]),(a["firstGap"],a["rear"]),(a["firstGap"]+a["rearGap"],a["rear"])];
        (double,double)[] tandem=[(0,a["tandem"]),(a["tandemGap"],a["tandem"])];
        var actions=new BearingLoad[stations.Length];
        var beams=new BeamResult[stations.Length-1];
        var fe=row.Shell=row.ShellSpec==null?null:ShellSolve(row.ShellSpec,a,p!,w,h,dead,stations);
        for(int i=0;i<stations.Length;i++)
        {
            double l=i==0?0:stations[i]-stations[i-1],r=i==stations.Length-1?0:stations[i+1]-stations[i];
            double rt=TrainReaction(l,r,truck),rr=TrainReaction(l,r,tandem);
            double live=(Max(rt,rr)*impact+a["lane"]*(l+r)/2)*a["lanes"];
            actions[i]=new(fe?.bearings[i].dead??dead*(l+r)/2,Max(live,fe?.bearings[i].live??0),rr>rt,sections[i].Side!=0?0:24*a["head"]*(w*d-PI*d*d/4));
            if(i==0)continue;
            double mt=TrainMoment(l,truck),mr=TrainMoment(l,tandem);
            double shear=Max(TrainReaction(0,l,truck),TrainReaction(0,l,tandem));
            double wd=gd*dead/n+gl*share*a["lane"];
            double mu=wd*l*l/8+gl*share*impact*Max(mt,mr),vu=wd*l/2+gl*share*impact*shear;
            var steel=DesignBars(a,web,depth,mu,vu);
            double stiffness=4700*Sqrt(a["fc"])*1000*a["cracked"]*web*Pow(depth,3)/12;
            double point=Max(truck.Sum(t=>t.Item2),tandem.Sum(t=>t.Item2))*share*impact;
            double delta=1000*(5*(dead/n+share*a["lane"])*Pow(l,4)/384+point*Pow(l,3)/48)/stiffness;
            if(p!=null)
            {
                var env=Envelope(a,p,w,h,dead,l);
                if(fe!=null)
                {
                    var g=fe.girders[i-1];
                    env=env with {moment=Max(env.moment,Max(g.positive,g.negative)+g.axial*depth/2),
                        torque=Max(env.torque,g.torque),shear=Max(env.shear,g.shear)};
                }
                spatial.Add(env);
                double edge=(a["cover"]+5)/1000,ao=.85*(web-2*edge)*(depth-2*edge);
                double perimeter=2*(web+depth-4*edge),torsion=env.torque*depth/ao;
                mu=Max(mu,env.moment)+torsion*perimeter*.9/(4*.75);
                vu=Max(Max(vu,env.shear),.75*.17*Sqrt(a["fc"])*web*depth*1000)+torsion;
                steel=DesignBars(a,web,depth,mu,vu);
                delta=Max(delta,env.deflection);
            }
            beams[i-1]=new(l,mt,mr,steel,delta);
        }
        double wheel=gl*Max(Max(a["front"],a["rear"]),a["tandem"])*impact/(2*a["stripWidth"]);
        double pressure=gd*(24*slabDepth+a["finish"])+gl*a["lane"]/3;
        var slab=DesignBars(a,1,slabDepth,pressure*pitch*pitch/8+wheel*pitch/2,pressure*pitch/2+wheel,kind:"slab");
        if(fe!=null)
        {
            slab=DesignBars(a,1,slabDepth,Max(slab.moment,fe.plate+fe.membrane*slabDepth/2),slab.shear,kind:"slab");
            CheckFatigue(row.ShellSpec!,a,h,fe,beams,slab);
        }
        QuakeResult quake=null!;
        bool settled=false;
        int iteration=0;
        do
        {
            iteration++;
            for(int i=0;i<stations.Length;i++)
            {
                var s=sections[i];var load=actions[i];
                double gravity=load.dead+load.headWeight,service=gravity+load.live;
                load.used=Max(service*f["horizontal"],Max(load.used,Max(quake?.nodes[i].force??0,modal?.nodes[i].force??0)));
                supports[i]=SizeSupport(f,row,s.Side,s.At,s.Bed,soffit,s.Scour,service,armor,load.used,gravity);
            }
            quake=Seismic(a,f,supports,actions);
            if(p!=null)modal=Modal(a,p,f,h,stations,supports,quake);
            settled=quake.nodes.Select((v,i)=>Max(v.force,modal?.nodes[i].force??0)<=actions[i].used+1e-6).All(v=>v);
        }while(!settled && iteration<8);
        bool ok=settled && quake.drift<=a["drift"] && quake.differential<=a["differential"]
            && slab.ok && beams.All(b=>b.steel.ok && b.deflection<=b.length*1000/500);
        for(int i=0;i<stations.Length;i++)
        {
            var s=supports[i];var load=actions[i];bool wall=s.side!=0;
            double mu=s.moment-s.horizontal*s.capDepth,axial=gd*(load.dead+load.headWeight)+gl*load.live;
            double q=wall?w:1,weight=24*s.height*(wall?w*s.stem:PI*s.stem*s.stem/4);
            load.steel=DesignBars(a,wall?1:s.stem,s.stem,gl*mu/q,gl*s.horizontal/q,(axial+gd*weight)/q,wall?"wall":"pier");
            if(!wall)
            {
                load.header=DesignBars(a,s.stem,a["head"],axial*w/8,axial/2);
                ok=ok && load.header.ok && s.height>a["head"]+.15;
            }
            ok=ok && load.steel.ok;
        }
        if(p!=null && modal!=null)
        {
            bool meshOK=spatial.All(x=>x.change<=p["tolerance"]);
            bool massOK=Min(modal.massX,modal.massY)>=p["target"]-1e-8;
            bool driftOK=modal.nodes.All(x=>x.drift<=a["drift"]);
            row.Spatial=new(spatial.ToArray(),modal,meshOK,massOK,driftOK,0,[],0);
            ok=ok && meshOK && massOK && driftOK;
        }
        if(fe!=null)
        {
            fe.punching=supports.Select((s,i)=>{
                double eff=s.capDepth-.1,b=Min(s.capWidth,s.stem+eff),length=Min(s.capLength,(s.side!=0?w:s.stem)+eff);
                double perimeter=s.side!=0?2*length:2*(length+b);
                return actions[i].steel.axial*(s.side!=0?w:1)/(.75*.17*Sqrt(a["fc"])*perimeter*eff*1000);
            }).ToArray();
            fe.wallAdd=f.GetValueOrDefault("wallAdd");fe.capAdd=f.GetValueOrDefault("capAdd");
            fe.ok=fe.ok && fe.punching.Max()<=1;ok=ok && fe.ok;
        }
        row.Structure=new(slab,beams,actions,quake,dead,iteration,settled,ok,a["cover"],web,slabDepth,a["head"],n);
    }
}

