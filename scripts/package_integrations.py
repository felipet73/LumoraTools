"""Package only integration source/templates; never databases, profiles or extracted data."""
import base64
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ICON = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="


def build(root=ROOT, output=None):
    output = Path(output or root / "dist")
    output.mkdir(parents=True, exist_ok=True)
    paths = [root / "integrations/README.md"]
    patterns = {"lumora_integrations": "*.py", "powerbi": "*.py", "powerautomate": "*.json", "n8n": "*.json", "examples": "*.json", "uipath": "*.md"}
    for folder, pattern in patterns.items():
        paths.extend(sorted((root / "integrations" / folder).glob(pattern)))
    paths.append(root / "integrations/powerbi/Lumora.pq")
    archive = output / "lumora-integrations-0.1.0.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for path in paths:
            z.write(path, str(path.relative_to(root / "integrations")))
    connector = output / "Lumora.mez"
    with zipfile.ZipFile(connector, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(root / "integrations/powerbi/Lumora.pq", "Lumora.pq")
        z.writestr("Lumora.png", base64.b64decode(ICON))
    return archive, connector


if __name__ == "__main__":
    for path in build():
        print(path)
