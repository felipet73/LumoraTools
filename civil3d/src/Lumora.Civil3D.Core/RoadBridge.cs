using System.Text.Json;

namespace Lumora.Civil3D;

public sealed partial class RoadProject
{
    internal sealed record BridgeLayout(double Span,double Bay,double[] Offsets,double Diameter,double Cost,double Limit)
    {
        public double Scour,Deficit,Over,Spill,Speed,Depth;
        public double[] Banks {get;}=new double[2];
        public Foundation? Sub;
        public BridgeStructure? Structure;
        public SpatialResult? Spatial;
        public Dictionary<string,double>? ShellSpec;
        public ShellResult? Shell;
        public double Total=>Cost+(Sub?.cost??0)+(Spatial?.extra??0);
        public bool Edge;
        public bool Ok => !Edge && Scour-Limit<=1e-5 && Deficit<=1e-5 && Over<=1e-5 && Spill<=1e-5;
        public (bool,bool,bool,bool,double,double,double,double,double) Rank =>
            (!Ok,Sub is {ok:false},Structure is {ok:false},Edge,Math.Round(Over,5),Math.Round(Deficit,5),Math.Round(Math.Max(0,Scour-Limit),5),Math.Round(Spill,5),Total);
        public double Opening(double t,double dx)
        {
            double l=t-dx/2,r=t+dx/2;
            double clear=Math.Min(r,Span/2)-Math.Max(l,-Span/2);
            foreach(double c in Offsets)
                clear-=Math.Max(0,Math.Min(r,c+Diameter/2)-Math.Max(l,c-Diameter/2));
            return Math.Clamp(clear/dx,0,1);
        }
        public void Verify(JsonElement row)
        {
            Close(Span,Value(row,"span"));Close(Bay,Value(row,"bay"));
            Close(Diameter,Value(row,"diameter"));Close(Total,Value(row,"cost"));
            Check((Sub!=null)==row.TryGetProperty("foundation",out var foundation));
            if(Sub!=null) CheckFoundation(JsonSerializer.SerializeToElement(Sub),foundation);
            Check((Structure!=null)==row.TryGetProperty("structure",out var structure));
            if(Structure!=null)CheckFoundation(JsonSerializer.SerializeToElement(Structure),structure);
            Check((Spatial!=null)==row.TryGetProperty("spatial",out var spatial));
            Check((Shell!=null)==row.TryGetProperty("shell",out var shell));
            if(Shell!=null)
            {
                Check((Shell.review!=null)==shell.TryGetProperty("review",out _));
                if(Shell.review!=null)Check((Shell.review.ends!=null)==shell.GetProperty("review").TryGetProperty("ends",out _));
                if(Shell.review?.ends is {} ends)
                    Check((ends.transverse!=null)==shell.GetProperty("review").GetProperty("ends").TryGetProperty("transverse",out _));
                if(Shell.review!=null)Check((Shell.review.transfer!=null)==shell.GetProperty("review").TryGetProperty("transfer",out _));
                Check((Shell.contact!=null)==shell.TryGetProperty("contact",out _));
                if(Shell.contact!=null)Check((Shell.contact.local!=null)==shell.GetProperty("contact").TryGetProperty("local",out _));
                if(Shell.contact!=null)Check((Shell.contact.nonlinear!=null)==shell.GetProperty("contact").TryGetProperty("nonlinear",out _));
                if(Shell.contact?.local is {} review)
                {
                    var saved=shell.GetProperty("contact").GetProperty("local");
                    Check((review.target!=null)==saved.TryGetProperty("target",out var target));
                    if(review.target!=null)Check(review.target.patch.HasValue==target.TryGetProperty("patch",out _));
                    if(Shell.contact.nonlinear is {} sweep){
                        var recorded=shell.GetProperty("contact").GetProperty("nonlinear").GetProperty("steps");
                        Check(recorded.GetArrayLength()==sweep.steps.Length);
                        for(int j=0;j<sweep.steps.Length;j++)
                            Check((sweep.steps[j].stations!=null)==recorded[j].TryGetProperty("stations",out _));
                    }
                    void CheckCuts(JsonElement step)
                    {
                        bool present=step.TryGetProperty("cuts",out var cuts);
                        Check((review.final.cuts!=null)==present);
                        if(present)Check((review.final.cuts?.gauss!=null)==cuts.TryGetProperty("gauss",out _));
                    }
                    CheckCuts(saved.GetProperty("final"));
                    foreach(var step in saved.GetProperty("history").EnumerateArray())CheckCuts(step);
                }
                CheckFoundation(JsonSerializer.SerializeToElement(Shell),shell);
            }
            if(Spatial!=null)CheckFoundation(JsonSerializer.SerializeToElement(Spatial),spatial);
            var offsets=Vector(row.GetProperty("offsets"));
            Check(offsets.Length==Offsets.Length && Ok==row.GetProperty("ok").GetBoolean() &&
                Edge==row.GetProperty("edge").GetBoolean());
            for(int j=0;j<offsets.Length;j++) Close(Offsets[j],offsets[j]);
            Close(Scour,Value(row,"scour"));Close(Deficit,Value(row,"deficit"));
            Close(Over,Value(row,"over"));Close(Spill,Value(row,"spill"));
        }
    }

