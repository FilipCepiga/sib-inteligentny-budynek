"""Geometria planu 2D: Punkt2D, Wielokąt (obrysy pomieszczeń)."""
EPS = 1e-6
Point = tuple[float, float]


def point_on_segment(p: Point, a: Point, b: Point) -> bool:
    cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
    if abs(cross) > EPS:
        return False
    return (min(a[0], b[0]) - EPS <= p[0] <= max(a[0], b[0]) + EPS
            and min(a[1], b[1]) - EPS <= p[1] <= max(a[1], b[1]) + EPS)


def on_boundary(p: Point, poly: list[Point]) -> bool:
    n = len(poly)
    return any(point_on_segment(p, poly[i], poly[(i + 1) % n]) for i in range(n))


def point_in_polygon(p: Point, poly: list[Point], include_boundary: bool = True) -> bool:
    if on_boundary(p, poly):
        return include_boundary
    x, y = p
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xi:
                inside = not inside
    return inside


def _orient(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_cross(a: Point, b: Point, c: Point, d: Point) -> bool:
    """Właściwe przecięcie odcinków (bez stykania się – wspólne ściany są dozwolone)."""
    o1, o2 = _orient(a, b, c), _orient(a, b, d)
    o3, o4 = _orient(c, d, a), _orient(c, d, b)
    return (o1 * o2 < -EPS) and (o3 * o4 < -EPS)


def area(poly: list[Point]) -> float:
    s = 0.0
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def centroid(poly: list[Point]) -> Point:
    n = len(poly)
    return (sum(p[0] for p in poly) / n, sum(p[1] for p in poly) / n)


def polygons_overlap(p: list[Point], q: list[Point]) -> bool:
    """Obrysy nachodzą na siebie, jeśli krawędzie się przecinają albo jeden leży wewnątrz drugiego."""
    for i in range(len(p)):
        for j in range(len(q)):
            if segments_cross(p[i], p[(i + 1) % len(p)], q[j], q[(j + 1) % len(q)]):
                return True
    for a, b in ((p, q), (q, p)):
        if any(point_in_polygon(v, b, include_boundary=False) for v in a):
            return True
        # identyczne obrysy lub wierzchołki wyłącznie na brzegu – sprawdzamy środki krawędzi i środek
        mids = [((a[i][0] + a[(i + 1) % len(a)][0]) / 2, (a[i][1] + a[(i + 1) % len(a)][1]) / 2)
                for i in range(len(a))]
        if any(point_in_polygon(m, b, include_boundary=False) for m in mids):
            return True
        if point_in_polygon(centroid(a), b, include_boundary=False) and \
                point_in_polygon(centroid(a), a, include_boundary=False):
            return True
    return False


def within_bounds(poly: list[Point], width: float, height: float) -> bool:
    return all(-EPS <= x <= width + EPS and -EPS <= y <= height + EPS for x, y in poly)


def is_simple(poly: list[Point]) -> bool:
    """Wielokąt bez samoprzecięć i o niezerowym polu."""
    n = len(poly)
    if n < 3 or area(poly) < 0.05:
        return False
    for i in range(n):
        for j in range(i + 1, n):
            if abs(i - j) <= 1 or (i == 0 and j == n - 1):
                continue
            if segments_cross(poly[i], poly[(i + 1) % n], poly[j], poly[(j + 1) % n]):
                return False
    return True
