using System.Text.Json;
using Lumora.Civil3D;
using Xunit;

public class RoadRiverTests
{
    [Fact]
    public void EnvelopeExcludesChecksAndRespectsTargetStation()
    {
        using var doc=JsonDocument.Parse("""
        {
          "blockage":15,
          "network":{"river":{"cases":[
            {"period":25,"blockage":20,"design":true},
            {"period":50,"blockage":65,"design":true,"pk":42},
            {"period":100,"blockage":100,"design":false}
          ]}},
          "hydro":{"idf":[
            {"period":25,"minutes":5,"rain":100},{"period":25,"minutes":20,"rain":50},
            {"period":50,"minutes":5,"rain":150},{"period":50,"minutes":20,"rain":75}
          ]},
          "crossings":[{"pk":42,"duration":10,"period":25},{"pk":99,"duration":10,"period":25}]
        }
        """);
        var w=doc.RootElement;
        var x=w.GetProperty("crossings");
        Assert.Equal(65,RoadProject.Obstruction(w,x[0]));
        Assert.Equal(20,RoadProject.Obstruction(w,x[1]));
        Assert.Equal(50,RoadProject.DesignPeriod(w,x[0]));
        Assert.Equal(50,RoadProject.DesignPeriod(w,x[1]));
    }
}
