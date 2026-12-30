using System.Text.Json;
using Lumora.Civil3D;
using Xunit;

public class RoadEnduranceTests
{
    [Fact]
    public void LifeIncludesTrafficGrowthCycleMultiplicityAndLoadFactor()
    {
        var s=new Dictionary<string,double>
        {
            ["trucks"]=100,["growth"]=0,["cycles"]=365000,["slope"]=3,["stress"]=125,
            ["factor"]=1,["events"]=1,["limit"]=100
        };
        RoadProject.ServiceDetail Run(double area=1000)=>RoadProject.ServiceLife(s,730000,50,0,.5,area);
        Assert.Equal(10,Run().years,9);
        Assert.Equal(2,Run().damage);
        Assert.Equal(1.25,Run().rangeRatio);
        s["growth"]=.05;
        Assert.Equal(8+(10-Enumerable.Range(0,8).Sum(i=>Math.Pow(1.05,i)))/Math.Pow(1.05,8),Run().years,8);
        s["events"]=2;
        Assert.Equal(4,Run().damage);
        s["factor"]=.5;
        Assert.Equal(.5,Run().damage);
        Assert.True(Run(0).damage>1);
        Assert.Equal(120,RoadProject.ServiceLife(s,730000,0,0,.5,1000).years);
    }

    [Fact]
    public void ReviewUsesThreeAxlesInOneLaneAndPreservesTheDesignTruck()
    {
        var a=new Dictionary<string,double>
        {
            ["fc"]=35,["cracked"]=.45,["slab"]=.2,["web"]=.45,["girders"]=2,["lanes"]=1,
            ["firstGap"]=6,["rearGap"]=6,["front"]=100,["rear"]=50,["tandem"]=10,["tandemGap"]=1.2,
            ["lane"]=0,["impact"]=0,["deadFactor"]=1,["liveFactor"]=1
        };
        var p=new Dictionary<string,double>{{"track",1.5},{"edge",.75}};
        var s=new Dictionary<string,double>
        {
            ["wheelL"]=.25,["wheelW"]=.22,["dualGap"]=.06,["padL"]=.3,["padW"]=.32,["bedK"]=2500000,
            ["samples"]=2,["passes"]=2,["sweeps"]=2,["tol"]=.05,["panels"]=3,["skew"]=0,["radius"]=0,
            ["continuous"]=1,["slope"]=3,["years"]=50,["trucks"]=100,["growth"]=0,["cycles"]=2e6,
            ["stress"]=150,["factor"]=1,["events"]=1,["limit"]=120,["gap"]=9.144,["dynamic"]=.15
        };
        var shell=RoadProject.ShellSolve(s,a,p,3,.8,100,[-4,0,4]);
        shell.traffic=1825000;shell.punching=[.4,.4,.4];
        var bars=new RoadProject.BarSet(6,1,0,10,5,1,.6,1000,360,5,16,100,true);
        var beam=new RoadProject.BeamResult(4,0,0,bars,0);
        var load=new RoadProject.BearingLoad(0,0,false,0){steel=bars};
        var model=new RoadProject.BridgeStructure(bars,[beam,beam],[load,load,load],null!,100,1,true,true,40,.45,.2,.75,2);
        var seat=JsonSerializer.Deserialize<RoadProject.BridgeSupport>("{\"ratio\":1.2}")!;
        RoadProject.Endurance Run(Dictionary<string,double> inputs)=>
            RoadProject.ReviewLife(s,inputs,p,3,.8,model,shell,[seat,seat,seat]);
        var result=Run(a);
        Assert.Equal(JsonSerializer.Serialize(result),JsonSerializer.Serialize(Run(new(a){
            ["tandem"]=500,["lanes"]=2,["lane"]=30,["impact"]=.5,["rearGap"]=8})));
        Assert.False(result.within);
        Assert.Equal(1.2,result.peak);
        Assert.Equal(shell.cases*3,result.steps[^1].cases*5);
        Assert.InRange(result.steps[^1].balance,0,1e-5);
        Assert.NotEqual(result.steps[^1].details[0].damage,Run(new(a){["rear"]=100}).steps[^1].details[0].damage);
        Assert.False(s.ContainsKey("_fatigue"));
        s["transfer"]=1;s["order"]=2;s["cut"]=.6;s["local"]=10;
        foreach(int continuous in new[]{0,1})
        {
            s["continuous"]=continuous;
            shell=RoadProject.ShellSolve(s,a,p,3,.8,100,[-4,0,4]);
            shell.traffic=1825000;shell.punching=[.4,.4,.4];
            s["ends"]=3;s["transverse"]=1;s["faceEnd"]=continuous==1?5:4;
            var audit=Run(a);
            var tx=audit.transfer!;
            var ends=audit.ends!;
            Assert.Equal(3,ends.steps.Length);
            Assert.Equal(.4,ends.section.offset,12);
            Assert.Equal(ends.section.ea*.03,ends.section.ei,5);
            Assert.Equal(continuous==1?3:6,ends.steps[^1].peaks.Length);
            Assert.True(ends.steps[^1].nodes>ends.steps[0].nodes);
            Assert.All(ends.steps,z=>{
                Assert.Equal(audit.steps[^1].cases,z.cases);
                Assert.InRange(z.balance,0,1e-5);
                Assert.All(z.peaks,q=>Assert.Equal(RoadProject.ServiceLife(s,1825000,q[0]+q[1],0,.2,1000).damage,q[3],10));
            });
            var faces=ends.transverse!;
            Assert.False(faces.limited);
            s["faceEnd"]=6;s["wheel"]=1;
            var nested=Run(a).ends!.transverse!;
            s.Remove("wheel");
            Assert.Equal(new[]{4,5,6},nested.steps.Select(t=>t.divisions));
            var ref4=faces.steps.Single(t=>t.divisions==4);
            foreach(var (x,y) in ref4.peaks.Concat(ref4.pressure!).SelectMany(x=>x)
                .Zip(nested.steps[0].peaks.Concat(nested.steps[0].pressure!).SelectMany(x=>x)))
                Assert.Equal(x,y,6);
            Assert.All(nested.steps,t=>{Assert.Equal(ref4.cases,t.cases);Assert.InRange(t.balance,0,1e-5);});
            Assert.Equal(continuous==1?new[]{3,4,5}:new[]{2,3,4},faces.steps.Select(t=>t.divisions));
            Assert.All(faces.steps,t=>{
                Assert.InRange(t.balance,0,1e-5);
                Assert.Equal(ends.steps[^1].cases,t.cases);
                Assert.Equal(continuous==1?6:8,t.pressure!.Length);
                foreach(var pad in t.pressure!)
                {
                    Assert.Equal(.75,Math.Abs(pad[1]),8);
                    Assert.True(pad[4]<=pad[2]+1e-6 && pad[5]>=pad[3]-1e-6);
                    Assert.InRange(pad[6],pad[3]-pad[2]-1e-6,pad[5]-pad[4]+1e-6);
                }
            });
            Assert.Equal(20,tx.cuts.Length);
            Assert.Equal(20,tx.prior.Length);
            Assert.Equal(20,tx.vehicle.Length);
            Assert.InRange(shell.balance,0,1e-5);
            Assert.Equal(shell.contact!.local!.final.cuts!.rows[0][6],tx.cuts[0][3]);
            Assert.Equal(RoadProject.ServiceLife(s,1825000,tx.cuts[0][7],0,.2,1000).damage,tx.cuts[0][8],10);
        }
    }
}
