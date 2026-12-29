"""Preliminary transverse drainage and slope treatment, SI units, project-specified limits."""

import math
from .road_grade import check
from . import road_geometry as geo

FIELDS = dict(
    manning=(0.008, 0.15),
    blockage=(0, 80),
    cover=(0, 15),
    barrels=(1, 5),
    headwalls=(0, 1e8),
    inletK=(0, 10),
    wallCost=(0, 1e7),
    drainCost=(0, 1e7),
    meshCost=(0, 1e7),
    drainedRu=(0, 0.99),
    shear=(0, 500),
    wallAbove=(0, 100),
    wallLimit=(0.5, 30),
    wallGamma=(10, 35),
    friction=(0.1, 1.5),
    surcharge=(0, 500),
    waterRatio=(0, 1),
    bearing=(1, 5000),
    slide=(1, 5),
    turn=(1, 5),
)
STREAM = dict(
    pk=(-1e9, 1e9),
    area=(0.0001, 1e5),
    rain=(0.01, 2000),
    runoff=(0.001, 1),
    period=(1, 10000),
    inlet=(-2000, 10000),
    outlet=(-2000, 10000),
    head=(0.01, 100),
    tail=(0, 100),
)


def validate(w):
    def fields(x, spec):
        check(
            isinstance(x, dict)
            and all(type(x.get(k)) in (int, float) and lo <= x[k] <= hi for k, (lo, hi) in spec.items()),
            "Revisa los datos de drenaje transversal y estabilización.",
        )

    fields(w, FIELDS)
    check(
        type(w["barrels"]) is int
        and isinstance(w.get("crossings"), list)
        and len(w["crossings"]) <= 100
        and isinstance(w.get("pipes"), list)
        and 1 <= len(w["pipes"]) <= 20,
        "Revisa cruces, conductos y catálogo.",
    )
    if "hydro" in w:
        from . import road_hydrology

        road_hydrology.validate(w, fields)
    if "network" in w:
        from . import road_drainage

        road_drainage.validate(w, fields)
    for x in w["crossings"]:
        fields(
            x,
            {
                k: v
                for k, v in STREAM.items()
                if "hydro" not in w or (k != "rain" and (k != "area" or not x.get("auto")))
            },
        )
        check(
            x["inlet"] > x["outlet"] and type(x.get("reverse")) is bool and type(x.get("gutter")) is bool,
            "La solera de entrada debe superar a la de salida. Revisa el sentido de los cruces.",
        )
    pks = sorted(x["pk"] for x in w["crossings"])
    check(all(b - a >= 0.01 for a, b in zip(pks, pks[1:])), "Agrupa los conductos de la misma progresiva.")
    for pipe in w["pipes"]:
        fields(pipe, dict(diameter=(0.1, 8), thickness=(0.001, 1), rate=(0.01, 1e7)))
    check(len({x["diameter"] for x in w["pipes"]}) == len(w["pipes"]), "Revisa los diámetros repetidos.")


def hydraulics(d, n, q, gradient):
    # Clear flow at 80% of diameter. Solve the shallow branch for velocity.
    def convey(y):
        angle = 2 * math.acos(1 - 2 * y)
        a = d * d * (angle - math.sin(angle)) / 8
        speed = (a / (d * angle / 2)) ** (2 / 3) * math.sqrt(gradient) / n
        return a * speed, speed

    limit = convey(0.8)[0]
    if q > limit:
        return None
    lo, hi = 0, 0.8
    for _ in range(32):
        m = (lo + hi) / 2
        if convey(m)[0] < q:
            lo = m
        else:
            hi = m
    return limit, hi * d, convey(hi)[1]


def distance(a, b, c, d):
    # Minimum distance of two closed 3D segments, including point structures.
    sub = lambda a, b: tuple(x - y for x, y in zip(a, b))
    dot = lambda a, b: sum(x * y for x, y in zip(a, b))
    u, v, r = sub(b, a), sub(d, c), sub(a, c)
    A, B, C, D, E = dot(u, u), dot(u, v), dot(v, v), dot(u, r), dot(v, r)
    det = A * C - B * B

    def bounded(n, m):
        return max(0, min(1, n / m)) if m else 0

    pts = [(s, bounded(E + B * s, C)) for s in (0, 1)] + [(bounded(B * t - D, A), t) for t in (0, 1)]
    if det > 1e-15:
        s, t = (B * E - C * D) / det, (A * E - B * D) / det
        if 0 < s < 1 and 0 < t < 1:
            pts.append((s, t))
    return min(math.hypot(*(x + s * y - t * z for x, y, z in zip(r, u, v))) for s, t in pts)


