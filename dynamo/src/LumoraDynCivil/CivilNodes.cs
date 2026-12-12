using System.Collections;
using System.Globalization;
using Autodesk.DesignScript.Runtime;
using Autodesk.AutoCAD.DatabaseServices;
using Acad = Autodesk.AutoCAD.ApplicationServices.Core.Application;
using AcadDocument = Autodesk.AutoCAD.ApplicationServices.Document;

namespace LumoraDynCivil;

internal static class Host
{
    internal static AcadDocument Document()
    {
        var doc = Acad.DocumentManager.MdiActiveDocument ?? throw new InvalidOperationException("Lumora · NO_CIVIL_DOCUMENT");
        if (Acad.Version.Major != 26) throw new InvalidOperationException("Lumora · CIVIL_2027_REQUIRED");
        return doc;
    }
    internal static object CivilDocument() => Type.GetType("Autodesk.Civil.ApplicationServices.CivilApplication, AeccDbMgd", false)?
        .GetProperty("ActiveDocument")?.GetValue(null) ?? throw new InvalidOperationException("Lumora · CIVIL_UNAVAILABLE");
    internal static object? Property(object? value, string name) => value?.GetType().GetProperty(name)?.GetValue(value);
    internal static object? Call(object value, string name) => value.GetType().GetMethod(name, Type.EmptyTypes)?.Invoke(value, null);
    internal static double? Number(object? value, string name)
    {
        var n = Property(value, name);
        if (n is null) return null;
        var result = Convert.ToDouble(n, CultureInfo.InvariantCulture);
        return double.IsFinite(result) ? result : throw new InvalidOperationException("Lumora · NON_FINITE_CIVIL_VALUE");
    }
    internal static Dictionary<string, object?>[] List(string method, int limit)
    {
        if (limit is < 1 or > 10000) throw new ArgumentOutOfRangeException(nameof(limit));
        var doc = Document();
        var ids = Call(CivilDocument(), method) as IEnumerable ?? throw new InvalidOperationException("Lumora · CIVIL_API_UNAVAILABLE");
        var result = new List<Dictionary<string, object?>>();
        using (doc.LockDocument())
        using (var transaction = doc.Database.TransactionManager.StartOpenCloseTransaction())
        {
            foreach (ObjectId id in ids)
            {
                if (result.Count >= limit) throw new InvalidOperationException("Lumora · LIMIT_EXCEEDED: aumenta el límite explícitamente.");
                var item = transaction.GetObject(id, OpenMode.ForRead);
                result.Add(new() { ["handle"] = item.Handle.ToString(), ["name"] = Property(item, "Name"), ["type"] = item.GetType().Name });
            }
        }
        return result.ToArray();
    }
    internal static T Read<T>(string handle, string type, Func<DBObject, string, T> read)
    {
        var doc = Document();
        if (!long.TryParse(handle, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out var number) || number <= 0)
            throw new ArgumentException("Lumora · INVALID_HANDLE");
        using (doc.LockDocument())
        using (var transaction = doc.Database.TransactionManager.StartOpenCloseTransaction())
        {
            var id = doc.Database.GetObjectId(false, new Handle(number), 0);
            var value = transaction.GetObject(id, OpenMode.ForRead);
            var valid = false;
            for (var t = value.GetType(); t is not null; t = t.BaseType)
                valid |= t.FullName == "Autodesk.Civil.DatabaseServices." + type;
            if (!valid) throw new ArgumentException("Lumora · WRONG_CIVIL_OBJECT_TYPE");
            return read(value, doc.Database.Insunits.ToString());
        }
    }
}
public static class Drawing
{
    /// <summary>Información del dibujo activo y sus unidades, sin exportar rutas locales.</summary>
    [MultiReturn(new[] { "Name", "DocumentKey", "Version", "DrawingUnits" })]
    public static Dictionary<string, object> Current()
    {
        var doc = Host.Document(); _ = Host.CivilDocument();
        return new() { ["Name"] = Path.GetFileName(doc.Name), ["DocumentKey"] = doc.Database.FingerprintGuid, ["Version"] = Acad.Version.ToString(), ["DrawingUnits"] = doc.Database.Insunits.ToString() };
    }
}
public static class Alignments
{
    /// <summary>Lista nombres y handles del dibujo activo. No devuelve DBObjects con una transacción cerrada.</summary>
    public static Dictionary<string, object?>[] List(int limit = 1000) => Host.List("GetAlignmentIds", limit);
    /// <summary>Longitud y PK expresados en las unidades del dibujo.</summary>
    [MultiReturn(new[] { "Name", "Length", "StartingStation", "EndingStation", "DrawingUnits" })]
    public static Dictionary<string, object?> Properties(string handle) => Host.Read(handle, "Alignment", (item, units) => new Dictionary<string, object?> {
        ["Name"] = Host.Property(item, "Name"), ["Length"] = Host.Number(item, "Length"),
        ["StartingStation"] = Host.Number(item, "StartingStation"), ["EndingStation"] = Host.Number(item, "EndingStation"), ["DrawingUnits"] = units });
    /// <summary>Obtiene coordenadas del alineamiento por PK y desfase. Usa la API de Civil, incluidas sus ecuaciones.</summary>
    [MultiReturn(new[] { "Easting", "Northing", "DrawingUnits" })]
    public static Dictionary<string, object?> PointAtStation(string handle, double station, double offset = 0)
    {
        if (!double.IsFinite(station) || !double.IsFinite(offset)) throw new ArgumentException("Lumora · NON_FINITE_INPUT");
        return Host.Read(handle, "Alignment", (item, units) => {
            var method = item.GetType().GetMethods().FirstOrDefault(m => m.Name == "PointLocation" && m.GetParameters().Length == 4)
                ?? throw new InvalidOperationException("Lumora · POINT_LOCATION_UNAVAILABLE");
            var args = new object[] { station, offset, 0.0, 0.0 };
            method.Invoke(item, args);
            return new Dictionary<string, object?> { ["Easting"] = args[2], ["Northing"] = args[3], ["DrawingUnits"] = units };
        });
    }
}
public static class Surfaces
{
    public static Dictionary<string, object?>[] List(int limit = 1000) => Host.List("GetSurfaceIds", limit);
    /// <summary>Áreas y volúmenes usan unidades del dibujo al cuadrado y al cubo; null significa no disponible.</summary>
    [MultiReturn(new[] { "Name", "Type", "Area2D", "Area3D", "MinimumElevation", "MaximumElevation", "Cut", "Fill", "DrawingUnits" })]
    public static Dictionary<string, object?> Properties(string handle) => Host.Read(handle, "Surface", (item, units) => {
        var general = Host.Call(item, "GetGeneralProperties");
        var terrain = item.GetType().Name.Contains("Volume", StringComparison.Ordinal) ? null : Host.Call(item, "GetTerrainProperties");
        var volume = item.GetType().Name.Contains("Volume", StringComparison.Ordinal) ? Host.Call(item, "GetVolumeProperties") : null;
        return new Dictionary<string, object?> { ["Name"] = Host.Property(item, "Name"), ["Type"] = item.GetType().Name,
            ["Area2D"] = Host.Number(terrain, "SurfaceArea2D"), ["Area3D"] = Host.Number(terrain, "SurfaceArea3D"),
            ["MinimumElevation"] = Host.Number(general, "MinimumElevation"), ["MaximumElevation"] = Host.Number(general, "MaximumElevation"),
            ["Cut"] = Host.Number(volume, "UnadjustedCutVolume"), ["Fill"] = Host.Number(volume, "UnadjustedFillVolume"), ["DrawingUnits"] = units };
    });
}
