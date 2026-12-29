"""Road review in the metric Blender frame. Never edit source meshes or sum old revisions."""

import csv
import json
from collections import Counter
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from . import bim, road_geometry as road, road_materials, site_civil, site_review as site
from .scene import _bonsai_file
from .site_geometry import require

FOUNDATIONS = {"IfcFooting", "IfcPile", "IfcCaissonFoundation", "IfcDeepFoundation", "IfcShallowFoundation"}
SERVICES = {
    "IfcPipeSegment",
    "IfcPipeFitting",
    "IfcDistributionChamberElement",
    "IfcFlowSegment",
    "IfcDuctSegment",
    "IfcCableCarrierSegment",
    "IfcDuctFitting",
    "IfcValve",
    "IfcFlowFitting",
    "IfcCableSegment",
}
NETWORK = {"pipe", "pressure", "structure", "accessory", "fitting"}


class Body:
    def __init__(self, key, name, kind, points, faces, cap=False, obj=None):
        self.key, self.name, self.kind, self.obj = key, name, kind, obj
        self.tree = None
        if not faces:
            return
        faces = list(faces)
        # The reader represents a round straight pipe by 16 side quads.
        if cap and len(points) == 32 and len(faces) == 16 and all(len(f) == 4 for f in faces):
            faces.extend([tuple(reversed(range(16))), tuple(range(16, 32))])
        vertices = {i for f in faces for i in f}
        self.points = [points[i] for i in vertices]
        self.box = road.bounds(self.points)
        self.z = min(p[2] for p in self.points), max(p[2] for p in self.points)
        edges = Counter(tuple(sorted((i, j))) for f in faces for i, j in zip(f, f[1:] + f[:1]))
        self.closed = all(count == 2 for count in edges.values())
        self.tree = BVHTree.FromPolygons(points, faces, epsilon=0.000001)

    def contains(self, p):
        if not self.closed or not (
            self.z[0] <= p[2] <= self.z[1]
            and self.box[0] <= p[0] <= self.box[2]
            and self.box[1] <= p[1] <= self.box[3]
        ):
            return False
        # An oblique parity ray also detects pipes wholly inside a foundation.
        origin = Vector(p)
        direction = Vector((0.337, 0.113, 1)).normalized()
        hit_count = 0
        for _ in range(256):
            hit, _, _, distance = self.tree.ray_cast(origin, direction)
            if hit is None:
                return hit_count % 2 == 1
            if hit_count == 0 and distance < 1e-6:
                return True
            hit_count += 1
            origin = hit + direction * max(1e-5, hit.length * 3e-7)
        return None

    def meets(self, other):
        if self.z[0] > other.z[1] or other.z[0] > self.z[1] or not road.overlap(self.box, other.box):
            return False
        if self.tree.overlap(other.tree):
            return True
        for shell, probe in ((self, other), (other, self)):
            if shell.closed:
                for point in probe.points:
                    inside = shell.contains(point)
                    if inside is not False:
                        return inside
        return False


def _bodies(ctx, exclude=None):
    tool, _ = _bonsai_file()
    scale = ctx.scene.unit_settings.scale_length
    graph = ctx.evaluated_depsgraph_get()
    for obj in ctx.scene.objects:
        if obj.type != "MESH":
            continue
        if exclude and obj.get(site.SOURCE) == exclude and obj.get(site.PART, "").startswith("NETWORK/"):
            continue
        entity = bim.linked_entity(obj, tool)
        category = bim.metadata(obj, entity, fallback=False)[0]
        raft = (
            category == "IfcSlab"
            and str(obj.get("PredefinedType") or getattr(entity, "PredefinedType", "")).upper() == "BASESLAB"
        )
        if category in FOUNDATIONS or raft:
            kind = "foundation"
        elif category in SERVICES or obj.get(site.PART, "").startswith("NETWORK/"):
            kind = "network"
        else:
            continue
        evaluated = obj.evaluated_get(graph)
        matrix = evaluated.matrix_world
        points = [tuple(v * scale for v in matrix @ p.co) for p in evaluated.data.vertices]
        faces = [tuple(p.vertices) for p in evaluated.data.polygons]
        key = str(obj.get(site.PART) or obj.get("GlobalId") or obj.get("globalid") or obj.name)
        yield Body(key, obj.name, kind, points, faces, key.startswith("NETWORK/"), obj)


