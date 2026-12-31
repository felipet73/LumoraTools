"""Insert a checked section diagram in Blender without replacing the civil corridor."""

import json
from pathlib import Path

import bpy
from bpy_extras.io_utils import ImportHelper


def _truck_lines(ctx, uid, plan, sections, previous, site):
    """Keep swept paths separate from the measured pavement mesh."""
    from bisect import bisect_right

    report = plan["grade"].get("nevi", {}).get("roll", {})
    if not report.get("sweeps"):
        if previous:
            bpy.data.objects.remove(previous[0], do_unlink=True)
        return
    from .road_grade import centre

    stations = [s["pk"] for s in sections]
    scale = ctx.scene.unit_settings.scale_length
    verts, edges = [], []

    def height(pk, shift):
        k = max(1, min(len(stations) - 1, bisect_right(stations, pk)))
        levels = []
        for i in (k - 1, k):
            slope = report["stations"][i][1 if shift < 0 else 2]
            levels.append(centre(sections[i]) + abs(shift) * slope / 100)
        return (
            levels[0]
            + (pk - stations[k - 1]) * (levels[1] - levels[0]) / (stations[k] - stations[k - 1])
            + 0.03
        )

    from .road_roll import frame
    from math import cos, sin

    frames = [frame(s) for s in sections]

    def projected_height(pk, x, y):
        # Trailer PK records the position of the leading axle. Locate each
        # following point independently on the banked, graded pavement.
        for _ in range(4):
            i = max(0, min(len(stations) - 1, bisect_right(stations, pk) - 1))
            j = min(i + 1, len(stations) - 1)
            i = min((i, j), key=lambda k: abs(pk - stations[k]))
            u, v, angle = frames[i]
            pk = stations[i] - (x - u) * sin(angle) + (y - v) * cos(angle)
        return height(max(stations[0], min(pk, stations[-1])), (x - u) * cos(angle) + (y - v) * sin(angle))

    for sweep in report["sweeps"]:
        origin = len(verts)
        for pk, shift, _, x, y in sweep["track"]:
            verts.append((x / scale, y / scale, height(pk, shift) / scale))
        edges.extend((j, j + 1) for j in range(origin, len(verts) - 1))
        if "rearTrack" in sweep:
            origin = len(verts)
            for pk, x, y, _ in sweep["rearTrack"]:
                verts.append((x / scale, y / scale, projected_height(pk, x, y) / scale))
            edges.extend((j, j + 1) for j in range(origin, len(verts) - 1))
        for field in ("footprint", "rearFootprint"):
            if field in sweep:
                origin = len(verts)
                verts.extend(
                    (x / scale, y / scale, projected_height(sweep["pk"], x, y) / scale)
                    for x, y in sweep[field]
                )
                edges.extend((origin + i, origin + (i + 1) % 4) for i in range(4))
    mesh = bpy.data.meshes.new("Barrido de camión")
    mesh.from_pydata(verts, edges, [])
    mesh.update()
    if previous:
        line = previous[0]
        old = line.data
        line.data = mesh
        if not old.users:
            bpy.data.meshes.remove(old)
    else:
        line = bpy.data.objects.new("Camión · Ejes delanteros y posiciones críticas", mesh)
        ctx.collection.objects.link(line)
        line.color = (1, 0.43, 0.08, 1)
        line.show_in_front = True
    line["Lumora.Barrido"] = uid
    line["Lumora.Revision"] = plan["revision"]
    for s in report["sweeps"]:
        side = "Ida" if s["direction"] == 1 else "Vuelta"
        line[side + " · PK"] = s["pk"]
        if "joint" in s:
            line[side + " · Articulación °"] = s["joint"]
        line[side + " · Holgura m"] = s["gap"]
    ctx.view_layer.update()
    line["Lumora.Sello"] = site._stamp(line)


