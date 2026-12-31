using System.Text.Json;

namespace Lumora.Civil3D;

public sealed partial class RoadProject
{
    public sealed record BridgeBody(Point3 Center,Point3 Axis,double Length,double Width,double Height,bool Round,short Color);
    public List<BridgeBody> BridgeBodies {get;}=[];

    private static readonly double[] PileSizes=[.3,.4,.5,.6,.8,1,1.2,1.5];

    internal static Dictionary<string,double> FoundationInputs(JsonElement f)
    {
        var inputs=new Dictionary<string,double>();
        void Field(string key,double a,double b)
        {
            var x=Value(f,key);
            Check(x>=a && x<=b);
            inputs[key]=x;
        }
        Field("width",2,60);
        Field("lineLoad",1,10000);
        Field("horizontal",0,1);
        Field("retained",0.5,30);
        Field("gamma",10,30);
        Field("phi",0,50);
        Field("surcharge",0,500);
        Field("water",0,30);
        Field("stress",0.1,30);
        Field("bury",0.1,10);
        Field("abutScour",0,50);
        Field("skin",0,1500);
        Field("tip",0,50000);
        Field("lateral",1,10000);
        Field("efficiency",0.1,1);
        Field("bearingDepth",0,200);
        Field("minLength",1,150);
        Field("maxLength",1,150);
        Field("minD",0.3,1.5);
        Field("maxD",0.3,1.5);
        Field("density",1500,4000);
        Field("absorption",0,50);
        Field("filter",0.1,25);
        Field("maxRock",0.05,5);
        Field("velocityFactor",1,3);
        Field("minApron",0.5,100);
        Field("concreteRate",1,100000);
        Field("pileRate",1,100000);
        Field("rockRate",1,100000);
        Field("filterRate",0,10000);
        Check(inputs["minLength"]<=inputs["maxLength"] && inputs["skin"]+inputs["tip"]>0 &&
              PileSizes.Any(d=>inputs["minD"]<=d && d<=inputs["maxD"]));
        return inputs;
    }

    private static double Up(double x,double step)=>Math.Ceiling(x/step-1e-9)*step;

    // Vertical walls perpendicular to approach flow. HEC-18 §8.6.1.
    internal static void Approach(double[] h,double[] q,int mid,int cols,double dx,double span,double[] local)
    {
        int n=cols/2, section=Math.Max(1,mid/cols/2)*cols;
        for(int k=0;k<2;k++)
        {
            double area=0,length=0,flow=0;
            for(int j=0;j<n;j++)
            {
                double width=Math.Min(dx,(j+1)*dx-span/2);
                int at=section+(k==0?n-j-1:n+j);
                if(width<=0 || h[at]<.05 || q[at]<=0)continue;
                area+=h[at]*width;
                flow+=q[at]*width;
                length+=width;
            }
            if(area<=0)continue;
            double y=area/length,fr=flow/area/Math.Sqrt(9.81*y);
            local[k]=Math.Max(local[k],y*(1+2.27*Math.Pow(length/y,.43)*Math.Pow(fr,.61)));
        }
    }

    internal sealed record BridgeSupport(int side,double at,double bed,double scour,double top,double height,double stem,
        double reaction,double horizontal,double moment,double capWidth,double capLength,double capDepth,
        double diameter,int count,double length,double toe,double peak,double capacity,double ratio,bool competent,
        double lateralRatio,double overturnRatio,double concrete,double cost);

    internal sealed record Armor(double velocity,double stone,double thickness,double reach,double area,double rock,
                                 bool materialOK,bool available,double filter);
    internal sealed record Foundation(double width,BridgeSupport[] supports,Armor armor,bool clear,bool ok,
                                       double cost,double metres,double concrete);

    internal static Armor BridgeProtection(Dictionary<string,double> f,BridgeLayout row)
    {
        double v=row.Speed*f["velocityFactor"];
        double stone=Math.Max(.15,Up(v*v/(2*9.81*.86*.86*(f["density"]/1000-1)),.05));
        double thickness=Up(2*stone,.05);
        double reach=Up(Math.Max(f["minApron"],Math.Max(2*row.Depth,row.Offsets.Length==0?0:2*row.Diameter)),.25);
        double area=row.Span*(f["width"]+2*reach);
        return new(v,stone,thickness,reach,area,area*thickness,
            f["density"]>=2600 && f["absorption"]<=2 && f["filter"]>=2,stone<=f["maxRock"]+1e-8,f["filter"]);
    }

