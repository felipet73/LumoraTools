"""Reusable local GAD templates. References are notes, never paths to open or upload."""

import json
from pathlib import Path

import bpy
from bpy.props import (
    CollectionProperty,
    EnumProperty,
    IntProperty,
    PointerProperty,
    StringProperty,
)
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import frame_panel, rebar_panel
from . import municipal as docs


class Requirement(bpy.types.PropertyGroup):
    title: StringProperty(name="Requisito", maxlen=180)
    scope: EnumProperty(name="Modalidad", items=[(k, v, "") for k, v in docs.SCOPES.items()])
    reference: StringProperty(name="Referencia local", maxlen=160)


class Municipality(bpy.types.PropertyGroup):
    municipality: StringProperty(name="Municipio", maxlen=100)
    procedure: StringProperty(name="Trámite", maxlen=120)
    edition: StringProperty(name="Edición", maxlen=60)
    source: StringProperty(name="Fuente", maxlen=360)
    items: CollectionProperty(type=Requirement)


def choices(opts, context):
    # Dynamic EnumProperty strings must remain alive on Blender's Python side.
    global _choices
    _choices = [
        (str(i), p.municipality or "Perfil nuevo", p.procedure, i) for i, p in enumerate(opts.profiles)
    ]
    return _choices


class Dossier(bpy.types.PropertyGroup):
    project: StringProperty(name="Obra", maxlen=140)
    author: StringProperty(name="Responsable", maxlen=140)
    delivery: EnumProperty(name="Entrega", items=[(k, v, "") for k, v in docs.ROUTES.items()])
    profiles: CollectionProperty(type=Municipality)
    selected: EnumProperty(name="Perfil", items=choices)
    scope: EnumProperty(name="Añadir para", items=[(k, v, "") for k, v in docs.SCOPES.items()])


def active(opts):
    if not opts.profiles or not opts.selected:
        raise ValueError("Añade o importa un perfil municipal")
    return opts.profiles[int(opts.selected)]


def template(p):
    data = {k: getattr(p, k) for k in docs.LIMITS}
    for k in docs.SCOPES:
        data[k] = [r.title for r in p.items if r.scope == k]
    return docs.profile(dict(data, schema=docs.SCHEMA))


def add(opts, data):
    p = opts.profiles.add()
    for k in docs.LIMITS:
        setattr(p, k, data[k])
    for k in docs.SCOPES:
        for title in data[k]:
            item = p.items.add()
            item.title = title
            item.scope = k
    opts.selected = str(len(opts.profiles) - 1)


class LUMORA_OT_gad_edit(bpy.types.Operator):
    bl_idname = "lumora.gad_edit"
    bl_label = "Editar requisitos"
    bl_description = "Revisa y adapta los requisitos del expediente a las exigencias del municipio"
    bl_options = {"UNDO"}
    action: EnumProperty(items=[(k, k, "") for k in ("NEW", "DELETE", "ADD", "REMOVE")])
    index: IntProperty()

    def invoke(self, ctx, event):
        if self.action == "DELETE":
            return ctx.window_manager.invoke_confirm(self, event)
        return self.execute(ctx)

    def execute(self, ctx):
        opts = ctx.scene.lumora_dossier
        if self.action == "NEW":
            add(opts, docs.EXAMPLE)
        elif not opts.profiles:
            return {"CANCELLED"}
        elif self.action == "DELETE":
            opts.profiles.remove(int(opts.selected))
            if opts.profiles:
                opts.selected = "0"
        else:
            entries = active(opts).items
            if self.action == "ADD":
                if sum(r.scope == opts.scope for r in entries) >= 25:
                    self.report({"WARNING"}, "Máximo 25 requisitos por modalidad")
                    return {"CANCELLED"}
                entries.add().scope = opts.scope
            elif 0 <= self.index < len(entries):
                entries.remove(self.index)
        return {"FINISHED"}


