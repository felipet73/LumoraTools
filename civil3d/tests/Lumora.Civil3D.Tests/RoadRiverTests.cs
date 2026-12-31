using System.Text.Json;
using Lumora.Civil3D;
using Xunit;

public class RoadRiverTests
{
    [Fact]
    public void ContactPreservesWheelMomentsAndChecksTheMeshIndependentlyOfTraffic()
    {
        var s=new Dictionary<string,double>{{"wheelL",0.25},{"wheelW",0.22},{"dualGap",0.06},{"padL",0.3},{"padW",0.32},{"bedK",2500000},{"samples",4},{"passes",3},{"tol",0.05},{"panels",4},{"skew",0},{"radius",0},{"continuous",1},{"slope",3}};
        double[] axis=[-1,0,1];
        var loads=RoadProject.Footprint(axis,axis,.1,.02,s,.3);
        Assert.Equal(1,loads.Values.Sum(),9);
        Assert.Equal(.094,loads.Sum(v=>axis[v.Key/5/3]*v.Value),9);
        Assert.Equal(.02,loads.Sum(v=>axis[v.Key/5%3]*v.Value),9);
        Assert.Equal(.5,RoadProject.Footprint(axis,axis,1,0,s,0).Values.Sum(),9);
        var a=new Dictionary<string,double>
        {
            ["fc"]=35,["cracked"]=.45,["slab"]=.2,["web"]=.45,["girders"]=2,["lanes"]=1,
            ["firstGap"]=6,["rearGap"]=6,["front"]=100,["rear"]=50,["tandem"]=10,["tandemGap"]=1.2,
            ["lane"]=0,["impact"]=0,["deadFactor"]=1,["liveFactor"]=1
        };
        var p=new Dictionary<string,double>{{"track",1.5},{"edge",.75}};
        var r=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
        Assert.Equal(270,r.cases);
        Assert.Equal(184,r.nodes);
        Assert.Equal(160,r.bearings.Sum(b=>b.dead),6);
        Assert.Equal(6,r.contact!.pads.Length);
        Assert.Equal(4,r.contact.tracks.Length);
        Assert.Equal(1,r.contact.reason);
        Assert.False(r.contact.converged);
        s["continuous"]=0;
        s["skew"]=15;
        var split=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
        Assert.Equal(300,split.cases);
        Assert.Equal(8,split.contact!.pads.Length);
        Assert.InRange(split.balance,0,1e-6);
        s["continuous"]=1;s["radius"]=75;s["skew"]=12;
        s["samples"]=2;s["passes"]=2;s["sweeps"]=2;s["bedK"]=25000000;
        var lift=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
        var detail=lift.contact!.nonlinear!;
        Assert.Equal(2.05448262,lift.plate,6);
        Assert.Equal(.125,detail.loss.Max(),7);
        Assert.All(lift.contact.pads,pad=>Assert.True(pad[3]>0));
        Assert.False(lift.contact.compression);
        Assert.False(lift.contact.converged);
        Assert.Equal(new[]{150,270,510},detail.steps.Select(t=>t.cases));
        Assert.InRange(lift.balance,0,1e-6);
        var detached=RoadProject.ShellSolve(s,a,p,3,.8,3,[-4,0,4]);
        Assert.Equal(1,detached.contact!.nonlinear!.loss.Max(),6);
        Assert.InRange(detached.balance,0,1e-6);
        s["local"]=17;
        var graded=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
        var mesh=graded.contact!.local!;
        Assert.Equal(84,graded.nodes);
        Assert.Equal(60,mesh.cells.Length);
        Assert.Equal(67,mesh.final.masters);
        Assert.Equal(new[]{5,7},mesh.splits.Select(x=>x.Length));
        Assert.InRange(mesh.final.equilibrium,0,1e-7);
        Assert.InRange(graded.balance,0,1e-7);
        Assert.Equal(1.70903293,graded.plate,6);
        Assert.Equal(.54358658,mesh.final.joints[0][0],6);
        Assert.Equal(.49692607,mesh.final.joints[3][1],6);
        Assert.Equal(.125,graded.contact.nonlinear!.loss.Max(),7);
        Assert.False(graded.contact.converged);
        s["continuous"]=0;
        var independent=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
        Assert.Equal(90,independent.nodes);
        Assert.Equal(1.79148344,independent.plate,6);
        Assert.Equal(160,independent.bearings.Sum(v=>v.dead),6);
        Assert.Null(mesh.final.cuts);
        s["cut"]=.6;
        foreach(int continuity in new[]{1,0})
        {
            s["continuous"]=continuity;
            var physical=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
            var local=physical.contact!.local!;
            var cuts=local.final.cuts!;
            Assert.Equal(continuity==1?83:90,physical.nodes);
            Assert.Equal(continuity==1?1.32475251:1.50916092,physical.plate,6);
            Assert.InRange(local.final.equilibrium,0,1e-7);
            Assert.InRange(physical.balance,0,1e-7);
            Assert.Equal(160,physical.bearings.Sum(v=>v.dead),6);
            Assert.Equal(.6,cuts.length);
            Assert.Equal(.45,cuts.width);
            Assert.Equal(20,cuts.rows.Length);
            Assert.All(local.history,z=>Assert.Equal(cuts.rows.SelectMany(v=>v.Take(3)),z.cuts!.rows.SelectMany(v=>v.Take(3))));
            if(continuity==1)
            {
                double[] expected=[-4,-3.40594191,-.75,0,1.0251331,25.446976,.14306214,32.2743354,.15750247,.13444181,.28442483,20.5074387,.48025861];
                for(int j=0;j<expected.Length;j++)Assert.InRange(Math.Abs(expected[j]-cuts.rows[0][j]),0,1e-6);
            }
        }
        s["order"]=2;
        foreach(int continuity in new[]{1,0})
        {
            s["continuous"]=continuity;
            var solution=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
            var cuts=solution.contact!.local!.final.cuts!;
            Assert.Equal(continuity==1?285:298,solution.nodes);
            Assert.Equal(continuity==1?2.11363937:2.41655761,solution.plate,6);
            Assert.InRange(solution.balance,0,1e-7);
            Assert.Equal(2,cuts.gauss!.Length);
            Assert.Equal(20,cuts.rows.Length);
            Assert.Equal(16,cuts.rows[0].Length);
            Assert.Equal(continuity==1?.23332956:.25191165,cuts.rows[0][13],6);
            Assert.Equal(continuity==1?.04708111:.04450597,cuts.rows[0][14],6);
            Assert.Equal(continuity==1?.07153854:.07417943,cuts.rows[0][15],6);
            Assert.Equal(continuity==1?.70571077:.73326525,cuts.gauss[1][5],6);
            Assert.Equal(continuity==1?.55529129:.51954718,solution.contact.levels[^1].changes[4],6);
            Assert.False(solution.contact.converged);
        }
        s["focus"]=2;
        foreach(int continuity in new[]{1,0})
        {
            s["continuous"]=continuity;
            var directed=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
            Assert.Equal(continuity==1?513:646,directed.nodes);
            Assert.Equal(continuity==1?1110:1140,directed.cases);
            var focus=directed.contact!.local!.target!;
            Assert.Equal(2,focus.@base);
            Assert.Equal(3,focus.picks.Count);
            Assert.Equal(focus.hot[0],focus.picks[0]);
            Assert.All(focus.hot.SelectMany(z=>z),i=>Assert.InRange(i,10,19));
            var steps=directed.contact.nonlinear!.steps;
            Assert.Equal(new[]{2,4,8,12,18},steps.Select(z=>z.samples));
            for(int i=0;i<2;i++){
                var end=steps[^1].stations![i];
                Assert.Equal(19,end.Distinct().Count());
                Assert.Empty(steps[^2].stations![i].Except(end));
            }
            Assert.False(directed.contact.converged);
        }
        // Coupled patches can exceed the global pass limit. Exhaustion and
        // instability of the moving loads must both keep approval pending.
        s["submodel"]=1;
        foreach(int continuity in new[]{1,0})
        {
            s["continuous"]=continuity;
            var nested=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
            var review=nested.contact!;
            Assert.Equal(continuity==1?2149:2878,nested.nodes);
            Assert.Equal(5,review.local!.target!.patch);
            Assert.Equal(continuity==1?2:3,review.reason);
            Assert.False(review.converged);
            Assert.Empty(review.nonlinear!.coupled);
            Assert.All(review.levels,t=>Assert.InRange(t.balance,0,1e-5));
            Assert.All(review.local.history,t=>Assert.InRange(t.equilibrium,0,1e-5));
            Assert.Equal(160,nested.bearings.Sum(b=>b.dead),5);
        }
        s.Remove("submodel");
        s.Remove("focus");
        s.Remove("order");
        s.Remove("cut");
        s["continuous"]=1;s.Remove("local");
        a["front"]=a["rear"]=a["tandem"]=0;
        var zero=RoadProject.ShellSolve(s,a,p,3,.8,0,[-2,2]);
        Assert.True(zero.contact!.converged);
        Assert.Equal(new[]{0d,0d},zero.contact.nonlinear!.coupled);
        s["local"]=17;
        Assert.True(RoadProject.ShellSolve(s,a,p,3,.8,0,[-2,2]).contact!.converged);
    }

