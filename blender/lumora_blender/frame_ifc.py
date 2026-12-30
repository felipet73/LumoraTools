"""Optional physical + analytical IFC4 snapshot. The standard authoring export is separate."""

from .frame_geometry import SLAB, identity, world
from .ifc_step import aggregate, export, guid, label, real


def snapshot(m, cages=None):
    if cages:
        from .steel_continuity import validate

        validate(m["parts"], cages)
    faces = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    objects = []
    for p in m["parts"]:
        name = p["name"]
        a, b, z = p["lo"]
        c, d, h = p["hi"]
        vertices = [world(m, [x, y, v]) for v in (z, h) for x, y in ((a, b), (c, b), (c, d), (a, d))]
        members = [q for q in m["bars"] if q["name"] == name]
        props = {"Estado": "Preliminar", "FcMPa": p.get("fc", 28.0), "Barras": len(members)}
        item_faces = faces
        if p["kind"] == "IfcWall":
            props["ModeloAnalitico"] = "Muro equivalente centrado · Timoshenko"
            if p.get("openings"):
                from .cad_openings import cut_segment

                dx, dy, dz = p["size"]
                mesh, item_faces = cut_segment(max(dx, dy), min(dx, dy), dz, p["openings"])
                vertices = [
                    world(
                        m, (a + x, (b + d) / 2 + y, z + v) if dx >= dy else ((a + c) / 2 - y, b + x, z + v)
                    )
                    for x, y, v in mesh
                ]
                props.update(
                    ModeloAnalitico="Referencia bruta · revisar MEF", VanosPasantes=len(p["openings"])
                )
        if p.get("voids"):
            from .cad_openings import cut_segment

            dx,dy,dz = p["size"]
            mesh,item_faces = cut_segment(dx,dz,dy,p["voids"])
            vertices = [world(m,(a+x,b+v,(z+h)/2-y)) for x,y,v in mesh]
        if p.get("shell"):
            props.update(ModeloAnalitico="Láminas independientes · primer orden",
                         Laminas=sum(cell["name"]==name for cell in m["shells"]))
        if p.get("sourceId"):
            props["SourceGlobalId"] = p["sourceId"]
        if members:
            props["AreaTributariaM2"] = sum(bar["area"] for bar in members)
            for key in members[0]["envelope"]:
                env = max(
                    (v for bar in members for v in bar["envelope"][key].values()),
                    key=lambda v: abs(v["value"]),
                )
                props[key + ("KN" if key in ("N", "Vy", "Vz") else "KNm")] = env["value"]
                props[key + "Caso"] = env["case"]
        elif p["kind"] == SLAB:
            props["AreaM2"] = m["slabs"][name]["area"]
        level = p.get("storey") or f"Cota {p.get('level', z):.2f}"
        objects.append(
            dict(
                name=name,
                ifc_class=p["kind"],
                frameId=identity("solid", p.get("sourceId") or name),
                storey=level,
                material="Hormigón",
                vertices=vertices,
                faces=item_faces,
                properties=props,
            )
        )
    return export(
        dict(objects=objects, project="Lumora · Pórtico preliminar"),
        analysis=dict(m, reinforcement=cages or {}),
    )


