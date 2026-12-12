"""Signed Lumora operational events -> tenant-isolated, paginated BI datasets."""
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit
from .transport import IntegrationError, json_bytes

MAX_BODY = 262144
COLUMNS = ["id", "eventKey", "occurredAt", "date", "application", "action", "recordId", "version"]


def sources_from_env(raw):
    try:
        entries = json.loads(raw)
        result = {}
        for e in entries:
            if not re.fullmatch(r"[a-z0-9-]{2,60}", e["id"]) or e["id"] in result:
                raise ValueError()
            if any(not isinstance(e[k], str) or len(e[k]) < 32 for k in ("secret", "readKey")) or e["secret"] == e["readKey"]:
                raise ValueError()
            result[e["id"]] = {"secret": e["secret"], "readKey": e["readKey"]}
        if not result:
            raise ValueError()
        if len({x[k] for x in result.values() for k in ("secret", "readKey")}) != 2 * len(result):
            raise ValueError()
        return result
    except (ValueError, TypeError, KeyError):
        raise IntegrationError("INVALID_BRIDGE_SOURCES") from None


class Store:
    def __init__(self, path, retention_days=180):
        if not 1 <= retention_days <= 3650:
            raise IntegrationError("INVALID_RETENTION")
        self.path, self.retention_days = path, retention_days
        with self.connect() as db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT,source TEXT NOT NULL,event_key TEXT NOT NULL,
                occurred_at TEXT NOT NULL,day TEXT NOT NULL,app TEXT NOT NULL,action TEXT NOT NULL,record_id TEXT NOT NULL,version INTEGER NOT NULL,
                UNIQUE(source,event_key));
              CREATE INDEX IF NOT EXISTS events_range ON events(source,day,id);
            """)

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def ingest(self, source, payload):
        # Exact envelope emitted by IntelligenceEngine.events -> deliver.
        try:
            if payload["source"] != "lumoranet":
                raise ValueError()
            data = payload["data"]
            app, action = payload["event"].upper().split(".", 1)
            if not all(re.fullmatch(r"[A-Z_]{2,60}", x) for x in (app, action)):
                raise ValueError()
            at = datetime.fromisoformat(data["at"].replace("Z", "+00:00"))
            if at.tzinfo is None or at > datetime.now(timezone.utc) + timedelta(minutes=10):
                raise ValueError()
            at = at.astimezone(timezone.utc)
            record, version = str(data["recordId"]), data["version"]
            if len(record) > 100 or type(version) is not int or version < 0 or version > 9007199254740991:
                raise ValueError()
            event_key = hashlib.sha256(json_bytes([app, action, record, version, at.isoformat()])).hexdigest()
        except (ValueError, TypeError, KeyError, AttributeError):
            raise IntegrationError("INVALID_EVENT_ENVELOPE") from None
        cutoff = (datetime.now(timezone.utc) - timedelta(days=self.retention_days)).date().isoformat()
        if at.date().isoformat() < cutoff:
            raise IntegrationError("EVENT_OUTSIDE_RETENTION")
        with self.connect() as db:
            inserted = db.execute("INSERT OR IGNORE INTO events(source,event_key,occurred_at,day,app,action,record_id,version) VALUES(?,?,?,?,?,?,?,?)",
                (source, event_key, at.isoformat(), at.date().isoformat(), app, action, record, version)).rowcount
            db.execute("DELETE FROM events WHERE source=? AND day<?", (source, cutoff))
        return {"accepted": True, "duplicate": inserted == 0}

    def page(self, source, query):
        try:
            if set(query) - {"from", "to", "after", "limit", "until"} or any(len(v) != 1 for v in query.values()):
                raise ValueError()
            today = datetime.now(timezone.utc).date()
            start = date.fromisoformat(query.get("from", [(today - timedelta(days=30)).isoformat()])[0])
            end = date.fromisoformat(query.get("to", [today.isoformat()])[0])
            after, limit = int(query.get("after", ["0"])[0]), int(query.get("limit", ["1000"])[0])
            until = int(query["until"][0]) if "until" in query else None
            if start > end or (end - start).days > 3660 or after < 0 or not 1 <= limit <= 1000 or (until is not None and until < 0):
                raise ValueError()
        except (ValueError, TypeError, IndexError):
            raise IntegrationError("INVALID_QUERY") from None
        cutoff = (datetime.now(timezone.utc) - timedelta(days=self.retention_days)).date()
        start = max(start, cutoff)
        with self.connect() as db:
            if until is None:
                until = db.execute("SELECT COALESCE(MAX(id),0) FROM events WHERE source=?", (source,)).fetchone()[0]
            rows = db.execute("SELECT id,event_key,occurred_at,day,app,action,record_id,version FROM events WHERE source=? AND day>=? AND day<=? AND id>? AND id<=? ORDER BY id LIMIT ?",
                (source, start.isoformat(), end.isoformat(), after, until, limit + 1)).fetchall()
        return {"columns": COLUMNS, "rows": rows[:limit], "nextAfter": rows[limit-1][0] if len(rows) > limit else None, "until": until}


def create_server(address, store, sources):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, *_):
            pass  # No request paths, payloads or Authorization in access logs.

        def reply(self, status, body):
            raw = json_bytes(body)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            match = re.fullmatch(r"/webhooks/([a-z0-9-]{2,60})", self.path)
            src = sources.get(match[1]) if match else None
            if not src:
                return self.reply(404, {"code": "NOT_FOUND"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= MAX_BODY or self.headers.get("Transfer-Encoding"):
                    return self.reply(413, {"code": "INVALID_BODY_SIZE"})
                if self.headers.get_content_type() != "application/json":
                    return self.reply(415, {"code": "JSON_REQUIRED"})
                raw = self.rfile.read(size)
                signature = "sha256=" + hmac.new(src["secret"].encode(), raw, hashlib.sha256).hexdigest()
                supplied = self.headers.get("X-Lumora-Signature", "")
                if not re.fullmatch(r"sha256=[a-f0-9]{64}", supplied) or not hmac.compare_digest(signature, supplied):
                    return self.reply(401, {"code": "INVALID_SIGNATURE"})
                result = store.ingest(match[1], json.loads(raw))
                return self.reply(202, result)
            except (IntegrationError, ValueError, TypeError):
                return self.reply(400, {"code": "INVALID_EVENT"})
            except sqlite3.Error:
                return self.reply(503, {"code": "STORE_UNAVAILABLE"})

        def do_GET(self):
            url = urlsplit(self.path)
            match = re.fullmatch(r"/v1/sources/([a-z0-9-]{2,60})/events", url.path)
            src = sources.get(match[1]) if match else None
            if not src:
                return self.reply(404, {"code": "NOT_FOUND"})
            if not hmac.compare_digest(("Bearer " + src["readKey"]).encode(), self.headers.get("Authorization", "").encode()):
                return self.reply(401, {"code": "READ_KEY_REQUIRED"})
            try:
                return self.reply(200, store.page(match[1], parse_qs(url.query, keep_blank_values=True)))
            except IntegrationError:
                return self.reply(400, {"code": "INVALID_QUERY"})
            except sqlite3.Error:
                return self.reply(503, {"code": "STORE_UNAVAILABLE"})

    return ThreadingHTTPServer(address, Handler)