def _work_lines(ctx, uid, works, guides, revision, site):
    """Display inverts, crowns, toe and top lines separately from measured surfaces."""
    coords, edges = [], []
    scale = ctx.scene.unit_settings.scale_length
    for row in (works or {}).get("culverts", []) + (works or {}).get("treatments", []):
        path = row["path"]
        count = row.get("count", 1)
        height = row.get("diameter", row.get("height", 0) if row.get("kind") == "wall" else 0)
        a, b = path[0], path[-1]
        dx, dy = b[0] - a[0], b[1] - a[1]
        for j in range(count):
            f = (
                (j - (count - 1) / 2)
                * (height + 2 * row.get("thickness", 0) + 0.3)
                / max(1e-9, (dx * dx + dy * dy) ** 0.5)
            )
            for dz in [0, height] if height else [0]:
                start = len(coords)
                coords.extend(
                    ((x - f * dy) / scale, (y + f * dx) / scale, (z + dz) / scale) for x, y, z in path
                )
                edges.extend((k - 1, k) for k in range(start + 1, len(coords)))
                if dz:
                    edges.extend((k - len(path), k) for k in [start, len(coords) - 1])
    if not coords:
        if guides:
            bpy.data.objects.remove(guides[0], do_unlink=True)
        return
    mesh = bpy.data.meshes.new("Obras viales · Guías")
    mesh.from_pydata(coords, edges, [])
    mesh.update()
    if guides:
        guide = guides[0]
        old = guide.data
        guide.data = mesh
        if not old.users:
            bpy.data.meshes.remove(old)
    else:
        guide = bpy.data.objects.new("Alcantarillas y estabilización · Anteproyecto", mesh)
        ctx.collection.objects.link(guide)
        guide.show_in_front = True
        guide.color = (0.12, 0.48, 1.0, 1.0)
    guide["Lumora.ObrasViales"] = uid
    guide["Lumora.Revision"] = revision
    guide["Lumora.Detalle"] = json.dumps(works, ensure_ascii=False)
    ctx.view_layer.update()
    guide["Lumora.Sello"] = site._stamp(guide)


