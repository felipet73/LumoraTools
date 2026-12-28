"""Versioned, disk-backed connector transfers. No host calls or client paths."""

import base64
import binascii
import hashlib
import json
import os
import re
import time
from contextlib import contextmanager

from .connector_sync import BLOCK, LIMIT, MAX_ITEMS, Snapshot, SyncError

LIFETIME = 24 * 60 * 60
_KEY = re.compile(r"[0-9a-f]{32}")
_DIGEST = re.compile(r"[0-9a-f]{64}")


def require(valid, error="SEQUENCE"):
    if not valid:
        raise SyncError(error)


def checksum(stream):
    stream.seek(0)
    digest = hashlib.sha256()
    for data in iter(lambda: stream.read(BLOCK), b""):
        digest.update(data)
    stream.seek(0)
    return digest.hexdigest()


def flush(stream):
    stream.flush()
    os.fsync(stream.fileno())


def save(path, state):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf8") as out:
        json.dump(state, out, allow_nan=False)
        flush(out)
    os.replace(tmp, path)


@contextmanager
def exclusive(root):
    # Several Blender instances can share a user profile.
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (root / "transfer.lock").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise SyncError("BUSY") from exc
        yield


def purge(root):
    if not root.is_dir():
        return
    with exclusive(root):
        cutoff = time.time() - LIFETIME
        for path in root.iterdir():
            if path.suffix not in {".json", ".tmp", ".part"} or not _KEY.fullmatch(path.stem):
                continue
            meta = path.with_suffix(".json")
            try:
                if (meta if meta.exists() else path).stat().st_mtime < cutoff:
                    path.unlink(missing_ok=True)
            except OSError:  # a review still owns the payload on Windows
                pass


def exchange(root, batch, scene, session, export, publish):
    """Receive a single authorized request. Acknowledgements follow durable writes."""
    key = batch.get("transfer")
    require(isinstance(key, str) and _KEY.fullmatch(key), "INVALID")
    binding = {k: batch.get(k) for k in ("transfer", "document", "direction", "selected", "review")}
    require(binding["direction"] in ("push", "pull") and type(binding["selected"]) is bool
            and type(binding["review"]) is bool and isinstance(binding["document"], str)
            and 0 < len(binding["document"]) <= 128 and "\0" not in binding["document"], "INVALID")
    push = binding["direction"] == "push"
    require(push or not binding["review"])
    # Keep legacy snapshots compatible. Partial exports cannot acquire
    # full-model deletion rights when resumed with a different pairing code.
    omitted, retry = batch.get("omitted", 0), batch.get("retryOnly", False)
    require(type(omitted) is int and omitted >= 0 and type(retry) is bool, "INVALID")
    if omitted or retry:
        require(push and (not retry or binding["selected"]), "INVALID")
        binding.update(omitted=omitted, retryOnly=retry)
    parent, level = batch.get("retrySource"), batch.get("detailPass", 0)
    if parent is not None or level != 0:
        require(retry and push and not binding["review"] and isinstance(parent, str)
                and _KEY.fullmatch(parent) and parent != key and type(level) is int and 1 <= level <= 3, "INVALID")
        binding.update(retrySource=parent, detailPass=level)
    op = batch.get("op")
    meta, payload = root / (key + ".json"), root / (key + ".part")
    with exclusive(root):
        if meta.exists():
            state = json.loads(meta.read_text(encoding="utf8"))
            require(state["binding"] == binding, "SCOPE")
            if op == "close":
                # The active review owns its read handle until Apply or Cancel.
                try:
                    payload.unlink(missing_ok=True)
                except PermissionError:
                    if not state.get("result"):
                        raise
                meta.unlink()
                return {"closed": True}
            require(meta.stat().st_mtime >= time.time() - LIFETIME, "EXPIRED")
            require(state["scene"] == scene, "SCOPE")
            require(not state.get("committing"), "UNCERTAIN")
            if state.get("result"):
                require(state["session"] == session, "UNCERTAIN")
            if push:
                require(all(batch.get(k) == state[k] for k in ("digest", "total", "count")))
        else:
            if op == "close":
                return {"closed": True}
            require(op == "begin", "EXPIRED")
            state = dict(binding=binding, scene=scene, offset=0)
            if push:
                total, count, digest = (batch.get(k) for k in ("total", "count", "digest"))
                require(type(total) is int and 0 < total <= LIMIT and type(count) is int
                        and 0 < count <= MAX_ITEMS and isinstance(digest, str) and _DIGEST.fullmatch(digest),
                        "TRANSFER_LIMIT")
                state.update(total=total, count=count, digest=digest)
                with payload.open("wb") as stream:
                    flush(stream)
            else:
                try:
                    with payload.open("w+b") as stream:
                        snap = Snapshot(key, binding["document"], binding["selected"], export(), file=stream)
                        flush(stream)
                        state.update(count=snap.count, total=snap.total, digest=checksum(stream))
                except Exception:
                    payload.unlink(missing_ok=True)
                    raise
            save(meta, state)

        total, offset = state["total"], state["offset"]

        def reply(**other):
            return dict(**binding, total=total, count=state["count"], digest=state["digest"],
                        bytes=state["offset"], result=state.get("result"), **other)

        if op in ("begin", "status"):
            require(payload.is_file() and payload.stat().st_size >= (offset if push else total), "INTEGRITY")
            os.utime(meta, None)
            return reply()
        at = batch.get("bytes")
        require(type(at) is int and 0 <= at <= total and type(batch.get("index")) is int
                and batch["index"] == (at + BLOCK - 1) // BLOCK)
        if state.get("result"):
            require(op == "commit" and at == total)
            return reply()
        if not push:
            require(op == "read" and at < total and at % BLOCK == 0)
            with payload.open("rb") as stream:
                stream.seek(at)
                raw = stream.read(BLOCK)
            require(len(raw) == min(BLOCK, total - at), "INTEGRITY")
            state["offset"] = at + len(raw)
            os.utime(meta, None)
            return reply(index=batch["index"], data=base64.b64encode(raw).decode("ascii"))

        if op == "append":
            data = batch.get("data")
            require(at % BLOCK == 0 and at < total and isinstance(data, str)
                    and 0 < len(data) <= 4 * ((BLOCK + 2) // 3))
            try:
                raw = base64.b64decode(data, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise SyncError("INVALID") from exc
            require(len(raw) == min(BLOCK, total - at))
            with payload.open("r+b") as stream:
                require(stream.seek(0, os.SEEK_END) >= offset, "INTEGRITY")
                stream.seek(at)
                if at + len(raw) == offset:
                    require(stream.read(len(raw)) == raw, "INTEGRITY")
                else:
                    require(at == offset)
                    stream.write(raw)
                    stream.truncate()
                    flush(stream)
                    state["offset"] = at + len(raw)
                    save(meta, state)
            return reply()

        require(op == "commit" and at == offset == total)
        stream = payload.open("rb")
        try:
            require(stream.seek(0, os.SEEK_END) == total and checksum(stream) == state["digest"], "INTEGRITY")
            # Fail closed on a process crash between publishing and writing the receipt.
            state.update(committing=True, session=session)
            save(meta, state)
            result = publish(stream, state["count"])
            if binding["review"]:
                stream = None
            state.update(committing=False, result=result)
            save(meta, state)
            return reply()
        finally:
            if stream is not None:
                stream.close()
