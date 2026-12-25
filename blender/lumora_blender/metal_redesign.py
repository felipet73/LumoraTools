"""Commercial connection trials. All dimensions in mm and strengths per piece in kN.

Only the objective is supplied by the assistant. The frame solver sizes the
hardware and concrete; an unresolved failure never becomes a code approval.
"""

from copy import deepcopy
from itertools import product

from . import metal_anchor_transfer as transfer, metal_cyclic as cycles, metal_cycle_compare as vendors
from .frame_exchange import encode

PARTS = ("bolt", "sleeve")
GEOMETRY = {"bolt": {"threadTPI", "embedMM", "freeMM"}, "sleeve": {"outerMM", "lengthMM", "fyMPa"}}


def _requirements(part, sample, protocol, options):
    problems, _ = vendors._trace(sample)
    cited = {c["field"] for r in sample["evidence"]["refs"] for c in r["citations"]}
    if not GEOMETRY[part] <= cited:
        problems.append(
            "Cita la rosca, el empotramiento y la longitud libre del perno."
            if part == "bolt"
            else "Cita el diámetro exterior, la longitud y la fluencia de la barra del manguito."
        )
    # Test coverage of the declared history first. The actual envelope is
    # checked again using the recomputed forces, never the previous layout.
    problems.extend(
        cycles.evaluate(sample, {}, protocol, 0, max(x["minKN"] for x in sample["demand"]))["issues"]
    )
    d = sample["diameterMM"]
    if part == "bolt":
        if sample["grade"] != "F1554-55" or not any(
            inch <= options["maxRodIn"] and abs(25.4 * inch - d) <= 1e-5 and tpi == sample["threadTPI"]
            for inch, tpi in transfer.RODS
        ):
            problems.append("Requiere F1554-55 UNC y diámetro dentro del catálogo y límite del proyecto.")
        if (
            not 8 * d
            <= sample["freeMM"]
            <= min(3000, sample["embedMM"] + options["grout"] + options["maxBasePlate"])
        ):
            problems.append("Longitud libre incompatible con 8d o el espacio disponible.")
    else:
        if d not in (20, 25, 28, 32) or sample["fyMPa"] != options["cageFy"]:
            problems.append(
                "La barra del manguito no coincide con los diámetros o la fluencia del proyecto."
            )
        if not d + 1 <= sample["outerMM"] <= 3 * d or not 2 * d <= sample["lengthMM"] <= 30 * d:
            problems.append("Envolvente del manguito fuera del dominio del generador.")
    if max(r["maxKN"] for r in sample["demand"]) <= 0:
        problems.append("Falta un extremo de tracción positivo en la demanda.")
    return problems


def _capacity(s):
    return min(s["designKN"], s["residualKN"])


def design_options(o, row):
    if not o.get("foundation") or not o.get("resizeAnchors") or not o.get("optimizeClosures"):
        raise ValueError("Activa cimentación, redimensionamiento de anclajes y optimización de cierres.")
    for key in PARTS:
        issues = _requirements(key, row[key], row["protocol"][key], o)
        if issues:
            raise ValueError(issues[0])
    if "cage" in row:
        if row["cage"] not in ("ECONOMY", "RESERVE", "FAN") or row.get("pedestal") not in (
            "MARGIN",
            "MASS",
            "DEPTH",
        ):
            raise ValueError("Falta el objetivo de la jaula o el cálculo del pedestal.")
        o = dict(o, jointCage=row["cage"], regionGoal=row["pedestal"])
    bolt, sleeve = row["bolt"], row["sleeve"]
    # Retain any stricter project limit. Never credit cyclic strength above
    # the residual or extrapolate the measured resistance to another size.
    resistance = min(_capacity(sleeve), o.get("linkResistance") or 2000)
    return dict(
        o,
        positionCoupler=False,
        customSleeve=sleeve["product"],
        customBar=str(int(sleeve["diameterMM"])),
        customOuter=sleeve["outerMM"],
        customLength=sleeve["lengthMM"],
        stretchLength=bolt["freeMM"],
        linkResistance=resistance,
        vendor=dict(
            strategy=row["redesign"],
            diameterMM=bolt["diameterMM"],
            embedMM=bolt["embedMM"],
            capacityKN=_capacity(bolt),
            limitKN=max(x["maxKN"] for x in bolt["demand"]),
            closureKN=max(x["maxKN"] for x in sleeve["demand"]),
        ),
    )


