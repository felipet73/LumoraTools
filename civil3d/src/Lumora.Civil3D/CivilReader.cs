using System.Collections;
using System.IO;
using System.Reflection;
using Autodesk.AutoCAD.ApplicationServices;
using Autodesk.AutoCAD.DatabaseServices;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;

namespace Lumora.Civil3D;

/// <summary>
/// Reads alignments and surfaces of the active drawing through the Civil 3D API.
/// The Civil assemblies (AeccDbMgd) are not on NuGet, so their members are reached by
/// reflection at run time; any member missing in a Civil version just leaves that value empty.
/// </summary>
internal static class CivilReader
{
    private const int MaxTriangles = 250_000;
    private const int MaxStations = 2_000;

    internal static DrawingData Read(Document document, bool withGeometry)
    {
        var civilType = Type.GetType("Autodesk.Civil.ApplicationServices.CivilApplication, AeccDbMgd", false)
            ?? throw new CivilException("CIVIL_UNAVAILABLE");
        var civil = civilType.GetProperty("ActiveDocument", BindingFlags.Public | BindingFlags.Static)?.GetValue(null)
            ?? throw new CivilException("CIVIL_UNAVAILABLE");

        var db = document.Database;
        var alignments = new List<AlignmentData>();
        var surfaces = new List<SurfaceData>();
        using (document.LockDocument())
        using (var tr = db.TransactionManager.StartOpenCloseTransaction())
        {
            foreach (var id in Ids(Call(civil, "GetAlignmentIds")))
                alignments.Add(ReadAlignment(tr.GetObject(id, OpenMode.ForRead), withGeometry));
            foreach (var id in Ids(Call(civil, "GetSurfaceIds")))
                surfaces.Add(ReadSurface(tr.GetObject(id, OpenMode.ForRead), withGeometry) with { Handle = id.Handle.ToString() });
            tr.Commit();
        }
        return new DrawingData(
            Path.GetFileName(document.Name),
            "Civil 3D " + Acad.Version,
            UnitsName(db.Insunits),
            alignments,
            surfaces) { DrawingId = db.FingerprintGuid.ToString() };
    }

    private static AlignmentData ReadAlignment(object a, bool withGeometry)
    {
        var start = Num(Get(a, "StartingStation")) ?? 0;
        var end = Num(Get(a, "EndingStation")) ?? 0;
        var profiles = Get(Call(a, "GetProfileIds"), "Count") is int n ? n : 0;
        var points = new List<StationPoint>();
        var locate = withGeometry
            ? a.GetType().GetMethods().FirstOrDefault(m => m.Name == "PointLocation" && m.GetParameters().Length == 4)
            : null;
        if (locate is not null && end > start)
        {
            var step = Math.Max(1.0, (end - start) / MaxStations);
            for (var station = start; ; station = Math.Min(end, station + step))
            {
                var args = new object[] { station, 0.0, 0.0, 0.0 };
                try
                {
                    locate.Invoke(a, args);
                    points.Add(new StationPoint(station, (double)args[2], (double)args[3]));
                }
                catch (TargetInvocationException)
                {
                    // Stations outside the geometry (equations, gaps) are skipped.
                }
                if (station >= end) break;
            }
        }
        return new AlignmentData(Get(a, "Name") as string ?? "", Num(Get(a, "Length")) ?? 0, start, end, profiles, points);
    }

    private static SurfaceData ReadSurface(object s, bool withGeometry)
    {
        var kind = s.GetType().Name;
        var general = Call(s, "GetGeneralProperties");
        var terrain = Call(s, "GetTerrainProperties");
        double? cut = null, fill = null;
        if (kind.Contains("Volume", StringComparison.Ordinal))
        {
            var volume = Call(s, "GetVolumeProperties");
            cut = Num(Get(volume, "UnadjustedCutVolume"));
            fill = Num(Get(volume, "UnadjustedFillVolume"));
        }
        var triangles = new List<(Point3, Point3, Point3)>();
        if (withGeometry && kind == "TinSurface")
        {
            if (Call(s, "GetTriangles", false) is not IEnumerable all)
                throw new CivilException("CIVIL_TIN_INVALID");
            foreach (var t in all)
            {
                var a = P(Get(Get(t, "Vertex1"), "Location"));
                var b = P(Get(Get(t, "Vertex2"), "Location"));
                var c = P(Get(Get(t, "Vertex3"), "Location"));
                if (triangles.Count >= MaxTriangles) throw new CivilException("CIVIL_TIN_LIMIT");
                if (a is not { } pa || b is not { } pb || c is not { } pc)
                    throw new CivilException("CIVIL_TIN_INVALID");
                triangles.Add((pa, pb, pc));
            }
        }
        return new SurfaceData(
            Get(s, "Name") as string ?? "",
            kind,
            Get(general, "NumberOfPoints") is int points ? points : 0,
            Num(Get(terrain, "SurfaceArea2D")),
            Num(Get(terrain, "SurfaceArea3D")),
            Num(Get(general, "MinimumElevation")),
            Num(Get(general, "MaximumElevation")),
            cut,
            fill,
            triangles);
    }

    private static IEnumerable<ObjectId> Ids(object? collection) =>
        collection is IEnumerable items ? items.OfType<ObjectId>() : [];

    private static object? Get(object? target, string property)
    {
        try
        {
            return target?.GetType().GetProperty(property)?.GetValue(target);
        }
        catch (TargetInvocationException)
        {
            return null;
        }
    }

    private static object? Call(object? target, string method, params object[] args)
    {
        if (target is null) return null;
        var found = target.GetType().GetMethods()
            .FirstOrDefault(m => m.Name == method && m.GetParameters().Length == args.Length);
        try
        {
            return found?.Invoke(target, args);
        }
        catch (TargetInvocationException)
        {
            return null;
        }
    }

    private static double? Num(object? value) => value switch
    {
        double d => d,
        float f => f,
        int i => i,
        _ => null,
    };

    private static Point3? P(object? point) =>
        Num(Get(point, "X")) is { } x && Num(Get(point, "Y")) is { } y && Num(Get(point, "Z")) is { } z
            ? new Point3(x, y, z)
            : null;

    private static string UnitsName(UnitsValue units) => units switch
    {
        UnitsValue.Meters => "m",
        UnitsValue.Millimeters => "mm",
        UnitsValue.Centimeters => "cm",
        UnitsValue.Feet => "pies",
        UnitsValue.Inches => "pulgadas",
        _ => units.ToString(),
    };
}

internal sealed class CivilException(string code) : Exception(code)
{
    internal string Code { get; } = code;
}
