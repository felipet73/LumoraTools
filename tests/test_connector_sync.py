"""Portable conformance tests for future connector adapters (no Blender dependency)."""
import base64
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / "blender/lumora_blender/connector_sync.py"
spec = importlib.util.spec_from_file_location("connector_sync", path)
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class SyncTests(unittest.TestCase):
    def test_document_and_legacy_identity(self):
        one = dict(model="A", source="42")
        other = dict(model="B", source="42")
        legacy = dict(source="43")
        ix = sync.SourceIndex([other, one, legacy], "A", "source", "model")
        self.assertIs(ix.resolve("42"), one)
        self.assertIs(ix.resolve("43"), legacy)
        self.assertIsNone(ix.resolve("absent"))
        duplicate = sync.SourceIndex([one, one.copy()], "A", "source", "model")
        with self.assertRaisesRegex(sync.SyncError, "DUPLICATE"):
            duplicate.resolve("42")

    def test_multi_block_and_replay(self):
        with patch.object(sync, "BLOCK", 13):
            snap = sync.Snapshot("test", "model", False, ({"id": str(i), "value": "水"} for i in range(5001)))
            self.addCleanup(snap.close)
            with self.assertRaisesRegex(sync.SyncError, "SEQUENCE"):
                snap.read(1, 13)
            data = bytearray()
            while len(data) < snap.total:
                i = snap.index
                reply = snap.read(i, len(data))
                self.assertEqual(reply, snap.read(i, len(data)))
                data.extend(base64.b64decode(reply["data"]))
                self.assertEqual(len(data), reply["bytes"])
            self.assertEqual(len(data.splitlines()), 5001)
            self.assertIn("水".encode(), data)
            with self.assertRaisesRegex(sync.SyncError, "SEQUENCE"):
                snap.read(0, 0)

    def test_bad_or_oversized_snapshot(self):
        for code, rows in [("EMPTY", []), ("DUPLICATE", [{"id": "x"}] * 2)]:
            with self.assertRaisesRegex(sync.SyncError, code):
                sync.Snapshot("t", "m", True, rows)
        for limit, code in (("LINE", "PIECE_LIMIT"), ("LIMIT", "TRANSFER_LIMIT"), ("MAX_ITEMS", "TRANSFER_LIMIT")):
            with patch.object(sync, limit, 0), self.assertRaisesRegex(sync.SyncError, code):
                sync.Snapshot("t", "m", True, [{"id": "x"}])
