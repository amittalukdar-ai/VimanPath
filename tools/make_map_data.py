"""Make the small map files in data/ from Natural Earth (public domain).

Natural Earth 1:10m 'rivers_lake_centerlines' and 'land' GeoJSON files
(https://www.naturalearthdata.com/) are cut to the region around North-East
India and simplified, so the app stays small and works offline.

    python tools/make_map_data.py <folder with ne_10m_*.json> data/
"""

import json
import math
import os
import sys

BOX = (84.0, 19.0, 101.0, 31.5)  # lon min, lat min, lon max, lat max
LAND_BOX = (78.0, 15.0, 102.0, 33.0)


def simplify(points, tol):
    """Douglas-Peucker line simplification (tol in degrees)."""
    if len(points) < 3:
        return points
    (x1, y1), (x2, y2) = points[0], points[-1]
    dx, dy = x2 - x1, y2 - y1
    norm = math.hypot(dx, dy) or 1e-12
    best, idx = -1.0, 0
    for i in range(1, len(points) - 1):
        x, y = points[i]
        d = abs(dy * x - dx * y + x2 * y1 - y2 * x1) / norm
        if d > best:
            best, idx = d, i
    if best <= tol:
        return [points[0], points[-1]]
    return simplify(points[:idx + 1], tol)[:-1] + simplify(points[idx:], tol)


def simplify_ring(ring, tol):
    """A closed ring starts and ends at the same point: split it in two first."""
    if len(ring) < 4:
        return ring
    x0, y0 = ring[0]
    far = max(range(len(ring)), key=lambda i: (ring[i][0] - x0) ** 2 + (ring[i][1] - y0) ** 2)
    return simplify(ring[:far + 1], tol)[:-1] + simplify(ring[far:], tol)


def clip_ring(ring, box):
    """Sutherland-Hodgman: keep the part of a polygon inside a rectangle."""
    def clip(points, keep, cross):
        out = []
        for i, cur in enumerate(points):
            prev = points[i - 1]
            if keep(cur):
                if not keep(prev):
                    out.append(cross(prev, cur))
                out.append(cur)
            elif keep(prev):
                out.append(cross(prev, cur))
        return out

    def at_x(x):
        return lambda a, b: (x, a[1] + (b[1] - a[1]) * (x - a[0]) / ((b[0] - a[0]) or 1e-12))

    def at_y(y):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (y - a[1]) / ((b[1] - a[1]) or 1e-12), y)

    pts = list(ring)
    for keep, cross in ((lambda q: q[0] >= box[0], at_x(box[0])), (lambda q: q[0] <= box[2], at_x(box[2])),
                        (lambda q: q[1] >= box[1], at_y(box[1])), (lambda q: q[1] <= box[3], at_y(box[3]))):
        if not pts:
            break
        pts = clip(pts, keep, cross)
    if pts and pts[0] != pts[-1]:
        pts.append(pts[0])
    return pts


def inside(p, box):
    return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def cut(line, box):
    """Split a line into the runs of points that are inside the box."""
    runs, cur = [], []
    for p in line:
        if inside(p, box):
            cur.append(p)
        elif cur:
            runs.append(cur)
            cur = []
    if cur:
        runs.append(cur)
    return [r for r in runs if len(r) >= 2]


def main(src, dst):
    rivers = json.load(open(os.path.join(src, "ne_10m_rivers_lake_centerlines.json"), encoding="utf-8"))
    out = []
    for f in rivers["features"]:
        g = f["geometry"]
        if not g:
            continue
        lines = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        name = f["properties"].get("name") or ""
        rank = f["properties"].get("scalerank") or 9
        for ln in lines:
            for run in cut(ln, BOX):
                pts = simplify([(round(x, 4), round(y, 4)) for x, y in run], 0.01)
                if len(pts) >= 2:
                    out.append({"name": name, "rank": rank, "pts": [[round(x, 3), round(y, 3)] for x, y in pts]})
    json.dump({"source": "Natural Earth 1:10m rivers (public domain)", "lines": out},
              open(os.path.join(dst, "rivers_region.json"), "w", encoding="utf-8"), separators=(",", ":"))

    land = json.load(open(os.path.join(src, "ne_10m_land.json"), encoding="utf-8"))
    rings = []
    for f in land["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        for poly in polys:
            ring = poly[0]
            if not any(inside(p, LAND_BOX) for p in ring):
                continue
            ring = clip_ring([(x, y) for x, y in ring], LAND_BOX)
            pts = simplify_ring([(round(x, 4), round(y, 4)) for x, y in ring], 0.01)
            if len(pts) >= 4:
                rings.append([[round(x, 3), round(y, 3)] for x, y in pts])
    json.dump({"source": "Natural Earth 1:10m land (public domain), land areas only - no political borders",
               "rings": rings},
              open(os.path.join(dst, "land_region.json"), "w", encoding="utf-8"), separators=(",", ":"))
    print(len(out), "river lines,", len(rings), "land rings")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
