"""Bounded search on copies of the frame inputs. Never edit Blender during search."""

from collections import Counter
from copy import deepcopy
from math import pi, ceil

import numpy as np

from . import frame_geometry as geo, frame_solver, reinforcement as steel, steel_checks as checks
from .steel_detail import count


def solve(data, version):
    m = geo.generate(data["parts"], data["tolerance"], data["assume"])
    m.update(input=data, format=version, basis=data["basis"])
    for i in range(0, len(data["ignored"]), 6):
        m["warnings"].append("Fuera del análisis · " + ", ".join(data["ignored"][i : i + 6]))
    return frame_solver.solve(m, data["site"], data["beam"], data["column"], data["rigid"])


def geometry(model, targets, increment, width_only=False, *, dimensions=None, column_steps=None):
    """Hold column centre lines and beam tops. Follow previously flush support faces."""
    data = deepcopy(model["input"])
    new = {p["name"]: p for p in data["parts"]}
    old = {p["name"]: p for p in model["parts"]}
    for name in targets:
        p = new[name]
        if p["kind"] not in (geo.COLUMN, geo.BEAM):
            continue
        width, depth = (
            dimensions[name]
            if dimensions is not None
            else (increment, 0 if width_only and p["kind"] == geo.BEAM else increment)
        )
        for j in range(3):
            if j == old[name]["axis"]:
                continue
            delta = (depth if j == 2 else width) / 1000
            if p["kind"] == geo.COLUMN and column_steps is not None:
                delta = column_steps[name][j] / 1000
                if not delta:
                    continue
            p["lo"][j] = round(p["lo"][j] - delta / (1 if j == 2 else 2), 5)
            if j != 2:
                p["hi"][j] = round(p["hi"][j] + delta / 2, 5)
    for name, p in new.items():
        if p["kind"] != geo.BEAM:
            continue
        k = old[name]["axis"]
        for side, near in (("lo", "hi"), ("hi", "lo")):
            supports = [
                q
                for q in old.values()
                if q["kind"] == geo.COLUMN
                and checks.contact(old[name], q)
                and abs(q[near][k] - old[name][side][k]) < 1e-5
            ]
            if len(supports) == 1:
                face = new[supports[0]["name"]][near][k]
                if column_steps is None or face != supports[0][near][k]:
                    p[side][k] = face
    return data


def column_options(c, p, strengthen):
    """Try available bar sizes and counts, including the minimum for the enlarged section."""
    options = c["options"]
    w, h = p["size"][0] * 1000, p["size"][1] * 1000
    d = options["vertical_d"]
    # Do not enlarge anchorage or lap diameters without a new connection design.
    diameters = (
        [d]
        if options["starters"] or options["lap"]
        else sorted({d, *[v for v in (12, 14, 16, 18, 20, 22, 25, 28, 32) if v >= d]})
    )
    choices = []
    for dia in diameters:
        for extra in range(10):
            nx = options["faces"] + extra
            ny = options["side"] + extra
            area = (nx + ny) * 2 * pi * dia**2 / 4
            if nx > 50 or ny > 48 or area > 0.0300001 * w * h:
                break
            if area < 0.01 * w * h - 1e-6:
                continue
            choices.append((area, dia, nx, ny))
    if not choices:
        raise ValueError("Sin cuantía de columna dentro del catálogo")
    target = max(0.01 * w * h, strengthen * len(c["bars"]) * pi * d * d / 4)
    for area, dia, nx, ny in sorted(choices, key=lambda a: abs(a[0] - target)):
        for tie in sorted({max(10, options["tie"]), 12, 14, 16}, key=lambda d: abs(d - options["tie"])):
            if tie < min(options["tie"], 12) or (
                tie < options["tie"] and area <= len(c["bars"]) * pi * d * d / 4
            ):
                continue
            cross = int(options["cross"] or nx > 3 or ny > 1 or max(w, h) > 450)
            for step in (100, 90, 85, 80, 75, 70, 60, 50):
                if step > min(
                    6 * dia, min(w, h) / 4, options["pitch"], options["start_pitch"], options["end_pitch"]
                ):
                    continue
                o = dict(
                    options,
                    faces=nx,
                    side=ny,
                    vertical_d=dia,
                    hooked=1,
                    tie=tie,
                    cross=cross,
                    cover=max(40, c["cover"]),
                    offset=50,
                    start_pitch=step,
                    end_pitch=step,
                    pitch=step,
                )
                yield o