def _record(patch):
    part = patch["component"]
    row = dict(
        detail="trial",
        protocol={part: patch["requiredProtocol"]},
        demandSource=patch["demandSource"],
        bolt=None,
        sleeve=None,
    )
    row[part] = dict(patch["record"], demandSource=row["demandSource"])
    return cycles.parse(encode(dict(schema=cycles.SCHEMA, project="trial", supports={"x": row})), "trial")[
        "x"
    ]


def plan(bases, project, records, changes, o):
    """Cover every local pair without a Cartesian explosion across supports."""
    groups = vendors.compare(bases, project, records, changes)
    schedule = {}
    rejected = []
    blocked = []
    items = [_record(c) for c in changes]
    errors = [
        _requirements(c["component"], r[c["component"]], c["requiredProtocol"], o)
        for c, r in zip(changes, items)
    ]
    for g in groups:
        name, part = g["name"], g["component"]
        schedule.setdefault(name, {"bolt": [], "sleeve": []})
        if g["issues"]:
            blocked.extend([name + " · " + msg for msg in g["issues"]])
        for choice in g["options"]:
            i = choice["candidate"]
            if errors[i]:
                if not any(x["candidate"] == i for x in rejected):
                    rejected.append(dict(candidate=i, issues=errors[i]))
            else:
                schedule[name][part].append(i)
    pairs = {}
    for name, table in schedule.items():
        for key in PARTS:
            if not table[key]:
                blocked.append(
                    name
                    + " · Falta "
                    + ("perno" if key == "bolt" else "manguito")
                    + " con evidencia compatible."
                )
        pairs[name] = list(product(table["bolt"], table["sleeve"]))
    runs = []
    if not blocked:
        for index in range(max(map(len, pairs.values()))):
            rows = []
            for name, choices in pairs.items():
                a, b = choices[index % len(choices)]
                rows.append(dict(name=name, bolt=a, sleeve=b))
            runs.append(rows)
    return dict(runs=runs, blocked=blocked, rejected=rejected)


def resolve(runs, index, mix=None):
    """Allow one retry combining *existing* local pairs, never client-supplied geometry."""
    if not runs or type(index) is not int:
        raise ValueError("Plan sin alternativa")
    if mix is None and 0 <= index < len(runs):
        return runs[index]
    if index != len(runs) or not isinstance(mix, list) or len(mix) != len(runs[0]):
        raise ValueError("Combinación incompleta")
    if not all(type(i) is int and 0 <= i < len(runs) for i in mix):
        raise ValueError("Alternativa inexistente")
    return [runs[i][slot] for slot, i in enumerate(mix)]