    [Fact]
    public void QuadraticShellReproducesConstantTwistAndClippedLinearStress()
    {
        var xy=new double[9,2];
        var twist=new double[45];
        var strain=new double[45];
        for(int i=0;i<9;i++)
        {
            double x=xy[i,0]=i/3,y=xy[i,1]=(i%3)*.5;
            twist[5*i+2]=x*y;twist[5*i+3]=y;twist[5*i+4]=x;
            strain[5*i]=x*x;
        }
        var (k,r)=RoadProject.ShellPanel9(xy,30000,.2,[new(0,.25,0,1,0,.5,2,1,0)]);
        double Value(int i,double[] u)=>Enumerable.Range(0,45).Sum(j=>r[i,j]*u[j]);
        for(int i=0;i<10;i++)Assert.Equal(30000*.008/12/1.2,Value(i*6+2,twist),8);
        Assert.Equal(30000*.2*.5/.96,Value(54+3,strain),7);
        for(int i=0;i<45;i++)for(int j=0;j<45;j++)Assert.Equal(k[i,j],k[j,i],8);
    }

    [Fact]
    public void GrillageMatchesPointLoadAndResolvesEccentricWheelTorque()
    {
        var a=new Dictionary<string,double>
        {
            ["fc"]=35,["cracked"]=.45,["slab"]=.2,["web"]=.45,["girders"]=2,["lanes"]=1,
            ["firstGap"]=6,["rearGap"]=6,["front"]=100,["rear"]=50,["tandem"]=10,["tandemGap"]=1.2,
            ["lane"]=0,["impact"]=0,["deadFactor"]=1,["liveFactor"]=1
        };
        var p=new Dictionary<string,double>{{"track",1.5},{"edge",.75}};
        var x=RoadProject.Grillage(a,p,3,.8,0,4,8);
        Assert.Equal(50,x.moment,7);
        Assert.Equal(0,x.torque,7);
        double ei=4700*Math.Sqrt(35)*1000*.45*.45*Math.Pow(.6,3)/12;
        Assert.Equal(1000*50*64/(48*ei),x.deflection,7);
        var s=new Dictionary<string,double>{{"continuous",1},{"panels",4},{"radius",75},{"skew",12}};
        var continuous=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
        Assert.Equal(24,continuous.elements);
        Assert.InRange(continuous.balance,0,1e-7);
        Assert.Equal(160,continuous.bearings.Sum(b=>b.dead),7);
        s["continuous"]=0;
        var split=RoadProject.ShellSolve(s,a,p,3,.8,20,[-4,0,4]);
        Assert.True(continuous.girders[0].negative>split.girders[0].negative);
        Assert.True(continuous.bearings[1].dead>split.bearings[1].dead);
        p["edge"]=.2;
        Assert.True(RoadProject.Grillage(a,p,3,.8,0,4,8).torque>1);
    }

