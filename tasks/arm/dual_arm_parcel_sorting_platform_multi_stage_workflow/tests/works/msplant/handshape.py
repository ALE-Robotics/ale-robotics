"""One hand in three views: the unit's end effector at the closed command against the kit's hand.

The kit's hand is the kit body that carries an arm's tool, with its collision pieces (what the agent is handed and
what the assembly cell holds), read from the unit's documents-only description (docs/robot.xml: the released design
with the kit's own hand pieces; the hand's pieces and the tool site hang from the same kit body, so the as-built
draw does not move them in the hand frame). The unit's hand is the end effector the unit builds from
the catalogue's module: the palm's pieces and the two fingers' pieces on their hinges, here at the closed command.
Both are compared in the hand frame of the catalogue's module (placed by the tool frame the two state), piece by
piece, both ways: how far each piece of one reaches outside the union of the other's pieces. The distance of a point
to a union of convex pieces is exact (0 inside a piece; else the distance to the nearest point of a piece's surface).

`hand_shape(unit_dir)` -> {arm: {"unit_beyond_kit_m", "kit_beyond_unit_m", "worst": ..., "pieces": ...,
"fingers": [...] }} and `shape_findings(unit_dir, tol_m)` -> [text] (empty: one hand within tol_m both ways).
`finger_frames(cat, eid)` -> per finger: its collision pieces' volume centre against its centre of mass, and the
hinge point's distance to its pieces (the frame of a finger's meshes agrees with its mass properties).
"""
import json
import os

import numpy as np

SHAPE_TOL_M = 0.002                  # the self-collision map's own tolerance
KIT_HAND_DESCRIPTION = ("docs", "robot.xml")   # the unit's model that carries the kit's own hand pieces


def _pt_tri_dist(P, A, B, C):
    """Distances (n x m) of the points P (n x 3) to the triangles (A, B, C) (m x 3 each)."""
    P = P[:, None, :]
    ab, ac = (B - A)[None], (C - A)[None]
    ap = P - A[None]
    d1, d2 = (ab * ap).sum(-1), (ac * ap).sum(-1)
    bp = P - B[None]
    d3, d4 = (ab * bp).sum(-1), (ac * bp).sum(-1)
    cp = P - C[None]
    d5, d6 = (ab * cp).sum(-1), (ac * cp).sum(-1)
    vc = d1 * d4 - d3 * d2
    vb = d5 * d2 - d1 * d6
    va = d3 * d6 - d5 * d4
    with np.errstate(divide="ignore", invalid="ignore"):
        v_ab = d1 / (d1 - d3)
        w_ac = d2 / (d2 - d6)
        w_bc = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        den = 1.0 / (va + vb + vc)
    Aa, Bb, Cc = A[None], B[None], C[None]
    with np.errstate(invalid="ignore"):
        face = Aa + ab * (vb * den)[..., None] + ac * (vc * den)[..., None]
    conds = [(d1 <= 0) & (d2 <= 0), (d3 >= 0) & (d4 <= d3), (vc <= 0) & (d1 >= 0) & (d3 <= 0),
             (d6 >= 0) & (d5 <= d6), (vb <= 0) & (d2 >= 0) & (d6 <= 0),
             (va <= 0) & ((d4 - d3) >= 0) & ((d5 - d6) >= 0)]
    choices = [np.broadcast_to(Aa, face.shape), np.broadcast_to(Bb, face.shape), Aa + ab * v_ab[..., None],
               np.broadcast_to(Cc, face.shape), Aa + ac * w_ac[..., None], Bb + (Cc - Bb) * w_bc[..., None]]
    Q = face.copy()
    done = np.zeros(d1.shape, bool)
    for c, q in zip(conds, choices):
        sel = c & ~done
        Q[sel] = np.broadcast_to(q, face.shape)[sel]
        done |= c
    d = np.linalg.norm(P - Q, axis=-1)
    bad = ~np.isfinite(d)                       # a triangle of no area: the nearest of its corners
    if bad.any():
        dv = np.minimum(np.minimum(np.linalg.norm(P - Aa, axis=-1), np.linalg.norm(P - Bb, axis=-1)),
                        np.linalg.norm(P - Cc, axis=-1))
        d[bad] = dv[bad]
    return d


