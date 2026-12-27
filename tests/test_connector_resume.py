"""Durable transfer tests independent of Blender and Revit."""
import base64
import hashlib
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

pkg = types.ModuleType("resume_adapter")
pkg.__path__ = [str(Path(__file__).resolve().parents[1] / "blender/lumora_blender")]
sys.modules[pkg.__name__] = pkg
from resume_adapter import connector_resume as transport


class ResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = "1" * 32
        self.payload = self.root / (self.key + ".part")
        self.data = '{"id":"hormigón"}\n'.encode()
        self.binding = dict(transfer=self.key, document="rvt-A", direction="push", review=False,
                            selected=True, total=len(self.data), count=1,
                            digest=hashlib.sha256(self.data).hexdigest())
        self.commits = 0
        self.exports = 0

    def request(self, op, scene="scene", session="client", **kwargs):
        def publish(stream, count):
            self.assertEqual(stream.read(), self.data)
            self.commits += 1
            return {"count": count}

        def export():
            self.exports += 1
            return [{"id": "á"}]
        return transport.exchange(self.root, dict(self.binding, op=op, **kwargs),
                                  scene, session, export, publish)

    def append(self):
        return self.request("append", bytes=0, index=0, data=base64.b64encode(self.data).decode())

    def test_mesh_retry_is_bound_to_parent_and_detail(self):
        self.binding.update(retryOnly=True, retrySource="a"*32, detailPass=1)
        for change in (dict(retryOnly=False), dict(review=True), dict(retrySource=self.key),
                       dict(retrySource=""), dict(detailPass=0), dict(detailPass=True), dict(detailPass=4)):
            with self.assertRaisesRegex(transport.SyncError, "INVALID"):
                self.request("begin", **change)
        self.request("begin")
        self.append()
        for change in (dict(retrySource="b"*32), dict(detailPass=2)):
            with self.assertRaisesRegex(transport.SyncError, "SCOPE"):
                self.request("status", **change)
        for _ in range(2):
            self.request("commit", bytes=len(self.data), index=1)
        self.assertEqual(self.commits, 1)

    def test_partial_and_retry_scope_survive_resume(self):
        for invalid in (dict(omitted=-1), dict(omitted=True), dict(retryOnly=1),
                        dict(retryOnly=True, selected=False)):
            with self.assertRaisesRegex(transport.SyncError, "INVALID"):
                self.request("begin", **invalid)
        self.binding.update(omitted=2, retryOnly=True)
        self.request("begin")
        self.append()
        for change in (dict(omitted=0), dict(retryOnly=False)):
            with self.assertRaisesRegex(transport.SyncError, "SCOPE"):
                self.request("status", **change)
        self.assertTrue(self.request("status")["retryOnly"])
        self.assertEqual(self.request("status")["omitted"], 2)
        self.request("commit", bytes=len(self.data), index=1)
        self.assertEqual(self.commits, 1)

    def test_recover_ack_scope_and_idempotent_commit(self):
        self.request("begin")
        self.append()
        self.assertEqual(self.append()["bytes"], len(self.data))
        self.assertEqual(self.request("status")["bytes"], len(self.data))
        for change in [dict(scene="other"), dict(selected=False), dict(review=True),
                       dict(document="rvt-B"), dict(direction="pull")]:
            with self.assertRaisesRegex(transport.SyncError, "SCOPE"):
                self.request("status", **change)
        for _ in range(2):
            self.assertEqual(self.request("commit", bytes=len(self.data), index=1)["result"]["count"], 1)
        self.assertEqual(self.commits, 1)
        with self.assertRaisesRegex(transport.SyncError, "UNCERTAIN"):
            self.request("status", session="restarted")
        self.request("close")
        self.request("close")
        self.assertFalse(self.payload.exists())

    def test_corruption_and_path_input_never_publish(self):
        for key in ["../" + "a" * 29, "x" * 32]:
            with self.assertRaisesRegex(transport.SyncError, "INVALID"):
                self.request("begin", transfer=key)
        self.request("begin")
        self.append()
        self.payload.write_bytes(b"X" + self.data[1:])
        with self.assertRaisesRegex(transport.SyncError, "INTEGRITY"):
            self.request("commit", bytes=len(self.data), index=1)
        self.assertEqual(self.commits, 0)

    def test_download_is_frozen_and_expires(self):
        self.binding["direction"] = "pull"
        self.request("begin")
        self.request("begin")
        a = self.request("read", bytes=0, index=0)
        b = self.request("read", bytes=0, index=0, session="new")
        self.assertEqual(a, b)
        self.assertEqual(self.exports, 1)
        with patch.object(transport.time, "time", return_value=time.time() + 86500):
            with self.assertRaisesRegex(transport.SyncError, "EXPIRED"):
                self.request("status")
            transport.purge(self.root)
        self.assertFalse(self.payload.exists())
        with self.assertRaisesRegex(transport.SyncError, "EXPIRED"):
            self.request("status")

    def test_previous_tail_can_only_be_replaced_at_confirmed_boundary(self):
        self.request("begin")
        self.payload.write_bytes(b"partial write" * 10)
        with self.assertRaisesRegex(transport.SyncError, "SEQUENCE"):
            self.request("append", bytes=1, index=0, data="AA==")
        self.append()
        self.assertEqual(self.payload.read_bytes(), self.data)
