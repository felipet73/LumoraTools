using System.Text.Json;
using Lumora.Civil3D;
using Xunit;

public class RoadProjectTests
{
    private static RoadProject Read(double price = 2, bool avoid = false, string use = "acquire", double total = 165)
    {
        var spec = new
        {
            parcels = new[] { new { id = "A", use, price, improvements = 10 } },
            avoid, maxVelocity = 3, paving = 25, ditch = 8, protection = 3, utility = 20,
            @fixed = 0, contingency = 10
        };
        var costs = new
        {
            earth = 100, paving = 0, drainage = 0, protection = 0, acquisition = 30,
            utilities = 20, @fixed = 0, contingency = 15
        };
        var project = new
        {
            costs, fs = (double?)null, uncovered = 0, capacities = new[] { 2, 2 }, velocities = new[] { 1, 1 },
            lots = new[] { new { id = "A", use, cost = 30, area = 10 } },
            hits = new[] { new { id = "NETWORK/B", index = 0 } },
            frame = new { origin = new[] { 10, 20, 5 }, x = new[] { 1, 0 }, y = new[] { 0, 1 } },
            source = new[] { new { id = "NETWORK/B", civil = true, radius = .5, a = new[] { 0, 0, 0 }, b = new[] { 2, 0, 0 } } },
            parts = new[] { new { costs, paved = 0, channel = 0, slope = 0, land = 30 } }
        };
        var report = new { warnings = Array.Empty<string>(), flow = 1, project };
        return new RoadProject(JsonSerializer.SerializeToElement(spec), JsonSerializer.SerializeToElement(report),
            JsonSerializer.SerializeToElement(new[] { new { cost = 165 } }), total);
    }

    [Fact]
    public void ChecksApprovalAgainstLandPriceExclusionsAndTotal()
    {
        Assert.Equal(30d, Read().Acquisition);
        Assert.Throws<InvalidDataException>(() => Read(price: 3));
        Assert.Throws<InvalidDataException>(() => Read(avoid: true));
        Assert.Throws<InvalidDataException>(() => Read(use: "protected"));
        Assert.Throws<InvalidDataException>(() => Read(total: 165.01));
    }

    [Fact]
    public void ChecksLiveNetworkIncludingElevationAndDiameter()
    {
        var proposal = Read();
        CivilItem Pipe(double z) => new("pipe", "B", "T", "", [[new(10, 20, 5), new(12, 20, z)]], 1);
        proposal.VerifyNetworks([Pipe(5)], 1);
        Assert.Throws<InvalidDataException>(() => proposal.VerifyNetworks([Pipe(5.02)], 1));
        Assert.Throws<InvalidDataException>(() => proposal.VerifyNetworks([Pipe(5) with { Diameter = 2 }], 1));
        Assert.Throws<InvalidDataException>(() => proposal.VerifyNetworks([], 1));
    }
}
