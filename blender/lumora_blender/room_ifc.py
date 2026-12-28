"""Measure actual IfcSpace surfaces. Never infer a shared asset from a box overlap."""
from collections import defaultdict
import json
import math

from . import room_data, room_takeoff as calc

RESULT = "Lumora_Acabados"
LEDGER = "Lumora_Reparto"
NAMES = dict(floor="PisoM2", ceiling="CieloM2", walls="ParedesM2", base="RodapieM")


def props(product, name):
    from ifcopenshell.util.element import get_pset
    return get_pset(product,name,should_inherit=False) or {}


def saved(file):
    value=props(file.by_type("IfcProject")[0],LEDGER).get("Cuadro")
    return json.loads(value) if value else {}


def qtos(product, length, area):
    """An explicit quantity unit overrides the project assignment."""
    import ifcopenshell.util.unit as units
    result={}
    for rel in product.IsDefinedBy:
        if not rel.is_a("IfcRelDefinesByProperties"):
            continue
        definition=rel.RelatingPropertyDefinition
        if not definition.is_a("IfcElementQuantity"):
            continue
        for q in definition.Quantities:
            square=q.is_a("IfcQuantityArea")
            if not square and not q.is_a("IfcQuantityLength"):
                continue
            factor=area if square else length
            if q.Unit:
                if not q.Unit.is_a("IfcSIUnit"):
                    continue
                factor=units.get_prefix_multiplier(q.Unit.Prefix)**(2 if square else 1)
            if q[3] is not None and q[3]>=0:
                result[q.Name]=q[3]*factor
    return result


def measure(space, length, area, doors):
    import ifcopenshell.geom
    import ifcopenshell.util.shape as shape
    q=qtos(space,length,area)
    values=dict(floor=q.get("NetFloorArea"),ceiling=q.get("NetCeilingArea"),
                walls=q.get("NetWallArea"),base=q.get("NetPerimeter"))
    methods=["Qto neto"] if any(x is not None for x in values.values()) else []
    gross,perimeter=q.get("GrossWallArea"),q.get("GrossPerimeter")
    if space.Representation and any(x is None for x in values.values()):
        try:
            config=ifcopenshell.geom.settings()
            config.set(config.USE_WORLD_COORDS, True)
            model=ifcopenshell.geom.create_shape(config,space)
            mesh=model.geometry
            if values["floor"] is None:
                values["floor"]=shape.get_footprint_area(mesh)
            if values["ceiling"] is None:
                values["ceiling"]=shape.get_top_area(mesh)
            if gross is None:
                gross=shape.get_outer_surface_area(mesh)
            if perimeter is None:
                perimeter=shape.get_footprint_perimeter(mesh)
            methods.append("Superficies IFC")
        except (RuntimeError,ValueError,ImportError,TypeError,AttributeError,IndexError):
            methods.append("Revisar geometría")
    openings=door_width=0
    for door in doors.values():
        if door.OverallWidth and door.OverallHeight:
            openings+=door.OverallWidth*door.OverallHeight*length**2
            if door.is_a("IfcDoor"):
                door_width+=door.OverallWidth*length
        else:
            methods.append("Revisar vanos")
    for name,value,deduction in (("walls",gross,openings),("base",perimeter,door_width)):
        if values[name] is None and value is not None and value>=deduction:
            values[name]=value-deduction
            methods.append("Vanos vinculados" if deduction else "Bruto")
    for key,value in values.items():
        values[key]=calc.rounded(value) if value is not None and math.isfinite(value) and value>=0 else None
    return dict(id=space.GlobalId,method=" · ".join(dict.fromkeys(methods)) or "Sin medición",**values)


def item_kind(obj):
    if obj.is_a("IfcWall"):
        return "wall"
    if obj.is_a("IfcSlab"):
        return "slab"
    if obj.is_a("IfcDistributionElement"):
        return "mep"


def packet(file):
    from ifcopenshell.util.unit import calculate_unit_scale, get_project_unit
    length=calculate_unit_scale(file)
    area=calculate_unit_scale(file,"AREAUNIT") if get_project_unit(file,"AREAUNIT") else length**2
    result=room_data.schedule(file)
    stored=saved(file)
    known={row["id"]:row for row in stored.get("finishes",[])}
    shared={row["id"]:row for row in stored.get("shared",[])}
    ids={r["id"] for r in result["rooms"]}
    finishes=[]
    destinations=defaultdict(set)
    elements={}
    for space in file.by_type("IfcSpace"):
        linked=[r.RelatedBuildingElement for r in space.BoundedBy if r.RelatedBuildingElement]
        for rel in (*space.ContainsElements,*space.ReferencesElements):
            linked.extend(rel.RelatedElements)
        doors={}
        for obj in linked:
            if obj.is_a("IfcDoor") or obj.is_a("IfcWindow"):
                doors[obj.GlobalId]=obj
            elif item_kind(obj):
                destinations[obj.GlobalId].add(space.GlobalId)
                elements[obj.GlobalId]=obj
        measured=measure(space,length,area,doors)
        prior=known.get(space.GlobalId)
        if prior:
            if all(measured[k] is None for k in calc.FIELDS):
                measured=prior
            else:
                for key in calc.FIELDS:
                    if measured[key] is None and prior.get(key) is not None:
                        measured[key]=prior[key]
                        if "Cuadro" not in measured["method"]:
                            measured["method"]+=" · Cuadro"
                if prior.get("overrides"):
                    for key in prior["overrides"]:
                        measured[key]=prior[key]
                    measured["overrides"]=prior["overrides"]
                    measured["method"]+=" · Revisión manual"
        finishes.append(measured)
    for gid,obj in elements.items():
        q=qtos(obj,length,area)
        kind=item_kind(obj)
        field={"wall":"NetSideArea","slab":"NetArea","mep":"Length"}[kind]
        qty=q.get(field)
        cost=props(obj,"Lumora_Costos").get("CostoTotalUSD")
        if cost is None:
            cost=props(obj,"Lumora_Instancia").get("Lumora_CostoTotalUSD")
        if gid not in shared:
            shared[gid]=dict(id=gid,name=obj.Name or obj.is_a(),kind=kind,
                uom=("m" if kind=="mep" else "m²") if qty is not None else "u",
                quantity=calc.rounded(qty) if qty is not None else 1,
                cost=None,basis="area",rooms=sorted(destinations[gid]))
        if cost is not None and shared[gid]["cost"] is None:
            try:
                shared[gid]["cost"]=calc.scaled(float(cost),100)/100
            except (ValueError,TypeError):
                shared[gid]["cost"]=None
    for row in shared.values():
        # When a recipient disappears, don't shift their share silently.
        if not ids.issuperset(row["rooms"]):
            row["rooms"]=[]
    result["takeoff"]=calc.calculate(result["rooms"],dict(finishes=finishes,shared=list(shared.values())))
    return result


def _replace(file,product,name,values):
    from ifcopenshell.api.pset import add_pset,edit_pset
    pset=props(product,name)
    target=file.by_id(pset["id"]) if pset else add_pset(file,product=product,name=name)
    edit_pset(file,pset=target,properties=values)


def write(file,data):
    for row in data["finishes"]:
        values={name:row[key] for key,name in NAMES.items()}
        values["Origen"]=row["method"]
        _replace(file,file.by_guid(row["id"]),RESULT,values)
    _replace(file,file.by_type("IfcProject")[0],LEDGER,dict(
        Cuadro=json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":"))))
