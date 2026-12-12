using Autodesk.DesignScript.Runtime;
using Autodesk.Revit.DB;
using RvtDocument = Autodesk.Revit.DB.Document;

namespace LumoraDynRvt;

internal static class Host
{
    internal static RvtDocument Document()
    {
        // Use the RevitServices already loaded by Dynamo for Revit, never a private copy.
        var manager = AppDomain.CurrentDomain.GetAssemblies().FirstOrDefault(a => a.GetName().Name == "RevitServices")?
            .GetType("RevitServices.Persistence.DocumentManager");
        var instance = manager?.GetProperty("Instance")?.GetValue(null);
        if (manager?.GetProperty("CurrentDBDocument")?.GetValue(instance) is not RvtDocument doc || !doc.IsValidObject)
            throw new InvalidOperationException("Lumora · NO_REVIT_DOCUMENT: ejecuta el gráfico dentro de Dynamo para Revit.");
        if (doc.Application.VersionNumber != "2027") throw new InvalidOperationException("Lumora · REVIT_2027_REQUIRED");
        return doc;
    }
}
public static class RevitDocument
{
    /// <summary>Información del documento activo. Solo lectura; no devuelve rutas locales ni objetos DB.</summary>
    [MultiReturn(new[] { "Title", "DocumentKey", "Version", "LengthUnitTypeId", "IsFamilyDocument" })]
    public static Dictionary<string, object> Current()
    {
        var doc = Host.Document();
        return new() { ["Title"] = doc.Title, ["DocumentKey"] = (doc.IsFamilyDocument ? doc.OwnerFamily?.UniqueId : doc.ProjectInformation?.UniqueId) ?? "", ["Version"] = doc.Application.VersionNumber,
            ["LengthUnitTypeId"] = doc.GetUnits().GetFormatOptions(SpecTypeId.Length).GetUnitTypeId().TypeId,
            ["IsFamilyDocument"] = doc.IsFamilyDocument };
    }
}
public static class Elements
{
    /// <summary>Obtiene identificadores persistentes de instancias por categoría interna, por ejemplo OST_Walls.</summary>
    [MultiReturn(new[] { "UniqueIds", "Names", "Category", "Truncated", "NextOffset" })]
    public static Dictionary<string, object> ByCategory(string builtInCategory = "OST_Walls", int limit = 1000, int offset = 0)
    {
        if (limit is < 1 or > 10000 || offset < 0) throw new ArgumentOutOfRangeException(nameof(limit));
        if (!Enum.TryParse<BuiltInCategory>(builtInCategory, out var category) || !Enum.IsDefined(category) || category == BuiltInCategory.INVALID)
            throw new ArgumentException("Lumora · INVALID_BUILTIN_CATEGORY");
        var doc = Host.Document();
        using var collector = new FilteredElementCollector(doc);
        var elements = collector.OfCategory(category).WhereElementIsNotElementType().ToElementIds()
            .OrderBy(id => id.Value).Skip(offset).Take(limit + 1).Select(id => doc.GetElement(id)).ToArray();
        return new() { ["UniqueIds"] = elements.Take(limit).Select(e => e.UniqueId).ToArray(),
            ["Names"] = elements.Take(limit).Select(e => e.Name).ToArray(), ["Category"] = builtInCategory,
            ["Truncated"] = elements.Length > limit, ["NextOffset"] = elements.Length > limit ? offset + limit : -1 };
    }
}
public static class Parameters
{
    /// <summary>Lee un parámetro de instancia. Rechaza nombres ambiguos; conserva valor interno y unidad del proyecto.</summary>
    [MultiReturn(new[] { "Value", "RawValue", "DisplayValue", "StorageType", "UnitTypeId" })]
    public static Dictionary<string, object?> Read(string uniqueId, string parameterName)
    {
        var doc = Host.Document();
        var element = doc.GetElement(uniqueId) ?? throw new ArgumentException("Lumora · ELEMENT_NOT_FOUND");
        var matches = element.GetParameters(parameterName);
        if (matches.Count != 1) throw new ArgumentException(matches.Count == 0 ? "Lumora · PARAMETER_NOT_FOUND" : "Lumora · AMBIGUOUS_PARAMETER_NAME");
        return ReadValue(doc, matches[0]);
    }
    /// <summary>Lee un parámetro interno sin depender del idioma del modelo, por ejemplo HOST_AREA_COMPUTED.</summary>
    [MultiReturn(new[] { "Value", "RawValue", "DisplayValue", "StorageType", "UnitTypeId" })]
    public static Dictionary<string, object?> ReadBuiltIn(string uniqueId, string builtInParameter = "HOST_AREA_COMPUTED")
    {
        if (!Enum.TryParse<BuiltInParameter>(builtInParameter, out var id) || !Enum.IsDefined(id) || id == BuiltInParameter.INVALID)
            throw new ArgumentException("Lumora · INVALID_BUILTIN_PARAMETER");
        var doc=Host.Document();
        var element=doc.GetElement(uniqueId)??throw new ArgumentException("Lumora · ELEMENT_NOT_FOUND");
        return ReadValue(doc,element.get_Parameter(id)??throw new ArgumentException("Lumora · PARAMETER_NOT_FOUND"));
    }
    private static Dictionary<string, object?> ReadValue(RvtDocument doc, Parameter parameter)
    {
        object? value = null, raw = null;
        var unit = "";
        if (parameter.HasValue)
        {
            switch (parameter.StorageType)
            {
                case StorageType.String: value = raw = parameter.AsString(); break;
                case StorageType.Integer: value = raw = parameter.AsInteger(); break;
                case StorageType.ElementId: value = raw = parameter.AsElementId().Value.ToString(System.Globalization.CultureInfo.InvariantCulture); break;
                case StorageType.Double:
                    raw = parameter.AsDouble(); value = raw;
                    var spec = parameter.Definition.GetDataType();
                    if (UnitUtils.IsMeasurableSpec(spec))
                    {
                        var projectUnit = doc.GetUnits().GetFormatOptions(spec).GetUnitTypeId();
                        unit = projectUnit.TypeId;
                        value = UnitUtils.ConvertFromInternalUnits((double)raw, projectUnit);
                    }
                    break;
            }
        }
        return new() { ["Value"] = value, ["RawValue"] = raw, ["DisplayValue"] = parameter.HasValue ? parameter.AsValueString() : null,
            ["StorageType"] = parameter.StorageType.ToString(), ["UnitTypeId"] = unit };
    }
}
