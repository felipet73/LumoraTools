"""One live comparison per active scene. Host writes are performed only by
its native add-in, after re-reading the selection and explicit confirmation.
"""

import hashlib
import json
import math
import re

import bpy
from mathutils import Vector

from .link import LinkError
from . import member_actions as actions, coordination
from .member_exchange import KEY, packet

_session = {}
STAMP = "lumora_member_sync"


def reset():
    _session.clear()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def mesh_id(obj):
    mesh = obj.data
    return digest(
        [
            [list(v.co) for v in mesh.vertices],
            [list(e.vertices) for e in mesh.edges],
            [list(p.vertices) for p in mesh.polygons],
        ]
    )


def stamp(obj, scope, offset, scale, frame=None):
    obj[STAMP] = json.dumps(
        dict(
            scope=scope,
            offset=offset,
            frame=frame,
            scale=scale,
            mesh=mesh_id(obj),
            modifiers=[m.type for m in obj.modifiers],
        )
    )


def same(a, b):
    return (
        actions.load_match(a.get("loads", []), b.get("loads", []))
        and a.get("sourceGroup") == b.get("sourceGroup")
        and a.get("overrideName") == b.get("overrideName")
        and all(a[k] == b[k] for k in ("id", "profile", "name", "material"))
        and all(math.dist(a[k], b[k]) <= 0.05 for k in ("start", "end"))
        and all(
            (a[k] is None and b[k] is None) or (a[k] and b[k] and math.dist(a[k], b[k]) <= tol)
            for k, tol in (("section", 0.001), ("normal", 1e-5))
        )
    )


def local_row(ob, base, meta, scale):
    if (
        ob.type != "MESH"
        or ob.library
        or ob.data.library
        or ob.parent
        or ob.constraints
        or ob.animation_data
        or ob.data.shape_keys
        or ob.data.users != 1
        or ob.children
        or ob.data.animation_data
        or ob.vertex_groups
        or ob.data.uv_layers
        or ob.data.color_attributes
        or any(p.material_index for p in ob.data.polygons)
        or ob.rigid_body
        or [m.type for m in ob.modifiers] != meta["modifiers"]
        or mesh_id(ob) != meta["mesh"]
        or meta["scale"] != scale
        or any(abs(x - 1) > 1e-6 for x in ob.delta_scale)
        or ob.delta_location.length
        or any(ob.delta_rotation_euler)
    ):
        raise ValueError("Edición local fuera de alcance")
    matrix = ob.matrix_world
    if ob.rotation_mode != "XYZ" or matrix.to_3x3().determinant() <= 0 or any(x <= 0 for x in ob.scale):
        raise ValueError("Transformación no compatible")
    if base["section"]:
        if any(abs(x - 1) > 1e-6 for x in ob.scale[1:]):
            raise ValueError("No escales la sección")
        normal = list(matrix.to_3x3().col[1].normalized())
        lo, hi = (fn(v.co.x for v in ob.data.vertices) for fn in (min, max))
        points = [Vector((x, 0, 0)) for x in (lo, hi)]
    else:
        normal = None
        points = [v.co for v in ob.data.vertices]
    if normal is not None:
        normal = coordination.rotate(normal, meta.get("frame"), back=True)
    a, b = (coordination.to_native([x * scale for x in matrix @ point], meta) for point in points)
    return dict(meta.get("assignment", base), start=a, end=b, normal=normal)


def stage(msg):
    scope = msg.get("scope")
    if not isinstance(scope, str) or not re.fullmatch("[0-9a-f]{64}", scope):
        raise LinkError("MEMBER_MODEL")
    try:
        data = packet(msg.get("packet"))
        factors = actions.terms(msg["terms"]) if msg.get("terms") is not None else None
    except (TypeError, ValueError, OverflowError) as exc:
        raise LinkError("MEMBER_PACKET") from exc
    if len(data["members"]) > 500:
        raise LinkError("MEMBER_LIMIT")
    ctx = bpy.context
    reset()
    _session.update(scene=ctx.scene, scope=scope, data=data, terms=factors)
    return review(msg)


