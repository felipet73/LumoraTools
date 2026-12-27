"""Self-contained IFC4 tessellated export for Blender without IfcOpenShell."""

from datetime import datetime, timezone
import math
from uuid import uuid4

from .ifc_builder import describe, _simple, visual_groups, light_properties
from . import cad_ports, ifc_texture, ifc_identity

_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_$"


def guid(seed=None):
    value = uuid4().int if seed is None else int(seed, 16)
    return "'" + "".join(_ALPHABET[(value >> shift) & 63] for shift in range(126, -1, -6)) + "'"


def label(value, limit=255):
    """Encode STEP strings, including literal quotes and Unicode."""
    parts = []
    for char in value[:limit]:
        if char == "'":
            parts.append("''")
        elif ord(char) > 0xFFFF:
            parts.append(f"\\X4\\{ord(char):08X}\\X0\\")
        elif char == "\\" or not 32 <= ord(char) < 127:
            parts.append("\\X2\\" + char.encode("utf-16be").hex().upper() + "\\X0\\")
        else:
            parts.append(char)
    return "'" + "".join(parts) + "'"


def real(value):
    if not math.isfinite(value):
        raise ValueError("IFC_INVALID_GEOMETRY")
    return repr(float(value)).upper()


def aggregate(parts):
    return "(" + ",".join(parts) + ")"


class Step:
    def __init__(self):
        self.lines = []

    def add(self, entity, *attributes):
        ref = "#" + str(len(self.lines) + 1)
        self.lines.append(f"{ref}={entity.upper()}{aggregate(attributes)};")
        return ref

    def placement(self, parent="$", center=(0, 0, 0)):
        point = self.add("IfcCartesianPoint", aggregate(map(real, center)))
        axes = self.add("IfcAxis2Placement3D", point, "$", "$")
        return self.add("IfcLocalPlacement", parent, axes)

    def pset(self, element, name, values):
        properties = []
        for key, value in values.items():
            if isinstance(value, bool):
                typed = "IFCBOOLEAN(" + (".T." if value else ".F.") + ")"
            elif isinstance(value, int) and -(2**63) <= value < 2**63:
                typed = f"IFCINTEGER({value})"
            elif isinstance(value, float) and math.isfinite(value):
                typed = f"IFCREAL({real(value)})"
            else:
                kind = "IFCLABEL"
                if name in ("Pset_ManufacturerOccurrence","Pset_ManufacturerTypeInformation"):
                    if key=="AcquisitionDate":
                        kind="IFCDATE"
                    elif key in ("SerialNumber","BarCode","BatchReference","GlobalTradeItemNumber","ArticleNumber"):
                        kind="IFCIDENTIFIER"
                elif len(str(value))>255:
                    kind="IFCTEXT"
                typed = f"{kind}({label(str(value),None)})"
            properties.append(self.add("IfcPropertySingleValue", label(key), "$", typed, "$"))
        if properties:
            pset = self.add("IfcPropertySet", guid(), "$", label(name), "$", aggregate(properties))
            self.add("IfcRelDefinesByProperties", guid(), "$", "$", "$", aggregate([element]), pset)


