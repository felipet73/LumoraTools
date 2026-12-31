"""Bounded wall sizing on copies, then independent verification of the physical inventory."""

from copy import deepcopy
from math import ceil
from . import frame_stability, reinforcement, steel_checks, steel_resize, wall_checks, wall_footing
from .frame_geometry import WALL, FOOTING


def audit(model, design, cages):
    rows, records = [], []
    for p in model["parts"]:
        if p["kind"] != WALL:
            continue
        name = p["name"]
        c = cages.get(name)
        r = steel_checks.Review(name)
        data = dict(host=name)
        try:
            if c and c.get("fem"):
                from .fem_design import audit as net_audit

                data = net_audit(model, p, c, r)
            elif p.get("openings"):
                r.pending(
                    "Vanos físicos",
                    "ACI 18.10",
                    "Verificar jambas, bordes y dinteles por separado. Se excluye el armado macizo.",
                )
            elif not c:
                r.pending(
                    "Sin armado",
                    "Muro equivalente",
                    "En Hormigón armado → Muros de corte, dimensionar bordes, conexiones y zapata.",
                )
            elif not model.get("result"):
                r.pending("Muro equivalente", "Análisis", "Calcula el edificio para comprobar el muro.")
            elif design is None:
                r.pending(
                    "Muro equivalente", "P-Delta", "Resolver la inestabilidad antes de comprobar el muro."
                )
            else:
                q = wall_checks.demands(design, p)
                r, data = wall_checks.verify(p, c, q)
                w = wall_footing.attached(model, p)
                if w is None:
                    r.pending(
                        "Zapata y anclajes",
                        wall_footing.BASE,
                        "Sin zapata. Revisar empotramiento, suelo, conexión y desarrollo del acero.",
                    )
                    if c["options"]["embed"]:
                        r.check(
                            "Arranques",
                            wall_footing.BASE,
                            False,
                            "El acero se extiende fuera del muro sin zapata",
                        )
                else:
                    grid = cages.get(w["name"])
                    data.update(footing=w["name"], soil=c["options"]["soil"])
                    if not grid:
                        r.pending("Zapata", wall_footing.BASE, "Falta el armado de " + w["name"])
                    else:
                        data["pressure"] = wall_footing.actions(p, w, q)
                        wall_footing.check(r, p, c, w, grid, data["soil"], data["pressure"])
                        if any(
                            v["kind"] == FOOTING and v != w and wall_footing.overlaps(w, v)
                            for v in model["parts"]
                        ):
                            r.check(
                                "Solape de zapatas",
                                wall_footing.BASE,
                                False,
                                "Revisar interferencias de cimentación",
                            )
        except ValueError as e:
            r.pending("Alcance del muro", "Prediseño", str(e))
        records.append(data)
        rows.extend(dict(row, category="wall") for row in r.rows)
    summary = dict(
        walls=len(records),
        reinforcedWalls=sum(v["host"] in cages for v in records),
        wallFoundations=sum("footing" in v for v in records),
        wallOutside=sum(row["state"] == "FUERA" for row in rows),
        wallPending=sum(row["state"] == "REVISAR" for row in rows),
        maxWallPM=max((v["critical"]["ratio"] for v in records if v.get("critical")), default=None),
        maxWallShear=max((v["shear"] for v in records if "shear" in v), default=None),
    )
    net = [v["femSteel"] for v in records if "femSteel" in v]
    if net:
        summary["femSteel"] = net
    return rows, records, summary


