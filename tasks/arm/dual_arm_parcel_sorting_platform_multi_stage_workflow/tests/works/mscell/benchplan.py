"""The works' bench plan for any kit: where every loose unit rests on the bench before a run.

`plan_for_kit(kit_dir, panda_dir, key)` -> (plan, report). Deterministic from the kit's geometry, masses, joints and
mates; nothing of it is drawn (the key serves the construct level's drawn layouts only):
  1. rests: per loose unit the stable poses of its collision hull on a plane (centre of mass from the kit's bodies),
     the likeliest first; each candidate is dropped in physics (the unit alone on the bench, `settle_s`) and kept when
     it stays within `settle_mm` / `settle_deg` of where it was put; of the kept rests the works take one that leaves a
     graspable pair of faces (two opposite near-vertical faces of its hull, at most `grip_width_max_m` apart, sharing at
     least `grip_slab_m` of height; on a riser also the unit's thickness), then the likeliest; a rest from which no
     grasp of the cell's hand holds the unit, can be made by the hand and gives a hand pose at the unit's place (and at
     a stand-off back along its insertion) that the Panda of its side reaches clear of the robot built so far and of the
     bench (rule B10, `reach.py`) is passed over before it is dropped; a kit whose unit has no rest that stays put with a graspable
     pair is refused, and one whose unit has no such rest that also gives a reached grasp is refused by rule B10 with
     the numbers of the closest candidate; the candidates are capped by printed constants (at most `rests_max()` rests
     of a unit, and B10's own caps per rest), the first that passes ends the unit's search, and no kit is refused for
     the checker's own cost; the report's "turn" gives B10's turn figures of the chosen rests (reported, not judged);
  2. risers: a unit whose rest is lower than `riser_below_m` lies on a riser (two blocks under its ends along the
     horizontal direction in which its collision pieces spread most, the cell's riser) so that the fingers find room
     under its edges; the riser rest is dropped in physics too;
  3. placement, one unit after another (`place_order`: the largest first), a placed unit never moved: each unit's centre
     of mass within the reach annulus (`centre_inset_m` inside it) of the Panda that carries it (the Panda on its arm's
     side; a unit without a side: the left one, then the right one), its footprint on the bench, at most
     `footprint_reach_beyond_m` beyond the annulus, off the Pandas' bases, the box over the robot in the fixture and the
     datum boards' boxes, footprints `clearance_m` apart; the first place that fits, of the points in the order of
     `place_points` (nearest to `reach_preferred_m` first) and of the turns in the order of `place_turns`;
  4. the whole bench settled once in the cell (every unit and riser at its planned rest): every unit must stay put.
The plan carries the keep-out boxes the per-run jitter (`layout.jitter_layout`) uses. `check_kit_limits` lists what a
kit must satisfy for a plan to exist; a refusal names the unit and the measured value. Rule B8 (`check_reach`) measures
every mate at its face (`mate_face`): a flange's mate frame on its carrier (the output disc's face), a seat's face where
its moved unit bears on its carrier's unit at the design pose (`seatface.seat_face`, its lattice and band `SEAT_FACE`).

A plan registered for a kit's digest (`registered_dir/<kit sha256>.json`) is used as it is.
"""
import hashlib
import json
import math
import os

import numpy as np

from .layout import GRID_M

__all__ = ["PLAN_FORMAT", "LIMITS", "SEAT_FACE", "DISTANCE_DIGITS", "AREA_DIGITS", "DROPS", "place_order", "place_points",
           "place_turns", "plan_for_kit", "kit_digest", "unit_mass_props", "check_kit_limits", "check_reach",
           "mate_face", "stable_rests", "robot_footprint_box", "rests_max", "construct_draws_for", "refusal", "settle_refusal", "space_refusal", "settle_in_cell_refusals"]

PLAN_FORMAT = "ms-bench-plan/1"
PROBE_ARENA_BYTES = 128 << 20

LIMITS = {
    "unit_mass_max_kg": 2.5,            # the Panda carries 3 kg; the cell keeps a margin
    "grip_open_m": 0.080,               # the gripper's opening
    "grip_width_max_m": 0.075,          # a graspable slab is at most this wide (5 mm to close in)
    "grip_width_min_m": 0.004,
    "grip_slab_m": 0.008,               # the height two faces must share for the pads (17 mm tall) to hold them
    "slab_side_deg": 15.0,              # a face counts for the pads within this of upright,
    "slab_opposite_deg": 15.0,          # two faces as opposite within this of facing away from each other,
    "slab_face_deg": 5.0,               # and facets of the hull as one face within this
    "slab_face_m": 0.001,               # and with planes this close
    "riser_below_m": 0.025,             # a rest lower than this lies on a riser
    "riser_span_min_m": 0.030,          # a unit shorter than this along its long axis cannot lie on the two blocks
    "riser_inset_m": 0.012,             # the blocks' spacing is the unit's longest side less this
    "riser_block_xy_m": [0.010, 0.040], # a block along and across the riser's axis (the cell's riser, `cell.CELL_CONFIG`)
    "reach_annulus_m": [0.30, 0.62],    # distance of a rest's centre from its Panda's base axis
    "centre_inset_m": 0.03,             # a unit's centre of mass is placed this far inside the annulus at both edges
    "reach_preferred_m": 0.46,
    "footprint_reach_beyond_m": 0.05,   # no corner of a footprint lies farther than this beyond the annulus' outer edge
    "clearance_m": 0.030,               # between footprints in the plan (room for the per-run jitter)
    "fixture_margin_m": 0.040,          # around the robot's footprint in the fixture
    "panda_keepout_half_m": 0.13,
    # the datum boards' two boxes, both from the +x edge of the robot's box: the bench board's (to `boards_x_min_m`, or
    # `boards_beyond_m` beyond that edge when that is farther, `boards_half_y_m` either side of y = 0) and the fixture
    # board's (`fixture_board_beyond_m` beyond that edge, y from .. to), which holds the whole plate in every fixture's draw
    "boards_x_min_m": 0.53,
    "boards_beyond_m": 0.09,
    "boards_half_y_m": 0.10,
    "fixture_board_beyond_m": 0.075,
    "fixture_board_y_m": [0.115, 0.197],
    "bench_margin_m": 0.02,
    "grid_m": 0.02,                     # the candidate positions' grid (the occupancy is checked on the layout's 2 mm grid)
    "raster_m": GRID_M,                 # the layout's grid of the occupancy
    "yaw_steps": 12,
    "drop_gap_m": 0.0008,               # a unit is let go this far above the bench or its riser,
    "riser_gap_m": 0.0003,              # its riser this far above the bench
    "settle_s": 1.0,
    "settle_mm": 5.0,
    "settle_deg": 3.0,
    "settle_riser_mm": 30.0,            # a unit in a cradle sinks between the blocks
    "settle_riser_deg": 8.0,
    "stay_mm": 1.0,                     # after `settle_s` a unit stays: in half that time again it moves less than this
    "stay_deg": 0.5,
    "stay_speed_m_s": 0.02,             # and ends slower than this
    "min_probability": 0.01,
    # a mate's face at its design pose from the shoulder of the Panda that builds its side: measured in the cell, a
    # Panda's tcp pointing down reaches over the fixture 0.59 m from its shoulder and misses by 19-55 mm at 0.66 m
    "reach_shoulder_max_m": 0.62,
    "panda_shoulder_z_m": 0.333,
    "max_candidates": 6,                # the stable rests of a unit tried, at most (the likeliest first)
    "cradle_turns": 6,                  # the turns of a unit standing on edge in a cradle, when no rest has a pair
    "cell_settle_s": 1.5,
    "cell_settle_mm": 6.0,
    "cell_settle_deg": 4.0,
}
# rule B8's face of a seat (`seatface.seat_face`): the lattice's spacing on the moved unit's hull triangles and the band
# above the closest distance to the carrier's unit within which the sample points make the face
SEAT_FACE = {"lattice_m": 0.006, "band_m": 0.003}
# the placement's two orders compare rounded figures, so that no order hangs on the last bits of a host's arithmetic: a
# point's distance (m) to these digits, a unit's area (m2) to these
DISTANCE_DIGITS = 9
AREA_DIGITS = 6
# why a place is dropped, in the order in which the conditions are tried (a refusal's counts)
DROPS = ("bench_edge", "beyond_reach", "panda_bases", "robot_box", "datum_boards", "units_placed")


