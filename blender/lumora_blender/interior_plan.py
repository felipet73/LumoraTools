"""Interiorismo ↔ Blender: pure helpers (no bpy) so they are tested outside Blender.

Lumora's viewer is three.js (Y up, -Z north, +X east, meters). Blender is Z up.
glTF import converts the geometry; cameras, sun and lamps sent by the panel are
converted here with the same rule: (x, y, z) three → (x, -z, y) Blender.
"""

import math
import re
from typing import Any, Dict, List, Sequence, Tuple

try:  # packaged add-on or repository
    from .link import LinkError
except ImportError:  # loaded by the tests as a plain module
    from lumora_link import LinkError  # type: ignore

Vec = Tuple[float, float, float]

# Same rules as the API (apps/api/src/intelligence/interior-ai.ts): checked
# again here because the add-on must not trust the browser.
BLOCKED: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"^\s*(?:import|from)\s+(?!bpy\b|mathutils\b|math\b|random\b|bmesh\b)([\w.]+)", re.M), "Importa un módulo no permitido"),
    (re.compile(r"\b__import__\b|\bimportlib\b"), "Importación dinámica"),
    (re.compile(r"\b(?:eval|exec|compile)\s*\("), "Ejecución dinámica de código"),
    (re.compile(r"\bopen\s*\("), "Acceso a archivos"),
    (re.compile(r"\b(?:os|sys|subprocess|socket|shutil|ctypes|pathlib|urllib|requests)\s*\."), "Módulo del sistema"),
    (re.compile(r"bpy\.ops\.wm\.(?:quit_blender|save_|open_mainfile|read_)"), "Operación de archivo o cierre de Blender"),
    (re.compile(r"bpy\.ops\.script\.|bpy\.utils\.(?:register_|execfile)|\.as_module\("), "Ejecución de otros scripts"),
    (re.compile(r"\b__builtins__\b|\bglobals\s*\(|\blocals\s*\("), "Acceso a builtins"),
]
MAX_SCRIPT = 60000


def script_issues(script: object) -> List[str]:
    """Reasons a script cannot run (empty when acceptable)."""
    if not isinstance(script, str) or not script.strip():
        return ["Script vacío"]
    out: List[str] = []
    for pattern, why in BLOCKED:
        if pattern.search(script) and why not in out:
            out.append(why)
    if len(script) > MAX_SCRIPT:
        out.append("Script demasiado largo")
    return out


def to_blender(v: Sequence[Any]) -> Vec:
    """three.js (Y up) → Blender (Z up)."""
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        raise LinkError("BAD_REQUEST")
    x, y, z = (float(c) for c in v)
    if not all(math.isfinite(c) for c in (x, y, z)):
        raise LinkError("BAD_REQUEST")
    return (x, -z, y)


def hex_color(value: object, default: Vec = (1.0, 1.0, 1.0)) -> Vec:
    """'#rrggbb' (sRGB) → linear RGB for Blender."""
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        return default

    def lin(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    return tuple(lin(int(value[i : i + 2], 16)) for i in (1, 3, 5))  # type: ignore[return-value]


def sky_angles(direction: Sequence[Any]) -> Tuple[float, float]:
    """Sun direction (three, towards the sun) → Nishita (elevation, rotation) in radians.

    Cycles places the Nishita sun at (-cos e·sin r, cos e·cos r, sin e).
    """
    x, y, z = to_blender(direction)
    n = math.sqrt(x * x + y * y + z * z) or 1.0
    x, y, z = x / n, y / n, z / n
    elevation = math.asin(max(-1.0, min(1.0, z)))
    rotation = math.atan2(-x, y)
    return elevation, rotation


def look_rotation(position: Vec, target: Vec) -> Tuple[float, float, float]:
    """Euler XYZ so a Blender camera/lamp at ``position`` looks at ``target`` (-Z forward, Y up)."""
    dx, dy, dz = (target[0] - position[0], target[1] - position[1], target[2] - position[2])
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
    if dist < 1e-9:
        return (0.0, 0.0, 0.0)
    dx, dy, dz = dx / dist, dy / dist, dz / dist
    # Pitch from the horizon and heading around Z; X rotation 90° = looking at the horizon.
    pitch = math.asin(max(-1.0, min(1.0, dz)))
    heading = math.atan2(dy, dx)
    return (math.pi / 2 + pitch, 0.0, heading - math.pi / 2)


ENGINES = ("CYCLES", "BLENDER_EEVEE_NEXT", "BLENDER_EEVEE")


def render_settings(message: Dict[str, Any], available: Sequence[str] = ENGINES) -> Dict[str, Any]:
    """Validated render settings from the panel (unknown engines fall back to an available one)."""
    s = message.get("settings") if isinstance(message.get("settings"), dict) else {}
    panorama = s.get("panorama") is True
    wanted = str(s.get("engine") or "CYCLES")
    # Only Cycles renders panoramic (equirectangular) cameras.
    if panorama and "CYCLES" in available:
        wanted = "CYCLES"
    if wanted not in available:
        # EEVEE changed its id in 4.2 and back in 5.0: use whichever exists.
        eevee = [e for e in available if e.startswith("BLENDER_EEVEE")]
        wanted = eevee[0] if wanted.startswith("BLENDER_EEVEE") and eevee else ("CYCLES" if "CYCLES" in available else available[0])

    def num(key: str, lo: int, hi: int, default: int) -> int:
        try:
            v = int(s.get(key, default))
        except (TypeError, ValueError):
            v = default
        return max(lo, min(hi, v))

    try:
        exposure = float(s.get("exposure", 1.0))
    except (TypeError, ValueError):
        exposure = 1.0
    exposure = max(0.05, min(8.0, exposure if math.isfinite(exposure) else 1.0))
    width = num("width", 64, 8192, 1920)
    height = num("height", 64, 8192, 1080)
    if panorama:
        # Equirectangular images are always 2:1 (what 360° viewers expect).
        width = max(512, width - width % 2)
        height = width // 2
    return {
        "engine": wanted,
        "samples": num("samples", 1, 4096, 256),
        "width": width,
        "height": height,
        "panorama": panorama,
        "denoise": s.get("denoise") is not False,
        # three's toneMappingExposure is linear; Blender's exposure is in stops.
        "exposure_stops": round(math.log2(exposure), 3),
    }


def lamp_power(kind: str, intensity: object) -> float:
    """three.js candela → Blender watts (a 60 cd bulb ≈ 75 W point lamp)."""
    try:
        v = float(intensity)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(v) or v <= 0:
        return 0.0
    return min(5000.0, v * (1.25 if kind != "AREA" else 2.0))


DEV_TOOLS_PORT = 4305
DEV_APP_PORT = 4300


def interior_url(web_url: str, port: int, token: str) -> str:
    """Interiorismo with the link in the fragment (never sent to servers)."""
    base = web_url.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    if base.endswith("/tools"):
        base = base[: -len("/tools")]
    if not base.startswith(("https://", "http://127.0.0.1", "http://localhost")):
        raise LinkError("INVALID_URL")
    # In development the tools panel runs on its own server (:4305) and the
    # LumoraNet app on :4300; in production both share one origin.
    for host in ("http://127.0.0.1", "http://localhost"):
        if base == f"{host}:{DEV_TOOLS_PORT}":
            base = f"{host}:{DEV_APP_PORT}"
    return f"{base}/?app=interior-design#aplicaciones&link={port}&token={token}"


def link_code(port: int, token: str) -> str:
    """Code the user can paste in Interiorismo when the browser opens elsewhere."""
    return f"{port}:{token}"
