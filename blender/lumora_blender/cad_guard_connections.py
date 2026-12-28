"""Physical branches, outlet pipework and paired IFC ports for water reports."""
from collections import defaultdict
import json
from uuid import uuid4

import bpy
from mathutils import Vector

from . import bim, cad_clearance, cad_fabrication, cad_ports, cad_protection, revit_link
from .link import LinkError

PORTS = "_lumora_guard_ports"
UP = Vector((0, 0, 1))


def parts(collection, label, category, geom, point, scale, created, part):
    if not geom:
        raise LinkError("WATER_SITE")
    vertices, faces = geom
    mesh = bpy.data.meshes.new(label)
    obj = bpy.data.objects.new(label, mesh)
    created.append(obj)
    mesh.from_pydata([(v-point)/scale for v in vertices], [], faces)
    mesh.update()
    collection.objects.link(obj)
    obj.location = point/scale
    obj["ifc_class"] = category
    obj["LM.Guard.Part"] = part
    return obj


def verify(main, member, bore, scale):
    # Never attach to a moved host just because its Revit id still matches.
    if (main.type != "MESH" or not main.data.vertices or main.library or
            bim.metadata(main)[0] != "IfcPipeSegment"):
        raise LinkError("WATER_HOST")
    a,b = map(Vector, member["points"])
    direction = (b-a).normalized()
    end = (b-a).length
    points = [(main.matrix_world @ p.co)*scale-a for p in main.data.vertices]
    along = [p.dot(direction) for p in points]
    if abs(min(along))>.002 or abs(max(along)-end)>.002:
        raise LinkError("WATER_HOST")
    radius = max((p-direction*t).length for p,t in zip(points,along))
    if radius < bore*.45 or radius > bore*1.5+.005:
        raise LinkError("WATER_HOST")
    for t in (0.,end):
        ring = [p-direction*t for p,d in zip(points,along) if abs(t-d)<.002]
        if len(ring)<6:
            raise LinkError("WATER_HOST")
        for axis in range(3):
            if abs(min(v[axis] for v in ring)+max(v[axis] for v in ring))>.006:
                raise LinkError("WATER_HOST")
    return radius


