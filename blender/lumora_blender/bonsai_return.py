"""Reviewable native edits from the live IFC. No file writes while taking a snapshot."""
import json

from . import bonsai_sync, revit_ifc_data, revit_link as link
from .link import LinkError

LEGACY = "lumora.blender.revitTransfer14"
V15 = "lumora.blender.revitTransfer15"
V16 = "lumora.blender.revitTransfer16"
V17 = "lumora.blender.revitTransfer17"
V18 = "lumora.blender.revitTransfer18"
V19 = "lumora.blender.revitTransfer19"
V20 = "lumora.blender.revitTransfer20"
V21 = "lumora.blender.revitTransfer21"
V22 = "lumora.blender.revitTransfer22"
V23 = "lumora.blender.revitTransfer23"
V24 = "lumora.blender.revitTransfer24"
V25 = "lumora.blender.revitTransfer25"
V26 = "lumora.blender.revitTransfer26"
ACTION = "lumora.blender.revitTransfer27"


def scalar(v):
    return str(v).lower() if type(v) is bool else str(v)


def source(tool, f, obj, document):
    """Never allocate a new Blender identity for a detached Revit occurrence."""
    if not f or not tool:
        return None
    from ifcopenshell.util.element import get_pset
    entity = tool.Ifc.get_entity(obj)
    if not entity or not entity.is_a("IfcElement"):
        return None
    origin = get_pset(entity, "Lumora_Sync", should_inherit=False) or {}
    if origin.get("Elemento"):
        if (origin["Elemento"] != obj.get(link.IDENTITY) or origin.get("Documento") != document
                or tool.Ifc.get_object(entity) != obj):
            raise LinkError("REVIT_STALE")
    return entity


def _properties(obj, entity, state, piece, problems):
    from ifcopenshell.util.element import get_pset
    base = state["fields"]
    data = revit_ifc_data.read(obj)
    confirmed = state.get("confirmed", {}) if state.get("confirmedSource") == link.fingerprint(data) else {}
    result = []
    for name, kind in (("Revit_Instancia", "instance"), ("Revit_Tipo", "type")):
        rows = data.get(kind, [])
        keys = revit_ifc_data.fields(rows)
        now = get_pset(entity, name, should_inherit=False) or {}
        for key, row in zip(keys, rows):
            if key not in base.get(name, {}):
                continue
            before = base[name][key]
            if now.get(key) == before:
                continue
            if row["readOnly"] or not isinstance(now.get(key), (str, int, float)):
                problems.append(f"Revisa {name} · {key} (solo lectura o ausente)")
                continue
            raw = confirmed.get(kind, {}).get(row["id"], row["raw"])
            result.append(dict(scope=kind, key=key, id=row["id"], name=row["name"],
                               spec=row["spec"], raw=raw, value=scalar(now[key]), unit=row["unit"]))

    # Explicitly managed custom fields only. Do not copy arbitrary internal IFC sets.
    original = base.get("Lumora_Propiedades", {})
    live = get_pset(entity, "Lumora_Propiedades", should_inherit=False) or {}
    fields = {field["name"]:field for field in piece.pop("customParameters", [])}
    source = state.get("customSource", original)
    changed = {k:v for k,v in fields.items() if k not in source or scalar(source[k]) != v["value"]}
    from_ifc = []
    for key, value in live.items():
        if key == "id" or not link._parameter_name(key) or value == original.get(key):
            continue
        kind = {str:"text", int:"integer", bool:"boolean", float:"number"}.get(type(value))
        if not kind or (key in changed and changed[key]["value"] != scalar(value)):
            problems.append(f"Conflicto de propiedad · {key}")
            continue
        spec = fields.get(key, dict(name=key, kind=kind, scope="instance"))
        if spec.get("scope") == "type":
            problems.append(f"Edita el tipo en Revit_Tipo · {key}")
            continue
        changed[key] = dict(spec, value=scalar(value))
        from_ifc.append(key)
    if any(v.get("scope") == "type" for v in changed.values()):
        problems.append("Edita los valores de tipo en Revit_Tipo")
    if any(v["name"] in changed for v in result):
        problems.append("Se editó el mismo campo en Revit y Lumora_Propiedades")
    if changed:
        try:
            link._custom_values(list(changed.values()))
        except LinkError:
            problems.append("Revisa los valores o unidades de Lumora_Propiedades")
        else:
            piece["customParameters"] = list(changed.values())
    piece.pop("parametersOnly", None)
    return result, from_ifc


