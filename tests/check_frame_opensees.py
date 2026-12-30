"""Run separately with OpenSeesPy installed. No external solvers needed in Blender."""

import math
from importlib import import_module

import openseespy.opensees as ops
from test_frame import SITE, bay, exchange, fe, geo, part
from test_frame_spectrum import building as tower

frame_opensees = import_module("analytical_addon.frame_opensees")


def building():
    parts = []
    for x in (0, 6, 12):
        for y in (0, 4):
            parts.append(part(f"C{x}{y}", geo.COLUMN, x, y, 3, 0.4, 0.4, 6, wx=2, wy=3))
            parts.append(part(f"Z{x}{y}", geo.FOOTING, x, y, -0.25, 1.8, 1.8, 0.5))
    for z in (3, 6):
        parts.append(part(f"L{z}", geo.SLAB, 6, 2, z - 0.1, 12, 4, 0.2, live=2, dead=1.5))
        for x in (0, 6, 12):
            parts.append(part(f"Y{x}-{z}", geo.BEAM, x, 2, z - 0.25, 0.3, 3.6, 0.5))
        for y in (0, 4):
            parts.append(part(f"X{y}-{z}", geo.BEAM, 6, y, z - 0.25, 11.6, 0.3, 0.5))
    return parts


def portal():
    parts = bay()
    parts[0].update(wx=2.0, wy=-1.0, fixed=12.0)
    parts[2].update(support="PIN")
    parts[-1].update(roof=1.5, rain=0.5, hail=2.0)
    return parts


def check_modes(study):
    stats = study["stats"][0]
    # A close pair is assessed as a subspace, never approved as two isolated periods.
    groups = [g for g in study["matches"][0] if g["state"] == "Grupo por revisar"]
    assert all(g.get("subspace", 0) > 0.99999 for g in groups)
    assert stats["outside"] == 0 and stats["missing"] == len(groups)


for fixture in (portal, building, tower):
    for rigid in (False, True):
        parts = fixture()
        model = geo.generate(parts)
        target = 95 if fixture is tower else 90
        model["input"] = dict(modalTarget=target)
        fe.solve(model, SITE, 0.5, 0.8, rigid)
        model.update(format="lumora-frame/1", input=dict(parts=parts, site=SITE, rigid=rigid, modalTarget=target), basis=[1.0, 0.0])
        results = frame_opensees.resolve(ops, exchange.exchange_data(model))
        comparison = exchange.compare(model, results)
        print(fixture.__name__, rigid, comparison["summary"])
        assert comparison["count"] == len(model["nodes"]) * (9 if fixture is portal else 4 if fixture is tower else 6)
        assert {row["station"] for row in comparison["rows"] if row["kind"] == "section"} == {0, 0.5, 1}
        assert max(abs(row["difference"]) for row in comparison["rows"]) < 1e-6
        review = exchange.review(model, results)
        stats = review["stats"][0]
        lateral = review["seismic"][0]["groups"]
        assert all(g["outside"] == g["missing"] == 0 for g in lateral), lateral[0]["notes"]
        for axis in ("x", "y"):
            case = next(g for g in lateral if g["case"] == "E" + axis.upper())
            component = "xy".index(axis)
            shear = model["result"]["seismic"]["directions"][axis]["base"]
            assert math.isclose(case["rows"][component]["b"], shear, rel_tol=1e-6)
            last, z = 0, 0
            for floor in model["result"]["floors"]:
                drift = next(r for r in case["rows"] if f"z {floor['z']:g} m" in r["label"]
                             and r["label"].endswith(axis.upper()))
                mean = floor[axis]["displacement"]
                assert math.isclose(drift["b"], 1e6*(mean-last)/(floor["z"]-z), abs_tol=1e-6)
                last, z = mean, floor["z"]
        assert review["design"]
        for combo in [*review["design"], review["service"]]:
            pair = combo["stats"][0]
            assert {"reaction", "displacement", "section"}.issubset(pair["byKind"])
            assert pair["compared"] > 0 and pair["outside"] == pair["missing"] == 0
        modal = model["result"]["modal"]
        modes = len(modal["periods"])
        assert modal["reached"] and min(modal["coverage"]) >= target - 1e-8
        if fixture is tower:
            assert modes > 6 and modal["method"] == "Krylov disperso"
        else:
            assert stats["compared"] == (2180 if fixture is portal else 4312) + modes
        check_modes(review)

        assert len([g for g in lateral if g["case"].startswith("NEC ")]) == 12
        if rigid and fixture is tower:
            from reference_frame_nec import check
            for key in ("X+", "X-", "Y+", "Y-"):
                check(ops, exchange.exchange_data(model), model, key)

        # Independent native eigen check without chained diaphragm constraints.
        if not rigid:
            data = exchange.exchange_data(model)
            frame_opensees.build(ops, data)
            spec = data["modal"]
            for (node, axis), mass in zip(spec["dofs"], spec["masses"]):
                if axis == 0:
                    ops.mass(node + 1, mass, mass, 0, 0, 0, 0)
            eigenvalues = ops.eigen("-fullGenLapack", modes)
            for value, period in zip(eigenvalues, model["result"]["modal"]["periods"]):
                assert math.isclose(2 * math.pi / math.sqrt(value), period, rel_tol=1e-6)
            # Independent OpenSees eigenvectors and modal masses (percent, per horizontal axis).
            from analytical_addon.frame_seismic import participation
            props = ops.modalProperties("-return")
            expected = participation(spec, model["result"]["modal"])
            for k, axis in enumerate("XY"):
                ratios = props["partiMassRatiosM"+axis]
                assert len(ratios) == len(expected)
                assert all(math.isclose(value, row[k], abs_tol=1e-6) for value, row in zip(ratios, expected))
                total = next(r for r in lateral[0]["rows"] if r["label"] == "Acumulada · masa " + axis)
                assert math.isclose(total["b"], props["partiMassRatiosCumuM"+axis][-1], abs_tol=1e-6)
                # Base reaction from native modal mass ratios and frequencies, before reduction.
                spectrum = model["result"]["spectrum"]
                design = spectrum["directions"][axis.lower()]
                weight = 9.80665 * sum(spec["masses"][k::2])
                loads = [weight * p * sa / 100 for p, sa in zip(ratios, spectrum["Sa"])]
                srss = math.sqrt(sum(f*f for f in loads))
                cqc = 0.
                for i, fi in enumerate(loads):
                    for j, fj in enumerate(loads):
                        r = math.sqrt(eigenvalues[i] / eigenvalues[j])
                        cqc += fi*fj * .02*(1+r)*r**1.5 / ((1-r*r)**2 + .01*r*(1+r)**2)
                assert math.isclose(srss, design["SRSS"]["elasticBase"], rel_tol=1e-6)
                assert math.isclose(math.sqrt(cqc), design["CQC"]["elasticBase"], rel_tol=1e-6)
            ops.wipe()


