"""Archicad companion tests against a fake Archicad JSON API server."""

import base64
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "archicad"))
sys.path.insert(0, os.path.join(HERE, "..", "link"))

from lumora_archicad.client import ArchicadClient  # noqa: E402
from lumora_archicad.commands import ArchicadActions  # noqa: E402
from lumora_link import LinkError, LinkServer  # noqa: E402

GUIDS = {"Wall": ["W1", "W2"], "Slab": ["S1"], "Door": ["D1"]}


class FakeArchicad(BaseHTTPRequestHandler):
    tapir = True
    calls: list = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeArchicad.calls.append(body)
        cmd, params = body["command"], body.get("parameters") or {}
        ok, result = True, {}
        if cmd == "API.IsAlive":
            result = {"isAlive": True}
        elif cmd == "API.GetProductInfo":
            result = {"version": 27, "buildNumber": 4001, "languageCode": "INT"}
        elif cmd == "API.GetElementsByType":
            result = {"elements": [{"elementId": {"guid": g}} for g in GUIDS.get(params["elementType"], [])]}
        elif cmd == "API.GetPropertyIds":
            names = [p["nonLocalizedName"] for p in params["properties"]]
            result = {"properties": [{"propertyId": {"guid": "P-" + n}} if n != "General_Thickness" else {"error": {}} for n in names]}
        elif cmd == "API.GetPropertyValuesOfElements":
            rows = []
            for el in params["elements"]:
                g = el["elementId"]["guid"]
                rows.append(
                    {
                        "propertyValues": [
                            {"propertyValue": {"value": "ID-" + g, "status": "normal"}},
                            {"propertyValue": {"value": 0.2, "status": "normal"}},
                            {"propertyValue": {"value": 2.7, "status": "normal"}},
                        ]
                    }
                )
            result = {"propertyValuesForElements": rows}
        elif cmd == "API.ExecuteAddOnCommand":
            name = params["addOnCommandId"]["commandName"]
            if not FakeArchicad.tapir:
                ok = False
            elif name == "GetProjectInfo":
                result = {"addOnCommandResponse": {"projectName": "Edificio Alfa", "projectLocation": "C:/p/alfa.pln"}}
            elif name == "PublishPublisherSet":
                out = params["addOnCommandParameters"]["outputPath"]
                with open(os.path.join(out, "alfa.ifc"), "w") as fh:
                    fh.write("ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n")
                result = {"addOnCommandResponse": {"success": True}}
        else:
            ok = False
        reply = {"succeeded": ok, "result": result} if ok else {"succeeded": False, "error": {"code": 1, "message": "no"}}
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ArchicadTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeArchicad)
        threading.Thread(target=cls.fake.serve_forever, daemon=True).start()
        cls.port = cls.fake.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.fake.shutdown()
        cls.fake.server_close()

    def setUp(self):
        FakeArchicad.tapir = True
        self.client = ArchicadClient()
        self.client.find([1, self.port])
        self.actions = ArchicadActions(self.client)

    def test_find_skips_closed_ports(self):
        self.assertEqual(self.client.port, self.port)

    def test_info(self):
        info = self.actions.info({})
        self.assertEqual(info["host"], "Archicad")
        self.assertEqual(info["document"], "Edificio Alfa")
        self.assertEqual(info["elements"], 4)
        self.assertEqual(info["details"]["Muros"], 2)
        self.assertEqual(info["details"]["Tapir"], "Instalado")

    def test_info_without_tapir(self):
        FakeArchicad.tapir = False
        info = self.actions.info({})
        self.assertEqual(info["document"], "Proyecto de Archicad")
        self.assertIn("No instalado", info["details"]["Tapir"])

    def test_takeoff(self):
        summary, detail = self.actions.takeoff({})
        self.assertEqual(summary["rows"], [["Muros", 2], ["Losas", 1], ["Puertas", 1]])
        self.assertEqual(detail["columns"][:3], ["Tipo", "ID", "GUID"])
        self.assertEqual(detail["rows"][0][:5], ["Muros", "ID-W1", "W1", 0.2, 2.7])
        self.assertEqual(len(detail["rows"]), 4)

    def test_export_ifc_through_tapir(self):
        out = self.actions.export({"format": "ifc"})
        self.assertEqual(out["name"], "alfa.ifc")
        self.assertTrue(base64.b64decode(out["base64"]).startswith(b"ISO-10303-21"))
        publish = [c for c in FakeArchicad.calls if c.get("parameters", {}).get("addOnCommandId", {}).get("commandName") == "PublishPublisherSet"]
        self.assertEqual(publish[-1]["parameters"]["addOnCommandParameters"]["publisherSetName"], "IFC")

    def test_export_errors(self):
        FakeArchicad.tapir = False
        with self.assertRaises(LinkError) as ctx:
            self.actions.export({"format": "ifc"})
        self.assertEqual(ctx.exception.code, "TAPIR_MISSING")
        with self.assertRaises(LinkError) as ctx:
            self.actions.export({"format": "dwg"})
        self.assertEqual(ctx.exception.code, "EXPORT_UNSUPPORTED")

    def test_unreachable_archicad(self):
        client = ArchicadClient(port=1)
        actions = ArchicadActions(client)
        with self.assertRaises(LinkError) as ctx:
            actions.info({})
        self.assertEqual(ctx.exception.code, "ARCHICAD_UNREACHABLE")

    def test_through_the_link(self):
        server = LinkServer("archicad", "Archicad", self.actions.handlers(), web_url="https://app.lumoranet.test/tools/")
        reply = server.handle({"type": "lumora.archicad.takeoff", "id": "1"})
        self.assertTrue(reply["ok"])
        reply = server.handle({"type": "lumora.archicad.hello", "id": "2"})
        self.assertEqual(reply["result"], {"host": "Archicad"})


if __name__ == "__main__":
    unittest.main()
