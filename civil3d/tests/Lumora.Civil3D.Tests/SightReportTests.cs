using System.Text.Json;
using System.Text.Json.Nodes;
using Lumora.Civil3D;
using Xunit;

public class SightReportTests
{
    [Fact]
    public void ChecksBothDirectionsAndRotatedStationCoordinatesBeforeLayout()
    {
        var drawing=Guid.NewGuid();
        var config=new {grade=new {nevi=new {sight=new {lane=1,spacing=10,eye=1.08,target=.6}}}};
        var rays=new[]{0,10,20,10}.Select((pk,i)=>new {
            pk, to=i<2 ? 20 : 0, partial=pk==10,covered=true,
            a=new[]{(double)pk,i<2 ? -1 : 1,1.08},
            b=new[]{i<2 ? 20d : 0,i<2 ? -1 : 1,.6}
        });
        var sight=new {origin=new[]{100,200,50},axis=new[]{0,1},rays,blocked=0,partial=2,missing=0};
        var profile=new[]{0,10,20}.Select(pk=>new {pk,@base=50});
        var root=JsonSerializer.SerializeToNode(new {
            schema="Lumora.Mass.1",drawing,config,region="1/1",revision=2,corridor="CORRIDOR/C1",
            grade=new {profile,nevi=new {required=20,sight}}
        })!;
        SightReport Read(bool clear) => SightReport.Parse(JsonSerializer.SerializeToElement(root),drawing,clear);
        var report=Read(true);
        Assert.Equal(193,report.Handle);
        Assert.Equal(101d,report.Rays[0].Eye.X);
        Assert.Equal(220d,report.Rays[2].Eye.Y);
        var sections=new[]{0,10,20}.Select(pk=>new CrossSection("1/1",pk*1000,
            [new(-2000,new(98000,200000+pk*1000,50000)),new(2000,new(102000,200000+pk*1000,50000))],[])).ToArray();
        report.VerifySections(sections,.001);
        Assert.Throws<InvalidDataException>(()=>report.VerifySections(sections,1));
        var r=root["grade"]!["nevi"]!["sight"]!;
        r["rays"]![0]!["hit"]=JsonSerializer.SerializeToNode(new[]{10d,-1,.84});
        r["rays"]![0]!["obstacle"]="BIM · Pantalla";
        Assert.Throws<InvalidDataException>(()=>Read(false));
        r["blocked"]=1;
        Assert.Equal("BIM · Pantalla",Read(false).Rays[0].Obstacle);
        Assert.Throws<InvalidDataException>(()=>Read(true));
        r["rays"]![3]!["pk"]=2;
        Assert.Throws<InvalidDataException>(()=>Read(false));
    }
}