def _pose_T(pq):
    """the 4 x 4 pose of a plan's [pos, quat (w x y z)]"""
    from .reach import _quat_mat
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = _quat_mat(pq[1]), np.asarray(pq[0], float)
    return T


def kit_digest(kit_dir):
    """sha256 over the kit's files (sorted relative path, size, sha256 per file)"""
    h = hashlib.sha256()
    for root, dirs, files in os.walk(kit_dir):
        dirs.sort()
        for f in sorted(files):
            p = os.path.join(root, f)
            rel = os.path.relpath(p, kit_dir)
            b = open(p, "rb").read()
            h.update(("%s\0%d\0%s\n" % (rel, len(b), hashlib.sha256(b).hexdigest())).encode())
    return h.hexdigest()


def _inv(T):
    Ti = np.eye(4)
    Ti[:3, :3] = T[:3, :3].T
    Ti[:3, 3] = -T[:3, :3].T @ T[:3, 3]
    return Ti


def _rotz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def unit_mass_props(kit):
    """{unit: (mass kg, centre of mass in the unit root's frame)} from the bodies' masses and centres"""
    out = {}
    root_T = {u: np.asarray(kit["bodies"][kit["units"][u].get("root", u)]["T_design_arm"], float) for u in kit["loose"]}
    acc = {u: [0.0, np.zeros(3)] for u in kit["loose"]}
    for bn, bb in kit["bodies"].items():
        u = bb["unit"]
        if u not in acc:
            continue
        mk = float(bb.get("mass_kg", 0.0))
        if mk <= 0:
            continue
        T = _inv(root_T[u]) @ np.asarray(bb["T_design_arm"], float)
        c = T[:3, :3] @ np.asarray(bb.get("com_m", [0, 0, 0]), float) + T[:3, 3]
        acc[u][0] += mk
        acc[u][1] += mk * c
    for u, (mk, mc) in acc.items():
        out[u] = (mk, mc / mk if mk > 0 else np.zeros(3))
    return out


def _slab_widths(V):
    """(width m, direction angle) of the narrowest graspable pair of faces of the point set V (n x 3, rest frame): two
    opposite faces of its convex hull, each within `slab_side_deg` of vertical and `slab_opposite_deg` of each other, that
    overlap in height over at least `grip_slab_m` (a face = the hull's facets within `slab_face_deg` of one plane,
    `slab_face_m` apart); (inf, 0) when there is none"""
    from scipy.spatial import ConvexHull
    try:
        h = ConvexHull(V)
    except Exception:  # noqa: BLE001 - a flat point set: no pair of faces
        return (float("inf"), 0.0)
    eq = h.equations
    side = np.nonzero(np.abs(eq[:, 2]) < math.sin(math.radians(LIMITS["slab_side_deg"])))[0]
    if len(side) < 2:
        return (float("inf"), 0.0)
    N, D = eq[side, :3], eq[side, 3]
    zs = V[h.simplices[side]][:, :, 2]
    zlo, zhi = zs.min(1), zs.max(1)
    # each facet's face: the facets on (nearly) the same plane; its height range
    same = (N @ N.T > math.cos(math.radians(LIMITS["slab_face_deg"]))) & (np.abs(D[:, None] - D[None, :]) < LIMITS["slab_face_m"])
    flo = np.where(same, zlo[None, :], np.inf).min(1)
    fhi = np.where(same, zhi[None, :], -np.inf).max(1)
    opp = N @ N.T < -math.cos(math.radians(LIMITS["slab_opposite_deg"]))
    ov = np.minimum(fhi[:, None], fhi[None, :]) - np.maximum(flo[:, None], flo[None, :])
    ok = np.any(opp & (ov >= LIMITS["grip_slab_m"]), axis=1)
    if not np.any(ok):
        return (float("inf"), 0.0)
    best = (float("inf"), 0.0)
    for i in np.nonzero(ok)[0]:
        nh = np.array([N[i, 0], N[i, 1], 0.0])
        nh /= np.linalg.norm(nh)
        w = float(np.ptp(V @ nh))
        if w < best[0]:
            best = (w, math.atan2(float(nh[1]), float(nh[0])))
    return best


def _rest_entry(V, R, p, cradle=False):
    W = V @ R.T
    z0 = -float(W[:, 2].min())
    Wz = W.copy()
    Wz[:, 2] += z0
    h = float(Wz[:, 2].max())
    w, a = _slab_widths(Wz)
    return {"R": R, "z": z0, "p": float(p), "height": h, "slab_width": w, "slab_dir": a, "cradle": bool(cradle)}


def stable_rests(V, com, cradle=True):
    """[rest] of the hull of V (unit frame): the stable poses on a plane (likeliest first); with `cradle`, when none of
    them leaves a graspable slab, also the unit standing on edge in a cradle (its thinnest principal axis level, turned
    in 30 deg steps about it): each {"R", "z" (root above the lowest point), "p", "height", "slab_width", "cradle"}"""
    import trimesh
    hull = trimesh.Trimesh(V).convex_hull
    Ts, probs = trimesh.poses.compute_stable_poses(hull, center_mass=com, n_samples=1)
    out = []
    for T, p in zip(Ts, probs):
        # a probability that is not a finite number never passes (the comparison alone would let NaN through)
        if not (math.isfinite(float(p)) and float(p) >= LIMITS["min_probability"]) or not np.all(np.isfinite(T)):
            continue
        out.append(_rest_entry(V, T[:3, :3], p))
        if len(out) >= LIMITS["max_candidates"]:
            break
    if cradle and not any(r["slab_width"] <= LIMITS["grip_width_max_m"] for r in out):
        C = V - V.mean(0)
        ev, evec = np.linalg.eigh(np.cov(C.T))
        e_min = evec[:, 0]
        e_max = evec[:, 2]
        # a frame whose x is the thinnest axis, y the longest: the unit stands with its thin axis level
        B = np.column_stack([e_min, e_max, np.cross(e_min, e_max)])
        nt = int(LIMITS["cradle_turns"])
        for k in range(nt):
            a = math.pi * k / nt
            Rx = np.array([[1.0, 0.0, 0.0], [0.0, math.cos(a), -math.sin(a)], [0.0, math.sin(a), math.cos(a)]])
            out.append(_rest_entry(V, Rx @ B.T, 0.0, cradle=True))
    return out


def rests_max():
    """the rests of a unit the planner tries, at most: the stable rests and the cradle's turns"""
    return int(LIMITS["max_candidates"]) + int(LIMITS["cradle_turns"])


def robot_footprint_box(kit, fixture):
    """(x0, x1, y0, y1): the bench box over which the robot stands in the fixture at its design pose (every body's
    collision pieces), grown by the fixture margin"""
    import trimesh
    from .cell import design_world
    D = design_world(kit, fixture)
    lo, hi = np.array([1e9, 1e9]), np.array([-1e9, -1e9])
    for bn, bb in kit["bodies"].items():
        for f in bb.get("collision", []):
            v = np.asarray(trimesh.load(os.path.join(kit["dir"], f), force="mesh").vertices, float)
            W = v @ D[bn][:3, :3].T + D[bn][:3, 3]
            lo = np.minimum(lo, W[:, :2].min(0))
            hi = np.maximum(hi, W[:, :2].max(0))
    g = LIMITS["fixture_margin_m"]
    return (float(lo[0] - g), float(hi[0] + g), float(lo[1] - g), float(hi[1] + g))


