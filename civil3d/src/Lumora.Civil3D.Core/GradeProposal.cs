using System.Text.Json;

namespace Lumora.Civil3D;

public record GradePoint(double Station, double Original, double Offset);
public record GradeProposal(MassChart Chart, List<GradePoint> Points, double Hours, double MaxSlope, double MaxChange)
{
    public Dictionary<int,double> Curves { get; } = new();
    public string? Terrain {get;private set;}
    public RoadProject? Project {get; private set;}
    public RollReport? Roll { get; private set; }
    public SightReport? Visibility { get; private set; }
    public bool HasRoadChecks { get; private set; }

    private static void Check(bool valid)
    {
        if (!valid) throw new InvalidDataException("Revisa las secciones, restricciones y revisión de la rasante.");
    }

    public static GradeProposal Parse(string json, Guid drawing)
    {
        var chart = MassChart.Parse(json, drawing);
        using var file = JsonDocument.Parse(json);
        var root = file.RootElement;
        var grade = root.GetProperty("grade");
        var config = root.GetProperty("config").GetProperty("grade");
        var limit = config.GetProperty("limit").GetDouble();
        var step = config.GetProperty("step").GetDouble();
        var slope = config.GetProperty("slope").GetDouble();
        var change = config.GetProperty("change").GetDouble();
        var locked = config.GetProperty("locked").EnumerateArray().Select(x => x.GetInt32()).ToHashSet();
        double hours = root.GetProperty("parts").EnumerateArray().Sum(x => x.GetProperty("hours").GetDouble());
        var capacity = config.GetProperty("hours").GetDouble();
        Check(step >= .01 && limit >= step && limit <= 5 && slope is > 0 and <= 100 && change is > 0 and <= 200);
        Check(hours >= 0 && hours <= capacity + 1e-8 && double.IsFinite(capacity)
            && Math.Abs(hours - grade.GetProperty("hours").GetDouble()) < 1e-6 && grade.GetProperty("noDump").GetDouble() == 0);
        if (config.TryGetProperty("window", out var window))
            Check(capacity <= window.GetProperty("hours").GetDouble());
        var points = new List<GradePoint>();
        foreach (var p in grade.GetProperty("profile").EnumerateArray())
        {
            int i = points.Count;
            double station = p.GetProperty("pk").GetDouble(), original = p.GetProperty("base").GetDouble();
            double dz = p.GetProperty("dz").GetDouble();
            Check(i < chart.Points.Count && station == chart.Points[i].Station && Math.Abs(dz) <= limit + 1e-8
                && Math.Abs(dz - Math.Round(dz / step) * step) < 1e-7
                && Math.Abs(original + dz - p.GetProperty("z").GetDouble()) < 1e-6);
            if (i == 0 || i == chart.Points.Count - 1 || locked.Contains(i)) Check(dz == 0);
            points.Add(new(station, original, dz));
        }
        Check(points.Count == chart.Points.Count && points.Count is >= 3 and <= 101);
        var result = new GradeProposal(chart, points, hours, slope, change);
        result.VerifyGrades(points.Select(p => p.Original + p.Offset).ToArray());
        if (config.TryGetProperty("nevi",out var criteria))
        {
            var report=grade.GetProperty("nevi");
            result.VerifyRoad(criteria,report,locked);
            if (criteria.TryGetProperty("roll",out _)) result.Roll=new RollReport(criteria,report,result);
            else Check(!report.TryGetProperty("roll",out _));
            Check((result.Roll?.Alignment!=null)==grade.TryGetProperty("alignment", out var selection));
            if (result.Roll?.Alignment is { } axis)
                Check(selection.GetProperty("selected").GetInt32()==axis.Option);
            if(criteria.TryGetProperty("roll",out var bank) && bank.TryGetProperty("alignment",out var axisSpec)
                && axisSpec.TryGetProperty("project",out var project))
                result.Project=new RoadProject(project,report,root.GetProperty("parts"),chart.Cost,criteria);
            else Check(!report.TryGetProperty("project",out _));
            if(result.Project?.TerrainChecks.Count>0) result.Terrain=root.GetProperty("terrain").GetString();
            if (criteria.TryGetProperty("sight",out _))
                result.Visibility=SightReport.Parse(root,drawing,true);
            else Check(!report.TryGetProperty("sight",out _));
        }
        else Check(!grade.TryGetProperty("nevi",out _));
        return result;
    }