def culvert(w, x, section, ends, z0, ditch, limit, site, p, feed=None):
    ends = list(reversed(ends)) if x["reverse"] else ends
    a, b = [(*e[:2], x[k] - z0) for e, k in zip(ends, ("inlet", "outlet"))]
    span = math.dist(a[:2], b[:2])
    if span < 1e-5 or ("hydro" in w and span <= 2 * w["hydro"]["headWidth"]):
        return None
    length = math.dist(a, b)
    grade = (a[2] - b[2]) / span
    h = w.get("hydro")
    if h:
        from . import road_hydrology as hyd

        basin = site["watershed"].basin(a, h["snap"]) if x["auto"] else None
        if x["auto"] and not basin:
            return None
        area = basin["area"] if basin else x["area"]
        rain = hyd.intensity(h["idf"], x["period"], x["duration"])
    else:
        area, rain = x["area"], x["rain"]
    if "river" in w.get("network", {}):
        from .road_river import blockage

        w = dict(w, blockage=blockage(w, x))
        for case in w["network"]["river"]["cases"]:
            if case["design"]:
                target = hyd.intensity(h["idf"], case["period"], x["duration"])
                if target > rain:
                    rain = target
                    x = dict(x, period=case["period"])
    flow = rain * area * x["runoff"] / 360 * w.get("network", {}).get("reserve", 1) + (
        ditch if x["gutter"] else 0
    )
    # Linear invert vs each break of the datum section.
    bury = min(v[3] - a[2] + grade * math.dist(a[:2], v[1:3]) for v in section["datum"])
    usable = 1 - w["blockage"] / 100
    best = None
    for pipe in w["pipes"]:
        d, t = pipe["diameter"], pipe["thickness"]
        cover = bury - d - t
        if cover + 1e-8 < w["cover"]:
            continue
        for count in range(1, w["barrels"] + 1):
            state = hydraulics(d, w["manning"], flow / count / usable, grade)
            if not state:
                continue
            capacity, depth, speed = state
            # Uniform flow plus entrance and exit losses, drowned outlet conservative screen.
            head = max(depth, x["tail"]) + (1 + w["inletK"]) * speed**2 / 19.62
            if h:
                hydraulic = hyd.control(
                    d, flow / count / usable, grade, span, w["manning"], w["inletK"], x["tail"]
                )
                head = max(hydraulic["inletHead"], hydraulic["outletHead"])
            if speed > limit or head > x["head"] or head >= bury:
                continue
            radius = d / 2 + t
            width = 2 * radius * count + 0.3 * (count - 1)
            ax, bx = [(e[0], e[1], e[2] + d / 2) for e in (a, b)]
            conflicts = set()
            if site["pipes"]:
                box = geo.bounds((a, b))
                buf = width / 2
                for line in site["pipes"].query((box[0] - buf, box[1] - buf, box[2] + buf, box[3] + buf)):
                    if distance(ax, bx, line["a"], line["b"]) < buf + line["radius"] + p["clearance"]:
                        conflicts.add(line["id"])
            if conflicts and p["avoid"]:
                continue
            cost = (length * pipe["rate"] + w["headwalls"]) * count
            if h:
                scour = hyd.scour(d, flow / count, grade, x)
                cutoff = max(0, x["drop"] + scour["depth"] - t - 0.15) if scour else 0
                concrete = cutoff * h["headWidth"] * (width + 0.3)
                cost += concrete * h["footRate"]
            item = dict(
                pk=x["pk"],
                flow=flow,
                capacity=capacity * count * usable,
                depth=depth,
                velocity=speed,
                head=head,
                cover=cover,
                diameter=d,
                thickness=t,
                count=count,
                length=length,
                cost=cost,
                path=[a, b],
                conflicts=sorted(conflicts),
                period=x["period"],
                bury=bury,
            )
            if h:
                item["hydrology"] = dict(
                    hydraulic,
                    basin=basin,
                    area=area,
                    rain=rain,
                    duration=x["duration"],
                    source=h["source"],
                    scour=scour,
                    cutoff=cutoff,
                    concrete=concrete,
                    extra=concrete * h["footRate"],
                )
            if feed is not None:
                from .road_drainage import option

                if not option(w, x, item, feed):
                    continue
            score = (item["cost"], d, count)
            if not best or score < best[0]:
                best = score, item
    return best[1] if best else None


