"""Bounded rectilinear route search in world metres, independent of Blender."""
from itertools import permutations
import math

EPS = 1e-5


def length(path):
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def _walk(start, end, axes):
    p = list(start)
    for axis in axes:
        p[axis] = end[axis]
        yield tuple(p)


def paths(a, b, diagonal, radius, corridor=None):
    """Try all shortest axis orders, optionally crossing a clearance corridor."""
    axes = [i for i in range(3) if abs(a[i]-b[i]) > EPS]
    if corridor:
        side, value = corridor
        if side in axes:
            axes.remove(side)
    for order in permutations(axes):
        points = [a]
        if corridor:
            p = list(a)
            p[side] = value
            points.append(tuple(p))
        points.extend(_walk(points[-1], b, order))
        if corridor:
            points.append(b)
        if len(points) < 2:
            continue
        points[-1] = b
        if diagonal:
            # Clip each square corner with two 45-degree mitres. Limit the
            # setback to leave a straight centre section between adjacent cuts.
            clipped = [a]
            for p, q, r in zip(points, points[1:], points[2:]):
                inset = min(3*radius, .4*math.dist(p,q), .4*math.dist(q,r))
                for other in (p, r):
                    ratio = inset/math.dist(q, other)
                    clipped.append(tuple(x+(y-x)*ratio for x,y in zip(q,other)))
            points = clipped + [b]
        yield points


def _bypass(a, b, side, value, bounds, pad, diagonal):
    """Stay on the original centreline either side of a local obstacle."""
    axes = [i for i in range(3) if abs(a[i]-b[i]) > EPS]
    if len(axes) != 1 or side == axes[0]:
        return
    axis = axes[0]
    low, high = sorted((a[axis], b[axis]))
    enter = min(box[0][axis] for box in bounds) - pad
    leave = max(box[1][axis] for box in bounds) + pad
    ramp = abs(a[side]-value) if diagonal else 0
    if enter-ramp <= low+pad or leave+ramp >= high-pad:
        return

    def station(t, offset):
        point = list(a)
        point[axis], point[side] = t, offset
        return tuple(point)

    middle = [station(enter-ramp,a[side]), station(enter,value),
              station(leave,value), station(leave+ramp,a[side])]
    if a[axis] > b[axis]:
        middle.reverse()
    yield [a,*middle,b]


def _grade(path, percent, from_end):
    if not percent:
        return path
    points = list(reversed(path)) if from_end else path
    z = points[0][2]
    result = [points[0]]
    for p, q in zip(points, points[1:]):
        z += (1 if from_end else -1)*percent*.01*math.dist(p[:2], q[:2])
        result.append((q[0],q[1],z))
    return result[::-1] if from_end else result


def _span(start, end, fixed, back, settings, radius, check):
    """check returns blocking boxes (min,max), [] if clear or None for invalid sweeps."""
    slope = settings['slope']
    diagonal = settings['mode'] == '45'
    a = start
    b = (*end[:2], start[2]) if slope and not back else end
    if slope and back:
        a = (*start[:2], end[2])
    bounds, fallback = [], None
    mismatch = False

    def probe(candidates):
        nonlocal fallback, mismatch
        for path in candidates:
            path = _grade(path, slope, back)
            if slope and fixed:
                if abs(path[-1][2]-end[2]) > EPS:
                    mismatch = True
                    continue
                path[-1] = end
            hits = check(path)
            if hits is None:
                continue
            if not hits:
                return path
            if fallback is None:
                fallback = path
            bounds.extend(hits)
        return None

    choice = probe(paths(a,b,diagonal,radius))
    if choice:
        return choice, None
    # Enlarge the bypass once if the first corridor encounters a second service.
    # Deterministic cost order and fixed search budget keep mouse edits bounded.
    tried = set()
    for _ in range(2):
        if not bounds:
            break
        alternatives = []
        pad = radius + settings['clearanceMm']*.001 + .005
        for axis in range(2 if slope else 3):
            lo, hi = sorted((a[axis], b[axis]))
            for value in (min(box[0][axis] for box in bounds)-pad,
                          max(box[1][axis] for box in bounds)+pad):
                if lo-EPS <= value <= hi+EPS or (axis,value) in tried:
                    continue
                alternatives.append((min(abs(value-lo),abs(value-hi)), axis, value))
        for _, axis, value in sorted(alternatives):
            tried.add((axis,value))
            choice = probe(_bypass(a,b,axis,value,bounds,pad,diagonal))
            if choice:
                return choice, None
            # Short approach: shift the whole run, keeping both ports fixed.
            offset = math.copysign(3*radius,value-a[axis]) if diagonal else 0
            choice = probe(paths(a,b,diagonal,radius,(axis,value+offset)))
            if choice:
                return choice, None
    if fallback:
        return fallback, 'clash'
    return None, 'slopeConflict' if mismatch or slope else 'routeConflict'