class LUMORA_OT_gad_load(bpy.types.Operator, ImportHelper):
    bl_idname = "lumora.gad_load"
    bl_label = "Importar perfil municipal"
    bl_description = "Carga un perfil de requisitos para preparar el expediente municipal"
    bl_options = {"UNDO"}
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def execute(self, ctx):
        try:
            f = Path(self.filepath)
            if f.stat().st_size > 100000:
                raise ValueError("Perfil mayor de 100 kB")
            data = docs.profile(json.loads(f.read_text(encoding="utf-8-sig")))
            add(ctx.scene.lumora_dossier, data)
            return {"FINISHED"}
        except (ValueError, OSError, RecursionError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_OT_gad_export(bpy.types.Operator, ExportHelper):
    bl_idname = "lumora.gad_export"
    bl_label = "Exportar expediente o perfil"
    bl_description = "Elige el expediente o el perfil de requisitos y la ubicación donde guardar la exportación"
    profile_only: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})

    @property
    def filename_ext(self):
        return ".json" if self.profile_only else ".zip"

    def execute(self, ctx):
        try:
            opts = ctx.scene.lumora_dossier
            p = active(opts)
            data = template(p)
            if self.profile_only:
                raw = json.dumps(data, ensure_ascii=False, indent=2).encode()
            else:
                model = frame_panel.solved(ctx)
                cages = rebar_panel.collect(ctx.scene, model)
                scope = "openBim" if opts.delivery == "OPEN_BIM" else "traditional"
                notes = {r.title.strip(): r.reference for r in p.items if r.scope in ("common", scope)}
                raw = docs.package(model, cages, data, opts.delivery, opts.project, opts.author, notes)
            Path(bpy.path.ensure_ext(self.filepath, self.filename_ext)).write_bytes(raw)
            return {"FINISHED"}
        except (ValueError, OSError, KeyError, TypeError) as exc:
            self.report({"WARNING"}, str(exc))
            return {"CANCELLED"}


class LUMORA_PT_dossier(bpy.types.Panel):
    bl_label = "Expediente municipal"
    bl_idname = "LUMORA_PT_dossier"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Lumora"
    bl_parent_id = "LUMORA_PT_structures"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, ctx):
        from .structural_panel import _line

        ui = self.layout
        opts = ctx.scene.lumora_dossier
        ui.prop(opts, "project")
        ui.prop(opts, "author")
        ui.prop(opts, "delivery", expand=True)
        row = ui.row(align=True)
        row.operator("lumora.gad_edit", text="Nuevo perfil", icon="ADD").action = "NEW"
        row.operator("lumora.gad_load", text="Importar JSON", icon="IMPORT")
        _line(
            ui,
            "Configura los requisitos con la fuente vigente del municipio. Los valores iniciales son ejemplos.",
            "INFO",
        )
        if not opts.profiles:
            return
        row = ui.row(align=True)
        row.prop(opts, "selected", text="")
        row.operator("lumora.gad_edit", text="", icon="TRASH").action = "DELETE"
        p = active(opts)
        for k in docs.LIMITS:
            ui.prop(p, k)
        scope = "openBim" if opts.delivery == "OPEN_BIM" else "traditional"
        visible = [(i, r) for i, r in enumerate(p.items) if r.scope in ("common", scope)]
        ui.label(
            text=f"{len(visible)} requisitos · {sum(not r.reference.strip() for _, r in visible)} sin referencia"
        )
        for i, r in visible:
            box = ui.box()
            row = box.row(align=True)
            row.prop(r, "title", text="")
            op = row.operator("lumora.gad_edit", text="", icon="X")
            op.action = "REMOVE"
            op.index = i
            box.prop(r, "scope")
            box.prop(r, "reference")
        row = ui.row()
        row.prop(opts, "scope", text="")
        row.operator("lumora.gad_edit", text="Añadir requisito", icon="ADD").action = "ADD"
        btn = ui.row()
        try:
            template(p)
        except ValueError as exc:
            btn.enabled = False
            _line(ui, str(exc), "ERROR")
        btn.operator("lumora.gad_export", text="Guardar perfil JSON", icon="EXPORT").profile_only = True
        ok = btn.enabled and bool(opts.project.strip())
        try:
            model = frame_panel.state(ctx)
            ok = ok and bool(model and "result" in model)
        except ValueError:
            ok = False
        if not ok:
            _line(ui, "Completa la obra y el perfil. Genera y calcula el pórtico antes de exportar.", "INFO")
        _line(
            ui,
            "PDF de planos, memoria y lista de control. Las referencias no adjuntan archivos. En openBIM se incluye IFC4.",
            "INFO",
        )
        row = ui.row()
        row.enabled = ok
        row.operator("lumora.gad_export", text="Generar expediente ZIP", icon="EXPORT").profile_only = False


CLASSES = (
    Requirement,
    Municipality,
    Dossier,
    LUMORA_OT_gad_edit,
    LUMORA_OT_gad_load,
    LUMORA_OT_gad_export,
    LUMORA_PT_dossier,
)


def install(enabled):
    if enabled:
        bpy.types.Scene.lumora_dossier = PointerProperty(type=Dossier)
    else:
        del bpy.types.Scene.lumora_dossier