def mate_face(kit, mm, D, hulls=None):
    """rule B8's face of a mate at the design pose `D` (`cell.design_world`): a flange's mate frame on its carrier (the
    output disc's face); a seat's face where its moved unit bears on its carrier's unit (`seatface.seat_face`)"""
    if mm["kind"] == "seat":
        from .seatface import seat_face
        return seat_face(kit, mm, D, hulls=hulls)[0]
    return (D[mm["carrier"]] @ np.asarray(mm["frame_in_carrier"], float))[:3, 3]


def check_reach(kit, mass=None):
    """[finding] per mate whose face at its design pose (the base unit in the fixture at its nominal pose) is farther
    than `reach_shoulder_max_m` from the shoulder (base axis, `panda_shoulder_z_m` up) of the Panda that builds its side;
    a flange's face is its mate frame on the carrier (the output disc's face), a seat's face the place where its moved
    unit bears on its carrier's unit (`mate_face`, `seatface.seat_face`)"""
    from .cell import design_world
    from .episode import PANDAS
    from .kitdata import CELL_STANDARD
    D = design_world(kit, {"xy": [0.0, 0.0], "yaw_deg": float(CELL_STANDARD["fixture"]["yaw_deg"])})
    out = []
    hulls = {}
    for mm in kit["mates"]:
        side = mm.get("side") or _side_of(kit, mm["unit"])
        ps = [p for p in PANDAS if p.get("arm") == side] or list(PANDAS)
        c = mate_face(kit, mm, D, hulls)
        dist = min(float(np.linalg.norm(c - np.array([p["pos"][0], p["pos"][1], LIMITS["panda_shoulder_z_m"]]))) for p in ps)
        if dist > LIMITS["reach_shoulder_max_m"]:
            out.append(refusal(mm["unit"], "mate_reach", "reach", "%.3f m from its Panda's shoulder to the mate's face (at most %.2f m)"
                               % (dist, LIMITS["reach_shoulder_max_m"]), {"distance_m": round(dist, 4)},
                               {"reach_shoulder_max_m": LIMITS["reach_shoulder_max_m"]}, mate=mm["id"]))
    return out


def check_kit_limits(kit, outlines=None, mass=None, level="record"):
    """[finding] of the rules a kit must meet for a bench plan: per loose unit its mass, a stable rest, a graspable pair
    of faces (the hull's width, rule B4: at the record level only; at the construct level a passing seat decides), its
    design position within its Panda's reach (rule B8 at each mate's face, `check_reach`)"""
    from .layout import unit_outlines
    outlines = outlines if outlines is not None else unit_outlines(kit)
    mass = mass if mass is not None else unit_mass_props(kit)
    out = []
    for u in kit["loose"]:
        mk, com = mass[u]
        if mk > LIMITS["unit_mass_max_kg"]:
            out.append(refusal(u, "unit_mass", "mass", "%.3f kg (at most %.1f kg)" % (mk, LIMITS["unit_mass_max_kg"]), {"mass_kg": round(mk, 4)},
                               {"unit_mass_max_kg": LIMITS["unit_mass_max_kg"]}))
        if u not in outlines:
            out.append(refusal(u, "collision_pieces", "collision pieces", "0 pieces (at least 1)", {"pieces": 0}, {"pieces_min": 1}))
            continue
        V = np.vstack(outlines[u])
        rests = stable_rests(V, com)
        if not rests:
            out.append(refusal(u, "stable_rest", "stable rest", "0 stable rests of its hull with a likelihood of at least %g" % LIMITS["min_probability"],
                               {"stable_rests": 0}, {"min_probability": LIMITS["min_probability"]}))
            continue
        if level == "record" and min(r["slab_width"] for r in rests) > LIMITS["grip_width_max_m"]:
            w = min(r["slab_width"] for r in rests)
            out.append(refusal(u, "graspable_slab", "graspable pair", ("%.1f mm between the closest pair of opposite faces (at most %.0f mm)"
                                                                       % (w * 1e3, LIMITS["grip_width_max_m"] * 1e3)) if w < 1e9 else
                               "0 pairs of opposite faces (at most %.0f mm apart)" % (LIMITS["grip_width_max_m"] * 1e3),
                               {"width_mm": round(w * 1e3, 1) if w < 1e9 else None}, {"grip_width_max_m": LIMITS["grip_width_max_m"]}))
    out += check_reach(kit, mass)
    return out


def _side_of(kit, u):
    root = kit["units"][u].get("root", u)
    s = kit["bodies"][root].get("side")
    if s:
        return s
    for mm in kit["mates"]:
        if mm.get("unit") == u and mm.get("side"):
            return mm["side"]
    return None


def refusal(unit, rule, condition, text, numbers, limit, mate=None):
    """a refusal of the cell's rules: {"unit", "rule", "value" (one line of at most `reach.FINDING_TEXT_MAX` characters:
    the unit (or the mate), the failed condition, that condition's numbers first), "numbers" (the same as a table),
    "limit" (the condition's own limits)[, "mate"]}; no rest and no place of a bench plan is in it"""
    from .reach import refusal_line
    out = {"unit": unit, "rule": rule, "value": refusal_line(mate or unit, condition, text), "numbers": dict(numbers), "limit": dict(limit)}
    if mate:
        out["mate"] = mate
    return out


def _append(value, extra):
    """a refusal's line with a short clause added when it fits in `reach.FINDING_TEXT_MAX` characters"""
    from .reach import FINDING_TEXT_MAX
    return value + extra if len(value) + len(extra) <= FINDING_TEXT_MAX else value


def settle_refusal(u, tried):
    """the refusal of a unit none of whose rests (that pass the grasp rule) stays put when dropped on the bench: the
    figures of the candidate that came closest over all five tests of a drop (the settling's two, the stay's three; its
    largest ratio of figure to limit), never the rests themselves; one that settled and then did not stay is told by the
    figures of the stay"""
    best = None
    stay = (("then_mm", "stay_mm"), ("then_deg", "stay_deg"), ("speed", "stay_speed_m_s"))
    for t in tried or []:
        if "drop_mm" not in t:
            continue
        lim = (LIMITS["settle_riser_mm"], LIMITS["settle_riser_deg"]) if t.get("riser") else (LIMITS["settle_mm"], LIMITS["settle_deg"])
        settled = max(float(t["drop_mm"]) / lim[0], float(t["drop_deg"]) / lim[1])
        k = max([settled] + [float(t.get(n, 0.0)) / LIMITS[m] for n, m in stay])
        if best is None or k < best[0]:
            best = (k, t, settled < 1.0 <= k)
    if best is None:
        return refusal(u, "stable_rest_in_physics", "stable rest", "0 rests with a graspable pair of faces settle on the bench",
                       {"rests_settled": 0}, {"settle_mm": LIMITS["settle_mm"], "settle_deg": LIMITS["settle_deg"]})
    _k, t, moved_on = best
    lim = {"settle_mm": LIMITS["settle_mm"], "settle_deg": LIMITS["settle_deg"], "settle_on_blocks_mm": LIMITS["settle_riser_mm"],
           "settle_on_blocks_deg": LIMITS["settle_riser_deg"]}
    if moved_on:
        numbers = {n: t[n] for n in ("drop_mm", "drop_deg", "then_mm", "then_deg", "speed")}
        numbers["then_s"] = LIMITS["settle_s"] / 2
        lim.update((m, LIMITS[m]) for _n, m in stay)
        return refusal(u, "stable_rest_in_physics", "stable rest", "settled (%.1f mm / %.1f deg), then moved %.1f mm / %.2f deg more in %g s, "
                       "%.3f m/s at the end (each below %g mm / %g deg / %g m/s)" % (
                           float(t["drop_mm"]), float(t["drop_deg"]), float(t["then_mm"]), float(t["then_deg"]), numbers["then_s"],
                           float(t["speed"]), lim["stay_mm"], lim["stay_deg"], lim["stay_speed_m_s"]), numbers, lim)
    return refusal(u, "stable_rest_in_physics", "stable rest", "%.1f mm / %.1f deg moved when dropped on the bench, at best (at most %g mm / %g deg; "
                   "%g mm / %g deg on the blocks under a low unit)" % (float(t["drop_mm"]), float(t["drop_deg"]), lim["settle_mm"], lim["settle_deg"],
                                                                     lim["settle_on_blocks_mm"], lim["settle_on_blocks_deg"]),
                   {"drop_mm": t["drop_mm"], "drop_deg": t["drop_deg"]}, lim)


