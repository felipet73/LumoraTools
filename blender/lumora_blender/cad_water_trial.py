"""Independent replay of a reviewed LumoraCloud water-hammer test. Read only."""
import re
from uuid import UUID

from . import cad_balance
from .cad_hydraulics import _number
from .link import LinkError


# Factors preserve the relative roughness and local losses of different runs.
# The air correction is additive because an initially empty pocket is possible.
def _adjust(network, values):
    limits = dict(roughnessFactor=(0, 10), lossFactor=(0, 10),
                  outletRoughnessMm=(0, 3), elbowK=(0, 20),
                  airDeltaL=(-10000, 10000), openingMs=(.01, 600000), closingMs=(.01, 600000))
    if not isinstance(values, dict) or set(values) != set(limits):
        raise ValueError("adjustment")
    for key, bounds in limits.items():
        _number(values[key], *bounds)
    s = network["surge"]
    prop = s["propagation"]
    initial = prop["filling"]
    if len(s["lines"]) != 1 or s["catalog"][0]["kind"] != "RELIEF":
        raise ValueError("outlet")
    key, line = next(iter(s["lines"].items()))
    outlet = dict(line, roughnessMm=values["outletRoughnessMm"], elbowK=values["elbowK"])
    catalog = list(s["catalog"])
    travel = dict(catalog[0]["travel"], openingMs=values["openingMs"], closingMs=values["closingMs"])
    catalog[0] = dict(catalog[0], travel=travel)
    air = initial["airL"] + values["airDeltaL"]
    if not 0 <= air <= 10000:
        return None
    pipes = []
    for pipe in network["pipes"]:
        rough = pipe["roughness"] * values["roughnessFactor"]
        coefficients = [v * values["lossFactor"] for v in pipe["coefficients"]]
        if not 0 <= rough <= pipe["bore"]/10 or any(not 0 <= k <= 30000 for k in coefficients):
            return None
        pipes.append(dict(pipe, roughness=rough, coefficients=coefficients))
    propagation = dict(prop, filling=dict(initial, airL=air))
    return dict(network, pipes=pipes, surge=dict(s, lines={key:outlet}, catalog=catalog,
                                                propagation=propagation))


def replay(batch):
    # Each candidate starts from the reviewed conditions, never a previous
    # candidate. Keep the entire existing mesh, site and design checks.
    fit = batch.get("fit")
    extended = batch["format"] == "lumora-water-trial/4"
    if extended != (batch.get("adjustment") is not None):
        raise ValueError("adjustment")
    if not extended and batch["format"] != "lumora-water-trial/3":
        if fit is not None:
            raise ValueError("fit")
        return _solve(batch)
    if not isinstance(fit, dict) or set(fit) != {"wave", "speed"}:
        raise ValueError("fit")
    network = batch["network"]
    surge = network["surge"]
    propagation = dict(surge["propagation"], speed=_number(fit["speed"], 10, 3000))
    candidate = dict(surge, wave=_number(fit["wave"], 10, 3000), propagation=propagation)
    model = dict(network, surge=candidate)
    echo = dict(fit=dict(wave=candidate["wave"], speed=propagation["speed"]))
    if extended:
        model = _adjust(model, batch["adjustment"])
        echo["adjustment"] = batch["adjustment"].copy()
    if model is not None:
        try:
            result = _solve(dict(batch, format="lumora-water-trial/2", network=model), network["pipes"])
            return dict(result, **echo)
        except LinkError:
            if not extended:
                raise
    # An infeasible candidate cannot win. Keep evaluating other combinations.
    return dict(fingerprint=batch["fingerprint"], grid="MISSING", status="PENDING", values=[],
                reason="PARAMETER" if model is None else "HYDRAULICS", **echo)


def _timing(network, site, response):
    """Physical times of this replay, not the integration step or the sensor clock."""
    s = network["surge"]
    travel = s["catalog"][0]["travel"]
    nodes = network["nodes"]
    controls = [p.get(end) for p in network["pipes"] for end in ("deviceA", "deviceB")]
    motions = [item["motion"] for item in [*nodes, *controls] if item and item.get("motion")]
    ramps = [m.get("ramp", 0) for m in motions if m.get("target", 0) != 100]
    pipe = network["pipes"][site["pipe"]]
    return dict(pipeTravelMs=1000*sum(pipe["lengths"])/s["wave"],
                outletTravelMs=response["travelMs"],
                openingMs=travel["openingMs"], closingMs=travel["closingMs"],
                fastestRampMs=min((r*1000 for r in ramps if r > 0), default=None),
                stepChange=0 in ramps)