def write(step, project, ctx, m, products):
    add = step.add
    place = step.placement()
    physical = {p["name"]: ref for p, ref, *_ in products}

    def point(xyz):
        return add("IfcCartesianPoint", aggregate(map(real, world(m, xyz))))

    def representation(name, item):
        topology = add("IfcTopologyRepresentation", ctx, "'Reference'", label(name), aggregate([item]))
        return add("IfcProductDefinitionShape", "$", "$", aggregate([topology]))

    def assign(group, items):
        if items:
            add("IfcRelAssignsToGroup", guid(), "$", "$", "$", aggregate(items), "$", group)

    def link(name, ref):
        add("IfcRelAssignsToProduct", guid(), "$", "$", "$", aggregate([ref]), "$", physical[name])

    def action(ref, load, group, curve=False, reply=False):
        args = [guid(), "$", "$", "$", "$", "$", "$", load, ".GLOBAL_COORDS."]
        if curve:
            act = add("IfcStructuralCurveAction", *args, ".F.", ".TRUE_LENGTH.", ".POLYGONAL.")
        elif reply:
            act = add("IfcStructuralPointReaction", *args)
        else:
            act = add("IfcStructuralPointAction", *args, ".F.")
        add("IfcRelConnectsStructuralActivity", guid(), "$", "$", "$", ref, act)
        group.append(act)

    def point_load(force, moment):
        return add(
            "IfcStructuralLoadSingleForce",
            "$",
            *[real(1000 * x) for x in world(m, force) + world(m, moment)],
        )

    refs = []
    vertices = []
    members = []
    for i, n in enumerate(m["nodes"]):
        vertex = add("IfcVertexPoint", point(n["xyz"]))
        vertices.append(vertex)
        bc = "$"
        if n["support"]:
            fixed = "IFCBOOLEAN(.T.)"
            rot = fixed if n["support"] == "FIXED" else "IFCBOOLEAN(.F.)"
            bc = add("IfcBoundaryNodeCondition", label(n["support"]), fixed, fixed, fixed, rot, rot, rot)
        node = add(
            "IfcStructuralPointConnection",
            guid(n["id"]),
            "$",
            label(f"N{i + 1}"),
            "$",
            "$",
            place,
            representation("Vertex", vertex),
            bc,
            "$",
        )
        if n.get("footing"):
            link(n["footing"], node)
        refs.append(node)
    for idx, b in enumerate(m["bars"]):
        i, j = b["i"], b["j"]
        edge = add("IfcEdge", vertices[i], vertices[j])
        axis = world(m, [-1.0, 0.0, 0.0] if b["axis"] == 2 else [0.0, 0.0, 1.0])
        orient = add("IfcDirection", aggregate(map(real, axis)))
        ref = add(
            "IfcStructuralCurveMember",
            guid(b["id"]),
            "$",
            label(f"B{idx + 1} · " + b["name"]),
            "$",
            "$",
            place,
            representation("Edge", edge),
            ".RIGID_JOINED_MEMBER.",
            orient,
        )
        link(b["name"], ref)
        for end in (i, j):
            add("IfcRelConnectsStructuralMember", guid(), "$", "$", "$", ref, refs[end], "$", "$", "$", "$")
        step.pset(
            ref,
            "Lumora_Seccion",
            dict(
                bM=b["b"],
                hM=b["h"],
                FcMPa=b["fc"],
                AreaTributariaM2=b["area"],
                InerciaRelativa=m["result"]["columnFactor" if b["axis"] == 2 else "beamFactor"],
            ),
        )
        members.append(ref)
    gravity = {}
    for index, cell in enumerate(m.get("shells",[]),1):
        loop = add("IfcPolyLoop",aggregate(point(m["nodes"][j]["xyz"]) for j in cell["nodes"]))
        bound = add("IfcFaceOuterBound",loop,".T.")
        face = add("IfcFace",aggregate([bound]))
        ref = add("IfcStructuralSurfaceMember",guid(cell["id"]),"$",label(f"L{index} · "+cell["name"]),
                  "$","$",place,representation("Face",face),".SHELL.",real(cell["t"]))
        link(cell["name"],ref)
        members.append(ref)
        step.pset(ref,"Lumora_Lamina",dict(PlanoUV=cell.get("plane","XY"),FcMPa=cell["fc"]))
        for i in cell["nodes"]:
            add("IfcRelConnectsStructuralMember",guid(),"$","$","$",ref,refs[i],"$","$","$","$")
            for k,load in enumerate(cell["loads"]):
                gravity[i,k] = gravity.get((i,k),0.)+load*cell["dx"]*cell["dy"]/4
    cases = []
    results = []
    for k, case in enumerate(m["result"]["basis"]):
        loads = []
        replies = []
        for b, ref in zip(m["bars"], members):
            if k >= 5:
                continue
            pairs = []
            for left, right, q in b["intervals"]:
                for x, value in [(left, q[0][k]), (right, q[1][k])]:
                    if not pairs or pairs[-1] != (x, value):
                        pairs.append((x, value))
            if any(val for _, val in pairs):
                values = [
                    add("IfcStructuralLoadLinearForce", "$", "0.", "0.", real(-1000 * val), "$", "$", "$")
                    for _, val in pairs
                ]
                config = add(
                    "IfcStructuralLoadConfiguration",
                    "$",
                    aggregate(values),
                    aggregate("(" + real(x) + ")" for x, _ in pairs),
                )
                action(ref, config, loads, curve=True)
            if k == 0 and b["axis"] == 2 and b["top"] and b["extra"]:
                action(refs[b["j"]], point_load([0, 0, -b["extra"]], [0] * 3), loads)
        for i,(n, ref) in enumerate(zip(m["nodes"], refs)):
            downward = gravity.get((i,k),0.) + (n.get("wallGravity",0.) if k == 0 else 0.)
            if downward:
                action(ref,point_load([0,0,-downward],[0]*3),loads)
            key, dof = ("earthquake", k - 5) if k < 7 else ("wind", k - 7)
            if k >= 5 and n[key][dof]:
                vector = [0.0, 0.0, 0.0]
                vector[dof] = n[key][dof]
                action(ref, point_load(vector, [0] * 3), loads)
            if n["support"]:
                values = [row[k] for row in n["reactions"]]
                if any(values):
                    action(ref, point_load(values[:3], values[3:]), replies, reply=True)
        if not loads:
            continue
        source = (
            ".WIND_W."
            if k >= 7
            else ".EARTHQUAKE_E."
            if k >= 5
            else ".DEAD_LOAD_G."
            if not k
            else ".LIVE_LOAD_Q."
            if k <= 2
            else ".NOTDEFINED."
        )
        kind = ".EXTRAORDINARY_A." if k in (5, 6) else ".PERMANENT_G." if not k else ".VARIABLE_Q."
        group = add(
            "IfcStructuralLoadCase",
            guid(),
            "$",
            label(case),
            "$",
            "$",
            ".LOAD_CASE.",
            kind,
            source,
            "1.",
            "$",
            "$",
        )
        assign(group, loads)
        cases.append(group)
        if replies:
            result = add(
                "IfcStructuralResultGroup",
                guid(),
                "$",
                label("Reacciones " + case),
                "$",
                "$",
                ".FIRST_ORDER_THEORY.",
                group,
                ".T.",
            )
            assign(result, replies)
            results.append(result)
    frame = add(
        "IfcStructuralAnalysisModel",
        guid(),
        "$",
        label("Lumora · Análisis preliminar"),
        "$",
        "$",
        ".LOADING_3D.",
        "$",
        aggregate(cases) if cases else "$",
        aggregate(results) if results else "$",
        place,
    )
    assign(frame, refs + members)
    step.pset(
        frame,
        "Lumora_Analisis",
        {"DiafragmaRigido": m["result"]["rigid"], "Unidades": "N, m", "Metodo": "Lineal de primer orden"},
    )
    add("IfcRelDeclares", guid(), "$", "$", "$", project, aggregate([frame]))


