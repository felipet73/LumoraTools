"""Export paired CAD connections as IFC4 distribution ports without assuming a flow direction."""
from collections import defaultdict
import json
import math

from .cad_mep import DOMAINS


def world_ports(obj, matrix, scale):
    from mathutils import Vector
    raw = obj.get("_lumora_cad_ports")
    mounted = obj.get("_lumora_guard_ports")
    if not raw and not mounted:
        return []
    result = []
    try:
        for key, point in json.loads(raw or "[]")+json.loads(mounted or "[]"):
            if (isinstance(key, str) and len(key) == 32 and len(point) == 3
                    and all(math.isfinite(x) for x in point)):
                world = matrix @ Vector(point)
                result.append((key, tuple(x * scale for x in world)))
    except (ValueError, TypeError, OverflowError):
        return []
    return result


def _pairs(products):
    # Hidden, deleted, duplicated or reclassified counterparts must not create
    # dangling links. Each end belongs to exactly one exported product.
    pairs = defaultdict(list)
    for item, element, place, origin in products:
        domain = "PIPE" if item["ifc_class"]=="IfcTank" else DOMAINS.get(item["ifc_class"])
        if not domain:
            continue
        for key, point in item.get("cad_ports", []):
            offset = tuple(x - y for x, y in zip(point, origin))
            pairs[key].append((element, place, offset, domain, point))
    for key, ends in pairs.items():
        if len(ends) == 2:
            a, b = ends
            if a[0] != b[0] and a[3] == b[3] and math.dist(a[4], b[4]) <= (.002 if key.startswith("g:") else .10001):
                yield ends


def write_step(step, products, guid, aggregate):
    nested = defaultdict(list)
    for pair in _pairs(products):
        ports = []
        for element, place, offset, domain, _ in pair:
            port = step.add("IfcDistributionPort", guid(), "$", "'CAD'", "$", "$",
                            step.placement(place, offset), "$", ".NOTDEFINED.", f".{domain}.", "$")
            nested[element].append(port)
            ports.append(port)
        step.add("IfcRelConnectsPorts", guid(), "$", "$", "$", *ports, "$")
    for element, ports in nested.items():
        step.add("IfcRelNests", guid(), "$", "$", "$", element, aggregate(ports))


def write_ifc(f, products):
    if f.schema == "IFC2X3" or not products:
        return
    import ifcopenshell.guid
    import ifcopenshell.util.unit
    uid = ifcopenshell.guid.new
    scale = ifcopenshell.util.unit.calculate_unit_scale(f)
    nested = defaultdict(list)
    for pair in _pairs(products):
        ports = []
        for element, place, offset, domain, _ in pair:
            point = f.createIfcCartesianPoint(tuple(float(x / scale) for x in offset))
            local = f.createIfcLocalPlacement(place, f.createIfcAxis2Placement3D(point))
            port = f.create_entity("IfcDistributionPort", GlobalId=uid(), Name="CAD", ObjectPlacement=local,
                                   PredefinedType=domain, FlowDirection="NOTDEFINED")
            nested[element].append(port)
            ports.append(port)
        f.create_entity("IfcRelConnectsPorts", GlobalId=uid(), RelatingPort=ports[0], RelatedPort=ports[1])
    for element, ports in nested.items():
        f.create_entity("IfcRelNests", GlobalId=uid(), RelatingObject=element, RelatedObjects=ports)
