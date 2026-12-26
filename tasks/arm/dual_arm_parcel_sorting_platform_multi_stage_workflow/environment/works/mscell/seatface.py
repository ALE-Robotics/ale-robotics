"""The face of a seat for rule B8: the place where a seated unit bears on its carrier's unit at the design pose,
computed from the kit's own collision pieces (no random draw; bodies and pieces in the kit's list order).

`seat_face(kit, mate, D)` -> (point, info): `D` the bodies' world poses at the design pose (`cell.design_world`).
  - every collision piece is taken as the convex hull of its vertices, its planes the hull's facets (outward); a
    piece without volume (fewer than four vertices, coplanar, degenerate) is skipped and counted;
  - the sample points: every piece of every body of the mate's moved unit (`mate["unit"]`) at the design pose, each
    hull triangle covered by a barycentric lattice of spacing at most `SEAT_FACE["lattice_m"]` (n = max(1, ceil(the
    triangle's longest edge / the spacing)), the points (i/n, j/n, k/n)), each point weighted by its triangle's area
    over that triangle's number of points;
  - a point's distance to a piece of the carrier's unit (every body of the unit of `mate["carrier"]`) is the largest
    of its signed distances to the planes of the piece's hull (negative inside); its distance to the unit the
    smallest over the pieces (pieces whose lower bound over a moved piece's box exceeds the band are not measured:
    the bound never exceeds a measured distance, so the result is the same);
  - the face is the area-weighted mean of the points whose distance is at most max(d_min, 0) + `SEAT_FACE["band_m"]`,
    d_min the smallest distance of any sample point;
  - when the moved unit or the carrier's unit gives no piece with volume: the part's frame origin at its design pose
    (the carrier's frame @ `T_part_in_carrier`).
`info`: the pieces taken and skipped on each side, the sample points, d_min and the points of the face (or the
fallback)."""
import math
import os

import numpy as np

from .benchplan import SEAT_FACE

__all__ = ["SEAT_FACE", "seat_face", "piece_hull"]

_MIN_VOLUME_M3 = 1e-12           # a hull below this volume is a piece without volume
_BLOCK = 256                     # sample points measured at a time


def piece_hull(V):
    """(planes (n x 4: outward unit normal, offset), triangles (t x 3 x 3)) of the convex hull of the vertices V, or None
    for a piece without volume"""
    from scipy.spatial import ConvexHull
    from scipy.spatial import QhullError
    V = np.asarray(V, float)
    if V.ndim != 2 or V.shape[0] < 4 or not np.all(np.isfinite(V)):
        return None
    try:
        h = ConvexHull(V)
    except (QhullError, ValueError):
        return None
    if not (h.volume > _MIN_VOLUME_M3):
        return None
    eq = np.asarray(h.equations, float)
    if not np.all(np.isfinite(eq)):
        return None
    return eq, V[np.asarray(h.simplices, int)]


_LATTICE = {}


def _lattice(n):
    """the barycentric weights (m x 3) of the points (i/n, j/n, k/n), i + j + k = n, in a fixed order"""
    if n not in _LATTICE:
        rows = [(i, j, n - i - j) for i in range(n + 1) for j in range(n + 1 - i)]
        _LATTICE[n] = np.asarray(rows, float) / float(n)
    return _LATTICE[n]


def _samples(tris, spacing):
    """(points, weights) of the lattice on every triangle (triangles in their order)"""
    pts, wts = [], []
    for t in tris:
        a, b, c = t[0], t[1], t[2]
        L = max(float(np.linalg.norm(b - a)), float(np.linalg.norm(c - b)), float(np.linalg.norm(a - c)))
        n = max(1, int(math.ceil(L / spacing))) if math.isfinite(L) else 1
        W = _lattice(n)
        P = W[:, 0:1] * a + W[:, 1:2] * b + W[:, 2:3] * c
        area = 0.5 * float(np.linalg.norm(np.cross(b - a, c - a)))
        pts.append(P)
        wts.append(np.full(len(P), (area if math.isfinite(area) else 0.0) / len(P)))
    if not pts:
        return np.zeros((0, 3)), np.zeros(0)
    return np.vstack(pts), np.concatenate(wts)


def _plane_values(P, eq):
    """the signed distances (len(P) x len(eq)) of the points to the planes, in a fixed order of operations"""
    return P[:, 0:1] * eq[:, 0] + P[:, 1:2] * eq[:, 1] + P[:, 2:3] * eq[:, 2] + eq[:, 3]


def _stack(pieces):
    """the planes of the pieces stacked (F x 4) and each piece's first row"""
    starts, n = [], 0
    for eq in pieces:
        starts.append(n)
        n += len(eq)
    return np.vstack(pieces), np.asarray(starts, int)


