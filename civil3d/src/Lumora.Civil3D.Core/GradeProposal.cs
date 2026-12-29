using System.Text.Json;

namespace Lumora.Civil3D;

public record GradePoint(double Station, double Original, double Offset);
public record GradeProposal(MassChart Chart, List<GradePoint> Points, double Hours, double MaxSlope, double MaxChange)
{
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
        return result;
    }

    public void VerifyGrades(double[] z)
    {
        Check(z.Length == Points.Count);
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
        var current = sections.Where(s => s.Region == Chart.Region).ToArray();
        Check(current.Length == Points.Count && metresPerUnit > 0);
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