def beam_options(c, p, cols, amount):
    o = c["options"].copy()
    k = c["axis"]
    for side, near, label in (("lo", "hi", "anchor_start"), ("hi", "lo", "anchor_end")):
        legs = [q for q in cols if abs(q[near][k] - p[side][k]) < 1e-5]
        if o[label] and len(legs) == 1:
            o[label] = max(o[label], min(1500, round(legs[0]["size"][k] * 1000) - max(60, o["cover"] + 20)))
    for extra in range(amount, -1, -1):
        for d in sorted({max(10, o["tie"]), 12, 14, 16}):
            if d < o["tie"] or max(o["top"], o["bottom"]) + extra > 50:
                continue
            limit = min(
                o["pitch"], o["start_pitch"], o["end_pitch"], 100, 6 * min(o["top_d"], o["bottom_d"])
            )
            for step in range(limit, 49, -5):
                yield dict(
                    o,
                    hooked=1,
                    cover=max(40, c["cover"]),
                    offset=50,
                    tie=d,
                    top=o["top"] + extra,
                    bottom=o["bottom"] + extra,
                    pitch=step,
                    start_pitch=step,
                    end_pitch=step,
                    start_n=1,
                    end_n=1,
                )


def choose(p, options, contacts, cages):
    # Resolve constructability before spending time on the global reanalysis.
    best = None
    for o in options:
        try:
            candidate = steel.layout(p, o)
            if candidate["kind"] == "Columna" and o["lap"] and o["physical"]:
                lap = 10 * ceil(checks.required_lap(candidate, p.get("fc", 28)) / 10)
                if o["lap"] < lap <= 5000:
                    # Keep the original centre of each splice inside its clear storey.
                    shift = ceil((lap - o["lap"]) / 2)
                    if min(o["lap_at"], o["lap_next"] or o["lap_at"]) > shift:
                        candidate = steel.layout(
                            p,
                            dict(
                                o,
                                lap=lap,
                                lap_at=o["lap_at"] - shift,
                                lap_next=o["lap_next"] - shift if o["lap_next"] else 0,
                            ),
                        )
        except ValueError:
            continue
        r = checks.Review(p["name"])
        checks.member(r, p, candidate, contacts, cages, p.get("fc", 28))
        bad = sum(row["state"] == "FUERA" for row in r.rows)
        if not bad:
            return candidate
        if best is None or bad < best[0]:
            best = bad, candidate
    if best:
        return best[1]
    raise ValueError("Sin trazado viable para " + p["name"])


def check_topology(model, updated):
    if [(b["id"], b["name"]) for b in updated["bars"]] != [(b["id"], b["name"]) for b in model["bars"]]:
        raise ValueError("Cambio de nudos o conectividad")
    if [(n["support"], n.get("footing")) for n in updated["nodes"]] != [
        (n["support"], n.get("footing")) for n in model["nodes"]
    ]:
        raise ValueError("Cambio de apoyos")


