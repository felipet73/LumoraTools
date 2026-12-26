"""Project evidence for direct cap anchors. Forces in kN, areas in mm².

The reviewed dossier supplies project-specific data, never a verdict.
Keep local NEC envelope tests separate from simultaneous pile reactions.
"""

from math import ceil, pi, sqrt, isclose
import json
import numpy as np

from . import (
    metal_jacket_cycles as jackets,
    metal_cap_cloud as cloud,
    metal_cap_faces as nodal,
    metal_cyclic as cycles,
    metal_cycle_sources as sources,
)
from .frame_geometry import identity
from .frame_exchange import encode
from .metal_anchor_transfer import RODS

SCHEMA = "lumora.cap-verification/1"
KEY = "_lumora_cap_proof"
MAX_BYTES = 2_000_000


def signature(layout, ref, o):
    # JSON round-trips between the browser and Blender turn 1.0 into 1.
    model = encode(
        [layout, ref, o["fc"], o["cageFy"], o["cover"], o["grout"], layout.get("pileDiameter", o["pileD"])]
    )
    return identity(SCHEMA, encode(json.loads(model, parse_int=float)))


def hardware(g):
    d = g["diameter"]
    pitch = next((t for inch, t in RODS if abs(inch * 25.4 - d) < 1e-5), None)
    return dict(
        diameterMM=d, embedMM=g["depth"] + g["breakout"]["penetration"], grade="F1554-55", threadTPI=pitch
    )


def template(g, ref, o, pid=None):
    if g.get("breakout", {}).get("mode") != "CAP":
        raise ValueError("Elige la conexión directa al encepado.")
    project = cycles.label(o["cycleProject"].strip())
    sample = dict(
        **hardware(g),
        product="",
        lot="",
        protocol="",
        report="",
        freeMM=None,
        designKN=None,
        residualKN=None,
        slipMM=None,
        slipLimitMM=None,
        demand=[dict(cycles=None, minKN=None, maxKN=None)],
        test=[dict(cycles=None, minKN=None, maxKN=None)],
    )
    return dict(
        schema=SCHEMA,
        jackets=jackets.template(),
        project=project,
        projectId=pid,
        geometry=signature(g, ref, o),
        soil=dict(
            report="",
            cyclicBasis="",
            efficiency=None,
            authorized=False,
            blockDesignKN=None,
            blockServiceKN=None,
            profiles={"A": [dict(thicknessM=None, designKPa=None, serviceKPa=None, retention=None)]},
        ),
        nodeReport="",
        piles=[dict(profile="A", faceMM2=None, developedMM=None, pileFcMPa=None) for _ in g["piles"]],
        supports={
            name: dict(
                anchorFaceMM2=[None] * len(g["supports"][name]["anchors"]),
                jointFaceMM2=None,
                cycle=dict(
                    source="file",
                    headMM=g["breakout"]["head"],
                    penetrationMM=g["breakout"]["penetration"],
                    fcMPa=o["fc"],
                    qualification="",
                    requiredProtocol="",
                    demandSource="",
                    bolt=sample.copy(),
                ),
            )
            for name in ref
        },
    )


def read(raw):
    try:
        if len(raw.encode("utf8")) > MAX_BYTES:
            raise ValueError("El expediente supera 2 MB.")
        doc = json.loads(raw, object_pairs_hook=cycles.unique)
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
            raise ValueError("Formato de expediente incorrecto.")
        encode(doc)  # Reject non-finite values, including collapsed exponents.
        return doc
    except (TypeError, AttributeError, RecursionError, json.JSONDecodeError) as e:
        raise ValueError("Revisa el JSON del expediente.") from e


def fields(v, expected):
    if not isinstance(v, dict) or set(v) != set(expected):
        raise ValueError("Campos incompletos o desconocidos en el expediente de cimentación.")


def optional(v, hi=1e8):
    if v is not None:
        cycles.number(v, 1e-8, hi)


