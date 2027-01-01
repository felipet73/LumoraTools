"""Immutable, disk-backed Interiorismo exports. Access only through the authenticated link."""
import hashlib
import os
import tempfile
import time
import uuid

from .link import LinkError

BLOCK = 8 * 1024 * 1024
# GLB v2 has an unsigned 32-bit length, including JSON and embedded textures.
LIMIT = 4095 * 1024 * 1024
PACKAGE_LIMIT = 16 * 1024**3
_snapshots = {}


def _key(msg):
    key = msg.get("transferId")
    try:
        if not isinstance(key, str) or str(uuid.UUID(key)) != key:
            raise ValueError
    except ValueError:
        raise LinkError("BAD_REQUEST") from None
    return key


def _drop(key):
    item = _snapshots.pop(key, None)
    if item:
        item[0].close()


def clear():
    for key in list(_snapshots):
        _drop(key)


def expire():
    now = time.monotonic()
    for key, (_, _, until) in list(_snapshots.items()):
        if now >= until:
            _drop(key)


def start(msg, document, export):
    key = _key(msg)
    expire()
    if key in _snapshots:
        return _snapshots[key][1]
    if len(_snapshots) >= 2:
        raise LinkError("GLB_SNAPSHOTS_BUSY")
    file = tempfile.TemporaryFile()
    try:
        package = export(output=file)
        size = file.tell()
        if not 28 <= size <= (PACKAGE_LIMIT if package else LIMIT):
            raise LinkError("INTERIOR_CHUNK_LIMIT")
        file.seek(0)
        digest = hashlib.sha256()
        for data in iter(lambda: file.read(BLOCK), b""):
            digest.update(data)
        base = os.path.splitext(os.path.basename(document))[0].strip() or "Modelo"
        info = {"name": base[:195] + ".lglb" if package else base[:196] + ".glb", "size": size, "digest": digest.hexdigest(),
                "blockSize": BLOCK, "transferId": key}
        if package:
            info["zones"] = package["zones"]
        _snapshots[key] = (file, info, time.monotonic() + 86400)
        return info
    except BaseException:
        file.close()
        raise


def part(msg):
    key = _key(msg)
    expire()
    if key not in _snapshots:
        raise LinkError("GLB_SNAPSHOT_EXPIRED")
    file, info, _ = _snapshots[key]
    index = msg.get("index")
    if type(index) is not int or not 0 <= index < (info["size"] + BLOCK - 1) // BLOCK:
        raise LinkError("BAD_REQUEST")
    if msg.get("digest") != info["digest"]:
        raise LinkError("GLB_SNAPSHOT_CHANGED")
    file.seek(index * BLOCK)
    data = file.read(BLOCK)
    return {"transferId": key, "index": index, "digest": hashlib.sha256(data).hexdigest(), "binary": data}


def release(msg):
    _drop(_key(msg))
    return True
