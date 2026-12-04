"""Scoring item H, holes (every hole step counts once; the holes factor of each part's design recovery under
aggregate.mode "recovery", weight 0.20 under the first version's mode "sum"), and the feature preference among a
part's candidate poses.

Reference side: the hole steps of features.json (concave cylinder patches of the authors' mesh found by
primitives.find_cylinders; 64 per strut), each with axis, radius and two ends in its design's frame; graded = position
gradable in seen.json (all without it).

Submission side: the concave cylinders of the submitted part's own tessellation (geom.mesh_solid, the triangles the
other items use), found with the vendored primitives.py in three passes over the same triangles:
  1 smooth     primitives.find_cylinders with the reference's HOLE_RULE unchanged (analytic cylinders and B-spline bores
               tessellate at <= 0.1 rad, fine facets): the code that built the reference table
  2 trimmed    a smooth component that fails the cylinder test (a bore chained through a tangent fillet, a rounded
               or lead-in mouth into its neighbouring faces): its dominant local axes (the cross product of two
               neighbouring faces' normals is the axis on a cylinder; clustered, holes.axis_*), and for each axis the
               component's faces within holes.trim_perp_deg of perpendicular to it; each edge-connected piece of those
               is tested again
  3 facets     the faces not used yet, linked across edges whose dihedral is <= holes.facet_link_deg (a bore written
               as a prism of as few as holes.facet_min_facets flat facets, e.g. 12), tested whole or cut as in pass 2;
               a piece counts when it passes the same cylinder test, spans >= holes.facet_min_span_deg about its axis
               and has >= holes.facet_min_facets distinct facet planes
  merge        pieces of one wall (coaxial, same radius, extents touching: holes.merge_*) become one cylinder
Every piece is tested as in find_cylinders: >= HOLE_RULE min_facets faces, normals spanning a plane, vertices on a
circle about the normal-plane axis within max(res_abs_mm, res_rel x r), area-weighted normals towards the axis.

Matching, per Body, at a pose T (submission -> design): every graded reference step and every submitted cylinder
(moved by T) give
  angle    between the axes (deg, sign free)
  offset   sqrt(radial^2 + gap^2): radial = distance of the reference step's axis midpoint from the submitted axis
           line, gap = how far the two axial extents are apart along the submitted axis (0 when they overlap)
  dr       difference of the radii
a pair is admissible when offset <= holes.match_cap_factor x the zero point of the size class's offset band; the
one-to-one assignment (Hungarian) minimises the sum of min(offset / zero, clip) + min(dr / zero_r, clip) +
min(angle / zero_angle, clip). A matched step scores band(offset) x band(dr) x band(angle) (dr only where the step's
radius is gradable: its mouth is seen without an insert in it, seen.json); an unmatched step 0.
H = mean over all graded steps of the strut (all 13 Bodies); the steps of a missing or unfitted Body score 0.

Two rules on surplus submitted cylinders (holes.structure_read, holes.extras_charge; the rules of
tasks/hand/dexterous_hand_cad_design_from_photos/tests/grade.py [holes] and [extras], adapted to this matcher):
  structure  the submitted holes of a part: its concave cylinders spanning >= holes.structure_min_span_deg about
             their axis, joined (transitively) when their axis lines lie within the zero ends of the offset and angle
             bands of each other (the distance of each one's middle from the other's line) and their extents along
             the axis touch (a gap of at most holes.structure_touch_mm), as the original's steps form its holes
             (features.json rules.hole: coaxial and touching along the axis). A submitted hole is read
             against a hole of the original when one of its cylinders is admissible (as above) for one of that hole's
             graded steps with offset and angle inside their zero ends; when more of its cylinders are admissible for
             that hole than the hole has graded steps, as many as it has steps are read, chosen by structure and never
             by their score: the longest first (lengths within holes.structure_tie_mm a tie), ties to the larger
             radius, then the finder's order; the others are not read against that hole (statistic
             holes_steps_unread)
  extras     a submitted cylinder spanning >= holes.extras_min_span_deg, at least holes.extras_min_length_mm long,
             of a radius within holes.extras_radius_mm, that is neither credited (assigned with a score above 0 to a
             graded step) nor matched one to one (axis line within the zero ends of the offset and angle bands of the
             step's middle and axis, the radius free) to a step of the original that is not credited, is an extra; a
             cylinder not read by the structural choice and credited nowhere is an extra. Every extra adds one step to
             its part's divisor (statistic holes_steps_extra): the part's holes score is the sum of its step scores
             over its graded steps plus its extras, and H is the sum over the strut over the same sums of divisors.
Four more rules on what may stand for a step (the item only, rules=True):
  arc        (holes.arc_full_deg > 0) a submitted cylinder stands for a step that goes all round (features.json
             full_turn) only when it spans >= holes.arc_full_deg, for a part-round step only when it spans >=
             holes.arc_share x that step's span_deg; so a slot through two candidate places, or a copy closer than
             one diameter, which leave two part-round walls, stands for no full-turn step
  length     (holes.match_min_length_mm > 0) a submitted cylinder shorter than holes.match_min_length_mm along its
             axis stands for no step (the 0.4 mm part of the hand task's eligibility floor; equal to
             holes.extras_min_length_mm, so every cylinder that can score can also be charged): short rings at
             several radii, kept apart along the axis so that they are separate holes, cannot be read by score
  depth      (holes.beyond_not_read) a submitted cylinder whose extent along its axis overlaps the graded extent of
             an original hole (the union of the hole's graded steps, projected on the cylinder's axis) by at most
             holes.structure_touch_mm lies beyond that hole: it is not read against it (depth is not graded)
  seen       (holes.extras_seen_only) an extra candidate that stands within the graded extent of no original hole
             (axis line within the zero ends of the offset and angle bands of a step, and not beyond its hole) is
             an extra only when a point of one of its two end circles lies within the offset band's zero point of
             the original's surface marked seen; an unread cylinder stays an extra. With
             holes.extras_free_steps_any_radius, a cylinder below extras_radius_mm whose axis line lies within those
             zero ends of a step whose radius is not graded is an extra candidate too.
The radius band holes.radius_mm is one pair, or a pair per size class ({"small": [..], "large": [..]}).
The fit's feature preference (pose_preference) reads the steps without these rules.

pose_preference(ctx, solid, design_key, T) -> the mean of the part's step scores and flat-face scores (the
plane scores on items_planes' ranking subset) at T, or None when the design has no graded feature: the fit's
feature preference among candidate poses (fit.feature_tie).

Configuration: section "holes" of grader_config.json over HOLES_DEFAULTS.
"""
import math

