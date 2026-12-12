using System.Text.Json;

namespace Lumora.Dynamo.Core;

public static class Tables
{
    /// <summary>Builds a bounded JSON table of plain values, with explicit source and units.</summary>
    public static string Create(string document, IEnumerable<string> columns,
        IEnumerable<IEnumerable<object?>> rows, string units = "", string documentKey = "")
    {
        var headers = columns?.ToArray() ?? throw new LumoraException("COLUMNS_REQUIRED");
        if (headers.Length is < 1 or > 64 || headers.Any(string.IsNullOrWhiteSpace) ||
            headers.Any(h => h.Length > 100) || headers.Distinct(StringComparer.OrdinalIgnoreCase).Count() != headers.Length)
            throw new LumoraException("INVALID_COLUMNS");
        var values = new List<object?[]>();
        foreach (var row in rows ?? throw new LumoraException("ROWS_REQUIRED"))
        {
            if (values.Count >= 1000) throw new LumoraException("BATCH_TOO_LARGE");
            var cells = row?.ToArray() ?? throw new LumoraException("INVALID_ROW");
            if (cells.Length != headers.Length) throw new LumoraException("ROW_WIDTH_MISMATCH");
            foreach (var cell in cells)
            {
                if (cell is long l && (l > 9007199254740991 || l < -9007199254740991) || cell is ulong ul && ul > 9007199254740991)
                    throw new LumoraException("LARGE_NUMBER_REQUIRES_TEXT");
                if (cell is not null && cell is not (string or bool or byte or sbyte or short or ushort or int or uint or long or ulong or float or double or decimal) ||
                    cell is double d && !double.IsFinite(d) || cell is float f && !float.IsFinite(f))
                    throw new LumoraException("PLAIN_FINITE_VALUES_REQUIRED");
            }
            values.Add(cells);
        }
        var result = JsonSerializer.Serialize(new { document, documentKey, units, table = new { columns = headers, rows = values } });
        if (System.Text.Encoding.UTF8.GetByteCount(result) > 60000) throw new LumoraException("PAYLOAD_TOO_LARGE");
        return result;
    }
}
