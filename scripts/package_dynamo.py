"""Package built zero-touch libraries. Never redistribute Autodesk/Dynamo host DLLs."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ("LumoraDynRvt", "LumoraDynCivil")


def package(name: str, output: Path, configuration: str = "Release", root: Path = ROOT) -> Path:
    if name not in PACKAGES or configuration not in ("Release", "Debug"):
        raise ValueError("Unknown package or configuration")
    source = root / "dynamo" / "src" / name / "bin" / configuration / "net10.0-windows"
    manifest_path = root / "dynamo" / "packages" / name / "pkg.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest["name"] != name or manifest["version"] != "0.1.0":
        raise ValueError("Unexpected package identity")
    # An allowlist prevents accidental bundling of RevitAPI, AcMgd, DynamoServices or ProtoGeometry.
    assemblies = [f"{name}.dll", f"{name}.xml", "Lumora.Dynamo.Core.dll", "Lumora.Dynamo.Core.xml"]
    for file in assemblies:
        if not (source / file).is_file():
            raise FileNotFoundError(f"Build {name} ({configuration}) before packaging: {file}")
    output.mkdir(parents=True, exist_ok=True)
    archive_path = output / f"{name}-0.1.0.zip"
    temp = archive_path.with_suffix(".tmp")
    try:
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(manifest_path, f"{name}/pkg.json")
            for file in assemblies:
                archive.write(source / file, f"{name}/bin/{file}")
            archive.write(root / "dynamo" / "README.md", f"{name}/README.md")
            archive.write(root / "dynamo" / "examples" / f"{name}.ds", f"{name}/extra/{name}.ds")
        temp.replace(archive_path)
    finally:
        temp.unlink(missing_ok=True)
    return archive_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true", help="Build with the installed .NET 10 SDK first")
    parser.add_argument("--dotnet", default="dotnet")
    parser.add_argument("--configuration", choices=("Release", "Debug"), default="Release")
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args()
    for name in PACKAGES:
        if args.build:
            subprocess.run([args.dotnet, "build", str(ROOT / "dynamo" / "src" / name / f"{name}.csproj"),
                            "-c", args.configuration], check=True)
        print(package(name, args.output, args.configuration))


if __name__ == "__main__":
    main()
