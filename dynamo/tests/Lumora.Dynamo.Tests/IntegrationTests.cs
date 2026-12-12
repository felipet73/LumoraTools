using System.Net;
using System.Text.Json;
using Lumora.Dynamo.Core;
using Xunit;

namespace Lumora.Dynamo.Tests;

public sealed class IntegrationTests : IDisposable
{
    private const string Token = "lmn_abcdefghijklmnopqrstuvwx";
    private readonly string directory = Path.Combine(Path.GetTempPath(), "lumora-dynamo-test-" + Guid.NewGuid());
    private readonly Dictionary<string, string> env = new() { ["LUMORA_API_URL"] = "https://lumora.example/api/", ["LUMORA_AUTOMATION_TOKEN"] = Token };
    private readonly Handler handler = new();
    private AutomationClient Client() => new(new HttpClient(handler), new FileReceiptStore(directory), key => env.GetValueOrDefault(key));
    private SendResult Send(string payload = "{\"value\":1}", string key = "rev-1", bool run = true) =>
        Client().Send(new Connection(), "dynamo-takeoff", payload, key, "LumoraDynRvt", run);
    public void Dispose() { if (Directory.Exists(directory)) Directory.Delete(directory, true); }

    [Fact] public void Disabled_node_does_not_read_environment_touch_store_or_send()
    {
        var client = new AutomationClient(new HttpClient(handler), new FileReceiptStore(directory), _ => throw new Exception("environment read"));
        Assert.Equal("NotRun", client.Send(null!, "", "", "", "", false).Status);
        Assert.Equal(0, handler.Calls); Assert.False(Directory.Exists(directory));
    }
    [Theory]
    [InlineData("http://example.com/api")]
    [InlineData("https://user:pass@example.com/api")]
    [InlineData("https://example.com/api?token=secret")]
    [InlineData("https://example.com/#fragment")]
    public void Rejects_unsafe_or_ambiguous_endpoints(string address)
    {
        env["LUMORA_API_URL"] = address;
        Assert.Equal("INVALID_API_URL", Assert.Throws<LumoraException>(() => Send()).Code);
        Assert.Equal(0, handler.Calls);
    }
    [Theory] [InlineData("http://127.0.0.1:3001/api/")] [InlineData("http://localhost:3001/api/")] [InlineData("http://[::1]:3001/api/")]
    public void Allows_explicit_local_development(string address)
    {
        env["LUMORA_API_URL"] = address;
        Assert.True(Send().Accepted);
    }
    [Fact] public void Uses_existing_inbound_route_and_never_serializes_the_token()
    {
        var result = Send();
        Assert.Equal("https://lumora.example/api/automation/inbound/dynamo-takeoff", handler.Url);
        Assert.Equal("Bearer " + Token, handler.Authorization);
        using var body = JsonDocument.Parse(handler.Body!);
        Assert.Equal(1, body.RootElement.GetProperty("value").GetInt32());
        Assert.Equal("LumoraDynRvt", body.RootElement.GetProperty("_lumoraDynamo").GetProperty("package").GetString());
        Assert.Equal("Accepted", result.Status); Assert.Equal(1, result.RunCount);
        Assert.DoesNotContain(Token, result.ResponseJson);
        Assert.DoesNotContain(Token, new Connection().ToString());
        Assert.All(Directory.GetFiles(directory, "*.json"), file => { Assert.DoesNotContain(Token, File.ReadAllText(file)); Assert.DoesNotContain("private-rule-name", File.ReadAllText(file)); });
    }
    [Fact] public void Receipts_survive_client_recreation_and_block_duplicate_posts()
    {
        Send(); Assert.Equal("AlreadySent", Send().Status); Assert.Equal(1, handler.Calls);
    }
    [Fact] public void A_changed_payload_requires_an_explicit_new_execution_key()
    {
        Send(); Assert.Equal("EXECUTION_KEY_CONFLICT", Assert.Throws<LumoraException>(() => Send("{\"value\":2}")).Code);
        Assert.Equal(1, handler.Calls); Assert.True(Send("{\"value\":2}", "rev-2").Accepted); Assert.Equal(2, handler.Calls);
    }
    [Fact] public void Changing_credentials_cannot_silently_reuse_a_receipt_or_send_to_another_scope()
    {
        Send(); env["LUMORA_AUTOMATION_TOKEN"] = "lmn_differentcredentialsforcompany";
        Assert.Equal("CONNECTION_SCOPE_CHANGED", Assert.Throws<LumoraException>(() => Send()).Code); Assert.Equal(1, handler.Calls);
    }
    [Fact] public void An_ambiguous_network_outcome_is_not_retried_on_graph_reevaluation()
    {
        handler.Fail = true;
        Assert.Equal("OUTCOME_UNKNOWN_REVIEW_LUMORA", Assert.Throws<LumoraException>(() => Send()).Code);
        handler.Fail = false;
        Assert.Equal("PREVIOUS_OUTCOME_REQUIRES_REVIEW", Assert.Throws<LumoraException>(() => Send()).Code); Assert.Equal(1, handler.Calls);
    }
    [Theory] [InlineData(302)] [InlineData(401)] [InlineData(500)]
    public void Does_not_follow_redirects_or_retry_failed_posts(int status)
    {
        handler.Status = (HttpStatusCode)status;
        var error = Assert.Throws<LumoraException>(() => Send()); Assert.DoesNotContain(Token, error.ToString());
        Assert.Throws<LumoraException>(() => Send()); Assert.Equal(1, handler.Calls);
    }
    [Theory]
    [InlineData("{\"x\":9007199254740993}")] [InlineData("[]")] [InlineData("null")] [InlineData("{\"x\":1,\"x\":2}")]
    [InlineData("{\"nested\":{\"x\":1,\"x\":2}}")]
    [InlineData("{\"x\":1e999}")] [InlineData("{\"_lumoraDynamo\":{}}")]
    public void Rejects_invalid_payloads_before_posting(string json)
    {
        Assert.Throws<LumoraException>(() => Send(json)); Assert.Equal(0, handler.Calls);
    }
    [Fact] public void Rejects_oversized_requests_before_posting()
    {
        Assert.Throws<LumoraException>(() => Send(JsonSerializer.Serialize(new { text = new string('a', 64000) })));
        Assert.Equal(0, handler.Calls);
    }
    [Fact] public void Non_accepted_responses_are_not_reported_as_success()
    {
        handler.InvalidResponse = true;
        Assert.Equal("UNEXPECTED_RESPONSE_REVIEW_LUMORA", Assert.Throws<LumoraException>(() => Send()).Code);
        Assert.Throws<LumoraException>(() => Send()); Assert.Equal(1, handler.Calls);
    }
    [Fact] public void Tables_preserve_numbers_and_units_without_host_objects()
    {
        var json = Tables.Create("Model", ["UniqueId", "Area"], [new object?[] { "uid", 12.5 }], "m²");
        using var doc = JsonDocument.Parse(json);
        Assert.Equal(12.5, doc.RootElement.GetProperty("table").GetProperty("rows")[0][1].GetDouble());
        Assert.Equal("m²", doc.RootElement.GetProperty("units").GetString());
    }
    [Fact] public void Tables_reject_missing_columns_ragged_rows_non_finite_values_and_api_objects()
    {
        Assert.Throws<LumoraException>(() => Tables.Create("Model", ["a", "A"], []));
        Assert.Throws<LumoraException>(() => Tables.Create("Model", ["a"], [new object?[] { 1, 2 }]));
        Assert.Throws<LumoraException>(() => Tables.Create("Model", ["a"], [new object?[] { double.NaN }]));
        Assert.Throws<LumoraException>(() => Tables.Create("Model", ["a"], [new object?[] { 9007199254740993L }]));
        Assert.Throws<LumoraException>(() => Tables.Create("Model", ["a"], [new object?[] { new object() }]));
    }
    [Fact] public void Receipt_keys_cannot_escape_the_user_store()
    {
        Assert.Throws<LumoraException>(() => new FileReceiptStore(directory).Acquire("../elsewhere"));
    }
    [Fact] public void Locks_prevent_concurrent_executions_of_the_same_key()
    {
        var store = new FileReceiptStore(directory); using var first = store.Acquire(new string('a', 64));
        Assert.Throws<LumoraException>(() => store.Acquire(new string('a', 64)));
    }

    private sealed class Handler : HttpMessageHandler
    {
        public int Calls; public string? Url; public string? Body; public string? Authorization;
        public bool Fail; public bool InvalidResponse; public HttpStatusCode Status = HttpStatusCode.Accepted;
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            Calls++; Url = request.RequestUri!.AbsoluteUri; Authorization = request.Headers.Authorization?.ToString();
            Body = await request.Content!.ReadAsStringAsync(cancellationToken);
            if (Fail) throw new HttpRequestException("private transport detail " + Token);
            return new(Status) { Content = new StringContent(InvalidResponse ? "{\"accepted\":false}" :
                "{\"accepted\":true,\"runs\":[{\"ruleId\":\"31000000-0000-4000-8000-000000000001\",\"runId\":\"31000000-0000-4000-8000-000000000002\",\"rule\":\"private-rule-name\",\"status\":\"SUCCESS\",\"steps\":1}]}") };
        }
    }
}
