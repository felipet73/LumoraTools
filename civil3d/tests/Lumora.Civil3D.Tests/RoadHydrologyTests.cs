using System.Text.Json;
using Lumora.Civil3D;
using Xunit;

public class RoadHydrologyTests
{
    [Fact]
    public void InterpolatesByReturnPeriodAndRefusesExtrapolation()
    {
        var h=JsonSerializer.SerializeToElement(new {idf=new[]{
            new{period=10,minutes=20,rain=60},new{period=10,minutes=5,rain=135}}});
        Assert.Equal(90,RoadProject.Rain(h,10,10),7);
        Assert.ThrowsAny<Exception>(()=>RoadProject.Rain(h,10,21));
        Assert.ThrowsAny<Exception>(()=>RoadProject.Rain(h,25,10));
    }

    [Fact]
    public void ReproducesHEC14NoncohesiveExample()
    {
        Assert.InRange(RoadProject.Scour(.457,.764,.02,.914,1,1.87*1.87,30),1.13,1.15);
    }
}

