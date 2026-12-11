using System.Text;
using System.Text.Json.Nodes;
using Xunit;

namespace Lumora.Navisworks.Tests;

public class NavisCoreTests
{
    private static DocumentData Sample() => new(
        "Coordinacion.nwf",
        "2026",
        new[]
        {
            new ModelData("Estructura.ifc", @"C:\Lumora\Estructura.ifc", "Metros", 120, 80,
                new Dictionary<string, int> { ["IfcColumn"] = 30, ["IfcBeam"] = 50 }),
            new ModelData("MEP.nwc", @"C:\Lumora\MEP.nwc", "Metros", 40, 35,
                new Dictionary<string, int> { ["Ducto"] = 35 }),
        });

    [Fact]
    public void Parses_only_navisworks_messages()
    {
        var r = NavisProtocol.Parse("""{"type":"lumora.navisworks.append","id":"7","name":"a.ifc"}""");
        Assert.NotNull(r);
        Assert.Equal("append", r!.Action);
        Assert.Equal("a.ifc", NavisProtocol.Text(r, "name"));
        Assert.Null(NavisProtocol.Parse("""{"type":"lumora.civil3d.info","id":"1"}"""));
        Assert.Null(NavisProtocol.Parse("""{"type":"lumora.navisworks.","id":"1"}"""));
        Assert.Null(NavisProtocol.Parse("""{"type":"lumora.navisworks.info","id":1}"""));
        Assert.Null(NavisProtocol.Parse("not json"));
        Assert.Null(NavisProtocol.Parse("[]"));
    }

    [Fact]
    public void Replies_with_the_request_type_and_id()
    {
        var r = NavisProtocol.Parse("""{"type":"lumora.navisworks.hello","id":"x"}""")!;
        var ok = JsonNode.Parse(NavisProtocol.Ok(r, new { host = NavisProtocol.Host }))!;
        Assert.Equal("lumora.navisworks.hello.result", ok["type"]!.GetValue<string>());
        Assert.Equal("x", ok["id"]!.GetValue<string>());
        Assert.True(ok["ok"]!.GetValue<bool>());
        Assert.Equal("Navisworks", ok["result"]!["host"]!.GetValue<string>());
        var fail = JsonNode.Parse(NavisProtocol.Fail(r, "NO_DOCUMENT"))!;
        Assert.False(fail["ok"]!.GetValue<bool>());
        Assert.Equal("NO_DOCUMENT", fail["error"]!.GetValue<string>());
    }

    [Fact]
    public void Info_and_tables_summarise_the_federated_model()
    {
        var info = JsonNode.Parse(System.Text.Json.JsonSerializer.Serialize(NavisProtocol.Info(Sample())))!;
        Assert.Equal(115, info["elements"]!.GetValue<int>());
        Assert.Equal(2, info["details"]!["Modelos"]!.GetValue<int>());
        var tables = JsonNode.Parse(System.Text.Json.JsonSerializer.Serialize(NavisProtocol.Tables(Sample(), false)))!.AsArray();
        Assert.Equal("Modelos", tables[0]!["title"]!.GetValue<string>());
        Assert.Equal(2, tables[0]!["rows"]!.AsArray().Count);
        var categories = tables[1]!["rows"]!.AsArray();
        Assert.Equal(3, categories.Count);
        Assert.Equal("IfcBeam", categories[0]![1]!.GetValue<string>());
        var en = JsonNode.Parse(System.Text.Json.JsonSerializer.Serialize(NavisProtocol.Tables(Sample(), true)))!.AsArray();
        Assert.Equal("Categories", en[1]!["title"]!.GetValue<string>());
    }

    [Theory]
    [InlineData("modelo.ifc", true)]
    [InlineData("Torre.NWD", true)]
    [InlineData("planta.dwg", true)]
    [InlineData("escena.glb", false)]
    [InlineData("script.exe", false)]
    [InlineData("", false)]
    public void Only_appends_formats_navisworks_reads(string name, bool expected) =>
        Assert.Equal(expected, ModelFiles.IsAppendable(name));

    [Fact]
    public void Safe_names_drop_folders_and_reserved_characters()
    {
        Assert.Equal("modelo.ifc", ModelFiles.SafeName(@"..\..\Windows\modelo.ifc"));
        Assert.Equal("a_b.ifc", ModelFiles.SafeName("a:b.ifc"));
        Assert.Equal("modelo.ifc", ModelFiles.SafeName(".ifc"));
        Assert.True(ModelFiles.SafeName(new string('x', 300) + ".ifc").Length <= 120);
    }

    [Fact]
    public void Decodes_and_stores_models_inside_the_folder()
    {
        var folder = Path.Combine(Path.GetTempPath(), "lumora-nw-" + Guid.NewGuid());
        try
        {
            var bytes = ModelFiles.Decode(Convert.ToBase64String(Encoding.UTF8.GetBytes("ISO-10303-21;")));
            var path = ModelFiles.Store(folder, "../fuera/Estructura.ifc", bytes);
            Assert.Equal(Path.Combine(Path.GetFullPath(folder), "Estructura.ifc"), path);
            Assert.Equal("ISO-10303-21;", File.ReadAllText(path));
            ModelFiles.Store(folder, "Estructura.ifc", Encoding.UTF8.GetBytes("v2"));
            Assert.Equal("v2", File.ReadAllText(path));
            Assert.Equal("FORMAT_UNSUPPORTED",
                Assert.Throws<NavisException>(() => ModelFiles.Store(folder, "a.exe", bytes)).Code);
        }
        finally
        {
            if (Directory.Exists(folder)) Directory.Delete(folder, true);
        }
        Assert.Equal("INVALID_FILE", Assert.Throws<NavisException>(() => ModelFiles.Decode("@@@")).Code);
        Assert.Equal("INVALID_FILE", Assert.Throws<NavisException>(() => ModelFiles.Decode("")).Code);
    }

    [Theory]
    [InlineData(null, "http://127.0.0.1:4305/tools/navisworks/")]
    [InlineData("https://lumora.example/", "https://lumora.example/tools/navisworks/")]
    [InlineData("https://lumora.example/tools", "https://lumora.example/tools/navisworks/")]
    [InlineData("https://lumora.example/tools/navisworks?x=1", "https://lumora.example/tools/navisworks/")]
    [InlineData("http://lumora.example/", null)]
    [InlineData("https://user:pw@lumora.example/", null)]
    public void Resolves_the_panel_address(string? configured, string? expected) =>
        Assert.Equal(expected, PanelAddress.Resolve(configured)?.AbsoluteUri);
}