def _distance_to_pieces(P, pieces):
    """the smallest over the pieces of each point's largest plane value (inf when no piece is given)"""
    out = np.full(len(P), np.inf)
    if not pieces or not len(P):
        return out
    E, starts = _stack(pieces)
    for s in range(0, len(P), _BLOCK):
        v = np.maximum.reduceat(_plane_values(P[s:s + _BLOCK], E), starts, axis=1)
        out[s:s + _BLOCK] = v.min(axis=1)
    return out


def _lower_bounds(C, H, E, starts):
    """per box (centre C, half extents H) and piece: the largest over the piece's planes of the plane's smallest value
    over the box, which is never above the piece's distance of any point in the box"""
    A = np.abs(E[:, :3])
    lo = (C[:, 0:1] * E[:, 0] + C[:, 1:2] * E[:, 1] + C[:, 2:3] * E[:, 2] + E[:, 3]) - (
        H[:, 0:1] * A[:, 0] + H[:, 1:2] * A[:, 1] + H[:, 2:3] * A[:, 2])
    return np.maximum.reduceat(lo, starts, axis=1)


def _unit_pieces(kit, unit, D, hulls):
    """the hulls of every piece of every body of the unit at the design pose (kit order); (taken, skipped)"""
    import trimesh
    taken, skipped = [], 0
    for bn, bb in kit["bodies"].items():
        if bb.get("unit") != unit:
            continue
        T = np.asarray(D[bn], float)
        for i, f in enumerate(bb.get("collision") or []):
            key = (bn, i)
            if key not in hulls:
                v = np.asarray(trimesh.load(os.path.join(kit["dir"], f), force="mesh").vertices, float)
                W = v @ T[:3, :3].T + T[:3, 3]
                hulls[key] = piece_hull(W)
            if hulls[key] is None:
                skipped += 1
            else:
                taken.append(hulls[key])
    return taken, skipped


def seat_face(kit, mate, D, hulls=None, limits=None):
    """(the seat's face in the world at the design pose (3,), info): see the module's doc. `hulls` a dict kept by
    the caller between the seats of one kit (pieces at the design pose), `limits` the lattice and band"""
    lim = dict(SEAT_FACE, **(limits or {}))
    hulls = {} if hulls is None else hulls
    unit = mate["unit"]
    cunit = kit["bodies"][mate["carrier"]]["unit"]
    moved, sk_m = _unit_pieces(kit, unit, D, hulls)
    carrier, sk_c = _unit_pieces(kit, cunit, D, hulls)
    info = {"unit": unit, "carrier_unit": cunit, "pieces_moved": len(moved), "skipped_moved": sk_m,
            "pieces_carrier": len(carrier), "skipped_carrier": sk_c, "fallback": False}
    if not moved or not carrier:
        Tp = np.asarray(D[mate["carrier"]], float) @ np.asarray(mate["T_part_in_carrier"], float)
        info.update(fallback=True, points=0, d_min_m=None, face_points=0)
        return Tp[:3, 3].copy(), info
    E, starts = _stack([eq for eq, _t in carrier])
    chunks = []
    for _eq, tris in moved:
        P, w = _samples(tris, float(lim["lattice_m"]))
        if len(P):
            chunks.append((P, w))
    C = np.asarray([0.5 * (P.min(0) + P.max(0)) for P, _w in chunks], float)
    H = np.asarray([0.5 * (P.max(0) - P.min(0)) for P, _w in chunks], float)
    LB = _lower_bounds(C, H, E, starts)                       # chunks x carrier pieces
    # an upper bound of d_min: each chunk against the piece of its smallest bound
    u0 = math.inf
    for k, (P, _w) in enumerate(chunks):
        j = int(np.argmin(LB[k]))
        u0 = min(u0, float(_distance_to_pieces(P, [carrier[j][0]]).min()))
    band = float(lim["band_m"])
    cap = max(u0, 0.0) + band
    dist = []
    for k, (P, _w) in enumerate(chunks):
        sel = [carrier[j][0] for j in range(len(carrier)) if LB[k, j] <= cap]
        dist.append(_distance_to_pieces(P, sel))
    allP = np.vstack([P for P, _w in chunks])
    allw = np.concatenate([w for _P, w in chunks])
    alld = np.concatenate(dist)
    d_min = float(alld.min())
    keep = alld <= max(d_min, 0.0) + band
    sw = float(allw[keep].sum())
    if sw > 0.0:
        face = (allP[keep] * allw[keep][:, None]).sum(axis=0) / sw
    else:
        face = allP[keep].mean(axis=0)
    info.update(points=int(len(allP)), d_min_m=d_min, face_points=int(keep.sum()))
    return face, info