import numpy as np

from . import primitives as pr
from .geom import apply, apply_dir, band, hungarian
from .items_shape import body_pose, graded_steps, section
from .recognise import submission_geo

HOLES_DEFAULTS = {
    "offset_mm": {"small": [0.12, 0.60], "large": [0.20, 1.00]},
    "radius_mm": [0.08, 0.35],
    "angle_deg": [2.0, 10.0],
    "match_cap_factor": 2.0,
    "cost_clip": 2.0,
    "trim_perp_deg": 2.0,
    "facet_link_deg": 46.0,
    "facet_min_facets": 4,
    "facet_min_span_deg": 90.0,
    "axis_min_dihedral_deg": 1.0,
    "axis_cluster_deg": 2.0,
    "axis_min_support": 4,
    "axis_max_candidates": 4,
    "merge_angle_deg": 1.0,
    "merge_axis_mm": 0.02,
    "merge_radius_mm": 0.02,
    "merge_gap_mm": 0.2,
    "structure_read": False,
    "structure_min_span_deg": 300.0,
    "structure_tie_mm": 0.01,
    "structure_touch_mm": 0.2,
    "extras_charge": False,
    "extras_min_span_deg": 300.0,
    "extras_min_length_mm": 0.4,
    "extras_radius_mm": [0.40, 7.35],
    "arc_full_deg": 0.0,
    "arc_share": 0.75,
    "match_min_length_mm": 0.0,
    "extras_seen_only": False,
    "extras_free_steps_any_radius": False,
    "beyond_not_read": False,
}


def radius_band(C, size_class):
    """The radius band of a size class: holes.radius_mm is one pair for every part or a pair per size class."""
    rb = C["radius_mm"]
    return rb[size_class] if isinstance(rb, dict) else rb