def connect(ctx, data, plans, network, created, snapshots, allow_reference):
    scale = ctx.scene.unit_settings.scale_length or 1
    cache = {}
    joints = []
    for i,(identity,member,params) in enumerate(plans):
        item = params["performance"]
        pipe = data["pipes"][item["pipe"]]
        bore = pipe["bore"]*.001
        a,b = map(Vector,member["points"])
        start = len(created)
        if identity not in cache:
            candidates = [o for o in ctx.scene.objects if o.get(revit_link.IDENTITY)==identity]
            if len(candidates)>1:
                raise LinkError("WATER_HOST")
            if not candidates:
                if not allow_reference or len(pipe["lengths"])!=1:
                    raise LinkError("WATER_MISSING")
                # Explicit, editable reference. Do not impersonate the RVT element.
                geom = cad_clearance.sweep([a,b],bore,None)
                main = parts(ctx.scene.collection,"Referencia · "+identity[:30],"IfcPipeSegment",
                             geom,a,scale,created,"MAIN")
                main["LM.Guard.Reference"] = identity
                ctx.view_layer.update()
            else:
                main = candidates[0]
            cache[identity] = main
        main = cache[identity]
        radius = verify(main, member, bore, scale)
        collection = main.users_collection[0]
        base = cad_protection.site(member, params["station"])
        if any((Vector(v)-base).length < .002 for _,v in cad_ports.world_ports(main,main.matrix_world,scale)):
            raise LinkError("WATER_SITE")
        width = params["dn"]*.001
        neck = max(.06,radius+width)
        if neck >= params["lift"]-.01:
            raise LinkError("WATER_SITE")
        top = base+UP*neck
        terminal = min((base-a).length,(base-b).length)<.001
        fitting = parts(collection, "Toma DN "+str(params["dn"]), "IfcPipeFitting",
                        cad_fabrication._body(base,top,width,None,"SOCKET"),base,scale,created,
                        "END_TAP" if terminal else "TAKEOFF")
        cad_protection.geometry(ctx,main,member,params,"water-"+network,created,identity)
        branch,body = created[-2:]
        for vertex in branch.data.vertices:
            if vertex.co.z<1e-6:
                vertex.co.z = neck/scale
        branch.data.update()
        inlet = base+UP*params["lift"]
        joints.extend([(main,fitting,base),(fitting,branch,top),(branch,body,inlet)])
        if params["kind"]=="RELIEF":
            out = inlet+UP*cad_protection._profile(params)[-1][0]
            proposal = params["outlet"]
            pts = list(map(Vector,proposal["points"]))
            if (pts[0]-out).length>.001:
                raise LinkError("WATER_SITE")
            outer = proposal["outerMm"]*.001
            prev = body
            cursor = out
            if proposal["dn"]!=params["dn"]:
                cursor = out+UP*.2
                prev = parts(collection,"Ampliación de descarga","IfcPipeFitting",
                             cad_fabrication._body(out,cursor,width,outer,"REDUCER"),
                             out,scale,created,"OUTLET_TRANSITION")
                joints.append((body,prev,out))
            paths = []
            for a0,p,q in zip(pts,pts[1:],pts[2:]):
                arc = cad_fabrication.arc(a0,p,q,proposal["dn"]*.0015)[0]
                paths.extend(([cursor,arc[0]],arc))
                cursor = arc[-1]
            paths.append([cursor,pts[-1]])
            body["LM.Guard.Discharge"] = json.dumps(proposal)
            body["LM.Guard.Criteria"] = json.dumps(params["outletCriteria"])
            for j,path in enumerate(paths):
                elbow = j%2
                obj = parts(collection, ("Codo 90°" if elbow else "Descarga de alivio")+" DN "+str(proposal["dn"]),
                            "IfcPipeFitting" if elbow else "IfcPipeSegment",
                            cad_clearance.sweep(path,outer,None),path[0],scale,created,
                            "OUTLET_ELBOW" if elbow else "DISCHARGE")
                obj["LM.Guard.DNmm"] = proposal["dn"]
                obj["LM.Guard.BoreMm"] = proposal["boreMm"]
                obj["LM.Guard.BackBar"] = proposal["backBar"]
                if (proposal.get("feedback") or {}).get("convergence"):
                    obj["LM.Guard.Convergence"] = json.dumps(proposal["feedback"]["convergence"])
                    obj["LM.Guard.Propagation"] = json.dumps(data["surge"].get("propagation"))
                if (proposal.get("feedback") or {}).get("response"):
                    obj["LM.Guard.Response"] = json.dumps(proposal["feedback"]["response"])
                joints.append((prev,obj,path[0]))
                prev = obj
            prev["LM.Guard.Outlet"] = "ATMOSPHERE"
        for obj in created[start:]:
            obj["LM.Guard.Index"] = i
            obj["LM.Guard.Host"] = identity
            obj["LM.Guard.Station"] = item["station"]
            if "LM.Guard.DNmm" not in obj:
                obj["LM.Guard.DNmm"] = pipe["bore"] if obj==main else params["dn"]
            obj["ifc_storey"] = bim.metadata(main)[1]
            if item.get("product") is not None and obj==body:
                product = data["surge"]["catalog"][item["product"]]
                if product.get("travel"):
                    obj["LM.Guard.Travel"] = json.dumps(product["travel"])
                if product.get("curve"):
                    obj["LM.Guard.Curve"] = json.dumps(product["curve"])
                for key in ("maker","sku","source","priceCents","installCents","pn"):
                    obj["LM.Guard."+key] = product[key]
    ctx.view_layer.update()
    # Keep these ports separate from the transient CAD editor's auto-detected ports.
    for left,right,point in joints:
        key = "g:" + uuid4().hex[:30]
        for obj in (left,right):
            snapshots.setdefault(obj,obj.get(PORTS))
            saved = json.loads(obj.get(PORTS,"[]"))
            local = obj.matrix_world.inverted() @ (point/scale)
            saved.append([key,list(local)])
            obj[PORTS] = json.dumps(saved)
    return len(joints)


def intact(scene, objects):
    scale = scene.unit_settings.scale_length or 1
    keys = {k for o in objects for k,_ in json.loads(o.get(PORTS,"[]"))}
    ends = defaultdict(list)
    for obj in scene.objects:
        if obj.get(PORTS):
            for key,point in cad_ports.world_ports(obj,obj.matrix_world,scale):
                if key in keys:
                    ends[key].append(Vector(point))
    return (len(keys)==objects[0].get("LM.Guard.Joints") and
            all(len(ends[k])==2 and (ends[k][0]-ends[k][1]).length<.002 for k in keys))
