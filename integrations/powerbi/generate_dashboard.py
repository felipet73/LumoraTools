"""Generate an editable PBIP import model and PBIR report. No credentials in files."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/"


def generate(output, source_url):
    p = urlsplit(source_url)
    if p.scheme != "https" or not p.hostname or p.username or p.password or p.query or p.fragment or not p.path.endswith("/"):
        raise ValueError("Use a source HTTPS URL ending in / without credentials, query or fragment")
    output = Path(output)
    if output.exists() and any(output.iterdir()):
        raise ValueError("Output directory must be empty; existing reports are never overwritten")
    def write(path, value):
        path = output / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write("Lumora.pbip", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/pbip/pbipProperties/1.0.0/schema.json", "version": "1.0", "artifacts": [{"report": {"path": "Lumora.Report"}}], "settings": {"enableAutoRecovery": True}})
    write("Lumora.SemanticModel/definition.pbism", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/semanticModel/definitionProperties/1.0.0/schema.json", "version": "1.0", "settings": {}})
    fields = [("id", "int64"), ("eventKey", "string"), ("occurredAt", "dateTime"), ("date", "dateTime"), ("application", "string"), ("action", "string"), ("recordId", "string"), ("version", "int64")]
    # M string escaping is doubled quotes, not JSON/backslash escaping.
    escaped = source_url.replace('"', '""')
    write("Lumora.SemanticModel/model.bim", {"name": "Lumora", "compatibilityLevel": 1600, "model": {
        "culture": "es-EC", "defaultPowerBIDataSourceVersion": "powerBI_V3", "tables": [{"name": "Events",
        "columns": [{"name": n, "dataType": t, "sourceColumn": n, "summarizeBy": "none"} for n, t in fields],
        "measures": [{"name": "Total eventos", "expression": "COUNTROWS(Events)", "formatString": "#,0"}],
        "partitions": [{"name": "Events", "mode": "import", "source": {"type": "m", "expression": ["let", '    Source = Lumora.Contents("' + escaped + '")', "in Source"]}}]
        }]}})
    write("Lumora.Report/definition.pbir", {"$schema": "https://developer.microsoft.com/json-schemas/fabric/item/report/definitionProperties/2.0.0/schema.json", "version": "4.0", "datasetReference": {"byPath": {"path": "../Lumora.SemanticModel"}}})
    base = "Lumora.Report/definition/"
    write(base + "version.json", {"$schema": SCHEMA + "versionMetadata/1.0.0/schema.json", "version": "2.0.0"})
    write(base + "report.json", {"$schema": SCHEMA + "report/2.0.0/schema.json", "themeCollection": {}})
    write(base + "pages/pages.json", {"$schema": SCHEMA + "pagesMetadata/1.0.0/schema.json", "pageOrder": ["Overview"], "activePageName": "Overview"})
    write(base + "pages/Overview/page.json", {"$schema": SCHEMA + "page/2.0.0/schema.json", "name": "Overview", "displayName": "Actividad Lumora", "displayOption": "FitToPage", "height": 720, "width": 1280})
    def projection(name, measure=False):
        expr = {"Expression": {"SourceRef": {"Entity": "Events"}}, "Property": name}
        return {"field": {"Measure" if measure else "Column": expr}, "queryRef": "Events." + name, "nativeQueryRef": name}
    def visual(name, kind, roles, x, y, width, height):
        write(base + "pages/Overview/visuals/" + name + "/visual.json", {"$schema": SCHEMA + "visualContainer/2.4.0/schema.json",
            "name": name, "position": {"x": x, "y": y, "z": 0, "height": height, "width": width, "tabOrder": 0},
            "visual": {"visualType": kind, "query": {"queryState": {role: {"projections": values} for role, values in roles.items()}}, "drillFilterOtherVisuals": True}})
    count = projection("Total eventos", True)
    visual("total", "card", {"Values": [count]}, 20, 20, 280, 140)
    visual("applicationFilter", "slicer", {"Values": [projection("application")]}, 320, 20, 440, 140)
    visual("dateFilter", "slicer", {"Values": [projection("date")]}, 780, 20, 480, 140)
    visual("byApplication", "clusteredColumnChart", {"Category": [projection("application")], "Y": [count]}, 20, 180, 600, 240)
    visual("byDate", "lineChart", {"Category": [projection("date")], "Y": [count]}, 640, 180, 620, 240)
    visual("events", "tableEx", {"Values": [projection(n) for n in ("occurredAt", "application", "action", "recordId")]}, 20, 440, 1240, 260)
    return output / "Lumora.pbip"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-url", required=True)
    args = parser.parse_args()
    print(generate(args.output, args.source_url))
