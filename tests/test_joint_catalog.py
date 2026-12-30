"""Synthetic records only. No manufacturer qualification is implied."""

from base64 import b64encode
from hashlib import sha256
import unittest
import uuid
from test_steel_continuity import variant, f
from analytical_addon import joint_catalog as lib, steel_joints as j, frame_ifc

PROJECT = str(uuid.UUID(int=17))
CONTEXT = str(uuid.UUID(int=18))
RULES = dict(
    grado="G420", fuMPa=630, protocolo="DEMO-R", ciclos=25, minFy=-0.5, maxFy=0.9, deslizamientoMM=0.25
)


def packet(kind, rows, idx):
    headers = lib.HEADERS[kind]
    csv = (
        ";".join(headers)
        + "\n"
        + "\n".join(";".join(str(r.get(k, "")) for k in headers) for r in rows)
        + "\n"
    )
    raw = csv.encode()
    return dict(
        kind=kind,
        source=dict(
            id=str(uuid.UUID(int=idx)),
            folderId="documents",
            version=3,
            name=f"{kind}.csv",
            digest=sha256(raw).hexdigest(),
        ),
        content=b64encode(raw).decode(),
    )


def example():
    items = []
    tests = []
    for kind, bar, outer, length, area in (
        ("cabeza", 14, 32, 12, 630),
        ("cabeza", 20, 45, 15, 1270),
        ("acoplador", 20, 38, 80, ""),
    ):
        shared = dict(
            tipo=kind,
            fabricante="Ejemplo sintético",
            referencia="PRUEBA-" + kind + str(bar),
            lote="S1",
            grado="G420",
            barraMM=bar,
        )
        items.append(
            dict(
                shared,
                exteriorMM=outer,
                largoMM=length,
                fyMPa=420,
                fuMPa=630,
                resistenciaKN=230,
                areaNetaMM2=area,
                calificacion="TIPO 2" if kind == "acoplador" else "ASTM A970",
            )
        )
        tests.append(
            dict(
                shared,
                informe="R" + str(len(tests)),
                laboratorio="Simulación",
                fecha="2025-02-03",
                validoHasta="2099-01-01",
                protocolo="DEMO-R",
                ciclos=30,
                minKN=-80,
                maxKN=140,
                residualKN=220,
                deslizamientoMM=0.17,
                resultado="APTO",
            )
        )
    return [packet("catalog", items, 1), packet("test", tests, 2)]


class Files(unittest.TestCase):
    def setUp(self):
        self.library = lib.parse(PROJECT, CONTEXT, example(), RULES)
        self.rows = [dict(device=lib.device("acoplador", 20, 38, 80, 6, 630), host="C")]

    def state(self, choice=None):
        return lib.evaluate(self.library, self.rows, choice, today="2026-01-01")[0]

    def test_matching_requires_entire_key(self):
        self.assertEqual(self.state()["state"], "OK")
        for k in lib.KEYS:
            item = self.library["test"][-1]
            saved = item[k]
            item[k] = "other" if k != "barraMM" else 19
            self.assertEqual(self.state()["state"], "REVISAR")
            item[k] = saved

    def test_every_test_and_failure_observable(self):
        for k, v in dict(
            resultado="NO APTO",
            ciclos=1,
            minKN=-30,
            maxKN=40,
            residualKN=185,
            protocolo="Z",
            deslizamientoMM=0.5,
        ).items():
            tests = self.library["test"]
            tests.append(dict(tests[-1], **{k: v}))
            opt = self.state()["options"][0]
            self.assertEqual(opt["state"], "FUERA", k)
            self.assertEqual(self.state({self.rows[0]["device"]["group"]: opt["id"]})["state"], "FUERA")
            tests.pop()
        self.library["test"][-1]["validoHasta"] = "2025-08-01"
        self.assertEqual(self.state()["options"][0]["state"], "REVISAR")

    def test_head_geometry_and_net_area(self):
        self.rows[0]["device"] = lib.device("cabeza", 14, 32, 12, 3)
        self.assertEqual(self.state()["state"], "OK")
        for k, v in dict(
            areaNetaMM2=500, exteriorMM=31, largoMM=15, calificacion="TIPO 2", resistenciaKN=80
        ).items():
            p = self.library["catalog"][0]
            old = p[k]
            p[k] = v
            self.assertEqual(self.state()["options"][0]["state"], "FUERA")
            p[k] = old

    def test_ambiguous_choice_is_not_automatic(self):
        for field in ("test", "catalog"):
            rows = self.library[field]
            rows.append(dict(rows[-1], fabricante="Otra marca"))
        self.assertFalse(self.state()["selected"])
        opt = self.state()["options"][1]
        self.assertEqual(self.state({self.rows[0]["device"]["group"]: opt["id"]})["state"], "OK")

    def test_invalid_sources_and_rules(self):
        for changes in [dict(ciclos=0), dict(minFy=2), dict(fuMPa=float("nan")), dict(deslizamientoMM=-1)]:
            with self.assertRaises(ValueError):
                lib.parse(PROJECT, CONTEXT, example(), dict(RULES, **changes))
        packets = example()
        with self.assertRaises(ValueError):
            lib.parse(PROJECT, CONTEXT, packets + packets, RULES)
        packets[1]["source"]["digest"] = "f" * 64
        with self.assertRaises(ValueError):
            lib.parse(PROJECT, CONTEXT, packets, RULES)

    def test_manual_pdf_page(self):
        packet = example()[0]
        record = self.library["catalog"][0].copy()
        record.pop("source")
        packet["source"]["name"] = "Documento.pdf"
        packet.update(page=2, record=record)
        result = lib.parse(PROJECT, CONTEXT, [packet], RULES)
        self.assertEqual(result["catalog"][0]["source"]["index"], 2)
        packet["page"] = 0
        with self.assertRaises(ValueError):
            lib.parse(PROJECT, CONTEXT, [packet], RULES)


class Frame(unittest.TestCase):
    def test_saved_snapshot_fingerprint_and_ifc(self):
        from ifcopenshell import file
        from ifcopenshell.util.element import get_psets

        model, cages = variant(4, 0.5, 4, 20)
        _, new, _ = f.resize.finish(j.search(model, cages, 9000, True, None, {}, dict(mechanical=True)))
        old = j.checks.audit(model, new)
        library = lib.parse(PROJECT, CONTEXT, example(), RULES)
        model["jointLibrary"] = dict(
            library, revision=j.checks.fingerprint(model, new), chosen={}, asOf="2026-01-01"
        )
        audit = j.checks.audit(model, new)
        groups = audit["jointReview"]["groups"]
        self.assertEqual(sum(g["count"] for g in groups if g["state"] == "OK"), 216)
        self.assertEqual(old["summary"]["pending"] - audit["summary"]["pending"], 48)
        self.assertEqual(audit["summary"]["outside"], old["summary"]["outside"])
        snapshot = file.from_string(frame_ifc.snapshot(model, new).decode())
        self.assertTrue(
            all(
                get_psets(h)["Lumora_Dispositivo"]["Lote"] == "S1"
                for h in snapshot.by_type("IfcMechanicalFastener")
            )
        )
        model["jointLibrary"]["revision"] = "old"
        stale = j.checks.audit(model, new)
        self.assertTrue(stale["jointReview"]["stale"])
        self.assertEqual(stale["summary"], old["summary"])
