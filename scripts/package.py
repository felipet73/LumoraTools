"""Builds the installable packages in dist/.

    python scripts/package.py

- dist/lumora_blender_windows_x64.zip  Blender with WebView2 on Windows x64
- dist/lumora_blender.zip   standard Blender package, opens the system browser
- dist/lumora_sketchup.rbz  SketchUp extension (Extensiones › Administrador de extensiones › Instalar)
- dist/lumora_archicad.zip  Archicad companion: unzip and run ``python -m lumora_archicad``
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DIST = os.path.join(ROOT, "dist")
SKIP = ("__pycache__", ".pyc", ".DS_Store")
WEBVIEW_PROJECT = os.path.join(ROOT, "blender", "webview", "Lumora.Blender.WebView.csproj")


def publish_webview():
    dotnet = shutil.which("dotnet")
    if dotnet:
        output = os.path.join(os.path.dirname(WEBVIEW_PROJECT), "bin", "package-win-x64")
        try:
            subprocess.run(
                [dotnet, "publish", WEBVIEW_PROJECT, "-c", "Release", "-r", "win-x64",
                 "--self-contained", "-o", output],
                cwd=ROOT,
                check=True,
            )
            return output
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"No se pudo compilar el panel WebView2. {error}", file=sys.stderr)
    print(
        "Se generará el ZIP estándar, que abre Lumora en el navegador. "
        "Para obtener el panel integrado, instala el SDK de .NET 10 o descarga "
        "lumora_blender_windows_x64.zip desde las Acciones de LumoraTools.\n"
        "https://github.com/felipet73/LumoraTools/actions/workflows/ci.yml",
        file=sys.stderr,
        flush=True,
    )
    return None


def add_tree(zf: zipfile.ZipFile, source: str, prefix: str) -> None:
    for folder, dirs, files in os.walk(source):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for name in sorted(files):
            if name.endswith(SKIP):
                continue
            path = os.path.join(folder, name)
            zf.write(path, os.path.join(prefix, os.path.relpath(path, source)).replace(os.sep, "/"))


def build_blender(name, webview=None):
    blender = os.path.join(DIST, name)
    with zipfile.ZipFile(blender, "w", zipfile.ZIP_DEFLATED) as zf:
        add_tree(zf, os.path.join(ROOT, "blender", "lumora_blender"), "lumora_blender")
        add_tree(zf, os.path.join(ROOT, "link", "lumora_link"), "lumora_blender/lumora_link")
        if webview:
            add_tree(zf, webview, "lumora_blender/webview")
    return blender


def build(webview=None) -> list:
    if webview:
        required = ("Lumora.Blender.WebView.exe", "Lumora.Blender.WebView.dll",
                    "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll", "coreclr.dll")
        for name in required:
            if not os.path.isfile(os.path.join(webview, name)):
                raise FileNotFoundError(f"Falta {name} en la publicación win-x64 de WebView2.")
    shutil.rmtree(DIST, ignore_errors=True)
    os.makedirs(DIST)
    blender_name = "lumora_blender_windows_x64.zip" if webview else "lumora_blender.zip"
    out = [build_blender(blender_name, webview)]

    sketchup = os.path.join(DIST, "lumora_sketchup.rbz")
    with zipfile.ZipFile(sketchup, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(os.path.join(ROOT, "sketchup", "lumora_sketchup.rb"), "lumora_sketchup.rb")
        add_tree(zf, os.path.join(ROOT, "sketchup", "lumora_sketchup"), "lumora_sketchup")
    out.append(sketchup)

    archicad = os.path.join(DIST, "lumora_archicad.zip")
    with zipfile.ZipFile(archicad, "w", zipfile.ZIP_DEFLATED) as zf:
        add_tree(zf, os.path.join(ROOT, "archicad", "lumora_archicad"), "lumora_archicad")
        add_tree(zf, os.path.join(ROOT, "link", "lumora_link"), "lumora_archicad/lumora_link")
        zf.write(os.path.join(ROOT, "archicad", "README.md"), "README.md")
    out.append(archicad)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--blender-webview", help="Carpeta de publicación autocontenida para win-x64")
    options.add_argument("--standard", action="store_true", help="Empaqueta Blender para el navegador del sistema")
    args = parser.parse_args(argv)
    webview = args.blender_webview
    if not webview and not args.standard and sys.platform == "win32" and platform.machine().upper() in {"AMD64", "X86_64"}:
        webview = publish_webview()
    for path in build(webview):
        print(os.path.relpath(path, ROOT), os.path.getsize(path), "bytes")
    package = "lumora_blender_windows_x64.zip" if webview else "lumora_blender.zip"
    mode = "dentro de Blender" if webview else "en el navegador del sistema"
    print(f"Instala dist/{package} para abrir Lumora {mode}.")


if __name__ == "__main__":
    main()
