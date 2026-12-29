using System.Text.Json;
using System.Xml.Linq;
using Lumora.Civil3D;
using Xunit;

public class LayerTests
{
    public static DrawingData Pilot(int rev)
    {
        var data = CrossSectionTests.Pilot(rev);
        double width = rev == 1 ? 6 : 8;
        object Shape(string code, double depth) =>
            new { CorridorCodes = new[] { code, "Roadway" }, Area = width * depth };
        var sections = data.Items[0].Sections.Select(section => section with {
            Layers = CivilGeometry.ReadLayers(new {
                AppliedSubassemblies = new[] {
                    new { Shapes = new[] { Shape("Base", .075), Shape("Pave1", .05) } },
                    new { Shapes = new[] { Shape("Base", .075), Shape("Subbase", .20) } }
                }
            })
        }).ToList();
        return data with {
            DrawingId = "81a81f61-41db-41ed-a480-76e2b5c94fab",
            Items = [data.Items[0] with { Sections = sections }, ..data.Items.Skip(1)]
        };
    }

    [Fact]
    public void OneAreaPerShapeAndSquaredUnits()
    {
        var model = Pilot(1);
        var layers = model.Items[0].Sections[0].Layers!;
        Assert.Equal(3, layers.Count);
        Assert.Equal(2, layers[0].Shapes);
        Assert.Equal(.9, layers[0].Area, 8);
        var doc = XDocument.Parse(LandXmlWriter.Write(model with { Units = "mm" }, DateTime.UnixEpoch));
        var element = doc.Descendants(doc.Root!.Name.Namespace+"Property").First(x => (string?)x.Attribute("label")=="item");
        using var json = JsonDocument.Parse(element.Attribute("value")!.Value);
        Assert.Equal(.0000009, json.RootElement.GetProperty("sections")[0].GetProperty("layers")[0].GetProperty("area").GetDouble(), 12);
    }

    [Fact]
    public void ChainReversedLinksAndKeepUncodedAreasPending()
    {
        object Point(double y, double z) => new { StationOffsetElevationToBaseline = new Point3(1100, y, z) };
        var a=Point(-1,8); var b=Point(1,8); var c=Point(1,8.5); var d=Point(-1,8.5);
        object Edge(object x,object y) => new { CalculatedPoints=new[] { x,y } };
        object Source(object[] links) => new { Shapes = new[] { new { CorridorCodes=new[]{"Base"}, CalculatedLinks=links } } };
        Assert.Equal(1, CivilGeometry.ReadLayers(Source([Edge(a,b), Edge(d,c), Edge(a,d), Edge(b,c)]))![0].Area);
        Assert.Null(CivilGeometry.ReadLayers(Source([Edge(a,b), Edge(d,c), Edge(a,d)])));
        Assert.Null(CivilGeometry.ReadLayers(new { Shapes=new[] { new { CorridorCodes=Array.Empty<string>(),Area=2d } } }));
    }

    [Fact]
    public void ExportsAssemblyMaterialsAlongsideLinework()
    {
        var assembly = new { Station = 10d, Shapes = new[] { new { Area = 3d, CorridorCodes = new[] {"Base"} } } };
        var line = new { FeatureLinePoints = new[] {new {XYZ=new Point3(0,1,2)},new {XYZ=new Point3(2,1,2)}} };
        var corridor = new { Baselines = new[] { new {
            BaselineRegions=new[] { new { AppliedAssemblies=new[] { assembly } } },
            MainBaselineFeatureLines=new {FeatureLineCollectionMap=new[] { new[] {line} }}
        }} };
        Assert.Equal(3, CivilGeometry.Corridor(corridor,"C1")!.Sections.Single().Layers!.Single().Area);
    }
}