class Piece(object):
    """A convex piece: its hull's points, triangles and face planes in the hand frame."""

    def __init__(self, name, pts):
        from scipy.spatial import ConvexHull
        self.name = name
        h = ConvexHull(np.asarray(pts, float))
        self.pts = h.points[h.vertices]
        self.tris = h.points[h.simplices]
        self.eq = h.equations
        self.samples = np.concatenate([self.pts, self.tris.mean(axis=1)])     # corners and face centres
        self.volume = float(h.volume)
        tet = self.tris - self.pts.mean(axis=0)
        vol = np.abs(np.einsum("ij,ij->i", tet[:, 0], np.cross(tet[:, 1], tet[:, 2]))) / 6.0
        self.centre = (((self.tris.sum(axis=1) + self.pts.mean(axis=0)) / 4.0) * vol[:, None]).sum(0) / vol.sum()


class Union(object):
    """The union of convex pieces, prepared for distance queries."""

    def __init__(self, pieces):
        from scipy.spatial import cKDTree
        self.pieces = list(pieces)
        self.tree = cKDTree(np.concatenate([pc.pts for pc in self.pieces])) if self.pieces else None
        self.eq = np.concatenate([pc.eq for pc in self.pieces]) if self.pieces else np.zeros((0, 4))
        self.owner = np.concatenate([np.full(len(pc.eq), i) for i, pc in enumerate(self.pieces)]) \
            if self.pieces else np.zeros(0, int)

    def bounds(self, P):
        """(lower, upper) bounds of each point's distance to the union: the smallest over pieces of the largest
        plane distance (0 inside a piece) and the nearest corner of a piece."""
        P = np.asarray(P, float)
        plane = P @ self.eq[:, :3].T + self.eq[:, 3]
        per = np.full((len(P), len(self.pieces)), -np.inf)
        for i in range(len(self.pieces)):
            per[:, i] = plane[:, self.owner == i].max(axis=1)
        lower = np.maximum(per.min(axis=1), 0.0)
        upper = self.tree.query(P)[0]
        upper[lower <= 0] = 0.0
        return lower, upper, per

    def distance(self, P, chunk=2048):
        """Exact distance of each point P (n x 3) to the union (0 inside a piece)."""
        P = np.asarray(P, float)
        if not self.pieces:
            return np.full(len(P), np.inf)
        lower, best, per = self.bounds(P)
        for i, pc in enumerate(self.pieces):
            todo = np.where((lower > 0) & (per[:, i] < best))[0]
            for k in range(0, len(todo), chunk):
                idx = todo[k:k + chunk]
                d = _pt_tri_dist(P[idx], pc.tris[:, 0], pc.tris[:, 1], pc.tris[:, 2]).min(axis=1)
                best[idx] = np.minimum(best[idx], d)
        return best

    def farthest(self, P, chunk=256):
        """(the largest exact distance of the points P to the union, its index): branch and bound on the corners'
        upper bounds, exact distances only where they can exceed what is known."""
        P = np.asarray(P, float)
        lower, upper, _ = self.bounds(P)
        if not np.any(upper > 0):
            return 0.0, int(np.argmax(upper))
        i0 = int(np.argmax(lower))
        best, arg = float(self.distance(P[i0:i0 + 1])[0]), i0
        order = np.argsort(-upper)
        k = 0
        while k < len(order) and upper[order[k]] > best:
            idx = order[k:k + chunk]
            idx = idx[upper[idx] > best]
            d = self.distance(P[idx])
            j = int(np.argmax(d))
            if d[j] > best:
                best, arg = float(d[j]), int(idx[j])
            k += chunk
        return best, arg


def union_distance(P, pieces):
    """Exact distance of each point P (n x 3) to the union of the convex `pieces` (0 inside one)."""
    return Union(pieces).distance(P)


def reach_beyond(A, B):
    """How far the pieces A reach outside the union of B: (largest distance, the piece of A carrying it, its
    point, per piece of A its largest distance)."""
    U = Union(B)
    per = {}
    worst = (0.0, None, None)
    for pc in A:
        d, i = U.farthest(pc.samples)
        per[pc.name] = d
        if d > worst[0]:
            worst = (d, pc.name, [float(x) for x in pc.samples[i]])
    return worst[0], worst[1], worst[2], per


