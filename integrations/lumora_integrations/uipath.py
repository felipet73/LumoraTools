"""UiPath Orchestrator OAuth and read-only job monitoring (Lumora already starts jobs)."""
import json
import re
from urllib.parse import urlencode
from .transport import IntegrationError, endpoint, request


def job_status(job_id, *, environ=None, transport=request):
    import os
    env = os.environ if environ is None else environ
    if not re.fullmatch(r"[1-9][0-9]{0,18}", str(job_id)):
        raise IntegrationError("INVALID_JOB_ID")
    identity, orchestrator = env.get("UIPATH_IDENTITY_URL", ""), env.get("UIPATH_ORCHESTRATOR_URL", "")
    for url in (identity, orchestrator):
        parsed = endpoint(url)
        if parsed.query:
            raise IntegrationError("INVALID_ENDPOINT")
    client, secret, folder = (env.get(k, "") for k in ("UIPATH_CLIENT_ID", "UIPATH_CLIENT_SECRET", "UIPATH_FOLDER_ID"))
    if not client or not secret or not re.fullmatch(r"[0-9]{1,12}", folder):
        raise IntegrationError("UIPATH_CONFIGURATION_REQUIRED")
    status, _, raw = transport(identity.rstrip("/") + "/connect/token", "POST", urlencode({"grant_type": "client_credentials", "client_id": client, "client_secret": secret, "scope": "OR.Jobs"}).encode(), {"Content-Type": "application/x-www-form-urlencoded"}, max_bytes=64000)
    try:
        token = json.loads(raw)["access_token"] if status == 200 else None
        if not isinstance(token, str) or not token or "\r" in token or "\n" in token:
            raise ValueError()
        status, _, raw = transport(orchestrator.rstrip("/") + "/odata/Jobs(" + str(job_id) + ")", headers={"Authorization": "Bearer " + token, "X-UIPATH-OrganizationUnitId": folder}, max_bytes=64000)
        job = json.loads(raw) if status == 200 else {}
        if str(job.get("Id")) != str(job_id):
            raise ValueError()
        return {"jobId": str(job_id), "state": job.get("State"), "startedAt": job.get("StartTime"), "endedAt": job.get("EndTime")}
    except (ValueError, TypeError, KeyError):
        raise IntegrationError("UIPATH_REQUEST_FAILED") from None
