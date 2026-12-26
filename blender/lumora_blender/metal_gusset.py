"""Trial welded, unslotted circular HSS terminations. Plate dimensions in mm.
Two parallel fins, transverse end plate, column-only vertical welds.
The central diamond has four radial faces and no analytical restraint.
"""

from math import ceil, hypot, pi, sqrt
from . import metal_member as steel
from .structural_loads import checked

PLATES = (12, 14, 16, 18, 20, 22, 25, 28, 32, 36, 40, 45, 50, 56, 60, 65, 70, 75, 80, 90, 100)


def buckling(fy, L, t):
    fe = pi**2 * steel.E / (sqrt(12) * L / t) ** 2
    return fy * 0.658 ** (fy / fe) if fy / fe <= 2.25 else 0.877 * fe


def choose(candidates):
    """First passing trial or the least overstressed evaluated detail."""
    best = None
    for trial in candidates:
        key = max(trial["checks"], key=trial["checks"].get)
        trial.update(peak=trial["checks"][key], critical=key)
        if trial["peak"] <= 1:
            return trial
        if best is None or trial["peak"] < best["peak"]:
            best = trial
    return best or dict(error="Sin espacio o espesores compatibles para la unión")


def interface(d, fy, fu, limit):
    # Full CJP to a stiff transverse plate. Two symmetric supporting fins.
    # Conservative strip under the tube with the full resultant at midspan.
    W = d["d"]
    pitch = 2 * W / 3
    side = ceil((W + 40) / 10) * 10
    T, C, M = d["transferT"], d["transferC"], d["expectedM"]
    # Integrate the absolute normal traction of the elastic annulus under
    # pure flexure: integral |M y / I| dA = M Zp / I. Bound the moment of
    # a full-width strip for any location, including the two overhangs.
    inner = W - 2 * d["te"]
    inertia = pi * (W**4 - inner**4) / 64
    plastic = (W**3 - inner**3) / 6
    point = max(T, C, M * plastic / inertia)
    lever = max(pitch / 4, (W - pitch) / 2)
    cap = choose(
        dict(
            t=t,
            checks={
                "Tapa · flexión": point * lever / (0.9 * fy * W * t * t / 6),
                "Tapa · corte": point / (0.9 * 0.6 * fy * W * t),
                "Tapa · punzonamiento": point / (0.75 * 0.6 * fu * pi * W * t),
            },
        )
        for t in limit
    )
    return dict(width=W, pitch=pitch, side=side, cap=cap)


def common(d, g, fy, fu, t, length):
    W = g["width"]
    T, C, M = d["transferT"], d["transferC"], d["expectedM"]
    # Transverse full-width contact, no credit for 30-degree spreading past
    # the end plate, no longitudinal slot, holes or shear-lag exemption.
    A = 2 * t * W
    stress = max(T, C, 2 * M / g["pitch"], 6 * M / W) / A
    return {
        "J4 · fluencia": T / (0.9 * fy * A),
        "J4 · fractura": T / (0.75 * fu * A),
        "E3 · pandeo": C / (0.9 * buckling(fy, length, t) * A),
        "Flexión en plano": M / (0.9 * fy * 2 * t * W**2 / 6),
        "Par entre placas": M / (0.9 * fy * t * W * g["pitch"]),
        "J2 · interfaz SRPC": stress / min(0.9 * fy, 0.75 * fu),
    }


def end_trials(d, g, fy, fu, limit, x, z, face, gap, receiver, span, seat, k):
    # Column-only welds. Each fin receives 1/2 of the axial force, or
    # the transverse couple, or 1/2 of the in-plane bending moment.
    W = g["width"]
    minimum = seat
    for t in limit:
        if t + 20 > g["pitch"]:
            continue

        lo, hi = steel.fillet_limits(min(t, receiver), max(t, receiver))
        hi = min(int(hi), int((g["pitch"] - t - 4) / 2))
        if hi < lo:
            continue
        for depth in range(300, int(0.45 * span - gap) + 1, 50):
            # Keep the whole root on the column side of the end plate.
            seat = max(minimum, ceil((face * x + (gap + depth) * z + 20) / 10) * 10)
            arm = seat - face / x + z * W / (2 * x)
            checks = common(d, g, fy, fu, t, k * arm)
            # Ensure the loaded edge is within the two root projections.
            if gap + depth < seat * z + x * W / 2:
                continue
            ecc = abs(x * (gap + depth / 2) - z * face)
            p = max(d["transferT"] / 2, d["transferC"] / 2, d["expectedM"] / g["pitch"])

            # Elastic line group per fin. Demand maxima at one of two tips.
            def line(L):
                return max(hypot(p * x / L + 6 * p * ecc / L**2, p * z / L), 3 * d["expectedM"] / L**2)

            leg = lo
            while leg < hi and line(depth - 2 * leg) > 2 * steel.fillet_per_mm(leg, fy, fu):
                leg += 1
            effective = depth - 2 * leg
            shear = line(effective)
            yield dict(
                t=t,
                seat=seat,
                leg=leg,
                depth=depth,
                arm=arm,
                ecc=ecc,
                checks={
                    **checks,
                    "J2 · filete vertical": shear / (2 * steel.fillet_per_mm(leg, fy, fu)),
                    "J4 · raíz": line(depth) / (0.9 * 0.6 * fy * t),
                    "Soporte local": shear / (0.9 * 0.6 * fy * receiver),
                    "Longitud de filete": 4 * leg / effective,
                    "Interfaz · separaciones": (2 * leg + t + 8) / g["pitch"],
                    "Tapa · ancho": (g["pitch"] + t + 8) / g["side"],
                },
            )