    // NEVI-12 2A.204-10..12. Reconstruct the tangent changes and sight envelope independently.
    internal void VerifyRoad(JsonElement criteria, JsonElement report, HashSet<int> locked)
    {
        double Value(JsonElement e,string key) => e.GetProperty(key).GetDouble();
        int v = criteria.GetProperty("speed").GetInt32(), terrain = criteria.GetProperty("terrain").GetInt32();
        Check(v is >=20 and <=90 && v%10 == 0 && terrain is >=0 and <=3 && Value(report,"speed")==v);
        int row = v/10-2;
        double max = v switch {
            <= 40 => new double[]{8,9,10,v==40 ? 10 : 12}[terrain],
            <= 60 => 8, <= 80 => 7, _ => 6
        };
        var slopes = Points.Zip(Points.Skip(1),(a,b) =>
            100*(b.Original+b.Offset-a.Original-a.Offset)/(b.Station-a.Station)).ToArray();
        double peak = slopes.Max(x=>Math.Abs(x));
        var friction = Value(criteria,"friction")-peak/100;
        bool coupled=criteria.TryGetProperty("roll",out var bank)&&bank.TryGetProperty("alignment",out var alignment)
            &&alignment.TryGetProperty("project",out var spec)&&spec.TryGetProperty("works",out var w)&&w.TryGetProperty("network",out _);
        Check(peak<=max+1e-7 && friction>0 && report.GetProperty("issues").GetArrayLength()==0 &&
            (coupled || Value(report,"capacity")>=Value(report,"flow")) && Value(report,"flow")>0);
        double distance = Math.Max(new double[]{20,35,50,65,85,105,130,160}[row],.278*v*2.5+v*v/(254*friction));
        Check(Math.Abs(distance-Value(report,"required"))<1e-5);
        bool spatial=criteria.TryGetProperty("sight",out var settings);
        double eye=spatial?Value(settings,"eye"):1.08, target=spatial?Value(settings,"target"):.60;
        var curves = report.GetProperty("curves").EnumerateArray().ToArray();
        double previous = Points[0].Station;
        for (int i=1; i<slopes.Length; i++)
        {
            double a=slopes[i-1], b=slopes[i], delta=b-a;
            if (Math.Abs(delta)<=1e-7) continue;
            Check(!locked.Contains(i) && Curves.Count<curves.Length);
            var c=curves[Curves.Count];
            var minK = delta<0 ? new double[]{.6,1.9,3.8,6.4,11,17,26,39}[row] :
                                 new double[]{3,6,9,13,18,23,30,38}[row];
            var envelope = delta<0 ? Math.Pow(Math.Sqrt(eye)+Math.Sqrt(target),2) :
                .60+distance*Math.Tan(Math.PI/180);
            double length=Value(c,"length"), pk=Points[i].Station;
            Check(Value(c,"index")==i && Math.Abs(Value(c,"g1")-a)<1e-6 && Math.Abs(Value(c,"g2")-b)<1e-6 &&
                length+1e-7>=Math.Abs(delta)*Math.Max(minK,distance*distance/(200*envelope)) &&
                pk-length/2>=previous-1e-7 && pk+length/2<=Points[^1].Station+1e-7 &&
                Math.Abs(Value(c,"start")-pk+length/2)<1e-6 && Math.Abs(Value(c,"end")-pk-length/2)<1e-6);
            if (a<0 && b>0)
            {
                double low = pk-length/2-length*a/delta;
                Check(criteria.GetProperty("outlets").EnumerateArray().Any(x=>
                    x.GetDouble()>=Points[0].Station && x.GetDouble()<=Points[^1].Station &&
                    Math.Abs(x.GetDouble()-low)<=Value(criteria,"capture")));
            }
            Curves.Add(i,length);
            previous=pk+length/2;
        }
        Check(curves.Length==Curves.Count);
        HasRoadChecks=true;
    }

    public IEnumerable<(double Station,double Elevation)> Checkpoints(double[] z)
    {
        foreach (var (i,length) in Curves)
        {
            double pk=Points[i].Station;
            double a=(z[i]-z[i-1])/(pk-Points[i-1].Station), b=(z[i+1]-z[i])/(Points[i+1].Station-pk);
            yield return (pk-length/2,z[i]-a*length/2);
            yield return (pk,z[i]+(b-a)*length/8);
            yield return (pk+length/2,z[i]+b*length/2);
        }
    }

    public void VerifyGrades(double[] z)
    {
        Check(z.Length == Points.Count);
        if (HasRoadChecks)
        {
            var offset=z[0]-Points[0].Original;
            for (int i=1;i<z.Length;i++)
                Check(Math.Abs(z[i]-Points[i].Original-Points[i].Offset-offset)<1e-5);
        }
        double? prior = null;
        for (int i = 1; i < z.Length; i++)
        {
            var grade = 100 * (z[i] - z[i-1]) / (Points[i].Station - Points[i-1].Station);
            Check(Math.Abs(grade) <= MaxSlope + 1e-7 &&
                (prior == null || Math.Abs(grade - prior.Value) <= MaxChange + 1e-7));
            prior = grade;
        }
    }

    public void VerifySections(IReadOnlyList<CrossSection> sections, double metresPerUnit)
    {
        Visibility?.VerifySections(sections,metresPerUnit);
        var current = sections.Where(s => s.Region == Chart.Region).ToArray();
        Check(current.Length == Points.Count && metresPerUnit > 0);
        Roll?.VerifySections(current,metresPerUnit);
        for (int i = 0; i < current.Length; i++)
        {
            var s = current[i];
            Check(s.Station is double station && Math.Abs(station * metresPerUnit - Points[i].Station) < 1e-5);
            double? z = null;
            for (int j = 1; j < s.Top.Count; j++)
            {
                var a = s.Top[j-1];
                var b = s.Top[j];
                if (a.Offset > 0 || b.Offset < 0 || b.Offset <= a.Offset) continue;
                z = a.XYZ.Z - a.Offset * (b.XYZ.Z - a.XYZ.Z) / (b.Offset - a.Offset);
                break;
            }
            Check(z.HasValue && Math.Abs(z.Value * metresPerUnit - Points[i].Original) < .001);
        }
    }
}