    internal static BridgeSupport SizeSupport(Dictionary<string,double> f,BridgeLayout row,int side,double at,
        double bed,double soffit,double scour,double reaction,Armor armor,double? lateralForce=null,double? gravity=null)
    {
        double width=f["width"];
        double top=Math.Min(bed-Math.Max(scour,armor.thickness+armor.filter/1000)-f["bury"],
            soffit-(side!=0?Math.Max(f["retained"],f["water"]):.25));
        double height=soffit-top,horizontal=lateralForce??reaction*f["horizontal"],moment=horizontal*height;
        if(side==0 && row.ShellSpec is {} spec && spec["continuous"]==0)
            moment+=reaction*spec.GetValueOrDefault("padL")/2;
        double stem=row.Diameter,volume=Math.PI*stem*stem/4*height;
        if(side!=0)
        {
            double ka=Math.Pow(Math.Tan((45-f["phi"]/2)*Math.PI/180),2);
            double earth=.5*ka*f["gamma"]*height*height*width;
            double extra=ka*f["surcharge"]*height*width,pressure=.5*9.81*Math.Pow(f["water"],2)*width;
            horizontal+=earth+extra+pressure;
            moment+=earth*height/3+extra*height/2+pressure*f["water"]/3;
            stem=Math.Max(.35,Up(Math.Sqrt(6*moment/(width*f["stress"]*1000)),.05))+f.GetValueOrDefault("wallAdd");
            volume=height*width*stem;
            moment+=reaction*(stem+(row.ShellSpec?.GetValueOrDefault("padL")??0))/2;
        }
        BridgeSupport? best=null;
        (bool,double,double) key=default;
        foreach(double d in PileSizes)
        {
            if(d<f["minD"] || d>f["maxD"])continue;
            double spacing=3*d,edge=d/2+Math.Max(.3,d/4);
            double capWidth=Math.Max(spacing+2*edge,stem+.6),capDepth=Up(Math.Max(.8,1.25*d),.1)+f.GetValueOrDefault("capAdd");
            for(int cols=2;cols<=8;cols++)
            {
                double capLength=Math.Max(width,spacing*(cols-1)+2*edge),cap=capLength*capWidth*capDepth;
                int count=2*cols;
                double axial=reaction+24*(cap+volume),stabilizing=(gravity??reaction)+14*(cap+volume);
                double overturn=moment+horizontal*capDepth,peak=(axial+2*overturn/spacing)/count;
                double toe=Math.PI*d*d/4*f["tip"],shaft=Math.PI*d*f["skin"];
                double required=Math.Max(0,peak/f["efficiency"]-toe),requiredDepth=f["bearingDepth"]-(bed-top+capDepth);
                double length=Math.Min(f["maxLength"],Up(Math.Max(f["minLength"],
                    Math.Max(requiredDepth,shaft>0?required/shaft:0)),.5));
                bool competent=length+1e-8>=requiredDepth;
                double capacity=f["efficiency"]*(length*shaft+(competent?toe:0));
                double lateral=horizontal/(count*f["efficiency"]*f["lateral"]),turn=2*overturn/(spacing*stabilizing);
                double ratio=Math.Max(Math.Max(peak/Math.Max(capacity,1e-9),lateral),Math.Max(turn,requiredDepth/length));
                double concrete=cap+(side!=0?volume:0),cost=concrete*f["concreteRate"]+length*count*d*d*f["pileRate"];
                var trial=(ratio>1+1e-8,Math.Round(Math.Max(1,ratio),6),Math.Round(cost,4));
                if(best!=null && trial.CompareTo(key)>=0)continue;
                key=trial;
                best=new(side,at+side*stem/2,bed,scour,top,height,stem,reaction,horizontal,overturn,capWidth,capLength,
                    capDepth,d,count,length,top-capDepth-length,peak,capacity,ratio,competent,lateral,turn,concrete,cost);
            }
        }
        return best!;
    }

    private static Foundation SizeFoundation(Dictionary<string,double> f,BridgeLayout row,ReachGrid grid,
                                             double soffit,double dx,Dictionary<string,double>? inputs,double beam,Dictionary<string,double>? spatial)
    {
        var armor=BridgeProtection(f,row);
        double[] stations=[-row.Span/2,..row.Offsets,row.Span/2];
        int n=grid.Columns/2,mid=grid.Z.Length/2;
        BridgeSupport[] supports=new BridgeSupport[stations.Length];
        var sections=new BedSection[stations.Length];
        bool clear=true;
        for(int i=0;i<stations.Length;i++)
        {
            int side=i==0?-1:i==stations.Length-1?1:0;
            double t=stations[i];
            double radius=Math.Max(Math.Max(2*f["maxD"]+.3,2.25*f["maxD"]),side==0?row.Diameter/2+.3:.3);
            int start=Math.Max(0,n+(int)Math.Floor((t-radius)/dx));
            int end=Math.Min(grid.Columns,n+(int)Math.Ceiling((t+radius)/dx));
            double bed=double.PositiveInfinity;
            for(int j=start;j<end;j++)bed=Math.Min(bed,Math.Min(grid.Z[mid+j],grid.Z[mid-grid.Columns+j]));
            double scour=side==0?row.Scour:Math.Max(f["abutScour"],row.Banks[side<0?0:1]);
            sections[i]=new(side,t,bed,scour);
            if(inputs!=null)continue;
            double length=(stations[Math.Min(i+1,stations.Length-1)]-stations[Math.Max(i-1,0)])/2;
            var a=SizeSupport(f,row,side,t,bed,soffit,scour,length*f["lineLoad"],armor);
            supports[i]=a;
        }
        if(inputs!=null)SizeStructure(inputs,f,row,beam,soffit,armor,stations,sections,supports,spatial);
        for(int i=1;i<supports.Length;i++)
        {
            var a=supports[i];
            if(a.at-supports[i-1].at<(a.capWidth+supports[i-1].capWidth)/2+.15-1e-8)clear=false;
        }
        bool ok=clear && armor.available && armor.materialOK && supports.All(s=>s.ratio<=1+1e-8);
        double cost=supports.Sum(s=>s.cost)+armor.rock*f["rockRate"]+armor.area*f["filterRate"];
        return new(f["width"],supports,armor,clear,ok,cost,supports.Sum(s=>s.count*s.length),supports.Sum(s=>s.concrete));
    }

