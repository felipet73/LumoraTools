"""Optional independent static verification using OpenSeesPy outside Blender.

Run in a fresh Python process. Only the reviewed geometry, input forces and
sections from frame.json are used. Q4 studies additionally use the common
condensed substructure, never the response of the Blender frame.
"""

import json
import math
from datetime import datetime
from pathlib import Path

if __package__:
    from . import frame_interfaces as interfaces
else:
    import frame_interfaces as interfaces


def build(ops, data):
    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 6)
    for i, n in enumerate(data["nodes"], 1):
        ops.node(i, *n["xyz"])
        if n["support"]:
            ops.fix(i, 1, 1, 1, *([int(n["support"] == "FIXED")] * 3))

    for master,joint in data.get("rigidLinks",[]):
        ops.rigidLink("beam",master+1,joint+1)

    # Rigid in-plane translations only. Use auxiliary joints so individual
    # frame rotations about Z are free. Lagrange enforces the linked constraints.
    tag = len(data["nodes"])
    for ids in data["diaphragms"]:
        tag += 1
        master = tag
        xyz = [data["nodes"][j]["xyz"] for j in ids]
        ops.node(master, *(sum(v[k] for v in xyz) / len(ids) for k in (0, 1)), xyz[0][2])
        ops.fix(master, 0, 0, 1, 1, 1, 0)
        aux = []
        # With a rigid floor only one slave per master is needed to fix
        # its in-plane rotation. Other redundant ties singularize Lagrange.
        links={j:t for t,j in data.get("rigidLinks",[])}
        seen=set()
        for j in ids:
            if j in links:
                if links[j] in seen:
                    continue
                seen.add(links[j])
            tag += 1
            ops.node(tag, *data["nodes"][j]["xyz"])
            ops.fix(tag, 0, 0, 1, 1, 1, 0)
            if j in links:
                # One scalar fixes the spin. Constraining both translations
                # again would give linearly dependent Lagrange equations.
                a,b=(data["nodes"][t]["xyz"] for t in (j,links[j]))
                ops.equalDOF(tag,j+1,2 if abs(a[0]-b[0])>abs(a[1]-b[1]) else 1)
            else:
                ops.equalDOF(tag, j + 1, 1, 2)
            aux.append(tag)
        ops.rigidDiaphragm(3, master, *aux)
    ops.geomTransf("Linear", 1, 0, 0, 1)
    ops.geomTransf("Linear", 2, -1, 0, 0)
    linked = {}
    for i, bar in enumerate(data["bars"], 1):
        col = bar["axis"] == 2
        factor = data["columnFactor" if col else "beamFactor"]
        b, h = bar["b"], bar["h"]
        E = 4.7e6 * math.sqrt(bar["fc"])
        a, d = sorted((b, h))
        J = d * a**3 * (1 / 3 - 0.21 * a / d * (1 - (a / d) ** 4 / 12))
        if bar.get("wall"):
            area = b * h
            ops.element(
                "ElasticTimoshenkoBeam",
                i,
                bar["i"] + 1,
                bar["j"] + 1,
                E,
                E / 2.4,
                area,
                J,
                factor * b * h**3 / 12,
                factor * h * b**3 / 12,
                5 * area / 6,
                5 * area / 6,
                2,
            )
            continue
        ends = []
        for side, index in enumerate((bar["i"], bar["j"])):
            base = current = index + 1
            arm = bar.get("offset", [0, 0, 0])
            xyz = [v + d for v, d in zip(data["nodes"][index]["xyz"], arm)]
            if any(arm):
                tag += 1
                ops.node(tag, *xyz)
                ops.rigidLink("beam", current, tag)
                linked.setdefault(base, []).append((tag, arm))
                current = tag
            # Keep all translations and unreleased global rotations. An auxiliary
            # joint lets the hinge rotate without also rotating the rigid arm.
            local = ((0, 1, 2), (1, 0, 2), (2, 1, 0))[bar["axis"]]
            free = {4 + local[d % 6 - 3] for d in bar.get("released", []) if d // 6 == side}
            if free:
                tag += 1
                ops.node(tag, *xyz)
                ops.equalDOF(current, tag, *(d for d in range(1, 7) if d not in free))
                linked.setdefault(base, []).append((tag, arm))
                current = tag
            ends.append(current)
        ops.element(
            "elasticBeamColumn",
            i,
            *ends,
            b * h,
            E,
            E / 2.4,
            J,
            factor * b * h**3 / 12,
            factor * h * b**3 / 12,
            2 if col else 1,
        )

    materials = {}
    for tag, cell in enumerate(data.get("shells", []), 1 + len(data["bars"])):
        pair = cell["t"], cell["fc"]
        if pair not in materials:
            materials[pair] = len(materials) + 1
            ops.section("ElasticMembranePlateSection", materials[pair], 4.7e6 * math.sqrt(cell["fc"]),
                        .2, cell["t"], 0.0)
        ops.element("ShellMITC4", tag, *(j+1 for j in cell["nodes"]), materials[pair])
    return linked


def reaction(ops, tag, linked):
    out = list(ops.nodeReaction(tag))
    for other, arm in linked.get(tag, []):
        load = ops.nodeReaction(other)
        for i in range(3):
            j, k = (i+1)%3, (i+2)%3
            out[i] += load[i]
            out[i+3] += load[i+3] + arm[j] * load[k] - arm[k] * load[j]
    return out


def loading(ops, data, k):
    ops.timeSeries("Linear", 1)
    ops.pattern("Plain", 1, 1)
    active = False
    for j,case,f in data.get("bearingLoads",[]):
        if case==k:
            active=True
            ops.load(j+1,*f)
    if k >= 5:
        for i, node in enumerate(data["nodes"], 1):
            x, y = node["earthquake" if k < 7 else "wind"]
            x, y = (x, 0) if k % 2 else (0, y)
            if x or y:
                active = True
                ops.load(i, x, y, 0, 0, 0, 0)
        return active
    if k == 0:
        for i,node in enumerate(data["nodes"],1):
            if node.get("wallGravity"):
                active = True
                ops.load(i,0,0,-node["wallGravity"],0,0,0)
    for cell in data.get("shells", []):
        load = -cell["loads"][k] * cell["dx"] * cell["dy"] / 4
        if load:
            active = True
            for j in cell["nodes"]:
                ops.load(j+1, 0, 0, load, 0, 0, 0)
    for i, bar in enumerate(data["bars"], 1):
        col = bar["axis"] == 2
        if k == 0 and col and bar["top"] and bar["extra"]:
            active = True
            ops.load(bar["j"] + 1, 0, 0, -bar["extra"], 0, 0, 0)
        for left, right, q in bar["intervals"]:
            p, r = q[0][k], q[1][k]
            if not (p or r):
                continue
            active = True
            if left == 0 and right == bar["length"] and p == r:
                ops.eleLoad("-ele", i, "-type", "-beamUniform", 0, 0 if col else -p, -p if col else 0)
                continue
            # Three point quadrature exactly reproduces the consistent end
            # forces of the linear segment for cubic bending interpolation.
            for t, w in ((-math.sqrt(0.6), 5 / 9), (0, 8 / 9), (math.sqrt(0.6), 5 / 9)):
                a = 0.5 * (t + 1)
                x = (left + a * (right - left)) / bar["length"]
                force = -0.5 * (right - left) * w * ((1 - a) * p + a * r)
                ops.eleLoad(
                    "-ele", i, "-type", "-beamPoint", 0, 0 if col else force, x, force if col else 0
                )
    return active


def sections(ops, bar, tag, k, case):
    """Forces on the positive face, using the independent element end actions.

    Interior OpenSees point loads are quadrature for distributed loads. Recover
    the section at L/2 by equilibrium with the actual piecewise linear q(x).
    """
    end = ops.eleResponse(tag, "localForce")
    if len(end) != 12 or not all(map(math.isfinite, end)):
        raise ValueError("OpenSees no devolvió las acciones locales de " + bar["id"])
    left = [-v for v in end[:6]]
    mid = left.copy()
    x = bar["length"] / 2
    mid[4] += x * left[2]
    mid[5] -= x * left[1]
    if k < 5:
        for a, b, q in bar["intervals"]:
            if a >= x:
                break
            width = min(x, b) - a
            start = q[0][k]
            delta = (q[1][k] - start) * width / (b - a)
            total = width * (start + delta / 2)
            if bar["axis"] == 2:
                mid[0] += total
            else:
                mid[2] += total
                mid[4] += (x - a) * total - width**2 * (start / 2 + delta / 3)
    for station, values in ((0, left), (0.5, mid), (1, list(end[6:]))):
        yield dict(id=bar["id"], case=case, station=station, values=values)


def analyze(ops, data, case):
    constrained = data.get("rigidLinks") or data["diaphragms"] or any(b.get("offset") or b.get("released") for b in data["bars"])
    ops.constraints("Lagrange" if constrained else "Plain")
    ops.numberer("RCM")
    ops.system("UmfPack")
    ops.algorithm("Linear")
    ops.integrator("LoadControl", 1.0)
    ops.analysis("Static")
    if ops.analyze(1) != 0:
        raise RuntimeError("Error de análisis en " + case)


def flexibility(ops, data):
    dofs = data["modal"]["dofs"]
    if not 0 < len(dofs) <= 192:
        raise ValueError("Cantidad de cargas unitarias fuera del alcance")
    columns = []
    for node, axis in dofs:
        build(ops, data)
        ops.timeSeries("Linear", 1)
        ops.pattern("Plain", 1, 1)
        vector = [0.0] * 6
        vector[axis] = 1.0
        ops.load(node + 1, *vector)
        analyze(ops, data, "flexibilidad XY")
        columns.append([ops.nodeDisp(j + 1)[k] for j, k in dofs])
    return columns


def interface_loads(ops, data):
    tests = interfaces.probes(data)

    def read(case):
        build(ops, data)
        if case.startswith("LM_FLEX_"):
            node, axis = tests[int(case.rsplit("_", 1)[1]) - 1]
            ops.timeSeries("Linear", 1)
            ops.pattern("Plain", 1, 1)
            vector = [0.0] * 6
            vector[axis] = 1.0
            ops.load(node + 1, *vector)
        else:
            loading(ops, data, data["cases"].index(case))
        analyze(ops, data, case)
        return [ops.nodeDisp(j + 1) for j in range(len(data["nodes"]))]

    return interfaces.couple(data, read)


def resolve(ops, data):
    if data["format"] != "lumora-frame/1" or data["units"] != "kN,m,rad":
        raise ValueError("Formato incompatible")
    rows, forces, shells = [], [], []
    loads, modal, expected = interface_loads(ops, data) if data.get("interfaces") else ({}, {}, {})
    for k, case in enumerate(data["cases"]):
        linked = build(ops, data)
        if not loading(ops, data, k) and case not in loads:
            continue
        for j, vector in loads.get(case, {}).items():
            ops.load(j + 1, *vector)
        analyze(ops, data, case)
        ops.reactions()
        for tag, cell in enumerate(data.get("shells", []), 1 + len(data["bars"])):
            raw = ops.eleResponse(tag, "stresses")
            if len(raw) != 32 or not all(map(math.isfinite, raw)):
                raise ValueError("Faltan resultantes MITC4 en " + cell["id"])
            # OpenSees integrates moments with the opposite fiber sign.
            values = [(-1 if 3 <= i < 6 else 1)*sum(raw[i::8])/4 for i in range(8)]
            shells.append(dict(id=cell["id"], case=case, values=values))
        for i, node in enumerate(data["nodes"], 1):
            row = dict(id=node["id"], case=case, displacement=ops.nodeDisp(i))
            if node["support"]:
                row["reaction"] = reaction(ops, i, linked)
            rows.append(row)
        for i, bar in enumerate(data["bars"], 1):
            if not (bar.get("wall") and data.get("wallMesh")):
                forces.extend(sections(ops, bar, i, k, case))
    if expected:
        interfaces.check_motion(data, rows, expected)
    elif data.get("modal"):
        modal = dict(modal=data["modal"], flexibility=flexibility(ops, data))
    ops.wipe()
    return dict(
        **modal, shellResults=shells, shellConvention=data.get("shellConvention","lumora-xy-bottom/1"), source="OpenSees " + ops.version(), units=data["units"], revision=data["revision"], rows=rows,
        convention="lumora-local-positive/1", sections=forces
    )


if __name__ == "__main__":
    import openseespy.opensees as op

    folder = Path(__file__).resolve().parent
    model = json.loads((folder / "frame.json").read_text(encoding="utf-8"))
    output = resolve(op, model)
    target = folder / ("OpenSees-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".json")
    with target.open("x", encoding="utf-8") as file:
        json.dump(output, file, allow_nan=False)
    print("Comparar en Blender", target)