def _seen_tree(ctx, key):
    """KD-tree of the design's dense samples marked seen (cached), or None."""
    from scipy.spatial import cKDTree
    from .items_shape import marks
    st = ctx.cache.setdefault("holes_seen_trees", {})
    if key not in st:
        D = ctx.ref.designs[key]["geo"].dense()[0]
        m = marks(ctx, key)["dense"]
        st[key] = cKDTree(D[m]) if int(m.sum()) else None
    return st[key]


def _end_circles_seen(ctx, key, p, d, t_range, r, zero, n=24):
    """[extras] True when a point of one of the wall's two end circles (design frame) lies within `zero` of the
    original's surface marked seen."""
    tree = _seen_tree(ctx, key)
    if tree is None:
        return False
    a = np.array([1.0, 0.0, 0.0]) if abs(float(d[0])) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(d, a)
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    th = np.linspace(0.0, 2.0 * math.pi, n, endpoint=False)
    ring = r * (np.outer(np.cos(th), u) + np.outer(np.sin(th), v))
    pts = np.vstack([p + d * float(t) + ring for t in t_range])
    dist, _i = tree.query(pts, distance_upper_bound=float(zero) + 1e-9)
    return bool(np.isfinite(dist).any())


# ============================================================================ submitted cylinders
def _patch(mesh, fi, rule):
    """The cylinder test of primitives.find_cylinders on one set of faces: the cylinder dict (same keys) or None."""
    if len(fi) < rule["min_facets"]:
        return None
    w = mesh.A[fi]
    if w.sum() <= 0:
        return None
    Nn = mesh.N[fi]
    vid = np.unique(mesh.F[fi])
    P = mesh.V[vid]
    cyl = pr.fit_cylinder(P, Nn, w)
    if cyl is None:
        return None
    ev = cyl["ev"]
    if ev[0] > rule["ev0_max"] or ev[1] < rule["ev1_min"]:
        return None
    r, res, d, centre = cyl["radius"], cyl["res"], cyl["dir"], cyl["centre"]
    if res.max() > max(rule["res_abs_mm"], rule["res_rel"] * r):
        return None
    rel = mesh.C[fi] - centre
    radial = rel - np.outer(rel @ d, d)
    concave = float(np.sum(w * np.einsum("ij,ij->i", Nn, radial))) < 0
    t = (P - centre) @ d
    t0, t1 = float(t.min()), float(t.max())
    point = centre + d * 0.5 * (t0 + t1)
    loc = {v: i for i, v in enumerate(vid.tolist())}
    faces_local = [[loc[v] for v in tri] for tri in mesh.F[fi].tolist()]
    span, step = pr.angular_span(P, point, d, faces_local, rule["span_bin_deg"])
    return {"concave": bool(concave), "radius": float(r), "dir": d, "point": point,
            "t_range": (t0 - 0.5 * (t0 + t1), t1 - 0.5 * (t0 + t1)), "length": t1 - t0,
            "max_residual": float(res.max()), "span_deg": span, "facet_step_deg": step, "faces": np.sort(fi),
            "area": float(w.sum())}


def _groups(lab, members):
    """Lists of face indices per label, for the faces `members` (label order)."""
    lab = lab[members]
    order = np.argsort(lab, kind="stable")
    ls = lab[order]
    if not len(ls):
        return []
    starts = np.r_[0, np.nonzero(np.diff(ls))[0] + 1]
    ends = np.r_[starts[1:], len(ls)]
    return [np.sort(members[order[s:e]]) for s, e in zip(starts, ends)]


def _sub_labels(mesh, keep_face, edge_ok):
    """Connected components of the faces keep_face over the adjacency edges edge_ok (labels for every face; faces
    outside keep_face get their own label)."""
    sel = edge_ok & keep_face[mesh.fa] & keep_face[mesh.fb]
    return pr.connected_labels(len(mesh.F), mesh.fa[sel], mesh.fb[sel])


def _facet_planes(N, tol_deg=1.0):
    """Number of distinct facet planes among unit normals N (greedy, in order, within tol_deg)."""
    reps = np.zeros((0, 3))
    c = math.cos(math.radians(tol_deg))
    for nv in N:
        if not len(reps) or float((reps @ nv).max()) < c:
            reps = np.vstack([reps, nv])
    return len(reps)