    [Fact]
    public void CqcPreservesSignsOfCoincidentModes()
    {
        Assert.Equal(3,RoadProject.Cqc([2,2],.05,[4,-1]),7);
        Assert.Equal(5,RoadProject.Cqc([2,2],.05,[4,1]),7);
    }

    [Fact]
    public void MovingAxlesIncludePartialTrainsAndBothAdjacentSpans()
    {
        Assert.Equal(250,RoadProject.TrainMoment(10,[(0,100)]),7);
        Assert.Equal(125,RoadProject.TrainMoment(5,[(0,100),(8,90)]),7);
        Assert.Equal(180,RoadProject.TrainReaction(5,5,[(0,100),(1,100)]),7);
        Assert.Equal(100,RoadProject.TrainReaction(0,3,[(0,90),(5,100)]),7);
    }

    [Fact]
    public void BarSearchCannotApproveAnOverloadedSection()
    {
        var a=new Dictionary<string,double>{{"cover",40},{"fc",35},{"fy",420}};
        var steel=RoadProject.DesignBars(a,.45,.6,300,200);
        Assert.True(steel.ok && steel.links>0 && steel.area>=steel.minimum);
        Assert.False(RoadProject.DesignBars(a,.45,.6,300,10000).ok);
    }

    [Fact]
    public void FoundationUsesQualifiedStoneAndIgnoresTipAboveBearingLayer()
    {
        using var doc=JsonDocument.Parse("""
        {"width":9,"lineLoad":230,"horizontal":0.08,"retained":3,"gamma":19,"phi":30,"surcharge":12,"water":1,"stress":3,"bury":0.5,"abutScour":1.6,"skin":45,"tip":1500,"lateral":180,"efficiency":0.8,"bearingDepth":12,"minLength":6,"maxLength":30,"minD":0.6,"maxD":1.2,"density":2650,"absorption":1,"filter":2.5,"maxRock":1.5,"velocityFactor":1,"minApron":3,"concreteRate":480,"pileRate":320,"rockRate":68,"filterRate":8}
        """);
        var f=RoadProject.FoundationInputs(doc.RootElement);
        var bridge=new RoadProject.BridgeLayout(16,14d/3,[-2.83,2.83],1,268000,2.35){Speed=3,Depth=1};
        var a=RoadProject.BridgeProtection(f,bridge);
        Assert.True(a.materialOK);
        Assert.Equal(240,a.area);
        f["density"]=2599;
        Assert.False(RoadProject.BridgeProtection(f,bridge).materialOK);
        f["density"]=2600;
        f["filter"]=1.9;
        Assert.False(RoadProject.BridgeProtection(f,bridge).materialOK);
        f["filter"]=2;
        f["absorption"]=2.1;
        Assert.False(RoadProject.BridgeProtection(f,bridge).materialOK);
        f["bearingDepth"]=48;
        f["maxLength"]=8;
        var b=RoadProject.SizeSupport(f,bridge,-1,-8,0,0,2,650,a);
        Assert.False(b.competent);
        Assert.True(b.ratio>1);
        Assert.Equal(b.top-b.capDepth-b.length,b.toe,8);
        Assert.Equal(f["efficiency"]*Math.PI*b.diameter*b.length*f["skin"],b.capacity,8);
    }

