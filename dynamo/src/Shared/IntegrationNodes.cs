using Autodesk.DesignScript.Runtime;
using Lumora.Dynamo.Core;
using LumoraConnection = Lumora.Dynamo.Core.Connection;
#if LUMORA_REVIT
namespace LumoraDynRvt;
#else
namespace LumoraDynCivil;
#endif

public static class Session
{
    /// <summary>Referencia un perfil del entorno; nunca recibe ni devuelve credenciales en el gráfico.</summary>
    public static LumoraConnection FromEnvironment(string profile = "LUMORA") => new(profile);
}
public static class Data
{
    /// <summary>Prepara una tabla de valores simples para un flujo de Lumora. Indica las unidades explícitamente.</summary>
    public static string Table(string document, IList<string> columns, IList<IList<object>> rows, string units = "", string documentKey = "") =>
        Tables.Create(document, columns, rows.Select(row => row.Cast<object?>()), units, documentKey);
}
public static class Automation
{
    private static readonly AutomationClient Client = new();
    /// <summary>Envía a un flujo INBOUND existente. Run=false no envía; la clave identifica UNA ejecución intencionada.</summary>
    [MultiReturn(new[] { "Status", "Accepted", "RunCount", "ResponseJson" })]
    public static Dictionary<string, object> Send(LumoraConnection connection, string inboundKey,
        string payloadJson, string executionKey, bool run = false)
    {
#if LUMORA_REVIT
        const string package = "LumoraDynRvt";
#else
        const string package = "LumoraDynCivil";
#endif
        var result = Client.Send(connection, inboundKey, payloadJson, executionKey, package, run);
        return new() { ["Status"] = result.Status, ["Accepted"] = result.Accepted,
            ["RunCount"] = result.RunCount, ["ResponseJson"] = result.ResponseJson };
    }
}
