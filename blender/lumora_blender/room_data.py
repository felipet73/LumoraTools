"""Exchange room schedules, preserving physical containment and unrelated IFC zones."""
import json
import math
import re
from collections import defaultdict

FORMAT = "lumora.rooms/1"
ZONE = "Lumora.Department"
PSET = "Lumora_Habitacion"


def clean(packet):
    rows = packet.get("rooms")
    if packet.get("format") != FORMAT or not isinstance(rows, list) or not 0 < len(rows) <= 10000:
        raise ValueError("Se espera un cuadro de 1 a 10 000 habitaciones de Lumora.")
    known, numbers = set(), set()
    for r in rows:
        if not isinstance(r, dict) or any(not isinstance(r.get(k), str) or len(r[k]) > 160 or
              r[k].strip()!=r[k] or not r[k].isprintable() or (not r[k] and k!="unit")
              for k in ("id", "number", "name", "level", "unit")):
            raise ValueError("Completa número, nombre y nivel de cada habitación.")
        ident = r["id"]
        key = (r["level"].casefold(), r["number"].casefold())
        if (not re.fullmatch(r"[0-3][0-9A-Za-z_$]{21}",ident) or not ident.strip("0") or
            ident in known or key in numbers):
            raise ValueError("Revisa GlobalId y números repetidos en el nivel · "+r["number"])
        known.add(ident)
        numbers.add(key)
        for prop in ("point", "size"):
            values = r.get(prop)
            if values is not None and (not isinstance(values,list) or len(values)!=3 or
               any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>1e7 or
                   (prop=="size" and not 0.01<=x<=1000) for x in values)):
                raise ValueError("Revisa las medidas en metros de "+r["number"])
        if r.get("size") and not r.get("point"):
            raise ValueError("Indica un punto interior para la habitación.")
    return rows


def apartment(space):
    return [a.RelatingGroup for a in space.HasAssignments if a.is_a("IfcRelAssignsToGroup")
            and a.RelatingGroup.is_a("IfcZone") and a.RelatingGroup.ObjectType==ZONE]


def read(space):
    from ifcopenshell.util.element import get_pset
    from ifcopenshell.util.placement import get_local_placement
    from ifcopenshell.util.unit import calculate_unit_scale
    parent=next((r.RelatingObject for r in space.Decomposes if r.is_a("IfcRelAggregates")),None)
    zones=apartment(space)
    if len(zones)>1:
        raise ValueError("La habitación pertenece a varios departamentos Lumora · "+space.GlobalId)
    row=dict(id=space.GlobalId,number=space.Name or "",name=space.LongName or space.Name or "",
             level=parent.Name if parent and parent.is_a("IfcBuildingStorey") else "",
             unit=(zones[0].Name or "") if zones else "")
    stored=get_pset(space,PSET,should_inherit=False) or {}
    if space.ObjectPlacement and stored.get("PuntoInterior"):
        position=get_local_placement(space.ObjectPlacement)[:3,3]*calculate_unit_scale(space.file)
        row["point"]=[round(float(v),6) for v in position]
    return row


def schedule(f):
    return dict(format=FORMAT,rooms=[read(s) for s in f.by_type("IfcSpace")])


def prepare(f,packet):
    spaces={s.GlobalId:s for s in f.by_type("IfcSpace")}
    levels=defaultdict(list)
    numbers=defaultdict(list)
    zones=defaultdict(list)
    for level in f.by_type("IfcBuildingStorey"):
        levels[level.Name].append(level)
    for space in spaces.values():
        for r in space.Decomposes:
            if r.is_a("IfcRelAggregates"):
                numbers[r.RelatingObject.id(),(space.Name or "").casefold()].append(space.GlobalId)
    for zone in f.by_type("IfcZone"):
        if zone.ObjectType==ZONE:
            zones[zone.Name].append(zone)
    changes=[]
    for row in clean(packet):
        space=spaces.get(row["id"])
        matches=levels[row["level"]]
        if len(matches)!=1:
            raise ValueError("Nivel ausente o ambiguo · "+row["level"])
        level=matches[0]
        if any(i!=row["id"] for i in numbers[level.id(),row["number"].casefold()]):
            raise ValueError("Número ocupado en el nivel · "+row["number"])
        if row["unit"] and len(zones[row["unit"]])>1:
            raise ValueError("Departamento duplicado · "+row["unit"])
        if space:
            old=read(space)
            if old["level"]!=row["level"]:
                raise ValueError("Cambia el nivel en Bonsai antes de sincronizar · "+row["number"])
            if all(old[k]==row[k] for k in ("number","name","unit")):
                continue
        else:
            try:
                occupied=f.by_guid(row["id"])
            except RuntimeError:
                occupied=None
            if occupied:
                raise ValueError("El GlobalId pertenece a otra clase · "+row["number"])
        changes.append((space,level,row))
    return changes


def _place(f,space,row):
    import numpy as np
    import ifcopenshell.api.geometry as geo
    if not row.get("point"):
        return
    matrix=np.eye(4)
    matrix[:3,3]=row["point"]
    geo.edit_object_placement(f,product=space,matrix=matrix)
    if not row.get("size"):
        return
    w,d,h=row["size"]
    verts=[(x*w/2,y*d/2,z*h) for z in (0,1) for x,y in ((-1,-1),(1,-1),(1,1),(-1,1))]
    faces=[(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
    body=next((c for c in f.by_type("IfcGeometricRepresentationSubContext")
               if c.ContextIdentifier=="Body" and c.ContextType=="Model"),None)
    if not body:
        import ifcopenshell.api.context as context
        parent=next((c for c in f.by_type("IfcGeometricRepresentationContext",include_subtypes=False)
                     if c.ContextType=="Model"),None) or context.add_context(f,context_type="Model")
        body=context.add_context(f,context_type="Model",context_identifier="Body",
                                 target_view="MODEL_VIEW",parent=parent)
    rep=geo.add_mesh_representation(f,context=body,vertices=[verts],faces=[faces])
    geo.assign_representation(f,product=space,representation=rep)


def apply(f,changes):
    import ifcopenshell.api.aggregate as aggregate
    import ifcopenshell.api.group as group
    import ifcopenshell.api.pset as pset
    import ifcopenshell.api.root as root
    from ifcopenshell.util.element import get_pset
    units={z.Name:z for z in f.by_type("IfcZone") if z.ObjectType==ZONE}
    for space,level,row in changes:
        created=space is None
        if created:
            space=root.create_entity(f,ifc_class="IfcSpace")
            space.GlobalId=row["id"]
            space.CompositionType="ELEMENT"
            aggregate.assign_object(f,products=[space],relating_object=level)
            _place(f,space,row)
        space.Name,space.LongName=row["number"],row["name"]
        unit=row["unit"]
        for old in apartment(space):
            if old.Name!=unit:
                group.unassign_group(f,products=[space],group=old)
        if unit:
            if unit not in units:
                zone=units[unit]=root.create_entity(f,ifc_class="IfcZone",name=unit)
                zone.ObjectType=ZONE
            if units[unit] not in apartment(space):
                group.assign_group(f,products=[space],group=units[unit])
        current=get_pset(space,PSET,should_inherit=False)
        target=f.by_id(current["id"]) if current else pset.add_pset(f,product=space,name=PSET)
        values=dict(Numero=row["number"],Nombre=row["name"],Nivel=row["level"],Departamento=unit)
        if created and row.get("point"):
            values["PuntoInterior"]=True
            values.update(zip(("X","Y","Z"),[float(v) for v in row["point"]]))
        pset.edit_pset(f,pset=target,properties=values)