def _local_axes(mesh, edges, C):
    """Dominant axis directions of a set of adjacency edges: on a cylinder, the cross product of two neighbouring
    faces' normals is the axis. Directions (sign-free) of the edges whose dihedral is >= holes.axis_min_dihedral_deg,
    clustered greedily within holes.axis_cluster_deg; at most holes.axis_max_candidates directions with at least
    holes.axis_min_support edges each, the best supported first (deterministic)."""
    e = edges[mesh.dih[edges] >= float(C["axis_min_dihedral_deg"])]
    if len(e) < int(C["axis_min_support"]):
        return []
    u = np.cross(mesh.N[mesh.fa[e]], mesh.N[mesh.fb[e]])
    ln = np.linalg.norm(u, axis=1)
    u = u[ln > 1e-12] / ln[ln > 1e-12, None]
    cmin = math.cos(math.radians(float(C["axis_cluster_deg"])))
    rem = np.arange(len(u))
    out = []
    while len(rem) >= int(C["axis_min_support"]) and len(out) < int(C["axis_max_candidates"]):
        centres = rem[np.linspace(0, len(rem) - 1, min(len(rem), 400)).astype(np.int64)]
        G = np.abs(u[centres] @ u[rem].T) >= cmin
        cnt = G.sum(axis=1)
        k = int(np.argmax(cnt))
        if cnt[k] < int(C["axis_min_support"]):
            break
        mem = rem[G[k]]
        ref = u[centres[k]]
        sg = np.sign(u[mem] @ ref)
        ax = (u[mem] * np.where(sg == 0, 1.0, sg)[:, None]).sum(axis=0)
        out.append(ax / np.linalg.norm(ax))
        rem = rem[~G[k]]
    return out


def _merge(cyls, C):
    """Concave cylinders that are pieces of one wall (axes within holes.merge_angle_deg and holes.merge_axis_mm, radii
    within holes.merge_radius_mm, axial extents overlapping or within holes.merge_gap_mm) merged into one: the larger
    piece's axis, the area-weighted radius, the union of the extents, the summed span (at most 360)."""
    order = sorted(range(len(cyls)), key=lambda i: -cyls[i]["area"])
    used = [False] * len(cyls)
    out = []
    ca = math.cos(math.radians(float(C["merge_angle_deg"])))
    for i in order:
        if used[i]:
            continue
        used[i] = True
        base = dict(cyls[i])
        d, p = base["dir"], base["point"]
        lo, hi = base["t_range"]
        area, rsum, span = base["area"], base["radius"] * base["area"], base["span_deg"]
        for j in order:
            if used[j]:
                continue
            c = cyls[j]
            if abs(float(c["dir"] @ d)) < ca or abs(c["radius"] - base["radius"]) > float(C["merge_radius_mm"]):
                continue
            v = c["point"] - p
            if float(np.linalg.norm(v - d * float(v @ d))) > float(C["merge_axis_mm"]):
                continue
            tc = float(v @ d)
            half = 0.5 * c["length"]
            clo, chi = tc - half, tc + half
            if max(lo, clo) - min(hi, chi) > float(C["merge_gap_mm"]):
                continue
            used[j] = True
            lo, hi = min(lo, clo), max(hi, chi)
            area += c["area"]
            rsum += c["radius"] * c["area"]
            span += c["span_deg"]
            base["pass"] = base["pass"] + "+" + c["pass"]
        mid = 0.5 * (lo + hi)
        base["point"] = p + d * mid
        base["t_range"] = (lo - mid, hi - mid)
        base["length"] = hi - lo
        base["radius"] = rsum / area
        base["area"] = area
        base["span_deg"] = min(360.0, span)
        out.append(base)
    return out


