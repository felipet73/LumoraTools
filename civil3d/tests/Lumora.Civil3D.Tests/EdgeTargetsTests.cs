using Lumora.Civil3D;
using Xunit;

public class EdgeTargetsTests
{
    record Target(string TargetType,string SubassemblyName,string DisplayName="");

    [Fact]
    public void SelectsOnlyTheFourLaneTargetsInTheActiveRegion()
    {
        Target[] inputs=[new("Surface","Lumora Izq"), new("Offset","Shoulder Right"),
            new("Elevation","Lumora Izq"), new("Offset","Lumora Der"),
            new("Offset","LaneLeft"), new("Profile","Carril Derecho")];
        var plan=EdgeTargets.Select(inputs,true);
        Assert.Equal(4,plan.Count);
        Assert.Same(inputs[2],plan.Single(x=>x.Left&&!x.Offset).Target);
        Assert.Same(inputs[3],plan.Single(x=>!x.Left&&x.Offset).Target);
        Assert.Equal(2,EdgeTargets.Select(inputs,false).Count);
        Assert.Throws<InvalidOperationException>(()=>EdgeTargets.Select(inputs.Take(5),true));
        Assert.Throws<InvalidOperationException>(()=>EdgeTargets.Select(inputs.Append(new("Elevation","Lane left")),true));
        inputs[2]=new("Elevation","Lumora Izq","Right");
        Assert.Throws<InvalidOperationException>(()=>EdgeTargets.Select(inputs,true));
    }

    [Fact]
    public void ChecksRebuiltOffsetsAndHeightsInDrawingUnits()
    {
        BankStation[] profiles=[new(0,100,99,4,4),new(10,101,100,5,5)];
        CrossSection At(double s,double d,double z) => new("1/1",s*1000,
            [new(-d*1000,new(0,0,z*1000)),new(d*1000,new(0,0,(z-1)*1000))],[]);
        CrossSection[] result=[At(0,4,101),At(5,4.5,101.5),At(10,5,102)];
        EdgeTargets.Verify(profiles,result,.001,1);
        result[1]=At(5,4.5,101.48);
        Assert.Throws<InvalidOperationException>(()=>EdgeTargets.Verify(profiles,result,.001,1));
        result[1]=At(5,4.47,101.5);
        Assert.Throws<InvalidOperationException>(()=>EdgeTargets.Verify(profiles,result,.001,1));
    }
}
