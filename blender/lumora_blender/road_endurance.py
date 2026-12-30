"""Independent fatigue load case on the selected shell. kN, m, MPa, mm²."""

from math import log1p
from .road_grade import check

BOUNDS = dict(gap=(1, 15), dynamic=(0, 1), factor=(0.1, 3), events=(0.1, 20), limit=(1, 500))


def validate(s, fields):
    fields(s["review"], BOUNDS)
    if "transfer" in s["review"]:
        check(
            type(s["review"]["transfer"]) is int
            and s["review"]["transfer"] == 1
            and s.get("contact", {}).get("order") == 2,
            "La transferencia por el alma requiere cortes físicos Q9.",
        )
    if "faceEnd" in s["review"]:
        end = s["review"]["faceEnd"]
        check(type(end) is int and 4 <= end <= 8 and s["review"].get("transverse") == 1,
              "Selecciona de 4 a 8 divisiones finales entre las caras de las vigas.")
    if "wheel" in s["review"]:
        check(type(s["review"]["wheel"]) is int and s["review"]["wheel"] == 1 and s["review"].get("faceEnd",0)>=6,
              "La adaptación de huellas requiere un nivel final de 6 a 8.")
    if "transverse" in s["review"]:
        flag=s["review"]["transverse"]
        check(type(flag) is int and flag==1 and "ends" in s["review"],
              "Las caras de las vigas requieren el estudio de extremos.")
    if "ends" in s["review"]:
        n=s["review"]["ends"]
        check(type(n) is int and 3<=n<=6 and s["review"].get("transfer")==1, "Usa de 3 a 6 mallas de extremos con transferencia Q9.")
    check("sweeps" in s.get("contact", {}), "Activa el barrido vehicular para revisar la vida a fatiga.")


def endurance(s, traffic, moment, axial, height, area):
    # Invert the cumulative number of cycles, with linear interpolation inside the last year.
    v = s["review"]
    stress = v["factor"] * (moment * 1250 / height + 500 * axial) / area if area else 1e6
    rate = (stress / s["stress"]) ** s["slope"] / s["cycles"]
    first = 365 * s["trucks"] * v["events"] * rate
    damage = traffic * v["events"] * rate
    growth = s["growth"]
    life = 120.0
    if first:
        approximate = log1p(growth / first) / log1p(growth) if growth else 1 / first
        if approximate < 120:
            years = int(approximate)
            used = first * sum((1 + growth) ** i for i in range(years))
            life = years + (1 - used) / (first * (1 + growth) ** years)
    return dict(
        moment=moment,
        axial=axial,
        stress=stress,
        rangeRatio=stress / v["limit"],
        damage=damage,
        years=life,
    )


def capacity(steel):
    def ratio(key, resistance):
        return steel[key] / steel[resistance] if steel[resistance] else 1e6

    return dict(
        flexure=ratio("moment", "mr"),
        shear=ratio("shear", "vr"),
        axial=ratio("axial", "pn"),
        ratio=steel["ratio"],
        ok=steel["ok"],
    )