def prepare(o, project, changes, pairs, strategy, pedestal=None, cap=None, route=None, cage=None):
    if strategy not in ("MASS", "MARGIN"):
        raise ValueError("Objetivo no admitido")
    if cap is not None and (
        not pedestal
        or cap not in ("MARGIN", "VOLUME", "STEEL")
        or o.get("sharedMode") not in ("PILE", "AUTO")
    ):
        raise ValueError("Objetivo de encepado no admitido.")
    if route is not None and (not cap or route not in ("CLEARANCE", "COMPACT", "NODAL")):
        raise ValueError("Objetivo de trazado no admitido.")
    revised = deepcopy(o)
    for pair in pairs:
        left, right = (_record(changes[pair[k]]) for k in PARTS)
        row = dict(blueprint(left, right), redesign=strategy, detail="trial")
        if pedestal is not None:
            if pedestal not in ("MASS", "MARGIN", "DEPTH"):
                raise ValueError("Objetivo de pedestal no admitido")
            row["pedestal"] = pedestal
        elif o["cycleRecords"].get(pair["name"], {}).get("pedestal"):
            raise ValueError("Incluye los pedestales previamente reforzados")
        if cap is not None:
            row["cap"] = cap
        elif o["cycleRecords"].get(pair["name"], {}).get("cap"):
            raise ValueError("Incluye el encepado estudiado previamente.")
        if route is not None:
            row["route"] = route
        elif o["cycleRecords"].get(pair["name"], {}).get("route"):
            raise ValueError("Incluye el trazado estudiado previamente.")
        if cage is not None:
            row["cage"] = cage
        elif o["cycleRecords"].get(pair["name"], {}).get("cage"):
            raise ValueError("Conserva la coordinación de los cercos y horquillas.")
        design_options(o, row)
        revised["cycleRecords"][pair["name"]] = row
    if len(encode(revised["cycleRecords"]).encode()) > 1024 * 1024 - 4096:
        raise ValueError("Reduce el expediente a menos de 1 MiB.")
    return revised


def blueprint(left, right):
    source = left["demandSource"]
    if source != right["demandSource"]:
        source = "Fuentes independientes por componente"
    return dict(
        bolt=left["bolt"],
        sleeve=right["sleeve"],
        demandSource=source,
        protocol=dict(bolt=left["protocol"]["bolt"], sleeve=right["protocol"]["sleeve"]),
    )


def current(base):
    from .metal_breakout import return_space

    t = base["transfer"]
    a = t["audit"]
    sleeve = t["links"]["sleeve"]
    return dict(
        kg=base["kg"],
        coordination=t.get("coordination"),
        hollow="box" in base["key"],
        hairpin=base["foundation"]["hairpins"]["diameter"],
        keyRows=t["links"]["rows"],
        keyPitch=t["links"]["pitch"],
        keySpans=t["links"]["spans"],
        breakout=t.get("breakout"),
        returnSpace=return_space(base),
        pedestalSTM={k: v for k, v in t["pedestalSTM"].items() if k != "diagram"}
        if "pedestalSTM" in t
        else None,
        count=base["count"],
        diameter=base["diameter"],
        embed=base["hef"],
        plate=base["thickness"],
        key=base["key"]["side"],
        side=base["cage"]["side"],
        depth=base["cage"]["depth"],
        footing=a.get("available"),
        sleeves=sleeve["count"],
        outer=sleeve["od"],
        length=sleeve["length"],
        bar=t["links"]["diameter"],
        peak=t["peak"],
        interaction=t["closureChecks"].get("Cierre · T + V", t["ratio"]),
        concrete=max(r["ratio"] for r in a["rows"] if r["group"] == "Hormigón"),
        critical=t["critical"],
        trials=t["tested"],
        boltKN=a["cycles"]["boltPeak"],
        closureKN=a["minimumKN"],
    )


