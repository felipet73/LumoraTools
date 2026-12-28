"""Temporary solid shading and selectable warehouse details for the open Bonsai model."""
from collections import Counter
from decimal import Decimal
import textwrap

import bpy
from bpy.app.handlers import persistent
from bpy.props import EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy.utils import previews

from . import bonsai_variance as variance, scene

_session = None
_icons = None
_empty = [("NONE", "Sin cronograma", "")]
_modes = [(key, " − ".join(names), "Comparación de cantidades por recurso")
          for key, names in variance.MODES.items()]


def _reports(self, context):
    return _session.items if _session else _empty


def _changed(self, context):
    if _session and not _session.starting:
        _session.paint(self)


class LUMORA_PG_variance(bpy.types.PropertyGroup):
    report: EnumProperty(name="Cronograma y corte", items=_reports, update=_changed, options={"SKIP_SAVE"})
    mode: EnumProperty(name="Comparación", items=_modes, update=_changed, options={"SKIP_SAVE"})
    tolerance: FloatProperty(name="Tolerancia", min=0, max=100, subtype="PERCENTAGE",
        description="Desviación porcentual admitida respecto al segundo valor", update=_changed, options={"SKIP_SAVE"})
    query: StringProperty(name="Filtrar", description="Código, recurso, unidad, rubro, presupuesto o departamento",
                          update=_changed, options={"SKIP_SAVE"})


def _viewports(screen):
    return [a for a in screen.areas if a.type == "VIEW_3D"]


class Map:
    def __init__(self, context, tool, file, reports):
        self.starting = True
        self.file = file
        self.screen = context.screen
        self.scene = context.scene
        self.reports = reports
        self.items = [(key, value["label"] + (" · " + key[-6:] if len(reports) > 1 else ""), key)
                      for key, value in reports.items()]
        self.objects = {}
        self.shading = []
        self.drill = None
        self.cursor = 0
        for obj in context.scene.objects:
            if obj.type not in {"MESH", "CURVE", "SURFACE", "FONT"}:
                continue
            try:
                entity = tool.Ifc.get_entity(obj)
                if not entity or not entity.is_a("IfcProduct"):
                    continue
                self.objects[obj] = (entity.GlobalId, tuple(obj.color))
            except (AttributeError, KeyError, RuntimeError, ReferenceError):
                continue
        self.loaded = {gid for gid, _ in self.objects.values()}

    def current(self, context):
        return self.scene == context.scene and self.screen == context.screen and scene._bonsai_file()[1] is self.file

    def activate(self, cfg, key, mode, tolerance, query):
        cfg.report, cfg.mode, cfg.tolerance, cfg.query = key, mode, tolerance, query
        for area in _viewports(self.screen):
            shade = area.spaces.active.shading
            self.shading.append((shade, shade.type, shade.color_type))
            shade.type, shade.color_type = "SOLID", "OBJECT"
        self.starting = False
        self.paint(cfg)

    def paint(self, cfg):
        self.drill = None
        self.rows = {}
        self.counts = Counter()
        self.status = {}
        report = self.reports[cfg.report]["rows"]
        for gid, rows in report.items():
            selected = [r for r in rows if variance.matches(r, cfg.query)]
            if selected:
                self.rows[gid] = selected
        costs = [variance.number(r.get("CostoEjecutadoUSD")) for group in self.rows.values() for r in group]
        self.cost = sum((c for c in costs if c is not None), Decimal(0)) if any(c is not None for c in costs) else None
        self.missing = len(self.rows.keys() - self.loaded)
        for obj, (gid, _) in self.objects.items():
            try:
                code = variance.classify(self.rows.get(gid, []), cfg.mode, cfg.tolerance)
                obj.color = (*variance.PALETTE[code][1], 1)
                self.status[obj] = code
                self.counts[code] += 1
            except (ReferenceError, RuntimeError, AttributeError):
                continue
        for area in _viewports(self.screen):
            area.tag_redraw()

    def restore(self):
        for obj, (_, color) in self.objects.items():
            try:
                obj.color = color
            except (RuntimeError, ReferenceError, AttributeError):
                continue
        for shade, mode, source in self.shading:
            try:
                shade.color_type, shade.type = source, mode
            except (RuntimeError, ReferenceError, TypeError):
                continue
        try:
            for area in _viewports(self.screen):
                area.tag_redraw()
        except ReferenceError:
            pass

    def select(self, context, guid="", code=""):
        if context.mode != "OBJECT":
            raise ValueError("Pasa a modo Objeto para seleccionar en el IFC.")
        targets = [o for o in context.visible_objects if o in self.status and not o.hide_select and
                   (self.objects[o][0] == guid if guid else self.status[o] == code)]
        if not targets:
            raise ValueError("Sin piezas seleccionables. Revisa filtros y visibilidad en Blender.")
        for obj in context.selected_objects:
            obj.select_set(False)
        for obj in targets:
            obj.select_set(True)
        context.view_layer.objects.active = targets[0]
        if not bpy.app.background:
            for area in _viewports(self.screen):
                region = next((r for r in area.regions if r.type == "WINDOW"), None)
                if region:
                    with context.temp_override(area=area, region=region):
                        if bpy.ops.view3d.view_selected.poll():
                            bpy.ops.view3d.view_selected()
                    break
        return len(targets)