def verify(s, initial, spatial, width, depth, model, report, supports):
    from .road_contact import run_level

    contact = report["contact"]
    c = dict(s["contact"])
    c.pop("focus", None)  # Fatigue has six axle anchors per band instead of ten.
    v = s["review"]
    a = dict(
        initial,
        slab=model["slabDepth"],
        web=model["web"],
        lanes=1,
        lane=0,
        rearGap=v["gap"],
        impact=v["dynamic"],
        liveFactor=1,
        deadFactor=1,
    )
    checks = [capacity(model["slab"]), *(capacity(b["steel"]) for b in model["beams"])]
    foundations = [
        dict(
            stem=x["steel"]["ratio"],
            head=x["header"]["ratio"] if x["header"] else 0,
            pile=p["ratio"],
            punching=k,
        )
        for x, p, k in zip(model["actions"], supports, report["punching"])
    ]
    peak = max(*(x["ratio"] for x in checks), *(max(x.values()) for x in foundations))
    steps = []
    prev = None
    truck = []

    def gauges(strength, fatigue):
        rows = []
        for x, y in zip(strength["cuts"]["rows"], fatigue["cuts"]["rows"], strict=True):
            check(x[:3] == y[:3], "Cambió el corte de fatiga.")
            life = endurance(s, report["traffic"], y[12], 0, a["slab"], model["slab"]["area"])
            rows.append([*x[:3], x[6], x[14], y[13], y[15], y[12], life["damage"]])
        return rows

    for step in contact["nonlinear"]["steps"][-2:]:
        c["samples"] = step["samples"]
        spec = dict(s, contact=c, _fatigue=True)
        if "stations" in step:
            spec["_stations"] = step["stations"]
        load, _, _ = run_level(
            spec,
            a,
            spatial,
            width,
            depth,
            model["dead"],
            contact["x"],
            contact["y"],
            contact.get("local", {}).get("cells"),
        )

        if v.get("transfer"):
            truck.append(gauges(contact["local"]["final"], load["_local"]))

        def detail(m, n, h, steel):
            return endurance(s, report["traffic"], m, n, h, steel["area"])

        rows = [detail(load["plateSwing"], 0, a["slab"], model["slab"])]
        rows.extend(
            detail(g["swing"], g["axialSwing"], depth - a["slab"], b["steel"])
            for g, b in zip(load["girders"], model["beams"])
        )
        difference = (
            max(
                (
                    abs(x["damage"] - y["damage"]) / max(1e-12, x["damage"], y["damage"])
                    for x, y in zip(rows, prev)
                ),
                default=0,
            )
            if prev
            else 0
        )
        steps.append(
            dict(
                samples=c["samples"],
                cases=load["cases"],
                balance=load["balance"],
                residual=load["residual"],
                loss=max(load["loss"]),
                change=difference,
                equilibrium=load.get("_local", {}).get("equilibrium", 0),
                details=rows,
            )
        )
        prev = rows
    stable = (
        len(steps) == 2
        and steps[-1]["change"] <= c["tol"]
        and all(
            x["balance"] <= 1e-5 and x["residual"] <= 1e-7 and x["equilibrium"] <= 1e-5 and x["loss"] == 0
            for x in steps
        )
    )
    within = (
        stable
        and contact["converged"]
        and contact["compression"]
        and peak <= 1
        and all(x["ok"] for x in checks)
        and model["ok"]
        and all(max(x["damage"], x["rangeRatio"]) <= 1 for x in rows)
    )
    result = dict(
        strength=checks, supports=foundations, peak=peak, steps=steps, stable=stable, within=within
    )
    if truck:
        from . import road_local as mesh

        # Compare the two actual grids at identical final axle stations.
        local = contact["local"]
        prior = []
        closed = False
        if local["splits"]:
            cells = mesh.initial(contact["x"], contact["y"])
            for parents in local["splits"][:-1]:
                cells = mesh.split(cells, {cells[i] for i in parents})
            base = dict(spec)
            del base["_fatigue"]
            design = dict(initial, slab=a["slab"], web=a["web"])

            def solve(case, vehicle):
                return run_level(
                    case, vehicle, spatial, width, depth, model["dead"], contact["x"], contact["y"], cells
                )[0]

            st = solve(base, design)
            ft = solve(spec, a)
            closed = all(
                d["balance"] <= 1e-5
                and d["residual"] <= 1e-7
                and max(d["loss"]) == 0
                and d["_local"]["equilibrium"] <= 1e-5
                for d in (st, ft)
            )
            prior = gauges(st["_local"], ft["_local"])

        def error(before, start):
            if not before:
                return 1.0
            return max(
                abs(x - y) / max(x, y, 1e-12)
                for left, right in zip(before, truck[-1], strict=True)
                for x, y in zip(left[start:], right[start:])
            )

        earlier = truck[0] if len(truck) == 2 else []
        delta = error(prior, 3)
        vehicle = error(earlier, 5)
        result["transfer"] = dict(
            cuts=truck[-1], prior=prior, vehicle=earlier, spatial=delta, sweep=vehicle, balanced=closed
        )
        result["within"] = within and closed and max(delta, vehicle) <= c["tol"]
    if v.get("ends"):
        from .road_ends import study
        ends=study(spec,a,spatial,width,depth,model,report)
        result["ends"]=ends
        for audit in (ends,ends.get("transverse")):
            if audit:
                result["within"]=result["within"] and audit["stable"] and all(
                    p[2]<=v["limit"] and p[3]<=1 for p in audit["steps"][-1]["peaks"]
                )
    return result