def choose(p, q, soil, foot):
    # Increasing end and distributed steel also raises the probable shear demand.
    # Recheck the complete envelope on every candidate.
    errors = []
    for b, d, web, spacing in (
        (300, 16, 12, 200),
        (300, 16, 12, 150),
        (350, 18, 12, 150),
        (350, 20, 14, 150),
        (400, 22, 14, 150),
        (450, 25, 16, 150),
        (450, 28, 16, 100),
    ):
        opt = dict(edge=b, main=d, web=web, spacing=spacing, pitch=50, tie=12, embed=0, soil=soil)
        for tie in (12, 14, 16):
            opt["tie"] = tie
            opt["pitch"] = max(50, 5 * ceil(2 * (web + tie) / 5))
            opt["spacing"] = max(2, spacing // opt["pitch"]) * opt["pitch"]
            try:
                cage = reinforcement.layout(p, opt)
                if soil or foot:
                    fc = min(p["fc"], foot["fc"]) if foot else p["fc"]
                    opt["embed"] = max(400, 50 * ceil(wall_checks.anchorage(cage, fc) / 50))
                    cage = reinforcement.layout(p, opt)
            except ValueError as e:
                errors.append(str(e))
                break
            r, _ = wall_checks.verify(p, cage, q)
            bad = [v["item"] for v in r.rows if v["state"] == "FUERA"]
            if not bad:
                return cage
            errors.extend(bad)
            if any(not item.startswith("Confinamiento Ash") for item in bad):
                break
    raise ValueError("Sin armado viable · " + ", ".join(dict.fromkeys(errors)))


def design(model, cages, soil, selection=None, *, limit=450):
    if not model.get("result", {}).get("seismic"):
        raise ValueError("Calcula el pórtico con sismo en ambos ejes")
    if type(soil) not in (float, int) or not 0 <= soil <= 10000:
        raise ValueError("Presión admisible inválida")
    hosts = {
        p["name"]: p
        for p in model["parts"]
        if p["kind"] == WALL and (selection is None or p["name"] in selection)
    }
    if any(p.get("openings") for p in hosts.values()):
        raise ValueError(
            "Dimensionamiento macizo incompatible con aberturas. Usa Elementos finitos o selecciona solo muros macizos."
        )
    if not hosts:
        raise ValueError("Elige un muro de corte del pórtico calculado")
    names = {p["name"] for p in model["parts"]}
    thickness = {n: round(1000 * min(p["size"][:2]), 3) for n, p in hosts.items()}
    target = {n: max(300, v) for n, v in thickness.items()}
    if max(target.values()) > limit:
        raise ValueError("El espesor inicial supera el límite elegido")
    for n, p in hosts.items():
        wall_footing.attached(model, p)
    for iteration in range(1, 10):
        data = deepcopy(model["input"])
        for p in data["parts"]:
            n = p["name"]
            if n in hosts and target[n] > thickness[n]:
                axis = int(hosts[n]["size"][1] < hosts[n]["size"][0])
                for key, sign in (("lo", -1), ("hi", 1)):
                    p[key][axis] = round(hosts[n]["center"][axis] + sign * target[n] / 2000, 5)
        trial = steel_resize.solve(data, model["format"])
        steel_resize.check_topology(model, trial)
        if data.get("spectralDesign") and not trial["result"].get("memberSpectrum"):
            raise ValueError("Envolvente espectral pendiente. Revisa modos y estabilidad antes de dimensionar.")
        design_model = frame_stability.design_model(trial, frame_stability.stories(trial))
        if design_model is None:
            raise ValueError("Resolver inestabilidad P-Delta")
        recipes = {}
        additions = []
        retry = False
        existing = []
        for p in trial["parts"]:
            name = p["name"]
            if name not in hosts:
                continue
            if any(
                v["kind"] in (WALL, "IfcColumn") and v["name"] != name and wall_footing.overlaps(v, p)
                for v in trial["parts"]
            ):
                raise ValueError(
                    name + " · Intersección con otra pieza vertical. Revisar como sección compuesta."
                )
            w = wall_footing.attached(trial, p)
            q = wall_checks.demands(design_model, p)
            try:
                c = choose(p, q, soil, w)
            except ValueError as e:
                if target[name] + 50 > limit:
                    raise ValueError(name + " · " + str(e)) from e
                target[name] += 50
                retry = True
                continue
            recipes[name] = c["options"]
            if w and soil and w["name"] not in cages:
                loads = wall_footing.actions(p, w, q)
                grid = wall_footing.mesh(p, c, w, w["size"], loads)
                if not grid:
                    raise ValueError(
                        w["name"] + " · Revisar espesor, contacto y desarrollo en la zapata existente"
                    )
                recipes[w["name"]] = grid["options"]
                existing.append(w["name"])
            if soil and not w:
                stem = "LM Zapata muro"
                i = 1
                while (key := f"{stem} {i:02}") in names or key in recipes:
                    i += 1
                try:
                    pad, grid = wall_footing.size_pad(p, c, q, key, data["parts"])
                except ValueError as e:
                    raise ValueError(name + " · " + str(e)) from e
                data["parts"].append(pad)
                additions.append(key)
                recipes[key] = grid["options"]
        if not retry:
            break
    else:
        raise ValueError("Se agotó la búsqueda de espesores")
    data["parts"].sort(key=lambda p: p["name"])
    final = steel_resize.solve(data, model["format"])
    if [(n["id"], n["support"]) for n in final["nodes"]] != [
        (n["id"], n["support"]) for n in model["nodes"]
    ]:
        raise ValueError("La cimentación altera los apoyos")
    for a, b in zip(model["nodes"], final["nodes"]):
        if a.get("footing") != b.get("footing") and (
            b.get("footing") not in additions or not set(a["members"]) <= hosts.keys()
        ):
            raise ValueError("La zapata altera otro apoyo")
    new = dict(cages)
    for p in final["parts"]:
        if p["name"] in recipes:
            new[p["name"]] = reinforcement.layout(p, recipes[p["name"]])
    report = steel_checks.audit(final, new)
    for row in report["rows"]:
        if row["host"] in recipes and (row["state"] == "FUERA" or row["item"] == "Alcance del muro"):
            raise ValueError(f"{row['host']} · {row['item']} · {row['detail']}")
    return (
        final,
        new,
        report,
        dict(
            additions=additions,
            changed=sorted(hosts) + existing,
            recipes=recipes,
            attempts=iteration,
            growth=max(target[n] - thickness[n] for n in hosts),
        ),
    )
