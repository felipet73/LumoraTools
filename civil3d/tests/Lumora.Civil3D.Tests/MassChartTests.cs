using System.Text.Json;
using Lumora.Civil3D;
using Xunit;

public class MassChartTests
{
    [Fact]
    public void RequiresDrawingAndBalancedStations()
    {
        var drawing = Guid.NewGuid();
        string Pack(bool complete = true, double balance = -2, int borrow = 2, int start = 100) =>
            JsonSerializer.Serialize(new {
                schema = "Lumora.Mass.1", drawing, corridor = "CORRIDOR/C1", revision = 1,
                hash = new string('a', 64), region = "1/1", complete, config = new { ratio = .8 },
                parts = new[] {
                    new { start = 0, end = 100, cut = 8, fill = 0, balance = 8d, pending = 0, cost = 32 },
                    new { start, end = 200, cut = 0, fill = 8, balance, pending = 0, cost = 40 }
                }, borrow, dump = 0, cost = 72
            });
        var chart = MassChart.Parse(Pack(), drawing);
        Assert.Equal(0xC1, chart.Handle);
        Assert.Equal(new MassPoint(200, -2), chart.Points.Last());
        Assert.Throws<InvalidDataException>(() => MassChart.Parse(Pack(), Guid.NewGuid()));
        foreach (var bad in new[] { Pack(false), Pack(balance: 2), Pack(borrow: 1), Pack(start: 101) })
            Assert.Throws<InvalidDataException>(() => MassChart.Parse(bad, drawing));
    }
}