def find_concave_cylinders(V, F, C):
    """Concave cylinders of a tessellation (module docstring, passes 1-3, then the merge of pieces): [{"radius", "dir",
    "point", "t_range", "length", "span_deg", "facet_step_deg", "max_residual", "area", "pass"}]."""
    rule = pr.HOLE_RULE
    mesh = pr.Mesh(V, F)
    n = len(mesh.F)
    used = np.zeros(n, bool)
    out = []
    sin_t = math.sin(math.radians(float(C["trim_perp_deg"])))

    def take(c, tag):
        used[c["faces"]] = True
        if c["concave"]:
            c = dict(c)
            c["pass"] = tag
            out.append(c)

    def accept(c, facets):
        if c is None:
            return False
        if not facets:
            return True
        if not c["concave"] or c["span_deg"] < float(C["facet_min_span_deg"]):
            return False
        return _facet_planes(mesh.N[c["faces"]]) >= int(C["facet_min_facets"])

    def trimmed(fi, edge_ok, facets, tag):
        """The faces of component fi perpendicular (within trim_perp_deg) to each of its dominant local axes, each
        connected piece tested as a cylinder."""
        inside = np.zeros(n, bool)
        inside[fi] = True
        edges = np.nonzero(edge_ok & inside[mesh.fa] & inside[mesh.fb])[0]
        for ax in _local_axes(mesh, edges, C):
            keep = inside & ~used
            keep[fi] &= np.abs(mesh.N[fi] @ ax) <= sin_t
            k = int(keep.sum())
            if k < rule["min_facets"]:
                continue
            for g in _groups(_sub_labels(mesh, keep, edge_ok), np.nonzero(keep)[0]):
                c = _patch(mesh, g, rule)
                if accept(c, facets):
                    take(c, tag)

    # pass 1: the reference's finder unchanged
    for c in pr.find_cylinders(mesh, rule):
        take(c, "smooth")
    # pass 2: the smooth components that failed, cut along their dominant local axes
    smooth = mesh.dih < rule["smooth_deg"]
    lab = mesh.components(rule["smooth_deg"], strict=True)
    for fi in _groups(lab, np.nonzero(~used)[0]):
        if len(fi) >= rule["min_facets"]:
            trimmed(fi, smooth, False, "trimmed")
    # pass 3: coarse facets (the faces not used yet, linked across dihedrals <= facet_link_deg), as one piece or cut
    link = mesh.dih <= float(C["facet_link_deg"])
    free = ~used
    lab3 = _sub_labels(mesh, free, link)
    for fi in _groups(lab3, np.nonzero(free)[0]):
        if len(fi) < rule["min_facets"] or used[fi].any():
            continue
        c = _patch(mesh, fi, rule)
        if accept(c, True):
            take(c, "facets")
        elif c is None:
            trimmed(fi, link, True, "facets")
    for c in out:
        c.pop("faces", None)
    return _merge(out, C)


def submitted_cylinders(ctx, s):
    """The concave cylinders of a submitted part in the submission frame (cached on ctx.cache)."""
    st = ctx.cache.setdefault("holes_cylinders", {})
    if s["sid"] not in st:
        g = submission_geo(ctx, s)
        st[s["sid"]] = [] if g is None else find_concave_cylinders(g.V, g.F, section(ctx, "holes", HOLES_DEFAULTS))
    return st[s["sid"]]


# ============================================================================ matching
def _hole_groups(cyl, sp, sd, C, ob, ab):
    """[structure] The submitted holes of a part: index lists (finder order) of its cylinders spanning >=
    structure_min_span_deg, joined when their axis lines lie within the zero ends of the offset and angle bands of each
    other and their extents along the axis touch (gap <= structure_touch_mm), transitively. Built from the submission
    alone (at pose T)."""
    idx = [j for j, c in enumerate(cyl) if c["span_deg"] >= float(C["structure_min_span_deg"])]
    off_max, ang_max = float(ob[1]), float(ab[1])
    root = {j: j for j in idx}

    def find(j):
        while root[j] != j:
            j = root[j]
        return j

    def dist(a, b):
        v = sp[a] - sp[b]
        return float(np.linalg.norm(v - sd[b] * float(v @ sd[b])))
    for x in range(len(idx)):
        for y in range(x + 1, len(idx)):
            a, b = idx[x], idx[y]
            if math.degrees(math.acos(min(1.0, abs(float(sd[a] @ sd[b]))))) >= ang_max:
                continue
            if max(dist(a, b), dist(b, a)) >= off_max:
                continue
            gap = abs(float((sp[a] - sp[b]) @ sd[b])) - 0.5 * (cyl[a]["length"] + cyl[b]["length"])
            if gap > float(C["structure_touch_mm"]):
                continue
            ra, rb = find(a), find(b)
            if ra != rb:
                root[max(ra, rb)] = min(ra, rb)
    groups = {}
    for j in idx:
        groups.setdefault(find(j), []).append(j)
    return [groups[k] for k in sorted(groups)]


