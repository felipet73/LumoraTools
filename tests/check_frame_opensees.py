"""Run separately with OpenSeesPy installed. No external solvers needed in Blender."""

from importlib import import_module

import openseespy.opensees as ops
from test_frame import SITE, bay, exchange, fe, geo

frame_opensees = import_module("analytical_addon.frame_opensees")

for rigid in (False, True):
    parts = bay()
    parts[0].update(wx=2.0, wy=-1.0, fixed=12.0)
    parts[2].update(support="PIN")
    parts[-1].update(roof=1.5, rain=0.5, hail=2.0)
    model = fe.solve(geo.generate(parts), SITE, 0.5, 0.8, rigid)
    model.update(format="lumora-frame/1", input=dict(parts=parts, site=SITE, rigid=rigid), basis=[1.0, 0.0])
    results = frame_opensees.resolve(ops, exchange.exchange_data(model))
    comparison = exchange.compare(model, results)
    print(rigid, comparison["summary"])
    assert comparison["count"] == len(model["nodes"]) * 9
    assert max(abs(row["difference"]) for row in comparison["rows"]) < 1e-6
