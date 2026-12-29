using System.Collections;
using System.Reflection;

namespace Lumora.Civil3D;

/// <summary>Read evaluated Civil geometry, without loading Autodesk assemblies in the writer or tests.</summary>
public static class CivilGeometry
{
    private const int MaxStations = 2000;
    public static object? Property(object? target, string name)
    {
        try { return target?.GetType().GetProperty(name)?.GetValue(target); }
        catch (TargetInvocationException) { return null; }
    }

    public static object? Invoke(object target, string name, params object[] args)
    {
        var method = target.GetType().GetMethod(name, args.Select(x => x.GetType()).ToArray());
        try { return method?.Invoke(target, args); }
        catch (TargetInvocationException) { return null; }
    }

    private static IEnumerable<object> Each(object? collection) =>
        collection is IEnumerable values ? values.Cast<object>() : [];

    private static double? Number(object? x, string key) =>
        Property(x, key) is double v && double.IsFinite(v) ? v : null;

    private static Point3? Point(object? x) =>
        Number(x,"X") is { } a && Number(x,"Y") is { } b && Number(x,"Z") is { } c ? new(a,b,c) : null;

    private static IEnumerable<double> Stations(double start, double end, double unit)
    {
        if (end <= start) yield break;
        // A one metre target spacing, capped per object even in millimetre drawings.
        int count = (int)Math.Clamp(Math.Ceiling((end - start) * unit), 1, MaxStations);
        for (var i = 0; i <= count; i++)
            yield return i == count ? end : start + (end - start) * i / count;
    }

    public static List<StationPoint> Axis(object alignment, double start, double end, double unit)
    {
        var locate = alignment.GetType().GetMethods().FirstOrDefault(m =>
            m.Name == "PointLocation" && m.GetParameters().Length == 4);
        if (locate is null) return [];
        var points = new List<StationPoint>();
        foreach (var station in Stations(start, end, unit))
        {
            object[] args = [station, 0d, 0d, 0d];
            try { locate.Invoke(alignment, args); }
            catch (TargetInvocationException) { return []; }
            if (args[2] is not double x || args[3] is not double y || !double.IsFinite(x) || !double.IsFinite(y))
                return [];
            points.Add(new(station, x, y));
        }
        return points;
    }

    public static LongSection? Section(object profile, string id, double from, double to, double unit)
    {
        var a = Math.Max(from, Number(profile, "StartingStation") ?? from);
        var b = Math.Min(to, Number(profile, "EndingStation") ?? to);
        var values = new List<(double, double)>();
        foreach (var pk in Stations(a, b, unit))
        {
            if (Invoke(profile, "ElevationAt", pk) is not double z || !double.IsFinite(z)) return null;
            values.Add((pk, z));
        }
        string type = Property(profile, "ProfileType")?.ToString() ?? "";
        string kind = type == "EG" || type.Contains("Surface", StringComparison.OrdinalIgnoreCase) ? "surface" :
            type is "FG" or "Layout" or "Design" or "Offset" ? "grade" : "profile";
        return values.Count < 2 ? null : new(id, Property(profile, "Name") as string ?? id, kind, values);
    }

    // One object per corridor, with independent feature lines for each baseline, code and side.
    public static CivilItem? Corridor(object corridor, string id)
    {
        var lines = new List<IReadOnlyList<Point3>>();
        var codes = new List<string>();
        foreach (var baseline in Each(Property(corridor, "Baselines")))
        {
            var features = Property(baseline, "MainBaselineFeatureLines");
            var map = Property(features, "FeatureLineCollectionMap");
            if (map is null) return null;
            foreach (var group in Each(map))
            foreach (var line in Each(Property(group, "Value") ?? group))
            {
                var path = new List<Point3>();
                foreach (var sample in Each(Property(line, "FeatureLinePoints")))
                {
                    if (Point(Property(sample, "XYZ")) is not { } p) return null;
                    if (path.Count == 0 || path[^1] != p) path.Add(p);
                }
                if (path.Count < 2) continue;
                lines.Add(path);
                codes.Add((Property(line, "CodeName") ?? Property(group, "CodeName") ?? "").ToString()!);
            }
        }
        return lines.Count == 0 ? null :
            new CivilItem("corridor", id, Property(corridor, "Name") as string ?? id, "", lines) { Codes = codes };
    }

    public static CivilItem? NetworkPart(object part, string id, string network, string kind)
    {
        var name = Property(part, "Name") as string ?? id;
        double size = Number(part, "OuterDiameter") ?? Number(part, "OuterDiameterOrWidth")
            ?? Number(part, "InnerDiameterOrWidth") ?? Number(part, "InnerDiameter") ?? 0;
        size = Math.Max(size, 0);
        if (kind is "pipe" or "pressure")
        {
            if (Property(part, "IsCurve") is true || Property(part, "IsCurved") is true ||
                Property(part, "Curve2d")?.GetType().Name.Contains("Arc") == true) return null;
            if (Point(Property(part,"StartPoint")) is not { } a ||
                Point(Property(part,"EndPoint")) is not { } b || a == b) return null;
            string Connection(string side)
            {
                var endpoint = Property(part, side + "StructureId") ??
                    Property(Property(part, side + "Connection"), "ConnectedId");
                if (endpoint is null || Property(endpoint, "IsNull") is true) return "";
                return Property(endpoint,"Handle")?.ToString() ?? "";
            }
            return new(kind, id, name, network, [[a,b]], size, Connection("Start"), Connection("End"));
        }
        if (Point(Property(part,"Location") ?? Property(part,"Position")) is not { } pt) return null;
        if (kind == "structure" && Number(part, "RimElevation") is { } rim &&
            Number(part, "SumpElevation") is { } sump && rim > sump)
            return new(kind, id, name, network, [[pt with { Z = sump }, pt with { Z = rim }]], size);
        return new(kind, id, name, network, [[pt]], size);
    }
}
