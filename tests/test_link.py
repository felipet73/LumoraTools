"""Lumora Link bridge tests: real HTTP on 127.0.0.1, no third-party packages."""

import http.client
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "link"))

from lumora_link import LinkError, LinkServer, MainThreadQueue, panel_url  # noqa: E402

ORIGIN = "https://app.lumoranet.test"


def request(server, method="POST", body=None, headers=None, path="/lumora", host=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    h = {"Host": host or f"127.0.0.1:{server.port}"}
    h.update(headers or {})
    conn.request(method, path, body=data, headers=h)
    res = conn.getresponse()
    raw = res.read()
    conn.close()
    return res, (json.loads(raw) if raw else None)


class LinkTest(unittest.TestCase):
    def setUp(self):
        def boom(_m):
            raise RuntimeError("secret traceback")

        def no_doc(_m):
            raise LinkError("NO_DOCUMENT")

        self.server = LinkServer(
            "blender",
            "Blender",
            {"info": lambda m: {"document": "casa.blend", "echo": m.get("x")}, "boom": boom, "nodoc": no_doc},
            web_url=ORIGIN + "/tools/",
        )
        self.server.start()
        self.auth = {"X-Lumora-Token": self.server.token, "Origin": ORIGIN, "Content-Type": "application/json"}

    def tearDown(self):
        self.server.stop()

    def test_hello_and_action(self):
        res, reply = request(self.server, body={"type": "lumora.blender.hello", "id": "1"}, headers=self.auth)
        self.assertEqual(res.status, 200)
        self.assertEqual(res.getheader("Access-Control-Allow-Origin"), ORIGIN)
        self.assertEqual(reply, {"type": "lumora.blender.hello.result", "id": "1", "ok": True, "result": {"host": "Blender"}})
        _, reply = request(self.server, body={"type": "lumora.blender.info", "id": "2", "x": 5}, headers=self.auth)
        self.assertEqual(reply["result"], {"document": "casa.blend", "echo": 5})

    def test_authenticated_interior_glb(self):
        payload = {"type": "lumora.blender.export", "id": "glb1", "format": "glb", "transfer": "interior-glb-v1"}
        data = b"glTF\0\xff" * 1024
        self.server.handlers["export"] = lambda m: {"name": "Salón.glb", "binary": data}
        for blocked, status in [({"X-Lumora-Token": "wrong"}, 401), ({"Origin": "http://localhost:4302"}, 403)]:
            res, _ = request(self.server, body=payload, headers={**self.auth, **blocked})
            self.assertEqual(res.status, status)
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=5)
        try:
            conn.request("POST", "/lumora", json.dumps(payload), self.auth)
            res = conn.getresponse()
            self.assertEqual(res.status, 200)
            self.assertEqual(res.getheader("Content-Type"), "model/gltf-binary")
            self.assertEqual(int(res.getheader("Content-Length")), len(data))
            self.assertEqual(res.getheader("Access-Control-Expose-Headers"), "X-Lumora-Export")
            self.assertEqual(json.loads(res.getheader("X-Lumora-Export")), {
                "id": "glb1", "type": "lumora.blender.export.result", "ok": True, "result": {"name": "Salón.glb"},
            })
            self.assertEqual(res.read(), data)
        finally:
            conn.close()

    def test_glb_part_is_authenticated_and_bound_to_transfer(self):
        data = b"\xff\0" * 2048
        payload = {"type": "lumora.blender.glbPart", "id": "g2", "transferId": "x", "index": 3}
        self.server.handlers["glbPart"] = lambda m: {
            "transferId": m["transferId"], "index": m["index"], "digest": "checksum", "binary": data,
        }
        for forbidden, status in [({"X-Lumora-Token": "bad"}, 401), ({"Origin": "http://localhost:4302"}, 403)]:
            res, _ = request(self.server, body=payload, headers={**self.auth, **forbidden})
            self.assertEqual(res.status, status)
        conn = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=5)
        try:
            conn.request("POST", "/lumora", json.dumps(payload), self.auth)
            res = conn.getresponse()
            self.assertEqual(res.status, 200)
            self.assertEqual(res.getheader("Content-Type"), "model/gltf-binary")
            meta = json.loads(res.getheader("X-Lumora-Export"))
            self.assertEqual(meta["id"], "g2")
            self.assertEqual(meta["result"], {"transferId": "x", "index": 3, "digest": "checksum"})
            self.assertEqual(res.read(), data)
        finally:
            conn.close()

    def test_errors_are_codes(self):
        _, reply = request(self.server, body={"type": "lumora.blender.nodoc", "id": "3"}, headers=self.auth)
        self.assertEqual((reply["ok"], reply["error"]), (False, "NO_DOCUMENT"))
        _, reply = request(self.server, body={"type": "lumora.blender.boom", "id": "4"}, headers=self.auth)
        self.assertEqual(reply["error"], "HOST_ERROR")
        self.assertNotIn("secret", json.dumps(reply))
        _, reply = request(self.server, body={"type": "lumora.blender.nada", "id": "5"}, headers=self.auth)
        self.assertEqual(reply["error"], "UNKNOWN_ACTION")
        _, reply = request(self.server, body={"type": "lumora.archicad.info", "id": "6"}, headers=self.auth)
        self.assertEqual(reply["error"], "BAD_REQUEST")

    def test_token_origin_and_host_are_checked(self):
        bad_token = {**self.auth, "X-Lumora-Token": "x" * 32}
        res, _ = request(self.server, body={"type": "lumora.blender.info", "id": "1"}, headers=bad_token)
        self.assertEqual(res.status, 401)
        evil = {**self.auth, "Origin": "https://evil.example"}
        res, _ = request(self.server, body={"type": "lumora.blender.info", "id": "1"}, headers=evil)
        self.assertEqual(res.status, 403)
        res, _ = request(
            self.server, body={"type": "lumora.blender.info", "id": "1"}, headers=self.auth, host="evil.example"
        )
        self.assertEqual(res.status, 403)
        res, _ = request(self.server, method="GET", headers=self.auth)
        self.assertEqual(res.status, 404)
        res, _ = request(self.server, body=b"{not json", headers=self.auth)
        self.assertEqual(res.status, 400)
        # The size is checked before reading the body.
        res, _ = request(self.server, body=b"{}", headers={**self.auth, "Content-Length": str(1024 * 1024 + 1)})
        self.assertEqual(res.status, 413)

    def test_preflight_allows_private_network(self):
        headers = {
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Private-Network": "true",
        }
        res, _ = request(self.server, method="OPTIONS", headers=headers)
        self.assertEqual(res.status, 204)
        self.assertEqual(res.getheader("Access-Control-Allow-Private-Network"), "true")
        self.assertIn("X-Lumora-Token", res.getheader("Access-Control-Allow-Headers"))
        res, _ = request(self.server, method="OPTIONS", headers={**headers, "Origin": "https://evil.example"})
        self.assertEqual(res.status, 403)

    def test_local_autocad_can_only_request_blender_glb(self):
        local = LinkServer("blender", "Blender", {"export": lambda _: {"name": "test.glb"}})
        cad = "http://127.0.0.1:4302"
        self.assertNotIn(cad, self.server.origins)
        self.assertNotIn(cad, LinkServer("archicad", "Archicad", {}).origins)
        local.start()
        try:
            headers = {"Origin": cad, "X-Lumora-Token": local.token}
            body = {"type": "lumora.blender.export", "format": "glb", "id": "1"}
            self.assertEqual(request(local, method="OPTIONS", headers=headers)[0].status, 204)
            self.assertEqual(request(local, body=body, headers={"Origin": cad})[0].status, 401)
            self.assertEqual(request(local, body=body, headers=headers)[1]["result"]["name"], "test.glb")
            for denied in ({"format": "ifc"}, {"type": "lumora.blender.import"}):
                self.assertEqual(request(local, body={**body, **denied}, headers=headers)[0].status, 403)
        finally:
            local.stop()

    def test_panel_url_keeps_the_token_in_the_fragment(self):
        url = self.server.panel_url()
        self.assertTrue(url.startswith(ORIGIN + "/tools/blender/#link="))
        self.assertIn("&token=" + self.server.token, url)
        self.assertEqual(panel_url("http://127.0.0.1:4305", "archicad", 48731, "t"), "http://127.0.0.1:4305/tools/archicad/#link=48731&token=t")
        with self.assertRaises(ValueError):
            panel_url("http://example.com/tools/", "blender", 1, "t")

    def test_next_port_when_busy(self):
        other = LinkServer("blender", "Blender", {}, web_url=ORIGIN, port_range=(self.server.port, self.server.port + 5))
        try:
            self.assertGreater(other.start(), self.server.port)
        finally:
            other.stop()


class MainThreadQueueTest(unittest.TestCase):
    def test_jobs_run_where_drain_is_called(self):
        q = MainThreadQueue()
        results = []
        main = threading.get_ident()

        def worker():
            results.append(q.submit(lambda: threading.get_ident(), timeout=5))

        t = threading.Thread(target=worker)
        t.start()
        while t.is_alive():
            q.drain()
            t.join(0.01)
        self.assertEqual(results, [main])

    def test_exceptions_reach_the_caller(self):
        q = MainThreadQueue()
        errors = []

        def worker():
            try:
                q.submit(lambda: (_ for _ in ()).throw(LinkError("NO_ELEMENTS")), timeout=5)
            except LinkError as exc:
                errors.append(exc.code)

        t = threading.Thread(target=worker)
        t.start()
        while t.is_alive():
            q.drain()
            t.join(0.01)
        self.assertEqual(errors, ["NO_ELEMENTS"])


if __name__ == "__main__":
    unittest.main()
