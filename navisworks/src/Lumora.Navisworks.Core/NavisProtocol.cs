using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Lumora.Navisworks
{
    /// <summary>
    /// Messages of the Lumora tools panel: <c>{"type":"lumora.navisworks.&lt;action&gt;","id":"…",…}</c>
    /// answered with <c>{"type":"….result","id":"…","ok":true,"result":…}</c> or an error code.
    /// Same shape as Civil 3D, SketchUp, Blender and Archicad.
    /// </summary>
    public static class NavisProtocol
    {
        public const string Prefix = "lumora.navisworks.";
        public const string Host = "Navisworks";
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
                if (!type.StartsWith(Prefix, StringComparison.Ordinal) || type.Length == Prefix.Length) return null;
                return new Request(type, message["id"]!.GetValue<string>(), type.Substring(Prefix.Length), message);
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

        public static object Info(DocumentData d) => new
        {
            host = Host,
            version = d.Version,
            document = d.Document,
            elements = d.Models.Sum(m => m.Geometry),
            details = new Dictionary<string, object>
            {
                ["Modelos"] = d.Models.Count,
                ["Elementos"] = d.Models.Sum(m => m.Items),
                ["Con geometría"] = d.Models.Sum(m => m.Geometry),
            },
        };

        /// <summary>Quantity tables for the panel: one row per model and element counts by category.</summary>
        public static IReadOnlyList<object> Tables(DocumentData d, bool en)
        {
            var categories = d.Models
                .SelectMany(m => m.Categories.Select(c => (Model: m.Name, Category: c.Key, Count: c.Value)))
                .OrderBy(c => c.Model, StringComparer.CurrentCultureIgnoreCase)
                .ThenByDescending(c => c.Count)
                .ThenBy(c => c.Category, StringComparer.CurrentCultureIgnoreCase)
                .ToList();
            return new object[]
            {
                new
                {
                    title = en ? "Models" : "Modelos",
                    columns = en
                        ? new[] { "Model", "Source file", "Units", "Items", "With geometry" }
                        : new[] { "Modelo", "Archivo de origen", "Unidades", "Elementos", "Con geometría" },
                    rows = d.Models.Select(m => new object[] { m.Name, m.SourceFile, m.Units, m.Items, m.Geometry }).ToArray(),
                },
                new
                {
                    title = en ? "Categories" : "Categorías",
                    columns = en ? new[] { "Model", "Category", "Count" } : new[] { "Modelo", "Categoría", "Cantidad" },
                    rows = categories.Select(c => new object[] { c.Model, c.Category, c.Count }).ToArray(),
                },
            };
        }
    }
}