def _read_by_structure(steps, cyl, sp, sd, cost, near, big, C, ob, ab):
    """[structure] Sets cost[rows of a hole, j] = big for the cylinders a submitted hole holds beyond the original
    hole's graded steps (module docstring); returns the set of cylinders not read against some hole."""
    tie = float(C["structure_tie_mm"])
    rows = {}
    for i, (st, _rg) in enumerate(steps):
        rows.setdefault(st.get("hole", st["id"]), []).append(i)
    unread = set()
    elig = cost < big
    for g in _hole_groups(cyl, sp, sd, C, ob, ab):
        for h in sorted(rows, key=lambda h: rows[h][0]):
            rs = rows[h]
            if not near[np.ix_(rs, g)].any():
                continue
            el = [j for j in g if elig[rs, j].any()]
            if len(el) <= len(rs):
                continue
            keep, left = [], list(el)
            while len(keep) < len(rs):
                deep = max(cyl[j]["length"] for j in left)
                cand = [j for j in left if cyl[j]["length"] >= deep - tie]
                j = sorted(cand, key=lambda j: (-cyl[j]["radius"], j))[0]
                keep.append(j)
                left.remove(j)
            for j in left:
                cost[rs, j] = big
                unread.add(j)
    return unread


def _extras(ctx, key, steps, cyl, sp, sd, credited, cred_rows, unread, C, ob, ab, radial, ang, beyond):
    """[extras] The number of extra cylinders of one part (module docstring): the unread ones credited nowhere and the
    candidates matched neither to a credited step nor, one to one, to a step that is not credited; with
    holes.extras_seen_only, a candidate that stands within the graded extent of no hole of the original is charged
    only when one of its end circles lies within the offset band's zero point of the original's seen surface."""
    lo, hi = float(C["extras_radius_mm"][0]), float(C["extras_radius_mm"][1])
    zero_off, zero_ang = float(ob[1]), float(ab[1])
    at = (radial < zero_off) & (ang < zero_ang)
    near_free = np.zeros(len(cyl), bool)
    if bool(C["extras_free_steps_any_radius"]):
        free = [i for i, (_st, rg) in enumerate(steps) if not rg]
        if free:
            near_free = at[free].any(axis=0)
    cand = [j for j, c in enumerate(cyl) if c["span_deg"] >= float(C["extras_min_span_deg"])
            and c["length"] >= float(C["extras_min_length_mm"]) - 1e-9
            and (lo <= c["radius"] <= hi or (c["radius"] < lo and near_free[j]))]
    left = [j for j in cand if j not in credited and j not in unread]
    refs = [i for i in range(len(steps)) if i not in cred_rows]
    matched = set()
    if refs and left:
        N = np.zeros((len(refs), len(left)))
        for a, i in enumerate(refs):
            for b, j in enumerate(left):
                N[a, b] = 1.0 if (at[i, j] and not beyond[i, j]) else 0.0
        for a, b in hungarian(-N):
            if N[a, b] > 0:
                matched.add(left[b])
    extra = (set(unread) - set(credited)) | (set(left) - matched)
    if bool(C["extras_seen_only"]):
        keep = set()
        for j in sorted(extra):
            if j in unread or (at[:, j] & ~beyond[:, j]).any() or _end_circles_seen(
                    ctx, key, sp[j], sd[j], cyl[j]["t_range"], cyl[j]["radius"], zero_off):
                keep.add(j)
        extra = keep
    return len(extra)