def inspect():
    ctx = bpy.context
    if not _session or _session["scene"] != ctx.scene:
        raise LinkError("MEMBER_SESSION")
    if ctx.mode != "OBJECT" or ctx.scene.get("lumora_space_view"):
        raise LinkError("MEMBER_MODE")
    ctx.view_layer.update()
    data = _session["data"]
    source, model = data["source"], data["model"]
    scale = ctx.scene.unit_settings.scale_length * 1000
    found = {}
    offset = frame = None
    file_scope = digest(["file", source, model])
    for ob in ctx.scene.objects:
        if KEY not in ob or STAMP not in ob:
            continue
        try:
            meta = json.loads(ob[STAMP])
            if meta["scope"] != _session["scope"]:
                # Mixing the offline and live routes would produce two editable copies.
                if file_scope in (meta["scope"], _session["scope"]):
                    other = json.loads(ob[KEY])
                    if (other.get("source"), other.get("model")) == (source, model):
                        raise LinkError("MEMBER_MODEL")
                continue
            origin = packet(json.loads(ob[KEY]))
            if (origin["model"], origin["source"]) != (model, source) or len(origin["members"]) != 1:
                raise LinkError("MEMBER_MODEL")
            base = origin["members"][0]
            if base["id"] in found:
                raise LinkError("MEMBER_DUPLICATE")
            if offset is not None and (offset != meta["offset"] or frame != meta.get("frame")):
                raise LinkError("MEMBER_MODEL")
            offset, frame = meta["offset"], meta.get("frame")
            if frame:
                coordination.check_frame(frame)
                if offset != [x * 1000 for x in frame["origin"]] or meta["scale"] != scale:
                    raise LinkError("MEMBER_MODEL")
            found[base["id"]] = (ob, base, meta)
        except (TypeError, ValueError, KeyError, IndexError) as exc:
            raise LinkError("MEMBER_MODEL") from exc
    if offset is None:
        try:
            frame = coordination.configured(ctx.scene, source, model)
        except (ValueError, KeyError, TypeError) as exc:
            raise LinkError("MEMBER_MODEL") from exc
        if frame:
            offset = [x * 1000 for x in frame["origin"]]
        else:
            point = data["members"][0]["start"]
            offset = [v - s * scale for v, s in zip(point, ctx.scene.cursor.location)]
    rows = []
    for remote in data["members"]:
        key = remote["id"]
        local = base = None
        state = "new"
        if key in found:
            ob, base, meta = found[key]
            try:
                local = local_row(ob, base, meta, scale)
                packet(dict(data, members=[local]))
                state = actions.change_state(base, local, remote, same)
            except (ValueError, TypeError, KeyError, ArithmeticError):
                state = "blocked"
                local = None
        rows.append(dict(id=key, state=state, native=remote, blender=local, base=base))
    book = actions.book(ctx.scene, _session["scope"], _session["terms"], source)
    revision = digest([_session["scope"], offset, frame, scale, rows, book])
    return dict(source=source, model=model, revision=revision, rows=rows, book=book), found, (offset, frame)


def review(msg):
    return inspect()[0]


def selection(msg, allowed):
    report, found, placement = inspect()
    if msg.get("scope") is not None and msg["scope"] != _session["scope"]:
        raise LinkError("MEMBER_MODEL")
    if msg.get("revision") != report["revision"]:
        raise LinkError("MEMBER_STALE")
    ids = msg.get("ids")
    if (
        not isinstance(ids, list)
        or not ids
        or not all(isinstance(x, str) for x in ids)
        or len(set(ids)) != len(ids)
    ):
        raise LinkError("MEMBER_SELECTION")
    chosen = [r for r in report["rows"] if r["id"] in ids and r["state"] in allowed]
    if len(chosen) != len(ids) or (
        any(r["state"] == "conflict" for r in chosen) and msg.get("overwrite") is not True
    ):
        raise LinkError("MEMBER_SELECTION")
    return chosen, found, placement