def validate(doc, g, ref, o, pid=None):
    base = template(g, ref, o, pid)
    if "jackets" in doc:
        jackets.validate(doc["jackets"], ref)
    else:
        base.pop("jackets")
    fields(doc, set(base) | ({"cloud"} if "cloud" in doc else set()))
    if doc["schema"] != SCHEMA or doc["project"] != base["project"] or doc["geometry"] != base["geometry"]:
        raise ValueError(
            "El expediente corresponde a otro proyecto o geometría. Exporta una plantilla actual."
        )
    if doc["projectId"] is not None and sources.uid(doc["projectId"]) != pid:
        raise ValueError("El identificador del proyecto no coincide.")
    if doc["nodeReport"] != "":
        cycles.label(doc["nodeReport"])
    soil = doc["soil"]
    fields(soil, base["soil"])
    if type(soil["authorized"]) is not bool:
        raise ValueError("Confirma la autorización de tracción.")
    for k in ("report", "cyclicBasis"):
        if soil[k] != "":
            cycles.label(soil[k])
    optional(soil["efficiency"], 1)
    for key in ("blockDesignKN", "blockServiceKN"):
        optional(soil[key])
    profiles = soil["profiles"]
    if not isinstance(profiles, dict) or not 1 <= len(profiles) <= 80:
        raise ValueError("Indica perfiles de suelo.")
    for code, layers in profiles.items():
        cycles.label(code)
        if not isinstance(layers, list) or not 1 <= len(layers) <= 100:
            raise ValueError("Revisa los estratos.")
        for layer in layers:
            fields(layer, base["soil"]["profiles"]["A"][0])
            optional(layer["thicknessM"], 100)
            for k in ("designKPa", "serviceKPa", "retention"):
                if layer[k] is not None:
                    cycles.number(layer[k], 0, 1 if k == "retention" else 1e5)
    if not isinstance(doc["piles"], list) or len(doc["piles"]) != len(g["piles"]):
        raise ValueError("La cantidad de pilotes cambió.")
    for v in doc["piles"]:
        fields(v, base["piles"][0])
        if cycles.label(v["profile"]) not in profiles:
            raise ValueError("Perfil de suelo no definido.")
        optional(v["faceMM2"])
        optional(v["developedMM"], 100000)
        if v["pileFcMPa"] is not None:
            cycles.number(v["pileFcMPa"], 17, 55)
    fields(doc["supports"], ref)
    for name, v in doc["supports"].items():
        sample = base["supports"][name]
        fields(v, sample)
        optional(v["jointFaceMM2"])
        if not isinstance(v["anchorFaceMM2"], list) or len(v["anchorFaceMM2"]) != len(
            sample["anchorFaceMM2"]
        ):
            raise ValueError("Indica un área por anclaje.")
        for area in v["anchorFaceMM2"]:
            optional(area)
        c = v["cycle"]
        fields(c, sample["cycle"])
        if c["source"] not in ("project", "file"):
            raise ValueError("Origen de ensayo no reconocido.")
        for key in ("headMM", "penetrationMM", "fcMPa"):
            optional(c[key])
        if not isinstance(c["bolt"], dict):
            raise ValueError("Revisa la ficha del perno.")
        if c["qualification"] != "":
            cycles.label(c["qualification"])
            if c["source"] == "file":
                file_record(c, doc, name)
    cloud.resolve(doc, pid)
    return doc


def file_record(c, doc, name):
    row = dict(
        detail=doc["geometry"],
        protocol={"bolt": c["requiredProtocol"]},
        demandSource=c["demandSource"],
        bolt=c["bolt"],
        sleeve=None,
    )
    data = dict(schema=cycles.SCHEMA, project=doc["project"], supports={name: row})
    entries = cycles.parse(encode(data), doc["project"])
    if sources.project_id(entries) not in (None, doc["projectId"]):
        raise ValueError("La ficha del perno pertenece a otro proyecto.")
    return entries[name]


def integrate(layers, d):
    """Use supplied unit shaft resistances. No toe, pile weight or soil wedge credit."""
    if any(None in layer.values() for layer in layers):
        return None
    length = sum(x["thicknessM"] for x in layers)
    if length > 100:
        raise ValueError("La longitud del perfil supera 100 m.")

    def capacity(k):
        return pi * d / 1000 * sum(x["thicknessM"] * x[k] * x["retention"] for x in layers)

    return dict(lengthM=length, designKN=capacity("designKPa"), serviceKN=capacity("serviceKPa"))


def ratio(demand, capacity):
    return float(demand / capacity) if capacity else None


def maximum(values):
    return max((v for v in values if v is not None), default=None)