    private static void CheckFoundation(JsonElement expected,JsonElement actual)
    {
        Check(expected.ValueKind==actual.ValueKind);
        switch(expected.ValueKind)
        {
            case JsonValueKind.Object:
                foreach(var prop in expected.EnumerateObject())CheckFoundation(prop.Value,actual.GetProperty(prop.Name));
                break;
            case JsonValueKind.Array:
                Check(expected.GetArrayLength()==actual.GetArrayLength());
                for(int i=0;i<expected.GetArrayLength();i++)CheckFoundation(expected[i],actual[i]);
                break;
            case JsonValueKind.Number:
                Close(expected.GetDouble(),actual.GetDouble());
                break;
        }
    }

    private void BridgeGeometry(Foundation sub,BridgeLayout row,ReachGrid grid,double deck,double beam,double dx,
                                Func<double,double,double,Point3> world)
    {
        var ground=world;
        Func<double,double,double,Point3> Seat(double at)
        {
            if(row.ShellSpec is not {} s)return ground;
            var (t0,s0)=ShellPoint(s,at,0);
            double theta=(s["radius"]==0?0:at/s["radius"])-s["skew"]*Math.PI/180;
            return (x,y,z)=>ground(s0+x*Math.Cos(theta)+(y-at)*Math.Sin(theta),
                t0-x*Math.Sin(theta)+(y-at)*Math.Cos(theta),z);
        }
        void Body(double x,double y,double top,double a,double b,double h,short color,bool round=false)
        {
            double z=top-h/2;
            BridgeBodies.Add(new(world(x,y,z),world(x+1,y,z),a,b,h,round,color));
        }
        if(row.Structure is {} design)
        {
            if(row.ShellSpec is {} spec)
                world=(x,y,z)=>{var (t,u)=ShellPoint(spec,y,x);return ground(u,t,z);};
            else Body(0,0,deck,sub.width,row.Span+.30,design.slabDepth,9);
            BridgeSteel(row,design,deck,beam,world,Seat);
        }
        else Body(0,0,deck,sub.width,row.Span,beam,9);
        foreach(var s in sub.supports)
        {
            world=Seat(s.at);
            string label=s.side<0?"Estribo A":s.side>0?"Estribo B":"Pila";
            HydraulicResults.Add($"{label} · {s.count} pilotes Ø {s.diameter:g} × {s.length:g} m · demanda/capacidad {s.ratio:0.###} · socavación {s.scour:0.##} m");
            double head=s.side==0 && row.Structure is {} st && s.height>st.head+.15?st.head:0;
            Body(0,s.at,deck-beam-head,s.side==0?s.stem:sub.width,s.stem,s.height-head,9,s.side==0);
            Body(0,s.at,s.top,s.capLength,s.capWidth,s.capDepth,30);
            for(int k=0;k<s.count;k++)
                Body((k/2-(s.count/2-1)/2d)*3*s.diameter,s.at+(k%2-.5)*3*s.diameter,s.top-s.capDepth,
                     s.diameter,s.diameter,s.length,8,true);
        }
        world=ground;
        var a=sub.armor;
        int n=grid.Columns/2,mid=grid.Z.Length/2;
        for(int j=0;j<grid.Columns;j++)
        {
            double l=Math.Max(-row.Span/2,(j-n)*dx),r=Math.Min(row.Span/2,(j+1-n)*dx);
            if(r-l<1e-7)continue;
            double z=Math.Min(grid.Z[mid+j],grid.Z[mid-grid.Columns+j]);
            Body(0,(l+r)/2,z,sub.width+2*a.reach,r-l,a.thickness,32);
            Body(0,(l+r)/2,z-a.thickness,sub.width+2*a.reach,r-l,a.filter/1000,3);
        }
        HydraulicResults.Add($"Enrocado {a.rock:0.##} m³ · D50 {a.stone:g} m · filtro {a.area:0.##} m² · pilotes {sub.metres:0.#} m");
        if(!a.materialOK)HydraulicResults.Add("Aviso · revisar roca y geotextil según NEVI-12 817-4.");
        if(!sub.ok)HydraulicResults.Add("Aviso · revisar capacidad, separación de encepados y disponibilidad del enrocado.");
    }
}