def conflicts(body, others):
    networks, foundations, alerts, unknown = [], [], [], []
    names = set()

    def flag(a, b):
        if not a.tree or not b.tree:
            return
        crossing = a.meets(b)
        if crossing is None:
            unknown.append(f"{a.name} / {b.name}")
        if not crossing:
            return
        alerts.append(dict(a=a.name, b=b.name, idA=a.key, idB=b.key, kind=b.kind))
        for item in (a, b):
            if item.obj:
                names.add(item.obj.name)

    if not body.tree:
        unknown.append(body.name)
    for item in others:
        if not item.tree:
            unknown.append(item.name)
            continue
        flag(body, item)
        (foundations if item.kind == "foundation" else networks).append(item)
    if foundations:
        index = road.Index([(f.box, f) for f in foundations])
        for net in networks:
            for base in index.query(net.box):
                flag(net, base)
    return dict(hits=alerts, unchecked=unknown, networks=len(networks), foundations=len(foundations)), names


def rules_key(namespace, key):
    return "_lm_road_" + site._digest([namespace, key])[:32]


def rules(scene, namespace, key):
    return json.loads(scene.get(rules_key(namespace, key), "{}"))


def impact_context(ctx, namespace, frame, plan, parts=None, bodies=None):
    if not plan.get("nevi", {}).get("roll", {}).get("alignment", {}).get("project"):
        return None
    sources=[]
    if parts is not None:
        for key,part in parts.items():
            if part.civil and part.civil["kind"] in NETWORK:
                sources.append((key,part.points,part.civil["diameter"]))
    else:
        for obj in ctx.scene.objects:
            key=obj.get(site.PART,"")
            if obj.get(site.SOURCE)==namespace and key.startswith("NETWORK/"):
                if not _intact(ctx.scene,obj):
                    raise ValueError("Hay una red modificada. Revisa el vínculo antes de recalcular.")
                info=json.loads(obj.data["Lumora.Civil"])
                if not info.get("route"):
                    raise ValueError("Actualiza las redes desde Civil 3D para recuperar los ejes.")
                sources.append((key,info["route"],info["diameter"]))
    lines=[]
    for key,points,d in sorted(sources):
        for a,b in zip(points,points[1:] or points):
            lines.append(dict(id=key,a=list(a),b=list(b),radius=d/2,civil=True))
    for body in bodies if bodies is not None else _bodies(ctx,namespace):
        if body.obj is None or body.kind!="network" or not body.tree:
            continue
        # Conservative capsule of the evaluated local BIM mesh.
        lo=[min(p[k] for p in body.points) for k in range(3)]
        hi=[max(p[k] for p in body.points) for k in range(3)]
        axis=max(range(3),key=lambda k:hi[k]-lo[k])
        a=[(x+y)/2 for x,y in zip(lo,hi)]
        b=a.copy()
        a[axis],b[axis]=lo[axis],hi[axis]
        radius=sum((hi[k]-lo[k])**2 for k in range(3) if k!=axis)**.5/2
        lines.append(dict(id="BIM/"+body.obj.name,a=a,b=b,radius=radius,civil=False))
    if len(lines)>5000:
        raise ValueError("Divide el estudio en zonas con hasta 5000 segmentos de red.")
    return frame, sorted(lines,key=lambda item:item["id"])