def draw(ctx, plan, diagnostic=False):
    from . import road_control, site_review as site, mass_haul

    obj = ctx.active_object
    tin = ctx.scene.lumora_control.road_tin
    if not obj or not tin or obj.get(site.SOURCE) is None or tin.get(site.SOURCE) != obj[site.SOURCE]:
        raise ValueError("Activa el corredor y su terreno del mismo XML.")
    ledger = json.loads(ctx.scene["_lm_terrain_" + obj[site.SOURCE][:32]])
    if (
        not isinstance(plan, dict)
        or plan.get("schema") != "Lumora.Mass.1"
        or not ledger["drawing"]
        or plan["drawing"] != ledger["drawing"]
        or plan["corridor"] != obj[site.PART]
        or plan["terrain"] != tin[site.PART]
        or plan["hash"] != ledger["fileHash"]
        or plan["revision"] != ledger["revision"]
    ):
        raise ValueError("El diagrama corresponde a otro dibujo, corredor, terreno o revisión.")
    current, _ = road_control.analyse(ctx)
    proposed = None
    if "grade" in plan["config"]:
        from . import road_grade

        obstacles = None
        if "sight" in plan["config"]["grade"].get("nevi", {}):
            from .road_visibility import Obstacles

            obstacles = Obstacles(ctx)
        if not current["valid"] or (not plan["complete"] and not diagnostic):
            raise ValueError("Revisa el corredor y la viabilidad de la propuesta.")
        verified, proposed = road_grade.replay(
            obj,
            tin,
            ctx.scene.unit_settings.scale_length,
            current["intervals"],
            plan,
            obstacles=obstacles,
            diagnostic=diagnostic,
            context=road_control.impact_context(
                ctx, obj[site.SOURCE], json.loads(obj.data["Lumora.Marco"]), plan["config"]["grade"]
            ),
        )
    else:
        verified = mass_haul.solve(current["intervals"], plan["config"])
    if diagnostic:
        from .road_visibility import render

        return render(ctx, obj, verified, ledger["revision"])
    rows = verified["parts"]
    if (
        not verified["complete"]
        or len(rows) != len(plan["parts"])
        or any(
            abs(row[k] - other[k]) > max(0.001, abs(row[k]) * 0.0001)
            for row, other in zip(rows, plan["parts"])
            for k in ("start", "end", "cut", "fill", "balance")
        )
    ):
        raise ValueError("Revisa la cobertura y las cantidades de la escena antes de dibujar.")
    uid = site._digest([obj[site.SOURCE], obj[site.PART], verified["region"]])
    found = [o for o in ctx.scene.objects if o.get("Lumora.Masa") == uid]
    if (
        len(found) > 1
        or found
        and (not site._stamp(found[0]) or site._stamp(found[0]) != found[0].get("Lumora.Sello"))
    ):
        raise ValueError("El diagrama fue modificado o copiado. Se conserva la edición local.")
    if proposed is not None:
        from . import road_geometry, road_bodies

        config = (
            plan["config"]["grade"]
            .get("nevi", {})
            .get("roll", {})
            .get("alignment", {})
            .get("project", {})
            .get("works", {})
        )
        proposal = verified["grade"].get("nevi", {}).get("project", {}).get("works")
        bodies = road_bodies.prepare(
            ctx,
            uid,
            config.get("hydro"),
            proposal,
            tin,
            site,
            shell=config.get("network", {}).get("river", {}).get("shell"),
        )
        guides = [o for o in ctx.scene.objects if o.get("Lumora.ObrasViales") == uid]
        if (
            len(guides) > 1
            or guides
            and (not site._stamp(guides[0]) or site._stamp(guides[0]) != guides[0].get("Lumora.Sello"))
        ):
            raise ValueError(
                "Se conservan las obras editadas localmente. Revisa la guía antes de actualizar."
            )
        paths = [o for o in ctx.scene.objects if o.get("Lumora.Barrido") == uid]
        if (
            len(paths) > 1
            or paths
            and (not site._stamp(paths[0]) or site._stamp(paths[0]) != paths[0].get("Lumora.Sello"))
        ):
            raise ValueError(
                "Se conserva el barrido editado localmente. Revisa la copia antes de actualizar."
            )
        alt = [o for o in ctx.scene.objects if o.get("Lumora.Rasante") == uid]
        if (
            len(alt) > 1
            or alt
            and (not site._stamp(alt[0]) or site._stamp(alt[0]) != alt[0].get("Lumora.Sello"))
        ):
            raise ValueError("La rasante alternativa tiene cambios locales. Se conserva la edición.")
        verts, faces = road_geometry.mesh(*road_geometry.loft(proposed))
        for station in proposed:
            for tri in station.get("sides", []):
                first = len(verts)
                verts.extend(tri)
                faces.append((first, first + 1, first + 2))
        geom = bpy.data.meshes.new("Rasante propuesta")
        geom.from_pydata(
            [tuple(v / ctx.scene.unit_settings.scale_length for v in pt) for pt in verts], [], faces
        )
        if geom.validate():
            bpy.data.meshes.remove(geom)
            raise ValueError("Geometría de rasante inválida.")
        geom.update()
        try:
            road_bodies.install(ctx, uid, ledger["revision"], site, bodies)
        except Exception:
            bpy.data.meshes.remove(geom)
            raise
        if alt:
            model = alt[0]
            previous = model.data
            model.data = geom
            if not previous.users:
                bpy.data.meshes.remove(previous)
        else:
            model = bpy.data.objects.new("Rasante propuesta · " + obj.name + " · " + verified["region"], geom)
            ctx.collection.objects.link(model)
            model.display_type = "WIRE"
            model.show_in_front = True
            model.color = (0.05, 0.88, 0.64, 1.0)
        model["Lumora.Rasante"] = uid
        model["Lumora.Revision"] = ledger["revision"]
        model["Lumora.Propuesta"] = json.dumps(plan, ensure_ascii=False)
        model["Costo USD"] = verified["cost"]
        model["Horas de equipo"] = verified["hours"]
        project = verified["grade"].get("nevi", {}).get("project")
        values = (
            {
                "Área por adquirir m²": sum(
                    lot["area"] for lot in project["lots"] if lot["use"] == "acquire"
                ),
                "Avalúo estimado USD": project["costs"]["acquisition"],
                "Redes por revisar": len(project["hits"]),
                "FS mínimo": project["fs"],
                "Cuneta izquierda m³/s": project["capacities"][0],
                "Cuneta derecha m³/s": project["capacities"][1],
            }
            if project
            else {}
        )
        works = (project or {}).get("works")
        if works:
            values.update(
                {
                    "Alcantarillas USD": works["pipes"],
                    "Muros USD": works["walls"],
                    "Estabilización USD": works["stabilization"],
                }
            )
        _work_lines(ctx, uid, works, guides, ledger["revision"], site)
        for key in list(model.keys()):
            if key.startswith("Lumora.Vial · "):
                del model[key]
        for key, value in values.items():
            if value is not None:
                model["Lumora.Vial · " + key] = value
        ctx.view_layer.update()
        model["Lumora.Sello"] = site._stamp(model)
        _truck_lines(ctx, uid, plan, proposed, paths, site)
    start = rows[0]["start"]
    length = rows[-1]["end"] - start
    scale = ctx.scene.unit_settings.scale_length
    yscale = length * 0.22 / max([abs(row["balance"]) for row in rows] + [0.001])
    points = [(0.0, 0.0, 0.0)] + [
        ((r["end"] - start) / scale, 0.0, r["balance"] * yscale / scale) for r in rows
    ]
    points.append((length / scale, 0.0, 0.0))
    mesh = bpy.data.meshes.new("Masas · PK y m³ en banco")
    mesh.from_pydata(points, [(i, i + 1) for i in range(len(rows))] + [(0, len(rows) + 1)], [])
    mesh.update()
    if found:
        chart = found[0]
        old = chart.data
        chart.data = mesh
        if not old.users:
            bpy.data.meshes.remove(old)
    else:
        chart = bpy.data.objects.new("Masas · " + obj.name + " · " + verified["region"], mesh)
        ctx.collection.objects.link(chart)
        chart.location = ctx.scene.cursor.location.copy()
    chart["Lumora.Masa"] = uid
    chart["Lumora.Revision"] = ledger["revision"]
    chart["Lumora.Diagrama"] = json.dumps(verified, ensure_ascii=False)
    chart["PK inicial m"] = start
    chart["Escala vertical m por m³"] = yscale
    chart["Costo USD"] = verified["cost"]
    ctx.view_layer.update()
    chart["Lumora.Sello"] = site._stamp(chart)
    return chart


class LUMORA_OT_mass_chart(bpy.types.Operator, ImportHelper):
    bl_idname = "lumora.mass_chart"
    bl_label = "Dibujar diagrama de masas"
    bl_description = "Usa el JSON de Terreno y CAD 3D. El origen del gráfico se sitúa en el cursor 3D"
    bl_options = {"UNDO"}
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, ctx):
        try:
            source = Path(self.filepath)
            if source.stat().st_size > 4 * 1024 * 1024:
                raise ValueError("Revisa el tamaño del archivo de masas.")
            chart = draw(ctx, json.loads(source.read_text(encoding="utf-8-sig")))
            self.report({"INFO"}, f"{chart.name} · USD {chart['Costo USD']:.2f}")
            return {"FINISHED"}
        except (
            KeyError,
            TypeError,
            ValueError,
            ArithmeticError,
            OSError,
            RuntimeError,
            RecursionError,
        ) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
