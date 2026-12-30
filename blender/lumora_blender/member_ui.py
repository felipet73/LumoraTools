"""Import profiles or reference axes without changing existing scene objects."""

import json
from pathlib import Path

import bpy
from bpy_extras.io_utils import ImportHelper, ExportHelper
from mathutils import Matrix, Vector
from .metal_scene import Kit
from . import coordination
from .link import LinkError
from .member_exchange import KEY, LIMIT, packet, subset


def insert(ctx, data, local, *, offset=None, scope=None, frame=None):
    if ctx.mode != "OBJECT" or ctx.scene.get("lumora_space_view"):
        raise ValueError("Usa la escena original en modo Objeto.")
    rows = data.pop("members")
    # Subtract large survey coordinates in double precision before creating Blender vectors.
    origin = offset if scope else rows[0]["start"] if local else (0, 0, 0)

    def point(xyz):
        values = coordination.rotate([(x - o) / 1000 for x, o in zip(xyz, origin)], frame)
        if frame and max(map(abs, values)) > 100000:
            raise ValueError("Revisa los hitos del modelo. El eje está a más de 100 km.")
        return Vector(values)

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
                z = x.cross(Vector(coordination.rotate(row["normal"], frame))).normalized()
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
            if row.get("sourceGroup"):
                obj["Lumora.FaseTekla" if data["source"] == "Tekla" else "Lumora.PlantaETABS"] = row["sourceGroup"]
            obj["Material de origen"] = row["material"] or ""
            obj["Identificador"] = row["id"]
            obj["Cargas de intercambio"] = json.dumps(row.get("loads", []), ensure_ascii=False)
            if scope:
                from . import member_sync

                member_sync.stamp(obj, scope, offset, kit.scale * 1000, frame)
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


def coordinated_file(ctx, data, update):
    """An offline batch must not replace a comparison open in the host."""
    from . import member_sync as sync

    scope = sync.digest(["file", data["source"], data["model"]])
    for ob in ctx.scene.objects:
        if KEY in ob and (ob.get("Origen"), ob.get("Modelo")) == (data["source"], data["model"]):
            if json.loads(ob.get(sync.STAMP, "{}")).get("scope") != scope:
                raise ValueError("El modelo ya tiene otra vía de entrada. Usa el vínculo de origen.")
    prior = sync._session.copy()
    try:
        review = sync.stage(dict(packet=data, scope=scope))
        rows = review["rows"]
        allowed = {"new", "incoming", "aligned"} if update else {"new"}
        ids = [row["id"] for row in rows if row["state"] in allowed]
        pending = sum(row["state"] not in allowed | {"same"} for row in rows)
        if ids:
            sync.pull(dict(revision=review["revision"], ids=ids))
        return len(ids), pending
    finally:
        sync.reset()
        sync._session.update(prior)


class LUMORA_OT_members_in(bpy.types.Operator, ImportHelper):
    bl_idname = "lumora.members_in"
    bl_label = "Importar barras de Tekla o ETABS"
    bl_description = "Lee los miembros del intercambio estructural y revisa su correspondencia con Tekla o ETABS"
    bl_options = {"UNDO"}
    filename_ext = ".json"
    filter_glob: bpy.props.StringProperty(default="*.json", options={"HIDDEN"})
    update_linked: bpy.props.BoolProperty(
        name="Actualizar barras coordinadas sin cambios locales",
        description="Solo para modelos con hitos. Conserva las ediciones locales y los conflictos",
    )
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
            data = packet(json.loads(path.read_text(encoding="utf-8-sig")))
            if coordination.configured(ctx.scene, data["source"], data["model"]):
                if self.local:
                    raise ValueError("Desactiva el cursor para usar la referencia del modelo.")
                if len(data["members"]) > 500:
                    raise ValueError("Usa lotes de hasta 500 barras para la revisión coordinada.")
                changed, pending = coordinated_file(ctx, data, self.update_linked)
                self.report({"WARNING" if pending else "INFO"},
                            f"Con hitos · {changed} aplicadas · {pending} pendientes · {len(data['members'])} leídas")
                return {"FINISHED"}
            count, axes = insert(ctx, data, self.local)
            self.report(
                {"INFO"},
                f"{count} perfiles I y {axes} ejes. Revisa orientación, uniones, cargas y apoyos antes de calcular.",
            )
            return {"FINISHED"}
        except (OSError, ValueError, RuntimeError, ArithmeticError, RecursionError, TypeError, LinkError, KeyError) as exc:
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