def _solve(batch, original_pipes=None):
    network = batch["network"]
    s = network["surge"]
    sites = batch["sites"]
    readings = batch["readings"]
    fingerprint = batch["fingerprint"]
    temporal = batch["format"] == "lumora-water-trial/2"
    if (batch["format"] not in ("lumora-water-trial/1", "lumora-water-trial/2") or not UUID(batch["projectId"]).int
            or not re.fullmatch("[a-f0-9]{64}", fingerprint)
            or not s.get("propagation", {}).get("filling") or not s.get("lines")
            or not s.get("protect") or not s.get("separation")
            or not isinstance(sites, list) or len(sites) not in (1, 2)
            or len(s["catalog"]) != len(sites) or bool(s.get("pairsOnly")) != (len(sites) == 2)
            or not isinstance(readings, list) or len(readings) != (0 if temporal else 4)):
        raise ValueError("trial")
    relief = s["catalog"][0]
    if relief["kind"] != "RELIEF" or not relief.get("curve") or not relief.get("travel"):
        raise ValueError("product")
    for site, part in zip(sites, s["catalog"]):
        if type(site["pipe"]) is not int or not 0 <= site["pipe"] < len(network["pipes"]):
            raise ValueError("site")
        _number(site["station"], 0, 1)
        if part["kind"] != "AIR" and part["minBar"] != part["maxBar"]:
            raise ValueError("setting")
    keys = [] if temporal else ["high", "low", "peakBar", "peakLps"]
    if [r["metric"] for r in readings] != keys:
        raise ValueError("metric")
    for r in readings:
        _number(r["measured"], -1.5 if r["metric"] == "low" else 0, 1e6)
        _number(r["tolerance"], 1e-8, 1e6)
    if readings and (readings[0]["measured"] < readings[1]["measured"] or readings[3]["measured"] <= 0):
        raise ValueError("measurement")

    # Measurements never enter the hydraulic solve or the mesh stopping test.
    history = [] if temporal else None
    wave = cad_balance.check(dict(batch=dict(format="lumora-water/9", network=network)), history)["surge"]
    grid = (wave.get("convergence") or {}).get("status") or "MISSING"
    result = dict(fingerprint=fingerprint, grid=grid, status="PENDING", values=[])
    d = wave.get("protection") or {}
    feedback = d.get("feedback") or {}
    devices = d.get("devices") or []
    if (d.get("status") != "SIZED" or d.get("partial") or not feedback.get("curve")
            or not (feedback.get("response") or {}).get("cycles")):
        return dict(result, reason=d.get("warning") or "DESIGN")
    if len(devices) != len(sites) or any(
            g["product"] != i or g["pipe"] != site["pipe"] or abs(g["station"]-site["station"]) > 1e-8
            for i, (g, site) in enumerate(zip(devices, sites))):
        return dict(result, reason="SITE")
    values = [d["high"], d["low"], feedback["peakBar"], devices[0]["peakLps"]]
    if wave.get("shortWindow"):
        return dict(result, reason="WINDOW", values=values)
    if grid != "PASS":
        return dict(result, reason="GRID", values=values)
    if temporal:
        # The two panels compare against the original sensor clock. Do not
        # return a successful comparison based on an empty set of peak readings.
        count = wave["steps"] * wave["convergence"]["samples"][-1]["scale"]
        if len(history) != count+1:
            return dict(result, reason="TRACE")
        # Counts refer to the source pipes, not to a trial multiplier of zero.
        # A change of cycle count invalidates a smooth local derivative.
        if original_pipes is not None:
            response = feedback["response"]
            result["excitation"] = dict(
                roughPipes=sum(p["roughness"] > 0 for p in original_pipes),
                lossTerms=sum(k > 0 for p in original_pipes for k in p["coefficients"]),
                cycles=response["cycles"], firstOpen=response.get("firstOpen"),
                firstClose=response.get("firstClose"), timing=_timing(network, sites[0], response))
        return dict(result, status="TRACE", values=values, reason=None,
                    trace=dict(step=s["duration"]/count, samples=history))
    match = all(abs(v-r["measured"]) <= r["tolerance"] for v, r in zip(values, readings))
    return dict(result, status="MATCH" if match else "DEVIATION", values=values, reason=None)


def check(message):
    try:
        return replay(message["batch"])
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError) as exc:
        raise LinkError("WATER_INVALID") from exc
