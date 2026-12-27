"""Shared form, units and wall-to-layout mapping for the native and linked guides."""

import json
from . import rebar_panel as bars
from . import wall_steel

SURFACES = {"IfcSlab", "IfcFooting", "IfcWall"}
TIES = ("tie", "offset", "start_n", "start_pitch", "pitch", "end_n", "end_pitch")
MESH = ("pitch_x", "pitch_y", "tighten", "as_bot_x", "as_bot_y", "as_top_x", "as_top_y")
STEPS = {
    "IfcColumn": (("cover", "faces", "side", "vertical_d"), TIES),
    "IfcBeam": (("cover", "bottom", "bottom_d", "top", "top_d"), TIES),
    "IfcSlab": (("slab_cover", "mesh_x", "mesh_y", "slab_upper"), MESH),
    "IfcFooting": (("foot_cover", "mesh_x", "mesh_y", "foot_upper"), MESH),
    "IfcWall": (("wall_edge", "wall_main", "wall_web", "wall_embed"),
                ("wall_tie", "wall_pitch", "wall_spacing")),
}
WALL = {
    "wall_edge": ("Longitud de borde", 250, 500, 300, "Ancho de cada extremo confinado, en mm"),
    "wall_main": ("Ø vertical de borde", 12, 32, 16, "Diámetro de las barras verticales de borde en mm"),
    "wall_web": ("Ø de alma", 12, 18, 12, "Diámetro vertical y horizontal del alma en mm"),
    "wall_embed": ("Prolongación inferior", 0, 3000, 0, "Prolongación en mm hacia la base. Comprueba la cimentación"),
    "wall_tie": ("Ø de cerco", 10, 16, 10, "Diámetro de los cercos de borde en mm"),
    "wall_pitch": ("Paso de cercos", 50, 100, 75, "Distancia entre ejes de cercos de borde en mm"),
    "wall_spacing": ("Paso de alma", 100, 250, 150, "Múltiplo del paso de cercos, al menos el doble, en mm"),
}
CHOICES = {"wall_main": wall_steel.DIAMETERS, "wall_web": wall_steel.DIAMETERS[:4],
           "wall_tie": (10, 12, 14, 16)}
FIELDS = {**bars.FIELDS, **{k: (label, 0, 1) for k, label in bars.SWITCHES.items()},
          **{k: v[:3] for k, v in WALL.items()}}
TIPS = {**bars.TIPS, **{k: v[4] for k, v in WALL.items()}}
DEFAULTS = {**bars.steel.DEFAULTS, **{k: v[3] for k, v in WALL.items()}}


def name(key):
    return key.removeprefix("wall_")


def settings(ctx, obj, kind):
    if kind == "IfcWall":
        spec = {name(k): v[3] for k, v in WALL.items()}
        spec["soil"] = ctx.scene.lumora_steel.soil_kpa
    else:
        spec = bars.proposal(ctx.scene.lumora_steel)
    if bars.KEY in obj:
        saved = json.loads(obj[bars.KEY])
        if not isinstance(saved, dict) or not saved.keys() <= spec.keys() or saved.get("fem"):
            raise ValueError("El armado anterior no es compatible. Conserva los muros con vanos en Elementos finitos.")
        spec.update(saved)
        if kind == "IfcWall":
            for field in WALL:
                key = name(field)
                if isinstance(spec[key], float) and spec[key].is_integer():
                    spec[key] = int(spec[key])
    return spec


def describe(ctx, obj, part):
    kind = part["kind"]
    spec = settings(ctx, obj, kind)
    keys = sum(STEPS[kind], ())
    return {"kind": kind, "inferred": bool(part.get("inferred")),
            "size": [round(1000 * (b - a), 2) for a, b in zip(part["lo"], part["hi"])],
            "values": {k: spec[name(k)] for k in keys},
            "fields": {k: [*FIELDS[k], TIPS[k]] for k in keys},
            "choices": {k: list(CHOICES[k]) for k in keys if k in CHOICES}}


def valid(key, value):
    _, low, high = FIELDS[key]
    return type(value) is int and low <= value <= high and (key not in CHOICES or value in CHOICES[key])


def check_first(part, spec):
    x, y, z = [round((b - a) * 1000, 3) for a, b in zip(part["lo"], part["hi"])]
    kind = part["kind"]
    if kind == "IfcWall":
        if not 250 <= min(x, y) <= 600 or not 1000 <= z <= 60000 or max(x, y) > 20000:
            raise ValueError("Muro macizo de 250 a 600 mm de espesor, altura de 1 a 60 m y longitud hasta 20 m.")
        if 2 * spec["edge"] + 200 > max(x, y):
            raise ValueError("Reduce los bordes para dejar al menos 200 mm de alma.")
        for key in ("wall_main", "wall_web"):
            if not valid(key, spec[name(key)]):
                raise ValueError("Revisa los diámetros comerciales del muro.")
    elif kind in ("IfcSlab", "IfcFooting"):
        prefix = "slab" if kind == "IfcSlab" else "foot"
        cover = spec[prefix + "_cover"]
        if 2 * cover + (spec["mesh_x"] + spec["mesh_y"]) * (1 + spec[prefix + "_upper"]) > z:
            raise ValueError("Las mallas y el recubrimiento superan el espesor.")
        if min(x, y) <= 2 * cover + max(spec["mesh_x"], spec["mesh_y"]):
            raise ValueError("Comprueba el ancho disponible para las mallas.")
    else:
        col = kind == "IfcColumn"
        width, depth = (x, y) if col else (min(x, y), z)
        bars.steel.bar_rows(col, width, depth, spec, spec["hooked"])


def details(layout):
    if layout.get("grids"):
        return [f"{label} · {v['count']} Ø{v['d']} cada {v['pitch']:.1f} mm"
                for label, v in layout["grids"].items()]
    if layout.get("wall"):
        return [f"{len(layout['bars'])} verticales · {2*len(layout['levels'])} cercos de borde",
                f"{len(layout['horizontal'])} horizontales · dos cortinas"]
    return [f"{len(layout['stations'])} estribos"]