def check_surfaces(model):
    packet = exchange.exchange_data(model)
    results = frame_opensees.resolve(ops, packet)
    study = exchange.review(model, results)
    print("Q4", study["summary"])
    check_modes(study)
    assert all(item["mac"] > .999999 for item in study["matches"][0])
    rows = exchange.compare(model, results)["rows"]
    assert max(abs(row["difference"]) for row in rows) < 1e-6
    return rows


for rigid in (False, True):
    parts = bay()
    parts[-1]["membrane"] = True
    parts[0].update(wx=9, wy=2, eccentricity=[.08, .05])
    parts[4].update(eccentricity=[.1, -.2], released=[4, 11])
    model = fe.solve(geo.generate(parts), SITE, .5, .8, rigid)
    model.update(format="lumora-frame/1", input=dict(parts=parts, rigid=rigid), basis=[1, 0])
    assert any(row["kind"] == "slab" for row in check_surfaces(model))

import test_wall_design as samples
from analytical_addon import wall_fem

samples.Walls.setUpClass()
model = dict(samples.Walls.solved, format="lumora-frame/1")
model["fem"] = wall_fem.study(model, {samples.Walls.names[0]: [[.6, 1.4, 0, 2.1]]})
assert any(row["kind"] == "wall" for row in check_surfaces(model))

# Independent shell stiffness and Gauss resultants, with and without beams.
for fixture, n, rigid in [(bay, 2, False), (bay, 3, True), (building, 3, False)]:
    parts = fixture()
    if n == 2:
        parts = [p for p in parts if p["kind"] != geo.BEAM]
    for p in parts:
        if p["kind"] == geo.SLAB:
            p.update(shell=n)
    parts[0].update(wx=6, wy=-3)
    model = fe.solve(geo.generate(parts), SITE, .5, .8, rigid)
    model.update(format="lumora-frame/1", input=dict(parts=parts, rigid=rigid), basis=[1,0])
    results = frame_opensees.resolve(ops, exchange.exchange_data(model))
    study = exchange.review(model, results)
    print("MITC4", n, rigid, study["summary"])
    check_modes(study)
    for item in study["design"]:
        pair = item["stats"][0]
        assert pair["outside"] == pair["missing"] == 0
    for row in exchange.benchmark.design_matrix(model, study):
        a,b = row[-1]
        assert abs(a-b) < 1e-6, row

from test_frame_surfaces import surfaces

for axis in (0,1):
    for combined in (False,True):
        m = surfaces(axis,combined)
        packet = exchange.exchange_data(m)
        results = frame_opensees.resolve(ops,packet)
        comparison = exchange.compare(m,results)
        print("Muro MITC4", axis, combined, comparison["summary"])
        assert max(abs(row["difference"]) for row in comparison["rows"]) < 1e-6
        study = exchange.review(m,results)
        assert all(not s["outside"] and not s["missing"] for d in study["design"] for s in d["stats"])
