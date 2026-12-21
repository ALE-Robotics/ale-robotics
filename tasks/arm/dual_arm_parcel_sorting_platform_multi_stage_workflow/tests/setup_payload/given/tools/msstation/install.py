"""Whether a robot fits the station: ONE check, over the robot's collision geometry at its park posture.

    findings = check(pieces, site, mount, base_footprint, clearance_m=0.0)
    bad = failures(findings)                      # [] = the robot can be installed

``pieces``: the robot's collision pieces at park, in the station frame S, each a convex point set:
    [{"name": str, "points": (N, 3) array, "base": bool}, ...]
    ``base`` marks the pieces of the base unit (it rests on the riser; its rest face is checked by the riser rule).
    A piece stands for the convex hull of its points (a convex collision mesh: its vertices).
``site``: ``site_public.json`` (``load_site``).
``mount``: {"xyz": [x, y, z], "yaw_deg": psi, "riser_m": h}; ``base_footprint``: {"x": [lo, hi], "y": [lo, hi],
    "z": z} (a rectangle in the robot frame R, z = the base unit's lowest point in R).
``clearance_m``: the margin kept from every limit and every keep-out (the bay and the mounting plate shrink by it,
    every keep-out and the riser grow by it, on every side).

Items (``{"id", "ok", "text"}``, every item reported):
    install.mount     the mount and the footprint are finite numbers (lo < hi)
    install.riser     the riser height lies in the site's range and the base unit's lowest point rests on it (mount z +
                      footprint z = riser height, within the rest tolerance)
    install.plate     the riser's footprint (the base unit's footprint at the mount) lies on the mounting plate
    install.bay       every point of every piece lies in the robot bay (the base unit's pieces down to the floor)
    install.keepout.<name>   no piece enters the keep-out box (every keep-out of kind ``install``; the ``structure``
                             keep-outs lie outside the bay and are not tested)
    install.riser_contact    no piece outside the base unit enters the riser

``pieces_from_model(m, d, geoms, base_geoms)`` makes pieces from a compiled MuJoCo model at the state ``d``
(meshes: their vertices; boxes: their corners; spheres, capsules, cylinders and ellipsoids: a polytope around them).

``check_bundle(bundle_dir, clearance_m=0.0, fingers="closed")``: the same check on a robot bundle (robot.xml +
robot.json + its drive file) at its park posture, the site from ``site_public.json``, nothing hidden: every item of
``check`` plus ``install.link_contact`` (no contact between two links at park other than inside one link or across
one joint: the bundle's ``adjacent_links`` and ``bodies`` maps, MuJoCo's own exclusions besides).

The hand closed and open (``hand_postures``): the check is made with the bundle's own end-effector joints at the
posture their closed command holds and, with ``fingers="both"`` (the station's installation check, ``cell.park_check``),
again with every end-effector joint at the open end of its range (a joint a joint coupling of the model ties to
another end-effector joint: where that coupling puts it); the open posture's items carry the id suffix
``.open``. A failed item names the hand when a piece it lists is one of the hand's pieces as robot.json lists them
(``end_effector.collision_geoms``: ``" - the left hand"``).
"""

from __future__ import annotations

import json
import math
import os

import numpy as np

__all__ = ["check", "failures", "load_site", "pieces_from_model", "riser_box", "SITE_PUBLIC", "InstallError",
           "install_keep_outs", "structure_keep_outs", "KEEP_OUT_KINDS", "check_bundle", "bundle_at_park",
           "link_contacts", "hand_postures", "hand_map", "posture_items", "POSTURES", "FINGERS", "OPEN_SUFFIX"]

HERE = os.path.dirname(os.path.abspath(__file__))
SITE_PUBLIC = os.path.join(HERE, "site_public.json")
_EPS = 1e-6


class InstallError(ValueError):
    """The robot cannot be installed at the station (the install check's failed items)."""

    def __init__(self, findings):
        self.findings = list(findings)
        super().__init__("; ".join("%s: %s" % (f["id"], f["text"]) for f in self.findings)[:4000])


def load_site(path=None) -> dict:
    with open(path or SITE_PUBLIC, encoding="utf-8") as fh:
        return json.load(fh)


KEEP_OUT_KINDS = ("install", "structure")