def geotech(doc, r, o, reactions, labels):
    soil = doc["soil"] if doc else {}
    issues = []
    profiles = {k: integrate(v, r["pileD"]) for k, v in soil.get("profiles", {}).items()}
    eta = soil.get("efficiency")
    if not soil.get("report") or not soil.get("cyclicBasis"):
        issues.append("Faltan informe geotécnico y justificación de la reducción cíclica.")
    if not eta or not o["pileEfficiency"]:
        issues.append("Indicar eficiencia en el informe y en el modelo.")
    if not o["pileTie"] or not soil.get("authorized"):
        issues.append("Tracción sin habilitar en el proyecto y el informe.")
    if not o["pileLength"]:
        issues.append("Definir longitud de pilote en Blender.")
    if eta and o["pileEfficiency"]:
        eta = min(eta, o["pileEfficiency"])
    capacity = []
    for i in range(len(r["layout"]["piles"])):
        data = profiles.get(doc["piles"][i]["profile"]) if doc else None
        if not data:
            issues.append(f"P{i + 1} · estratos incompletos.")
        elif o["pileLength"] and abs(data["lengthM"] - o["pileLength"]) > 1e-4:
            issues.append(f"P{i + 1} · los estratos no cubren la longitud del modelo.")
            data = None
        capacity.append(data)
    parts = {}
    for title, key, sl in (
        ("design", "pileT", slice(0, r["cases"])),
        ("service", "pileTs", slice(r["cases"], None)),
    ):
        t = np.maximum(-reactions[sl, :, 2] / 1000, 0)
        cases = labels[sl]
        entries = []
        for j, data in enumerate(capacity):
            idx = int(t[:, j].argmax())
            high = float(t[idx, j])
            raw = data[title + "KN"] if data else None
            limit = min(raw, o[key]) * eta if data and eta and o[key] else None
            if high > 1e-6 and not limit:
                issues.append(
                    f"P{j + 1} · falta resistencia positiva de "
                    + ("diseño." if title == "design" else "servicio.")
                )
            entries.append(
                dict(
                    pile=j + 1,
                    peakKN=high,
                    case=cases[idx],
                    shaftKN=raw,
                    requiredKN=ratio(high, eta),
                    capacityKN=limit,
                    ratio=ratio(high, limit),
                )
            )
        total = t.sum(1)
        k = int(total.argmax())
        block = soil.get("block" + title.title() + "KN")
        if title == "design":
            block = min(block, o["blockT"]) if block and o["blockT"] else None
        if total[k] > 1e-6 and not block:
            issues.append(
                "Falta capacidad de tracción del bloque en "
                + ("diseño." if title == "design" else "servicio.")
            )
        br = ratio(total[k], block)
        parts[title] = dict(
            piles=entries,
            blockKN=block,
            totalKN=float(total[k]),
            case=cases[k],
            blockRatio=br,
            peak=maximum([br, *[v["ratio"] for v in entries]]),
        )
    # Recheck the concurrent linear interaction with each reduced shaft limit.
    interactions = []
    for title, suffix, sl in (
        ("design", "", slice(0, r["cases"])),
        ("service", "s", slice(r["cases"], None)),
    ):
        part = parts[title]
        data = reactions[sl] / 1000
        h = np.linalg.norm(data[:, :, :2], axis=2)
        pos = np.maximum(data[:, :, 2], 0)
        neg = np.maximum(-data[:, :, 2], 0)
        caps = [v["capacityKN"] for v in part["piles"]]
        if (
            eta
            and o["pileC" + suffix]
            and o["pileV" + suffix]
            and all(cap or not t.any() for cap, t in zip(caps, neg.T))
        ):
            util = (pos / o["pileC" + suffix] + h / o["pileV" + suffix]) / eta + neg / np.array(
                [c or 1 for c in caps]
            )
            i, j = map(int, np.unravel_index(util.argmax(), util.shape))
            part["interaction"] = dict(ratio=float(util[i, j]), pile=j + 1, case=labels[sl][i])
            interactions.append(float(util[i, j]))
        if title == "design" and o["blockC"] and o["blockV"] and (part["blockKN"] or not neg.any()):
            util = pos.sum(1) / o["blockC"] + h.sum(1) / o["blockV"] + neg.sum(1) / (part["blockKN"] or 1)
            i = int(util.argmax())
            part["blockInteraction"] = dict(ratio=float(util[i]), case=labels[sl][i])
            interactions.append(float(util[i]))
    if len(interactions) != 3:
        issues.append("Falta comprobar interacción axial y lateral con las capacidades reducidas.")
    peak = maximum(
        [*interactions, parts["design"]["peak"], parts["service"]["peak"], r["metrics"]["pilePeak"]]
    )
    if peak is not None and peak > 1:
        issues.append("Resistencia de pilote o bloque excedida.")
    return dict(issues=issues, peak=peak, efficiency=eta, **parts)


