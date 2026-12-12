import hashlib
import hmac
import importlib.util
import json
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integrations"))
from lumora_integrations.automation import send
from lumora_integrations.bridge import Store, create_server, sources_from_env
from lumora_integrations.scraping import collect, extract
from lumora_integrations.transport import IntegrationError, endpoint, json_bytes, request
from lumora_integrations.uipath import job_status


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def event(record="record-1", version=1):
    return {"source": "lumoranet", "sentAt": "ignored for deduplication", "event": "crm.save", "data": {
        "recordId": record, "version": version, "at": datetime.now(timezone.utc).isoformat(),
        "snapshot": {"private": "do not store"}, "detail": {"private": "do not store"}, "actorName": "do not store"}}


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.temp.name) / "events.sqlite"))
        self.sources = {"company-a": {"secret": "A"*32, "readKey": "B"*32}, "company-b": {"secret": "C"*32, "readKey": "D"*32}}
        self.server = create_server(("127.0.0.1", 0), self.store, self.sources)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:" + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.temp.cleanup()

    def post(self, payload, source="company-a", secret=None):
        body = json_bytes(payload)
        secret = secret or self.sources[source]["secret"]
        signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        status, _, raw = request(self.base + "/webhooks/" + source, "POST", body, {"X-Lumora-Signature": signature, "Content-Type": "application/json"})
        return status, json.loads(raw)

    def get(self, source="company-a", key=None, query=""):
        key = key or self.sources[source]["readKey"]
        status, _, raw = request(self.base + "/v1/sources/" + source + "/events" + query, headers={"Authorization": "Bearer " + key})
        return status, json.loads(raw)

    def test_signature_tampering_is_rejected_before_storage(self):
        self.assertEqual(self.post(event(), secret="wrong")[0], 401)
        self.assertEqual(self.get()[1]["rows"], [])

    def test_repeated_delivery_deduplicates_across_changed_sent_at(self):
        payload = event()
        self.assertEqual(self.post(payload), (202, {"accepted": True, "duplicate": False}))
        payload["sentAt"] = "a later attempt"
        self.assertEqual(self.post(payload)[1]["duplicate"], True)
        self.assertEqual(len(self.get()[1]["rows"]), 1)
        with self.store.connect() as db:
            self.assertNotIn("do not store", str(db.execute("SELECT * FROM events").fetchall()))

    def test_tenants_are_isolated_even_if_payload_claims_another_source(self):
        payload = event(); payload["scopeId"] = "company-b"
        self.post(payload)
        self.assertEqual(self.get("company-b")[1]["rows"], [])
        self.assertEqual(self.get("company-a", key=self.sources["company-b"]["readKey"])[0], 401)
        self.assertEqual(self.get("company-a", key=self.sources["company-a"]["secret"])[0], 401)

    def test_read_key_cannot_authenticate_ingestion(self):
        self.assertEqual(self.post(event(), secret=self.sources["company-a"]["readKey"])[0], 401)

    def test_high_water_pagination_does_not_include_later_arrivals(self):
        for i in range(3): self.post(event(str(i)))
        page = self.get(query="?limit=2")[1]
        self.assertEqual(len(page["rows"]), 2)
        self.post(event("later"))
        second = self.get(query="?limit=2&after=" + str(page["nextAfter"]) + "&until=" + str(page["until"]))[1]
        self.assertEqual(len(second["rows"]), 1)
        self.assertIsNone(second["nextAfter"])
        self.assertEqual(len(self.get()[1]["rows"]), 4)

    def test_invalid_query_is_not_an_empty_success(self):
        for query in ("?limit=1001", "?from=2026-02-31", "?after=-1", "?until=-1", "?x=1", "?limit=1&limit=2"):
            with self.subTest(query=query): self.assertEqual(self.get(query=query)[0], 400)

    def test_outside_retention_or_future_event_is_rejected(self):
        for days in (-200, 1):
            payload = event(); payload["data"]["at"] = (datetime.now(timezone.utc)+timedelta(days=days)).isoformat()
            self.assertEqual(self.post(payload)[0], 400)

    def test_rule_action_and_missing_event_are_rejected(self):
        for payload in ({"source": "lumoranet", "event": "rule.action", "data": {}}, [], {"data": {}}):
            self.assertEqual(self.post(payload)[0], 400)

    def test_source_configuration_requires_separate_strong_credentials(self):
        self.assertEqual(len(sources_from_env(json.dumps([{"id": "company-a", **self.sources["company-a"]}]))), 1)
        for entries in ([], [{"id": "a", "secret": "short", "readKey": "x"}], [{"id": "company-a", "secret": "x"*32, "readKey": "x"*32}], [{"id": "company-a", **self.sources["company-a"]}]*2):
            with self.assertRaises(IntegrationError): sources_from_env(json.dumps(entries))


class AutomationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "receipts.sqlite3"
        self.env = {"LUMORA_API_URL": "https://lumora.example/api/", "LUMORA_AUTOMATION_TOKEN": "lmn_abcdefghijklmnopqrstuvwx"}
        self.calls = []

    def tearDown(self): self.temp.cleanup()

    def transport(self, url, method, body, headers, **kwargs):
        self.calls.append((url, method, body, headers))
        return 202, {}, json_bytes({"accepted": True, "runs": [{"ruleId": "00000000-0000-4000-8000-000000000001", "runId": "00000000-0000-4000-8000-000000000002", "status": "SUCCESS", "rule": "private name"}]})

    def send(self, payload=None, **kwargs):
        return send(payload or {"value": 3}, "robot-result", "revision-1", run=True, receipts=self.path, transport=self.transport, environ=self.env, **kwargs)

    def test_disabled_does_not_read_credentials_or_touch_storage(self):
        self.assertEqual(send({}, None, None)["status"], "NotRun")
        self.assertFalse(self.path.exists())

    def test_real_contract_and_local_deduplication(self):
        self.assertTrue(self.send()["accepted"])
        self.assertEqual(self.send()["status"], "AlreadySent")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0][0], "https://lumora.example/api/automation/inbound/robot-result")
        self.assertEqual(self.calls[0][3]["Authorization"], "Bearer " + self.env["LUMORA_AUTOMATION_TOKEN"])
        with sqlite3.connect(self.path) as db:
            stored = str(db.execute("SELECT * FROM receipts").fetchall())
            self.assertNotIn(self.env["LUMORA_AUTOMATION_TOKEN"], stored)
            self.assertNotIn("private name", stored)

    def test_changed_payload_or_credential_needs_review(self):
        self.send()
        with self.assertRaisesRegex(IntegrationError, "CONFLICT"): self.send({"value": 4})
        self.env["LUMORA_AUTOMATION_TOKEN"] = "lmn_newtokenabcdefghijklmnop"
        with self.assertRaisesRegex(IntegrationError, "CONFLICT"): self.send()
        self.assertEqual(len(self.calls), 1)

    def test_uncertain_outcome_never_reposts(self):
        self.transport = lambda *_a, **_k: (_ for _ in ()).throw(IntegrationError("TRANSPORT_FAILED"))
        with self.assertRaises(IntegrationError): self.send()
        with self.assertRaisesRegex(IntegrationError, "PREVIOUS_OUTCOME"): self.send()

    def test_non_202_is_not_followed_or_reported_as_accepted(self):
        self.transport = lambda *_a, **_k: (302, {"location": "https://elsewhere.example"}, b"{}")
        with self.assertRaisesRegex(IntegrationError, "HTTP_302"): self.send()
        with self.assertRaisesRegex(IntegrationError, "PREVIOUS_OUTCOME"): self.send()

    def test_invalid_numbers_and_oversized_payload_never_send(self):
        for value in (float("nan"), float("inf"), 9007199254740993, "x"*64000):
            with self.assertRaises(IntegrationError): self.send({"value": value})
        self.assertEqual(self.calls, [])