class LUMORA_OT_assign_member(bpy.types.Operator):
    bl_idname = "lumora.assign_member"
    bl_label = "Editar barras vinculadas"
    bl_description = "Usa la barra activa como referencia de perfil o material para las demás seleccionadas en el lote. Para cargas, elige una sola barra"
    bl_options = {"UNDO"}
    operation: bpy.props.EnumProperty(
        name="Asignar",
        items=[
            ("profile", "Perfil I", "ETABS incluye el material efectivo"),
            ("material", "Material estructural", "Conservar el acabado visual"),
            ("load", "Carga uniforme", "Editar una magnitud existente"),
        ],
    )
    index: bpy.props.IntProperty(name="N.º de carga", min=1, max=64, default=1)
    value: bpy.props.FloatProperty(name="Magnitud", min=-1e7, max=1e7, precision=5)

    def invoke(self, ctx, event):
        from . import member_sync as sync
        from .link import LinkError

        try:
            sheet, found, _ = sync.inspect()
            self.revision = sheet["revision"]
            self.ids = [key for key, (obj, _, _) in found.items() if obj in ctx.selected_objects]
            self.source = sheet["source"]
            self.active = next(
                r for r in sheet["rows"] if r["id"] in self.ids and found[r["id"]][0] == ctx.active_object
            )
            if len(self.ids) != len(ctx.selected_objects):
                raise ValueError()
            self.loads = (self.active["blender"] or {}).get("loads", [])
            if len(self.ids) == 1:
                self.operation = "load"
            if self.loads:
                self.value = self.loads[0]["value"]
            return ctx.window_manager.invoke_props_dialog(self, width=430)
        except (LinkError, StopIteration, ValueError):
            self.report(
                {"WARNING"}, "Compara en el complemento de origen y selecciona barras de ese modelo."
            )
            return {"CANCELLED"}

    def draw(self, ctx):
        col = self.layout
        col.prop(self, "operation")
        if self.operation == "load":
            col.label(
                text="Una barra · " + ("kN/m" if self.source == "ETABS" else "Unidades locales de Tekla")
            )
            for i, t in enumerate(self.loads, 1):
                col.label(text=f"{i} · {t['pattern']} · {t['axis']} = {t['value']:g}")
            if self.loads:
                col.prop(self, "index")
                col.prop(self, "value")
            else:
                col.label(text="Sin cargas compatibles", icon="INFO")
        else:
            donor = self.active["native"]
            col.label(text=f"Origen · {donor['name']} · {donor['profile']} · {donor['material'] or '—'}")
            col.label(text=f"Se actualizarán {len(self.ids) - 1} barras en Blender")
            if self.operation == "profile" and self.source == "ETABS":
                col.label(text="Incluye el material de la sección y su sustitución.")
        col.label(text="Confirma la devolución en " + self.source, icon="INFO")

    def execute(self, ctx):
        from . import member_sync as sync
        from .link import LinkError

        try:
            if not hasattr(self, "revision"):
                raise ValueError()
            donor = self.active["id"]
            req = dict(
                operation=self.operation,
                donor=donor,
                revision=self.revision,
                ids=[x for x in self.ids if x != donor],
            )
            if self.operation == "load":
                if len(self.ids) != 1 or self.index > len(self.loads):
                    raise ValueError()
                req.update(ids=[donor], key=self.loads[self.index - 1]["key"], value=self.value)
            sync.assign(req)
            self.report({"INFO"}, "Compara otra vez y confirma en " + self.source)
            return {"FINISHED"}
        except (ValueError, KeyError, LinkError):
            self.report({"WARNING"}, "Revisa la selección, la carga y los cambios pendientes del lote.")
            return {"CANCELLED"}


