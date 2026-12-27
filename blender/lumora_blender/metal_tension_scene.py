"""Virtual box frame and drilled tie-down assembly, isolated from the headed option."""

from math import cos, sin, pi
from mathutils import Vector
from mathutils.geometry import tessellate_polygon
from .metal_scene import material


def circle(x, y, r, n=40):
    return [(x + r * cos(i * 2 * pi / n), y + r * sin(i * 2 * pi / n)) for i in range(n)]


def drilled(kit, label, center, height, outline, holes, mat):
    paths = [outline] + [circle(x, y, r)[::-1] for x, y, r in holes]
    loops = [[Vector((x, y, 0)) for x, y in pts] for pts in paths]
    flat = [q for loop in loops for q in loop]
    count = len(flat)
    faces = []
    index = 0
    for path in paths:
        for j in range(len(path)):
            lo, hi = index + j, index + (j + 1) % len(path)
            faces.append((lo, hi, hi + count, lo + count))
        index += len(path)
    triangles = tessellate_polygon(loops)
    if not triangles:
        raise ValueError("Perforación sin superficie.")
    # Blender versions returning vector triplets instead of indices.
    if not isinstance(triangles[0][0], int):
        ids = {tuple(v): i for i, v in enumerate(flat)}
        triangles = [tuple(ids[tuple(v)] for v in t) for t in triangles]
    for i, j, k in triangles:
        faces.extend([(k, j, i), (i + count, j + count, k + count)])
    pts = [Vector((pt.x, pt.y, z)) * 0.001 for z in (-height / 2, height / 2) for pt in flat]
    return kit.part(label, pts, faces, Vector(center) * 0.001, mat, "IfcVirtualElement", 0)


def coloured_ring(kit, piece, ring, name, limit):
    """Four quad faces per angular station. Never duplicate the steel."""
    count = len(ring["sectors"])
    points = []
    faces = []
    for i in range(count):
        angle = 2 * pi * (i - 0.5) / count
        for radius, sign in (
            (piece["inner"], -1),
            (piece["outer"], -1),
            (piece["outer"], 1),
            (piece["inner"], 1),
        ):
            points.append(
                Vector((radius * cos(angle), radius * sin(angle), sign * piece["height"] / 2)) * 0.001
            )
        a = i * 4
        b = (i + 1) % count * 4
        faces.extend((a + j, b + j, b + (j + 1) % 4, a + (j + 1) % 4) for j in range(4))
    obj = kit.part(
        f"Nervio {ring['index']} · {name}",
        points,
        faces,
        Vector(piece["xyz"]) * 0.001,
        material("Contacto · presión baja", (0.05, 0.31, 0.58)),
        "IfcVirtualElement",
        0,
    )
    for tag, clr in (
        ("Presión intermedia", (0.04, 0.65, 0.58)),
        ("Indicio de fisuración", (1.0, 0.45, 0.04)),
        ("Exceso de presión", (0.96, 0.05, 0.08)),
    ):
        obj.data.materials.append(material("Contacto · " + tag, clr))
    for face in obj.data.polygons:
        sector = face.index // 4
        q = ring["sectors"][sector]
        face.material_index = 3 if q > limit else 2 if ring["damaged"][sector] else int(q > 0.35 * limit)
    obj["Nervio"] = ring["index"]
    obj["Presión_máxima_MPa"] = ring["peakMPa"]
    obj["Deslizamiento_mm"] = ring["slipMM"]
    obj["Huella_irreversible_mm"] = ring["setMM"]
    obj["Pérdida_rigidez_pct"] = 100 * ring["loss"]
    obj["Sectores_con_indicio"] = ring["cracked"]
    obj["Presión_sector_MPa"] = ring["sectors"]
    return obj


