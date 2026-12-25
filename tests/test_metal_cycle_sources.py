"""Synthetic document provenance for project-specific anchor checks."""

import unittest
import test_frame  # noqa: F401
from analytical_addon import metal_cycle_sources as sources

PROJECT = "10000000-0000-4000-8000-000000000001"
DOC = "20000000-0000-4000-8000-000000000002"


def citation(field="test", **kwargs):
    return dict(dict(field=field, page=47, quote="12 × 0 a 150 kN", edited=False), **kwargs)


def example(*citations, **kwargs):
    item = dict(
        id=DOC, name="Prueba.pdf", digest="f" * 64, version=3, kind="test", citations=list(citations)
    )
    return dict(projectId=PROJECT, refs=[dict(item, **kwargs)])


class CycleSources(unittest.TestCase):
    def test_public_summary_excludes_quotes_and_unknown_fields(self):
        evidence = sources.evidence(
            example(citation(), citation(page=48, edited=True), url="ignore"), "bolt"
        )
        self.assertNotIn("url", evidence["refs"][0])
        public = sources.sources(dict(evidence=evidence))
        self.assertEqual(
            public, [dict(id=DOC, name="Prueba.pdf", version=3, kind="test", pages=[47, 48], edited=True)]
        )
        self.assertEqual(sources.sources({}), [])

    def test_rejects_invalid_citations(self):
        for doc in (
            example(),
            example(citation(), version=-1),
            example(citation(), digest="bad"),
            example(citation(page=0)),
            example(citation(quote="")),
            example(citation(edited=1)),
            example(citation("lot"), citation("lot")),
            example(citation("outerMM")),
            example(citation("test"), kind="sheet"),
            example(citation("slipMM"), kind="demand"),
            example(citation("demand")),
            example(citation("requiredGrade"), kind="demand"),
        ):
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                sources.evidence(doc, "bolt")

    def test_separate_project_and_manual_sources(self):
        first = dict(evidence=example(citation()))
        second = dict(evidence=dict(example(citation()), projectId=DOC))
        self.assertIsNone(sources.project_id({"support": dict(bolt={"product": "manual"})}))
        self.assertEqual(sources.project_id({"A": dict(sleeve=first)}), PROJECT)
        with self.assertRaises(ValueError):
            sources.project_id({"A": dict(bolt=first, sleeve=second)})
        with self.assertRaises(ValueError):
            sources.project_id({"A": dict(bolt=first), "B": dict(bolt=second)})
