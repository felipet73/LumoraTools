using System.Text.Json;
using Lumora.Civil3D;
using Xunit;

public class RoadWorksTests
{
    private static RoadProject Read(double strength=20, bool repeat=false, double charge=30)
    {
        var spec = new
        {
            works = new { wallAbove=0, meshCost=3, shear=strength, crossings=Array.Empty<object>() },
            parcels=Array.Empty<object>(), fs=1.5, gamma=20, cohesion=10, slip=2, ru=0, phi=0,
            avoid=false, maxVelocity=3, paving=25, ditch=8, protection=1, utility=20, @fixed=0, contingency=0
        };
        var costs = new { earth=100, paving=0, drainage=0, protection=10+charge, acquisition=0,
            utilities=0, @fixed=0, contingency=0 };
        var treatment = new { index=0, side=-1, kind="mesh", cost=charge, area=10, length=2, height=2,
            initial=.5, fs=1.5, checks=new[]{new[]{1,2}},path=new[]{new[]{0,0,0},new[]{2,0,0}} };
        var project = new
        {
            costs, fs=.5, critical=new {hv=1,height=2,pk=0,side=-1}, uncovered=0,
            capacities=new[]{2,2}, velocities=new[]{1,1},
            lots=Array.Empty<object>(), hits=Array.Empty<object>(), source=Array.Empty<object>(),
            frame=new { origin=new[]{10,20,5}, x=new[]{1,0}, y=new[]{0,1} },
            works=new { pipes=0, walls=0, stabilization=charge, failed=Array.Empty<double>(),
                culverts=Array.Empty<object>(), treatments=repeat?new[]{treatment,treatment}:new[]{treatment} },
            parts=new[]{new { costs,paved=0,channel=0,slope=10,land=0 }}
        };
        var report=new { warnings=Array.Empty<string>(), flow=1, project };
        return new RoadProject(JsonSerializer.SerializeToElement(spec), JsonSerializer.SerializeToElement(report),
            JsonSerializer.SerializeToElement(new[]{new {start=0,end=2,cost=110+charge}}),110+charge);
    }

    [Fact]
    public void ConfirmsStabilizationAndTransformsTheGuideToDrawingCoordinates()
    {
        var project=Read();
        Assert.Equal(30d,project.WorksCost);
        Assert.Equal(new Point3(12,20,5), Assert.Single(project.Guides).Points[1]);
    }

    [Fact]
    public void RejectsWeakDuplicatedOrRepricedSupport()
    {
        Assert.Throws<InvalidDataException>(()=>Read(strength:10));
        Assert.Throws<InvalidDataException>(()=>Read(repeat:true));
        Assert.Throws<InvalidDataException>(()=>Read(charge:15));
    }
}