def export(scene, analysis=None):
    project_id = ifc_identity.prepare(scene) if not analysis else None

    def root_id(key=None):
        if not project_id:
            return guid()
        return label(ifc_identity.derived(project_id, key) if key else project_id)

    items = describe(scene["objects"])
    ifc_texture.prepare(items)
    products = []
    images = {}
    step = Step()
    length = step.add("IfcSIUnit", "*", ".LENGTHUNIT.", "$", ".METRE.")
    area = step.add("IfcSIUnit", "*", ".AREAUNIT.", "$", ".SQUARE_METRE.")
    volume = step.add("IfcSIUnit", "*", ".VOLUMEUNIT.", "$", ".CUBIC_METRE.")
    unit_list = [length, area, volume]
    if analysis:
        force = step.add("IfcSIUnit", "*", ".FORCEUNIT.", "$", ".NEWTON.")
        unit_list.append(force)
        for dimension, power in ((".LINEARFORCEUNIT.", "-1"), (".TORQUEUNIT.", "1")):
            factors = [step.add("IfcDerivedUnitElement", force, "1"), step.add("IfcDerivedUnitElement", length, power)]
            unit_list.append(step.add("IfcDerivedUnit", aggregate(factors), dimension, "$"))
    units = step.add("IfcUnitAssignment", aggregate(unit_list))
    origin = step.add("IfcCartesianPoint", "(0.,0.,0.)")
    axes = step.add("IfcAxis2Placement3D", origin, "$", "$")
    model = step.add("IfcGeometricRepresentationContext", "$", "'Model'", "3", "0.00001", axes, "$")
    body = step.add("IfcGeometricRepresentationSubContext", "'Body'", "'Model'", "*", "*", "*", "*", model, "$", ".MODEL_VIEW.", "$")
    project = step.add("IfcProject", root_id(), "$", label(scene["project"]), "$", "$", "$", "$", aggregate([model]), units)

    def relate(parent, children, kind="IfcRelAggregates"):
        step.add(kind, guid(), "$", "$", "$", parent, aggregate(children))

    site_place = step.placement()
    site = step.add("IfcSite", root_id("site"), "$", label(scene.get("site") or "Terreno"), "$", "$", site_place, "$", "$", ".ELEMENT.", "$", "$", "$", "$", "$")
    building_place = step.placement(site_place)
    building = step.add("IfcBuilding", root_id("building"), "$", label(scene.get("building") or "Edificio"), "$", "$", building_place, "$", "$", ".ELEMENT.", "$", "$", "$")
    relate(project, [site])
    relate(site, [building])
    groups = {}
    for item in items:
        groups.setdefault(item.get("storey") or "Nivel 0", []).append(item)
    storeys = []
    materials = {}
    styles = {}
    levels = []
    for name, objects in sorted(groups.items(), key=lambda group: min(item["min_z"] for item in group[1])):
        elevation = min(item["min_z"] for item in objects)
        storey_place = step.placement(building_place, (0, 0, elevation))
        storey = step.add("IfcBuildingStorey", root_id("level/" + name), "$", label(name), "$", "$", storey_place, "$", "$", ".ELEMENT.", real(elevation))
        storeys.append(storey)
        levels.append((elevation, storey, storey_place))
        elements = []
        for item in objects:
            vertices = item["vertices"]
            offset = tuple(min(axis) for axis in zip(*vertices))
            place = step.placement(storey_place, (offset[0], offset[1], offset[2] - elevation))
            local = (aggregate(real(value - shift) for value, shift in zip(vertex, offset)) for vertex in vertices)
            points = step.add("IfcCartesianPointList3D", aggregate(local))
            parts = []
            groups = visual_groups(item)
            for material, rgba, image, group, coords in groups:
                closed = ".T." if item["closed"] and len(groups) == 1 else ".F."
                if image:
                    if image not in images:
                        wrap = ".T." if image.repeat else ".F."
                        images[image] = step.add("IfcImageTexture", wrap, wrap, "'DIFFUSE'", "$", "$",
                                                 "'" + image.uri() + "'")
                    triangles = aggregate(aggregate(str(i + 1) for i in face) for face in group)
                    mesh = step.add("IfcTriangulatedFaceSet", points, "$", closed, triangles, "$")
                    uv, indices = ifc_texture.uv_index(coords)
                    mapping = step.add("IfcTextureVertexList", aggregate(aggregate(map(real, pair)) for pair in uv))
                    step.add("IfcIndexedTriangleTextureMap", aggregate([images[image]]), mesh, mapping,
                             aggregate(aggregate(map(str, face)) for face in indices))
                else:
                    faces = [
                        step.add("IfcIndexedPolygonalFace", aggregate(str(index + 1) for index in face))
                        for face in group
                    ]
                    mesh = step.add("IfcPolygonalFaceSet", points, closed, aggregate(faces), "$")
                parts.append(mesh)
                if rgba:
                    title = label(material) if material else "$"
                    key = (material, rgba, image)
                    if key not in styles:
                        rgb = step.add("IfcColourRgb", "$", *map(real, rgba[:3]))
                        shading = step.add("IfcSurfaceStyleRendering", rgb, real(1. - rgba[3]), rgb,
                                           "$", "$", "$", "$", "$", ".NOTDEFINED.")
                        layers = [shading]
                        if image:
                            layers.append(step.add("IfcSurfaceStyleWithTextures", aggregate([images[image]])))
                        styles[key] = step.add("IfcSurfaceStyle", title, ".BOTH.", aggregate(layers))
                    step.add("IfcStyledItem", mesh, aggregate([styles[key]]), title)
            shape = step.add("IfcShapeRepresentation", body, "'Body'", "'Tessellation'", aggregate(parts))
            product = step.add("IfcProductDefinitionShape", "$", "$", aggregate([shape]))
            kind = item["ifc_class"]
            optional = ["$"] * {"IfcDoor": 6, "IfcWindow": 6, "IfcMechanicalFastener": 4,
                                "IfcReinforcingBar": 7}.get(kind, 2)
            identity = guid(item.get("frameId")) if analysis else label(item["ifcGlobalId"])
            element = step.add(kind, identity, "$", label(item["name"]), "$", "$", place, product, *optional)
            elements.append(element)
            if analysis or item.get("cad_ports"):
                products.append((item, element, place, offset))
            if material := item.get("material"):
                if material not in materials:
                    materials[material] = step.add("IfcMaterial", label(material), "$", "$")
                step.add("IfcRelAssociatesMaterial", guid(), "$", "$", "$", aggregate([element]), materials[material])
            step.pset(element, "Lumora_Origen", {
                "Programa": "Blender", "NombreOriginal": item["name"], "Coleccion": name, "Cerrado": item["closed"],
            })
            step.pset(element, "Lumora_Sync", item.get("sync") or {})
            step.pset(element, "Lumora_Revit", ifc_identity.revit_fields(item.get("properties") or {}))
            step.pset(element, "Lumora_Propiedades", {
                key: value for key, value in item.get("properties", {}).items() if _simple(value)
            })
            if item.get("technical"):
                from . import ifc_technical
                for group, values in ifc_technical.groups(item["technical"]).items():
                    step.pset(element,group,values)
            measures = [step.add("IfcQuantityArea", "'GrossSurfaceArea'", "$", "$", real(item["area"]), "$")]
            if item["volume"] is not None:
                measures.append(step.add("IfcQuantityVolume", "'GrossVolume'", "$", "$", real(item["volume"]), "$"))
            qto = step.add("IfcElementQuantity", guid(), "$", "'Qto_LumoraCantidades'", "$", "$", aggregate(measures))
            step.add("IfcRelDefinesByProperties", guid(), "$", "$", "$", aggregate([element]), qto)
        step.add("IfcRelContainedInSpatialStructure", guid(), "$", "$", "$", aggregate(elements), storey)
    cad_ports.write_step(step, products, guid, aggregate)
    for light in scene.get("lights", []):
        x, y, z = light["position"]
        elevation, storey, parent = min(levels, key=lambda level: abs(level[0] - z))
        placement = step.placement(parent, (x, y, z - elevation))
        title = label(light["name"])
        color = step.add("IfcColourRgb", "$", *map(real, light["color"]))
        args = [title, color, "$", "1."]
        if light["type"] in ("SUN", "SPOT"):
            direction = step.add("IfcDirection", aggregate(map(real, light["direction"])))
        if light["type"] == "SUN":
            source = step.add("IfcLightSourceDirectional", *args, direction)
        else:
            args.extend([origin, real(light["radius"]), "1.", "0.", "1."])
            if light["type"] == "SPOT":
                angle = light["spread"]
                source = step.add("IfcLightSourceSpot", *args, direction, "$", real(angle),
                                  real(angle * (1. - light["blend"])))
            else:
                source = step.add("IfcLightSourcePositional", *args)
        shape = step.add("IfcShapeRepresentation", model, "'Lighting'", "'LightSource'", aggregate([source]))
        product = step.add("IfcProductDefinitionShape", "$", "$", aggregate([shape]))
        fixture = step.add("IfcLightFixture", guid(), "$", title, "$", "$", placement, product, "$", "$")
        step.add("IfcRelContainedInSpatialStructure", guid(), "$", "$", "$", aggregate([fixture]), storey)
        step.pset(fixture, "Lumora_Iluminacion", light_properties(light))
    relate(building, storeys)
    if analysis:
        from . import frame_ifc
        frame_ifc.write(step, project, model, analysis, products)
        frame_ifc.write_bars(step, body, analysis, products)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    header = ("ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('ViewDefinition [ReferenceView_V1.2]'),'2;1');\n"
              f"FILE_NAME({label(scene['project'] + '.ifc')},'{stamp}',(''),(''),'Lumora','Blender','');\n"
              "FILE_SCHEMA(('IFC4'));\nENDSEC;\nDATA;\n")
    if analysis:
        header = header.replace("ReferenceView_V1.2", "Coordination and structural exchange")
    return (header + "\n".join(step.lines) + "\nENDSEC;\nEND-ISO-10303-21;\n").encode("ascii")
