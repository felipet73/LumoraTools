"""Optional independent static verification using OpenSeesPy outside Blender.

Run in a fresh Python process. Only the reviewed geometry, input forces and
sections from frame.json are used. No Lumora stiffness matrices or results.
"""

import json
import math
from datetime import datetime
from pathlib import Path


def build(ops, data):
    ops.wipe()
    ops.model("basic", "-ndm", 3, "-ndf", 6)
    for i, n in enumerate(data["nodes"], 1):
        ops.node(i, *n["xyz"])
        if n["support"]:
            ops.fix(i, 1, 1, 1, *([int(n["support"] == "FIXED")] * 3))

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
        for j in ids:
            tag += 1
            ops.node(tag, *data["nodes"][j]["xyz"])
            ops.fix(tag, 0, 0, 1, 1, 1, 0)
            ops.equalDOF(tag, j + 1, 1, 2)
            aux.append(tag)
        ops.rigidDiaphragm(3, master, *aux)
    ops.geomTransf("Linear", 1, 0, 0, 1)
    ops.geomTransf("Linear", 2, -1, 0, 0)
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
        ops.element(
            "elasticBeamColumn",
            i,
            bar["i"] + 1,
            bar["j"] + 1,
            b * h,
            E,
            E / 2.4,
            J,
            factor * b * h**3 / 12,
            factor * h * b**3 / 12,
            2 if col else 1,
        )


def loading(ops, data, k):
    ops.timeSeries("Linear", 1)
    ops.pattern("Plain", 1, 1)
    active = False
    if k >= 5:
        for i, node in enumerate(data["nodes"], 1):
            x, y = node["earthquake" if k < 7 else "wind"]
            x, y = (x, 0) if k % 2 else (0, y)
            if x or y:
                active = True
                ops.load(i, x, y, 0, 0, 0, 0)
        return active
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


def resolve(ops, data):
    if data["format"] != "lumora-frame/1" or data["units"] != "kN,m,rad":
        raise ValueError("Formato incompatible")
    rows = []
    for k, case in enumerate(data["cases"]):
        build(ops, data)
        if not loading(ops, data, k):
            continue
        ops.constraints("Lagrange" if data["diaphragms"] else "Plain")
        ops.numberer("RCM")
        ops.system("UmfPack")
        ops.algorithm("Linear")
        ops.integrator("LoadControl", 1.0)
        ops.analysis("Static")
        if ops.analyze(1) != 0:
            raise RuntimeError("Error de análisis en " + case)
        ops.reactions()
        for i, node in enumerate(data["nodes"], 1):
            row = dict(id=node["id"], case=case, displacement=ops.nodeDisp(i))
            if node["support"]:
                row["reaction"] = ops.nodeReaction(i)
            rows.append(row)
    ops.wipe()
    return dict(
        source="OpenSees " + ops.version(), units=data["units"], revision=data["revision"], rows=rows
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