def gravity(p, w, h, extra):
    # Unit length rectangular gravity buttress, Rankine active pressure, horizontal backfill.
    # Ignore passive resistance. Residual pore pressure is added conservatively to gross soil load.
    if h > w["wallLimit"] or not w["wallCost"]:
        return None
    ka = math.tan(math.pi / 4 - math.radians(p["phi"]) / 2) ** 2
    water = h * w["waterRatio"]
    soil = 0.5 * ka * p["gamma"] * h * h
    live = ka * w["surcharge"] * h
    hydro = 4.905 * water * water
    force = soil + live + hydro + extra
    moment = soil * h / 3 + live * h / 2 + hydro * water / 3 + extra * h
    unit = w["wallGamma"] * h - 9.81 * water
    if unit <= 0 or unit >= w["bearing"]:
        return None
    # Minimum base from sliding, overturning, middle third and allowable bearing.
    base = max(
        0.4,
        force * w["slide"] / (unit * w["friction"]),
        math.sqrt(2 * moment * w["turn"] / unit),
        math.sqrt(6 * moment / unit),
        math.sqrt(6 * moment / (w["bearing"] - unit)),
    )
    b = math.ceil(base * 10) / 10
    if b > h * 1.5:
        return None
    return dict(
        base=b,
        sliding=b * unit * w["friction"] / force,
        overturn=unit * b * b / (2 * moment),
        pressure=unit + 6 * moment / b**2,
        extra=extra,
    )


def treatment(p, w, span):
    from .road_project import stability

    # One construction method per side of the original interval. Check every sampled height.
    pts = span["points"]
    h = max(t[1] for t in pts)
    length = span["length"]
    choices = []

    def evaluate(ru, shear, reaction=0.0):
        fs = math.inf
        demand = 0
        for hv, z in pts:
            if z <= 1e-6:
                continue
            tau = p["gamma"] * min(z, p["slip"]) * hv / (1 + hv * hv)
            local = stability(dict(p, ru=ru), hv, z) + (shear + reaction * hv / (z * (1 + hv * hv))) / tau
            fs = min(fs, local)
            # Required horizontal reaction per metre to close the deficit along the slope.
            demand = max(demand, (p["fs"] - local) * tau * z * (1 + hv * hv) / hv)
        return fs, demand

    original, extra = evaluate(p["ru"], 0)
    if not math.isfinite(original):
        return {}
    required = w["wallAbove"] > 0 and h >= w["wallAbove"]
    if extra <= 1e-8 and not required:
        return {}

    def offer(kind, cost, fs, **details):
        if fs + 1e-7 >= p["fs"]:
            choices.append(
                dict(
                    kind=kind,
                    cost=cost,
                    fs=fs,
                    initial=original,
                    height=h,
                    length=length,
                    area=span["area"],
                    path=span["path"],
                    checks=[[hv, z] for hv, z in pts if z > 1e-6],
                    **details,
                )
            )

    if not required:
        for drained in (False, True):
            if drained and (not w["drainCost"] or w["drainedRu"] >= p["ru"]):
                continue
            for reinforced in (False, True):
                if reinforced and (not w["meshCost"] or not w["shear"]):
                    continue
                ru = w["drainedRu"] if drained else p["ru"]
                fs, _ = evaluate(ru, w["shear"] if reinforced else 0)
                cost = (w["drainCost"] * length if drained else 0) + (
                    w["meshCost"] * span["area"] if reinforced else 0
                )
                if cost:
                    offer("both" if drained and reinforced else "drain" if drained else "mesh", cost, fs)
    wall = gravity(p, w, h, extra)
    if wall and span["width"] >= wall["base"] and len(span["signs"]) == 1:
        offer("wall", wall["base"] * h * length * w["wallCost"], evaluate(p["ru"], 0, extra)[0], **wall)
    return min(choices, key=lambda x: x["cost"]) if choices else None