def install_keep_outs(site: dict) -> list:
    """The keep-outs the install check enforces (kind ``install``: exact boxes of structure or clear zones)."""
    return [k for k in site.get("keep_outs", []) if k.get("kind", "install") == "install"]


def structure_keep_outs(site: dict) -> list:
    """The keep-outs of kind ``structure``: volumes larger than unseen station structure, for a planner. They lie
    outside the robot bay, so a robot that passes the bay and the install keep-outs cannot meet them at park; the
    install check does not test them."""
    return [k for k in site.get("keep_outs", []) if k.get("kind") == "structure"]


def failures(findings) -> list:
    return [f for f in findings if not f["ok"]]


def _finite(v, n=None):
    try:
        a = np.asarray(v, float).reshape(-1)
    except (TypeError, ValueError):
        return False
    return bool(np.all(np.isfinite(a))) and (n is None or a.size == n)


def _rot(yaw_deg):
    a = math.radians(float(yaw_deg))
    return np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])


def riser_box(mount: dict, base_footprint: dict) -> dict:
    """The riser: a box from the floor to the riser height over the base unit's footprint at the mount (S).
    {"centre": [3], "half_size": [3], "yaw_deg": psi}."""
    fp = base_footprint
    c_r = np.array([0.5 * (fp["x"][0] + fp["x"][1]), 0.5 * (fp["y"][0] + fp["y"][1])])
    c = _rot(mount["yaw_deg"]) @ c_r + np.asarray(mount["xyz"][:2], float)
    h = float(mount["riser_m"])
    return {"centre": [float(c[0]), float(c[1]), 0.5 * h],
            "half_size": [0.5 * (fp["x"][1] - fp["x"][0]), 0.5 * (fp["y"][1] - fp["y"][0]), 0.5 * h],
            "yaw_deg": float(mount["yaw_deg"])}


def _footprint_S(mount, fp):
    c = np.array([[fp["x"][0], fp["y"][0]], [fp["x"][1], fp["y"][0]], [fp["x"][1], fp["y"][1]],
                  [fp["x"][0], fp["y"][1]]], float)
    return c @ _rot(mount["yaw_deg"]).T + np.asarray(mount["xyz"][:2], float)


def _hull_meets_box(P, lo, hi):
    """Whether the convex hull of the points P (N x 3) meets the box [lo, hi] (exact: a feasibility problem)."""
    inside = np.all((P >= lo) & (P <= hi), axis=1)
    if inside.any():
        return True
    if np.any(P.max(axis=0) < lo) or np.any(P.min(axis=0) > hi):
        return False
    from scipy.optimize import linprog
    n = len(P)
    A_ub = np.vstack([P.T, -P.T])
    b_ub = np.concatenate([hi, -lo])
    res = linprog(np.zeros(n), A_ub=A_ub, b_ub=b_ub, A_eq=np.ones((1, n)), b_eq=[1.0], bounds=(0, None),
                  method="highs")
    return bool(res.status == 0)


def _box_frame(P, box):
    """Points in the frame of a box (centre, yaw about z): (points, lo, hi)."""
    c = np.asarray(box["centre"], float)
    h = np.asarray(box["half_size"], float)
    Q = P - c
    a = float(box.get("yaw_deg", 0.0))
    if a:
        R = _rot(-a)
        Q = Q.copy()
        Q[:, :2] = Q[:, :2] @ R.T
    return Q, -h, h


