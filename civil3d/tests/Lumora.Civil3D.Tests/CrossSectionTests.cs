using System.Xml.Linq;
using System.Text.Json;
using Lumora.Civil3D;
using Xunit;

public class CrossSectionTests
{
    // Synthetic applied assemblies. Deliberately reverse the order and direction of the half links.
    private sealed class Applied(double pk, double width, double z, bool missing)
    {
        public IEnumerable<object> GetLinksByCode(string code)
        {
            if (missing && code == "Datum") return [];
            object Sample(double offset)
            {
                double height = z + (code=="Top" ? .4 : 0);
                return new { StationOffsetElevationToBaseline=new Point3(pk,offset,height),
                    XYZ = new Point3(785321.1+offset,9978123.65+pk-1000,height) };
            }
            return [
                new { CalculatedPoints=new[] {Sample(width),Sample(0)} },
                new { CalculatedPoints=new[] {Sample(-width),Sample(0)} }
            ];
        }
    }

    public static DrawingData Pilot(int revision, bool missing=false)
    {
        var width = revision == 1 ? 3 : 4;
        var corridor=new {
            Name="Corredor Norte",
            Baselines=new[] {new {
                BaselineRegions=new[] {new {
                    AppliedAssemblies=new [] {new Applied(1000,width,2809,false),
                        new Applied(1010,width,2810,missing),new Applied(1020,width,2811,false)}
                }}
            }}
        };
        Point3 P(double x,double y,double z) => new(785321.1-y,9978123.65+x,2810+z);
        var a=P(-1,-6,0); var b=P(21,-6,0); var c=P(21,6,0); var d=P(-1,6,0);
        var ground=new SurfaceData("Terreno existente","TinSurface",4,264,264,2810,2810,null,null,
            [(a,b,c),(a,c,d)]) { Handle="T1" };
        CivilItem Pipe(string id,string name,double z) =>
            new("pipe",id,name,"Red 1",[[P(10,-5,z),P(10,5,z)]],.2);
        return new DrawingData("Corredor.dwg","2027","m",[],[ground])
        {
            DrawingId="98446bb4-2932-460a-82ca-6b45a14fc16f",
            Items=[CivilGeometry.Corridor(corridor,"C1")!,Pipe("P1","Cruce",.2),Pipe("P2","Profundo",-1.8)]
        };
    }

    [Fact]
    public void OrdersSectionsAndConvertsEveryOrdinate()
    {
        var model = Pilot(1);
        var sections = model.Items[0].Sections;
        Assert.Equal(3,sections.Count);
        Assert.Equal(1010,sections[1].Station);
        Assert.Equal(new double[] {-3,0,3}, sections[1].Top.Select(p=>p.Offset));
        Assert.Equal(2810,sections[1].Datum[0].XYZ.Z);
        var xml = XDocument.Parse(LandXmlWriter.Write(model with {Units="mm"},DateTime.UnixEpoch));
        var item=xml.Descendants(xml.Root!.Name.Namespace+"Property").First(e=>(string?)e.Attribute("label")=="item");
        using var json=JsonDocument.Parse(item.Attribute("value")!.Value);
        var mid=json.RootElement.GetProperty("sections")[1];
        Assert.Equal(1.01,mid.GetProperty("pk").GetDouble(),8);
        Assert.Equal(-.003,mid.GetProperty("datum")[0][0].GetDouble(),8);
        Assert.Equal(2.8104,mid.GetProperty("top")[0][3].GetDouble(),8);
    }

    [Fact]
    public void PreservesGapBetweenValidSections()
    {
        var sections=Pilot(2,true).Items[0].Sections;
        Assert.Empty(sections[1].Datum);
        Assert.Equal(3,sections[1].Top.Count);
        Assert.Equal(3,sections[2].Datum.Count);
    }
}