def evaluate(result, before, pairs):
    """Bind ONLY submitted documents to new fingerprints after a fresh full solve."""
    targets = {p["name"] for p in pairs}
    opts = result["options"]
    details = []
    problems = []
    raw = []
    shared = result["shared"]
    choice = shared["alternatives"][shared["selected"]] if shared and shared["selected"] is not None else {}
    path = choice.get("pileSTM")
    if any(opts["cycleRecords"][n].get("cap") for n in targets) and not (path and path.get("optimization")):
        problems.append(
            "Sin optimización del encepado. "
            + (
                " · ".join(path["issues"])
                if path
                else "Comprueba todos los apoyos, límites y sistema sobre pilotes."
            )
        )
    if any(opts["cycleRecords"][n].get("route") for n in targets) and not (
        path and path.get("rebar", {}).get("routing")
    ):
        problems.append("No se completó la revisión de interferencias.")
    if shared and (shared["error"] or shared["selected"] is None):
        problems.append(shared["error"] or "Cimentación conjunta sin solución")
    if result["pending"] > before["pending"]:
        problems.append("Aumentaron los controles pendientes del modelo.")
    if result["model"].get("failed"):
        problems.append("Casos de capacidad sin resolver.")
    prior = {b["name"]: b for b in before["bases"]}
    for base in result["bases"]:
        name = base["name"]
        if name not in targets:
            continue
        targets.remove(name)
        old = current(prior[name])
        if "transfer" not in base:
            problem = base.get("error") or base.get("foundation", {}).get(
                "resizeNote", "Sin detalle reforzado viable"
            )
            problems.append(name + " · " + problem)
            details.append(dict(name=name, before=old, after=None, issues=[problem]))
            continue
        audit = base["transfer"]["audit"]
        opts["cycleRecords"][name]["detail"] = audit["cycles"]["detail"]
        check = cycles.review(base, opts["cycleRecords"], opts["cycleProject"].strip())
        audit["cycles"] = check
        new = current(base)
        local = list(audit["missing"])
        previous = {
            row["name"]: row["ratio"]
            for row in prior[name]["transfer"]["audit"]["rows"]
            if row["group"] == "Hormigón"
        }
        if not shared and base["foundation"]["pad"].get("error"):
            local.append(base["foundation"]["pad"]["error"])
        for key in PARTS:
            local.extend(check[key]["issues"])
        controls = [new["peak"]]
        if opts["cycleRecords"][name].get("pedestal"):
            stm = new["pedestalSTM"]
            if stm is None:
                local.append("Falta el cálculo de la región D.")
            else:
                local.extend(stm["issues"])
                controls.append(stm.get("peak", 2))
        if opts["cycleRecords"][name].get("cage"):
            path_check = new["breakout"]
            if not new["coordination"] or not path_check:
                local.append("Falta la coordinación de la jaula.")
            else:
                local.extend(path_check["issues"])
                controls.append(path_check["peak"])
                if path_check["peak"] > 1 or any(not r["developed"] for r in path_check["rings"]):
                    local.append("Sin desarrollo completo del cerco.")
        for row in audit["rows"]:
            if row["group"] == "Hormigón" and row["name"] != "Extracción de cabeza":
                if row["ratio"] > 1:
                    raw.append(name + " · " + row["name"] + f" · {row['ratio']:.3f}")
                    if row["ratio"] > max(1, previous.get(row["name"], 0)) + 1e-9:
                        local.append("Empeora el hormigón sin refuerzo · " + row["name"])
            else:
                controls.append(row["ratio"])
                if row["ratio"] > 1:
                    local.append(row["name"] + f" · {row['ratio']:.3f}")
        if new["peak"] > 1:
            local.append(new["critical"])
        for k in PARTS:
            controls.extend([check[k]["utilization"], check[k]["slipRatio"]])
        details.append(dict(name=name, before=old, after=new, issues=local, governing=max(controls)))
        problems.extend(name + " · " + m for m in local)
    if targets or not details:
        raise ValueError("Apoyo no encontrado en el recálculo.")
    # The preview receives quantities only. Centre lines stay inside Blender.
    preview = {k: v for k, v in path.items() if k != "diagram"} if path else None
    if preview and "rebar" in preview:
        preview["rebar"] = {k: v for k, v in preview["rebar"].items() if k != "schedule"}
    totals = {}
    if any(opts["cycleRecords"][p["name"]].get("cage") for p in pairs):
        from .metal_joint_cage import takeoff

        totals = dict(
            takeoff=dict(
                before=takeoff(before, opts.get("keyStudy", {}).get("original", opts["fc"])),
                after=takeoff(result, opts["fc"]),
            )
        )
    return dict(
        **totals,
        details=details,
        pileSTM=preview,
        issues=problems,
        concreteAlerts=raw,
        pending=result["pending"],
        cases=len(result["model"]["cases"]),
        local=shared["local"] if shared else [],
        reviews=result["reviews"],
        kg=sum(d["after"]["kg"] for d in details if d["after"]),
        peak=max((d.get("governing", 0) for d in details), default=0),
    )
