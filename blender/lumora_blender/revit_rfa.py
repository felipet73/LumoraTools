"""Portable Revit family packages. Keep opaque data in the scene. Never execute or extract it in Blender."""
import base64
import binascii
from hashlib import sha256

from .link import LinkError

MAX_FILE = 16 * 1024**2
MAX_BATCH = 192 * 1024**2
MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")


def check(ok):
    if not ok:
        raise LinkError("REVIT_RESTORE_RFA")


def keys(native):
    if not native:
        return set()
    check(isinstance(native, dict))
    notes = native.get("notes", [])
    check(isinstance(notes, list) and len(notes) <= 256)
    joints = native.get("couplers") or []
    check(isinstance(joints, list) and len(joints) <= 2)
    result = set()
    for row in [native, *notes, *joints]:
        check(isinstance(row, dict))
        file = row.get("rfa")
        if file is None:
            continue
        check(isinstance(file, dict))
        if any(row is c for c in joints):
            stamp = row.get("type")
            check(native.get("kind") == "rebar" and isinstance(stamp, dict)
                  and stamp.get("id") and file.get("typeId") == stamp["id"]
                  and stamp.get("revision") and file.get("typeRevision") == stamp["revision"]
                  and file.get("category") == -2009060  # Revit OST_Coupler
                  and all(isinstance(file.get(k), str) and file[k] for k in ("name", "family")))
        else:
            check(file.get("typeId") == row.get("typeId") and file.get("typeRevision") == row.get("typeRevision"))
        key = file.get("hash")
        check(isinstance(key, str) and len(key) == 64 and all(c in "0123456789abcdef" for c in key))
        result.add(key)
    return result


def normalized(row):
    if not row.get("rfa"):
        return row
    return dict(row, rfa={k: v for k, v in row["rfa"].items() if k != "hash"})


def comparable(native):
    # SaveAs may produce different bytes for an unchanged RFA.
    if not native:
        return native
    copy = dict(normalized(native))
    for field in ("notes", "couplers"):
        if copy.get(field):
            copy[field] = [normalized(n) for n in copy[field]]
    return copy


def prefix(document):
    return "_lm_rfa_" + sha256(document.encode()).hexdigest()[:20] + "_"


def verify(key, encoded):
    check(isinstance(encoded, str) and len(encoded) <= 4*((MAX_FILE+2)//3))
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise LinkError("REVIT_RESTORE_RFA") from exc
    check(512 <= len(raw) <= MAX_FILE and raw.startswith(MAGIC) and sha256(raw).hexdigest() == key)
    return len(raw)


class Pack:
    def __init__(self):
        self.files = {}
        self.size = 0

    def ingest(self, item, *, receipt=False):
        needed = keys(item.get("native"))
        files = item.get("rfas")
        if files is not None:
            check(isinstance(files, dict))
            for key, encoded in files.items():
                check(key in needed and key not in self.files)
                self.size += verify(key, encoded)
                check(self.size <= MAX_BATCH)
                self.files[key] = encoded
        # A receipt can reuse a package saved by a preceding receipt.
        if not receipt:
            check(needed.issubset(self.files))

    def save(self, scene, document, entries, commit):
        root = prefix(document)
        keep = set()
        added = []
        try:
            for entry in entries.values():
                for key in keys(entry.get("native")):
                    name = root + key[:32]
                    if name in keep:
                        continue
                    keep.add(name)
                    if name not in scene:
                        check(key in self.files)
                        scene[name] = self.files[key]
                        added.append(name)
                    elif key in self.files:
                        check(scene[name] == self.files[key])
            commit()
        except Exception:
            for name in added:
                del scene[name]
            raise
        for name in list(scene.keys()):
            if name.startswith(root) and name not in keep:
                del scene[name]

    def export(self, piece, scene, document):
        for key in sorted(keys(piece.get("native")) - self.files.keys()):
            encoded = scene.get(prefix(document) + key[:32])
            self.size += verify(key, encoded)
            check(self.size <= MAX_BATCH)
            self.files[key] = True
            piece.setdefault("rfas", {})[key] = encoded