class LUMORA_OT_relay_member(bpy.types.Operator):
    bl_idname = "lumora.relay_member"
    bl_label = "Copiar asignación entre programas"
    bl_description = (
        "Compara en destino, selecciona sus barras y activa al final la barra del otro programa"
    )
    bl_options = {"UNDO"}
    operation: bpy.props.EnumProperty(items=[("profile", "Perfil I", ""), ("material", "Material", "")])

    def invoke(self, ctx, event):
        from .member_sync import equivalent_donor
        from .link import LinkError

        try:
            self.request, self.donor, self.target = equivalent_donor(ctx, self.operation)
            return ctx.window_manager.invoke_props_dialog(self, width=425)
        except (LinkError, ValueError, KeyError, TypeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}

    def draw(self, ctx):
        self.layout.label(text=f"{len(self.request['ids'])} barras en Blender · {self.target}")
        if self.operation == "profile":
            self.layout.label(text=f"Perfil equivalente · {self.donor['profile']}")
        self.layout.label(text="Material de referencia · " + self.donor["material"])
        if self.operation == "profile" and self.target == "Tekla":
            self.layout.label(text="Se conserva el material de cada destino.")
        self.layout.label(text="Verifica el grado y catálogo antes de confirmar.", icon="INFO")

    def execute(self, ctx):
        from .member_sync import equivalent_donor, assign
        from .link import LinkError

        try:
            if not hasattr(self, "request") or equivalent_donor(ctx, self.operation)[0] != self.request:
                raise ValueError()
            assign(self.request)
            self.report({"INFO"}, "Revisa las barras y confirma en " + self.target)
            return {"FINISHED"}
        except (LinkError, ValueError, KeyError, TypeError):
            self.report({"WARNING"}, "Vuelve a comparar y revisa la selección en destino.")
            return {"CANCELLED"}


class LUMORA_OT_member_forces(bpy.types.Operator):
    bl_idname = "lumora.member_forces"
    bl_label = "Comparar esfuerzos por estación"
    bl_description = "Selecciona hasta 50 barras sincronizadas del modelo activo de Tekla o ETABS"

    query: bpy.props.StringProperty(name="Barra, origen o caso")
    page: bpy.props.IntProperty(name="Página", min=1, default=1)

    def invoke(self, ctx, event):
        from . import member_sync as sync
        from .link import LinkError

        try:
            report, found, _ = sync.inspect()
            ids = [k for k, (ob, _, _) in found.items() if ob.select_get()]
            if not ids or len(ids) != len(ctx.selected_objects):
                raise ValueError()
            self.sheet = sync.results(dict(operation="read", revision=report["revision"], ids=ids))
        except (LinkError, ValueError, KeyError):
            self.report({"WARNING"}, "Compara en origen y selecciona de 1 a 50 barras sin diferencias.")
            return {"CANCELLED"}
        self.page = 1
        self.query = ""
        return ctx.window_manager.invoke_props_dialog(self, width=825)

    def draw(self, ctx):
        ui = self.layout
        ui.label(text="Ejes y signos de origen · kN y kN·m · Blender muestra H1 con compresión positiva")
        for note in self.sheet["notes"][:3]:
            ui.label(text=note, icon="INFO")
        q = self.query.casefold()
        rows = [
            r
            for r in self.sheet["items"]
            if q in " ".join(r[f] for f in ("name", "host", "model", "caseName", "step")).casefold()
        ]
        pages = max(1, (len(rows) + 7) // 8)
        bar = ui.row()
        bar.prop(self, "query")
        bar.prop(self, "page")
        bar.label(text=f"de {pages} · {len(rows)} registros")
        if not rows:
            ui.label(
                text="Sin esfuerzos. Revisa el filtro, el cálculo o sincroniza desde el complemento de origen."
            )
            return
        first = (min(self.page, pages) - 1) * 8
        for r in rows[first : first + 8]:
            box = ui.box()
            box.label(text=" · ".join(r[k] for k in ("host", "model", "name", "caseName", "step", "stamp")))
            line = box.row(align=True)
            line.label(text=f"x/L {r['station']:.4f}")
            for label, v in zip(("N", "V2", "V3", "T", "M2", "M3"), r["values"]):
                line.label(text=label + " " + ("—" if v is None else f"{v:.5g}"))

    def execute(self, ctx):
        return {"FINISHED"}
