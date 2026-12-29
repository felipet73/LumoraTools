"""Insert a checked section diagram in Blender without replacing the civil corridor."""

import json
from pathlib import Path

import bpy
from bpy_extras.io_utils import ImportHelper


def draw(ctx, plan):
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
    verified = mass_haul.solve(current["intervals"], plan["config"])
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
