"""Optional standalone Windows CSI OAPI bridge for the reviewed Lumora frame packet.
Run only outside Blender. No attachment to running projects or file overwrite.
"""

import argparse
import json
import math
from datetime import datetime
from pathlib import Path

if __package__:
    from . import frame_interfaces as interfaces
else:
    import frame_interfaces as interfaces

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


def connections(m, name, bar):
    if "offset" in bar:
        # CSI centroid, identical I/J offsets in the building frame. Keep
        # the rigid-arm stiffness transformation enabled.
        arm = bar["offset"]
        call(m.FrameObj.SetInsertionPoint, name, 10, False, False, True, arm[:], arm[:], "Global")
    if "released" in bar:
        # Local y maps to CSI 3, z to CSI 2 in both beam and column axes.
        ends = [[False] * 6 for _ in range(2)]
        for d in bar["released"]:
            ends[d // 6][9 - d % 6] = True
        call(m.FrameObj.SetReleases, name, *ends, [0.0] * 6, [0.0] * 6)


def build_shells(m, data, program, names, pattern):
    """One thick shell per analytical cell. Never add area self-weight twice."""
    sections, loads, objects = {}, {}, []
    for j, cell in enumerate(data.get("shells", []), 1):
        fc, t = cell["fc"], cell["t"]
        vertical = cell.get("plane","XY") != "XY"
        if (fc, t, vertical) not in sections:
            sec = "LMQ" + str(len(sections)+1)
            mat = sec + "_C"
            call(m.PropMaterial.SetMaterial, mat, 2)
            call(m.PropMaterial.SetMPIsotropic, mat, 4.7e6 * math.sqrt(fc), .2, 1e-5)
            if program == "ETABS" and vertical:
                call(m.PropArea.SetWall, sec, 1, 2, mat, t)
            elif program == "ETABS":
                call(m.PropArea.SetSlab, sec, 0, 2, mat, t)
            else:
                call(m.PropArea.SetShell_1, sec, 2, True, mat, 0.0, t, t)
            sections[fc,t,vertical] = sec
        points = [names[i] for i in cell["nodes"]]
        area = call(m.AreaObj.AddByPoint, 4, points, "", sections[fc,t,vertical], f"LMA{j}")[-1]
        if not area or area in objects:
            raise ValueError("Identificador de área CSI ausente o repetido")
        objects.append(area)
        call(m.AreaObj.SetLocalAxes, area, 0.0)
        for k, q in enumerate(cell["loads"]):
            if q:
                for i in cell["nodes"]:
                    loads[i,k] = loads.get((i,k), 0.0) - q*cell["dx"]*cell["dy"]/4
    for (i,k), load in loads.items():
        call(m.PointObj.SetLoadForce, names[i], pattern(k), [0., 0., load, 0., 0., 0.], False)
    return objects


def shell_force(m, name, pattern):
    """CSI local 1,2 = U,V. Vertical areas use +Z for axis 2. Require four distinct corners."""
    count, *cols = call(m.Results.AreaForceShell, name, 0, 0, *[[] for _ in range(23)])
    if count != 4:
        return None  # Auto-meshing and missing stations require separate review.
    if len(cols) != 23 or any(c is None or len(c) != count for c in cols):
        raise ValueError("AreaForceShell incompleto en " + name)
    if (set(cols[0]) != {name} or len(set(cols[1])) != 1 or len(set(cols[2])) != 4
            or set(cols[3]) != {pattern} or not set(cols[4]) <= {None, "", "Static"}):
        return None
    return [math.fsum(cols[i])/4 for i in (6,7,8,13,14,15,19,20)]


def build(m, data, program, frames=None, areas=None):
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
        if n.get("wallGravity"):
            call(m.PointObj.SetLoadForce,name,pattern(0),[0.,0.,-n["wallGravity"],0.,0.,0.],False)
        for j, v in enumerate(n["earthquake"] + n["wind"]):
            if not v:
                continue
            force = [0.0] * 6
            force[j % 2] = v
            call(m.PointObj.SetLoadForce, name, pattern(j + 5), force, True)
    for i,k,vector in data.get("bearingLoads",[]):
        call(m.PointObj.SetLoadForce,names[i],pattern(k),vector,False)
    groups={}
    for master,j in data.get("rigidLinks",[]):
        groups.setdefault(master,[]).append(j)
    if groups and (not hasattr(m,"ConstraintDef") or not hasattr(m.ConstraintDef,"SetBody") or
                   not hasattr(m.PointObj,"SetConstraint")):
        raise ValueError("La API CSI instalada no permite enlaces de cuerpo rígido. Verifica esta revisión con OpenSees.")
    for master,slaves in groups.items():
        key=f"LM_BODY{master+1}"
        call(m.ConstraintDef.SetBody,key,[True]*6)
        for i in [master,*slaves]:
            call(m.PointObj.SetConstraint,names[i],key,0,False)
    for i, ids in enumerate(data["diaphragms"]):
        diaphragm = f"LM_DIA{i + 1}"
        if program == "ETABS":
            call(m.Diaphragm.SetDiaphragm, diaphragm, False)
            for j in ids:
                call(m.PointObj.SetDiaphragm, names[j], 3, diaphragm)
        else:
            call(m.ConstraintDef.SetDiaphragm, diaphragm, 3)
            for j in ids:
                call(m.PointObj.SetConstraint, names[j], diaphragm, 0, False)
    for i, b in enumerate(data["bars"]):
        factor = data["columnFactor" if b["axis"] == 2 else "beamFactor"]
        key = b["fc"], b["b"], b["h"], factor, b.get("wall", False)
        if key not in sections:
            sec = ("LMW" if b.get("wall") else "LMS") + str(len(sections) + 1)
            mat = sec + "_C"
            call(m.PropMaterial.SetMaterial, mat, 2)
            call(m.PropMaterial.SetMPIsotropic, mat, 4700000.0 * math.sqrt(b["fc"]), 0.2, 1e-5)
            call(m.PropFrame.SetRectangle, sec, mat, b["h"], b["b"])
            # Ordinary frame members use Euler–Bernoulli bending. Keep the
            # rectangular shear areas of the Timoshenko reference piers.
            shear = 1.0 if b.get("wall") else 0.0
            call(m.PropFrame.SetModifiers, sec, [1.0, shear, shear, 1.0, factor, factor, 1.0, 1.0])
            sections[key] = sec
        bar = call(m.FrameObj.AddByPoint, names[b["i"]], names[b["j"]], "", sections[key], f"LMB{i + 1}")[0]
        if not bar:
            raise ValueError("No se creó la barra " + str(i + 1))
        connections(m, bar, b)
        if frames is not None:
            if bar in frames:
                raise ValueError("Identificador de barra CSI repetido")
            frames.append(bar)
            # Explicit zero rigid-zone offsets, default CSI axes and I/M/J output.
            call(m.FrameObj.SetEndLengthOffset, bar, False, 0.0, 0.0, 0.0)
            call(m.FrameObj.SetOutputStations, bar, 2, 0.0, 3, False, False)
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
    shells = build_shells(m, data, program, names, pattern)
    if areas is not None:
        areas.extend(shells)
    if data.get("interfaces"):
        for case in data["active"]:
            pattern(data["cases"].index(case))
    for i, (case, factors) in enumerate(data["factors"].items()):
        if case in data["cases"]:
            continue
        combo = f"LM_COMB_{i + 1}"
        call(m.RespCombo.Add, combo, 0)
        for k, scale in enumerate(factors):
            if scale and k in patterns:
                call(m.RespCombo.SetCaseList, combo, 0, patterns[k], scale)
        print(combo, "=", case)
    if frames is not None:
        for index, (node, axis) in enumerate(interfaces.probes(data)):
            name = f"LM_FLEX_{index + 1}"
            call(m.LoadPatterns.Add, name, 8, 0.0, True)
            vector = [0.0] * 6
            vector[axis] = 1.0
            call(m.PointObj.SetLoadForce, names[node], name, vector, True)
    return names, patterns


def section_forces(m, bar, name, pattern, case):
    """Map default CSI axes of newly created positive orthogonal members.

    Beam (1,2,3) = (x,z,-y), column = (x,-z,y). Retain positive-face
    signs. Don't interpolate across discontinuities or merge split stations.
    """
    results = call(m.Results.FrameForce, name, 0, 0, *[[] for _ in range(13)])
    count, *columns = results
    if count == 0:
        return
    if len(columns) != 13 or any(column is None or len(column) != count for column in columns):
        raise ValueError("FrameForce incompleto en " + name)
    matches = {0: [], 0.5: [], 1: []}
    for obj, distance, _, _, label, step, _, p, v2, v3, t, m2, m3 in zip(*columns):
        if obj != name or label != pattern or step not in (None, "", "Static"):
            raise ValueError("Caso o paso incompatible en " + name)
        x = distance / bar["length"]
        if not -1e-7 <= x <= 1 + 1e-7:
            raise ValueError("Estación fuera de la barra " + name)
        for station in matches:
            if abs(station - x) <= 1e-7:
                values = ([p, v3, -v2, t, m3, -m2] if bar["axis"] == 2
                          else [p, -v3, v2, t, -m3, m2])
                matches[station].append([float(v) for v in values])
    for station, options in matches.items():
        if len(options) == 1:
            yield dict(id=bar["id"], case=case, station=station, values=options[0])


def apply_interfaces(m, data, names, patterns):
    """Replace the surrogate pier contribution through equilibrated joint loads.

    Keep the final static load cases in the new CSI file. The unit patterns
    are calculation helpers and are never included in design combinations.
    """
    active_nodes = {j for j, _ in interfaces.probes(data)}

    def read(label):
        case = label if label.startswith("LM_FLEX_") else patterns[data["cases"].index(label)]
        call(m.Results.Setup.DeselectAllCasesAndCombosForOutput)
        call(m.Results.Setup.SetCaseSelectedForOutput, case)
        values = [[0.0] * 6 for _ in names]
        for i in active_nodes:
            row = call(m.Results.JointDispl, names[i], 0, 0, *[[] for _ in range(11)])
            if row[0] != 1 or row[1][0] != names[i] or row[3][0] != case:
                raise ValueError("Respuesta de interfaz ambigua en " + case)
            values[i] = [float(v[0]) for v in row[6:12]]
        return values

    loads, extra, expected = interfaces.couple(data, read)
    call(m.SetModelIsLocked, False)
    for case, case_loads in loads.items():
        pattern = patterns[data["cases"].index(case)]
        for i, vector in case_loads.items():
            if any(vector):
                call(m.PointObj.SetLoadForce, names[i], pattern, vector, False)
    call(m.File.Save)
    call(m.Analyze.RunAnalysis)
    return extra, expected


def extract(m, data, program, names, patterns, frames=None, areas=None):
    shells = []
    if len(areas or []) != len(data.get("shells", [])):
        raise ValueError("Faltan áreas del modelo CSI")
    out, forces = [], []
    if frames is not None and len(frames) != len(data["bars"]):
        raise ValueError("Faltan barras del modelo CSI")
    extra, expected = {}, {}
    if data.get("interfaces"):
        if frames is None:
            raise ValueError("Las membranas requieren la opción --resolver")
        extra, expected = apply_interfaces(m, data, names, patterns)
    for k, case in patterns.items():
        call(m.Results.Setup.DeselectAllCasesAndCombosForOutput)
        call(m.Results.Setup.SetCaseSelectedForOutput, case)
        for cell, name in zip(data.get("shells", []), areas or []):
            values = shell_force(m, name, case)
            if values is not None:
                shells.append(dict(id=cell["id"], case=data["cases"][k], values=values))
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
        if frames is not None:
            for b, name in zip(data["bars"], frames):
                if not (b.get("wall") and data.get("wallMesh")):
                    forces.extend(section_forces(m, b, name, case, data["cases"][k]))
    report = dict(source=program, units="kN,m,rad", revision=data["revision"], rows=out)
    if areas:
        report.update(shellConvention=data.get("shellConvention","lumora-xy-bottom/1"), shellResults=shells)
    if frames is not None:
        report.update(convention="lumora-local-positive/1", sections=forces)
        if expected:
            interfaces.check_motion(data, out, expected)
            report.update(extra)
        elif data.get("modal"):
            dofs = data["modal"]["dofs"]
            columns = []
            for index in range(len(dofs)):
                case = f"LM_FLEX_{index + 1}"
                call(m.Results.Setup.DeselectAllCasesAndCombosForOutput)
                call(m.Results.Setup.SetCaseSelectedForOutput, case)
                displacements = {}
                for j, _ in dofs:
                    if j in displacements:
                        continue
                    row = call(m.Results.JointDispl, names[j], 0, 0, *[[] for _ in range(11)])
                    if row[0] != 1 or row[3][0] != case or row[1][0] != names[j]:
                        raise ValueError("Respuesta unitaria ambigua en " + case)
                    displacements[j] = [float(v[0]) for v in row[6:8]]
                columns.append([displacements[j][k] for j, k in dofs])
            report.update(modal=data["modal"], flexibility=columns)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("program", choices=TARGETS)
    parser.add_argument("--resolver", action="store_true")
    args = parser.parse_args()
    folder = Path(__file__).resolve().parent
    data = json.loads((folder / "frame.json").read_text(encoding="utf-8"))
    if data["format"] != "lumora-frame/1" or data["units"] != "kN,m,rad":
        raise ValueError("Formato incompatible")
    if data.get("interfaces") and not args.resolver:
        parser.error("Las membranas necesitan --resolver para equilibrar sus cargas en dos análisis.")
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
    frames = [] if args.resolver else None
    areas = []
    names, patterns = build(m, data, args.program, frames, areas)
    output = folder / (args.program + "-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    output.mkdir(exist_ok=False)
    call(m.File.Save, str(output / ("Lumora" + suffix)))
    print("Modelo creado en", output)
    if args.resolver:
        call(m.Analyze.RunAnalysis)
        report = extract(m, data, args.program, names, patterns, frames, areas)
        (output / "resultados.json").write_text(json.dumps(report, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
