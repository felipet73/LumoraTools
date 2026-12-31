"""Independent OpenSees reference for the rigid eight-storey benchmark.
Place actual master joints at eccentric centres. Probe the 24 floor coordinates
directly, independent of the nodal mass transform and the reference XY packet.
"""

import numpy as np
from analytical_addon import frame_opensees, frame_spectrum as sp


def check(ops, data, model, key):
    frame_opensees.build(ops, data)
    result = model["result"]
    axis = "XY".index(key[0])
    case = result["nec"]["cases"][key]
    tag = len(data["nodes"])
    centers = []
    for row, floor in zip(case["rows"], result["floors"]):
        master = tag + 1
        tag += 1 + len(floor["ids"])
        x, y = floor["center"]
        mass = (floor["dead"] + floor["storageWeight"]) / 9.80665
        inertia = mass * sum(
            w * ((data["nodes"][idx]["xyz"][0] - x) ** 2 + (data["nodes"][idx]["xyz"][1] - y) ** 2)
            for w, idx in zip(floor["shares"], floor["ids"])
        )
        moved = 100000 + master
        ops.node(moved, x + (row["e"] if axis else 0), y + (0 if axis else row["e"]), row["z"])
        ops.fix(moved, 0, 0, 1, 1, 1, 0)
        ops.rigidDiaphragm(3, master, moved)
        ops.mass(moved, mass, mass, 0, 0, 0, inertia)
        centers.append((moved, mass, inertia))
    # Flexibility in independent coordinates at the shifted floor centres.
    columns, local = [], []
    for index, (n, mass, inertia) in enumerate(centers):
        for dof in (0, 1, 5):
            ops.wipeAnalysis()
            ops.timeSeries("Linear", 1)
            ops.pattern("Plain", 1, 1)
            unit = [0.0] * 6
            unit[dof] = 1.0
            ops.load(n, *unit)
            frame_opensees.analyze(ops, data, "shifted centres")
            columns.append([ops.nodeDisp(j, d) for j, _, _ in centers for d in (1, 2, 6)])
            local.append([ops.eleResponse(i+1, "localForce") for i in range(len(data["bars"]))])
            ops.remove("loadPattern", 1)
            ops.remove("timeSeries", 1)
            ops.reset()
    root = np.sqrt([x for _, m, I in centers for x in (m, m, I)])
    mu, vec = np.linalg.eigh(np.asarray(columns) * np.outer(root, root))
    sl = slice(-1, -case["modes"] - 1, -1)
    eigen = 1 / mu[sl]
    periods = 2 * np.pi / np.sqrt(eigen)
    np.testing.assert_allclose(periods, case["periods"], rtol=1e-6)
    shapes = (vec[:, sl].T / root).reshape(-1, len(centers), 3)
    weights = np.array([[m, m, I] for _, m, I in centers])
    gamma = (shapes[:, :, axis] @ weights[:, axis]) / (shapes**2 * weights).sum(axis=(1, 2))
    site = result["spectralSite"]
    sa = []
    for j, t in enumerate(periods):
        s = sp.loads.spectrum(site["zone"], site["soil"], site["region"], float(t))
        sa.append(
            s["Sa"] if not j or t >= s["T0"] else s["Z"] * s["Fa"] * (1 + (s["eta"] - 1) * t / s["T0"])
        )
    a = shapes * (9.80665 * gamma * np.array(sa))[:, None, None]
    forces = a * weights
    u = a / np.array(eigen)[:, None, None]
    e = np.array([r["e"] for r in case["rows"]]) * (1 if axis else -1)
    arm = 6.0 if axis else 2.0
    central = u[:, :, axis] - u[:, :, 2] * e
    torque = (forces[:, :, 2] + forces[:, :, axis] * e)[:, ::-1].cumsum(axis=1)[:, ::-1]
    shear = forces[:, :, axis][:, ::-1].cumsum(axis=1)[:, ::-1]
    d = site["r" + key[0].lower()]
    minimum = result["nec"]["minimum"] * result["seismic"]["directions"][key[0].lower()]["base"]
    for method in ("CQC", "SRSS"):
        r = np.sqrt(eigen[:, None] / eigen)
        corr = 0.02 * (1 + r) * r**1.5 / ((1 - r * r) ** 2 + 0.01 * r * (1 + r) ** 2)
        if method == "SRSS":
            corr = np.eye(len(eigen))

        def peak(v):
            return np.sqrt(np.diag(v.T @ corr @ v))

        def drift(v):
            return peak(np.diff(v, axis=1, prepend=0) / 3)

        q = drift(central) * np.array([r["P"] for r in case["rows"]]) / peak(shear)
        scale = max(minimum / peak(shear)[0], 1 / d) * np.where(q >= 0.1, 1 / (1 - q), 1)
        if method == "CQC":
            # Direct OpenSees i/j end forces from independent load probes. No
            # section interpolation or local stiffness functions from Blender.
            actions = forces.reshape(len(periods), -1) @ np.array(local).reshape(len(columns), -1)
            multiplier = result["nec"]["design"]["factors"][key] * max(minimum / peak(shear)[0], 1 / d)
            peaks = np.sqrt(np.maximum(0, (actions * (corr @ actions)).sum(axis=0))) * multiplier
            sign = ("X+", "X-", "Y+", "Y-").index(key)
            expected = []
            for bar, member in zip(model["bars"], result["memberSpectrum"]):
                first = np.array(member["coeff"][sign])
                last = first.copy()
                L = bar["length"]
                last[4] += L * (2 * first[6] + L * first[2])
                last[5] += L * (-2 * first[7] + L * first[1])
                expected.extend(np.sqrt(np.maximum(0, np.r_[first[:6], last[:6]])))
            np.testing.assert_allclose(peaks, expected, rtol=1e-5, atol=1e-6)
            print("OpenSees member CQC", key, len(expected), "PASS")
        for field, calc in [
            ("q", q),
            ("torque", peak(torque) * scale),
            ("shear", peak(shear) * scale),
            ("low", drift(central + (-1 if axis else 1) * arm * u[:, :, 2]) * scale * 0.75 * d),
            ("high", drift(central + (1 if axis else -1) * arm * u[:, :, 2]) * scale * 0.75 * d),
        ]:
            np.testing.assert_allclose(
                calc, [row[method][field] for row in case["rows"]], rtol=1e-6, atol=1e-9
            )
    ops.wipe()
    print("OpenSees shifted floors", key, "PASS")
