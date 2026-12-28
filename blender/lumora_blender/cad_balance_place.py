"""Install a checked v3–v5 Revit surge set in the active scene, in internal metres."""
import hashlib
import json
import math
import re

import bpy
from . import cad_balance, cad_protection, cad_guard_connections, cad_outlet, cad_relief
from mathutils import Vector
from .link import LinkError
from .cad_hydraulics import _number


def position(axis, pipe, fraction):
    pts = axis["points"]
    if not isinstance(axis["host"],str) or not 0 < len(axis["host"]) <= 256:
        raise ValueError("host")
    if not isinstance(pts,list) or len(pts)!=len(pipe["lengths"])+1:
        raise ValueError("geometry")
    for p in pts:
        if not isinstance(p,list) or len(p)!=3:
            raise ValueError("point")
        for x in p:
            _number(x,-100000,100000)
    at = sum(pipe["lengths"])*fraction
    target = None
    for j, length in enumerate(pipe["lengths"]):
        a,b = pts[j:j+2]
        chord = math.dist(a,b)
        if (abs(b[2]-a[2]-pipe["rises"][j])>1e-5 or chord>length+1e-5
                or (not j%2 and abs(chord-length)>1e-5)):
            raise ValueError("geometry")
        if target is None and at<=length+1e-8:
            if j%2 or abs(b[2]-a[2])>=.999*length:
                raise LinkError("WATER_SITE")
            target = dict(points=[a,b]), min(1.,max(0.,at/length))
        at -= length
    if target is None:
        raise ValueError("geometry")
    return target


def cursor(_message):
    scene = bpy.context.scene
    return dict(target=list(scene.cursor.location*(scene.unit_settings.scale_length or 1)))


def obstacles(ctx, axes, network, envelopes, selected):
    scale = ctx.scene.unit_settings.scale_length or 1
    ctx.view_layer.update()
    graph = ctx.evaluated_depsgraph_get()

    def bounds(obj, matrix):
        corners = [matrix @ Vector(c)*scale for c in obj.bound_box]
        return obj.name[:80], ([min(v) for v in zip(*corners)], [max(v) for v in zip(*corners)])

    physical = {"MESH","CURVE","SURFACE","META","FONT","VOLUME","POINTCLOUD"}
    for obj in ctx.scene.objects:
        if obj.type in physical:
            current = obj.evaluated_get(graph)
            yield bounds(current,current.matrix_world)
    for instance in graph.object_instances:
        if instance.is_instance and instance.object.type in physical:
            yield bounds(instance.object,instance.matrix_world)
    # Include missing reference pipes and other proposed equipment.
    for index,axis in axes.items():
        r = network["pipes"][index]["bore"]*.0005
        for p,q in zip(axis["points"],axis["points"][1:]):
            yield axis["host"],cad_outlet.box(p,q,r)
    for i,(p,z,r) in enumerate(envelopes):
        if i!=selected:
            yield "Guard "+str(i+1), ([p.x-r,p.y-r,p.z],[p.x+r,p.y+r,z])


def preview(message):
    return place(message,preview_only=True)


