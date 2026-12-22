"""Builds the installable packages in dist/.

    python scripts/package.py

- dist/lumora_blender.zip   Blender add-on/extension (lumora_link vendored inside)
- dist/lumora_blender_windows_x64.zip  optional, with the published WebView2 host
- dist/lumora_sketchup.rbz  SketchUp extension (Extensiones › Administrador de extensiones › Instalar)
- dist/lumora_archicad.zip  Archicad companion: unzip and run ``python -m lumora_archicad``
"""

from __future__ import annotations

import argparse
import os
import shutil
import zipfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DIST = os.path.join(ROOT, "dist")
SKIP = ("__pycache__", ".pyc", ".DS_Store")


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
    out = [build_blender("lumora_blender.zip")]
    if webview:
        out.append(build_blender("lumora_blender_windows_x64.zip", webview))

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blender-webview", help="Carpeta de publicación autocontenida para win-x64")
    args = parser.parse_args()
    for path in build(args.blender_webview):
        print(os.path.relpath(path, ROOT), os.path.getsize(path), "bytes")
