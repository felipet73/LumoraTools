"""Archicad actions served to the Lumora panel: info, takeoff and IFC export."""

from __future__ import annotations

import base64
import os
import tempfile
from typing import Any, Dict, List

from .client import ArchicadClient, ArchicadError
from .link import LinkError

# Element types of the Archicad JSON API, with their Spanish names.
ELEMENT_TYPES = [
    ("Wall", "Muros"),
    ("Column", "Columnas"),
    ("Beam", "Vigas"),
    ("Slab", "Losas"),
    ("Roof", "Cubiertas"),
    ("Shell", "Láminas"),
    ("Door", "Puertas"),
    ("Window", "Ventanas"),
    ("Skylight", "Lucernarios"),
    ("CurtainWall", "Muros cortina"),
    ("Stair", "Escaleras"),
    ("Railing", "Barandas"),
    ("Object", "Objetos"),
    ("Lamp", "Luminarias"),
    ("Zone", "Zonas"),
    ("Mesh", "Mallas"),
    ("Morph", "Morphs"),
]
# Built-in properties read per element when Archicad offers them.
PROPERTIES = [
    ("General_ElementID", "ID"),
    ("General_Width", "Ancho (m)"),
    ("General_Height", "Alto (m)"),
    ("General_Thickness", "Espesor (m)"),
]


class ArchicadActions:
    def __init__(self, client: ArchicadClient, publisher_set: str = "IFC"):
        self.client = client
        self.publisher_set = publisher_set

    def _call(self, fn, *args):
        try:
            return fn(*args)
        except ArchicadError as exc:
            raise LinkError(exc.code, str(exc)) from exc

    def info(self, _message: Dict[str, Any]) -> Dict[str, Any]:
        def run():
            product = self.client.product_info()
            counts = {label: len(self.client.elements_by_type(t)) for t, label in ELEMENT_TYPES[:8]}
            document = "Proyecto de Archicad"
            details: Dict[str, Any] = {k: v for k, v in counts.items() if v}
            try:
                project = self.client.tapir("GetProjectInfo")
                document = project.get("projectName") or document
                if project.get("projectLocation"):
                    details["Ubicación"] = project["projectLocation"]
                details["Tapir"] = "Instalado"
            except ArchicadError:
                details["Tapir"] = "No instalado (necesario para IFC)"
            return {
                "host": "Archicad",
                "version": f"{product.get('version', '')} ({product.get('buildNumber', '')})".strip(),
                "document": document,
                "units": "m",
                "elements": sum(counts.values()),
                "details": details,
            }

        return self._call(run)

    def takeoff(self, message: Dict[str, Any]) -> List[Dict[str, Any]]:
        en = message.get("locale") == "en"

        def run():
            summary_rows: List[List[Any]] = []
            detail_rows: List[List[Any]] = []
            ids = None
            for element_type, label in ELEMENT_TYPES:
                elements = self.client.elements_by_type(element_type)
                if not elements:
                    continue
                summary_rows.append([element_type if en else label, len(elements)])
                if ids is None:
                    try:
                        ids = self.client.property_ids([n for n, _ in PROPERTIES])
                    except ArchicadError:
                        ids = []
                valid = [i for i in ids if i]
                values = self.client.property_values(elements, valid) if valid else []
                for n, element in enumerate(elements):
                    row = values[n] if n < len(values) else []
                    named = dict(zip([p for p, i in zip(PROPERTIES, ids) if i], row))
                    detail_rows.append(
                        [
                            element_type if en else label,
                            named.get(PROPERTIES[0]) or "",
                            element.get("elementId", {}).get("guid", ""),
                            *[_num(named.get(p)) for p in PROPERTIES[1:]],
                        ]
                    )
            if not summary_rows:
                raise LinkError("NO_ELEMENTS")
            return [
                {
                    "title": "By type" if en else "Por tipo",
                    "columns": ["Type", "Count"] if en else ["Tipo", "Cantidad"],
                    "rows": summary_rows,
                },
                {
                    "title": "Elements" if en else "Elementos",
                    "columns": (["Type", "ID", "GUID"] if en else ["Tipo", "ID", "GUID"])
                    + [label for _, label in PROPERTIES[1:]],
                    "rows": detail_rows,
                },
            ]

        return self._call(run)

    def export(self, message: Dict[str, Any]) -> Dict[str, str]:
        if message.get("format") != "ifc":
            raise LinkError("EXPORT_UNSUPPORTED")

        def run():
            with tempfile.TemporaryDirectory() as tmp:
                self.client.tapir(
                    "PublishPublisherSet", {"publisherSetName": self.publisher_set, "outputPath": tmp}
                )
                files = [
                    os.path.join(root, name)
                    for root, _, names in os.walk(tmp)
                    for name in names
                    if name.lower().endswith((".ifc", ".ifczip"))
                ]
                if not files:
                    raise ArchicadError("ARCHICAD_ERROR", "El conjunto de publicación no produjo un IFC.")
                path = max(files, key=os.path.getsize)
                with open(path, "rb") as fh:
                    data = fh.read()
            zipped = path.lower().endswith(".ifczip")
            return {
                "name": os.path.basename(path),
                "mime": "application/zip" if zipped else "application/x-step",
                "base64": base64.b64encode(data).decode("ascii"),
            }

        return self._call(run)

    def open_url(self, message: Dict[str, Any]) -> bool:
        import webbrowser

        url = str(message.get("url") or "")
        if not url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            raise LinkError("INVALID_URL")
        webbrowser.open(url)
        return True

    def handlers(self):
        return {"info": self.info, "takeoff": self.takeoff, "export": self.export, "openUrl": self.open_url}


def _num(value: Any) -> Any:
    if isinstance(value, (int, float)):
        return round(float(value), 4)
    return "" if value is None else value