def trial(
    model,
    cages,
    targets,
    increment,
    strengthen,
    beam_extra,
    updated=None,
    width_only=False,
    *,
    dense_mesh=False,
    boosts=None,
):
    if updated is None:
        updated = (
            solve(geometry(model, targets, increment, width_only), model["format"]) if increment else model
        )
    check_topology(model, updated)
    new = dict(cages)
    parts = updated["parts"]
    for kind in (geo.COLUMN, geo.BEAM, geo.SLAB, geo.FOOTING):
        for p in parts:
            name = p["name"]
            if kind != p["kind"] or name not in cages:
                continue
            c = cages[name]
            if boosts is not None:
                beam_extra = boosts.get(name, 0)
                strengthen = (1, 1.5, 2.8)[beam_extra]
                dense_mesh = beam_extra == 2
            if kind == geo.COLUMN and name in targets:
                beams = [q for q in parts if q["kind"] == geo.BEAM and checks.contact(p, q)]
                new[name] = choose(p, column_options(c, p, strengthen), beams, new)
            elif kind == geo.BEAM:
                cols = [q for q in parts if q["kind"] == geo.COLUMN and checks.contact(p, q)]
                if width_only and name in targets:
                    # A support moving inside a continuous beam can move the first
                    # hoop outside its allowed distance on either face of the joint.
                    opts = c["options"]
                    if any(q["name"] in targets for q in cols):
                        opts = dict(opts, pitch=min(50, opts["pitch"]), start_n=1, end_n=1)
                    new[name] = steel.layout(p, opts)
                elif name in targets:
                    new[name] = choose(p, beam_options(c, p, cols, beam_extra), cols, new)
                elif increment and any(q["name"] in targets for q in cols):
                    # Preserve the neighbour's layout unless its end faces moved.
                    original = next(v for v in model["parts"] if v["name"] == name)
                    if original["lo"] != p["lo"] or original["hi"] != p["hi"]:
                        opts = c["options"].copy()
                        for face, key in (("lo", "anchor_start"), ("hi", "anchor_end")):
                            shift = abs(p[face][c["axis"]] - original[face][c["axis"]])
                            if opts[key] and shift:
                                opts[key] = min(1500, opts[key] + round(2000 * shift))
                        new[name] = steel.layout(p, opts)
            elif name in targets and c.get("grids"):
                options = dict(c["options"], tighten=1)
                mat = steel.layout(p, options)
                if dense_mesh:
                    # The high alternative reduces the calculated spacing, including
                    # cases where the demand already governs the maximum input pitch.
                    for axis, key in enumerate(("pitch_x", "pitch_y")):
                        spacing = min(g["pitch"] for g in mat["grids"].values() if g["axis"] == axis)
                        options[key] = min(options[key], max(25, int(0.9 * spacing)))
                    mat = steel.layout(p, options)
                new[name] = mat
    if sum(count(c) for c in new.values()) > 30000:
        raise ValueError("Más de 30 000 barras")
    report = checks.audit(updated, new)
    # A stronger column can increase its own capacity shear. Try the largest
    # available spacing compatible with the recalculated demand, then audit
    # the complete frame again (including crossties and splice zones).
    shear = {}
    for row in report["rows"]:
        host = row["host"]
        if host in targets and "V columna" in row["item"] and row.get("usage", 0) > 1:
            shear[host] = max(shear.get(host, 1), row["usage"])
    if shear:
        tighter = dict(new)
        for p in parts:
            name = p["name"]
            if name not in shear:
                continue
            o = new[name]["options"]
            limit = max(o["pitch"], o["start_pitch"], o["end_pitch"]) / shear[name]
            for pitch in (100, 95, 90, 85, 80, 75, 70, 65, 60, 55, 50):
                if pitch > limit:
                    continue
                try:
                    tighter[name] = steel.layout(
                        p,
                        dict(
                            o,
                            pitch=min(pitch, o["pitch"]),
                            start_pitch=min(pitch, o["start_pitch"]),
                            end_pitch=min(pitch, o["end_pitch"]),
                        ),
                    )
                    break
                except ValueError:
                    continue
        if tighter != new and sum(count(c) for c in tighter.values()) <= 30000:
            alternative = checks.audit(updated, tighter)
            if improves(report, alternative):
                new, report = tighter, alternative
    return updated, new, report


def failures(report):
    return Counter((r["host"], r["item"]) for r in report["rows"] if r["state"] == "FUERA")


def coverage(report):
    return Counter(
        (r["host"], r["item"]) for r in report["rows"] if r["state"] != "REVISAR" and r.get("category")
    )


def excess(report):
    return sum(max(0, row.get("usage", 1) - 1) for row in report["rows"] if row["state"] == "FUERA")


