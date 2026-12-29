"""Material takeoff by mean end areas. Quantities in m³, haul in loose m³·km."""

import math
from collections import defaultdict

from .site_geometry import require


def decode(rows, unit):
    require(isinstance(rows, list) and 0 < len(rows) <= 100, "SITE_LIMIT")
    result = {}
    for row in rows:
        require(isinstance(row, dict))
        code = row["code"]
        area = row["area"]
        count = row["shapes"]
        require(isinstance(code, str) and code.strip() == code and code.isprintable() and 0 < len(code) <= 80)
        require(
            type(area) in (int, float) and 0 < area * unit * unit < 1e8 and type(count) is int and count > 0
        )
        key = code.casefold()
        require(key not in result, "SITE_CIVIL")
        result[key] = dict(code=code, area=area * unit * unit, shapes=count)
    return result


def convert(key, volume, rule):
    swell, ratio, km = (rule.get(k, d) for k, d in (("swell", 0.0), ("ratio", 1.0), ("km", 0.0)))
    require(all(type(v) in (int, float) and math.isfinite(v) for v in (swell, ratio, km)))
    require(0 <= swell <= 1000 and 0 < ratio <= 10 and 0 <= km <= 100000, "SITE_CIVIL")
    # Cut is measured in situ. Fill and placed structural layers are compacted.
    bank = volume if key == "cut" else volume / ratio
    loose = bank * (1 + swell / 100)
    return dict(
        volume=volume,
        swell=swell,
        ratio=ratio,
        km=km,
        bank=bank,
        compacted=bank * ratio,
        loose=loose,
        haul=loose * km,
    )


def _area(section):
    def integral(points):
        return math.fsum((b[0] - a[0]) * (a[3] + b[3]) / 2 for a, b in zip(points, points[1:]))

    return integral(section["top"]) - integral(section["datum"])


def breakdown(sections, result, rules):
    """Do not invent thicknesses, join regions, count a shape twice or assign zeros at gaps."""
    totals = defaultdict(list)
    labels = {"cut": "Corte", "fill": "Relleno"}
    complete = 0
    intervals = result["intervals"]
    for row in intervals:
        quantities = {}
        for key in ("cut", "fill"):
            if key in row:
                quantities[key] = row[key]
        i = row["index"]
        a, b = sections[i : i + 2]
        x, y = a.get("layers"), b.get("layers")
        if "volume" not in row or not x or not y:
            row["layerWarning"] = "missing"
        elif x.keys() != y.keys():
            row["layerWarning"] = "transition"
        elif any(
            not math.isclose(
                math.fsum(item["area"] for item in layers.values()),
                _area(section),
                rel_tol=0.01,
                abs_tol=0.00001,
            )
            for layers, section in ((x, a), (y, b))
        ):
            row["layerWarning"] = "area"
        else:
            complete += 1
            distance = b["pk"] - a["pk"]
            for code in sorted(x):
                key = "layer/" + code
                labels[key] = x[code]["code"]
                quantities[key] = distance * (x[code]["area"] + y[code]["area"]) / 2
        row["materials"] = []
        for key, value in quantities.items():
            totals[key].append(value)
            row["materials"].append(
                dict(key=key, code=labels[key], **convert(key, value, rules.get(key, {})))
            )
    items = []
    for key, values in totals.items():
        valid = complete if key.startswith("layer/") else result["covered"]
        items.append(
            dict(
                key=key,
                code=labels[key],
                spans=len(values),
                complete=valid == len(intervals),
                configured=key in rules,
                **convert(key, math.fsum(values), rules.get(key, {})),
            )
        )
    result.update(
        materials=items,
        layerSpans=complete,
        layerVolume=math.fsum(m["volume"] for m in items if m["key"].startswith("layer/"))
        if complete
        else None,
    )
