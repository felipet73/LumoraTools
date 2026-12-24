"""Bounded CAD neighbourhood searches in drawing metres, before Blender float conversion."""


def edges(points, kind):
    yield from zip(points, points[1:])
    if kind == "contour" and points[-1] != points[0]:
        yield points[-1], points[0]


class Index:
    """Median-split bounding boxes; long diagonal segments need no cell expansion."""
    def __init__(self, rows, dimensions):
        self.rows = rows
        if not rows:
            return
        self.bounds = [(min(min(a[i], b[i])-pad for a, b, pad, _ in rows),
                        max(max(a[i], b[i])+pad for a, b, pad, _ in rows)) for i in range(dimensions)]
        if len(rows) > 12:
            axis = max(range(dimensions), key=lambda i: self.bounds[i][1]-self.bounds[i][0])
            rows.sort(key=lambda r: r[0][axis] + r[1][axis])
            mid = len(rows)//2
            self.children = Index(rows[:mid], dimensions), Index(rows[mid:], dimensions)
            self.rows = None

    def near(self, point, tolerance):
        if self.rows == [] or any(p < lo-tolerance or p > hi+tolerance
                                  for p, (lo, hi) in zip(point, self.bounds)):
            return
        if self.rows is None:
            for child in self.children:
                yield from child.near(point, tolerance)
        else:
            for a, b, pad, data in self.rows:
                if all(min(x, y)-pad-tolerance <= p <= max(x, y)+pad+tolerance
                       for x, y, p in zip(a, b, point)):
                    yield data

    def intersect(self, lo, hi):
        if self.rows == [] or any(y < u or x > v for x, y, (u,v) in zip(lo,hi,self.bounds)):
            return
        if self.rows is None:
            for child in self.children:
                yield from child.intersect(lo, hi)
        else:
            for a, b, pad, data in self.rows:
                if all(max(p,q)+pad >= x and min(p,q)-pad <= y for p,q,x,y in zip(a,b,lo,hi)):
                    yield data
