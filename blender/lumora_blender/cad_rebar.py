"""Re-fit only complete, reproducible Lumora reinforcement to an accepted DWG revision."""

import json

import bpy
from mathutils import Matrix, Vector
import numpy as np

from . import cad_plan, frame_panel, guided_rebar, rebar_panel as bars, structural_panel


def _future(obj, item, origin, scale):
    location, vertices, faces = cad_plan._geometry(item, origin, scale)
    mesh = bpy.data.meshes.new("Lumora · Revisión de sección")
    candidate = None
    try:
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        candidate = bpy.data.objects.new(mesh.name, mesh)
        candidate.matrix_world = Matrix.Translation(location)
        structural_panel.prism_dimensions(candidate, scale)
        xyz = (np.array([tuple(v.co) for v in mesh.vertices]) + tuple(candidate.matrix_world.translation)) * scale
        return bars.projected(obj.name, item["category"], xyz, frame_panel.grid_basis(candidate))
    finally:
        if candidate is not None:
            bpy.data.objects.remove(candidate, do_unlink=True)
        bpy.data.meshes.remove(mesh)


def _validate(obj, part, basis, children):
    model = {"parts": [part], "basis": basis}
    bars.collect(bpy.context.scene, model, only=children)[obj.name]


def _editable(child):
    data = child.data
    return (child.type == "CURVE" and not child.library and not child.override_library
            and len(child.users_scene) == 1 and not child.constraints and not child.animation_data
            and data.users == 1 and not data.animation_data and not data.library and not data.shape_keys
            and data.dimensions == "3D" and data.bevel_mode == "ROUND" and not data.taper_object
            and child.get("Cantidad") == len(data.splines)
            and all(not s.material_index and all(not p.tilt and p.co.w == 1 for p in s.points)
                    for s in data.splines))


def _layout(part, basis, spec):
    guided_rebar.check_first(part, spec)
    cage = bars.steel.layout(part, spec)
    if bars.count(cage) > 30000:
        raise ValueError("El armado supera las 30 000 barras.")
    return cage, bars.bundles(cage, basis)


def inspect(obj, item, origin, scale, children):
    """Return a user-facing advisory and a signature for revalidation before commit."""
    try:
        if bars.KEY not in obj or not children or not all(map(_editable, children)):
            raise ValueError("Hay grupos editados, compartidos o incompletos.")
        part, basis = bars.recognize(obj, bpy.context, guided=True)
        if part["kind"] != item["category"] or item.get("cuts"):
            raise ValueError("Revisa la clase o los vanos del anfitrión.")
        spec = json.loads(obj[bars.KEY])
        if spec.get("fem"):
            raise ValueError("Actualiza el armado en Elementos finitos.")
        _validate(obj, part, basis, children)
        future, axes = _future(obj, item, origin, scale)
        _, groups = _layout(future, axes, spec)
        if set(groups) != {(c[bars.TAG], c["Diametro_mm"]) for c in children}:
            raise ValueError("Cambiarían los grupos o diámetros de las barras.")
        before = sum(c["Cantidad"] for c in children)
        after = sum(map(len, groups.values()))
        stamp = [spec, sorted((c.name, c.data.name, c[bars.TAG], c["Diametro_mm"]) for c in children)]
        return dict(before=before, after=after), stamp
    except (KeyError, ValueError, TypeError, RuntimeError, AttributeError, ArithmeticError, IndexError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else "No se pudo reproducir el armado existente."
        return dict(reason=reason[:200]), None


def refit(obj, scale, backups):
    part, basis = bars.recognize(obj, bpy.context, guided=True)
    cage, groups = _layout(part, basis, json.loads(obj[bars.KEY]))
    children = bars.children(obj)
    for child in children:
        role = child[bars.TAG]
        paths = groups.pop((role, child["Diametro_mm"]))
        inverse = child.matrix_world.inverted()
        old = child.data
        curve = old.copy()
        backups.append((child, old, child["Cantidad"], curve))
        curve.splines.clear()
        for path in paths:
            line = curve.splines.new("POLY")
            line.points.add(len(path) - 1)
            for pt, xyz in zip(line.points, path):
                pt.co = (*(inverse @ (Vector(xyz) / scale)), 1)
            line.use_cyclic_u = role == "Estribo" and not cage["lifts"]
        child.data = curve
        child["Cantidad"] = len(paths)
    _validate(obj, part, basis, children)
    return sum(c["Cantidad"] for c in children)


def finish(backups, *, rollback):
    for child, old, count, curve in reversed(backups):
        if rollback:
            child.data = old
            child["Cantidad"] = count
        unused = curve if rollback else old
        if not unused.users:
            name = unused.name
            bpy.data.curves.remove(unused)
            if not rollback:
                curve.name = name
