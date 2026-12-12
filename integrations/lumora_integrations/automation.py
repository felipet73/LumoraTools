"""Existing INBOUND API with durable local receipts and no automatic POST retries."""
import hashlib
import json
import math
import sqlite3
from pathlib import Path
import re
import uuid
from .transport import IntegrationError, json_bytes, profile, request


def digest(value):
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def validate_numbers(value, depth=0):
    if depth > 30:
        raise IntegrationError("PAYLOAD_TOO_DEEP")
    if isinstance(value, dict):
        for key, child in value.items():
            if not isinstance(key, str):
                raise IntegrationError("STRING_KEYS_REQUIRED")
            validate_numbers(child, depth + 1)
    elif isinstance(value, (list, tuple)):
        for child in value:
            validate_numbers(child, depth + 1)
    elif isinstance(value, (float, int)) and not isinstance(value, bool):
        if not math.isfinite(value) or abs(value) > 9007199254740991:
            raise IntegrationError("INVALID_NUMBER_USE_TEXT_FOR_LARGE_IDS")


def send(payload, key, execution_key, *, run=False, profile_name="LUMORA", receipts=None, transport=request, environ=None):
    if not run:
        return {"status": "NotRun", "accepted": False}
    if not isinstance(payload, dict) or "_lumoraTools" in payload:
        raise IntegrationError("INVALID_PAYLOAD")
    validate_numbers(payload)
    if not re.fullmatch(r"[a-z0-9-]{2,60}", key) or not execution_key or len(execution_key) > 200:
        raise IntegrationError("INVALID_EXECUTION_KEY")
    url, token = profile(profile_name, environ)
    target = url + "automation/inbound/" + key
    body = json_bytes({**payload, "_lumoraTools": {"executionKey": execution_key, "version": 1}})
    if len(body) > 63000:
        raise IntegrationError("PAYLOAD_TOO_LARGE")
    path = Path(receipts or Path.home() / ".lumora" / "integration-receipts.sqlite3")
    path.parent.mkdir(parents=True, exist_ok=True)
    identity = digest(profile_name + "\n" + target + "\n" + execution_key)
    with sqlite3.connect(path, timeout=5) as db:
        db.execute("CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, payload TEXT, credential TEXT, state TEXT, result TEXT)")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT payload,credential,state,result FROM receipts WHERE id=?", (identity,)).fetchone()
        if row:
            if row[0] != digest(body) or row[1] != digest(token):
                raise IntegrationError("EXECUTION_KEY_CONFLICT")
            if row[2] != "Accepted":
                raise IntegrationError("PREVIOUS_OUTCOME_REQUIRES_REVIEW")
            return {**json.loads(row[3]), "status": "AlreadySent"}
        db.execute("INSERT INTO receipts VALUES(?,?,?,'Pending','{}')", (identity, digest(body), digest(token)))
        db.commit()  # A crash or timeout after this point must not replay the POST.
        try:
            status, _, raw = transport(target, "POST", body, {"Authorization": "Bearer " + token, "Content-Type": "application/json"}, max_bytes=64000)
            if status != 202:
                raise IntegrationError("HTTP_" + str(status) + "_REVIEW_BEFORE_RESUBMIT")
            result = json.loads(raw)
            if result.get("accepted") is not True or not isinstance(result.get("runs"), list):
                raise ValueError()
            runs = [{"ruleId": str(uuid.UUID(x["ruleId"])), "runId": str(uuid.UUID(x["runId"])),
                     "status": x["status"] if x["status"] in ("SUCCESS", "FAILED", "SKIPPED", "DRY_RUN") else "UNKNOWN"} for x in result["runs"]]
            summary = {"status": "Accepted", "accepted": True, "runs": runs}
            db.execute("UPDATE receipts SET state='Accepted',result=? WHERE id=?", (json_bytes(summary).decode(), identity))
            return summary
        except IntegrationError:
            raise
        except (ValueError, TypeError, KeyError, sqlite3.Error):
            raise IntegrationError("OUTCOME_UNKNOWN_REVIEW_LUMORA") from None
