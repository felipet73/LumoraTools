"""Import profiles or reference axes without changing existing scene objects."""

import json
from pathlib import Path

import bpy
from bpy_extras.io_utils import ImportHelper, ExportHelper
from mathutils import Matrix, Vector
from .metal_scene import Kit
from .member_exchange import KEY, LIMIT, packet, subset


def insert(ctx, data, local, *, offset=None, scope=None):
    if ctx.mode != "OBJECT" or ctx.scene.get("lumora_space_view"):
        raise ValueError("Usa la escena original en modo Objeto.")
    rows = data.pop("members")
    # Subtract large survey coordinates in double precision before creating Blender vectors.
    origin = offset if scope else rows[0]["start"] if local else (0, 0, 0)

    def point(xyz):
        return Vector([(x - o) / 1000 for x, o in zip(xyz, origin)])

    kit = Kit(ctx.scene, ctx.scene.cursor.location if local else (0, 0, 0))
    kit.root.name = "Lumora · " + data["source"] + " · " + data["model"]
    for mat in (kit.satin, kit.polish, kit.paint, kit.seal, kit.concrete, kit.line):
        if not mat.users:
            bpy.data.materials.remove(mat)
    axes = 0
    try:
        for row in rows:
            a, b = point(row["start"]), point(row["end"])
            x = (b - a).normalized()
            if x.length < 0.99:
                raise ValueError("Pérdida de precisión. Activa el origen local.")
            if row["section"]:
                h, w, tw, tf = [n / 1000 for n in row["section"]]
                kind = "IfcColumn" if abs(x.z) > 0.999999 else "IfcBeam"
                obj = kit.profile(a, b, h, w, tf, tw, kit.dark, kind)
                z = x.cross(Vector(row["normal"])).normalized()
                if not z.length:
                    raise ValueError("No se puede orientar el perfil. Activa el origen local.")
                obj.rotation_euler = Matrix((x, z.cross(x), z)).transposed().to_euler()
            else:
                axes += 1
                mesh = bpy.data.meshes.new("Eje de referencia")
                mesh.from_pydata([a / kit.scale, b / kit.scale], [(0, 1)], [])
                obj = bpy.data.objects.new("Eje", mesh)
                kit.root.objects.link(obj)
                obj.location = kit.origin
                obj.show_in_front = True
            obj.name = f"{row['name']} · {row['profile']}"
            obj[KEY] = json.dumps(dict(data, members=[row]), ensure_ascii=False, allow_nan=False)
            obj["Origen"] = data["source"]
            obj["Modelo"] = data["model"]
            obj["Perfil"] = row["profile"]
            obj["Material de origen"] = row["material"] or ""
            obj["Identificador"] = row["id"]
            if scope:
                from . import member_sync

                member_sync.stamp(obj, scope, offset, kit.scale * 1000)
        ctx.view_layer.update()
        if not kit.dark.users:
            bpy.data.materials.remove(kit.dark)
        if scope:
            for obj, row in zip(kit.root.objects, rows):
                current = member_sync.local_row(
                    obj, row, json.loads(obj[member_sync.STAMP]), kit.scale * 1000
                )
                if not member_sync.same(row, current):
                    raise ValueError("Pérdida de precisión en los ejes.")
            return kit.root
    except Exception:
        for obj in list(kit.root.objects):
            mesh = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            if not mesh.users:
                bpy.data.meshes.remove(mesh)
        bpy.data.collections.remove(kit.root)
        raise
    for ob in ctx.selected_objects:
        ob.select_set(False)
    for ob in kit.root.objects:
        ob.select_set(True)
    ctx.view_layer.objects.active = kit.root.objects[0]
    return len(rows) - axes, axes


class LUMORA_OT_members_in(bpy.types.Operator, ImportHelper):
    bl_idname = "lumora.members_in"
    bl_label = "Importar barras de Tekla o ETABS"
    bl_options = {"UNDO"}
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})
    local: bpy.props.BoolProperty(
        name="Primer nudo en el cursor 3D",
        default=False,
        description="Recomendado con coordenadas topográficas grandes. Conserva los datos de origen.",
    )

    def execute(self, ctx):
        try:
            path = Path(self.filepath)
            if path.stat().st_size > LIMIT:
                raise ValueError("Archivo mayor de 8 MiB.")
            count, axes = insert(ctx, packet(json.loads(path.read_text(encoding="utf-8-sig"))), self.local)
            self.report(
                {"INFO"},
                f"{count} perfiles I y {axes} ejes. Revisa orientación, uniones, cargas y apoyos antes de calcular.",
            )
            return {"FINISHED"}
        except (OSError, ValueError, RuntimeError, ArithmeticError, RecursionError, TypeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_members_out(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.members_out"
    bl_label = "Guardar selección para localizar en origen"
    bl_description = (
        "Conserva los identificadores y ejes originales. No modifica la geometría en Tekla ni ETABS"
    )
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, ctx):
        try:
            data = subset([ob.get(KEY) for ob in ctx.selected_objects])
            raw = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            if len(raw) > LIMIT:
                raise ValueError("Divide la selección en archivos menores de 8 MiB.")
            Path(self.filepath).write_bytes(raw)
            self.report({"INFO"}, f"{len(data['members'])} referencias para {data['source']}")
            return {"FINISHED"}
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_copy_axis(bpy.types.Operator):
    bl_idname = "lumora.copy_member_axis"
    bl_label = "Copiar posición entre Tekla y ETABS"
    bl_description = "Selecciona dos barras paralelas de igual largo. La activa define el eje global. Confirma el cambio en el complemento del destino"
    bl_options = {"UNDO"}

    def execute(self, ctx):
        from .member_sync import copy_axis

        try:
            target = copy_axis(ctx)
        except (KeyError, ValueError, TypeError, RuntimeError, ArithmeticError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, "Posición copiada en Blender. Compara y confirma en " + target)
        return {"FINISHED"}
