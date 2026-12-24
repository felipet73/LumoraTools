"""Optional standalone Windows CSI OAPI bridge for the reviewed Lumora frame packet.
Run only outside Blender. No attachment to running projects or file overwrite.
"""

import argparse
import json
import math
from datetime import datetime
from pathlib import Path

TARGETS = {
    "ETABS": ("ETABSv1", "CSI.ETABS.API.ETABSObject", ".edb"),
    "SAP2000": ("SAP2000v1", "CSI.SAP2000.API.SapObject", ".sdb"),
}


def call(method, *args):
    answer = method(*args)
    values = list(answer) if isinstance(answer, (list, tuple)) else [answer]
    code = values.pop()
    if code != 0:
        raise RuntimeError(f"CSI · {getattr(method, '__name__', 'API')} · código {code}")
    return values


def build(m, data, program):
    """All points and loads in building axes. Self-weight is explicit in D."""
    names = []
    sections = {}
    patterns = {}

    def pattern(k):
        if k not in patterns:
            name = "LM_" + data["cases"][k]
            # A prescribed seismic vector is a static load, not an auto-code pattern.
            call(m.LoadPatterns.Add, name, 1 if k == 0 else 3 if k == 1 else 8, 0.0, True)
            patterns[k] = name
        return patterns[k]

    for i, n in enumerate(data["nodes"]):
        name = call(m.PointObj.AddCartesian, *n["xyz"], "", f"LMN{i + 1}", "Global", True)[0]
        if not name or name in names:
            raise ValueError("No se pudo crear un nudo independiente")
        names.append(name)
        if n["support"]:
            call(m.PointObj.SetRestraint, name, [True] * 3 + [n["support"] == "FIXED"] * 3)
        for j, v in enumerate(n["earthquake"] + n["wind"]):
            if not v:
                continue
            force = [0.0] * 6
            force[j % 2] = v
            call(m.PointObj.SetLoadForce, name, pattern(j + 5), force, True)
    for i, ids in enumerate(data["diaphragms"]):
        diaphragm = f"LM_DIA{i + 1}"
        if program == "ETABS":
            call(m.Diaphragm.SetDiaphragm, diaphragm, False)
            for j in ids:
                call(m.PointObj.SetDiaphragm, names[j], 3, diaphragm)
        else:
            call(m.ConstraintDef.SetDiaphragm, diaphragm, 3)
            for j in ids:
                call(m.PointObj.SetConstraint, names[j], diaphragm)
    for i, b in enumerate(data["bars"]):
        factor = data["columnFactor" if b["axis"] == 2 else "beamFactor"]
        key = b["fc"], b["b"], b["h"], factor, b.get("wall", False)
        if key not in sections:
            sec = ("LMW" if b.get("wall") else "LMS") + str(len(sections) + 1)
            mat = sec + "_C"
            call(m.PropMaterial.SetMaterial, mat, 2)
            call(m.PropMaterial.SetMPIsotropic, mat, 4700000.0 * math.sqrt(b["fc"]), 0.2, 1e-5)
            call(m.PropFrame.SetRectangle, sec, mat, b["h"], b["b"])
            call(m.PropFrame.SetModifiers, sec, [1.0, 1.0, 1.0, 1.0, factor, factor, 1.0, 1.0])
            sections[key] = sec
        bar = call(m.FrameObj.AddByPoint, names[b["i"]], names[b["j"]], "", sections[key], f"LMB{i + 1}")[0]
        if not bar:
            raise ValueError("No se creó la barra " + str(i + 1))
        for a, c, q in b["intervals"]:
            for k, (v0, v1) in enumerate(zip(*q)):
                if not v0 and not v1:
                    continue
                # Global Z, relative distances. Preserve adjacent load intervals.
                call(
                    m.FrameObj.SetLoadDistributed,
                    bar,
                    pattern(k),
                    1,
                    6,
                    max(0.0, a / b["length"]),
                    min(1.0, c / b["length"]),
                    -v0,
                    -v1,
                    "Global",
                    True,
                    False,
                )
        if b["axis"] == 2 and b["top"] and b["extra"]:
            call(
                m.PointObj.SetLoadForce,
                names[b["j"]],
                pattern(0),
                [0.0, 0.0, -b["extra"], 0.0, 0.0, 0.0],
                False,
            )
    for i, (case, factors) in enumerate(data["factors"].items()):
        if case in data["cases"]:
            continue
        combo = f"LM_COMB_{i + 1}"
        call(m.RespCombo.Add, combo, 0)
        for k, scale in enumerate(factors):
            if scale and k in patterns:
                call(m.RespCombo.SetCaseList, combo, 0, patterns[k], scale)
        print(combo, "=", case)
    return names, patterns


def extract(m, data, program, names, patterns):
    out = []
    for k, case in patterns.items():
        call(m.Results.Setup.DeselectAllCasesAndCombosForOutput)
        call(m.Results.Setup.SetCaseSelectedForOutput, case)
        for n, name in zip(data["nodes"], names):
            row = dict(id=n["id"], case=data["cases"][k])
            for field, method in (("displacement", m.Results.JointDispl), ("reaction", m.Results.JointReact)):
                if field == "reaction" and not n["support"]:
                    continue
                result = call(method, name, 0, 0, *[[] for _ in range(11)])
                if result[0] != 1 or result[3][0] != case:
                    raise ValueError(f"Revisa el resultado de {case} en {name}")
                row[field] = [float(v[0]) for v in result[6:12]]
            out.append(row)
    return dict(source=program, units="kN,m,rad", revision=data["revision"], rows=out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", choices=TARGETS)
    parser.add_argument("--resolver", action="store_true")
    args = parser.parse_args()
    folder = Path(__file__).resolve().parent
    data = json.loads((folder / "frame.json").read_text(encoding="utf-8"))
    if data["format"] != "lumora-frame/1" or data["units"] != "kN,m,rad":
        raise ValueError("Formato incompatible")
    import comtypes.client
    from comtypes import gen

    library, progid, suffix = TARGETS[args.program]
    helper = comtypes.client.CreateObject(library + ".Helper")
    helper = helper.QueryInterface(getattr(gen, library).cHelper)
    app = helper.CreateObjectProgID(progid)
    call(app.ApplicationStart)
    m = app.SapModel
    call(m.InitializeNewModel, 6)
    call(m.File.NewBlank)
    names, patterns = build(m, data, args.program)
    output = folder / (args.program + "-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    output.mkdir(exist_ok=False)
    call(m.File.Save, str(output / ("Lumora" + suffix)))
    print("Modelo creado en", output)
    if args.resolver:
        call(m.Analyze.RunAnalysis)
        report = extract(m, data, args.program, names, patterns)
        (output / "resultados.json").write_text(json.dumps(report, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