def fetch(msg):
    chosen, _, _ = selection(msg, {"outgoing", "conflict"})
    return dict(_session["data"], members=[r["blender"] for r in chosen])


def pull(msg):

    rows, found, placement = selection(msg, {"incoming", "new", "conflict", "aligned"})
    return apply_rows(msg, rows, found, placement)


def apply_rows(msg, rows, found, placement, assign=False):
    from .member_ui import insert

    ctx = bpy.context
    for row in rows:
        if row["id"] in found:
            old = found[row["id"]][0]
            if any(old.lock_location) or any(old.lock_rotation) or any(old.lock_scale):
                raise LinkError("MEMBER_LOCKED")
    payload = dict(_session["data"], members=[r["native"] for r in rows])
    # Build and validate the complete replacement before touching any live mesh.
    try:
        offset, frame = placement
        root = insert(ctx, payload, False, offset=offset, scope=_session["scope"], frame=frame)
    except (RuntimeError, ValueError, ArithmeticError) as exc:
        raise LinkError("MEMBER_GEOMETRY") from exc
    touched = []
    created_materials = {mat for ob in root.objects for mat in ob.data.materials if mat}
    for new in list(root.objects):
        key = new["Identificador"]
        if key not in found:
            touched.append(new)
            continue
        old = found[key][0]
        if assign:
            meta = json.loads(new[STAMP])
            meta["assignment"] = json.loads(new[KEY])["members"][0]
            new[STAMP] = json.dumps(meta)
            new[KEY] = old[KEY]
        mesh = old.data
        new.data.materials.clear()
        for mat in mesh.materials:
            new.data.materials.append(mat)
        old.data = new.data
        old.location = new.location
        old.rotation_euler = new.rotation_euler
        old.scale = (1, 1, 1)
        old.show_in_front = new.show_in_front
        if bool(new.modifiers) != bool(old.modifiers):
            old.modifiers.clear()
            for mod in new.modifiers:
                copy = old.modifiers.new(mod.name, mod.type)
                if mod.type == "BEVEL":
                    copy.width, copy.segments, copy.harden_normals = mod.width, mod.segments, True
        for k in ("Lumora.FaseTekla", "Lumora.PlantaETABS", "Canto_mm", "Ancho_mm", "Ala_mm", "Alma_mm", "Longitud_mm", "ifc_class"):
            if k not in new and k in old:
                del old[k]
        for k in (
            KEY,
            STAMP,
            "Lumora.FaseTekla",
            "Lumora.PlantaETABS",
            "Perfil",
            "Material de origen",
            "Cargas de intercambio",
            "Canto_mm",
            "Ancho_mm",
            "Ala_mm",
            "Alma_mm",
            "Longitud_mm",
            "ifc_class",
        ):
            if k in new:
                old[k] = new[k]
        bpy.data.objects.remove(new, do_unlink=True)
        if not mesh.users:
            bpy.data.meshes.remove(mesh)
        touched.append(old)
    for material in created_materials:
        if material.users == 0:
            bpy.data.materials.remove(material)
    if not root.objects:
        bpy.data.collections.remove(root)
    ctx.view_layer.update()
    for ob in ctx.selected_objects:
        ob.select_set(False)
    for ob in touched:
        if ob.name in ctx.view_layer.objects:
            ob.select_set(True)
            ctx.view_layer.objects.active = ob
    return review(msg)