def plan(anchors, fixed, settings, radius, check):
    """Retain design vertices and taps, never feed generated bends back as anchors."""
    reverse = bool(settings['slope'] and settings['reverse'])
    if reverse:
        anchors = anchors[::-1]
        fixed = {len(anchors)-1-i for i in fixed}
    result = [None]*len(anchors)
    start = min(fixed, default=0) if settings['slope'] else 0
    result[start] = [anchors[start]]
    warning = None
    for i in [*range(start-1, -1, -1), *range(start+1, len(anchors))]:
        back = i < start
        a, b = ((anchors[i], result[i+1][0]) if back else (result[i-1][-1], anchors[i]))
        points, issue = _span(a,b,i in fixed,back,settings,radius,check)
        if not points:
            return None, None, issue
        warning = warning or issue
        if back:
            result[i] = points[:-1]
        else:
            result[i] = points[1:]
    path, knots = [], []
    for i, part in enumerate(result):
        knots.append(len(path) if i <= start else len(path)+len(part)-1)
        path.extend(part)
    if reverse:
        path.reverse()
        knots = [len(path)-1-k for k in reversed(knots)]
    return path, knots, warning


def bevel(path, knots, fixed, options, radius):
    """Bevel square *design* corners too, except at physical takeoffs.

    Save the virtual corner as a ratio of the incoming straight. This lets
    Blender recover it after applying transforms without storing world points.
    """
    if options["mode"] != "45":
        return path, knots, {}
    cuts = {}
    for j,k in enumerate(knots[1:-1], 1):
        if j in fixed:
            continue
        a,b,c = path[k-1:k+2]
        # Test plan angles on graded runs, 3D angles otherwise.
        dim = 2 if options["slope"] else 3
        u = tuple(p-q for p,q in zip(a[:dim],b))
        v = tuple(p-q for p,q in zip(c[:dim],b))
        left, right = math.hypot(*u), math.hypot(*v)
        if min(left,right) < EPS or abs(sum(x*y for x,y in zip(u,v))) > EPS*left*right:
            continue
        inset = min(3*radius,.4*left,.4*right)
        cuts[k] = [tuple(q+(p-q)*t for p,q in zip(end,b))
                   for end,t in ((a,inset/left),(c,inset/right))]
    if not cuts:
        return path, knots, {}
    result, mapping, clips = [], {}, {}
    for i, point in enumerate(path):
        mapping[i] = len(result)
        if i in cuts:
            first, last = cuts[i]
            clips[str(len(result))] = math.dist(first,point)/math.dist(result[-1],first)
            result.extend([first,last])
        else:
            result.append(point)
    indices = [mapping[k] for k in knots]
    if options["slope"]:
        reverse = options["reverse"]
        slope = options["slope"]
        result = _grade(result,slope,reverse)
        if fixed:
            i = min(fixed)
            shift = path[knots[i]][2]-result[indices[i]][2]
            result = [(x,y,z+shift) for x,y,z in result]
            if any(abs(result[indices[i]][2]-path[knots[i]][2]) > EPS for i in fixed):
                return path, knots, {}
    return result, indices, clips