def place(message,preview_only=False):
    # This is a separate, explicit write operation. Never use the dimensions
    # supplied by a report without re-solving the hydraulic input locally.
    batch = message.get("batch")
    if not isinstance(batch,dict) or (not preview_only and batch.get("confirm") is not True):
        raise LinkError("WATER_CONFIRM")
    try:
        report = cad_balance.check(message)
        surge = report["surge"]
        design = surge["protection"]
        if design["status"]!="SIZED":
            raise LinkError("WATER_UNRESOLVED")
        items = design.get("devices") or [design]
        layout = batch["layout"]
        key = layout["networkId"]
        if not re.fullmatch("[A-F0-9]{64}",key) or not 0 < len(layout["axes"]) <= 2:
            raise ValueError("key")
        rev = _number(layout["revision"],0,2147483647)
        if not isinstance(layout["axes"],list) or not isinstance(layout["revision"],int) or isinstance(layout["revision"],bool):
            raise ValueError("layout")
        if any(type(a["pipe"]) is not int for a in layout["axes"]):
            raise ValueError("axis")
        axes = {a["pipe"]:a for a in layout["axes"]}
        if set(axes)!={v["pipe"] for v in items} or len(axes)!=len(layout["axes"]):
            raise ValueError("hosts")
        if len({a["host"] for a in axes.values()})!=len(axes):
            raise ValueError("duplicate host")
        relief = next((i for i,v in enumerate(items) if v["kind"]=="RELIEF"),None)
        check = batch.get("outletCheck") if relief is not None else None
        stamp = hashlib.sha256(json.dumps([layout,batch["network"],check] if check else [layout,batch["network"]],sort_keys=True,
                                          allow_nan=False).encode()).hexdigest()
        plans = []
        envelopes = []
        for item in items:
            axis = axes[item["pipe"]]
            member,t = position(axis,batch["network"]["pipes"][item["pipe"]],item["station"])
            cd = (batch["network"]["surge"]["catalog"][item["product"]]["cd"]
                  if item.get("product") is not None else .65)
            params = dict(kind=item["kind"],dn=item["dn"],lift=.4,station=t,cd=cd,performance=item)
            if item["kind"]=="TANK":
                params.update(liters=item["liters"],precharge=item["setting"],exponent=1.2)
            elif item["kind"]=="RELIEF":
                params.update(setting=item["setting"],full=item["setting"]*1.1)
            else:
                params.update(outDn=item["dn"]*.5)
            base = cad_protection.site(member,t)
            profile = cad_protection._profile(params)
            top = base.z + params["lift"] + profile[-1][0]
            radius = max(r for _,r in profile)
            for p,z,r in envelopes:
                if base.z < z and p.z < top and math.hypot(p.x-base.x,p.y-base.y) < radius+r:
                    raise LinkError("WATER_SITE")
            envelopes.append((base,top,radius))
            plans.append((axis["host"],member,params))
    except (KeyError,ValueError,TypeError,IndexError,ArithmeticError,AttributeError) as exc:
        raise LinkError("WATER_INVALID") from exc
    ctx = bpy.context
    existing = [o for o in ctx.scene.objects if o.get("LM.Guard.Network")==key]
    if existing and not preview_only:
        if (all(o.get("LM.Guard.Design")==stamp for o in existing)
                and len(existing)==existing[0].get("LM.Guard.Parts")
                and cad_guard_connections.intact(ctx.scene,existing)):
            return dict(count=len(plans),created=False,connections=existing[0]["LM.Guard.Joints"])
        raise LinkError("WATER_EXISTS")
    if relief is not None:
        base,z,_ = envelopes[relief]
        item = items[relief]
        basis = (design.get("feedback") or {}).get("designLps",0)
        result = cad_outlet.solve(layout.get("outlet"),[base.x,base.y,z],
                                  dict(item,peakLps=max(basis,item["peakLps"])),
                                  obstacles(ctx,axes,batch["network"],envelopes,relief))
        product = items[relief].get("product")
        if product is not None and result.get("flowLps",0)>batch["network"]["surge"]["catalog"][product]["maxLps"]:
            result["status"] = "RATING"
        if result["status"] in ("SIZED","UNCONFIRMED"):
            # Recheck the selected set using the actual Blender detour. Never
            # place a different SKU or a newly failing combination silently.
            graph = batch["network"]
            line = cad_relief.from_plan(result,layout["outlet"])
            lines = {cad_relief.key(items):line}
            from .cad_relief_wave import dynamic
            fmt = ("lumora-water/9" if graph["surge"].get("maxRefinements") is not None else
                   "lumora-water/8" if graph["surge"].get("convergencePct") is not None else
                   "lumora-water/7" if dynamic(graph["surge"]) else "lumora-water/6")
            local = cad_balance.check(dict(batch=dict(format=fmt,network=dict(
                graph,surge=dict(graph["surge"],lines=lines)))))["surge"]["protection"]
            feedback = local.get("feedback")
            if local["status"]!="SIZED" or not feedback:
                result["status"] = local["warning"] if local.get("warning") in ("CURVE","WAVE","GRID") else "TRANSIENT"
            else:
                selected = local.get("devices") or [local]
                if cad_relief.key(selected)!=cad_relief.key(items):
                    result["status"] = "TRANSIENT"
                else:
                    result["feedback"] = dict(**feedback,high=local["high"],low=local["low"],
                                               peakLps=local["peakLps"],dischargeL=local["dischargeL"])
                    for (_,_,params),evaluated in zip(plans,selected):
                        params["performance"] = evaluated
        proof = hashlib.sha256(json.dumps([layout,batch["network"],result],
                                          sort_keys=True,allow_nan=False).encode()).hexdigest()
        if preview_only:
            return dict(plan=result,outletCheck=proof)
        if result["status"]!="SIZED" or proof!=check:
            raise LinkError("WATER_OUTLET")
        plans[relief][2]["outlet"] = result
        plans[relief][2]["outletCriteria"] = layout["outlet"]
    elif preview_only:
        return dict(plan=dict(status="NONE"))
    created = []
    snapshots = {}
    try:
        joints = cad_guard_connections.connect(ctx,batch["network"],plans,key,created,snapshots,
                                              batch.get("createMain") is True)
        for obj in created:
            obj["LM.Guard.Network"] = key
            obj["LM.Guard.Design"] = stamp
            obj["LM.Guard.Revision"] = rev
            obj["LM.Guard.Parts"] = len(created)
            obj["LM.Guard.Joints"] = joints
        if not cad_guard_connections.intact(ctx.scene,created):
            raise LinkError("WATER_SITE")
        return dict(count=len(plans),created=True,connections=joints)
    except Exception:
        for obj,prior in snapshots.items():
            if prior is not None:
                obj[cad_guard_connections.PORTS] = prior
            elif cad_guard_connections.PORTS in obj:
                del obj[cad_guard_connections.PORTS]
        for obj in reversed(created):
            mesh = obj.data
            materials = list(mesh.materials)
            bpy.data.objects.remove(obj,do_unlink=True)
            if not mesh.users:
                bpy.data.meshes.remove(mesh)
            for material in materials:
                if material and not material.users:
                    bpy.data.materials.remove(material)
        raise