def _frame(z, x):
    z = np.asarray(z, float)
    z = z / np.linalg.norm(z)
    x = np.asarray(x, float)
    x = x - z * float(x @ z)
    x = x / np.linalg.norm(x)
    return np.column_stack([x, np.cross(z, x), z])


def _hand_frame_of_site(m, d, site, tool_frame):
    """(R, p): world -> hand frame, from the tool site and the module's tool frame in its hand frame."""
    sid = m.site(site).id
    Rs, ps = d.site_xmat[sid].reshape(3, 3), d.site_xpos[sid]
    Rh = _frame(tool_frame["z_axis"], tool_frame["x_axis"])
    ph = np.asarray(tool_frame["pos_m"], float)
    # hand point h -> site point s = Rh^T (h - ph) -> world w = Rs s + ps
    R = Rs @ Rh.T
    p = ps - R @ ph
    return R, p


def _geom_pieces(m, d, names, R, p):
    out = []
    import mujoco
    for nm in names:
        g = m.geom(nm).id
        if m.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
            continue
        mid = m.geom_dataid[g]
        a, n = m.mesh_vertadr[mid], m.mesh_vertnum[mid]
        v = m.mesh_vert[a:a + n].astype(float)
        w = v @ d.geom_xmat[g].reshape(3, 3).T + d.geom_xpos[g]
        out.append(Piece(nm, (w - p) @ R))
    return out


def _models(unit_dir):
    import mujoco
    from .answers import compile_mjcf
    with open(os.path.join(unit_dir, "bundle", "robot.json"), "r", encoding="utf-8") as f:
        rj = json.load(f)
    mb = compile_mjcf(os.path.join(unit_dir, "bundle", "robot.xml"))
    mt = compile_mjcf(os.path.join(unit_dir, *KIT_HAND_DESCRIPTION))
    db, dt = mujoco.MjData(mb), mujoco.MjData(mt)
    for a in rj["arms"].values():
        ee = a["end_effector"]
        for fj in ee.get("fingers") or []:
            jid = mb.joint(fj["joint"]).id
            db.qpos[mb.jnt_qposadr[jid]] = float(ee["ctrl_closed"])
    mujoco.mj_kinematics(mb, db)
    mujoco.mj_kinematics(mt, dt)
    return rj, (mb, db), (mt, dt)


def _tool_frame(cat, module):
    ee = ((cat or {}).get("end_effectors") or {}).get(module) or {}
    return ee.get("tool_frame")


def hand_pieces(unit_dir, cat=None, models=None):
    """{arm: {"kit": [Piece], "palm": [Piece], "fingers": [Piece]}} in the hand frame: the kit's hand pieces (the
    documents-only description's), and the unit's palm pieces and finger pieces at the closed command (the geoms robot.json
    lists: `envelope.hand_geom_names`, forms "kit" and the bundle's palm and pads)."""
    from .envelope import hand_geom_names
    from .catalogue import load as load_catalogue
    cat = cat or load_catalogue()
    rj, (mb, db), (mt, dt) = models or _models(unit_dir)
    out = {}
    for side, a in sorted(rj["arms"].items()):
        ee = a["end_effector"]
        tf = _tool_frame(cat, ee.get("module"))
        if not ee.get("fingers") or not tf:
            continue
        body = ee["body"]
        Rt, pt = _hand_frame_of_site(mt, dt, a["tool_site"], tf)
        Rb, pb = _hand_frame_of_site(mb, db, a["tool_site"], tf)
        cg = ee["collision_geoms"]
        out[side] = {"kit": _geom_pieces(mt, dt, hand_geom_names(rj, side, "kit"), Rt, pt),
                     "palm": _geom_pieces(mb, db, list(cg["palm"]), Rb, pb),
                     "fingers": [pc for _f, v in sorted(cg["fingers"].items()) for pc in _geom_pieces(mb, db, v, Rb, pb)]}
    return out