def move(msg):
    rows, found, _ = selection(msg, {"same", "outgoing"})
    delta = msg.get("delta")
    if (
        not isinstance(delta, list)
        or len(delta) != 3
        or not any(delta)
        or any(type(x) not in (int, float) or not abs(x) <= 1e6 for x in delta)
    ):
        raise LinkError("MEMBER_DELTA")
    ctx = bpy.context
    scale = ctx.scene.unit_settings.scale_length * 1000
    objects = [found[r["id"]][0] for r in rows]
    if any(any(ob.lock_location) for ob in objects):
        raise LinkError("MEMBER_LOCKED")
    before = [ob.location.copy() for ob in objects]
    try:
        for ob in objects:
            frame = json.loads(ob[STAMP]).get("frame")
            ob.location += Vector(coordination.rotate(delta, frame)) / scale
        after = review(msg)
        by_id = {r["id"]: r["blender"] for r in after["rows"]}
        for r in rows:
            for key in ("start", "end"):
                expected = [x + d for x, d in zip(r["blender"][key], delta)]
                actual = by_id[r["id"]]
                if actual is None or math.dist(expected, actual[key]) > 0.05:
                    raise LinkError("MEMBER_GEOMETRY")
        return after
    except Exception:
        for ob, location in zip(objects, before):
            ob.location = location
        ctx.view_layer.update()
        raise


HANDLERS = dict(memberStage=stage, memberReview=review, memberFetch=fetch, memberPull=pull, memberMove=move)


def copy_axis(ctx):
    """Explicit 1:1 relay, without assuming that host GUIDs or origins coincide."""
    if (
        ctx.mode != "OBJECT"
        or len(ctx.selected_objects) != 2
        or ctx.active_object not in ctx.selected_objects
    ):
        raise ValueError("Selecciona dos barras vinculadas. Activa la de origen en último lugar.")
    source = ctx.active_object
    target = next(ob for ob in ctx.selected_objects if ob != source)
    scale = ctx.scene.unit_settings.scale_length * 1000

    def read(ob):
        if KEY not in ob or STAMP not in ob:
            raise ValueError("Compara las barras con los complementos de origen antes de trasladar el eje.")
        origin = packet(json.loads(ob[KEY]))
        base = origin["members"][0]
        current = local_row(ob, base, json.loads(ob[STAMP]), scale)
        return origin["source"], base, current, json.loads(ob[STAMP])

    src, _, a, first = read(source)
    dst, base, b, second = read(target)
    if src == dst:
        raise ValueError("Elige una barra de Tekla y otra de ETABS.")
    if not same(base, b) or any(target.lock_location):
        raise ValueError("El destino tiene cambios o su posición está bloqueada.")
    a, b = coordination.paired(a, first, b, second)
    # Copy only a translation, including when the native endpoints are reversed.
    offset = [(a["start"][i] + a["end"][i] - b["start"][i] - b["end"][i]) / 2 for i in range(3)]
    expected = [[v + x for v, x in zip(b[k], offset)] for k in ("start", "end")]

    def matches(points):
        return any(
            all(math.dist(q, a[k]) <= 0.05 for q, k in zip(points, order))
            for order in (("start", "end"), ("end", "start"))
        )

    if not matches(expected):
        raise ValueError(
            "Se requieren ejes paralelos de igual longitud en el mismo marco de referencia."
        )
    before = target.location.copy()
    try:
        target.location += Vector(offset) / scale
        ctx.view_layer.update()
        _, _, updated, _ = read(target)
        updated = coordination.project_row(updated, second)
        if not matches([updated["start"], updated["end"]]):
            raise ValueError("La precisión del modelo no permite copiar el eje.")
    except Exception:
        target.location = before
        ctx.view_layer.update()
        raise
    return dst


