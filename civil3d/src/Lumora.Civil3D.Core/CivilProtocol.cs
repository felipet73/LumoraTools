using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lumora.Civil3D;

/// <summary>
/// Messages of the Lumora tools panel: <c>{"type":"lumora.civil3d.&lt;action&gt;","id":"…",…}</c>
/// answered with <c>{"type":"….result","id":"…","ok":true,"result":…}</c> or an error code.
/// </summary>
public static class CivilProtocol
{
    public const string Prefix = "lumora.civil3d.";
    private static readonly JsonSerializerOptions Json = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };

    public sealed record Request(string Type, string Id, string Action, JsonObject Payload);

    public static Request? Parse(string json)
    {
        try
        {
            if (JsonNode.Parse(json) is not JsonObject message) return null;
            if (message["type"]?.GetValueKind() != JsonValueKind.String
                || message["id"]?.GetValueKind() != JsonValueKind.String) return null;
            var type = message["type"]!.GetValue<string>();
            if (!type.StartsWith(Prefix, StringComparison.Ordinal)) return null;
            return new Request(type, message["id"]!.GetValue<string>(), type[Prefix.Length..], message);
        }
        catch (JsonException)
        {
            return null;
        }
    }

    public static string Ok(Request request, object? result) =>
        new JsonObject
        {
            ["type"] = request.Type + ".result",
            ["id"] = request.Id,
            ["ok"] = true,
            ["result"] = JsonSerializer.SerializeToNode(result, Json),
        }.ToJsonString();

    public static string Fail(Request request, string code) =>
        new JsonObject
        {
            ["type"] = request.Type + ".result",
            ["id"] = request.Id,
            ["ok"] = false,
            ["error"] = code,
        }.ToJsonString();

    public static string? Text(Request request, string name) =>
        request.Payload[name]?.GetValueKind() == JsonValueKind.String ? request.Payload[name]!.GetValue<string>() : null;

    public static bool IsSafeUrl(string? url) =>
        Uri.TryCreate(url, UriKind.Absolute, out var u)
        && string.IsNullOrEmpty(u.UserInfo)
        && (u.Scheme == Uri.UriSchemeHttps || (u.Scheme == Uri.UriSchemeHttp && u.IsLoopback));

    public static object Info(DrawingData d) => new
    {
        host = "Civil3D",
        version = d.Version,
        document = d.Document,
        units = d.Units,
        elements = d.Alignments.Count + d.Surfaces.Count,
        details = new Dictionary<string, object>
        {
            ["Alineamientos"] = d.Alignments.Count,
            ["Superficies"] = d.Surfaces.Count(s => !s.IsVolume),
            ["Superficies de volumen"] = d.Surfaces.Count(s => s.IsVolume),
        },
    };

    /// <summary>Quantity tables for the panel (same shape as the other tools).</summary>
    public static IReadOnlyList<object> Tables(DrawingData d, bool en)
    {
        static object R(double? v, int digits = 3) => v is { } x ? Math.Round(x, digits) : "";
        var tables = new List<object>
        {
            new
            {
                title = en ? "Alignments" : "Alineamientos",
                columns = en
                    ? new[] { "Name", "Length", "Start station", "End station", "Profiles" }
                    : new[] { "Nombre", "Longitud", "PK inicial", "PK final", "Perfiles" },
                rows = d.Alignments.Select(a => new object[]
                    { a.Name, R(a.Length), Station(a.StartStation), Station(a.EndStation), a.Profiles }).ToArray(),
            },
            new
            {
                title = en ? "Surfaces" : "Superficies",
                columns = en
                    ? new[] { "Name", "Type", "Points", "2D area", "3D area", "Min. elevation", "Max. elevation" }
                    : new[] { "Nombre", "Tipo", "Puntos", "Área 2D", "Área 3D", "Cota mín.", "Cota máx." },
                rows = d.Surfaces.Where(s => !s.IsVolume).Select(s => new object[]
                    { s.Name, s.Kind, s.PointCount, R(s.Area2d), R(s.Area3d), R(s.MinElevation), R(s.MaxElevation) })
                    .ToArray(),
            },
        };
        var volumes = d.Surfaces.Where(s => s.IsVolume).ToList();
        if (volumes.Count > 0)
            tables.Add(new
            {
                title = en ? "Cut and fill" : "Corte y relleno",
                columns = en
                    ? new[] { "Volume surface", "Cut", "Fill", "Net" }
                    : new[] { "Superficie de volumen", "Corte", "Relleno", "Neto" },
                rows = volumes.Select(s => new object[]
                    { s.Name, R(s.Cut), R(s.Fill), R((s.Fill ?? 0) - (s.Cut ?? 0)) }).ToArray(),
            });
        return tables;
    }

    /// <summary>Station as 1+250.000 (kilometre + metres).</summary>
    public static string Station(double station)
    {
        var sign = station < 0 ? "-" : "";
        var abs = Math.Abs(Math.Round(station, 3));
        var km = Math.Floor(abs / 1000);
        return $"{sign}{km:0}+{abs - km * 1000:000.000}";
    }
}