def check(pieces, site: dict, mount: dict, base_footprint: dict, clearance_m: float = 0.0) -> list:
    """The install check (see the module's text). Returns every item."""
    c = float(clearance_m)
    if not (math.isfinite(c) and c >= 0.0):
        raise ValueError("clearance_m must be a finite number >= 0")
    out = []
    mt_ok = (isinstance(mount, dict) and _finite(mount.get("xyz"), 3) and _finite(mount.get("yaw_deg"), 1)
             and _finite(mount.get("riser_m"), 1))
    fp = base_footprint if isinstance(base_footprint, dict) else {}
    fp_ok = (_finite(fp.get("x"), 2) and _finite(fp.get("y"), 2) and _finite(fp.get("z"), 1)
             and float(fp["x"][0]) < float(fp["x"][1]) and float(fp["y"][0]) < float(fp["y"][1]))
    out.append({"id": "install.mount", "ok": bool(mt_ok and fp_ok),
                "text": "the mount (xyz, yaw_deg, riser_m) and the base unit's footprint are finite numbers: %s"
                        % ("yes" if mt_ok and fp_ok else "NO")})
    if not (mt_ok and fp_ok):
        return out
    rule = site["riser"]
    rlo, rhi = (float(v) for v in rule["height_m"])
    tol = float(rule["rest_tolerance_m"])
    riser = float(mount["riser_m"])
    low = float(mount["xyz"][2]) + float(fp["z"])
    ok = rlo <= riser <= rhi and abs(low - riser) <= tol + 1e-12
    out.append({"id": "install.riser", "ok": bool(ok),
                "text": "riser %.4f m (allowed %.2f to %.2f m); the base unit's lowest point at z %.4f m (rests on "
                        "the riser within %.1f mm: %s)" % (riser, rlo, rhi, low, tol * 1000,
                                                          "yes" if abs(low - riser) <= tol + 1e-12 else "NO")})
    pl = site["mounting_plate"]
    F = _footprint_S(mount, fp)
    ok = bool(np.all(F[:, 0] >= pl["x"][0] + c - 1e-12) and np.all(F[:, 0] <= pl["x"][1] - c + 1e-12)
              and np.all(F[:, 1] >= pl["y"][0] + c - 1e-12) and np.all(F[:, 1] <= pl["y"][1] - c + 1e-12))
    out.append({"id": "install.plate", "ok": ok,
                "text": "the riser's footprint (x %.4f to %.4f, y %.4f to %.4f m) on the mounting plate (x %s, y %s) "
                        "with %.1f mm to spare: %s" % (F[:, 0].min(), F[:, 0].max(), F[:, 1].min(), F[:, 1].max(),
                                                       pl["x"], pl["y"], c * 1000, "yes" if ok else "NO")})
    bay = site["robot_bay"]
    lo = np.array([bay["x"][0], bay["y"][0], bay["z"][0]], float)
    hi = np.array([bay["x"][1], bay["y"][1], bay["z"][1]], float)
    worst, wname = 0.0, None
    bad_geom = []
    for p in pieces:
        P = np.asarray(p["points"], float).reshape(-1, 3)
        if not len(P) or not np.all(np.isfinite(P)):
            bad_geom.append(str(p.get("name")))
            continue
        lo_p = lo + c
        lo_p[2] = lo[2] - tol if p.get("base") else lo[2] + c
        ex = np.maximum(lo_p - P, 0.0) + np.maximum(P - (hi - c), 0.0)
        e = float(ex.max())
        if e > worst + 1e-12:
            worst, wname = e, str(p.get("name"))
    ok = worst <= 1e-9 and not bad_geom
    out.append({"id": "install.bay", "ok": bool(ok),
                "text": "at park every collision piece lies in the robot bay (x %s, y %s, z %s) with %.1f mm to spare: "
                        "%s%s" % (bay["x"], bay["y"], bay["z"], c * 1000, "yes" if ok else "NO",
                                  ("" if ok or bad_geom else " (farthest: %s, %.1f mm)" % (wname, worst * 1000)
                                   + _hands_named([wname], pieces))
                                  + (" (pieces without finite points: %s)" % ", ".join(bad_geom[:5]) if bad_geom
                                     else ""))})
    boxes = [("install.keepout.%s" % k["name"], k, False) for k in install_keep_outs(site)]
    boxes.append(("install.riser_contact", dict(riser_box(mount, fp), name="riser"), True))
    for item, box, arms_only in boxes:
        hits = []
        for p in pieces:
            if arms_only and p.get("base"):
                continue
            P = np.asarray(p["points"], float).reshape(-1, 3)
            if not len(P) or not np.all(np.isfinite(P)):
                continue
            Q, blo, bhi = _box_frame(P, box)
            g = c if c > 0 else -_EPS
            if _hull_meets_box(Q, blo - g, bhi + g):
                hits.append(str(p.get("name")))
        ok = not hits
        out.append({"id": item, "ok": ok,
                    "text": "no collision piece enters the keep-out %s (centre %s, half size %s%s) with %.1f mm to spare: "
                            "%s%s" % (box["name"], [round(float(v), 4) for v in box["centre"]],
                               [round(float(v), 4) for v in box["half_size"]],
                               (", yaw %.1f deg" % float(box["yaw_deg"])) if float(box.get("yaw_deg", 0.0)) else "",
                               c * 1000, "yes" if ok else "NO",
                               "" if ok else " (%s)" % ", ".join(hits[:8]) + (" and %d more" % (len(hits) - 8)
                                                                               if len(hits) > 8 else "")
                               + _hands_named(hits, pieces))})
    return out