def node_forces(pairs, compression, external, labels):
    """Largest compressed incident member or loaded face at each truss node.
    Member forces are kN, external forces N. Do not sum peaks across cases.
    """
    load = np.linalg.norm(external, axis=2) / 1000
    for end in (0, 1):
        np.maximum.at(load.T, pairs[:, end], compression.T)
    return [(float(load[k, i]), labels[k]) for i, k in enumerate(load.argmax(0))]


def face(peak, provided, limit, fc):
    # ACI 318-14 23.9, conservatively use multi-tie CTT nodes throughout.
    # Effective face normal to compression must come from the reviewed STM.
    force, case = peak
    required = force * 1000 / (0.75 * 0.85 * 0.60 * fc)
    area = provided if provided and provided <= limit else None
    return dict(
        demandKN=force,
        case=case,
        requiredMM2=required,
        maxMM2=limit,
        areaMM2=area,
        ratio=ratio(required, area),
        outside=bool(provided and provided > limit or required > limit),
    )


def footprints(nodes, d, dist, free):
    """Trial annuli on an extended nodal plane, never added to head bearing.

    Use distinct diameters for the required areas. Check every pair and
    every edge, including larger areas actually supplied by the project.
    """

    def radius(area):
        return sqrt(area / pi + (d / 2) ** 2)

    proposed = np.array([2.5 * ceil(2 * radius(n["requiredMM2"]) / 5) for n in nodes])
    # Keep room for the required area even if the reviewed face is smaller.
    trial = np.maximum(proposed, [radius(n["areaMM2"] or 0) for n in nodes])
    for j, n in enumerate(nodes):
        half = min(free[j], dist[j].min() / 2)
        symmetric = radius(n["requiredMM2"]) > half
        available = max(0, min(free[j], (dist[j] - trial).min()))
        limit = pi * max(0, available**2 - (d / 2) ** 2)
        n.update(
            symmetricExcess=bool(symmetric),
            proposedMM=float(proposed[j] * 2),
            maxMM2=float(limit),
            outside=bool(n["outside"] or trial[j] > available + 1e-6),
        )
        if n["outside"]:
            n.update(areaMM2=None, ratio=None)


def controls(nodes):
    return dict(
        symmetricExcess=sum(bool(n.get("symmetricExcess")) for n in nodes),
        peak=maximum(n["ratio"] for n in nodes),
        pending=sum(n["ratio"] is None for n in nodes),
        failed=sum(n["outside"] or (n["ratio"] or 0) > 1 for n in nodes),
    )


def anchor_cycle(name, entry, doc, g, o, anchors, seat):
    # The ordered project history must cover all rods, including isolated
    # local NEC tests. A static envelope never supplies a cycle count.
    t = anchors[:, :, 2] / 1000
    v = np.linalg.norm(anchors[:, :, :2], axis=2) / 1000
    high = float(t.max())
    low = float(t.min())
    q = entry.get("cycle", {})
    out = dict(
        peakKN=high,
        minimumKN=low,
        shearKN=float(v.max()),
        anchor=int(np.unravel_index(t.argmax(), t.shape)[1]) + 1,
        requiredFreeMM=8 * g["diameter"],
        ratio=None,
    )
    if q.get("missing"):
        return dict(**out, issues=["Evidencia incompleta · " + ", ".join(q["missing"])])
    if not q.get("qualification"):
        return dict(**out, issues=["Falta calificación del anclaje embebido y su historial."])
    if q["source"] == "project":
        record = o.get("cycleRecords", {}).get(name, {})
    else:
        record = file_record(q, doc, name)
    sample = record.get("bolt")
    expected = hardware(g)
    audit = cycles.evaluate(
        sample, expected, record.get("protocol", {}).get("bolt"), high, low, expected["embedMM"] + seat
    )
    issues = audit["issues"]
    if sample and q["source"] == "project":
        # The old pedestal signature cannot qualify this cap connection.
        # Require a reviewed dossier explicitly identifying the imported lot.
        if not record.get("demandSource") or not all(
            q["bolt"].get(k) == sample.get(k) for k in ("product", "lot", "report", "protocol")
        ):
            issues.append("Reconfirmar producto, lote, informe y protocolo del proyecto para este encepado.")
    for key, value in (
        ("headMM", g["breakout"]["head"]),
        ("penetrationMM", g["breakout"]["penetration"]),
        ("fcMPa", o["fc"]),
    ):
        if not q[key] or not isclose(q[key], value, abs_tol=1e-5):
            issues.append("Detalle ensayado incompatible · " + key)
    if out["shearKN"] > 1e-6:
        issues.append("Se requiere calificación cíclica combinada de tracción y cortante.")
    out["ratio"] = maximum([audit.get("utilization"), audit.get("slipRatio")])
    out.update(
        issues=issues,
        blocks=audit.get("blocks"),
        demandCycles=audit.get("demandCycles"),
        testCycles=audit.get("testedCycles"),
        failed=audit.get("failed", []),
        slipRatio=audit.get("slipRatio"),
    )
    return out


