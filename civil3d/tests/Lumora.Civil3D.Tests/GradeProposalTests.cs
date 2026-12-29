using System.Text.Json;
using System.Text.Json.Nodes;
using Lumora.Civil3D;
using Xunit;

public class GradeProposalTests
{
    [Fact]
    public void RejectsDifferentGeometryLockedPviSlopeAndSchedule()
    {
        var drawing = Guid.NewGuid();
        string Pack(double hours=8, int[]? locked=null, double slope=15) =>
            JsonSerializer.Serialize(new {
                schema="Lumora.Mass.1", drawing, corridor="CORRIDOR/C1", revision=1,
                hash=new string('b',64), region="1/1", complete=true, borrow=0, dump=0, cost=30,
                config=new { ratio=1, grade=new { limit=.3,step=.05,slope,change=6,hours,locked=locked??[] } },
                parts=new[] {
                    new {start=0,end=10,cut=5,fill=0,balance=5,pending=0,cost=10,hours=2},
                    new {start=10,end=20,cut=0,fill=5,balance=0,pending=0,cost=20,hours=3}
                },
                grade=new { noDump=0,hours=5,profile=new[] {
                    new {pk=0,@base=100,z=100d,dz=0d},
                    new {pk=10,@base=101,z=100.75,dz=-.25},
                    new {pk=20,@base=102,z=102d,dz=0d}
                }}
            });
        var data=JsonNode.Parse(Pack())!;
        var config=data["config"]!["grade"]!;
        config["nevi"]=JsonSerializer.SerializeToNode(new { speed=40,terrain=0,friction=.35 });
        var report=data["grade"]!;
        var profile=report["profile"]!;
        profile[1]!["base"]=100.4;
        profile[1]!["dz"]=0;
        profile[1]!["z"]=100.4;
        profile[2]!["base"]=100.6;
        profile[2]!["z"]=100.6;
        report["nevi"]=JsonSerializer.SerializeToNode(new {
            speed=40,required=50,flow=.15,capacity=.37,issues=Array.Empty<string>(),
            curves=new[]{new {index=1,start=6.2,end=13.8,length=7.6,g1=4,g2=2}}
        });
        var road=GradeProposal.Parse(data.ToJsonString(),drawing);
        Assert.Equal(100.381,road.Checkpoints([100,100.4,100.6]).ElementAt(1).Elevation,6);
        Assert.Throws<InvalidDataException>(()=>road.VerifyGrades([100,100.401,100.6]));
        report["nevi"]!["curves"]![0]!["length"]=6;
        Assert.Throws<InvalidDataException>(()=>GradeProposal.Parse(data.ToJsonString(),drawing));
        var result=GradeProposal.Parse(Pack(),drawing);
        var sections=Enumerable.Range(0,3).Select(i => new CrossSection("1/1",10000*i,
            [new(-1,new(0,0,(100+i)*1000-10)),new(1,new(0,0,(100+i)*1000+10))],[])).ToArray();
        result.VerifySections(sections,.001);
        Assert.Throws<InvalidDataException>(()=>result.VerifySections(sections,1));
        Assert.Throws<InvalidDataException>(()=>result.VerifyGrades([100,103,102]));
        foreach(var wrong in new[]{Pack(4),Pack(locked:[1]),Pack(slope:12)})
            Assert.Throws<InvalidDataException>(()=>GradeProposal.Parse(wrong,drawing));
    }
}
