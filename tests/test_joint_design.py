"""Commercial trials with synthetic PDF transcriptions, never product endorsements."""

import unittest
from copy import deepcopy
from test_joint_catalog import PROJECT, CONTEXT, RULES, example, lib, j, f, variant
from analytical_addon import joint_design as design


def documents():
    source = lib.parse(PROJECT, CONTEXT, example(), RULES)
    files = []
    for kind in lib.HEADERS:
        for i, item in enumerate(source[kind]):
            file = dict(item["source"], name=kind + ".pdf")
            row = {k: item[k] if item[k] is not None else "" for k in lib.HEADERS[kind]}
            if kind == "catalog":
                row["largoMM"] = [13, 16, 90][i]
            extraction = dict(
                provider="Simulación",
                model="Demo",
                reviewed=True,
                values={"barraMM": dict(value=str(row["barraMM"]), quote=f"Ø {row['barraMM']} mm")},
            )
            files.append(dict(source=file, page=i + 1, record=row, kind=kind, extraction=extraction))
    return files


def library():
    return dict(lib.parse(PROJECT, CONTEXT, documents(), RULES), chosen={}, asOf="2026-02-01")


class Commercial(unittest.TestCase):
    def test_trace_and_review(self):
        docs = documents()
        docs[0]["record"]["barraMM"] = 16
        item = lib.parse(PROJECT, CONTEXT, docs, RULES)["catalog"][0]
        self.assertEqual(item["barraMM"], 16)
        self.assertEqual(item["extraction"]["values"]["barraMM"]["value"], "14.0")
        self.assertEqual(item["source"]["index"], 1)
        for bad in (dict(reviewed=False), dict(values={"bad": {}}), dict(model="")):
            with self.assertRaises(ValueError):
                lib.parse(
                    PROJECT, CONTEXT, [dict(docs[0], extraction=dict(docs[0]["extraction"], **bad))], RULES
                )
        with self.assertRaises(ValueError):
            lib.parse(PROJECT, CONTEXT, docs + [docs[0]], RULES)
        docs[-1]["extraction"]["values"]["validoHasta"] = dict(value="", quote="01/02/23")
        docs[-1]["record"]["validoHasta"] = ""
        with self.assertRaises(ValueError):
            lib.parse(PROJECT, CONTEXT, docs, RULES)
        docs[-1]["record"]["validoHasta"] = "2023-02-01"
        docs[-1]["record"]["fecha"] = "2022-01-01"
        lib.parse(PROJECT, CONTEXT, docs, RULES)
        docs[1]["source"]["version"] += 1
        with self.assertRaises(ValueError):
            lib.parse(PROJECT, CONTEXT, docs, RULES)

    def test_ranking_and_evidence(self):
        book = library()
        part = lib.device("acoplador", 20, 38, 80, 3, 630)
        for kind in ("test", "catalog"):
            opt = dict(book[kind][-1], referencia="Alternativa")
            if kind == "catalog":
                opt["largoMM"] = 110
            book[kind].append(opt)

        def order(pin=None):
            groups = lib.evaluate(book, [dict(host="c", device=part)], today=book["asOf"])
            groups[0]["pin"] = pin
            return [item["acoplador", 20] for item in design.ranked(groups, RULES, book["asOf"])]

        first, second = order()
        self.assertEqual(first[1]["largoMM"], 90)
        self.assertEqual(order(second[0]), [second])
        book["test"][-2]["resultado"] = "NO APTO"
        self.assertEqual(order(), [second])
        book["test"][-1]["lote"] = "Otro"
        with self.assertRaises(design.Unavailable):
            order()

    def test_physical_redesign_and_fallback(self):
        model, initial = variant(4, 0.5, 4, 20)
        _, cages, _ = f.resize.finish(j.search(model, initial, 9000, True, None, {}, dict(mechanical=True)))
        copy = deepcopy(cages)
        book = library()
        # A bulky sleeve cannot maintain the cover even though the reports are acceptable.
        book["catalog"][-1]["largoMM"] = 150
        for key in ("test", "catalog"):
            other = dict(book[key][-1], referencia="Interferencia")
            if key == "catalog":
                other.update(exteriorMM=58, largoMM=80)
            book[key].append(other)
        updated, new, stats, report, summary = f.resize.finish(design.search(model, cages, book, {}, 1))
        self.assertEqual(summary["attempt"], 2)
        self.assertEqual(copy, cages)
        self.assertNotIn("jointLibrary", model)
        self.assertEqual(stats["after"]["outside"], 0)
        self.assertEqual([g["length"] for g in report["jointReview"]["groups"]], [150, 13, 16])
        self.assertEqual(design.distribution(report), design.distribution(j.checks.audit(model, cages)))
        self.assertEqual(updated["jointLibrary"]["revision"], j.checks.fingerprint(updated, new))
        self.assertTrue(all(g["state"] == "OK" for g in report["jointReview"]["groups"]))
        with self.assertRaises(design.Unavailable):
            f.resize.finish(design.search(model, cages, book, {stats["changed"][0]: "locked"}, 1))