def equivalent_donor(ctx, operation):
    """Look up a native counterpart in the destination batch. Do not infer grades from geometry."""
    report, found, _ = inspect()
    source = ctx.active_object
    if not source or source not in ctx.selected_objects or STAMP not in source or KEY not in source:
        raise ValueError("Activa una barra vinculada del otro programa.")
    data = packet(json.loads(source[KEY]))
    if data["source"] == report["source"]:
        raise ValueError("Compara primero en la aplicación de destino.")
    peer = local_row(
        source, data["members"][0], json.loads(source[STAMP]), ctx.scene.unit_settings.scale_length * 1000
    )
    ids = [
        r["id"] for r in report["rows"] if r["id"] in found and found[r["id"]][0] in ctx.selected_objects
    ]
    if len(ids) != len(ctx.selected_objects) - 1 or not ids:
        raise ValueError("Selecciona los destinos del lote y una barra activa del otro programa.")
    matches = {}
    for row in report["rows"]:
        item = row["native"]
        if not item["material"] or item["material"] != peer["material"]:
            continue
        if operation == "profile":
            if (
                not peer["section"]
                or not item["section"]
                or math.dist(item["section"], peer["section"]) > 0.001
            ):
                continue
        key = (item["profile"], item.get("overrideName")) if operation == "profile" else item["material"]
        matches[key] = item
    if len(matches) != 1:
        raise ValueError(
            "Incluye en destino una referencia inequívoca del mismo material y, si corresponde, de la misma sección I."
        )
    donor = next(iter(matches.values()))
    return (
        dict(ids=ids, donor=donor["id"], revision=report["revision"], operation=operation),
        donor,
        report["source"],
    )


def assign(msg):
    rows, found, placement = selection(msg, {"same", "outgoing"})
    source = _session["data"]["source"]
    donor = next((r for r in _session["data"]["members"] if r["id"] == msg.get("donor")), None)
    if msg.get("operation") in ("profile", "material") and any(
        any(math.dist(r["native"][k], r["blender"][k]) > 0.05 for k in ("start", "end")) for r in rows
    ):
        raise LinkError("MEMBER_ASSIGNMENT")
    try:
        changes = [
            dict(
                r,
                native=actions.edit(
                    r["blender"], source, donor, msg.get("operation"), msg.get("value"), msg.get("key")
                ),
            )
            for r in rows
        ]
    except (ValueError, TypeError) as exc:
        raise LinkError("MEMBER_ASSIGNMENT") from exc
    return apply_rows(msg, changes, found, placement, True)


def factors(msg):
    report = review(msg)
    book = report["book"]
    scope = _session["scope"]
    if not book or msg.get("revision") != report["revision"] or msg.get("scope", scope) != scope:
        raise LinkError("MEMBER_STALE")
    state, remote, local = book["state"], book["native"], book["blender"]
    op = msg.get("operation")
    if state == "conflict" and msg.get("overwrite") is not True:
        raise LinkError("MEMBER_SELECTION")
    if op == "receive" and state in ("incoming", "conflict", "new", "aligned"):
        actions.set_book(bpy.context.scene, scope, remote, remote, report)
    elif op == "fetch" and state in ("outgoing", "conflict"):
        return dict(terms=local)
    elif op in ("edit", "copy") and state in ("same", "outgoing"):
        try:
            if op == "edit":
                term = next(
                    t
                    for t in local
                    if t["combo"] == msg.get("combo") and t["caseName"] == msg.get("caseName")
                )
                term["factor"] = msg.get("factor")
                if not term["factor"]:
                    raise ValueError()
            else:
                other = msg.get("fromScope")
                if not isinstance(other, str) or not re.fullmatch("[0-9a-f]{64}", other) or other == scope:
                    raise ValueError()
                local = next(p["terms"] for p in book["peers"] if p["scope"] == other)
                if (
                    not local
                    or not actions.compatible_terms(remote, local)
                    and not (report["source"] == "Tekla" and not remote)
                ):
                    raise ValueError()
            actions.set_book(bpy.context.scene, scope, remote, local, report)
        except (KeyError, TypeError, ValueError, StopIteration) as exc:
            raise LinkError("MEMBER_COMBO") from exc
    else:
        raise LinkError("MEMBER_SELECTION")
    return review(msg)


HANDLERS.update(memberAssign=assign, memberFactors=factors)


def results(msg):
    from .member_results import exchange

    return exchange(msg)


HANDLERS["memberResults"] = results