def draw(kit, tied, stage):
    kit.collection("Camisas y montantes cajón · alternativa")
    info = tied["summary"]
    steel = material("Cajón soldado", (0.14, 0.36, 0.51), 0.68)
    gold = material("Barras roscadas", (0.87, 0.44, 0.09), 0.58)
    sleeve = material("Camisa de pilote", (0.08, 0.56, 0.44), 0.53)
    red = material("Exceso de la alternativa", (0.96, 0.06, 0.03))
    rails = {v["name"]: v for v in info["rails"]}
    plates = {
        ob["layout_id"]: ob
        for ob in kit.scene.objects
        if "layout_id" in ob and ob["layout_id"].startswith("PL-")
    }
    items = []

    def register(obj, tag, row):
        obj["layout_id"] = tag
        obj["Tracción_virtual"] = row["name"]
        obj["DC_tracción"] = row["dc"]
        obj["Caso_de_control"] = row["case"]
        obj["Estado"] = "Ensayo · requiere verificación sísmica, geotécnica y de montaje"
        obj.hide_viewport = True
        obj.hide_render = True
        items.append(tag)

    for part in tied["parts"]:
        row = rails[part["rail"]]
        obj = kit.box(
            part["kind"] + " · " + part["rail"],
            Vector(part["xyz"]) * 0.001,
            Vector(part["size"]) * 0.001,
            red if row["dc"] > 1 else steel,
            "IfcVirtualElement",
            bevel=0,
        )
        obj["Acero_kg"] = part["kg"]
        register(obj, "TD-" + part["id"], row)
    count = len(items)
    groups = []
    for site, row in zip(tied["details"], info["rows"], strict=True):
        start = len(items)
        ref = plates["PL-" + row["name"]]
        width, length, t = [
            2 * max(abs(pt.co[k]) for pt in ref.data.vertices) * kit.scale * 1000 for k in range(3)
        ]
        outline = [(x * width / 2, y * length / 2) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        obj = drilled(
            kit,
            "Placa perforada · " + site["name"],
            (ref.location * kit.scale - kit.origin) * 1000,
            t,
            outline,
            site["holes"],
            steel,
        )
        register(obj, "TD-PL-" + row["name"], row)
        rods = iter(site["peakKN"])
        gaps = iter(row.get("gapsMM", []))
        contact = row.get("cyclic", {}).get("nonlinear", {})
        rings = iter(contact.get("rings", []))
        group = []
        for piece in site["pieces"]:
            kind = piece["kind"]
            mat = gold if kind in ("Tirante", "Tuerca") else sleeve
            holes = list(piece["holes"])
            if piece["inner"]:
                holes.append([0, 0, piece["inner"]])
            if kind == "Nervio" and contact.get("rings"):
                obj = coloured_ring(kit, piece, next(rings), site["name"], contact["limitMPa"])
                obj["Estudio_sin_calibrar"] = contact["sensitivity"]
                if study := contact.get("study"):
                    station = study["stations"][obj["Nervio"] - 1]
                    obj["Profundidad_mm"] = station["depthMM"]
                    obj["Espesor_mm"] = station["thicknessMM"]
                    if "edgeMPa" in station:
                        obj["Borde_elástico_MPa"] = station["edgeMPa"]
                        obj["Revisar_borde"] = station["edgeMPa"] >= study["thresholdMPa"]
                    obj["Paso_mm"] = station["pitchMM"]
                    obj["Rigidez_inicial_MPa_mm"] = station["effectiveMPaMM"]
                    obj["Separación_libre_mínima_mm"] = study["gapMM"]
                group.append(piece["id"])
            else:
                obj = drilled(
                    kit,
                    kind + " · " + site["name"],
                    piece["xyz"],
                    piece["height"],
                    circle(0, 0, piece["outer"], 6 if kind == "Tuerca" else 40),
                    holes,
                    red if row["dc"] > 1 else mat,
                )
            obj["Acero_kg"] = piece["kg"]
            if kind == "Camisa" and "cyclic" in row:
                test = row["cyclic"]
                if contact.get("rings"):
                    obj["Deslizamiento_mm"] = contact["slipMM"]
                    obj["Pérdida_rigidez_pct"] = 100 * contact["loss"]
                    obj["Nervios_con_indicios"] = contact["cracked"]
                    obj["DC_contacto_no_lineal"] = contact["contactDC"]
                    obj["Estudio_sin_calibrar"] = contact["sensitivity"]
                obj["Estado_cíclico"] = {
                    "NO_TEST": "Falta ensayo",
                    "MISMATCH": "Incompatible",
                    "EXCEEDED": "Insuficiente",
                    "COVERED": "Bloque cubierto",
                }[test["status"]]
                obj["Presión_directa_MPa"] = test["positiveMPa"]
                obj["Presión_inversa_MPa"] = test["reverseMPa"]
                obj["Rango_MPa"] = test["rangeMPa"]
                obj["Ángulo_grados"] = test["angleDeg"]
                obj["Desde"] = test["fromCase"]
                obj["Hasta"] = test["toCase"]
                if row.get("cageGapMM") is not None:
                    obj["Holgura_jaula_mm"] = row["cageGapMM"]
            if kind == "Tirante":
                if "gapsMM" in row:
                    obj["Holgura_vaina_mm"] = next(gaps)
                    obj["Objetivo_mm"] = row["requiredMM"]
                    if obj["Holgura_vaina_mm"] < row["requiredMM"]:
                        obj.data.materials[0] = red
                obj["Tracción_kN"] = next(rods)
                obj["Diámetro_mm"] = piece["outer"] * 2
            register(obj, piece["id"], row)
        if group:
            stage(
                dict(name="Contacto · " + row["name"], case=contact["criticalCase"], dc=contact["contactDC"]),
                group,
            )
        groups.append((row, items[start:]))
    stage(dict(name="Tracción · conjunto", case=info["case"], dc=info["peak"]), items)
    stage(dict(name="Tracción · cajones", case=info["case"], dc=info["steelDC"]), items[:count])
    for row, ids in groups:
        stage(dict(row, name="Tracción · " + row["name"]), ids)