def _hands_named(names, pieces):
    """`` - the left hand`` (and/or right) when any of the named pieces is a hand's (its piece's ``hand`` key)."""
    hand = {str(p.get("name")): p.get("hand") for p in pieces if p.get("hand")}
    arms = sorted({hand[n] for n in names if n in hand})
    if not arms:
        return ""
    return " - the %s hand%s" % (" and the ".join(arms), "s" if len(arms) > 1 else "")


# ------------------------------------------------------------------------------------------------ pieces
_SPHERE = None


def _sphere_points():
    """Points of a polytope that contains the unit sphere (an icosphere's vertices pushed out to its faces' tangency)."""
    global _SPHERE
    if _SPHERE is None:
        t = (1.0 + 5 ** 0.5) / 2.0
        V = np.array([[-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0], [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t],
                      [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]], float)
        F = [[0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11], [1, 5, 9], [5, 11, 4], [11, 10, 2],
             [10, 7, 6], [7, 1, 8], [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9], [4, 9, 5], [2, 4, 11],
             [6, 2, 10], [8, 6, 7], [9, 8, 1]]
        V /= np.linalg.norm(V, axis=1, keepdims=True)
        pts = {tuple(np.round(v, 12)) for v in V}
        for a, b, cc in F:                                  # one subdivision
            for i, j in ((a, b), (b, cc), (cc, a)):
                mid = V[i] + V[j]
                pts.add(tuple(np.round(mid / np.linalg.norm(mid), 12)))
        P = np.array(sorted(pts))
        from scipy.spatial import ConvexHull
        h = ConvexHull(P)
        inr = float(np.min(-h.equations[:, 3]))              # the polytope's inradius (unit circumradius)
        _SPHERE = P / inr
    return _SPHERE


def pieces_from_model(m, d, geoms, base_geoms=(), hands=None) -> list:
    """Pieces (see ``check``) of the geoms ``geoms`` of a compiled model at the state ``d`` (kinematics computed).
    ``hands``: {geom id: arm key} of the hands' pieces (the piece gets ``"hand": arm``, which the findings name)."""
    import mujoco
    G = mujoco.mjtGeom
    base = set(int(g) for g in base_geoms)
    hands = {int(g): a for g, a in (hands or {}).items()}
    S = _sphere_points()
    out = []
    for g in geoms:
        g = int(g)
        R = d.geom_xmat[g].reshape(3, 3)
        p = d.geom_xpos[g]
        t = int(m.geom_type[g])
        s = m.geom_size[g]
        if t == int(G.mjGEOM_MESH):
            k = int(m.geom_dataid[g])
            a, n = int(m.mesh_vertadr[k]), int(m.mesh_vertnum[k])
            L = np.asarray(m.mesh_vert[a:a + n], float)
        elif t == int(G.mjGEOM_BOX):
            L = np.array([[sx, sy, sz] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)], float) * s[:3]
        elif t == int(G.mjGEOM_SPHERE):
            L = S * s[0]
        elif t == int(G.mjGEOM_ELLIPSOID):
            L = S * s[:3]
        elif t == int(G.mjGEOM_CAPSULE):
            L = np.vstack([S * s[0] + [0, 0, s[1]], S * s[0] - [0, 0, s[1]]])
        elif t == int(G.mjGEOM_CYLINDER):
            n = 32
            r = s[0] / math.cos(math.pi / n)
            a = np.linspace(0, 2 * math.pi, n, endpoint=False)
            ring = np.stack([r * np.cos(a), r * np.sin(a)], axis=1)
            L = np.vstack([np.hstack([ring, np.full((n, 1), z)]) for z in (-s[1], s[1])])
        else:
            L = np.full((1, 3), np.nan)                     # a plane, a height field: not a robot part
        piece = {"name": m.geom(g).name or "geom%d" % g, "points": L @ R.T + p, "base": g in base}
        if g in hands:
            piece["hand"] = hands[g]
        out.append(piece)
    return out