def preview(namespace, parts, frame, request, identity):
    require(isinstance(request, dict))
    corridor = parts[request["key"]]
    require(corridor.civil and corridor.civil.get("sections"), "SITE_CIVIL")
    sections = corridor.civil["sections"]
    terrain = request.get("terrain")
    tin = None
    if terrain:
        ground = parts[terrain]
        require(ground.terrain, "SITE_TIN_INVALID")
        points = ground.points
        spec = request.get("mass")
        for key in ("grade", "nevi", "roll", "alignment", "project", "works", "hydro"):
            spec = spec.get(key) if isinstance(spec, dict) else None
        if isinstance(spec, dict):
            # Use the same relative float32 vertices and translation as site_review.apply.
            # D8 must see identical flats when the proposal is replayed on the accepted mesh.
            scale = bpy.context.scene.unit_settings.scale_length
            base = points[0]
            offset = Vector(tuple(v / scale for v in base))
            points = [
                tuple(v * scale for v in offset + Vector(tuple((a-b) / scale for a,b in zip(p,base))))
                for p in points
            ]
        tin = road.terrain(points, ground.faces)
    index = request.get("index", 0)
    require(type(index) is int and 0 <= index < len(sections))
    result = road.quantities(sections, tin)
    road_materials.breakdown(sections, result, rules(bpy.context.scene, namespace, corridor.key))
    result["layerAreas"] = list(sections[index].get("layers", {}).values())

    def body(part, kind):
        points, _, faces = site_civil.geometry(part)
        return Body(part.key, part.name, kind, points, faces, kind == "network")

    others = [
        body(part, "network") for part in parts.values() if part.civil and part.civil["kind"] in NETWORK
    ]
    others.extend(_bodies(bpy.context, namespace))
    clashes, _ = conflicts(body(corridor, "corridor"), others)
    # Bound the response on long alignments; the full take-off is available via CSV.
    clashes["total"] = len(clashes["hits"])
    clashes["hits"] = clashes["hits"][:100]
    rows = result.pop("intervals")
    result["stations"] = [dict(region=r["region"],start=r["start"],end=r["end"],
                               valid="cut" in r and "fill" in r) for r in rows]
    if request.get("mass") is not None:
        from .mass_haul import packet
        try:
            drawing,revision,signature = identity
            config=request["mass"]
            if isinstance(config,dict) and "grade" in config:
                from .road_grade import optimise
                obstacles = None
                if isinstance(config["grade"],dict) and isinstance(config["grade"].get("nevi"),dict) and "sight" in config["grade"]["nevi"]:
                    from .road_visibility import Obstacles
                    obstacles = Obstacles(bpy.context)
                context=impact_context(bpy.context,namespace,frame,config["grade"],parts,others)
                plan=optimise(sections,tin,config,frame["origin"][2],rows,obstacles=obstacles,context=context)
                sight = plan["grade"].get("nevi",{}).get("sight")
                if sight:
                    sight["origin"]=frame["origin"]
                    sight["axis"]=frame["x"]
                result["mass"]=dict(plan,schema="Lumora.Mass.1",drawing=drawing,
                                    corridor=corridor.key,revision=revision,hash=signature,terrain=terrain)
            else:
                result["mass"] = packet(rows,config,drawing,corridor.key,revision,signature,terrain)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            result["massWarning"] = str(exc) if isinstance(exc, ValueError) else "Revisa los parámetros de transporte."
    result.update(spans=len(rows), interval=next((r for r in rows if r["index"] == index), None))
    return dict(
        result,
        key=corridor.key,
        terrain=terrain,
        index=index,
        count=len(sections),
        section=road.view(sections[index], tin, frame["origin"][2]),
        clashes=clashes,
    )


def _intact(scene, obj):
    ledger = json.loads(scene["_lm_terrain_" + obj[site.SOURCE][:32]])
    expected = ledger["parts"][obj[site.PART]]["stamp"]
    return bool(
        expected and ledger["scale"] == scene.unit_settings.scale_length and site._stamp(obj) == expected
    )


