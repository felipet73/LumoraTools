using Lumora.Civil3D;
using Xunit;

public class RoadDrainageTests
{
    [Fact]
    public void RiprapSIExampleAndTailwaterBounds()
    {
        double size=RoadProject.Stone(1.5,2.33,.5);
        Assert.InRange(size,.125,.135);
        Assert.Equal(size,RoadProject.Stone(1.5,2.33,0),8);
        Assert.Equal(.4*size,RoadProject.Stone(1.5,2.33,3),8);
    }
}