def space_refusal(u, placed=(), dropped=None, points=None, pandas=1):
    """the refusal of a unit for which no place on the bench fits: the band that was searched, the units placed before it
    (`placed`, in the order in which they were placed: their names with their rank, never a place) and, when the search
    was counted, how many places were looked at (`points` x the turns) and how many of them each condition dropped
    (`dropped`: {name of `DROPS`: count}, a place under the first condition that it fails); `pandas` the Pandas whose
    annulus was searched (2 for a unit of no side)"""
    lo, hi = LIMITS["reach_annulus_m"]
    ins, turns, k = LIMITS["centre_inset_m"], int(LIMITS["yaw_steps"]), len(placed)
    numbers = {"places": 0, "placed": {v: i + 1 for i, v in enumerate(placed)}}
    head = "0 free places"
    if dropped is not None:
        numbers.update(points=int(points), turns=turns, searched=int(points) * turns, dropped={n: int(dropped.get(n, 0)) for n in DROPS})
        head += " of %d searched" % numbers["searched"]
    text = "%s: its centre of mass %.0f to %.0f mm from its %s, %d turns a point; %d unit%s placed before it" % (
        head, (lo + ins) * 1e3, (hi - ins) * 1e3, "Panda's base axis" if pandas == 1 else "Pandas' base axes", turns, k, "" if k == 1 else "s")
    return refusal(u, "bench_space", "bench space", text, numbers,
                   {n: LIMITS[n] for n in ("reach_annulus_m", "centre_inset_m", "footprint_reach_beyond_m", "bench_margin_m", "clearance_m")})


def settle_in_cell_refusals(moved, bad):
    """the refusals of the units that moved when the whole bench settled in the cell"""
    return [refusal(u, "bench_settle", "bench settle", "%.1f mm / %.1f deg moved when the whole bench settled (at most %g mm / %g deg)"
                    % (moved[u][0], moved[u][1], LIMITS["cell_settle_mm"], LIMITS["cell_settle_deg"]),
                    {"moved_mm": moved[u][0], "moved_deg": moved[u][1]}, {"cell_settle_mm": LIMITS["cell_settle_mm"], "cell_settle_deg": LIMITS["cell_settle_deg"]})
            for u in bad]


def _riser_span(V):
    """the blocks' spacing under a unit: its longest extent less `riser_inset_m` (each block 10 mm wide, 1 mm in from an
    end)"""
    import trimesh
    ext = trimesh.Trimesh(V).convex_hull.extents
    return round(float(np.max(ext)) - LIMITS["riser_inset_m"], 4)


def place_order(kit, outlines):
    """the loose units in the order in which they are placed: the largest first by the area of the box of their collision
    pieces along the unit frame's x and y (the robot frame's at the design pose), areas rounded to `AREA_DIGITS`; equal
    areas in the kit's own order of its loose units"""
    area = {u: float(np.ptp(np.vstack(outlines[u])[:, 0]) * np.ptp(np.vstack(outlines[u])[:, 1])) for u in kit["loose"]}
    return sorted(kit["loose"], key=lambda x: -round(area[x], AREA_DIGITS))


def place_points(base_xy):
    """[xy] the points for a unit's centre of mass around a Panda's base axis `base_xy`, in the order in which they are
    tried: the points of a grid of `grid_m` from the bench's -x, -y corner that lie `centre_inset_m` inside the reach
    annulus, by how far their distance from the axis is from `reach_preferred_m` (rounded to `DISTANCE_DIGITS`); equal
    ones in the grid's own order (the smaller x first, then the smaller y)"""
    from .episode import BENCH_XY
    gx, gy = BENCH_XY
    x0, y0 = -gx / 2, -gy / 2
    nx, ny = int(round(gx / GRID_M)) + 1, int(round(gy / GRID_M)) + 1        # (the bench's far edges are of the grid too)
    lo_r, hi_r = LIMITS["reach_annulus_m"]
    pb = np.asarray(base_xy, float)
    pts = []
    step = max(1, int(round(LIMITS["grid_m"] / GRID_M)))
    for i in range(0, nx, step):
        for j in range(0, ny, step):
            xy = np.array([x0 + i * GRID_M, y0 + j * GRID_M])
            r = float(np.linalg.norm(xy - pb))
            if lo_r + LIMITS["centre_inset_m"] <= r <= hi_r - LIMITS["centre_inset_m"]:
                pts.append((round(abs(r - LIMITS["reach_preferred_m"]), DISTANCE_DIGITS), xy))
    pts.sort(key=lambda t: t[0])             # a stable sort: equal distances keep the grid's order
    return [xy for _d, xy in pts]


def place_turns():
    """the turns (rad) of a unit about the vertical tried at each point, in their order: from the heading in which its
    rest was dropped, evenly round the circle"""
    return [2 * math.pi * k / LIMITS["yaw_steps"] for k in range(LIMITS["yaw_steps"])]


def _registered(kit_dir, registered_dir):
    if not registered_dir:
        return None, None
    dg = kit_digest(kit_dir)
    p = os.path.join(registered_dir, dg + ".json")
    if os.path.isfile(p):
        return json.load(open(p)), dg
    return None, dg