def analyse(ctx):
    if ctx.mode != "OBJECT":
        raise ValueError("Vuelve al modo Objeto.")
    ctx.view_layer.update()
    obj = ctx.active_object
    if not obj or obj.type != "MESH" or not obj.get(site.PART, "").startswith("CORRIDOR/"):
        raise ValueError("Activa el corredor de Civil 3D.")
    meta = json.loads(obj.data["Lumora.Civil"])
    src = meta.get("sections")
    if not src:
        raise ValueError("Exporta las secciones Top y Datum desde Civil 3D.")
    tin = ctx.scene.lumora_control.road_tin
    scale = ctx.scene.unit_settings.scale_length
    ground = None
    if tin:
        if not tin.get(site.PART, "").startswith("TIN/") or not _intact(ctx.scene, tin):
            raise ValueError("El terreno cambió o no es un TIN vinculado. Revisa la superficie.")
        a, b = [json.loads(o.data["Lumora.Marco"])["epsg"] for o in (obj, tin)]
        if a and b and a != b:
            raise ValueError("El terreno y el corredor tienen EPSG distintos.")
        ground = road.terrain(
            [tuple(v * scale for v in tin.matrix_world @ p.co) for p in tin.data.vertices],
            [tuple(f.vertices) for f in tin.data.polygons],
        )
    valid = _intact(ctx.scene, obj)
    result = (
        road.quantities(src, ground)
        if valid
        else dict(solid=0, covered=0, intervals=[], volume=None, cut=None, fill=None)
    )
    if valid:
        road_materials.breakdown(src, result, rules(ctx.scene, obj[site.SOURCE], obj[site.PART]))
    evaluated = obj.evaluated_get(ctx.evaluated_depsgraph_get())
    body = Body(
        obj[site.PART],
        obj.name,
        "corridor",
        [tuple(v * scale for v in evaluated.matrix_world @ p.co) for p in evaluated.data.vertices],
        [tuple(f.vertices) for f in evaluated.data.polygons],
        obj=obj,
    )
    clashes, names = conflicts(body, _bodies(ctx))
    return dict(result, valid=valid, clashes=clashes), names


def write_csv(path, ctx, result):
    obj = ctx.active_object
    tin = ctx.scene.lumora_control.road_tin

    def identity(o):
        return (
            [o.get("Lumora.DWG", ""), o[site.PART], o.data["Lumora.Revision"], o.data["Lumora.Huella"]]
            if o
            else [""] * 4
        )

    source = identity(obj) + identity(tin)

    def cell(value):
        if isinstance(value, float):
            return round(value, 6)
        if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    with Path(path).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(
            [
                "DWG",
                "Corredor",
                "Revisión",
                "Huella",
                "DWG TIN",
                "Terreno",
                "Rev. TIN",
                "Huella TIN",
                "Estado",
                "Región",
                "PK inicial m",
                "PK final m",
                "Huella m²",
                "Sólido m³",
                "Corte m³",
                "Relleno m³",
                "ID A",
                "Objeto A",
                "ID B",
                "Objeto B",
                "Material",
                "Tipo",
                "Esponjamiento %",
                "Compactado / banco",
                "Transporte km",
                "Banco m³",
                "Suelto m³",
                "Compactado m³",
                "Transporte m³·km",
                "Factores",
            ]
        )

        def line(data):
            writer.writerow([cell(v) for v in source + data + [""] * (22 - len(data))])

        if not result["valid"]:
            line(["Edición local · cantidades pendientes"])
        for row in result["intervals"]:
            state = {
                "coverage": "Cobertura incompleta o ambigua",
                "terrain": "Sin terreno",
                "overlap": "Solape",
                "section": "Sección incompleta",
            }.get(row.get("warning"), "Medido")
            line([state] + [row.get(k) for k in ("region", "start", "end", "area", "volume", "cut", "fill")])
        settings = rules(ctx.scene, obj[site.SOURCE], obj[site.PART])
        if settings or any(s.get("layers") for s in json.loads(obj.data["Lumora.Civil"])["sections"]):
            for row in result["intervals"]:
                location = [row[k] for k in ("region", "start", "end")]
                if row.get("layerWarning"):
                    line(["Capas pendientes · " + row["layerWarning"]] + location)
                for m in row["materials"]:
                    line(
                        ["Detalle"]
                        + location
                        + [""] * 8
                        + [m["code"], m["key"]]
                        + [m[k] for k in ("swell", "ratio", "km", "bank", "loose", "compacted", "haul")]
                        + ["Configurados" if m["key"] in settings else "Neutros · revisar"]
                    )
        for hit in result["clashes"]["hits"]:
            line(["Interferencia"] + [""] * 7 + [hit[k] for k in ("idA", "a", "idB", "b")])
        for name in result["clashes"]["unchecked"]:
            line(["Sin envolvente"] + [""] * 8 + [name])