@persistent
def clear(*args):
    global _session
    old, _session = _session, None
    if old:
        old.restore()


def _watch():
    if _session and not _session.current(bpy.context):
        clear()
    return 0.6 if _session else None


def activate(context, key="", mode="USE_PLAN", tolerance=0, query="", project="", guid=""):
    global _session
    tool, file = scene._bonsai_file()
    if not file or not _viewports(context.screen):
        raise ValueError("Abre el proyecto IFC en Bonsai y una vista 3D.")
    if project and file.by_type("IfcProject")[0].GlobalId != project:
        raise ValueError("Cambió el proyecto IFC. Revisa el archivo de destino.")
    reports = variance.read(file)
    if not reports:
        raise ValueError("No hay consumos vinculados a productos. Sincroniza Bodega en Seguimiento.")
    key = key or next(iter(reports))
    if key not in reports or (guid and guid not in reports[key]["rows"]):
        raise ValueError("Cambió el seguimiento del IFC. Vuelve a revisar los datos.")
    if mode not in variance.MODES or not 0 <= tolerance <= 100:
        raise ValueError("Revisa la comparación y la tolerancia.")
    clear()
    view = Map(context, tool, file, reports)
    if not view.loaded.intersection(reports[key]["rows"]):
        raise ValueError("Carga en Bonsai los elementos IFC vinculados al seguimiento.")
    _session = view
    try:
        view.activate(context.window_manager.lumora_variance, key, mode, tolerance, query)
        if guid:
            view.select(context, guid=guid)
        if not bpy.app.timers.is_registered(_watch):
            bpy.app.timers.register(_watch, first_interval=0.6)
        return sum(view.counts.values()) - view.counts["OTHER"]
    except Exception:
        clear()
        raise


def handle(message):
    try:
        if message.get("action") == "clear":
            clear()
            return {"count": 0}
        if message.get("action") != "show" or not message.get("mapId") or not message.get("project"):
            raise ValueError("Vuelve a revisar el seguimiento del IFC.")
        count = activate(bpy.context, key=message["mapId"], project=message["project"],
                         guid=message.get("element", ""), mode=message["mode"],
                         tolerance=float(message["tolerance"]))
        return {"count": count}
    except Exception as exc:
        return {"error": str(exc)[:240]}