def rejection(before, report, *, allow_equal=False):
    """Require monotone progress without trading a check for a missing result."""
    start, result = before["summary"], report["summary"]
    if before.get("spectralDrifts"):
        from .steel_columns import drift_rejection

        def cases(r):
            return Counter((b["host"], b["node"], b["end"], b["cases"]) for b in r["biaxial"])

        if cases(before) != cases(report):
            return "cambió la cobertura de combinaciones en los extremos de columna"
        reason = drift_rejection(before, report)
        if reason:
            return reason
    if result.get("spectralPending") or result.get("spectralMembers", 0) < start.get("spectralMembers", 0):
        return "se perdería cobertura espectral"
    if start.get("maxSpectralDrift") and (result.get("maxSpectralDrift") or 0) > max(0.02, start["maxSpectralDrift"]) + 1e-10:
        return "aumentaría la deriva espectral excesiva"
    if result["unstable"]:
        return "P-Delta fuera del método simplificado"
    if result["biaxialEnds"] < start["biaxialEnds"] or result["jointCases"] < start["jointCases"]:
        return "se perderían extremos o casos de nudo"
    if any(e["ratio"] is None for e in report["biaxial"]):
        return "sin solución de interacción o estabilidad local"
    if result["capacityPending"] > start["capacityPending"] or result["pending"] > start["pending"]:
        return "aumentarían los controles sin verificar"
    lost = coverage(before) - coverage(report)
    added = failures(report) - failures(before)
    if lost or added:
        host, item = next(iter(lost or added))
        return ("se perdería " if lost else "fallaría ") + item + " en " + host
    if result["biaxialOutside"] > start["biaxialOutside"] or (
        (result["maxBiaxial"] or 0) > max(1, start["maxBiaxial"] or 0) + 1e-6
    ):
        return "empeoraría la flexocompresión biaxial"
    if allow_equal:
        if result["outside"] <= start["outside"] and excess(report) <= excess(before) + 1e-9:
            return ""
        return "aumentaría la cantidad o la suma de excesos"
    if result["outside"] < start["outside"]:
        return ""
    if result["outside"] == start["outside"] and excess(report) < excess(before) - 1e-4:
        return ""
    return "sin reducción de incumplimientos ni de la suma de excesos"


def improves(before, report):
    return not rejection(before, report)


def problems(model, report):
    """One storey check can implicate several physical columns."""
    issues = {}
    for row in report["rows"]:
        if row["state"] != "FUERA" and row["item"] != "Sin armado":
            continue
        names = {row["host"]}
        if "storeyZ" in row:
            names = {
                b["name"]
                for b in model["bars"]
                if b["axis"] == 2 and b["start"][2] < row["storeyZ"] <= b["end"][2]
            } or names
        for name in names:
            issues.setdefault(name, []).append({k: row[k] for k in ("item", "detail", "source")})
    return issues


def guidance(item):
    for keywords, text in (
        (("P-Delta", "deriva"), "Revisar rigidez lateral, apoyos y cargas del piso."),
        (("biaxial", "M columna"), "Revisar sección, acero longitudinal y demanda por capacidad."),
        (("jerarquía",), "Aumentar resistencia de columnas o revisar las vigas concurrentes."),
        (
            ("cortante", "V columna", "V viga"),
            "Verificar sección efectiva, confinamiento y paso de estribos.",
        ),
        (
            ("anclaje", "traslape", "empalme", "ldh", "ubicación"),
            "Revisar longitud disponible, diámetros y zonas de empalme.",
        ),
        (("Sin armado",), "Modelar el armado del anfitrión."),
    ):
        if any(k.lower() in item.lower() for k in keywords):
            return text
    return "Revisar manualmente el detalle y el límite indicado."