def run(r, o, paths, local, reactions, labels):
    g = r["layout"]
    doc = o.get("layoutProof")
    stale = False
    if doc:
        try:
            validate(doc, g, r["ref"], o, o.get("layoutPid"))
            doc = cloud.resolve(doc, o.get("layoutPid"))
        except (ValueError, KeyError, TypeError, IndexError):
            stale = True
            doc = None
    geo = geotech(doc, r, o, reactions, labels)
    nodes = r["graph"].pop("nodeForces")
    members, external, cases = r["graph"].pop("nodeSections")
    fc = o["fc"]
    cap = g["cap"]
    coverage = max(75, o["cover"])
    penetration = g["breakout"]["penetration"]
    head_height = min(penetration / 2, cap[4] - penetration - coverage)
    report = bool(doc and doc["nodeReport"])
    cursor = 0
    supports = {}
    all_faces = []
    for name, ref in r["ref"].items():
        s = g["supports"][name]
        record = doc["supports"][name] if doc else {}
        cycle = anchor_cycle(name, record, doc, g, o, paths[name]["loads"], g["thickness"] + o["grout"])
        bolts = np.array(s["anchors"], float)
        locations = bolts + ref["xy"] - cap[:2]
        dist = np.linalg.norm(bolts[:, None] - bolts[None, :], axis=2)
        np.fill_diagonal(dist, np.inf)
        # Non-overlapping plan footprint of an extended equivalent nodal zone.
        # This is only a geometric ceiling, not an effective bearing area.
        free = (np.array(cap[2:4]) / 2 - abs(locations) - coverage).min(1)
        free = np.minimum(free, (np.array(s["size"]) / 2 - abs(bolts - s["offset"])).min(1))
        radii = free
        ceilings = pi * np.maximum(0, np.maximum(radii, 0) ** 2 - (g["diameter"] / 2) ** 2)
        jointLimit = np.prod(s["size"]) / 4
        faces = []
        for kind, loads, limits in (
            ("Anclaje", paths[name]["loads"], ceilings),
            ("Junta", paths[name]["joint"], [jointLimit] * 4),
        ):
            area = record.get("anchorFaceMM2" if kind == "Anclaje" else "jointFaceMM2") if report else None
            for j, limit in enumerate(limits):
                values = np.linalg.norm(loads[:, j], axis=1) / 1000
                k = int(values.argmax())
                peak = max(nodes[cursor], (float(values[k]), local[name][1][k]), key=lambda p: p[0])
                faces.append(
                    dict(
                        kind=kind,
                        index=j + 1,
                        **face(peak, area[j] if kind == "Anclaje" and area else area, float(limit), fc),
                    )
                )
                cursor += 1
        footprints(faces[: len(bolts)], g["diameter"], dist, free)
        joint_radius = nodal.joint_radius(s, bolts, g["diameter"])
        for i, node in enumerate(faces):
            ix = cursor - len(faces) + i
            node["fieldIndex"] = ix
            anchor = i < len(bolts)
            # First evaluate an independent equal split at the nearest bisector.
            bore = g["diameter"] / 2 if anchor else 0
            radius = max(0, min(free[i], dist[i].min() / 2)) if anchor else joint_radius
            vectors = paths[name]["loads" if anchor else "joint"][:, node["index"] - 1]
            args = (members[ix], np.vstack((external[:, ix], vectors)), cases + local[name][1], fc)
            nodal.effective(node, *args, radius, head_height if anchor else penetration / 2, bore)
            if anchor and not node["outside"]:
                # A separate variable-diameter layout, never evidence of confinement.
                trial = {}
                nodal.effective(trial, *args, node["proposedMM"] / 2, head_height, bore)
                node["trial"] = trial["computed"]
        all_faces += faces
        supports[name] = dict(nodes=faces, cycle=cycle, **controls(faces))
    piles = []
    for j, peak in enumerate(nodes[-len(g["piles"]) :]):
        entry = doc["piles"][j] if doc else {}
        area = entry.get("faceMM2") if report else None
        item = face(peak, area, pi * r["pileD"] ** 2 / 4, min(fc, entry.get("pileFcMPa") or fc))
        ix = j - len(g["piles"])
        item["fieldIndex"] = len(members) + ix
        nodal.effective(
            item,
            members[ix],
            external[:, ix],
            cases,
            min(fc, entry.get("pileFcMPa") or fc),
            r["pileD"] / 2,
            (cap[4] - penetration - coverage) / 2,
        )
        all_faces.append(item)
        starter = r["seismic"]["starters"].get(f"Pilote {j + 1}")
        # Straight bars, normal weight and uncoated. Assume no Ktr.
        # Use the required cap development as an additional minimum.
        issues = []
        available = entry.get("developedMM") if report else None
        pile_fc = entry.get("pileFcMPa")
        required = None
        if starter and pile_fc:
            required = max(
                max(c["ld"], 300, c["ld"] * sqrt(fc / pile_fc))
                for c in [starter] + ([starter["inner"]] if "inner" in starter else [])
            )
        if not required or not available or not o["pileLength"]:
            issues.append("Faltan longitud, anclaje documentado en fuste o resistencia del pilote.")
        elif available > o["pileLength"] * 1000 - coverage or available < required:
            issues.append("Desarrollo insuficiente o fuera del fuste.")
        if starter and (starter["ratio"] > 1 or starter["ld"] > cap[4] - 180):
            issues.append("Revisar acero de arranque o desarrollo en el encepado.")
        piles.append(
            dict(
                node=item,
                requiredMM=required,
                availableMM=available,
                issues=issues,
                pileFcMPa=pile_fc if report else None,
            )
        )
    transfer = nodal.audit(all_faces, r["graph"].pop("nodeBalance"), len(cases))
    summary = controls(all_faces)
    pending = sum(bool(v["cycle"]["issues"]) for v in supports.values())
    conditions = []
    if transfer["failed"] or transfer["imbalance"]:
        conditions.append("Revisar equilibrio y esfuerzos normales en las caras nodales.")
    if stale:
        conditions.append("Expediente desactualizado o de otro proyecto. Reimportar la evidencia.")
    if geo["issues"]:
        conditions.append("Revisar tracción geotécnica y factores cíclicos.")
    calculated = nodal.summary(all_faces)
    if calculated["excess"]:
        conditions.append("Revisar secciones normales insuficientes en las zonas nodales propuestas.")
    if summary["pending"] or summary["failed"]:
        conditions.append("Completar o revisar las caras nodales.")
    if any(p["issues"] for p in piles):
        conditions.append("Comprobar desarrollo en ambos lados del arranque.")
    if pending:
        conditions.append(f"Anclaje cíclico pendiente en {pending} apoyos.")
    if r["metrics"]["shallow"]:
        conditions.append("Revisar ángulos inferiores a 25° y confinamiento de nudos.")
    conditions.append(
        "Validar caras inclinadas, fisuración, anclajes y trayectoria resistente con el especialista."
    )
    r["seismic"]["conditions"].extend(conditions)
    return dict(
        geometry=signature(g, r["ref"], o),
        attached=bool(doc),
        stale=stale,
        geotech=geo,
        nodes=summary,
        computed=calculated,
        transfer=transfer,
        sources=cloud.summary(doc.get("cloud", [])) if doc else [],
        piles=piles,
        supports=supports,
        cyclicPending=pending,
        developmentPending=sum(bool(v["issues"]) for v in piles),
        status="REVISAR",
    )