class LUMORA_OT_variance(bpy.types.Operator):
    bl_idname = "lumora.bonsai_variance"
    bl_label = "Desviaciones IFC · Bodega"
    bl_description = "Compara recursos del IFC activo. Los colores son temporales y no modifican el IFC"
    action: StringProperty(default="show")
    status: StringProperty()
    index: IntProperty()
    guid: StringProperty()

    def execute(self, context):
        try:
            if self.action == "clear":
                clear()
            elif self.action == "show":
                if _session and _session.current(context):
                    cfg = context.window_manager.lumora_variance
                    activate(context, cfg.report, cfg.mode, cfg.tolerance, cfg.query)
                else:
                    activate(context)
            elif _session and _session.current(context):
                if self.action == "select":
                    _session.select(context, code=self.status)
                elif self.action == "row":
                    _session.drill = (self.guid, self.index)
                    _session.cursor = 0
                elif self.action == "move":
                    _session.cursor = self.index
            else:
                clear()
            return {"FINISHED"}
        except Exception as exc:
            self.report({"WARNING"}, str(exc)[:200])
            return {"CANCELLED"}


def _fmt(value, money=False):
    n = variance.number(value)
    if n is None:
        return "—"
    text = f"{n:.2f}" if money else f"{n:.8f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")


def _lines(layout, text):
    for piece in textwrap.wrap(str(text), 32):
        layout.label(text=piece)


def _button(layout, action, text="", icon="NONE"):
    op = layout.operator(LUMORA_OT_variance.bl_idname, text=text, icon=icon)
    op.action = action
    return op


def _details(box, view, row, cfg):
    unit = str(row.get("Unidad", ""))
    _lines(box, row.get("Presupuesto", ""))
    if row.get("OrigenPlan") == "Proporcional":
        box.label(text="Presupuesto o plan prorrateado", icon="INFO")
    split = box.split(factor=0.66)
    split.label(text="Cantidad · " + unit)
    split.label(text="Costo USD")
    for name in ("Presupuestado", "Planificado", "Ejecutado"):
        amount = box.split(factor=0.66)
        amount.label(text=f"{name} · {_fmt(row.get(name))}")
        amount.label(text=_fmt(row.get("Costo" + name + "USD"), True))
    diff, pct = variance.delta(row, cfg.mode)
    if diff is not None:
        relative = _fmt(round(pct, 2)) + " %" if pct is not None else "base cero"
        box.label(text=f"Diferencia · {_fmt(diff)} {unit} · {relative}")
    if row.get("PrecioUnitarioUSD") is not None:
        box.label(text=f"Tarifa · {_fmt(row['PrecioUnitarioUSD'])} USD/{unit}")
    qty, cost = variance.number(row.get("Ejecutado")), variance.number(row.get("CostoEjecutadoUSD"))
    if qty and cost is not None:
        box.label(text=f"Real · {_fmt(round(cost/qty, 4))} USD/{unit}")
    moves = variance.movements(row)
    if not moves:
        box.label(text="Sin uso asignado" if moves == [] else "Detalle de movimientos inválido")
        return
    i = min(max(0, view.cursor), len(moves) - 1)
    nav = box.row(align=True)
    left = nav.row()
    left.enabled = i > 0
    _button(left, "move", icon="TRIA_LEFT").index = i - 1
    nav.label(text=f"Uso {i+1} de {len(moves)}")
    right = nav.row()
    right.enabled = i + 1 < len(moves)
    _button(right, "move", icon="TRIA_RIGHT").index = i + 1
    move = moves[i]
    box.label(text=f"{move.get('day', '')} · {_fmt(move.get('quantity'))} {unit} · USD {_fmt(move.get('cost'), True)}")
    for key, label in (("activity", "Actividad"), ("task", "Id de tarea"), ("invoice", "Factura"),
                       ("dispatch", "Egreso"), ("lot", "Lote"), ("entry", "Asiento"), ("id", "Uso")):
        if move.get(key):
            _lines(box, label + " · " + str(move[key]))