    internal static List<BridgeLayout> BridgeOptions(JsonElement r,double step,IEnumerable<double> stations)
    {
        var rows=new List<BridgeLayout>();
        var s=r.GetProperty("search");
        double Range(string key,double min,double max)
        {
            var v=Value(s,key);Check(v>=min && v<=max);return v;
        }
        int sizes=s.GetProperty("sizes").GetInt32(),max=s.GetProperty("maxPiers").GetInt32();
        Check(r.GetProperty("bridge").GetBoolean() && sizes is >=1 and <=5 && max is >=0 and <=4);
        double initial=Range("diameter",.2,6),inc=Range("increment",.1,100),bayLimit=Range("maxBay",1,500);
        double deck=Range("deckRate",.01,1e8),pier=Range("pierCost",.01,1e9),limit=Range("scourLimit",.01,100);
        Range("pool",1,1e6);Range("d50",.2,100);Range("load",0,100);Range("porosity",.1,.7);
        Range("reach",1,1000);Range("erodible",0,100);Range("degradation",0,50);
        var spec=r.TryGetProperty("shell",out var sh)?ShellInputs(r,sh):null;
        for(int variant=0;variant<=(spec?["pierSteps"]??0);variant++)
        for(int i=0;i<sizes;i++)
        {
            double span=Value(r,"span")+inc*i;
            if(span>=2*Value(r,"across")*step || stations.Any(pk=>Math.Abs(pk-r.GetProperty("pk").GetDouble())<=span/2)) continue;
            for(int count=0;count<=max;count++)
            {
                if(variant>0 && count==0)continue;
                double d=initial+variant*(spec?["pierStep"]??0);
                var bay=(span-count*d)/(count+1);
                if(bay<step || bay>bayLimit) continue;
                if(spec!=null && spec.TryGetValue("padL",out var length))Check(2*length<=bay+(count==0?0:d/2));
                var offsets=Enumerable.Range(0,count).Select(j=>-span/2+bay*(j+1)+(j+.5)*d).ToArray();
                rows.Add(new(span,bay,offsets,d,deck*span+pier*count*Math.Pow(d/initial,2),limit){ShellSpec=spec});
            }
        }
        Check(rows.Count>0 && rows.Count*r.GetProperty("cases").GetArrayLength()<=48);
        return rows;
    }

    private sealed record PoolLink(int Index,double Z0,double Z1,double Area,double D,double Cap,double Limit)
    {
        public double Held,Forward,Reverse;
    }

    private sealed class BridgeTrial
    {
        public readonly BridgeLayout Layout;
        public readonly bool Verify;
        private readonly double pool,cell,dx,scale,grain,factor,load,erodible,degradation,free;
        private readonly double[,] supplies;
        private readonly double[] losses,spill;
        private readonly bool design;
        private readonly List<PoolLink> links=new();
        private readonly int at;
        private readonly double bottom;
        private double forward,reverse,lost,incoming,export,erosion,deposit,local,over,totalSpill;

        public BridgeTrial(BridgeLayout layout,bool verify,bool design,ReachGrid grid,JsonElement r,double dx,
            JsonElement pipes,Dictionary<double,JsonElement> streams,double[] receiving,double[] caps,double[] blocks,
            double[,] supplies,double[] losses,double[] spill)
        {
            Layout=layout;Verify=verify;this.design=design;this.dx=dx;cell=dx*dx;
            this.supplies=supplies;this.losses=losses;this.spill=(double[])spill.Clone();
            var s=r.GetProperty("search");
            pool=Value(s,"pool");grain=Value(s,"d50")/1000;
            factor=8*Math.Sqrt(1.65*9.81*Math.Pow(grain,3));
            load=Value(s,"load");erodible=Value(s,"erodible");degradation=Value(s,"degradation");
            free=Value(r,"free");scale=(layout.Span-layout.Offsets.Length*layout.Diameter)*Value(s,"reach")*(1-Value(s,"porosity"));
            at=Enumerable.Range(0,grid.Columns).Where(j=>Math.Abs((j-grid.Columns/2+.5)*dx)<=Value(r,"width")/2)
                .MinBy(j=>grid.Z[j]);
            bottom=grid.Z[at];
            for(int j=0;j<pipes.GetArrayLength();j++)
            {
                var a=pipes[j];
                var pk=a.GetProperty("pk").GetDouble();
                if(!receiving.Contains(pk)) continue;
                var path=a.GetProperty("path");
                double d=Value(a,"diameter"),area=Math.PI*d*d/4*Value(a,"count")*(1-blocks[j]/100);
                var limit=pool*Math.Min(Value(a,"bury"),Value(streams[pk],"head"));
                links.Add(new(j,path[0][2].GetDouble(),path[1][2].GetDouble(),area,d,caps[j],limit));
            }
        }

