using System.Text.Json;
using System.Xml.Linq;
using Lumora.Civil3D;
using Xunit;

public class CivilCoreTests
{
    private static DrawingData Sample() => new(
        "Via Norte.dwg",
        "Civil 3D 26.0",
        "m",
        [
            new AlignmentData("Eje principal", 1250.5, 0, 1250.5, 2,
                [new StationPoint(0, 500000, 9800000), new StationPoint(625.25, 500400, 9800480), new StationPoint(1250.5, 500900, 9800700)]),
        ],
        [
            new SurfaceData("Terreno natural", "TinSurface", 4, 100, 101.5, 2780.2, 2795.8, null, null,
                [(new Point3(0, 0, 1), new Point3(10, 0, 2), new Point3(0, 10, 3)), (new Point3(10, 0, 2), new Point3(10, 10, 4), new Point3(0, 10, 3))]),
            new SurfaceData("Volumen subrasante", "TinVolumeSurface", 0, null, null, null, null, 350.25, 120.5, []),
        ]);

    [Fact]
    public void ParsesOnlyCivilMessages()
    {
        var request = CivilProtocol.Parse("""{"type":"lumora.civil3d.export","id":"7","format":"landxml"}""");
        Assert.NotNull(request);
        Assert.Equal("export", request!.Action);
        Assert.Equal("landxml", CivilProtocol.Text(request, "format"));
        Assert.Null(CivilProtocol.Parse("""{"type":"lumora.project.info","id":"1"}"""));
        Assert.Null(CivilProtocol.Parse("""{"type":"lumora.civil3d.info","id":1}"""));
        Assert.Null(CivilProtocol.Parse("no es json"));
    }

    [Fact]
    public void RepliesKeepTypeAndId()
    {
        var request = CivilProtocol.Parse("""{"type":"lumora.civil3d.info","id":"a1"}""")!;
        using var ok = JsonDocument.Parse(CivilProtocol.Ok(request, CivilProtocol.Info(Sample())));
        Assert.Equal("lumora.civil3d.info.result", ok.RootElement.GetProperty("type").GetString());
        Assert.Equal("a1", ok.RootElement.GetProperty("id").GetString());
        var result = ok.RootElement.GetProperty("result");
        Assert.Equal("Civil3D", result.GetProperty("host").GetString());
        Assert.Equal(3, result.GetProperty("elements").GetInt32());
        using var fail = JsonDocument.Parse(CivilProtocol.Fail(request, "NO_DOCUMENT"));
        Assert.False(fail.RootElement.GetProperty("ok").GetBoolean());
        Assert.Equal("NO_DOCUMENT", fail.RootElement.GetProperty("error").GetString());
    }

    [Fact]
    public void TablesIncludeCutAndFill()
    {
        var json = JsonSerializer.Serialize(CivilProtocol.Tables(Sample(), en: false));
        using var doc = JsonDocument.Parse(json);
        var tables = doc.RootElement;
        Assert.Equal(3, tables.GetArrayLength());
        Assert.Equal("Alineamientos", tables[0].GetProperty("title").GetString());
        Assert.Equal("1+250.500", tables[0].GetProperty("rows")[0][3].GetString());
        Assert.Equal(1, tables[1].GetProperty("rows").GetArrayLength());
        var volume = tables[2].GetProperty("rows")[0];
        Assert.Equal(350.25, volume[1].GetDouble());
        Assert.Equal(-229.75, volume[3].GetDouble());
    }

    [Theory]
    [InlineData(0, "0+000.000")]
    [InlineData(1250.5, "1+250.500")]
    [InlineData(999.9996, "1+000.000")]
    [InlineData(-20, "-0+020.000")]
    public void FormatsStations(double station, string text) => Assert.Equal(text, CivilProtocol.Station(station));

    [Fact]
    public void MillimetreDrawingKeepsSourceAndScalesAreasAndStations()
    {
        var data = Sample();
        data = data with { Units = "mm", DrawingId = "source", Surfaces = [data.Surfaces[0] with { Handle = "A1" }] };
        var doc = XDocument.Parse(LandXmlWriter.Write(data, DateTime.UnixEpoch));
        XNamespace ns = doc.Root!.Name.Namespace;
        Assert.Equal("source", doc.Descendants(ns + "Property").Single().Attribute("value")!.Value);
        Assert.Equal("A1", doc.Descendants(ns + "Surface").Single().Attribute("oID")!.Value);
        Assert.Equal("0 0.01 0.002", doc.Descendants(ns + "P").ElementAt(1).Value);
        Assert.Equal("0.0001", doc.Descendants(ns + "Definition").Single().Attribute("area2DSurf")!.Value);
        Assert.Equal("9800 500", doc.Descendants(ns + "Start").First().Value);
        Assert.Equal("0.62525", doc.Descendants(ns + "Line").Last().Attribute("staStart")!.Value);
        Assert.Throws<InvalidDataException>(() => LandXmlWriter.Write(data with { Units = "Undefined" }, DateTime.UnixEpoch));
    }

    [Fact]
    public void WritesLandXml()
    {
        var xml = LandXmlWriter.Write(Sample(), new DateTime(2026, 5, 1, 9, 30, 0));
        var doc = XDocument.Parse(xml);
        XNamespace ns = "http://www.landxml.org/schema/LandXML-1.2";
        Assert.Equal("1.2", doc.Root!.Attribute("version")!.Value);
        Assert.Equal("meter", doc.Root.Element(ns + "Units")!.Element(ns + "Metric")!.Attribute("linearUnit")!.Value);
        var surface = doc.Descendants(ns + "Surface").Single();
        Assert.Equal("Terreno natural", surface.Attribute("name")!.Value);
        var points = surface.Descendants(ns + "P").ToList();
        Assert.Equal(4, points.Count);
        Assert.Equal("0 10 2", points[1].Value);
        Assert.Equal(["1 2 3", "2 4 3"], surface.Descendants(ns + "F").Select(f => f.Value).ToList());
        var lines = doc.Descendants(ns + "Alignment").Single().Descendants(ns + "Line").ToList();
        Assert.Equal(2, lines.Count);
        Assert.Equal("9800000 500000", lines[0].Element(ns + "Start")!.Value);
    }

    [Theory]
    [InlineData(null, "http://127.0.0.1:4305/tools/civil3d/")]
    [InlineData("https://app.lumoranet.test", "https://app.lumoranet.test/tools/civil3d/")]
    [InlineData("https://app.lumoranet.test/tools/", "https://app.lumoranet.test/tools/civil3d/")]
    [InlineData("https://app.lumoranet.test/tools/civil3d?x=1#y", "https://app.lumoranet.test/tools/civil3d/")]
    public void ResolvesPanelAddress(string? configured, string expected) =>
        Assert.Equal(expected, PanelAddress.Resolve(configured)!.AbsoluteUri);

    [Theory]
    [InlineData("http://example.com/tools/")]
    [InlineData("ftp://app.lumoranet.test/")]
    [InlineData("https://user:pw@app.lumoranet.test/")]
    public void RejectsUnsafeAddresses(string configured) => Assert.Null(PanelAddress.Resolve(configured));
}