def draw(layout, context):
    view = _session
    if not view or not view.current(context):
        _button(layout, "show", "Desviaciones IFC · Bodega", "COLOR")
        return
    cfg = context.window_manager.lumora_variance
    box = layout.box()
    header = box.row(align=True)
    header.label(text="Desvíos IFC", icon="COLOR")
    _button(header, "show", icon="FILE_REFRESH")
    _button(header, "clear", "Restaurar", "LOOP_BACK")
    box.prop(cfg, "report", text="")
    box.prop(cfg, "mode", text="")
    box.prop(cfg, "tolerance")
    box.prop(cfg, "query", text="", icon="VIEWZOOM")
    box.label(text="Plan completo · Uso al corte")
    if view.cost is not None:
        box.label(text=f"Total filtrado · USD {_fmt(view.cost, True)}")
    for key, (name, _) in variance.PALETTE.items():
        count = view.counts[key]
        if not count and key not in ("HIGH", "OK", "LOW"):
            continue
        bar = box.row(align=True)
        bar.label(text=f"{name} · {count}", icon_value=_icons[key].icon_id)
        side = bar.row()
        side.enabled = bool(count)
        _button(side, "select", icon="RESTRICT_SELECT_OFF").status = key
    if view.missing:
        box.label(text=f"Sin cargar · {view.missing}", icon="INFO")
    obj = context.active_object
    if not obj or not obj.select_get() or obj not in view.objects:
        box.label(text="Selecciona un elemento IFC", icon="EYEDROPPER")
        return
    gid = view.objects[obj][0]
    rows = view.rows.get(gid, [])
    box.label(text=obj.name, icon="OBJECT_DATA")
    box.label(text=gid)
    if not rows:
        box.label(text="Sin recursos en esta vista")
        return
    if rows[0].get("_unit"):
        box.label(text="Departamento · " + rows[0]["_unit"])
    costs = [variance.number(r.get("CostoEjecutadoUSD")) for r in rows]
    known = [amount for amount in costs if amount is not None]
    if known:
        box.label(text=f"Costo real · USD {_fmt(sum(known, Decimal(0)), True)}")
    absent = sum(variance.status(r, cfg.mode, cfg.tolerance) == "UNKNOWN" for r in rows)
    if absent:
        box.label(text=f"Sin comparación · {absent} de {len(rows)}", icon="INFO")
    current = view.drill[1] if view.drill and view.drill[0] == gid else next(
        (i for i, r in enumerate(rows) if r.get("Ejecutado") is not None), 0)
    for i, row in enumerate(rows):
        state = variance.status(row, cfg.mode, cfg.tolerance)
        resource = box.box()
        header = resource.row(align=True)
        header.label(text=str(row.get("Rubro", "")), icon_value=_icons[state].icon_id)
        op = _button(resource, "row", f"{row.get('Codigo', '')} · {row.get('Recurso', '')}",
                     "TRIA_DOWN" if current == i else "TRIA_RIGHT")
        op.guid, op.index = gid, i if current != i else -1
        if current == i:
            _details(resource, view, row, cfg)


def install(enable):
    global _icons
    handlers = bpy.app.handlers
    for group in (handlers.save_pre, handlers.load_pre, handlers.undo_pre, handlers.redo_pre):
        if enable:
            group.append(clear)
        elif clear in group:
            group.remove(clear)
    if enable:
        bpy.types.WindowManager.lumora_variance = PointerProperty(type=LUMORA_PG_variance, options={"SKIP_SAVE"})
        _icons = previews.new()
        for code, (_, color) in variance.PALETTE.items():
            icon = _icons.new(code)
            icon.icon_size = (16, 16)
            icon.icon_pixels_float = [*color, 1.0] * 256
    else:
        clear()
        if bpy.app.timers.is_registered(_watch):
            bpy.app.timers.unregister(_watch)
        del bpy.types.WindowManager.lumora_variance
        previews.remove(_icons)
        _icons = None


CLASSES = (LUMORA_PG_variance, LUMORA_OT_variance)
