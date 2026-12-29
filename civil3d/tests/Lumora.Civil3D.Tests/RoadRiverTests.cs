using System.Text.Json;
using Lumora.Civil3D;
using Xunit;

public class RoadRiverTests
{
    [Fact]
    public void BridgeOptionsRespectWidthStationsAndScourBeforeCost()
    {
        using var doc=JsonDocument.Parse("""
        {"span":10,"pk":0,"across":12,"bridge":true,"cases":[{},{}],
          "search":{"sizes":2,"increment":6,"maxPiers":2,"diameter":1,"maxBay":9,"deckRate":13500,
          "pierCost":26000,"pool":120,"d50":12,"load":0.2,"porosity":0.38,"reach":18,
          "erodible":2,"degradation":0.2,"scourLimit":2.35}}
        """);
        var options=RoadProject.BridgeOptions(doc.RootElement,2.5,[20]);
        Assert.Equal(4,options.Count);
        Assert.Equal(2,RoadProject.BridgeOptions(doc.RootElement,2.5,[7]).Count);
        var last=options[^1];
        Assert.Equal(14d/3,last.Bay,8);
        Assert.Equal(268000,last.Cost);
        Assert.Equal(14,Enumerable.Range(0,24).Sum(j=>last.Opening((j-11.5)*2.5,2.5)*2.5),8);
        foreach(var row in options)row.Scour=2.4;
        last.Scour=2.25;
        Assert.Same(last,options.MinBy(a=>a.Rank));
        last.Edge=true;
        Assert.False(last.Ok);
    }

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