def _dependencies(entity, document, change, problems, obj=None, scale=1., f=None):
    """IFC edges supplement the Revit graph. Never guess a neighbour by proximity."""
    from ifcopenshell.util.element import get_pset

    def key(other):
        sync = get_pset(other, "Lumora_Sync", should_inherit=False) or {}
        if sync.get("Documento") != document or not sync.get("Elemento") or other == entity:
            problems.append("Dependencia IFC sin vínculo confirmado con este RVT")
            return None
        return sync["Elemento"]

    hosts = [void.RelatingBuildingElement for fill in getattr(entity, "FillsVoids", ())
             for void in fill.RelatingOpeningElement.VoidsElements]
    if len(hosts) == 1:
        host = hosts[0]
        sync = get_pset(host, "Lumora_Sync", should_inherit=False) or {}
        if (not sync and change.get("design") and entity.is_a() in {"IfcDoor","IfcWindow"}):
            from .bonsai_design import host_wall
            from ifcopenshell.util.unit import calculate_unit_scale
            try:
                change["design"]["wall"] = host_wall(obj, entity, host, scale, calculate_unit_scale(f))
            except Exception:
                problems.append("Revisa el muro IFC. Se necesita un muro recto con cuerpo y posición comprobables")
        else:
            change["hostKey"] = key(host)
    elif len(hosts) > 1 or getattr(entity, "FillsVoids", ()):
        problems.append("No se puede determinar el anfitrión IFC")
    peers = [r.RelatedElement for r in getattr(entity, "ConnectedTo", ())]
    peers.extend(r.RelatingElement for r in getattr(entity, "ConnectedFrom", ()))
    peers.extend(fill.RelatedBuildingElement for void in getattr(entity, "HasOpenings", ())
                 for fill in void.RelatedOpeningElement.HasFillings)
    if entity.is_a("IfcDistributionElement"):
        from ifcopenshell.util.system import get_ports, get_port_element, get_connected_port
        for port in get_ports(entity):
            if other := get_connected_port(port):
                target = get_port_element(other)
                if target:
                    peers.append(target)
                else:
                    problems.append("Puerto IFC sin elemento de destino")
    if peers:
        change["peerKeys"] = sorted({k for other in peers if (k := key(other))})


def _preferred(obj, entity, state, source, code):
    # A hint can only narrow the default selection. Never send a path or a Revit element ID.
    if obj.lm_bonsai_choose:
        family = obj.lm_bonsai_family.strip()
        name = obj.lm_bonsai_type.strip()
        values = [entity.GlobalId, family, name, obj.get("_lumora_type_request")]
        # Keep already acknowledged v16 defaults stable.
        if source != "AUTO" or code:
            values.extend([source, code])
        request = link.fingerprint(values)
        return family, name, request if request != state.get("typeRequest") else None
    from ifcopenshell.util.element import get_type
    assigned = get_type(entity)
    return "", ((assigned.Name or "").strip()[:255] if assigned else ""), None