def hand_shape(unit_dir, cat=None):
    """Per arm: the unit's closed hand against the kit's hand, both ways, in the hand frame (metres)."""
    from .catalogue import load as load_catalogue
    cat = cat or load_catalogue()
    hp = hand_pieces(unit_dir, cat)
    kit = {s: v["kit"] for s, v in hp.items()}
    palm = {s: v["palm"] for s, v in hp.items()}
    fing = {s: v["fingers"] for s, v in hp.items()}
    out = {}
    for side in sorted(kit):
        K, U = kit[side], palm[side] + fing[side]
        ub, ub_piece, ub_pt, ub_per = reach_beyond(U, K)
        kb, kb_piece, kb_pt, kb_per = reach_beyond(K, U)
        pb, pb_piece, _p, _x = reach_beyond(palm[side], K)
        fb, fb_piece, _f, _y = reach_beyond(fing[side], K)
        out[side] = {"unit_beyond_kit_m": ub, "unit_worst_piece": ub_piece, "unit_worst_point_m": ub_pt,
                     "kit_beyond_unit_m": kb, "kit_worst_piece": kb_piece, "kit_worst_point_m": kb_pt,
                     "palm_beyond_kit_m": pb, "palm_worst_piece": pb_piece,
                     "fingers_beyond_kit_m": fb, "fingers_worst_piece": fb_piece,
                     "pieces": {"kit": len(K), "palm": len(palm[side]), "fingers": len(fing[side])},
                     "unit_beyond_kit_per_piece_m": ub_per,
                     "kit_pieces_beyond_unit_over_tol": sum(1 for v in kb_per.values() if v > SHAPE_TOL_M)}
    return out


def shape_findings(unit_dir, tol_m=SHAPE_TOL_M, cat=None):
    """[text] of the arms whose closed hand on the unit is not the kit's hand within tol_m both ways (empty: one
    hand)."""
    out = []
    for side, r in sorted(hand_shape(unit_dir, cat).items()):
        if r["unit_beyond_kit_m"] > tol_m:
            out.append("%s: the unit's closed hand reaches %.1f mm outside the kit's hand (%s)"
                       % (side, r["unit_beyond_kit_m"] * 1e3, r["unit_worst_piece"]))
        if r["kit_beyond_unit_m"] > tol_m:
            out.append("%s: the kit's hand reaches %.1f mm outside the unit's closed hand (%s)"
                       % (side, r["kit_beyond_unit_m"] * 1e3, r["kit_worst_piece"]))
    return out


def _stl_pieces(cat, rel_dir, prefix):
    from .hand import _read_stl
    d = os.path.join(cat.get("dir") or ".", rel_dir)
    out = []
    for f in sorted(x for x in os.listdir(d) if x.endswith(".stl")):
        tris = _read_stl(os.path.join(d, f))
        out.append(Piece("%s/%s" % (prefix, f), tris.reshape(-1, 3)))
    return out


def finger_frames(cat, eid):
    """Per finger of the catalogue's module `eid`: the volume centre of its collision pieces against its centre of
    mass, and its hinge point's distance to the pieces, in the hand frame (metres)."""
    ee = cat["end_effectors"][eid]
    out = []
    for fb in ee["fingers"]["bodies"]:
        pcs = _stl_pieces(cat, fb["collision"], fb["name"])
        vol = sum(p.volume for p in pcs)
        cen = sum(p.centre * p.volume for p in pcs) / vol
        com = np.asarray(fb["com_m"], float)
        hinge = np.asarray(fb["hinge_point_m"], float)
        lo = np.min([p.pts.min(0) for p in pcs], axis=0)
        hi = np.max([p.pts.max(0) for p in pcs], axis=0)
        out.append({"finger": fb["name"], "pieces": len(pcs), "volume_m3": vol,
                    "pieces_centre_m": [float(x) for x in cen], "com_m": [float(x) for x in com],
                    "centre_minus_com_m": [float(x) for x in cen - com],
                    "hinge_point_m": [float(x) for x in hinge],
                    "hinge_to_pieces_m": float(union_distance(hinge[None], pcs)[0]),
                    "pieces_box_m": [[float(x) for x in lo], [float(x) for x in hi]]})
    return out


__all__ = ["SHAPE_TOL_M", "Piece", "Union", "union_distance", "reach_beyond", "hand_pieces", "hand_shape", "shape_findings",
           "finger_frames"]