def corner(d, g, fy, fu, limit, x, z, col, gap, k, lower=False):
    depth, b, tw, tf = col["section"]
    strong = col["web"] == "XY".index(d["axis"])
    face = (depth if strong else tw) / 2
    receiver = tf if strong else tw
    jacket = col.get("jacket") if lower and not strong else None
    if jacket:
        face = b / 2
        receiver = jacket["side"]
        fy, fu = min(fy, 220), min(fu, 400)
    width = b if strong else depth - 2 * tf
    seat = (
        ceil(
            max((face + z * g["side"] / 2 + 25) / x, (gap + x * g["side"] / 2 + 25) / z, 2 * g["width"])
            / 10
        )
        * 10
    )
    trial = choose(
        c
        for c in end_trials(d, g, fy, fu, limit, x, z, face, gap, receiver, col["length"], seat, k)
        if g["pitch"] + c["t"] + 2 * c["leg"] + (32 if jacket else 12) <= width
        and (not jacket or gap + c["depth"] + 2 * c["leg"] <= jacket["height"])
    )
    trial.update(
        face=face,
        gap=gap,
        seat=trial.get("seat", seat),
        support="Chapa lateral" if jacket else "Ala" if strong else "Alma",
        column=col["name"],
    )
    return trial


def center(d, g, fy, fu, limit, x, z, hub):
    # Opposing equal arm forces: equilibrium at the center. Superimpose two
    # uniaxial stress fields over the common width, one in tension and the
    # other in compression. Include the post-buckled state and both signs.
    W = g["width"]
    T = d["transferT"]
    for t in limit:
        if t + 20 > g["pitch"]:
            continue
        A = 2 * t * W
        vm = tau = 0.0
        for C in (d["transferC"], d["post"]):
            sx, sz, txz = (T - C) * x * x / A, (T - C) * z * z / A, (T + C) * x * z / A
            vm = max(vm, sqrt(sx * sx + sz * sz - sx * sz + 3 * txz**2))
            tau = max(tau, abs(txz))
        yield dict(
            t=t,
            vm=vm,
            tau=tau,
            checks={
                **common(d, g, fy, fu, t, 2 * hub),
                "Cruce · von Mises": vm / (0.9 * fy),
                "Cruce · cortante": tau / (0.9 * 0.6 * fy),
                "Tapa · ancho": (g["pitch"] + t + 8) / g["side"],
            },
        )


def design(model, members, o):
    maximum = checked(o["gussetMax"], "placa máxima", 12, 100)
    limit = [t for t in PLATES if t <= maximum]
    k = checked(o["gussetK"], "K de cartela", 1, 2)
    fy, fu = steel.GRADES[o["grade"]]
    cols = {
        (m[key], side): m for m in members if m["kind"] == "COLUMN" for side, key in enumerate(("i", "j"))
    }
    gaps = {}
    for m in members:
        if m["kind"] == "BEAM":
            for node in (m["i"], m["j"]):
                gaps[node] = max(gaps.get(node, 0), m["section"][0] / 2 + 90)
    bays = []
    rows = model["braces"]
    for number, (a, b) in enumerate(zip(rows[::2], rows[1::2])):
        # Common detail uses the more demanding diagonal regardless of sign.
        d = dict(
            a, transferT=max(a["transferT"], b["transferT"]), transferC=max(a["transferC"], b["transferC"])
        )
        g = interface(d, fy, fu, limit)
        i, j = (model["nodes"][a[key]] for key in ("i", "j"))
        z = (j[2] - i[2]) / d["length"]
        x = abs(j["XY".index(d["axis"])] - i["XY".index(d["axis"])]) / d["length"]
        hub = ceil((g["side"] / 2 + 20) * max(x / z, z / x) / 10) * 10
        cross = choose(center(d, g, fy, fu, limit, x, z, hub))
        g.update(
            name=a["name"],
            axis=a["axis"],
            level=a["level"],
            hub=hub,
            cross=cross,
            ends=[],
            T=d["transferT"],
            C=d["transferC"],
            M=d["expectedM"],
            buckling=d["buckling"],
            post=d["post"],
        )
        for row in (a, b):
            row["bay"] = number
            for side, node in enumerate((row["i"], row["j"])):
                end = corner(
                    d, g, fy, fu, limit, x, z, cols[node, side], gaps.get(node, 120), k, lower=not side
                )
                end["node"] = node
                end["free"] = d["length"] / 2 - hub - end["seat"] - 2 * g["cap"]["t"]
                if end["free"] < d["d"]:
                    end["error"] = "Sin longitud de tubo libre entre tapas"
                g["ends"].append(end)
        items = [g["cap"], cross, *g["ends"]]
        g["failed"] = sum("error" in part or part["peak"] > 1 for part in items)
        g["peak"] = max(part.get("peak", 0) for part in items)
        bays.append(g)
    return bays