def attach(obj, entity, f, project, piece, document, scale, reconstruct=True, choose_type=False, sources=False, generate=False, adaptive=False, spatial=False, continuous=False, native=False, templates=False, angles=False, nesting=False, continuous_nesting=False, native_sizes=False):
    if not obj.get(bonsai_sync.KEY):
        return
    state = json.loads(obj[bonsai_sync.KEY])
    if (not entity or not project or project != state.get("project") or entity.GlobalId != state.get("guid")
            or state.get("source") != [document, piece["id"]] or not piece.get("revision")):
        raise LinkError("REVIT_STALE")
    from ifcopenshell.util.element import get_container
    level = get_container(entity, ifc_class="IfcBuildingStorey")
    problems = []
    fields, custom_ifc = _properties(obj, entity, state, piece, problems)
    change = dict(project=project, guid=entity.GlobalId, fields=fields, customIfc=custom_ifc)
    expected = state.get("category") or obj.get("ifc_class")
    if expected == "IfcFurnishingElement":
        expected = "IfcFurniture"
    if entity.is_a() != expected:
        change["category"] = entity.is_a()
    old_level = state.get("level")
    if level and level.Name and (bonsai_sync.storey(level) != old_level if old_level else level.Name != obj.get("ifc_storey")):
        change.update(level=level.Name, storeyGuid=level.GlobalId)
        if level.Elevation is not None:
            import ifcopenshell.util.unit
            change["elevationM"] = level.Elevation * ifcopenshell.util.unit.calculate_unit_scale(f)
    elif not level and old_level:
        problems.append("Falta el piso de Bonsai")
    if ((obj.modifiers and not reconstruct) or obj.constraints or obj.parent or obj.data.shape_keys
            or obj.animation_data):
        problems.append("Revisa los modificadores o restricciones antes de devolver la pieza")

    mesh, origin = bonsai_sync.frame(obj, scale)
    signature = bonsai_sync.shape(obj)
    geometry = signature != state.get("shape") if state.get("shape") else bool(piece.get("edited"))
    if reconstruct and (obj.modifiers or state.get("evaluated")):
        # Use the actual tessellation in metres. Keep the modifier stack local.
        evaluated = link.fingerprint([piece["vertices"], piece["faces"]])
        geometry = evaluated != state.get("evaluated") or bool(obj.modifiers) != bool(state.get("modified"))
        if geometry:
            change.update(evaluated=evaluated, modified=bool(obj.modifiers))
    elif geometry and state.get("mesh") == mesh:
        move = [round(x-y, 7) for x,y in zip(origin,state["origin"])]
        if any(abs(x)>1e-7 for x in move):
            change["move"] = move
        else:
            geometry = False
    if geometry:
        change.update(shape=signature, mesh=mesh, origin=origin)
    if reconstruct:
        if state.get("nativeId"):
            change["nativeId"] = state["nativeId"]
        source = obj.lm_bonsai_source if sources and obj.lm_bonsai_choose else "AUTO"
        from .bonsai_design import nesting_mode
        require_nested = source in {"AUTO","GENERATE"} and nesting_mode(obj) in {"ADAPTIVE","STEPS","CONTINUOUS"}
        require_angles = require_nested or (obj.lm_bonsai_choose and source in {"AUTO", "GENERATE"}
                          and getattr(obj,"lm_bonsai_native",True)
                          and getattr(obj,"lm_bonsai_surface","AUTO")!="MESH"
                          and getattr(obj,"lm_bonsai_angles","AUTO")=="REQUIRE")
        sized = source in {"AUTO","GENERATE"} and nesting_mode(obj)=="NATIVE_SIZE"
        if require_angles or sized:
            source = "GENERATE"
        if source == "GENERATE" and not generate:
            problems.append("Actualiza Revit a 0.198 para generar familias")
            source = "PROJECT"
        code = obj.lm_bonsai_code.strip() if sources and obj.lm_bonsai_choose and source in {"AUTO", "LIBRARY"} else ""
        family, name, request = _preferred(obj, entity, state, source, code) if choose_type else ("", "", None)
        if request:
            change["typeRequest"] = request
            if change.get("move") or (change.get("level") and not geometry and not change.get("category")):
                problems.append("Aplica el desplazamiento o nivel por separado de la elección de tipo")
        if request or change.get("category") or geometry and not change.get("move"):
            if family:
                change["preferredFamily"] = family
            if name:
                change["preferredType"] = name
            if sources:
                change["familySource"] = source
                if code:
                    change["catalogCode"] = code
            change["targetClass"] = entity.is_a()
            if generate and source in {"AUTO","GENERATE"}:
                from .bonsai_design import design
                try:
                    proposal = design(obj, entity, piece, f, scale, adaptive=adaptive, spatial=spatial, continuous=continuous, templates=templates, angles=angles, nesting=nesting, continuous_nesting=continuous_nesting, native_sizes=native_sizes)
                except Exception:
                    proposal = None
                forced = getattr(obj,"lm_bonsai_surface","AUTO")=="SMOOTH" and obj.lm_bonsai_choose
                if sized and not native_sizes:
                    problems.append("Actualiza Revit a 0.207 para editar las tres medidas sin Lumora")
                elif sized and not (proposal and proposal.get("nesting")=="NATIVE_SIZE"):
                    problems.append("Revisa las secciones de la superficie continua para parametrizar sus medidas")
                elif require_nested and nesting_mode(obj)=="CONTINUOUS" and not continuous_nesting:
                    problems.append("Actualiza Revit a 0.206 para anidación continua en plantillas restrictivas")
                elif require_nested and not nesting:
                    problems.append("Actualiza Revit a 0.205 para generar familias anidadas")
                elif require_angles and not angles:
                    problems.append("Actualiza Revit a 0.204 para editar la inclinación y el giro")
                elif require_angles and not (proposal and proposal.get("angleControls")):
                    problems.append("Revisa las secciones no paralelas y elige Superficie continua")
                elif proposal and proposal["shape"]=="SMOOTH" and proposal.get("native") and not native:
                    problems.append("Actualiza Revit a 0.202 para crear familias nativas sin Lumora")
                elif forced and not continuous:
                    problems.append("Actualiza Revit a 0.201 para superficies continuas")
                elif forced and not proposal:
                    problems.append("Revisa las tapas, las secciones inclinadas y el perfil cerrado del vano")
                elif proposal:
                    if not native:
                        proposal.pop("native",None)
                    change["design"] = proposal
                elif source == "GENERATE":
                    problems.append("Usa un sólido cerrado con tapas horizontales y secciones consecutivas" if spatial else
                                    "Revisa los contornos y las secciones del sólido" if adaptive else
                                    "Actualiza Revit a 0.199 para perfiles complejos")
            _dependencies(entity, document, change, problems, obj, scale, f)
    if not (geometry or fields or change.get("typeRequest") or change.get("category") or change.get("level") or problems or piece.get("customParameters")):
        return
    if problems:
        # Incompatible edits stay visible as one protected review row.
        piece.pop("customParameters", None)
        change["customIfc"] = []
        change["issue"] = " · ".join(problems[:3])[:500]
    piece["bonsai"] = change
    piece["edited"] = True


