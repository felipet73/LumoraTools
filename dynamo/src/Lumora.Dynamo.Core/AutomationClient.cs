using System.Net;
using System.Net.Http.Headers;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace Lumora.Dynamo.Core;

public sealed record SendResult(string Status, bool Accepted, int RunCount, string ResponseJson);

/// <summary>Calls the existing /api/automation/inbound/:key contract. Never impersonates a browser session.</summary>
public sealed class AutomationClient
{
    private static readonly HttpClient DefaultHttp = new(new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false })
        { Timeout = TimeSpan.FromSeconds(20) };
    private readonly HttpClient http;
    private readonly IReceiptStore receipts;
    private readonly Func<string, string?> environment;
    public AutomationClient(HttpClient? http = null, IReceiptStore? receipts = null, Func<string, string?>? environment = null)
    {
        this.http = http ?? DefaultHttp;
        this.receipts = receipts ?? new FileReceiptStore();
        this.environment = environment ?? Environment.GetEnvironmentVariable;
    }
    private static string Hash(string value) => Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(value)));

    public SendResult Send(Connection connection, string inboundKey, string payloadJson,
        string executionKey, string package, bool run = false)
    {
        if (!run) return new("NotRun", false, 0, "{}");
        if (!Regex.IsMatch(inboundKey ?? "", "^[a-z0-9-]{2,60}$")) throw new LumoraException("INVALID_INBOUND_KEY");
        if (string.IsNullOrWhiteSpace(executionKey) || executionKey.Length > 200) throw new LumoraException("EXECUTION_KEY_REQUIRED");
        if (package is not ("LumoraDynRvt" or "LumoraDynCivil")) throw new LumoraException("INVALID_PACKAGE");
        if (connection is null) throw new LumoraException("CONNECTION_REQUIRED");
        if (payloadJson is null || Encoding.UTF8.GetByteCount(payloadJson) > 60000) throw new LumoraException("PAYLOAD_TOO_LARGE");
        var (api, token) = connection.Resolve(environment);
        JsonObject payload;
        try
        {
            using var parsed = JsonDocument.Parse(payloadJson, new JsonDocumentOptions { MaxDepth = 32 });
            ValidateKeys(parsed.RootElement);
            payload = JsonNode.Parse(payloadJson)?.AsObject() ?? throw new LumoraException("OBJECT_PAYLOAD_REQUIRED");
        }
        catch (Exception e) when (e is JsonException or InvalidOperationException or ArgumentException)
        { throw new LumoraException("INVALID_JSON_PAYLOAD"); }
        if (payload.ContainsKey("_lumoraDynamo")) throw new LumoraException("RESERVED_PAYLOAD_KEY");
        payload["_lumoraDynamo"] = new JsonObject { ["package"] = package, ["schemaVersion"] = 1, ["executionKey"] = executionKey };
        var body = payload.ToJsonString();
        if (Encoding.UTF8.GetByteCount(body) > 63000) throw new LumoraException("PAYLOAD_TOO_LARGE");
        var target = new Uri(api, "automation/inbound/" + inboundKey);
        var key = Hash(connection.Profile + "\n" + target.AbsoluteUri + "\n" + executionKey);
        var payloadHash = Hash(body);
        var credentialHash = Hash(token);
        using var gate = receipts.Acquire(key);
        var previous = receipts.Read(key);
        if (previous is not null)
        {
            if (previous.CredentialHash != credentialHash) throw new LumoraException("CONNECTION_SCOPE_CHANGED");
            if (previous.PayloadHash != payloadHash) throw new LumoraException("EXECUTION_KEY_CONFLICT");
            if (previous.State != "Accepted") throw new LumoraException("PREVIOUS_OUTCOME_REQUIRES_REVIEW");
            return Result("AlreadySent", previous.Summary);
        }
        // Commit a pending receipt BEFORE any network I/O. Ambiguous outcomes are never retried automatically.
        receipts.Write(key, new(payloadHash, credentialHash, "Pending", "{}"));
        try
        {
            using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(20));
            using var request = new HttpRequestMessage(HttpMethod.Post, target);
            request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
            request.Content = new StringContent(body, Encoding.UTF8, "application/json");
            using var response = http.SendAsync(request, HttpCompletionOption.ResponseHeadersRead, deadline.Token).ConfigureAwait(false).GetAwaiter().GetResult();
            if (response.StatusCode != HttpStatusCode.Accepted)
                throw new LumoraException("HTTP_" + (int)response.StatusCode + "_REVIEW_BEFORE_RESUBMIT");
            var summary = ReadSummary(response, deadline.Token);
            receipts.Write(key, new(payloadHash, credentialHash, "Accepted", summary));
            return Result("Accepted", summary);
        }
        catch (Exception e) when (e is HttpRequestException or OperationCanceledException or JsonException or InvalidOperationException or IOException or FormatException or KeyNotFoundException)
        { throw new LumoraException("OUTCOME_UNKNOWN_REVIEW_LUMORA"); }
    }
    private static void ValidateKeys(JsonElement node)
    {
        if (node.ValueKind == JsonValueKind.Object)
        {
            var seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (var p in node.EnumerateObject())
            {
                if (!seen.Add(p.Name)) throw new LumoraException("DUPLICATE_JSON_KEY");
                ValidateKeys(p.Value);
            }
        }
        else if (node.ValueKind == JsonValueKind.Number)
        {
            if (!node.TryGetDouble(out var number) || !double.IsFinite(number)) throw new LumoraException("NON_FINITE_NUMBER");
            if (Math.Abs(number) > 9007199254740991) throw new LumoraException("LARGE_NUMBER_REQUIRES_TEXT");
        }
        else if (node.ValueKind == JsonValueKind.Array)
            foreach (var value in node.EnumerateArray()) ValidateKeys(value);
    }
    private static string ReadSummary(HttpResponseMessage response, CancellationToken cancellationToken)
    {
        using var input = response.Content.ReadAsStream();
        using var output = new MemoryStream();
        var buffer = new byte[4096];
        int read;
        while ((read = input.ReadAsync(buffer.AsMemory(), cancellationToken).ConfigureAwait(false).GetAwaiter().GetResult()) > 0)
        {
            if (output.Length + read > 64000) throw new LumoraException("RESPONSE_TOO_LARGE_REVIEW_LUMORA");
            output.Write(buffer, 0, read);
        }
        using var json = JsonDocument.Parse(output.ToArray());
        var root = json.RootElement;
        if (!root.TryGetProperty("accepted", out var accepted) || accepted.ValueKind != JsonValueKind.True ||
            !root.TryGetProperty("runs", out var runs) || runs.ValueKind != JsonValueKind.Array)
            throw new LumoraException("UNEXPECTED_RESPONSE_REVIEW_LUMORA");
        // Persist only execution identifiers/statuses, never arbitrary server response bodies.
        var summaries = runs.EnumerateArray().Select(r => new {
            ruleId = r.GetProperty("ruleId").GetGuid(), runId = r.GetProperty("runId").GetGuid(),
            status = Status(r.GetProperty("status").GetString()), steps = r.GetProperty("steps").GetInt32(),
        }).ToArray();
        return JsonSerializer.Serialize(new { accepted = true, runs = summaries });
    }
    private static string Status(string? value) => value is "SUCCESS" or "FAILED" or "SKIPPED" or "DRY_RUN" ? value : "UNKNOWN";
    private static SendResult Result(string status, string summary)
    {
        using var parsed = JsonDocument.Parse(summary);
        return new(status, true, parsed.RootElement.GetProperty("runs").GetArrayLength(), summary);
    }
}
