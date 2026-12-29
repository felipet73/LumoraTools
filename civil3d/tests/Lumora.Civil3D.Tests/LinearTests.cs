using System.Xml.Linq;
using Lumora.Civil3D;
using Xunit;

public class LinearTests
{
    // Civil API substitutes: exercise the actual late-bound paths, including missing samples.
    public class Axis
    {
        public void PointLocation(double pk, double offset, ref double x, ref double y)
        {
            x = 785321.1 + offset;
            y = 9978123.65 + pk - 1000;
        }
    }

    public class Profile(int revision)
    {
        public string Name => "Rasante avenida";
        public string ProfileType => "FG";
        public double StartingStation => 1000;
        public double EndingStation => 1060;
        public double ElevationAt(double pk) =>
            revision == 0 && pk == 1030 ? throw new ArgumentException() :
            2810 + .02*(pk - 1000) + (revision-1)*.25;
    }

    public static DrawingData Pilot(int revision)
    {
        Point3 P(double x, double y, double z) => new(785321.1-y, 9978123.65+x, 2810+z);
        var axis = CivilGeometry.Axis(new Axis(), 1000, 1060, 1);
        var grade = CivilGeometry.Section(new Profile(revision),"B1",1000,1060,1)!;
        var surface = new LongSection("B2","Terreno natural","surface",[(1000,-.2+2810),(1025,2810.9),(1060,2810.6)]);
        var a = new AlignmentData("Avenida",60,1000,1060,2,axis) {Handle="A1", Sections=[grade,surface]};
        var corridor = new
        {
            Name = "Corredor avenida",
            Baselines = new[] { new { MainBaselineFeatureLines = new { FeatureLineCollectionMap =
                new[] { new[] { -1,1 }.Select(side => new { CodeName = "ETW",
                    FeatureLinePoints = axis.Select(pt => new { XYZ = P(pt.Station-1000,
                        side*(3+revision*.5), (pt.Station-1000)*.02 + .25*(revision-1)) }) }) } } } }
        };
        var pipe = new { Name = "Colector", OuterDiameter = .4, StartPoint=P(0,-2,-1), EndPoint=P(60,-2,-1.5-revision*.1),
            StartStructureId = new {Handle="D1"}, EndStructureId = new {Handle="D2"} };
        var pressure = new { Name="Agua potable", OuterDiameter=.15, StartPoint=P(0,2,-.7), EndPoint=P(60,2,-.9) };
        object Node(int x) => new { Name = "Pozo "+x, Location=P(x,-2,0), RimElevation=2810d,
            SumpElevation = x==0 ? 2808.8 : 2808.3-revision*.1, OuterDiameterOrWidth=1.1 };
        return new DrawingData("Avenida.dwg","2027","m",[a],[])
        {
            DrawingId="d732ce28-bbc2-466a-ad42-e059ebf0cea3",
            Items = [
                CivilGeometry.Corridor(corridor,"C1")!,
                CivilGeometry.NetworkPart(pipe,"E1","Saneamiento","pipe")!,
                CivilGeometry.NetworkPart(Node(0),"D1","Saneamiento","structure")!,
                CivilGeometry.NetworkPart(Node(60),"D2","Saneamiento","structure")!,
                CivilGeometry.NetworkPart(pressure,"E2","Agua","pressure")!,
                CivilGeometry.NetworkPart(new { Name="Válvula",Position=P(60,2,-.9) },"D3","Agua","accessory")!
            ]
        };
    }

    [Fact]
    public void PreservesProfileStationsAndTopology()
    {
        var pilot = Pilot(1);
        var doc = XDocument.Parse(LandXmlWriter.Write(pilot, DateTime.UnixEpoch));
        XNamespace ns = doc.Root!.Name.Namespace;
        Assert.Equal("A1",doc.Descendants(ns+"Alignment").Single().Attribute("oID")!.Value);
        Assert.Equal(60,doc.Descendants(ns+"Line").Count());
        Assert.Equal(2,doc.Descendants(ns+"ProfSurf").Count());
        Assert.Equal("Lumora.grade",doc.Descendants(ns+"ProfSurf").First().Attribute("desc")!.Value);
        Assert.Equal(6,doc.Descendants(ns+"Property").Count(x=>x.Attribute("label")?.Value=="item"));
        Assert.Equal(2,pilot.Items[0].Paths.Count);
        Assert.Equal("D1",pilot.Items[1].Start);
        Assert.Equal("D2",pilot.Items[1].End);
        Assert.Equal(2,pilot.Items[2].Paths[0].Count);
    }

    [Fact]
    public void MissingSamplesAndArcsCannotBecomeStraightPipes()
    {
        Assert.Null(CivilGeometry.Section(new Profile(0),"P",1000,1060,1));
        Assert.Empty(CivilGeometry.Axis(new object(),0,80,1));
        Assert.Null(CivilGeometry.Corridor(new object(),"C"));
        Assert.Null(CivilGeometry.NetworkPart(new {IsCurve=true,StartPoint=new Point3(0,0,0),
            EndPoint=new Point3(10,0,0)},"P","N","pipe"));
        Assert.Equal(2001,CivilGeometry.Axis(new Axis(),1000,10000,1).Count);
    }

    [Fact]
    public void NetworkOnlyAndMillimetres()
    {
        var data = Pilot(1) with { Alignments=[], Units="mm", Warnings=["sin perfil"] };
        var doc = XDocument.Parse(LandXmlWriter.Write(data, DateTime.UnixEpoch));
        var rows = doc.Descendants(doc.Root!.Name.Namespace+"Property").ToList();
        Assert.Contains(rows,r=>r.Attribute("value")!.Value.Contains("\"diameter\":0.0004"));
        Assert.Contains(rows,r=>r.Attribute("value")!.Value=="sin perfil");
    }
}