def receipt(obj, document, key, row):
    """Advance only values echoed by the committed native transaction, never today's live values."""
    delta = row.get("bonsai")
    if not delta:
        return None
    state = json.loads(obj.get(bonsai_sync.KEY,"{}"))
    if (not isinstance(delta, dict) or state.get("source") != [document, key]
            or state.get("guid") != delta.get("guid") or state.get("project") != delta.get("project")):
        raise LinkError("REVIT_STALE")
    if delta.get("assignedType") or delta.get("assignedFamily") or delta.get("typeRequest"):
        labels = [delta.get(k) for k in ("assignedFamily", "assignedType")]
        if not all(isinstance(s, str) and 0 < len(s) <= 1024 and "\0" not in s for s in labels):
            raise LinkError("REVIT_STALE")
        state["assignedFamily"], state["assignedType"] = labels
        origin = delta.get("assignedSource")
        if origin is not None and (not isinstance(origin, str) or len(origin)>512 or not origin.isprintable()):
            raise LinkError("REVIT_STALE")
        state["assignedSource"] = origin
        if delta.get("typeRequest"):
            state["typeRequest"] = delta["typeRequest"]
    if delta.get("nativeId"):
        state["nativeId"] = delta["nativeId"]
    if delta.get("evaluated"):
        if delta.get("modified"):
            state.update(evaluated=delta["evaluated"], modified=True)
        else:
            state.pop("evaluated", None)
            state.pop("modified", None)
    if delta.get("category"):
        state["category"] = delta["category"]
    if delta.get("level"):
        state["level"] = [delta["storeyGuid"], delta["level"]]
    if delta.get("shape"):
        state.update({k:delta[k] for k in ("mesh","origin","shape")})
    source = link.fingerprint(revit_ifc_data.read(obj))
    if state.get("confirmedSource") != source:
        state.update(confirmed={}, confirmedSource=source)
    for v in delta["fields"]:
        name = {"instance":"Revit_Instancia","type":"Revit_Tipo"}[v["scope"]]
        state["fields"][name][v["key"]] = v["value"]
        state.setdefault("confirmed", {}).setdefault(v["scope"], {})[v["id"]] = v["raw"]
    if row.get("bonsaiCustom"):
        values = link._custom_values(row["bonsaiCustom"])
        original = state["fields"].setdefault("Lumora_Propiedades", {})
        local = state.setdefault("customSource", dict(original))
        for k,v in values.items():
            if k in delta.get("customIfc", []):
                original[k] = v
            else:
                local[k] = v
    return json.dumps(state, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