def groups(targets, issues, report, allowed, neighbours):
    yield targets, False
    # Work in the axes of the deficient joints, not on all beams in a storey.
    if neighbours:
        beams = set()
        hierarchy = set()
        critical = {
            (e["host"], "Y" if abs(e["designX"]) > abs(e["designY"]) else "X")
            for e in report["biaxial"]
            if e["ratio"] is not None and e["ratio"] > 1
        }
        for j in report["joints"]:
            host = j["host"]
            if host in targets and (
                (host, j["axis"]) in critical
                or any(
                    " " + j["axis"] in r["item"] and ("jerarquía" in r["item"] or "M columna" in r["item"])
                    for r in issues[host]
                )
            ):
                beams.update(j["beams"])
                if any("jerarquía" in r["item"] for r in issues[host]):
                    hierarchy.add(host)
        if beams & allowed:
            if hierarchy:
                yield (beams & allowed) | hierarchy, True
            yield beams & allowed, True
    families = {}
    for n in sorted(targets):
        kinds = tuple(sorted({r["item"].split(" · ")[-1].split()[0] for r in issues[n]}))
        families.setdefault(kinds, set()).add(n)
    for subset in families.values():
        if subset != targets:
            yield subset, False
        # When a group fails, try each member on its own. Do not perform
        # an unbounded combinatorial search on large repetitive floors.
        if 1 < len(subset) <= 4:
            for name in sorted(subset):
                yield {name}, False


def alternatives(subsets, cages, fixed, spent, step, max_growth):
    """Steel first, then progressively larger shapes within the original budget."""
    seen = set()
    for subset, width_only in subsets:
        flexible = {
            n for n in subset if n not in fixed and cages[n]["kind"] in ("Viga", "Nervio", "Columna")
        }
        for growth in range(step if width_only else 0, max_growth + 1, step):
            names = {n for n in flexible if spent[n] + growth <= max_growth} if growth else subset
            if not names or (width_only and names != subset):
                break
            key = frozenset(names), width_only, growth
            if key in seen:
                continue
            seen.add(key)
            label = "Sección" if growth else "Acero"
            if width_only:
                combined = any(cages[n]["kind"] == "Columna" for n in names)
                label = "Columna y ancho de viga" if combined else "Ancho de viga"
            if growth:
                label += f" +{growth} mm"
            yield names, width_only, growth, label


def solve_candidate(current, names, growth, width_only, fixed):
    if not growth:
        return current
    data = geometry(current, names, growth, width_only)
    for a, b in zip(current["input"]["parts"], data["parts"]):
        if a != b and a["name"] in fixed:
            raise ValueError(f"{a['name']} · {fixed[a['name']]}")
    return solve(data, current["format"])