def step_scores(ctx, s, key, T, rules=False):
    """[(step id, score, detail)] of every graded step of design `key` for part s at pose T (module docstring).
    rules=True applies the structure and extras rules (as configured) and returns (rows, extras, unread)."""
    C = section(ctx, "holes", HOLES_DEFAULTS)
    steps = graded_steps(ctx, key)
    if not steps:
        return ([], 0, 0) if rules else []
    T = np.asarray(T, float)
    ob = C["offset_mm"][ctx.ref.designs[key]["size_class"]]
    rb, ab = radius_band(C, ctx.ref.designs[key]["size_class"]), C["angle_deg"]
    cap = float(C["match_cap_factor"]) * float(ob[1])
    clip = float(C["cost_clip"])
    cyl = submitted_cylinders(ctx, s) if s is not None else []
    if not cyl:
        rows = [(st["id"], 0.0, {"matched": False}) for st, _r in steps]
        return (rows, 0, 0) if rules else rows
    sd = apply_dir(T, np.array([c["dir"] for c in cyl]))
    sd /= np.linalg.norm(sd, axis=1, keepdims=True)
    sp = apply(T, np.array([c["point"] for c in cyl]))
    s_lo = np.array([c["t_range"][0] for c in cyl])
    s_hi = np.array([c["t_range"][1] for c in cyl])
    s_r = np.array([c["radius"] for c in cyl])
    ns, nc = len(steps), len(cyl)
    off = np.zeros((ns, nc))
    ang = np.zeros((ns, nc))
    dr = np.zeros((ns, nc))
    radial_m = np.zeros((ns, nc))
    lo_m = np.zeros((ns, nc))
    hi_m = np.zeros((ns, nc))
    for i, (st, _rg) in enumerate(steps):
        a, b = np.asarray(st["ends_mm"][0], float), np.asarray(st["ends_mm"][1], float)
        dref = np.asarray(st["axis_dir"], float)
        mid = 0.5 * (a + b)
        cosang = np.clip(np.abs(sd @ dref), 0.0, 1.0)
        ang[i] = np.degrees(np.arccos(cosang))
        v = mid - sp
        tm = np.einsum("ij,ij->i", v, sd)
        radial = np.linalg.norm(v - sd * tm[:, None], axis=1)
        ta = np.einsum("ij,ij->i", a - sp, sd)
        tb = np.einsum("ij,ij->i", b - sp, sd)
        lo, hi = np.minimum(ta, tb), np.maximum(ta, tb)
        gap = np.maximum(0.0, np.maximum(lo, s_lo) - np.minimum(hi, s_hi))
        off[i] = np.sqrt(radial ** 2 + gap ** 2)
        radial_m[i], lo_m[i], hi_m[i] = radial, lo, hi
        dr[i] = np.abs(s_r - float(st["radius_mm"]))
    cost = (np.minimum(off / float(ob[1]), clip) + np.minimum(dr / float(rb[1]), clip) +
            np.minimum(ang / float(ab[1]), clip))
    big = 1e6
    cost = np.where(off <= cap, cost, big)
    unread = set()
    beyond = np.zeros((ns, nc), bool)
    if rules and float(C["arc_full_deg"]) > 0:
        # [arc] a wall stands for a full-turn step only when it spans arc_full_deg, for a part-round step only when
        # it spans arc_share of that step's arc
        s_span = np.array([c["span_deg"] for c in cyl])
        for i, (st, _rg) in enumerate(steps):
            need = (float(C["arc_full_deg"]) if st.get("full_turn", True) else
                    float(C["arc_share"]) * float(st["span_deg"]))
            cost[i, s_span < need - 1e-9] = big
    if rules and float(C["match_min_length_mm"]) > 0:
        # [length] a wall shorter than match_min_length_mm along its axis stands for no step
        s_len = np.array([c["length"] for c in cyl])
        cost[:, s_len < float(C["match_min_length_mm"]) - 1e-9] = big
    if rules and bool(C["beyond_not_read"]):
        # [depth] a wall whose extent along its axis overlaps the graded extent of an original hole (the union of the
        # hole's graded steps) by at most structure_touch_mm lies beyond that hole: it is not read against it
        rows_of = {}
        for i, (st, _rg) in enumerate(steps):
            rows_of.setdefault(st.get("hole", st["id"]), []).append(i)
        touch = float(C["structure_touch_mm"])
        for rs in rows_of.values():
            ov = np.minimum(hi_m[rs].max(axis=0), s_hi) - np.maximum(lo_m[rs].min(axis=0), s_lo)
            beyond[np.ix_(rs, np.nonzero(ov <= touch)[0])] = True
        cost = np.where(beyond, big, cost)
    if rules and bool(C["structure_read"]):
        near = (cost < big) & (off < float(ob[1])) & (ang < float(ab[1]))
        unread = _read_by_structure(steps, cyl, sp, sd, cost, near, big, C, ob, ab)
    match = {i: j for i, j in hungarian(cost) if cost[i, j] < big}
    out = []
    for i, (st, rg) in enumerate(steps):
        j = match.get(i)
        if j is None:
            out.append((st["id"], 0.0, {"matched": False}))
            continue
        sc = band(off[i, j], ob) * (band(dr[i, j], rb) if rg else 1.0) * band(ang[i, j], ab)
        out.append((st["id"], float(sc), {"matched": True, "offset_mm": float(off[i, j]), "dr_mm": float(dr[i, j]),
                                          "angle_deg": float(ang[i, j]), "radius_graded": bool(rg),
                                          "pass": cyl[j]["pass"]}))
    if not rules:
        return out
    n_extra = 0
    if bool(C["extras_charge"]):
        credited = {j for i, j in match.items() if out[i][1] > 0.0}
        cred_rows = {i for i, j in match.items() if out[i][1] > 0.0}
        n_extra = _extras(ctx, key, steps, cyl, sp, sd, credited, cred_rows, unread, C, ob, ab, radial_m, ang,
                          beyond)
    return out, n_extra, len(unread)


