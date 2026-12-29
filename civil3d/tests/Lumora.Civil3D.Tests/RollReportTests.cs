using System.Text.Json;
using System.Text.Json.Nodes;
using Lumora.Civil3D;
using Xunit;

public class RollReportTests
{
    [Fact]
    public void ChecksCurveGeometryAndTransitionBeforeCreatingEdgeProfiles()
    {
        var drawing=Guid.NewGuid();
        double Z(double s)=>100+s*.013;
        double[] pks=[0,1,15,29,50,100,150,171,185,199,200];
        var stations=pks.Select(pk=>{
            double outer=Math.Clamp(5*Math.Min(pk-15,185-pk)/35,-2,5), inner=-Math.Max(2,outer);
            return new[]{pk,inner,outer,Z(pk),Z(pk)+.0365*inner,Z(pk)+.0365*outer};
        });
        var doc=JsonSerializer.SerializeToNode(new {
            schema="Lumora.Mass.1",drawing,corridor="CORRIDOR/C1",revision=1,
            hash=new string('b',64),region="1/1",complete=true,borrow=0,dump=0,cost=40,
            config=new {ratio=1,grade=new {limit=.05,step=.05,slope=8,change=6,hours=10,locked=Array.Empty<int>(),
                nevi=new {speed=40,terrain=0,friction=.35,capture=2,outlets=Array.Empty<int>(),
                    roll=new {zone="plain",lanes=2,crown=2,minRun=0,ice=false}}}},
            parts=Enumerable.Range(0,4).Select(i=>new {start=50*i,end=50*i+50,cut=0,fill=0,balance=0,pending=0,cost=10,hours=1}),
            grade=new {noDump=0,hours=4,profile=Enumerable.Range(0,5).Select(i=>new {pk=50*i,@base=Z(50*i),z=Z(50*i),dz=0}),
                nevi=new {speed=40,flow=.1,capacity=1,required=50,issues=Array.Empty<string>(),curves=Array.Empty<object>(),
                    roll=new {stations,applied=true,left=3.65,right=3.65,crown=2,cap=8,drain=Array.Empty<int>(),
                        curves=new[]{new {pc=50,pt=150,side=1,radius=180,minimum=1600/31.75,e=5,run=35,
                            f=1600d/127/180-.05,limit=.17,speedLimit=Math.Sqrt(127*180*.22),begin=1,end=199,zeroIn=15,zeroOut=185}}}}
            }
        })!;
        var proposal=GradeProposal.Parse(doc.ToJsonString(),drawing);
        var sections=Enumerable.Range(0,5).Select(i=>{
            double s=i*50, t=Math.Clamp(s-50,0,100)/180, d=Math.Max(0,s-150);
            SectionPoint P(double o)=>new(o,new((180+o)*Math.Cos(t)-180-d*Math.Sin(t),
                Math.Min(s,50)+(180+o)*Math.Sin(t)+d*Math.Cos(t),Z(s)-.02*Math.Abs(o)));
            return new CrossSection("1/1",s,[P(-3.65),P(0),P(3.65)],[]);
        }).ToArray();
        proposal.VerifySections(sections,1);
        Assert.Equal(Z(100)+.1825,proposal.Roll!.Edges[5].Right,5);
        sections[2]=sections[2] with {Top=sections[1].Top};
        Assert.Throws<InvalidDataException>(()=>proposal.VerifySections(sections,1));
        var r=doc["grade"]!["nevi"]!["roll"]!;
        r["stations"]![2]![5]=0;
        Assert.Throws<InvalidDataException>(()=>GradeProposal.Parse(doc.ToJsonString(),drawing));
        r["stations"]![2]![5]=Z(15);
        r["curves"]![0]!["run"]=10;
        Assert.Throws<InvalidDataException>(()=>GradeProposal.Parse(doc.ToJsonString(),drawing));
    }
}