    [Fact]
    public void ObstructedDischargeIsIntegratedOnEachBank()
    {
        double[] h=Enumerable.Repeat(1d,120).ToArray(),q=new double[132],peaks=new double[2];
        q[24]=q[25]=q[26]=1;
        RoadProject.Approach(h,q,60,12,1,7,peaks);
        Assert.Equal(1+2.27*Math.Pow(2.5,.43)*Math.Pow(1/Math.Sqrt(9.81),.61),peaks[0],9);
        Assert.Equal(0,peaks[1]);
    }

    [Fact]
    public void BridgeOptionsRespectWidthStationsAndScourBeforeCost()
    {
        using var doc=JsonDocument.Parse("""
        {"span":10,"pk":0,"across":12,"bridge":true,"cases":[{},{}],
          "search":{"sizes":2,"increment":6,"maxPiers":2,"diameter":1,"maxBay":9,"deckRate":13500,
          "pierCost":26000,"pool":120,"d50":12,"load":0.2,"porosity":0.38,"reach":18,
          "erodible":2,"degradation":0.2,"scourLimit":2.35}}
        """);
        var options=RoadProject.BridgeOptions(doc.RootElement,2.5,[20]);
        Assert.Equal(4,options.Count);
        Assert.Equal(2,RoadProject.BridgeOptions(doc.RootElement,2.5,[7]).Count);
        var last=options[^1];
        Assert.Equal(14d/3,last.Bay,8);
        Assert.Equal(268000,last.Cost);
        Assert.Equal(14,Enumerable.Range(0,24).Sum(j=>last.Opening((j-11.5)*2.5,2.5)*2.5),8);
        foreach(var row in options)row.Scour=2.4;
        last.Scour=2.25;
        Assert.Same(last,options.MinBy(a=>a.Rank));
        last.Edge=true;
        Assert.False(last.Ok);
    }

    [Fact]
    public void EnvelopeExcludesChecksAndRespectsTargetStation()
    {
        using var doc=JsonDocument.Parse("""
        {
          "blockage":15,
          "network":{"river":{"cases":[
            {"period":25,"blockage":20,"design":true},
            {"period":50,"blockage":65,"design":true,"pk":42},
            {"period":100,"blockage":100,"design":false}
          ]}},
          "hydro":{"idf":[
            {"period":25,"minutes":5,"rain":100},{"period":25,"minutes":20,"rain":50},
            {"period":50,"minutes":5,"rain":150},{"period":50,"minutes":20,"rain":75}
          ]},
          "crossings":[{"pk":42,"duration":10,"period":25},{"pk":99,"duration":10,"period":25}]
        }
        """);
        var w=doc.RootElement;
        var x=w.GetProperty("crossings");
        Assert.Equal(65,RoadProject.Obstruction(w,x[0]));
        Assert.Equal(20,RoadProject.Obstruction(w,x[1]));
        Assert.Equal(50,RoadProject.DesignPeriod(w,x[0]));
        Assert.Equal(50,RoadProject.DesignPeriod(w,x[1]));
    }
}
