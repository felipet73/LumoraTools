"""Minimal vector PDF writer for drawings from a stock Blender installation.

Coordinates are millimetres from the upper left. Only geometry and escaped
WinAnsi text are emitted. No external renderers, fonts, URLs or actions.
"""

import zlib
from math import cos, pi, sin

PT = 72 / 25.4
INK = "15314b"
TEAL = "006d72"
SOFT = "eaf3f6"
LIGHT = "c3d6de"
MUTED = "506c82"
ORANGE = "ad4c19"
WHITE = "ffffff"


def color(rgb):
    return " ".join(f"{int(rgb[i : i + 2], 16) / 255:.3f}" for i in (0, 2, 4))


def literal(s):
    s = " ".join(str(s).split()).replace("−", "-").replace("→", ">").replace("φ", "phi")
    return s.encode("cp1252", "replace").hex()


class Page:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.data = ["1 J 1 j"]

    def path(self, pts, stroke=INK, weight=0.22, fill=None, closed=False):
        cmds = [f"{color(stroke)} RG {weight * PT:.2f} w"]
        if fill:
            cmds.append(color(fill) + " rg")
        for i, (x, y) in enumerate(pts):
            cmds.append(f"{x * PT:.3f} {(self.h - y) * PT:.3f} " + ("l" if i else "m"))
        if closed:
            cmds.append("h")
        self.data.append(" ".join(cmds) + (" B" if fill else " S"))

    def line(self, x, y, x1, y1, stroke=INK, weight=0.22):
        self.path([(x, y), (x1, y1)], stroke, weight)

    def box(self, x, y, w, h, fill=None, stroke=LIGHT, weight=0.2):
        self.path([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], stroke, weight, fill, True)

    def circle(self, x, y, r, stroke=INK, fill=None, weight=0.2):
        self.path(
            [(x + r * cos(i * pi / 12), y + r * sin(i * pi / 12)) for i in range(24)],
            stroke,
            weight,
            fill,
            True,
        )

    def text(self, x, y, s, size=9, ink=INK, bold=False, limit=None):
        raw = literal(s)
        # Conservative character widths constrain long project names to the title block.
        width = sum(
            0.31
            if chr(c) in " iljt.,':;!|"
            else 0.94
            if chr(c) in "WMmw%@"
            else 0.75
            if chr(c).isupper()
            else 0.61
            for c in bytes.fromhex(raw)
        )
        if limit and width:
            size = min(size, limit * PT / width)
        self.data.append(
            f"BT /{'B' if bold else 'R'} {size:.2f} Tf {color(ink)} rg {x * PT:.2f} {(self.h - y) * PT:.2f} Td <{raw}> Tj ET"
        )


def pdf(pages):
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    for name in ("Helvetica", "Helvetica-Bold"):
        objs.append(
            f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} /Encoding /WinAnsiEncoding >>".encode()
        )
    kids = []
    for page in pages:
        i = len(objs) + 1
        kids.append(f"{i} 0 R")
        objs.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page.w * PT:.3f} {page.h * PT:.3f}] "
                f"/Resources << /Font << /R 3 0 R /B 4 0 R >> >> /Contents {i + 1} 0 R >>"
            ).encode()
        )
        stream = zlib.compress("\n".join(page.data).encode("ascii"))
        objs.append(
            f"<< /Length {len(stream)} /Filter /FlateDecode >>\nstream\n".encode() + stream + b"\nendstream"
        )
    objs[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(kids)}] >>".encode()
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    table = []
    for i, body in enumerate(objs, 1):
        table.append(f"{len(out):010d} 00000 n \n")
        out.extend(f"{i} 0 obj\n".encode() + body + b"\nendobj\n")
    out.extend(
        (
            f"xref\n0 {len(table) + 1}\n0000000000 65535 f \n"
            + "".join(table)
            + f"trailer\n<< /Size {len(table) + 1} /Root 1 0 R >>\nstartxref\n{len(out)}\n%%EOF\n"
        ).encode()
    )
    return bytes(out)