# ------------------------------------------------------------------------------------------------ the hand closed and open
POSTURES = ("closed", "open")
HAND_SETTLE_S = 1.0          # a hand joint no drive or coupling fixes: settled at the closed command, gravity off
OPEN_SUFFIX = ".open"
OPEN_TEXT = ("with the fingers open (every finger joint at the open end of its range, a coupled one where its "
             "coupling puts it): ")


def hand_map(binding) -> dict:
    """{geom id: arm key} of the hands' collision pieces (robot.json's ``end_effector.collision_geoms``)."""
    return {int(g): k for k, gs in (getattr(binding, "hand_geoms", None) or {}).items() for g in gs}


def _held_by_command(m, aid, ctrl):
    """{joint id: angle} the end effector's drive holds at the command ``ctrl`` with nothing in the hand, when the
    drive is a joint drive of fixed gain and affine bias (a position servo: force = g ctrl + b0 + b1 gear q = 0),
    clipped to the joint's range; {} for any other drive."""
    import mujoco
    if aid < 0 or int(m.actuator_trntype[aid]) != int(mujoco.mjtTrn.mjTRN_JOINT):
        return {}
    if int(m.actuator_gaintype[aid]) != int(mujoco.mjtGain.mjGAIN_FIXED) or \
            int(m.actuator_biastype[aid]) != int(mujoco.mjtBias.mjBIAS_AFFINE):
        return {}
    j = int(m.actuator_trnid[aid, 0])
    gear, g0 = float(m.actuator_gear[aid, 0]), float(m.actuator_gainprm[aid, 0])
    b0, b1 = float(m.actuator_biasprm[aid, 0]), float(m.actuator_biasprm[aid, 1])
    if not (gear and b1 < 0.0):
        return {}
    c = float(ctrl)
    if int(m.actuator_ctrllimited[aid]):
        c = min(max(c, float(m.actuator_ctrlrange[aid, 0])), float(m.actuator_ctrlrange[aid, 1]))
    q = -(g0 * c + b0) / (b1 * gear)
    if int(m.jnt_limited[j]):
        q = min(max(q, float(m.jnt_range[j, 0])), float(m.jnt_range[j, 1]))
    return {j: q}


def _coupled(m, known, joints):
    """The end-effector joints a joint coupling of the model (an active joint equality: joint1 - its zero =
    polynomial of joint2 - its zero; with no joint2, joint1 - its zero = the polynomial's constant: a joint held at
    one angle) fixes from the joints already known; ``known`` is extended in place."""
    import mujoco
    grew = True
    while grew:
        grew = False
        for e in range(m.neq):
            if int(m.eq_type[e]) != int(mujoco.mjtEq.mjEQ_JOINT) or not int(m.eq_active0[e]):
                continue
            j1, j2 = int(m.eq_obj1id[e]), int(m.eq_obj2id[e])
            if j1 in known or j1 not in joints or (j2 >= 0 and j2 not in known):
                continue
            c = [float(v) for v in m.eq_data[e, :5]]
            x = known[j2] - float(m.qpos0[m.jnt_qposadr[j2]]) if j2 >= 0 else 0.0
            y = c[0] + c[1] * x + c[2] * x * x + c[3] * x ** 3 + c[4] * x ** 4
            q = float(m.qpos0[m.jnt_qposadr[j1]]) + y
            if int(m.jnt_limited[j1]):
                q = min(max(q, float(m.jnt_range[j1, 0])), float(m.jnt_range[j1, 1]))
            known[j1] = q
            grew = True
    return known