        public void Exchange(double[] h,int i,double dt)
        {
            double net=0;
            foreach(var link in links)
            {
                double volume=link.Held+supplies[i,link.Index]*dt;
                double tail=Math.Max(link.Z1,bottom+h[at]),diff=link.Z0+volume/pool-tail;
                double sub=diff>=0?volume/pool:tail-link.Z1;
                double q=Math.Min(link.Cap,.62*link.Area*Math.Min(1,sub/link.D)*Math.Sqrt(19.62*Math.Abs(diff)));
                double available=diff>=0?volume:Math.Min(h[at],sub)*cell/links.Count;
                double transfer=Math.Min(available,Math.Min(dt*q,Math.Abs(diff)/(1/pool+links.Count/cell)));
                if(diff<0){reverse+=transfer;link.Reverse+=transfer;transfer=-transfer;}
                else {forward+=transfer;link.Forward+=transfer;}
                net+=transfer;
                double excess=Math.Max(0,volume-transfer-link.Limit);
                lost+=excess;spill[link.Index]+=excess;
                link.Held=Math.Min(link.Limit,volume-transfer);
            }
            h[at]=Math.Max(0,h[at]+net/cell);
        }

        public void Transport(double[] gate,double[] opening,double[] eta,ReachGrid grid,int mid,double soffit,double dt)
        {
            double supply=0,capacity=0,d=Layout.Diameter;
            for(int j=0;j<gate.Length;j++)
            {
                double a=opening[j],flow=Math.Abs(gate[j]);
                if(a<=1e-9 || flow==0)continue;
                supply+=flow*dx*load/2650;
                int i=mid+j,b=i-grid.Columns;
                double h=Math.Min(soffit,Math.Max(eta[i],eta[b]))-Math.Max(grid.Z[i],grid.Z[b]);
                if(h<.05)continue;
                double v=flow/(a*h),n=grid.N[b],theta=n*n*v*v/(Math.Pow(h,1d/3)*1.65*grain);
                capacity+=factor*Math.Pow(Math.Max(0,theta-.047),1.5)*a*dx;
                double t=(j-grid.Columns/2+.5)*dx;
                foreach(var c in Layout.Offsets)
                {
                    if(Math.Abs(t-c)>dx+d/2)continue;
                    double fr=v/Math.Sqrt(9.81*h);
                    double ys=2.2*h*Math.Pow(d/h,.65)*Math.Pow(fr,.43);
                    local=Math.Max(local,Math.Min(ys,(fr<=.8?2.4:3)*d));
                    break;
                }
            }
            incoming+=supply*dt;
            export=Math.Min(export+capacity*dt,incoming+erodible*scale);
            erosion=Math.Max(erosion,(export-incoming)/scale);
            deposit=Math.Max(deposit,(incoming-export)/scale);
        }

        public void Interval(int i,JsonElement row,double dt,double bypass)
        {
            if(Verify)
            {
                Close(links.Sum(x=>x.Held),row[8].GetDouble());
                Close(forward,row[9].GetDouble());Close(reverse,row[10].GetDouble());
                Close((forward-reverse)/dt,row[3].GetDouble());Close(losses[i]+lost/dt,row[2].GetDouble());
            }
            totalSpill+=losses[i]*dt+lost;
            over+=bypass;
            forward=reverse=lost=0;
        }

        public double[]? Abutment;
        public void Finish(JsonElement res,double stage,double soffit,double speed,double depth,bool edge)
        {
            double scour=degradation+local+erosion;
            if(Abutment!=null)
            {
                if(Verify)Check(res.GetProperty("abutment").GetArrayLength()==2);
                for(int i=0;i<2;i++)
                {
                    if(design) Layout.Banks[i]=Math.Max(Layout.Banks[i],Abutment[i]+erosion+degradation);
                    if(Verify)Close(Abutment[i],res.GetProperty("abutment")[i].GetDouble());
                }
            }
            if(design)
            {
                Layout.Speed=Math.Max(Layout.Speed,speed);
                Layout.Depth=Math.Max(Layout.Depth,depth);
                Layout.Scour=Math.Max(Layout.Scour,scour);
                Layout.Deficit=Math.Max(Layout.Deficit,stage+deposit+free-soffit);
                Layout.Edge|=edge;
                Layout.Spill=Math.Max(Layout.Spill,totalSpill);
                Layout.Over=Math.Max(Layout.Over,over);
            }
            if(!Verify)return;
            var s=res.GetProperty("sediment");
            Close(incoming,Value(s,"incoming"));Close(export,Value(s,"exported"));
            Close((incoming-export)/scale,s.GetProperty("bedChange").GetDouble());
            Close(erosion,Value(s,"erosion"));Close(deposit,Value(s,"deposit"));
            Close(local,Value(s,"local"));Close(scour,Value(s,"scour"));
            var inlets=res.GetProperty("inlets");
            for(int j=0;j<spill.Length;j++) Close(spill[j],Value(inlets[j],"spill"));
            foreach(var link in links)
            {
                var inlet=inlets[link.Index];
                Close(link.Held,Value(inlet,"held"));Close(link.Forward,Value(inlet,"forward"));
                Close(link.Reverse,Value(inlet,"reverse"));
            }
        }
    }
}
