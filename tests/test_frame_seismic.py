"""Signed global response and effective mass checks independent of the desktop clients."""

import csv
import math
import unittest
from io import BytesIO, StringIO
from zipfile import ZipFile

from test_frame import example, exchange
from test_frame_differences import packet
from analytical_addon import frame_modes, frame_seismic as seismic

limits = exchange.benchmark.DEFAULTS


def case_of(study, case, pair=(0, 1)):
    p = next(item for item in study["seismic"] if item["pair"] == list(pair))
    return next(g for g in p["groups"] if g["case"] == case)


def modes(a, b, minimum=0.9):
    spec = dict(dofs=[[0, 0], [0, 1]], masses=[4, 4])
    modal = dict(a, spec=spec)
    model = dict(result=dict(modal=modal))
    matches = frame_modes.review(modal, [b], minimum)
    return seismic.modal_group(model, [modal, b], 0, 1, dict(limits, mac=minimum), matches)


class Seismic(unittest.TestCase):
    def test_reaction_equilibrium_drift_and_signed_combinations(self):
        m = example()
        m["comparison"] = exchange.review(m, packet(m, "OpenSees 3.8"))
        other = packet(m, "ETABS")
        for r in other["rows"]:
            if r["case"] == "EX":
                if "reaction" in r:
                    r["reaction"][0] *= -1
                else:
                    r["displacement"][0] += 0.003
        s = exchange.review(m, other)
        ex = case_of(s, "EX")
        self.assertEqual(ex["outside"], 2)
        self.assertIn("opuestos", " ".join(ex["notes"]))
        self.assertIn("configuración de ETABS", " ".join(ex["notes"]))
        self.assertAlmostEqual(ex["rows"][0]["a"], m["result"]["seismic"]["directions"]["x"]["base"])
        self.assertAlmostEqual(ex["rows"][2]["delta"], 1000)
        self.assertAlmostEqual(case_of(s, "5 EX−")["rows"][2]["delta"], -1000)
        self.assertAlmostEqual(case_of(s, "5 EX+")["rows"][2]["delta"], 1000)
        self.assertEqual(case_of(s, "EX", (0, 2))["outside"], 0)
        self.assertAlmostEqual(case_of(s, "EX", (1, 2))["rows"][2]["delta"], -1000)
        self.assertEqual(case_of(s, "Servicio D+L")["outside"], 0)
        self.assertTrue(case_of(s, "Modal XY")["missing"])
        with ZipFile(BytesIO(exchange.export(dict(m, comparison=s), "zip"))) as z:
            rows = list(csv.DictReader(StringIO(z.read("respuesta.csv").decode("utf-8-sig"))))
            self.assertTrue(
                any(
                    r["motor A"] == "ETABS"
                    and r["caso"] == "EX"
                    and r["estado"] == "Revisar"
                    and r["motor B"] == "OpenSees"
                    for r in rows
                )
            )
            self.assertIn('id="lateralRows"', z.read("memoria.html").decode())

    def test_missing_observations_do_not_become_zero(self):
        m = example()
        other = packet(m, "ETABS")
        reaction = next(r for r in other["rows"] if r["case"] == "EX" and "reaction" in r)
        del reaction["reaction"]
        s = exchange.review(m, other)
        self.assertEqual(case_of(s, "EX")["missing"], 2)
        self.assertIsNone(case_of(s, "5 EX−")["rows"][0]["delta"])
        self.assertEqual(case_of(s, "EY")["missing"], 0)
        other["rows"].remove(
            next(
                r for r in other["rows"] if r["case"] == "EX" and "reaction" not in r and r is not reaction
            )
        )
        self.assertEqual(case_of(exchange.review(m, other), "EX")["missing"], 4)
        m["nodes"][0]["xyz"][2] -= 0.1
        ex = case_of(exchange.review(m, packet(m, "ETABS")), "EX")
        self.assertEqual(ex["missing"], 2)
        self.assertIsNotNone(ex["rows"][0]["a"])
        self.assertIn("cota común", " ".join(ex["notes"]))

    def test_sign_axes_units_and_local_stiffness(self):
        for b, expected in [
            ([-12, 0, 1], "opuestos"),
            ([0, -12, 1], "intercambiadas"),
            ([12000, 0, 1], "1000"),
            ([12, 0, 200], "diafragmas"),
        ]:
            check = seismic.static_group("EX", ["Vx", "Vy", "Piso 2"], [12, 0, 1], b, limits, True)
            self.assertIn(expected, " ".join(check["notes"]))
        self.assertEqual(seismic.combine({"D": [[1, None]], "L": [[-1, 2]]}, {"D": 1, "L": 1}), [[0, None]])

    def test_mass_uses_whole_vector_and_directional_denominator(self):
        spec = dict(masses=[1, 1, 3, 3], dofs=[[1, 0], [1, 1], [2, 0], [2, 1]])
        vectors = dict(shapes=[[2, 0, 0, 0], [0, -3, 0, -3], [3, 0, -1, 0], [1, 1, 1, 1]])
        self.assertEqual(seismic.participation(spec, vectors), [(25, 0), (0, 100), (0, 0), (50, 50)])
        self.assertEqual(seismic.metric("X", "%", 90, 90.5, limits)["state"], "Dentro")
        self.assertEqual(seismic.metric("X", "%", 90, 90.51, limits)["state"], "Revisar")

    def test_pairing_sign_order_degeneracy_and_absolute_mass_margin(self):
        base = dict(periods=[1, 0.6], shapes=[[1, 0], [0, 1]])
        alternate = dict(periods=[0.6, 1], shapes=[[0, 3], [-4, 0]])
        result = modes(base, alternate)
        self.assertEqual((result["outside"], result["missing"]), (0, 0))
        self.assertIn("1 ↔ 2", result["rows"][0]["label"])
        self.assertEqual([r["b"] for r in result["rows"][-2:]], [100, 100])
        rotated = dict(periods=[1, 0.6], shapes=[[1, 1], [-1, 1]])
        self.assertGreater(modes(base, rotated)["missing"], 0)
        a = dict(base, periods=[1, 1])
        b = dict(rotated, periods=[1, 1])
        repeated = modes(a, b)
        self.assertEqual((repeated["outside"], repeated["missing"]), (0, 0))
        self.assertIn("conjunta", " ".join(repeated["notes"]))
        shift = modes(base, dict(base, periods=[1.2, 0.6]))
        self.assertIn("rigidez modal", " ".join(shift["notes"]))
        angle = 0.15
        u, v = math.cos(angle), math.sin(angle)
        perturb = dict(base, shapes=[[u, v], [-v, u]])
        change = modes(base, perturb)
        self.assertEqual(change["outside"], 4)
        self.assertIn("torsional", " ".join(change["notes"]))

    def test_external_pair_gets_independent_matching_and_missing_modes(self):
        a = dict(periods=[1, 0.7], shapes=[[1, 0], [0, 1]])
        b = dict(periods=[1, 0.7], shapes=[[1, 1], [-1, 1]])
        m = dict(result=dict(modal=dict(a, spec=dict(masses=[1, 1], dofs=[[1, 0], [1, 1]]))))
        direct = seismic.modal_group(m, [a, b, b], 1, 2, limits, [])
        self.assertEqual(direct["missing"], 0)
        self.assertEqual(direct["outside"], 0)
        shorter = modes(a, dict(periods=[1], shapes=[[1, 0]]))
        self.assertEqual(shorter["rows"][-1]["state"], "Pendiente")
        self.assertIn("distinto número", " ".join(shorter["notes"]))