def plan_for_kit(kit_dir, panda_dir, key, registered_dir=None, log=None, level="record", rr=None, world=None, skip=None, on_unit=None):
    """(plan, report): see the module doc. `key` = the caller's key bytes (16-64), read by the construct level's drawn
    layouts (`construct_draws_for`) and by nothing else (at the record level the plan is the same for every key);
    `level` the check of the rests (`reach.LEVELS`: "record" rule B10 as built, "construct" the firm grasp and every drawn layout). At the construct
    level (the assembly part's entry point, `assembly_part.review`): `rr` a `reach.RestReach` of the kit to use (its
    place sides already judged), `world` the jig's world of the place side, `skip` the units not judged (they are not
    laid out and no plan is returned), `on_unit(row)` called with each unit's row when it is refused."""
    from .reach import LEVELS
    if level not in LEVELS:
        raise ValueError("the level is one of %s" % ", ".join(LEVELS))
    import mujoco
    from .cell import KitCell, load_kit
    from .coupling import quat_wxyz, rotation_angle
    from .episode import BENCH_XY, PANDAS, PARK_Q
    from .kitdata import CELL_STANDARD
    from .layout import _fill, unit_outlines
    log = log or (lambda s: None)
    from .reach import REACH_LIMITS, report as make_report
    reg, dg = _registered(kit_dir, registered_dir)
    if reg is not None:
        # a registered plan: nothing of that reaches the printable object
        return reg, make_report({"level": level, "refused": []}, {"registered": True}, registered=True, kit_sha256=dg, level=level)
    dg = dg or kit_digest(kit_dir)
    kit = load_kit(kit_dir)
    outlines = unit_outlines(kit)
    mass = unit_mass_props(kit)
    findings = check_kit_limits(kit, outlines, mass, level=level)
    if findings:
        return None, make_report({"level": level, "refused": findings}, {}, kit_sha256=dg, level=level)
    fixture = {"xy": [0.0, 0.0], "yaw_deg": float(CELL_STANDARD["fixture"]["yaw_deg"])}
    keep_robot = robot_footprint_box(kit, fixture)
    hk = LIMITS["panda_keepout_half_m"]
    keep_pandas = [(p["pos"][0] - hk, p["pos"][0] + hk, p["pos"][1] - hk, p["pos"][1] + hk) for p in PANDAS]
    # the datum boards behind the fixture (the cameras' references): no unit rests on the bench board's printed squares
    # nor on any part of the fixture board, wherever the fixture is drawn
    bh = LIMITS["boards_half_y_m"]
    keep_boards = [(keep_robot[1], max(LIMITS["boards_x_min_m"], keep_robot[1] + LIMITS["boards_beyond_m"]), -bh, bh),
                   (keep_robot[1], keep_robot[1] + LIMITS["fixture_board_beyond_m"]) + tuple(LIMITS["fixture_board_y_m"])]
    keepouts = [keep_robot] + keep_pandas + keep_boards
    riser_h = REACH_LIMITS["riser_m"]
    # 1) candidates per unit (geometry), the riser span per unit
    cands, spans = rest_candidates(kit, outlines, mass)
    need_riser = [u for u in kit["loose"] if any(c["riser"] for c in cands[u])]
    # 2) the probe: every unit and its riser parked off the bench
    far = {u: ([3.0 + 0.4 * i, 3.0, 0.3], [1.0, 0.0, 0.0, 0.0]) for i, u in enumerate(kit["loose"])}
    far_r = {"riser_" + u: ([3.0 + 0.4 * i, 3.6, 0.3], [1.0, 0.0, 0.0, 0.0], max(spans[u], LIMITS["riser_span_min_m"])) for i, u in enumerate(need_riser)}
    cfg = {"pandas": PANDAS, "bench": {"size_xy": list(BENCH_XY)}}
    # the probe drops one unit at a time (its riser, the bench, the parked Pandas): a smaller arena than the cell's
    # holds its contacts (the arena is storage: the physics is the same)
    probe = KitCell(kit_dir, panda_dir, {"fixture": fixture, "parts": far, "risers": far_r}, settle_s=0.0,
                    config=dict(cfg, arena_memory_bytes=PROBE_ARENA_BYTES), panda_q=PARK_Q, log=lambda s: None)
    m = probe.m
    spot = {"left": np.array([0.55, -0.45]), "right": np.array([0.55, 0.45]), None: np.array([0.55, 0.0])}

    def drop(u, c, yaw=0.0):
        """settle the unit alone in rest c (and its riser); returns (ok, settled unit pose, settled riser pose)"""
        d = mujoco.MjData(m)
        d.qpos[:] = probe.d.qpos
        d.ctrl[:] = probe.d.ctrl                      # the Pandas hold their parked posture
        R = _rotz(yaw) @ c["R"]
        com = R @ mass[u][1]
        xy = spot[_side_of(kit, u)] - com[:2]
        a = m.jnt_qposadr[m.joint("free_" + u).id]
        z = c["z"] + (riser_h if c["riser"] else 0.0) + LIMITS["drop_gap_m"]
        d.qpos[a:a + 3] = [xy[0], xy[1], z]
        d.qpos[a + 3:a + 7] = quat_wxyz(R)
        rb = None
        if c["riser"]:
            V = np.vstack(outlines[u]) @ R.T
            ev, evec = np.linalg.eigh(np.cov((V[:, :2] - V[:, :2].mean(0)).T))
            ax = evec[:, int(np.argmax(ev))]
            s_ = V[:, :2] @ ax
            mid = 0.5 * (s_.min() + s_.max())
            cxy = com[:2] + ax * (mid - float(com[:2] @ ax))
            ar = m.jnt_qposadr[m.joint("free_riser_" + u).id]
            d.qpos[ar:ar + 3] = [xy[0] + cxy[0], xy[1] + cxy[1], riser_h / 2 + LIMITS["riser_gap_m"]]
            d.qpos[ar + 3:ar + 7] = quat_wxyz(_rotz(math.atan2(float(ax[1]), float(ax[0]))))
            rb = m.body("riser_" + u).id
        d.qvel[:] = 0.0
        mujoco.mj_forward(m, d)
        b = m.body(u).id
        p0, R0 = d.xpos[b].copy(), d.xmat[b].reshape(3, 3).copy()
        n = int(LIMITS["settle_s"] / m.opt.timestep)
        for _ in range(n):
            mujoco.mj_step(m, d)
        p1, R1 = d.xpos[b].copy(), d.xmat[b].reshape(3, 3).copy()
        for _ in range(n // 2):
            mujoco.mj_step(m, d)
        drop_mm = float(np.linalg.norm(p1 - p0)) * 1e3
        drop_deg = math.degrees(rotation_angle(R0.T @ R1))
        dp = float(np.linalg.norm(d.xpos[b] - p1)) * 1e3
        da = math.degrees(rotation_angle(R1.T @ d.xmat[b].reshape(3, 3)))
        va = m.jnt_dofadr[m.joint("free_" + u).id]
        v = float(np.linalg.norm(d.qvel[va:va + 3]))
        # it settles (moves at most the drop limits from where it was put) and then stays (the second half: its
        # position and orientation; a convex piece on the bench touches it in one point and may rock in place, so the
        # angular velocity is not a criterion, the change of orientation is)
        lim = (LIMITS["settle_riser_mm"], LIMITS["settle_riser_deg"]) if c["riser"] else (LIMITS["settle_mm"], LIMITS["settle_deg"])
        ok = drop_mm < lim[0] and drop_deg < lim[1] and dp < LIMITS["stay_mm"] and da < LIMITS["stay_deg"] and v < LIMITS["stay_speed_m_s"]
        Tu = np.eye(4)
        Tu[:3, :3], Tu[:3, 3] = d.xmat[b].reshape(3, 3), d.xpos[b]
        Tr = None
        if rb is not None:
            Tr = np.eye(4)
            Tr[:3, :3], Tr[:3, 3] = d.xmat[rb].reshape(3, 3), d.xpos[rb]
        return ok, Tu, Tr, {"drop_mm": round(drop_mm, 2), "drop_deg": round(drop_deg, 2), "then_mm": round(dp, 3), "then_deg": round(da, 3),
                            "speed": round(v, 4), "cradle": bool(c["cradle"])}

    from .reach import RestReach, finding as reach_finding, turn_summary
    if level == "construct":
        rr = rr or RestReach(kit, panda_dir, outlines=outlines, mass=mass)
        if world is not None:
            rr.set_world(world)
        return _plan_construct(kit, kit_dir, panda_dir, key, dg, outlines, mass, cands, far_r, keepouts, rr, probe, drop, cfg, fixture,
                               log, skip=skip, on_unit=on_unit)
    rr = RestReach(kit, panda_dir, outlines=outlines, mass=mass)
    chosen, info, turns = {}, {}, {}
    for u in kit["loose"]:
        order = sorted(cands[u], key=lambda c: (c["slab_width"] > LIMITS["grip_width_max_m"], -c["p"]))
        tried, unreached = [], []
        for c in order:
            # rule B10 first (kinematics, cheap): a rest from which no grasp's hand pose at the place is reached is
            # passed over; then the drop in physics
            rc = rr.check_rest(u, c["R"], riser=bool(c["riser"]))
            if not rc["ok"]:
                unreached.append(rc)
                tried.append({"p": round(c["p"], 3), "riser": bool(c["riser"]), "cradle": bool(c["cradle"]), "ok": False, "reach": rc["best"],
                              "grasps_from_above": rc["grasps"], "stage": rc.get("stage"), "counts": rc.get("counts")})
                continue
            ok, Tu, Tr, st = drop(u, c)
            tried.append(dict(st, p=round(c["p"], 3), riser=bool(c["riser"]), ok=bool(ok), reach=rc["best"]))
            if ok:
                chosen[u] = (c, Tu, Tr)
                turns[u] = rc.get("turn")
                break
        info[u] = {"tried": tried}
        if u not in chosen:
            if unreached:
                # no rest gives a grasp whose hand pose at the place is reached (or the rests that give one do not
                # stay put): the candidate that came closest is named
                best = min(unreached, key=lambda r: r.get("rank") or (2,))
                f = reach_finding(u, best)
                if len(unreached) < len(order):
                    f["value"] = _append(f["value"], "; its rests that pass do not stay put on the bench")
                return None, make_report({"level": "record", "refused": [f]}, {"units": info}, kit_sha256=dg, level="record")
            return None, make_report({"level": "record", "refused": [settle_refusal(u, tried)]}, {"units": info}, kit_sha256=dg, level="record")
        # (a rest chosen here passed rule B10: its grasp is a pair of faces the pads hold, within the gripper's range,
        # whatever the hull's coarser slab measure says; rule B4 is the kit limit that such a rest can exist)
        log("[benchplan] %s: rest p %.2f riser %s" % (u, chosen[u][0]["p"], chosen[u][0]["riser"]))
    # the rests are chosen: the probe's model and the reach check's models are let go before the whole bench is built
    # (the planner's peak address space is the sum of the models alive at once)
    import gc
    del rr, probe, m
    gc.collect()
    # 3) placement on the bench
    gx, gy = BENCH_XY
    x0, y0 = -gx / 2, -gy / 2
    nx, ny = int(gx / GRID_M) + 1, int(gy / GRID_M) + 1
    from scipy.ndimage import binary_dilation

    def squares(boxes):
        """the raster's squares that the boxes take"""
        s = np.zeros((nx, ny), bool)
        for (a0, a1, b0, b1) in boxes:
            s[max(0, int((a0 - x0) / GRID_M)):max(0, int((a1 - x0) / GRID_M)), max(0, int((b0 - y0) / GRID_M)):max(0, int((b1 - y0) / GRID_M))] = True
        return s
    occ = squares(keepouts)
    cl_px = max(1, int(round(LIMITS["clearance_m"] / GRID_M)))
    st = np.ones((2 * cl_px + 1, 2 * cl_px + 1), bool)
    bm = LIMITS["bench_margin_m"]
    pc_of = {p.get("arm"): p for p in PANDAS}

    def foot(u, T, Tr):
        polys = [(v @ T[:3, :3].T + T[:3, 3])[:, :2] for v in outlines[u]]
        if Tr is not None:
            span = far_r["riser_" + u][2]
            hx, hy = LIMITS["riser_block_xy_m"][0] / 2, LIMITS["riser_block_xy_m"][1] / 2
            for sx in (-0.5, 0.5):
                cc = np.array([[sx * span - hx, -hy, 0], [sx * span + hx, -hy, 0], [sx * span + hx, hy, 0], [sx * span - hx, hy, 0]])
                polys.append((cc @ Tr[:3, :3].T + Tr[:3, 3])[:, :2])
        return polys

    rest, risers, carrier = {}, {}, {}
    hi_r = LIMITS["reach_annulus_m"][1]

    def search(u, pandas, dropped=None):
        """the unit's place among the units placed so far: ((T, riser's T, its squares, turn), the Panda's name), the first
        point and turn whose footprint fits, or None. With `dropped` (a table of counts, given only in the second pass of
        a unit that has no place) each place is counted under the first condition of `DROPS` that it fails"""
        def drop_place(why):
            if dropped is not None:
                dropped[why] = dropped.get(why, 0) + 1
        named = [] if dropped is None else [("panda_bases", squares(keep_pandas)), ("robot_box", squares([keep_robot])),
                                            ("datum_boards", squares(keep_boards))]
        c, Tu0, Tr0 = chosen[u]
        for pnd in pandas:
            pb = np.array(pnd["pos"][:2])
            for xy in place_points(pb):
                for yaw in place_turns():
                    Rz = np.eye(4)
                    Rz[:3, :3] = _rotz(yaw)
                    com_w = (Tu0 @ np.append(mass[u][1], 1.0))[:3]
                    Tm = np.eye(4)
                    Tm[:2, 3] = xy - (Rz[:3, :3] @ com_w)[:2]
                    T = Tm @ Rz @ Tu0
                    Tr = (Tm @ Rz @ Tr0) if Tr0 is not None else None
                    polys = foot(u, T, Tr)
                    allp = np.vstack(polys)
                    if np.any(np.abs(allp[:, 0]) > gx / 2 - bm) or np.any(np.abs(allp[:, 1]) > gy / 2 - bm):
                        drop_place("bench_edge")
                        continue
                    # every footprint point within the annulus' outer edge, or this little beyond it
                    if np.max(np.linalg.norm(allp - pb, axis=1)) > hi_r + LIMITS["footprint_reach_beyond_m"]:
                        drop_place("beyond_reach")
                        continue
                    mk = _fill(polys, x0, y0, nx, ny)
                    if np.any(mk & occ):
                        drop_place(next((n for n, s in named if np.any(mk & s)), "units_placed"))
                        continue
                    return (T, Tr, mk, yaw), pnd["name"]
        return None

    for u in place_order(kit, outlines):
        side = _side_of(kit, u)
        pandas = [pc_of[side]] if side in pc_of else list(PANDAS)
        best = search(u, pandas)
        if best is None:
            # the refusal is decided; the same search once more, only to count what dropped each place
            dropped = {}
            search(u, pandas, dropped)
            f = space_refusal(u, list(rest), dropped, sum(len(place_points(p["pos"][:2])) for p in pandas), len(pandas))
            return None, make_report({"level": "record", "refused": [f]}, {"units": info}, kit_sha256=dg, level="record")
        (T, Tr, mk, yaw), pn = best
        occ |= binary_dilation(mk, structure=st)
        rest[u] = [T[:3, 3].tolist(), quat_wxyz(T[:3, :3]).tolist()]
        if Tr is not None:
            risers["riser_" + u] = [Tr[:3, 3].tolist(), quat_wxyz(Tr[:3, :3]).tolist(), far_r["riser_" + u][2]]
        carrier[u] = pn
        info[u].update({"panda": pn, "yaw_deg": round(math.degrees(yaw) % 360, 1), "riser": Tr is not None, "slab_width_m": round(chosen[u][0]["slab_width"], 4),
                        "height_m": round(chosen[u][0]["height"], 4), "probability": round(chosen[u][0]["p"], 3)})
    plan = {"format": PLAN_FORMAT, "kit_sha256": dg, "rest": rest, "risers": risers, "keepouts": [list(k) for k in keepouts], "carrier": carrier}
    # 4) the whole bench settled in the cell
    cell = KitCell(kit_dir, panda_dir, {"fixture": fixture, "parts": {u: tuple(v) for u, v in rest.items()}, "risers": {n: tuple(v) for n, v in risers.items()}},
                   settle_s=LIMITS["cell_settle_s"], config=cfg, panda_q=PARK_Q, log=lambda s: None)
    moved = {}
    for u in kit["loose"]:
        T0 = np.eye(4)
        q = np.asarray(rest[u][1], float)
        R9 = np.zeros(9)
        mujoco.mju_quat2Mat(R9, q)
        T0[:3, :3], T0[:3, 3] = R9.reshape(3, 3), rest[u][0]
        T1 = cell.body_T(u)
        moved[u] = (round(float(np.linalg.norm(T1[:3, 3] - T0[:3, 3])) * 1e3, 2), round(math.degrees(rotation_angle(T0[:3, :3].T @ T1[:3, :3])), 2))
    bad = [u for u, (mm_, dd) in moved.items() if mm_ > LIMITS["cell_settle_mm"] or dd > LIMITS["cell_settle_deg"]]
    ts = turn_summary(turns)
    refused = settle_in_cell_refusals(moved, bad)
    public = {"level": "record", "refused": refused, "units": {u: {"passed": u not in bad} for u in kit["loose"]},
              "turn": {"above_turn_hold": ts["above_turn_hold"], "turn_hold_m": ts["turn_hold_m"]}}
    hidden = {"units": info, "settled_in_cell": moved, "unsettled": bad, "keepouts": plan["keepouts"], "turn": ts}
    report = make_report(public, hidden, kit_sha256=dg, level="record")
    if bad:
        return None, report
    return plan, report


def rest_candidates(kit, outlines, mass):
    """({unit: [rest]} the stable rests of every loose unit (`stable_rests`) with their riser flags, {unit: the riser's
    span}); `rest_order(cands[u])` is the order in which the planner tries them"""
    cands, spans = {}, {}
    for u in kit["loose"]:
        V = np.vstack(outlines[u])
        cs = stable_rests(V, mass[u][1])
        spans[u] = _riser_span(V)
        for c in cs:
            c["riser"] = bool(c["cradle"] or c["height"] < LIMITS["riser_below_m"])
            if c["riser"] and not c["cradle"]:
                # on a riser the fingers reach under the unit's edges and close across its thickness
                c["slab_width"] = min(c["slab_width"], c["height"])
        cands[u] = cs
    return cands, spans


def rest_order(cs):
    """the planner's order of a unit's rests at the construct level (a graspable slab first, the likeliest first), at
    most `rests_max()`"""
    return sorted(cs, key=lambda c: (c["slab_width"] > LIMITS["grip_width_max_m"], -c["p"]))[:rests_max()]


def construct_draws_for(key, kit_sha256, u):
    """the layouts the construct level tries for unit u (`reach.jitter_draws`, keyed by the plan's key, the kit and the
    unit)"""
    from .draws import seed_from_key
    from .reach import jitter_draws
    return jitter_draws(seed_from_key(key, "cell/construct-draws", kit_sha256, u))


def _plan_construct(kit, kit_dir, panda_dir, key, dg, outlines, mass, cands, far_r, keepouts, rr, probe, drop, cfg, fixture, log,
                    skip=None, on_unit=None):
    """the bench plan at the construct level: per loose unit (the largest footprint first) its rests in the planner's
    order, each judged by the construct level's checks that do not depend on the layout (`reach.RestReach.
    construct_rest`), dropped in physics, placed on the bench (at most `construct_placements_max` placements of a rest;
    the unit's keep-out on the bench includes the hand open at its serving grasps) and judged in every drawn layout
    (`construct_draws`); the rest and placement from which the most draws pass is kept, the first from which all pass
    ends the unit's search. Each unit's search counts its work (`reach.REACH_LIMITS` unit_search_work); a search
    that reaches its share ends and the unit is refused saying so. A unit with none from which every draw passes is
    refused with `reach.construct_finding` (every refused unit is reported). The plan is returned only if its own check
    passes: every unit's pick-up in every draw with every other unit at its planned rest (`plan_check_work` a
    unit). The plan keeps, hidden, which grasp serves which draws."""
    import gc
    import mujoco
    from scipy.ndimage import binary_dilation
    from .cell import KitCell
    from .coupling import quat_wxyz, rotation_angle
    from .episode import BENCH_XY, PANDAS, PARK_Q
    from .layout import _fill
    from .reach import construct_finding, construct_projection, _work_of
    skip = set(skip or ())
    emit = on_unit or (lambda row: None)
    gx, gy = BENCH_XY
    x0, y0 = -gx / 2, -gy / 2
    nx, ny = int(gx / GRID_M) + 1, int(gy / GRID_M) + 1
    occ = np.zeros((nx, ny), bool)
    for (a0, a1, b0, b1) in keepouts:
        occ[max(0, int((a0 - x0) / GRID_M)):max(0, int((a1 - x0) / GRID_M)), max(0, int((b0 - y0) / GRID_M)):max(0, int((b1 - y0) / GRID_M))] = True
    cl_px = max(1, int(round(LIMITS["clearance_m"] / GRID_M)))
    st = np.ones((2 * cl_px + 1, 2 * cl_px + 1), bool)
    bm = LIMITS["bench_margin_m"]
    pc_of = {p.get("arm"): p for p in PANDAS}
    hi_r = LIMITS["reach_annulus_m"][1]

    def foot(u, T, Tr):
        polys = [(v @ T[:3, :3].T + T[:3, 3])[:, :2] for v in outlines[u]]
        if Tr is not None:
            span = far_r["riser_" + u][2]
            hx, hy = LIMITS["riser_block_xy_m"][0] / 2, LIMITS["riser_block_xy_m"][1] / 2
            for sx in (-0.5, 0.5):
                cc = np.array([[sx * span - hx, -hy, 0], [sx * span + hx, -hy, 0], [sx * span + hx, hy, 0], [sx * span - hx, hy, 0]])
                polys.append((cc @ Tr[:3, :3].T + Tr[:3, 3])[:, :2])
        return polys

    def placements(u, Tu0, Tr0, hand_g):
        """the unit's placements on the bench in the planner's order (as the record level places a unit); its keep-out
        with the hand open at `hand_g` (the first serving grasp of the rest)"""
        side = _side_of(kit, u)
        pandas = [pc_of[side]] if side in pc_of else list(PANDAS)
        for pnd in pandas:
            pb = np.array(pnd["pos"][:2])
            for xy in place_points(pb):
                for yaw in place_turns():
                    Rz = np.eye(4)
                    Rz[:3, :3] = _rotz(yaw)
                    com_w = (Tu0 @ np.append(mass[u][1], 1.0))[:3]
                    Tm = np.eye(4)
                    Tm[:2, 3] = xy - (Rz[:3, :3] @ com_w)[:2]
                    T = Tm @ Rz @ Tu0
                    Tr = (Tm @ Rz @ Tr0) if Tr0 is not None else None
                    polys = foot(u, T, Tr)
                    allp = np.vstack(polys)
                    if np.any(np.abs(allp[:, 0]) > gx / 2 - bm) or np.any(np.abs(allp[:, 1]) > gy / 2 - bm):
                        continue
                    if np.max(np.linalg.norm(allp - pb, axis=1)) > hi_r + LIMITS["footprint_reach_beyond_m"]:
                        continue
                    mk = _fill(polys, x0, y0, nx, ny)
                    if np.any(mk & occ):
                        continue
                    if hand_g is not None:
                        hk = _fill(rr.hand_footprint(u, hand_g, T), x0, y0, nx, ny)
                        if np.any(hk & occ):
                            continue
                        mk = mk | hk
                    yield T, Tr, mk, yaw, pnd["name"]

    rest, risers, carrier, info, serves, draws_of, refused, units = {}, {}, {}, {}, {}, {}, [], {}
    kept_rc, kept_T = {}, {}
    from .reach import LIMITS_ALL
    n_place = int(LIMITS_ALL["construct_placements_max"])
    import time

    def refuse(u, f):
        refused.append(f)
        units[u] = f
        emit(dict(f, judged=True, passed=False))
    for u in place_order(kit, outlines):
        if u in skip:
            continue
        t_u = time.process_time()
        rr.begin(u)
        draws = construct_draws_for(key, dg, u)
        draws_of[u] = [list(d) for d in draws]
        order = rest_order(cands[u])
        tried, unreached, best, placed_any = [], [], None, False
        for c in order:
            if rr.out_of_work():
                break
            rc = rr.construct_rest(u, c["R"], riser=bool(c["riser"]))
            if not rc["ok"]:
                unreached.append(rc)
                tried.append({"p": round(c["p"], 3), "riser": bool(c["riser"]), "ok": False, "stage": rc.get("stage"), "counts": rc.get("counts")})
                continue
            ok, Tu0, Tr0, stt = drop(u, c)
            tried.append(dict(stt, p=round(c["p"], 3), riser=bool(c["riser"]), ok=bool(ok), serving=len(rc["serving"])))
            if not ok:
                continue
            for k_pl, (T, Tr, mk, yaw, pn) in enumerate(placements(u, Tu0, Tr0, rc["serving"][0]["g"])):
                if k_pl >= n_place or rr.out_of_work():
                    break
                placed_any = True
                dr = rr.construct_draws(u, rc, T, draws, T_riser=Tr, span=far_r["riser_" + u][2] if Tr is not None else None,
                                        near={v: _pose_T(pv) for v, pv in rest.items()})
                tried[-1].setdefault("placements", []).append({"draws_passed": dr["passed"]})
                if best is None or dr["passed"] > best[0]["passed"]:
                    best = (dr, rc, c, T, Tr, mk, yaw, pn)
                if dr["passed"] == dr["draws"]:
                    break
            if best is not None and best[0]["passed"] == best[0]["draws"]:
                break
        info[u] = {"tried": tried, "rests_tried": len(tried), "cpu_s": round(time.process_time() - t_u, 2), "work": rr.spent(u)}
        work = _work_of(rr, u, len(tried), len(order))
        if best is None or best[0]["passed"] < best[0]["draws"]:
            if best is not None:
                dr = best[0]
                worst = min(dr["failed"].values(), key=lambda w: w[2]) if dr["failed"] else ("reach", {}, 0.0)
                f = construct_finding(u, {"stage": "pickup", "pickup": worst}, draws_failed=dr["draws"] - dr["passed"], n_draws=dr["draws"],
                                      work=work)
            elif unreached:
                ok_g = sum(1 for (v, _i), ps in rr._place.items() if v == u and ps["ok"])
                if ok_g and not work:
                    f = construct_finding(u, {"stage": "one_arm", "grasps": ok_g, "rests": len(order)})
                else:
                    from .reach import CONSTRUCT_STAGES as deep
                    top = max(unreached, key=lambda r: deep.index(r["stage"]) if r.get("stage") in deep else -1)
                    f = construct_finding(u, top, n_draws=len(draws), work=work)
            elif work:
                f = construct_finding(u, {"stage": "reach", "closest": {}}, work=work)
            elif not placed_any and any(t.get("ok") for t in tried):
                f = space_refusal(u, list(rest), pandas=1 if _side_of(kit, u) in pc_of else len(PANDAS))
            else:
                f = settle_refusal(u, tried)
            refuse(u, f)
            continue
        dr, rc, c, T, Tr, mk, yaw, pn = best
        # the unit's keep-out: its footprint and the hand open at every grasp that served a draw
        for sv in dr["serves"]:
            g = [x["g"] for x in rc["serving"] if x["g"]["i"] == sv.get("i")]
            if g:
                mk = mk | _fill(rr.hand_footprint(u, g[0], T), x0, y0, nx, ny)
        occ |= binary_dilation(mk, structure=st)
        rest[u] = [T[:3, 3].tolist(), quat_wxyz(T[:3, :3]).tolist()]
        if Tr is not None:
            risers["riser_" + u] = [Tr[:3, 3].tolist(), quat_wxyz(Tr[:3, :3]).tolist(), far_r["riser_" + u][2]]
        carrier[u] = pn
        serves[u] = dr["serves"]
        kept_rc[u], kept_T[u] = rc, (T, Tr)
        units[u] = construct_projection(u, rc, dr)
        info[u].update({"panda": pn, "yaw_deg": round(math.degrees(yaw) % 360, 1), "riser": Tr is not None, "probability": round(c["p"], 3)})
        log("[benchplan] %s: construct rest p %.2f, %d of %d draws" % (u, c["p"], dr["passed"], dr["draws"]))
    # the plan's own check: every unit's pick-up in every draw with every other unit of the plan at its planned rest
    if not refused and not skip:
        for u in sorted(rest):
            rr.begin(u, "check")
            T, Tr = kept_T[u]
            rc = kept_rc[u]
            near = {v: _pose_T(pv) for v, pv in rest.items() if v != u}
            dr = rr.construct_draws(u, rc, T, [tuple(d) for d in draws_of[u]], T_riser=Tr, span=far_r["riser_" + u][2] if Tr is not None else None,
                                    near=near)
            info[u]["check_work"] = rr.spent(u, "check")
            if dr["passed"] < dr["draws"]:
                worst = min(dr["failed"].values(), key=lambda w: w[2])
                refuse(u, construct_finding(u, {"stage": "pickup", "pickup": worst}, draws_failed=dr["draws"] - dr["passed"], n_draws=dr["draws"],
                                            work=_work_of(rr, u, 1, 1, mode="check")))
            else:
                serves[u] = dr["serves"]
    rr.begin(None)
    from .reach import report as make_report
    from .reach import _cost
    cost = _cost(rr)
    del rr, probe
    gc.collect()
    public = {"level": "construct", "refused": refused, "units": units, "motion": "not judged yet"}
    if refused or skip:
        return None, make_report(public, {"units": info, "draws": draws_of, "serves": serves, "cost": cost}, kit_sha256=dg, level="construct")
    plan = {"format": PLAN_FORMAT, "kit_sha256": dg, "rest": rest, "risers": risers, "keepouts": [list(k) for k in keepouts], "carrier": carrier,
            "construct": {"level": "construct", "draws": draws_of, "serves": serves, "motion": "not judged yet"}}
    cell = KitCell(kit_dir, panda_dir, {"fixture": fixture, "parts": {u: tuple(v) for u, v in rest.items()}, "risers": {n: tuple(v) for n, v in risers.items()}},
                   settle_s=LIMITS["cell_settle_s"], config=cfg, panda_q=PARK_Q, log=lambda s: None)
    moved = {}
    for u in kit["loose"]:
        T0 = np.eye(4)
        q = np.asarray(rest[u][1], float)
        R9 = np.zeros(9)
        mujoco.mju_quat2Mat(R9, q)
        T0[:3, :3], T0[:3, 3] = R9.reshape(3, 3), rest[u][0]
        T1 = cell.body_T(u)
        moved[u] = (round(float(np.linalg.norm(T1[:3, 3] - T0[:3, 3])) * 1e3, 2), round(math.degrees(rotation_angle(T0[:3, :3].T @ T1[:3, :3])), 2))
    bad = [u for u, (mm_, dd) in moved.items() if mm_ > LIMITS["cell_settle_mm"] or dd > LIMITS["cell_settle_deg"]]
    bad_r = settle_in_cell_refusals(moved, bad)
    public = dict(public, refused=bad_r)
    for f in bad_r:
        public["units"][f["unit"]] = f
        emit(dict(f, judged=True, passed=False))
    report = make_report(public, {"units": info, "settled_in_cell": moved, "unsettled": bad, "keepouts": plan["keepouts"], "draws": draws_of,
                                  "serves": serves, "cost": cost}, kit_sha256=dg, level="construct")
    if bad:
        return None, report
    return plan, report