class Works:
    def __init__(self, impact, z0):
        self.impact = impact
        self.spec = impact.p["works"]
        self.spans = {}
        self.crests = {}
        self.sections = {}
        self.z0 = z0
        self.summary = dict(culverts=[], treatments=[], failed=[], pipes=0.0, walls=0.0, stabilization=0.0)
        for d in impact.parts:
            d.update(pipes=0.0, walls=0.0, stabilization=0.0)

    def sample(self, i, s, a, b, u, w, soil):
        from .road_project import area3

        span = self.spans.setdefault(
            (i, s), dict(points=[], length=0.0, width=math.inf, area=0.0, path=[], signs=set())
        )
        edge = a["datum"][s][1:]
        end = b["datum"][s][1:]
        span["area"] += area3((edge, end, w)) + area3((edge, w, u))
        for section, foot in ((a, u), (b, w)):
            pt = section["datum"][s][1:]
            dz = foot[2] - pt[2]
            hv = soil["cutHV" if dz > 0 else "fillHV"]
            span["points"].append((hv, abs(dz)))
            span["width"] = min(span["width"], math.dist(foot[:2], pt[:2]))
            span["signs"].add(dz > 0)
            toe = pt if dz > 0 else foot
            if not span["path"] or toe != span["path"][-1]:
                if span["path"]:
                    span["length"] += math.dist(toe[:2], span["path"][-1][:2])
                span["path"].append(toe)
                self.crests.setdefault((i, s), []).append(foot if dz > 0 else pt)
        if s == 0:
            self.sections[a["pk"]] = (a, i, [None, None])
        self.sections[a["pk"]][2][s] = u
        self.sections.setdefault(b["pk"], (b, i, [None, None]))[2][s] = w

    def finish(self):
        impact = self.impact
        w = self.spec
        summary = self.summary
        if not self.sections:
            impact.flags.add("SECTION")

        def add(i, k, cost):
            impact.parts[i][k] += cost
            summary[k] += cost

        if not w["crossings"]:
            impact.r["warnings"].append("NO_CROSSINGS")
        proposals = None
        if "network" in w:
            from .road_drainage import design

            proposals = design(self)
        pours = set()
        for x in sorted(w["crossings"], key=lambda x: x["pk"]):
            if not self.sections:
                break
            pk = min(self.sections, key=lambda pk: abs(pk - x["pk"]))
            section, i, ends = self.sections[pk]
            item = None
            if proposals is not None:
                item = proposals.get(pk)
            elif abs(pk - x["pk"]) <= 1e-6:
                item = culvert(
                    w,
                    x,
                    section,
                    ends,
                    self.z0,
                    impact.r["flow"],
                    impact.p["maxVelocity"],
                    impact.site,
                    impact.p,
                )
            if not item:
                summary["failed"].append(x["pk"])
                impact.flags.add("CULVERT")
                continue
            if "hydrology" in item:
                result = item["hydrology"]
                basin = result["basin"]
                if basin:
                    key = tuple(basin["pour"])
                    if key in pours:
                        impact.flags.add("SAME_BASIN")
                    pours.add(key)
                    if basin["edge"]:
                        impact.r["warnings"].append("BASIN_EDGE")
                    if basin["flat"] or basin["fill"] > 0:
                        impact.r["warnings"].append("BASIN_FLAT")
                    if basin["cells"] < 10:
                        impact.r["warnings"].append("BASIN_SMALL")
                if result["method"] == "approx" or result["regime"] == "transition":
                    impact.r["warnings"].append("BACKWATER")
                if result["scour"] is None:
                    impact.r["warnings"].append("SCOUR_UNKNOWN")
                if item["count"] > 1:
                    impact.r["warnings"].append("GROUP_JET")
                if result["concrete"] and not result["extra"]:
                    impact.r["warnings"].append("PRICE_GAP")
            for prev in summary["culverts"]:
                if distance(*item["path"], *prev["path"]) < sum(
                    (v["diameter"] + 2 * v["thickness"] + 0.3) * v["count"] / 2 for v in (prev, item)
                ):
                    impact.flags.add("PIPE_SPACE")
            for key in item["conflicts"]:
                if key not in impact.hits:
                    impact.hits[key] = dict(id=key, pk=pk, index=i)
                    impact.parts[i]["services"] += 1
            summary["culverts"].append(dict(item, index=i))
            add(i, "pipes", item["cost"])
        for (i, s), span in self.spans.items():
            if span["area"] < 1e-8:
                continue
            item = treatment(impact.p, w, span)
            if item is None:
                impact.flags.add("WORK_FS")
                continue
            if not item:
                continue
            if "hydro" in w:
                item["crest"] = self.crests[i, s]
            summary["treatments"].append(dict(item, index=i, side=s))
            add(i, "walls" if item["kind"] == "wall" else "stabilization", item["cost"])
        if summary["treatments"]:
            impact.r["warnings"].append("CHECK_WORKS")
        if summary["culverts"]:
            impact.r["warnings"].append("CHECK_DISCHARGE" if "hydro" in w else "CHECK_INLET")
        return summary
