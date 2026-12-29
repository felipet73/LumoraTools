"""Metric survey controls and reversible placement for the member exchange (millimetres)."""

import hashlib
import json
import math

from .site_geometry import local, triple

SITE_PREFIX = "_lumora_control_"
MODEL_PREFIX = "_lumora_member_frame_"


def _key(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()[:32]


def parse_point(value):
    try:
        point = triple([float(s) for s in value.replace(";", " ").replace(",", ".").split()])
    except (ValueError, TypeError) as exc:
        raise ValueError("Indica tres coordenadas en metros separadas por espacios.") from exc
    return point


def check_frame(frame):
    x, y = frame["x"], frame["y"]
    triple(frame["origin"])
    if (
        len(x) != 2
        or len(y) != 2
        or not abs(math.hypot(*x) - 1) < 1e-8
        or not math.dist(y, (-x[1], x[0])) < 1e-8
        or type(frame["epsg"]) is not int
        or frame["epsg"] < 0
    ):
        raise ValueError("Comprueba los ejes y el EPSG de la referencia.")
    return frame


def fit(source, scene, epsg=0):
    """Least squares yaw and translation. No change of scale, tilt or handedness."""
    if len(source) != 3 or len(scene) != 3:
        raise ValueError("Se necesitan tres pares de hitos.")

    def centered(points):
        a, b, c = map(triple, points)
        area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        length = max(math.dist(u[:2], v[:2]) for u, v in ((a, b), (b, c), (c, a)))
        if length < 0.01 or abs(area) <= length**2 * 0.001:
            raise ValueError("Separa los hitos y evita alinearlos en planta.")
        center = [math.fsum(axis) / 3 for axis in zip(a, b, c)]
        return center, [(u - center[0], v - center[1]) for u, v, _ in points], area

    p, remote, f = centered(source)
    q, here, g = centered(scene)
    if f * g < 0:
        raise ValueError("Los hitos invierten los ejes. Revisa el orden A, B, C.")
    u = sum(a * x + b * y for (a, b), (x, y) in zip(here, remote))
    v = sum(a * y - b * x for (a, b), (x, y) in zip(here, remote))
    norm = math.hypot(u, v)
    co, si = u / norm, v / norm
    origin = [p[0] - co * q[0] + si * q[1], p[1] - si * q[0] - co * q[1], p[2] - q[2]]
    frame = check_frame(dict(origin=origin, x=[co, si], y=[-si, co], epsg=epsg))
    errors = [math.dist(local(frame, pt), target) * 1000 for pt, target in zip(source, scene)]
    return frame, errors


def survey_sites(scene):
    for key in sorted(k for k in scene.keys() if k.startswith(SITE_PREFIX)):
        try:
            item = json.loads(scene[key])
            if _key(item) == key[len(SITE_PREFIX) :]:
                yield (
                    key,
                    dict(
                        check_frame(item["frame"]),
                        location=item["name"],
                        scale=item["scale"],
                        control=dict(
                            errors=item["errors"],
                            tolerance=item["tolerance"],
                            datum=item["datum"],
                            angle=math.degrees(math.atan2(*reversed(item["frame"]["x"]))),
                        ),
                    ),
                )
        except (ValueError, TypeError, KeyError, IndexError):
            continue


def remember(scene, record, source, model):
    check_frame(record["frame"])
    data = json.dumps(record, allow_nan=False)
    if source == "SITE":
        key = SITE_PREFIX + _key(record)
    else:
        if not model.strip():
            raise ValueError("Indica el nombre del modelo de origen.")
        key = MODEL_PREFIX + _key([source, model.strip()])
    scene[key] = data
    return key


def configured(scene, source, model):
    raw = scene.get(MODEL_PREFIX + _key([source, model.strip()]))
    if not raw:
        return None
    record = json.loads(raw)
    if record["scale"] != scene.unit_settings.scale_length:
        raise ValueError("La escala de Blender cambió. Revisa los hitos del modelo.")
    return check_frame(record["frame"])


def rotate(vector, frame, back=False):
    if not frame:
        return list(vector)
    x, y, z = vector
    a, b = frame["x"]
    if not back:
        b = -b
    return [a * x - b * y, b * x + a * y, z]


def to_native(point, meta):
    return [v + o for v, o in zip(rotate(point, meta.get("frame"), True), meta["offset"])]


def project_row(row, meta):
    """Return millimetres in the shared Blender frame for matching only."""
    if not meta.get("frame"):
        return row
    frame = meta["frame"]

    def point(key):
        return rotate([v - o for v, o in zip(row[key], meta["offset"])], frame)

    return dict(
        row,
        start=point("start"),
        end=point("end"),
        normal=rotate(row["normal"], frame) if row["normal"] else None,
    )


def paired(a, first, b, second):
    if bool(first.get("frame")) != bool(second.get("frame")):
        raise ValueError("Coordina los dos modelos antes de comparar sus ejes.")
    return project_row(a, first), project_row(b, second)
