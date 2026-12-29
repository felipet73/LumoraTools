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


    internal static DrawingData Read(Document document, bool withGeometry, bool networksOnly=false)
    {
        var civilType = Type.GetType("Autodesk.Civil.ApplicationServices.CivilApplication, AeccDbMgd", false)
            ?? throw new CivilException("CIVIL_UNAVAILABLE");
        var civil = civilType.GetProperty("ActiveDocument", BindingFlags.Public | BindingFlags.Static)?.GetValue(null)
            ?? throw new CivilException("CIVIL_UNAVAILABLE");

        var db = document.Database;
        var items = new List<CivilItem>();
        var warnings = new List<string>();
        var unit = db.Insunits == UnitsValue.Undefined ? 1d :
            UnitsConverter.GetConversionFactor(db.Insunits, UnitsValue.Meters);
        var alignments = new List<AlignmentData>();
        var surfaces = new List<SurfaceData>();
        using (document.LockDocument())
        using (var tr = db.TransactionManager.StartOpenCloseTransaction())
        {
            if(!networksOnly) foreach (var id in Ids(Call(civil, "GetAlignmentIds")))
                alignments.Add(ReadAlignment(tr, id, withGeometry, unit, warnings));
            if (withGeometry)
            {
                void ReadParts(object? ids, string kind, string network = "")
                {
                    if (ids is null) warnings.Add($"{kind} · lectura no disponible");
                    foreach (var id in Ids(ids))
                    {
                        var handle = id.Handle.ToString();
                        try
                        {
                            var entity = tr.GetObject(id, OpenMode.ForRead);
                            var item = kind == "corridor" ? CivilGeometry.Corridor(entity, handle)
                                : CivilGeometry.NetworkPart(entity, handle, network, kind);
                            if (item is null) warnings.Add($"{kind} · {handle} · geometría no compatible");
                            else
                            {
                                items.Add(item);
                                if (kind == "corridor" && (item.Sections.Count < 2 || item.Sections.Any(s =>
                                    s.Station == null || s.Top.Count < 2 || s.Datum.Count < 2)))
                                    warnings.Add($"{item.Name} · revisar estaciones y enlaces Top / Datum");
                                if (kind == "corridor" && item.Sections.Any(s => s.Layers is null))
                                    warnings.Add($"{item.Name} · hay secciones sin áreas de formas codificadas. Revisa las capas.");
                            }
                        }
                        catch (System.Exception e) when (e is not OutOfMemoryException)
                        {
                            warnings.Add($"{kind} · {handle} · {e.GetType().Name}");
                        }
                    }
                }
                if(!networksOnly) ReadParts(Get(civil, "CorridorCollection") ?? Call(civil, "GetCorridorIds"), "corridor");
                foreach (var pressure in new[] { false, true })
                {
                    var ids = pressure ? PressureNetworks(civil) : Call(civil, "GetPipeNetworkIds");
                    if (ids is null)
                        warnings.Add(pressure ? "Redes a presión · API no disponible" : "Redes de gravedad · API no disponible");
                    foreach (var networkId in Ids(ids))
                    {
                        var net = tr.GetObject(networkId, OpenMode.ForRead);
                        var parent = $"{networkId.Handle} · {Get(net, "Name")}";
                        ReadParts(Call(net, "GetPipeIds"), pressure ? "pressure" : "pipe", parent);
                        if (!pressure) ReadParts(Call(net, "GetStructureIds"), "structure", parent);
                        else
                        {
                            ReadParts(Call(net, "GetFittingIds"), "fitting", parent);
                            ReadParts(Call(net, "GetAppurtenanceIds"), "accessory", parent);
                        }
                    }
                }
            }
            if(!networksOnly) foreach (var id in Ids(Call(civil, "GetSurfaceIds")))
                surfaces.Add(ReadSurface(tr.GetObject(id, OpenMode.ForRead), withGeometry) with { Handle = id.Handle.ToString() });
            tr.Commit();
        }
        return new DrawingData(
            Path.GetFileName(document.Name),
            "Civil 3D " + Acad.Version,
            UnitsName(db.Insunits),
            alignments,
            surfaces) { DrawingId = db.FingerprintGuid.ToString(), Items = items, Warnings = warnings };
    }

    private static object? PressureNetworks(object civil)
    {
        if (Call(civil, "GetPressurePipeNetworkIds") is { } ids) return ids;
        foreach (var ns in new[] { "ApplicationServices", "DatabaseServices" })
        {
            var ext = Type.GetType($"Autodesk.Civil.{ns}.CivilDocumentPressurePipesExtension, AeccPressurePipesMgd", false);
            var method = ext?.GetMethod("GetPressurePipeNetworkIds", [civil.GetType()]);
            try { if (method is not null) return method.Invoke(null, [civil]); }
            catch (TargetInvocationException) { return null; }
        }
        return null;
    }

    private static AlignmentData ReadAlignment(Transaction tr, ObjectId id, bool withGeometry,
                                               double unit, List<string> warnings)
    {
        var a = tr.GetObject(id, OpenMode.ForRead);
        var name = Get(a, "Name") as string ?? id.Handle.ToString();
        var start = Num(Get(a, "StartingStation")) ?? 0;
        var end = Num(Get(a, "EndingStation")) ?? 0;
        var ids = Ids(Call(a, "GetProfileIds")).ToList();
        var points = withGeometry ? CivilGeometry.Axis(a, start, end, unit) : [];
        var sections = new List<LongSection>();
        if (withGeometry && points.Count < 2) warnings.Add($"{name} · eje incompleto");
        if (withGeometry && Get(Get(a, "StationEquations"), "Count") is int n && n > 0)
            warnings.Add($"{name} · revisar ecuaciones de progresiva, se usan PK sin corregir");
        if (points.Count >= 2)
            foreach (var profileId in ids)
            {
                var profile = tr.GetObject(profileId, OpenMode.ForRead);
                var section = CivilGeometry.Section(profile, profileId.Handle.ToString(), start, end, unit);
                if (section is not null) sections.Add(section);
                else warnings.Add($"{name} · perfil {profileId.Handle} sin cobertura continua");
            }
        return new AlignmentData(name, Num(Get(a, "Length")) ?? 0, start, end, ids.Count, points)
            { Handle = id.Handle.ToString(), Sections = sections };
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