def search(
    model,
    cages,
    step=50,
    max_growth=300,
    selection=None,
    rounds=8,
    neighbours=True,
    locked=None,
    fixed=None,
    interactive=False,
    *,
    columns_only=False,
):
    """Yield progress between trials. Each accepted state becomes the next starting point."""
    if not 10 <= step <= 100 or not 0 <= max_growth <= 500 or not 1 <= rounds <= 20:
        raise ValueError("Intervalo de redimensionamiento no válido")
    if max_growth // step > 10:
        raise ValueError("Usa hasta diez incrementos por búsqueda")
    if selection is not None and not selection:
        raise ValueError("Selecciona al menos un anfitrión")
    locked = locked or {}
    fixed = {**(fixed or {}), **locked}
    allowed = (set(cages) if selection is None else set(cages) & selection) - locked.keys()
    allowed -= {n for n, c in cages.items() if c.get("wall")}
    current, steel_now = model, cages
    report = checks.audit(model, cages)
    before = report["summary"]
    stop = ""
    if columns_only and not model.get("input", {}).get("spectralDesign"):
        stop = "Activa Dimensionar con espectro y vuelve a generar y calcular."
    elif not model.get("result", {}).get("seismic"):
        stop = "Calcula el pórtico con sismo en ambos ejes antes de redimensionar."
    elif before.get("spectralPending"):
        stop = "Recalcula los modos y revisa la estabilidad antes de dimensionar con el espectro."
    elif any(p["name"] not in cages for p in model["parts"] if p["kind"] in (geo.BEAM, geo.COLUMN)):
        stop = "Completa primero el armado de vigas y columnas del pórtico."
    elif before["unstable"]:
        stop = "P-Delta fuera del método simplificado. Revisa rigidez y cortantes."
    if stop and not interactive:
        raise ValueError(stop)
    history = []
    attempts = 0
    spent = Counter()
    reasons = {}
    while not stop and report["summary"]["outside"]:
        issues = problems(current, report)
        targets = set(issues) & allowed
        if not targets:
            stop = "Sin piezas corregibles dentro del alcance."
            break
        if len(history) >= rounds:
            stop = "Se alcanzó el máximo de iteraciones."
            break
        reasons = {}
        best = None
        summary = report["summary"]
        biaxial = {e["host"] for e in report["biaxial"] if e["ratio"] is None or e["ratio"] > 1}
        if columns_only or (
            model.get("input", {}).get("spectralDesign")
            and biaxial
            and summary["outside"] == summary["biaxialOutside"]
        ):
            from . import steel_columns

            scope = biaxial & targets
            if not scope:
                stop = "Sin excesos biaxiales corregibles en el alcance elegido."
                break
            best, attempts, detail = yield from steel_columns.optimize(
                current, steel_now, report, scope, step, max_growth, spent, fixed, neighbours,
                len(history) + 1, attempts,
            )
            if best is None:
                stop = detail
                break
            _, current, steel_now, report, item, growth = best
            spent.update(growth)
            history.append(item)
            continue
        subsets = groups(targets, issues, report, allowed, neighbours)
        for names, width_only, growth, label in alternatives(
            subsets, steel_now, fixed, spent, step, max_growth
        ):
            shapes = None
            for gain, extra in [(1, 0)] if width_only else [(1, 0), (1.5, 1), (2.8, 2)]:
                attempts += 1
                yield len(history) + 1, attempts, label
                try:
                    if shapes is None:
                        shapes = solve_candidate(current, names, growth, width_only, fixed)
                    updated, new, result = trial(
                        current, steel_now, names, growth, gain, extra, shapes, width_only
                    )
                    why = rejection(report, result)
                except (ValueError, np.linalg.LinAlgError) as exc:
                    why = str(exc) or "geometría inviable"
                if why:
                    for n in names & targets or targets:
                        if n not in reasons or not why.startswith("sin reducción"):
                            reasons[n] = f"{label} · {why}"
                    if shapes is None:
                        break
                    continue
                s = result["summary"]
                score = s["outside"], s["maxBiaxial"] or 0, excess(result), growth
                if best is None or score < best[0]:
                    best = score, updated, new, result, names, growth, label
                if not s["outside"]:
                    break
            if best:
                break
        if not best:
            stop = "Sin mejora admisible con los límites y alternativas probados."
            break
        _, current, new, report, names, growth, label = best
        spent.update({n: growth for n in names})
        stats = report["summary"]
        history.append(
            dict(
                action=label,
                hosts=sorted(n for n in new if new[n] != steel_now[n]),
                outside=stats["outside"],
                pending=stats["pending"],
                maxBiaxial=stats["maxBiaxial"],
            )
        )
        steel_now = new
        reasons = {}
    remaining = problems(current, report)
    if not stop:
        stop = "Sin controles fuera de límite en el alcance calculado."
    unresolved = []
    for n, rows in sorted(remaining.items()):
        if n not in cages:
            reason = "Sin armado para evaluar."
        elif selection is not None and n not in selection:
            reason = "Fuera de la selección."
        elif n in locked:
            reason = locked[n]
        else:
            reason = "Alternativa descartada · " + reasons[n] if n in reasons else stop
            if n in fixed:
                reason += " · " + fixed[n]
            elif not max_growth:
                reason += " · Solo acero."
            elif spent[n] + step > max_growth:
                reason += f" · Sin margen para otro paso de {step} mm."
        unresolved.append(dict(host=n, reason=reason, checks=rows))
    return (
        current,
        steel_now,
        dict(
            before=before,
            after=report["summary"],
            attempts=attempts,
            history=history,
            stop=stop,
            unresolved=unresolved,
            limits=dict(step=step, growth=max_growth, rounds=rounds, neighbours=neighbours),
            changed=sorted(n for n in steel_now if steel_now[n] != cages[n]),
        ),
    )


def finish(iterator):
    while True:
        try:
            next(iterator)
        except StopIteration as done:
            return done.value


def size(*args, **kwargs):
    return finish(search(*args, **kwargs))
