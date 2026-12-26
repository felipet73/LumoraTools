"""Connector-neutral identity and bounded NDJSON snapshots. No Blender API calls."""

import base64
import json
import tempfile
from time import monotonic

BLOCK = 4 * 1024**2
LINE = 160 * 1024**2
LIMIT = 2 * 1024**3
MAX_ITEMS = 100000


class SyncError(ValueError):
    pass


class SourceIndex:
    """Look up only this document. Adopt unscoped legacy rows only if unique."""

    def __init__(self, objects, document, source_field, document_field):
        self.entries = {}
        self.document = document
        for obj in objects:
            source = obj.get(source_field)
            scope = obj.get(document_field, "")
            if isinstance(source, str) and source and scope in ("", document):
                self.entries.setdefault((scope, source), []).append(obj)

    def resolve(self, source):
        matches = self.entries.get((self.document, source)) or self.entries.get(("", source), [])
        if len(matches) > 1:
            raise SyncError("DUPLICATE")
        return matches[0] if matches else None


class Snapshot:
    """Serialize once on the host thread. A retry can read the last block verbatim."""

    def __init__(self, transfer, document, selected, rows, *, file=None):
        self.transfer, self.document, self.selected = transfer, document, selected
        self.index = self.offset = self.count = 0
        self.file = file if file is not None else tempfile.TemporaryFile()
        seen = set()
        try:
            for row in rows:
                if row["id"] in seen:
                    raise SyncError("DUPLICATE")
                seen.add(row["id"])
                raw = json.dumps(row, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
                if len(raw) + 1 > LINE:
                    raise SyncError("PIECE_LIMIT")
                if len(seen) > MAX_ITEMS or self.file.tell() + len(raw) + 1 > LIMIT:
                    raise SyncError("TRANSFER_LIMIT")
                self.file.write(raw)
                self.file.write(b"\n")
            self.total, self.count = self.file.tell(), len(seen)
            if not self.count:
                raise SyncError("EMPTY")
            self.last = monotonic()
        except Exception:
            self.close()
            raise

    def close(self):
        self.file.close()

    def read(self, index, offset):
        if index not in (self.index, self.index - 1) or offset != index * BLOCK or not 0 <= offset < self.total:
            raise SyncError("SEQUENCE")
        self.file.seek(offset)
        raw = self.file.read(BLOCK)
        if not raw:
            raise SyncError("STORAGE")
        self.last = monotonic()
        self.offset = offset + len(raw)
        self.index = index + 1
        return dict(transfer=self.transfer, document=self.document, index=index, bytes=self.offset,
                    total=self.total, count=self.count, data=base64.b64encode(raw).decode("ascii"))