def hand_postures(m, d0, binding, home, settle_s=HAND_SETTLE_S) -> dict:
    """The robot at park with its hands closed and open: {"closed": qpos, "open": qpos} (``open`` is missing when no
    end effector has a joint).

    closed: every end-effector joint where the closed command (``ctrl_closed``) holds it with nothing in the hand: the
    drive's own joint at the angle its servo holds (clipped to the joint's range), the joints a joint coupling of
    the model ties to it by that coupling; an end-effector joint neither fixes (another kind of drive or coupling)
    is left to the model's own physics for ``settle_s`` with the drives at their closed command, gravity off and the
    arms held at ``home``.
    open: from the closed posture, every end-effector joint that no joint coupling of the model ties to another
    end-effector joint at the end of its range farther from its closed value (a joint without a range stays as it is
    closed), then the joints a coupling ties to them by that coupling, as in the closed posture (a coupled joint whose
    driver is not an end-effector joint: at the end of its own range farther from its closed value); a joint that a
    joint equality without a second joint holds at one angle stays at that angle, closed and open."""
    import mujoco
    joints = [int(j) for k in sorted(getattr(binding, "ee_joints", None) or {}) for j in binding.ee_joints[k]]
    closed = np.array(d0.qpos, float).copy()
    closed[binding.qadr] = home
    known = {}
    for i in range(len(binding.ee_aid)):
        known.update(_held_by_command(m, int(binding.ee_aid[i]), binding.ee_ctrl[i, 1]))
    known = {j: q for j, q in known.items() if j in joints}
    _coupled(m, known, set(joints))
    for j, q in known.items():
        closed[int(m.jnt_qposadr[j])] = q
    rest = [j for j in joints if j not in known]
    if rest:
        d = mujoco.MjData(m)
        d.qpos[:] = closed
        d.qvel[:] = 0.0
        on = binding.ee_aid >= 0
        d.ctrl[:] = 0.0
        d.ctrl[binding.ee_aid[on]] = binding.ee_ctrl[on, 1]
        flags = int(m.opt.disableflags)
        m.opt.disableflags = flags | int(mujoco.mjtDisableBit.mjDSBL_GRAVITY)
        try:
            for _ in range(int(round(float(settle_s) / float(m.opt.timestep)))):
                d.qpos[binding.qadr] = home
                d.qvel[binding.dadr] = 0.0
                mujoco.mj_step(m, d)
        finally:
            m.opt.disableflags = flags
        for j in rest:
            a = int(m.jnt_qposadr[j])
            closed[a] = d.qpos[a]
    out = {"closed": closed}
    if joints:
        opened = closed.copy()

        def range_end(j):
            a = int(m.jnt_qposadr[j])
            if not int(m.jnt_limited[j]):
                return float(closed[a])
            lo, hi = (float(v) for v in m.jnt_range[j])
            return hi if abs(hi - closed[a]) >= abs(lo - closed[a]) else lo
        driven = _coupled_followers(m, set(joints))
        at = {j: range_end(j) for j in joints if j not in driven}
        _coupled(m, at, set(joints))
        for j in joints:
            opened[int(m.jnt_qposadr[j])] = at[j] if j in at else range_end(j)
        out["open"] = opened
    return out


def _coupled_followers(m, joints):
    """The joints of ``joints`` that an active joint coupling of the model ties to another joint of ``joints``, or
    holds at one angle (a joint equality without a second joint)."""
    import mujoco
    out = set()
    for e in range(m.neq):
        if int(m.eq_type[e]) != int(mujoco.mjtEq.mjEQ_JOINT) or not int(m.eq_active0[e]):
            continue
        j1, j2 = int(m.eq_obj1id[e]), int(m.eq_obj2id[e])
        if j1 in joints and (j2 < 0 or (j2 in joints and j1 != j2)):
            out.add(j1)
    return out


def posture_items(findings, posture) -> list:
    """The items of one posture: the closed posture's as they stand, the open posture's with the id suffix ``.open``
    and the text saying the fingers are open."""
    if posture == "closed":
        return list(findings)
    return [dict(f, id=f["id"] + OPEN_SUFFIX, text=OPEN_TEXT + f["text"]) for f in findings]


# ------------------------------------------------------------------------------------------------ a bundle at park
def bundle_at_park(bundle_dir):
    """The robot of a bundle alone, at its mount and park posture: (model, data, binding, info, geoms, base_geoms)
    (``geoms``: its collision geoms; ``base_geoms``: those of the base unit, outside both arms' subtrees)."""
    import mujoco
    from . import robotbundle as rb
    info = rb.load_bundle(bundle_dir)
    spec, names = rb.robot_spec(info)
    spec.compiler.usethread = False                  # the compiler's mesh threads: off (the same model, one thread)
    m = spec.compile()
    d = mujoco.MjData(m)
    binding = rb.bind(m, info, names)
    d.qpos[binding.qadr] = info.park
    mujoco.mj_forward(m, d)
    geoms = [g for g in range(m.ngeom) if binding.robot_body[int(m.geom_bodyid[g])]
             and (m.geom_contype[g] or m.geom_conaffinity[g])]
    base = [g for g in geoms if binding.side_of_body[int(m.geom_bodyid[g])] == 3]
    return m, d, binding, info, geoms, base


