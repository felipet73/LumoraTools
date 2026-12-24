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


def geometry(model, targets, increment):
    """Hold column centre lines and beam tops. Follow previously flush support faces."""
    data = deepcopy(model["input"])
    new = {p["name"]: p for p in data["parts"]}
    old = {p["name"]: p for p in model["parts"]}
    for name in targets:
        p = new[name]
        if p["kind"] not in (geo.COLUMN, geo.BEAM):
            continue
        for j in range(3):
            if j == old[name]["axis"]:
                continue
            delta = increment / 1000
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
                p[side][k] = new[supports[0]["name"]][near][k]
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
            for step in (100, 90, 80, 75, 70, 60, 50):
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


def trial(model, cages, targets, increment, strengthen, beam_extra, updated=None):
    if updated is None:
        updated = solve(geometry(model, targets, increment), model["format"]) if increment else model
    if [(b["id"], b["name"]) for b in updated["bars"]] != [(b["id"], b["name"]) for b in model["bars"]]:
        raise ValueError("Cambio de nudos o conectividad")
    if [(n["support"], n.get("footing")) for n in updated["nodes"]] != [
        (n["support"], n.get("footing")) for n in model["nodes"]
    ]:
        raise ValueError("Cambio de apoyos")
    new = dict(cages)
    parts = updated["parts"]
    for kind in (geo.COLUMN, geo.BEAM, geo.SLAB, geo.FOOTING):
        for p in parts:
            name = p["name"]
            if kind != p["kind"] or name not in cages:
                continue
            c = cages[name]
            if kind == geo.COLUMN and name in targets:
                beams = [q for q in parts if q["kind"] == geo.BEAM and checks.contact(p, q)]
                new[name] = choose(p, column_options(c, p, strengthen), beams, new)
            elif kind == geo.BEAM:
                cols = [q for q in parts if q["kind"] == geo.COLUMN and checks.contact(p, q)]
                if name in targets:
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
                new[name] = steel.layout(p, dict(c["options"], tighten=1))
    if sum(count(c) for c in new.values()) > 30000:
        raise ValueError("Más de 30 000 barras")
    return updated, new, checks.audit(updated, new)


def failures(report):
    return Counter((r["host"], r["item"]) for r in report["rows"] if r["state"] == "FUERA")


def coverage(report):
    return Counter(
        (r["host"], r["item"]) for r in report["rows"] if r["state"] != "REVISAR" and r.get("category")
    )


def improves(before, report):
    """A missing check or a lost interaction root cannot count as a design improvement."""
    start = before["summary"]
    result = report["summary"]
    if (
        result["unstable"]
        or result["biaxialEnds"] < start["biaxialEnds"]
        or result["jointCases"] < start["jointCases"]
    ):
        return False
    if result["biaxialOutside"] > start["biaxialOutside"] and not start["unstable"]:
        return False
    if result["capacityPending"] > start["capacityPending"] or result["pending"] > start["pending"]:
        return False
    if any(e["ratio"] is None for e in report["biaxial"]):
        return False
    if coverage(before) - coverage(report):
        return False
    if failures(report) - failures(before) or result["outside"] >= start["outside"]:
        return False
    return (result["maxBiaxial"] or 0) <= max(1.0, start["maxBiaxial"] or 0) + 1e-6


def size(model, cages, step=50, max_growth=300, selection=None):
    if not model.get("result", {}).get("seismic"):
        raise ValueError("Calcula el pórtico con sismo en ambos ejes antes de redimensionar")
    if any(p["name"] not in cages for p in model["parts"] if p["kind"] in (geo.BEAM, geo.COLUMN)):
        raise ValueError("Completa primero el armado de vigas y columnas del pórtico")
    if not 10 <= step <= 100 or not 0 <= max_growth <= 500:
        raise ValueError("Intervalo de redimensionamiento no válido")
    if max_growth // step > 10:
        raise ValueError("Usa hasta diez incrementos por búsqueda")
    before = checks.audit(model, cages)
    if before["summary"]["unstable"]:
        raise ValueError(
            "P-Delta fuera del método simplificado. Revisa la rigidez y los cortantes antes de dimensionar."
        )
    bad = failures(before)
    targets = {name for name, item in bad}
    if any(t["drift"] and t["drift"] > 0.02 for t in before["stability"]):
        targets.update(c["name"] for c in cages.values() if c["kind"] == "Columna")
    if selection is not None:
        targets.intersection_update(selection)
    if not targets:
        raise ValueError("Sin controles fuera de límite en los anfitriones elegidos")
    best = None
    attempts = 0
    error = ""
    for growth in range(0, max_growth + 1, step):
        try:
            # The elastic solver uses gross sections with specified cracking
            # factors. Reuse a single solve across steel variants of each shape.
            updated = solve(geometry(model, targets, growth), model["format"]) if growth else model
        except (ValueError, np.linalg.LinAlgError) as exc:
            error = str(exc)
            continue
        for gain, extra in ((1.0, 0), (1.5, 1), (2.8, 2)):
            attempts += 1
            try:
                updated, new, report = trial(model, cages, targets, growth, gain, extra, updated)
            except ValueError as exc:
                error = str(exc)
                continue
            result = report["summary"]
            if not improves(before, report):
                continue
            rank = (result["outside"], result["maxBiaxial"] or 0, growth)
            if best is None or rank < best[0]:
                best = rank, updated, new, report
            if not result["outside"]:
                break
        if best and not best[0][0]:
            break
    if not best:
        raise ValueError("Sin mejora admisible con estos límites. Revisa el detalle. " + error)
    _, updated, new, report = best
    return (
        updated,
        new,
        dict(
            before=before["summary"],
            after=report["summary"],
            attempts=attempts,
            changed=sorted(k for k in new if new[k] != cages[k]),
        ),
    )
