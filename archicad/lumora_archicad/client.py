"""Minimal client of the Archicad JSON API (and the Tapir add-on commands).

Archicad 24+ listens on http://127.0.0.1:19723 (next ports when several
instances are open). Every call is ``POST {"command": ..., "parameters": ...}``
and answers ``{"succeeded": bool, "result": ...}`` or an ``error``.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, Iterable, List, Optional

ARCHICAD_PORTS = range(19723, 19744)
TAPIR = {"commandNamespace": "TapirCommand"}


class ArchicadError(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code


class ArchicadClient:
    def __init__(self, port: Optional[int] = None, timeout: float = 60, opener=urllib.request.urlopen):
        self.port = port
        self.timeout = timeout
        self._open = opener

    # -- transport -----------------------------------------------------------
    def _post(self, port: int, body: Dict[str, Any], timeout: Optional[float] = None) -> Dict[str, Any]:
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self._open(req, timeout=timeout or self.timeout) as res:
            return json.loads(res.read().decode("utf-8"))

    def find(self, ports: Iterable[int] = ARCHICAD_PORTS) -> int:
        """First port where Archicad answers API.IsAlive."""
        for port in ports:
            try:
                reply = self._post(port, {"command": "API.IsAlive"}, timeout=1.5)
            except (OSError, urllib.error.URLError, ValueError):
                continue
            if reply.get("succeeded") and reply.get("result", {}).get("isAlive"):
                self.port = port
                return port
        raise ArchicadError("ARCHICAD_UNREACHABLE")

    def command(self, name: str, parameters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self.port is None:
            self.find()
        body: Dict[str, Any] = {"command": name}
        if parameters is not None:
            body["parameters"] = parameters
        try:
            reply = self._post(self.port, body)  # type: ignore[arg-type]
        except (OSError, urllib.error.URLError) as exc:
            self.port = None
            raise ArchicadError("ARCHICAD_UNREACHABLE", str(exc)) from exc
        if not reply.get("succeeded"):
            error = reply.get("error") or {}
            raise ArchicadError("ARCHICAD_ERROR", str(error.get("message") or error))
        return reply.get("result") or {}

    def tapir(self, name: str, parameters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Runs a Tapir add-on command; TAPIR_MISSING when the add-on is not installed."""
        try:
            result = self.command(
                "API.ExecuteAddOnCommand",
                {"addOnCommandId": {**TAPIR, "commandName": name}, "addOnCommandParameters": parameters or {}},
            )
        except ArchicadError as exc:
            if exc.code == "ARCHICAD_ERROR":
                raise ArchicadError("TAPIR_MISSING", str(exc)) from exc
            raise
        response = result.get("addOnCommandResponse", result)
        if isinstance(response, dict) and response.get("success") is False:
            raise ArchicadError("ARCHICAD_ERROR", str(response.get("error")))
        return response

    # -- helpers -------------------------------------------------------------
    def product_info(self) -> Dict[str, Any]:
        return self.command("API.GetProductInfo")

    def elements_by_type(self, element_type: str) -> List[Dict[str, Any]]:
        return self.command("API.GetElementsByType", {"elementType": element_type}).get("elements", [])

    def property_ids(self, names: List[str]) -> List[Optional[Dict[str, Any]]]:
        result = self.command(
            "API.GetPropertyIds",
            {"properties": [{"type": "BuiltIn", "nonLocalizedName": n} for n in names]},
        )
        return [p.get("propertyId") for p in result.get("properties", [])]

    def property_values(self, elements: List[Dict[str, Any]], ids: List[Dict[str, Any]]) -> List[List[Any]]:
        if not elements or not ids:
            return []
        result = self.command(
            "API.GetPropertyValuesOfElements",
            {"elements": elements, "properties": [{"propertyId": i} for i in ids]},
        )
        rows = []
        for item in result.get("propertyValuesForElements", []):
            row = []
            for v in item.get("propertyValues", []):
                value = (v.get("propertyValue") or {}) if isinstance(v, dict) else {}
                row.append(value.get("value") if value.get("status") in (None, "normal") else None)
            rows.append(row)
        return rows