def _link_maps(info, m):
    """(link of each body id, set of adjacent link pairs): from robot.json's ``bodies`` and ``adjacent_links`` when it
    states them, else from the model (bodies welded together form one link; a link and its parent across one joint
    are adjacent)."""
    desc = info.descriptor
    bodies = desc.get("bodies") if isinstance(desc.get("bodies"), dict) else None
    adj = set()
    if bodies and isinstance(desc.get("adjacent_links"), list):
        link = [None] * m.nbody
        for b in range(m.nbody):
            e = bodies.get(m.body(b).name)
            link[b] = str(e.get("link")) if isinstance(e, dict) and e.get("link") is not None else None
        for p in desc["adjacent_links"]:
            if isinstance(p, (list, tuple)) and len(p) == 2:
                adj.add((str(p[0]), str(p[1])))
                adj.add((str(p[1]), str(p[0])))
        return link, adj
    link = ["weld:%d" % int(m.body_weldid[b]) for b in range(m.nbody)]
    for b in range(1, m.nbody):
        a, p = link[b], link[int(m.body_parentid[b])]
        if a != p:
            adj.add((a, p))
            adj.add((p, a))
    return link, adj


def link_contacts(m, d, info, geoms):
    """[(geom, geom, dist)] of contacts at the state ``d`` between robot collision geoms of two links that are neither
    the same link nor joined by one joint (MuJoCo's exclusions applied as well)."""
    link, adj = _link_maps(info, m)
    gs = set(int(g) for g in geoms)
    out = []
    for k in range(d.ncon):
        c = d.contact[k]
        g1, g2 = int(c.geom[0]), int(c.geom[1])
        if g1 not in gs or g2 not in gs or c.exclude != 0 or not c.dist < 0:
            continue
        l1, l2 = link[int(m.geom_bodyid[g1])], link[int(m.geom_bodyid[g2])]
        if l1 is not None and l2 is not None and (l1 == l2 or (l1, l2) in adj):
            continue
        out.append((g1, g2, float(c.dist)))
    return out


FINGERS = ("closed", "open", "both")


def check_bundle(bundle_dir, clearance_m: float = 0.0, site: dict = None, fingers: str = "closed") -> list:
    """The install check of a robot bundle at its park posture (see the module's text). Returns every item; a bundle
    that does not load raises ``robotbundle.BundleError``. ``fingers``: the hands at their closed command
    ("closed"), at the open end of their range ("open", items ``<id>.open``) or both ("both": the closed posture's
    items, then the open posture's; the station's installation check)."""
    import mujoco
    if fingers not in FINGERS:
        raise ValueError("fingers is one of %s" % (FINGERS,))
    site = site or load_site()
    m, d, binding, info, geoms, base = bundle_at_park(bundle_dir)
    hands = hand_map(binding)
    postures = hand_postures(m, d, binding, info.park)
    want = POSTURES if fingers == "both" else (fingers,)
    out = []
    for name in want:
        if name not in postures:
            continue
        dp = mujoco.MjData(m)
        dp.qpos[:] = postures[name]
        mujoco.mj_forward(m, dp)
        items = check(pieces_from_model(m, dp, geoms, base, hands), site, info.mount, info.base_footprint,
                      clearance_m=clearance_m)
        hits = link_contacts(m, dp, info, geoms)
        items.append({"id": "install.link_contact", "ok": not hits,
                      "text": "at park no two links touch other than inside one link or across one joint: %s%s"
                              % ("yes" if not hits else "NO", "" if not hits else " (%s)" % ", ".join(
                                  "%s / %s" % (m.geom(a).name, m.geom(b).name) for a, b, _ in hits[:6])
                                 + _hands_named([m.geom(g).name for a, b, _ in hits[:6] for g in (a, b)],
                                                [{"name": m.geom(g).name, "hand": k} for g, k in hands.items()]))})
        out += posture_items(items, name)
    return out