class CollectorTests(unittest.TestCase):
    config = {"allowedOrigins": ["https://catalog.example"], "urls": ["https://catalog.example/products"], "rows": ".product", "fields": {"name": {"selector": "h2"}, "link": {"selector": "a", "attribute": "href"}, "missing": {"selector": ".missing"}}, "delaySeconds": 2}

    def test_extracts_text_attribute_and_missing_as_null_without_scripts(self):
        rows = extract('<div class="product"><h2>Panel <b>A</b><script>secret()</script></h2><a href="/p/1">Open</a></div>', self.config)
        self.assertEqual(rows, [{"name": "Panel A", "link": "/p/1", "missing": None}])

    def test_robots_deny_means_page_is_never_requested(self):
        calls = []
        def transport(url, **kwargs):
            calls.append(url)
            return 200, {}, b"User-agent: *\nDisallow: /products"
        with self.assertRaisesRegex(IntegrationError, "ROBOTS_DISALLOWED"): collect(self.config, transport=transport, pause=lambda _: None)
        self.assertEqual(calls, ["https://catalog.example/robots.txt"])

    def test_robots_failure_is_closed_and_404_allows(self):
        with self.assertRaisesRegex(IntegrationError, "ROBOTS_UNAVAILABLE"):
            collect(self.config, transport=lambda *_a, **_k: (503, {}, b""), pause=lambda _: None)
        def transport(url, **kwargs):
            return (404, {}, b"") if url.endswith("robots.txt") else (200, {"content-type": "text/html"}, b'<div class="product"><h2>A</h2></div>')
        rows = collect(self.config, transport=transport, pause=lambda _: None)["records"]
        self.assertEqual(rows[0]["name"], "A")
        self.assertEqual(rows[0]["sourceUrl"], "https://catalog.example/products")

    def test_redirect_cannot_skip_robots_on_target_page(self):
        def transport(url, **kwargs):
            return (404, {}, b"") if url.endswith("robots.txt") else (302, {"location": "/private"}, b"")
        with self.assertRaisesRegex(IntegrationError, "REDIRECT"):
            collect(self.config, transport=transport, pause=lambda _: None)

    def test_explicit_origin_and_bounded_selector(self):
        with self.assertRaisesRegex(IntegrationError, "ORIGIN_NOT_ALLOWED"):
            collect({**self.config, "urls": ["https://other.example/"]}, pause=lambda _: None)
        with self.assertRaisesRegex(IntegrationError, "UNSUPPORTED_SELECTOR"):
            extract("<p>A</p>", {**self.config, "rows": "p:nth-child(2)"})

    def test_resolved_private_addresses_are_rejected_before_connect(self):
        for address in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1"):
            with self.subTest(address=address), patch("socket.getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))]), patch("socket.create_connection") as connect:
                with self.assertRaisesRegex(IntegrationError, "NON_PUBLIC_ADDRESS"): request("https://catalog.example/", public=True)
                connect.assert_not_called()

    def test_transport_rejects_insecure_remote_or_credential_urls(self):
        for url in ("http://catalog.example/", "https://user:pass@catalog.example/", "file:///etc/passwd", "https://catalog.example/#fragment"):
            with self.assertRaises(IntegrationError): endpoint(url)


class ArtifactsTests(unittest.TestCase):
    def test_dashboard_has_model_report_filters_and_no_embedded_credentials(self):
        generator = load("dashboard_generator", ROOT / "integrations/powerbi/generate_dashboard.py")
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "dashboard"
            pbip = generator.generate(output, "https://bi.example/v1/sources/company-a/")
            self.assertTrue(pbip.is_file())
            model = json.loads((output / "Lumora.SemanticModel/model.bim").read_text())
            self.assertEqual(model["model"]["tables"][0]["measures"][0]["expression"], "COUNTROWS(Events)")
            visuals = list(output.glob("Lumora.Report/definition/pages/*/visuals/*/visual.json"))
            self.assertEqual(len(visuals), 6)
            for file in output.rglob("*"):
                if file.is_file():
                    text = file.read_text(); json.loads(text)
                    self.assertNotIn("Bearer", text)
                    self.assertNotIn("lmn_", text)
            with self.assertRaises(ValueError): generator.generate(output, "https://bi.example/v1/sources/company-a/")
            with self.assertRaises(ValueError): generator.generate(Path(temp)/"bad", "https://user:secret@bi.example/")

    def test_connector_pages_with_upper_bound_and_credential_store(self):
        text = (ROOT / "integrations/powerbi/Lumora.pq").read_text()
        for expected in ('Extension.CurrentCredential()[Key]', 'First[until]', 'DataSource.Path=false', 'ManualStatusHandling', 'nextAfter'):
            self.assertIn(expected, text)
        self.assertNotIn("lmn_", text)

    def test_workflow_and_custom_connector_use_actual_inbound_route(self):
        workflow = json.loads((ROOT / "integrations/n8n/send-to-lumora.json").read_text())
        self.assertFalse(workflow["active"])
        self.assertNotIn("credentials", json.dumps(workflow))
        request_node = next(x for x in workflow["nodes"] if x["type"] == "n8n-nodes-base.httpRequest")
        self.assertFalse(request_node["retryOnFail"])
        self.assertFalse(request_node["parameters"]["options"]["redirect"]["redirect"]["followRedirects"])
        spec = json.loads((ROOT / "integrations/powerautomate/connector.swagger.json").read_text())
        self.assertEqual(spec["securityDefinitions"]["LumoraToken"]["name"], "Authorization")
        self.assertIn("202", spec["paths"]["/automation/inbound/{key}"]["post"]["responses"])

    def test_package_contains_only_sources_templates_and_extension(self):
        pack = load("package_integrations", ROOT / "scripts/package_integrations.py")
        with tempfile.TemporaryDirectory() as temp:
            archive, mez = pack.build(output=Path(temp))
            with zipfile.ZipFile(archive) as z:
                self.assertIn("lumora_integrations/bridge.py", z.namelist())
                self.assertIn("powerbi/Lumora.pq", z.namelist())
                self.assertFalse(any(p.endswith((".sqlite3", ".db", ".env", ".pyc")) for p in z.namelist()))
            with zipfile.ZipFile(mez) as z:
                self.assertEqual(set(z.namelist()), {"Lumora.pq", "Lumora.png"})
                self.assertTrue(z.read("Lumora.png").startswith(b"\x89PNG"))

    def test_uipath_monitors_actual_job_route_without_returning_token(self):
        env = {"UIPATH_IDENTITY_URL": "https://cloud.uipath.com/identity_", "UIPATH_ORCHESTRATOR_URL": "https://cloud.uipath.com/org/tenant/orchestrator_", "UIPATH_CLIENT_ID": "client", "UIPATH_CLIENT_SECRET": "private-client-secret", "UIPATH_FOLDER_ID": "123"}
        calls = []
        def transport(url, *args, **kwargs):
            calls.append(url)
            return (200, {}, b'{"access_token":"private-access-token"}') if url.endswith("/connect/token") else (200, {}, b'{"Id":12345,"State":"Successful","StartTime":null,"EndTime":null}')
        result = job_status(12345, environ=env, transport=transport)
        self.assertEqual(result["state"], "Successful")
        self.assertNotIn("token", json.dumps(result))
        self.assertTrue(calls[1].endswith("/odata/Jobs(12345)"))


if __name__ == "__main__": unittest.main()