def write_bars(step, ctx, m, products):
    """Aggregate each distinct bar into its physical host, in host coordinates."""
    from math import dist, pi

    from .reinforcement import paths

    cages = m.get("reinforcement")
    if not cages:
        return
    from . import joint_catalog, steel_checks
    verified = {}
    if m.get("jointLibrary"):
        verification = steel_checks.audit(m, cages)["jointReview"]
        verified = {g["group"]: g for g in verification["groups"]}
    add = step.add
    material = add("IfcMaterial", label("Acero de refuerzo"), "$", "$")
    all_bars = []
    shapes = {}
    origin = add("IfcCartesianPoint", "(0.,0.,0.)")
    axes = add("IfcAxis2Placement3D", origin, "$", "$")
    transform = add("IfcCartesianTransformationOperator3D", "$", "$", origin, "$", "$")

    def shape_for(loop, d, pts):
        # Repeated hoops and mat bars share a local body, never a placement
        # or host. Quantize only the lookup key to one nanometre.
        key = (loop, d, tuple(tuple(round(v - u, 9) for v, u in zip(pt, pts[0])) for pt in pts))
        if key not in shapes:
            if loop:
                solid = ring_mesh(step, pts[:4], pts[0], d / 2000)
                kind = "Tessellation"
            else:
                points = [
                    add("IfcCartesianPoint", aggregate(real(v - u) for v, u in zip(pt, pts[0])))
                    for pt in pts
                ]
                spine = add("IfcPolyline", aggregate(points))
                solid = add("IfcSweptDiskSolid", spine, real(d / 2000), "$", "$", "$")
                kind = "AdvancedSweptSolid"
            body = add("IfcShapeRepresentation", ctx, "'Body'", label(kind), aggregate([solid]))
            shapes[key] = add("IfcRepresentationMap", axes, body)
        mapped = add("IfcMappedItem", shapes[key], transform)
        rep = add("IfcShapeRepresentation", ctx, "'Body'", "'MappedRepresentation'", aggregate([mapped]))
        return add("IfcProductDefinitionShape", "$", "$", aggregate([rep]))

    for item, host, place, offset in products:
        cage = cages.get(item["name"])
        if not cage:
            continue
        bars = []
        for i, (role, d, pts) in enumerate(paths(cage, m["basis"]), 1):
            loop = role == "Estribo" and not cage["lifts"]
            if loop:
                pts = pts + [pts[0]]
            shape = shape_for(loop, d, pts)
            start = tuple(v - u for v, u in zip(pts[0], offset))
            length = sum(dist(a, b) for a, b in zip(pts, pts[1:]))
            name = label(f"{role} Ø{d} · {item['name']} · {i}")
            bars.append(
                add(
                    "IfcReinforcingBar",
                    guid(identity("rebar", item["frameId"], i)),
                    "$",
                    name,
                    label("Longitud medida al eje modelado"),
                    "$",
                    step.placement(place, start),
                    shape,
                    label(str(i)),
                    "$",
                    real(d / 1000),
                    real(pi * (d / 2000) ** 2),
                    real(length),
                    ".LIGATURE." if role.startswith(("Estribo", "Amarre")) else ".MAIN.",
                    "$",
                )
            )
        hardware = []
        if cage.get("devices"):
            from .steel_joints import device_paths

            for i, (role, diameter, pts, db) in enumerate(device_paths(cage, m["basis"]), 1):
                start = tuple(v - u for v, u in zip(pts[0], offset))
                length = dist(*pts)
                hardware.append(add(
                    "IfcMechanicalFastener", guid(identity("hardware", item["frameId"], i)), "$",
                    label(f"{role} Ø{diameter} · {item['name']} · {i}"),
                    label("Envolvente preliminar. Confirmar producto y montaje."), label(role),
                    step.placement(place, start), shape_for(False, diameter, pts), label(str(i)),
                    real(db / 1000), real(length), ".USERDEFINED.",
                ))
                step.pset(hardware[-1], "Lumora_Dispositivo", dict(
                    DiametroExteriorMM=diameter, BarraMM=db, LargoMM=length * 1000, Estado="Por verificar",
                    **joint_catalog.ifc_properties(verified, role, db, diameter, length * 1000),
                ))
        add("IfcRelAggregates", guid(), "$", "$", "$", host, aggregate(bars + hardware))
        if cage.get("fem"):
            ties = sum(r.startswith("Estribo") for r, _, _ in cage["paths"])
            step.pset(
                host,
                "Lumora_Armado",
                dict(
                    Tipo="Muro MEF preliminar",
                    Barras=len(bars) - ties,
                    Estribos=ties,
                    RecubrimientoMM=cage["cover"],
                    Acoples=len(cage["spec"]["beams"]),
                    BordeMM=cage["spec"]["edge"],
                ),
            )
            all_bars.extend(bars)
            continue
        step.pset(
            host,
            "Lumora_Armado",
            {
                "RecubrimientoMM": cage["cover"],
                "Estribos": len(cage["stations"]) + 2 * len(cage.get("levels", [])),
                "Tipo": cage["kind"],
                "Barras": len(cage["pieces"]) if "pieces" in cage else
                    len(cage["bars"]) + cage.get("splices", 0) + len(cage.get("horizontal", [])),
                "Empalmes": cage.get("splices", 0),
                "Amarres": len(cage.get("crosses", [])) * len(cage["stations"]),
                "Arranques": len(cage["bars"])
                if cage["kind"] == "Columna" and cage["options"]["starters"]
                else 0,
                "PasoCentralMM": cage["middle"],
            },
        )
        if "pieces" in cage:
            run = cage["options"]["stack"]
            step.pset(host, "Lumora_Continuidad", {
                "Linea": " → ".join(run["names"]),
                "BarrasEnSeccion": len(cage["bars"]),
                "PiezasConInicioAqui": len(cage["pieces"]),
                "LargoComercialMM": run["stock"],
                ("AcopladoresDesdeBaseMM" if "coupler" in cage["options"].get("joint", {})
                 else "TraslapesDesdeBaseMM"): " / ".join(
                    f"{'AB'[k]} · {at}–{at+lap}" for n, k, at, lap in run["cuts"] if n == cage["name"]
                ) or "Sin unión en este tramo",
            })
        all_bars.extend(bars)
    if all_bars:
        add("IfcRelAssociatesMaterial", guid(), "$", "$", "$", aggregate(all_bars), material)


def ring_mesh(step, vertices, origin, radius):
    import numpy as np

    points = np.array(vertices) - origin
    x = points[1] - points[0]
    y = points[3] - points[0]
    x /= np.linalg.norm(x)
    y /= np.linalg.norm(y)
    normal = np.cross(x, y)
    n = 12
    angles = np.arange(n)[:, None] * 2 * np.pi / n
    coords = []
    faces = []
    for i, radial in enumerate((-x - y, x - y, x + y, -x + y)):
        circle = points[i] + radius * (np.cos(angles) * radial + np.sin(angles) * normal)
        coords.extend(aggregate(map(real, p)) for p in circle)
        for k in range(n):
            a = i * n + k + 1
            b = i * n + (k + 1) % n + 1
            c = (i + 1) % 4 * n + k + 1
            d = (i + 1) % 4 * n + (k + 1) % n + 1
            faces.extend((f"({a},{c},{d})", f"({a},{d},{b})"))
    pts = step.add("IfcCartesianPointList3D", aggregate(coords))
    return step.add("IfcTriangulatedFaceSet", pts, "$", ".T.", aggregate(faces), "$")
