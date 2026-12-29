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

    // The link order reported by Civil is not necessarily the transverse order.
    // Chain only edges with matching endpoints. Gaps split the longitudinal run.
    private static IReadOnlyList<SectionPoint> Chain(object assembly, string code, ref double? station)
    {
        var links = Each(Invoke(assembly, "GetLinksByCode", code)).ToList();
        if (links.Count == 0)
        {
            links = Each(Property(assembly, "AppliedSubassemblies"))
                .SelectMany(sub => Each(Property(sub, "Links")))
                .Where(link => Each(Property(link, "CorridorCodes"))
                    .Any(c => string.Equals(c.ToString(), code, StringComparison.OrdinalIgnoreCase))).ToList();
        }
        var edges = new List<(SectionPoint Start, SectionPoint End)>();
        foreach (var link in links)
        {
            SectionPoint? previous = null;
            foreach (var node in Each(Property(link, "CalculatedPoints")))
            {
                var soe = Property(node, "StationOffsetElevationToBaseline");
                var pk = Number(soe, "X") ?? Number(node, "Station") ?? station;
                var offset = Number(soe, "Y") ?? Number(node, "Offset");
                if (Point(Property(node, "XYZ")) is not { } xyz || pk is null || offset is null)
                    return [];
                station ??= pk;
                if (Math.Abs(pk.Value - station.Value) > 1e-4) return [];
                var next = new SectionPoint(offset.Value, xyz);
                if (previous is { } last)
                {
                    if (Math.Abs(last.Offset - next.Offset) < 1e-8) return [];
                    edges.Add(last.Offset < next.Offset ? (last, next) : (next, last));
                }
                previous = next;
            }
        }
        var path = new List<SectionPoint>();
        foreach (var (a,b) in edges.Distinct().OrderBy(e => e.Start.Offset))
        {
            if (path.Count == 0) path.Add(a);
            var q = path[^1];
            if (Math.Abs(a.Offset-q.Offset)>1e-5 || Math.Abs(a.XYZ.X-q.XYZ.X)>1e-5 ||
                Math.Abs(a.XYZ.Y-q.XYZ.Y)>1e-5 || Math.Abs(a.XYZ.Z-q.XYZ.Z)>1e-5)
                return [];
            path.Add(b);
        }
        return path;
    }

    // Some releases expose only the calculated links. Reconstruct one closed ring
    // in section coordinates, never an area projected onto the horizontal plane.
    private static double? ShapeArea(object shape)
    {
        if (Number(shape, "Area") is double area) return area;
        var edges = new List<(Point3 A, Point3 B)>();
        foreach (var link in Each(Property(shape, "CalculatedLinks") ?? Property(shape, "Links")))
        {
            Point3? from = null;
            foreach (var point in Each(Property(link, "CalculatedPoints")))
            {
                if (Point(Property(point, "StationOffsetElevationToBaseline")) is not { } p) return null;
                if (from is { } last) edges.Add((last, p));
                from = p;
            }
        }
        if (edges.Count < 3 || edges.Count > 1000) return null;
        static bool Near(Point3 a, Point3 b) =>
            Math.Abs(a.Y-b.Y) < 1e-6 && Math.Abs(a.Z-b.Z) < 1e-6 && Math.Abs(a.X-b.X) < 1e-4;
        var (origin, tail) = edges[0];
        edges.RemoveAt(0);
        double twice = 0;
        while (edges.Count > 0)
        {
            if (Near(origin, tail)) return null;
            var index = edges.FindIndex(e => Near(e.A,tail) || Near(e.B,tail));
            if (index < 0) return null;
            var (a, b) = edges[index];
            edges.RemoveAt(index);
            var next = Near(tail,a) ? b : a;
            twice += (tail.Y-origin.Y)*(next.Z-origin.Z) - (next.Y-origin.Y)*(tail.Z-origin.Z);
            tail = next;
        }
        return Near(origin,tail) ? Math.Abs(twice)/2 : null;
    }

    public static IReadOnlyList<LayerArea>? ReadLayers(object assembly)
    {
        var totals = new Dictionary<string, LayerArea>(StringComparer.OrdinalIgnoreCase);
        try
        {
            // Read each physical shape once. Secondary codes describe the same shape.
            var shapes = Property(assembly, "Shapes");
            var sources = shapes is not null ? new[] { assembly } : Each(Property(assembly, "AppliedSubassemblies"));
            foreach (var source in sources)
            {
                var collection = shapes ?? Property(source, "Shapes");
                if (collection is null) return null;
                foreach (var shape in Each(collection))
                {
                    var code = Each(Property(shape, "CorridorCodes")).Select(c => c.ToString()?.Trim())
                        .FirstOrDefault(c => !string.IsNullOrEmpty(c));
                    if (string.IsNullOrEmpty(code) || code.Length > 80 || code.Any(char.IsControl)
                        || ShapeArea(shape) is not double area || !double.IsFinite(area) || area <= 0) return null;
                    var prior = totals.GetValueOrDefault(code) ?? new LayerArea(code, 0, 0);
                    totals[code] = prior with { Area = prior.Area + area, Shapes = prior.Shapes + 1 };
                }
            }
            return totals.Count == 0 ? null : totals.Values.OrderBy(x => x.Code, StringComparer.OrdinalIgnoreCase).ToList();
        }
        catch (Exception ex) when (ex is not OutOfMemoryException)
        {
            // Missing material data must not suppress the feature lines or the solid.
            return null;
        }
    }

    private static void ReadSections(object baseline, int index, List<CrossSection> result)
    {
        int group = 0;
        foreach (var region in Each(Property(baseline, "BaselineRegions")))
        {
            string regionId = $"{index}/{++group}";
            foreach (var assembly in Each(Property(region, "AppliedAssemblies")))
            {
                double? station = Number(assembly, "Station");
                var top = Chain(assembly, "Top", ref station);
                var datum = Chain(assembly, "Datum", ref station);
                result.Add(new(regionId, station, top, datum) { Layers = ReadLayers(assembly) });
            }
        }
    }


    // One object per corridor, with independent feature lines for each baseline, code and side.
    public static CivilItem? Corridor(object corridor, string id)
    {
        var lines = new List<IReadOnlyList<Point3>>();
        var codes = new List<string>();
        var sections = new List<CrossSection>();
        int index = 0;
        foreach (var baseline in Each(Property(corridor, "Baselines")))
        {
            ReadSections(baseline, ++index, sections);
            var features = Property(baseline, "MainBaselineFeatureLines");
            var map = Property(features, "FeatureLineCollectionMap");
            if (map is null) continue;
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
        // Section-only corridors keep their open linework even if no volume can be formed.
        if (lines.Count == 0)
            foreach (var s in sections)
                foreach (var path in new[] {s.Top,s.Datum})
                    if (path.Count >= 2)
                    {
                        lines.Add(path.Select(p => p.XYZ).ToList());
                        codes.Add(path == s.Top ? "Top" : "Datum");
                    }
        return lines.Count == 0 ? null :
            new CivilItem("corridor", id, Property(corridor, "Name") as string ?? id, "", lines) { Codes = codes, Sections = sections };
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