def pose_preference(ctx, s, key, T):
    """The fit's feature callback: mean score of the part's graded hole steps and flat faces at pose T (flat faces on
    the ranking subset), None when the design has none."""
    from .items_planes import plane_scores
    if submission_geo(ctx, s) is None:
        return 0.0
    h = [x[1] for x in step_scores(ctx, s, key, T)]
    p = [x[1] for x in plane_scores(ctx, s, key, T, full=False)]
    if not h and not p:
        return None
    return float(sum(h) + sum(p)) / float(len(h) + len(p))


def item(ctx):
    """Scoring item H (module docstring): {"score", "per_part", "diagnostics"}."""
    per, tot, n, diags = {}, 0.0, 0, []
    misses = []
    n_extra = n_unread = 0
    extra_parts, unread_parts = [], []
    for tag in ctx.ref.tags:
        key = ctx.ref.family_of[tag]
        steps = graded_steps(ctx, key)
        n += len(steps)
        if not steps:
            per[tag] = {"score": None, "steps": 0, "design": key}
            continue
        s, T = body_pose(ctx, tag)
        if s is None or T is None or submission_geo(ctx, s) is None:
            per[tag] = {"score": 0.0, "steps": len(steps), "design": key,
                        "why": "missing" if s is None else "not fitted"}
            continue
        rows, nx, nu = step_scores(ctx, s, key, T, rules=True)
        tot += sum(r[1] for r in rows)
        n += nx
        n_extra += nx
        n_unread += nu
        per[tag] = {"score": float(sum(r[1] for r in rows)) / float(len(rows) + nx), "steps": len(steps), "design": key,
                    "found_cylinders": len(submitted_cylinders(ctx, s)), "extra_steps": nx, "unread_steps": nu,
                    "per_step": {r[0]: dict(r[2], score=r[1]) for r in rows}}
        if nx:
            extra_parts.append("%s (%d)" % (tag, nx))
        if nu:
            unread_parts.append("%s (%d)" % (tag, nu))
        misses.extend((tag, r[0]) for r in rows if not r[2]["matched"])
    H = tot / n if n else 0.0
    if misses:
        diags.append("Holes: %d of %d graded hole steps have no matching bore (%s)." % (
            len(misses), n, ", ".join("%s %s" % m for m in misses[:6])))
    if extra_parts:
        diags.append("Holes: extra hole steps (matched to no step of the original; each counts in its part's holes "
                     "score): %s." % ", ".join(extra_parts[:13]))
    if unread_parts:
        diags.append("Holes: hole steps not read (a hole with more steps than the original's: the longest read, ties "
                     "to the larger radius): %s." % ", ".join(unread_parts[:13]))
    ctx.stats["holes_graded_steps"] = float(n - n_extra)
    ctx.stats["holes_unmatched_steps"] = float(len(misses))
    ctx.stats["holes_steps_extra"] = float(n_extra)
    ctx.stats["holes_steps_unread"] = float(n_unread)
    ctx.stats["holes_found_cylinders"] = float(sum(v.get("found_cylinders", 0) for v in per.values()))
    return {"score": float(H), "per_part": per, "diagnostics": diags}


__all__ = ["HOLES_DEFAULTS", "find_concave_cylinders", "item", "pose_preference", "step_scores", "submitted_cylinders"]
