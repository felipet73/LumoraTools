"""Install a checked v3/v4 Revit surge set in the active scene, in internal metres."""
import hashlib
import json
import math
import re

import bpy
from . import cad_balance, cad_protection, revit_link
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


def place(message):
    # This is a separate, explicit write operation. Never use the dimensions
    # supplied by a report without re-solving the hydraulic input locally.
    batch = message.get("batch")
    if not isinstance(batch,dict) or batch.get("confirm") is not True:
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
        stamp = hashlib.sha256(json.dumps([layout,batch["network"]],sort_keys=True,
                                          allow_nan=False).encode()).hexdigest()
        plans = []
        envelopes = []
        for item in items:
            axis = axes[item["pipe"]]
            member,t = position(axis,batch["network"]["pipes"][item["pipe"]],item["station"])
            params = dict(kind=item["kind"],dn=item["dn"],lift=.4,station=t,cd=.65,performance=item)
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
    if existing:
        if (all(o.get("LM.Guard.Design")==stamp for o in existing)
                and len(existing)==2*len(plans)
                and {(o.get("LM.Guard.Index"),o.get("LM.Guard.Part")) for o in existing}==
                    {(i,part) for i in range(len(plans)) for part in ("BRANCH","BODY")}):
            return dict(count=len(plans),created=False)
        raise LinkError("WATER_EXISTS")
    created = []
    try:
        for i,(identity,member,params) in enumerate(plans):
            hosts = [o for o in ctx.scene.objects if o.get(revit_link.IDENTITY)==identity]
            if len(hosts)>1:
                raise LinkError("WATER_SITE")
            cad_protection.geometry(ctx,hosts[0] if hosts else None,member,params,
                                    "water-"+key,created,identity)
            for obj in created[-2:]:
                obj["LM.Guard.Index"] = i
                obj["LM.Guard.Network"] = key
                obj["LM.Guard.Design"] = stamp
                obj["LM.Guard.Revision"] = rev
                obj["LM.Guard.Station"] = items[i]["station"]
        ctx.view_layer.update()
        return dict(count=len(plans),created=True)
    except Exception:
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
