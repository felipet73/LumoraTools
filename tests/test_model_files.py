"""Models sent from Lumora to Blender: names, size limits and storage (no bpy needed)."""

import base64
import importlib.util
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "link"))

from lumora_link import LinkError, LinkServer  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "model_files", os.path.join(os.path.dirname(__file__), "..", "blender", "lumora_blender", "model_files.py")
)
mf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mf)


def code(fn, *args):
    try:
        fn(*args)
    except LinkError as exc:
        return exc.code
    return None


class ModelFilesTest(unittest.TestCase):
    def test_accepts_only_formats_blender_imports(self):
        self.assertEqual(mf.checked_name("Torre.IFC"), "Torre.IFC")
        self.assertEqual(mf.checked_name("escena.glb"), "escena.glb")
        self.assertEqual(mf.checked_name(r"..\..\malo\casa.fbx"), "casa.fbx")
        self.assertEqual(mf.checked_name("a:b.obj"), "a_b.obj")
        self.assertEqual(mf.checked_name(".ifc"), "modelo.ifc")
        self.assertLessEqual(len(mf.checked_name("x" * 300 + ".ifc")), 120)
        self.assertEqual(code(mf.checked_name, "planta.dwg"), "FORMAT_UNSUPPORTED")
        self.assertEqual(code(mf.checked_name, "script.py"), "FORMAT_UNSUPPORTED")
        self.assertEqual(code(mf.checked_name, ""), "INVALID_FILE")
        self.assertEqual(code(mf.checked_name, None), "INVALID_FILE")

    def test_decodes_valid_base64_only(self):
        self.assertEqual(mf.decode(base64.b64encode(b"glTF").decode()), b"glTF")
        self.assertEqual(code(mf.decode, "@@@@"), "INVALID_FILE")
        self.assertEqual(code(mf.decode, ""), "INVALID_FILE")
        self.assertEqual(code(mf.decode, 12), "INVALID_FILE")
        self.assertEqual(code(mf.decode, "A" * (mf.MAX_BYTES // 3 * 4 + 8)), "FILE_TOO_LARGE")

    def test_stores_inside_the_folder_and_replaces_older_copies(self):
        with tempfile.TemporaryDirectory() as folder:
            path = mf.store(folder, "../fuera/Estructura.ifc", base64.b64encode(b"v1").decode())
            self.assertEqual(path, os.path.join(os.path.realpath(folder), "Estructura.ifc"))
            mf.store(folder, "Estructura.ifc", base64.b64encode(b"v2").decode())
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), b"v2")
            self.assertEqual(os.listdir(folder), ["Estructura.ifc"])

    def test_link_body_fits_a_200_mb_model(self):
        self.assertGreater(mf.LINK_BODY, len(base64.b64encode(b"\0" * 3)) * (mf.MAX_BYTES // 3))
        server = LinkServer("blender", "Blender", {}, max_body=mf.LINK_BODY)
        self.assertEqual(server.max_body, mf.LINK_BODY)
        self.assertEqual(LinkServer("archicad", "Archicad", {}).max_body, 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
