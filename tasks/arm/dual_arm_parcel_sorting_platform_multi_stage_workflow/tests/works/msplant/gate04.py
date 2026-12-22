"""Gate of the robot-description stage: is the hand-in a description of THIS robot?

Hand-in: robot.xml (one MJCF file, link level: one body per link of links.json under the link's name, every kit joint
one hinge of its name, one actuator per joint, the two tool sites; every file it reads inside the hand-in) and
calibration.json ({"joints": {joint: {"sign": +1|-1, "zero_offset_rad": x}}}: q = zero_offset_rad + sign x reading).

Each attempt draws a fresh hidden test set on the true robot (`draw_test_set`): module readings at which
  kin    the true robot is free of self-contact (3 mm clearance): both tool poses are compared,
  grav   the same kind of postures: the static drive figure of every joint is compared,
  col    a mix of postures where the true robot touches itself, nearly touches (3 to 10 mm) and is clear (15 mm or
         more): the description must report the true contacts and must not penetrate deeper than 2 mm where the
         truth is free;
  probe  points around every link of the true robot, drawn in the link's own frame (the frame of the link's body)
         by their distance to the link's collision pieces (inside, near, clear; none between the bands): each point
         is carried from the true link's frame into the described link's frame (the frame of the description's body
         of that link: the same coordinates) and the description's distance of it to the same link's collision
         geoms must put it in the same class within 2 mm (`draw_probes`, `probe_pass`, `probe_part`). No posture
         and no reading enters a probe: the probes judge the pieces, the tool-pose map judges the calibration.
         The truth's hand is the unit's own (the palm's and the closed fingers' pieces).
The hand-in is evaluated in a confined child that holds no hidden data (`child04.py`); its answers are loaded as
plain JSON (no NaN, no infinity) and checked for shape; the truth and the documents-only description (the released
design, catalogue figures, zero offsets 0) are evaluated here.

Scoring (log bands): a cell's credit is ln(Z/e) / ln(Z/F) clipped to [0, 1] (zero for an error that is not a finite
number), e the hand-in's error, Z the documents-only description's error at the same cell (the zero end), F the
bench's floor (the full end); a cell is admitted when Z >= 3 F. kin = the mean of the two arms' credits, an arm's
credit the smaller of its position and its angle credits (a tool pose is as good as its worse half);
grav = mean credit; the collision part col = the mean of the probe part (the worst link and class's share of points
answered right, (share - 0.5) / 0.5 clipped) and the self-collision map's part ((share of postures passed - 0.5) /
0.5 clipped) when the map is admitted (at least COL_MIN_CONTACT touching or near postures drawn for this design),
the probe part alone when it is not. q4 = 0.5 kin + 0.25 grav + 0.25 col over the parts that can be scored (weights
renormalised). Pass: q4 >= 0.6 AND kin >= 0.6. A passed attempt reports no failed item.

Contract (a hard item, disclosed): the files, the link contract, finite numbers (and none negative where the
quantity cannot be). A contract failure reports the contract item only, q4 = 0.
Drive limits (a hard item, published rules, disclosed): one actuator per joint with a set force range inside the
selected module's peak torque, a stated control range inside it, the joint range set and inside the released
design's range, stated friction, damping and reflected inertia not negative and inside the catalogue's bands. One
violation fails the attempt (q4 = 0) and is the only item reported; its text names every violation.
"""
import json
import math
import os
import shutil
import sys
import tarfile

import numpy as np

from . import unit as _unit
from .answers import CONTACT_MARGIN, Description, load_calibration, loads_strict, public_structure
from .keyed import Stream

ITEMS = ["handin_files", "model_contract", "drive_limits", "tool_pose_map", "gravity_map", "self_collision_map"]
DISCLOSED = ["handin_files", "model_contract", "drive_limits"]

SIZES = {"kin": 100, "grav": 40, "col_touch": 24, "col_near": 24, "col_free": 12}
MARGIN_DEG = 3.0
KIN_CLEAR_M = 0.003
NEAR = (0.003, 0.010)
TOUCH = (-0.008, -0.001)
FREE_M = 0.015
MODEL_DEPTH_M = 0.002
FLOORS = {"pos_m": 0.00075, "ang_rad": math.radians(0.15), "grav_large_Nm": 0.05, "grav_small_Nm": 0.01,
          "large_peak_Nm": 10.0}
WEIGHTS = {"kin": 0.5, "grav": 0.25, "col": 0.25}
PASS_Q = 0.6
PASS_KIN = 0.6
ITEM_OK = 0.6
COL_ZERO_SHARE = 0.5
COL_MIN_CONTACT = 6
# probes: points in each link's own frame around the link's collision pieces, drawn by their distance to them
# (signed, the smallest over the link's pieces: `answers.Description.probe`), per link PROBE[class] points of each
# class; a point whose distance lies between the classes' bands is not drawn; a point passes when the description's
# distance is in its class within PROBE_TOL_M (an inside point no farther out than the inside band's edge plus the
# tolerance, a near point within the tolerance of its true distance, a clear point no nearer than the clear band's
# edge less the tolerance)
PROBE = {"inside": 12, "near": 24, "clear": 12, "batch": 4, "rounds": 6}
PROBE_BANDS = {"inside": (TOUCH[0], TOUCH[1]), "near": NEAR, "clear": (FREE_M, 0.030)}
PROBE_TOL_M = MODEL_DEPTH_M
PROBE_INSIDE_MAX_M = PROBE_BANDS["inside"][1] + PROBE_TOL_M     # an inside point: the description's distance at most
PROBE_CLEAR_MIN_M = PROBE_BANDS["clear"][0] - PROBE_TOL_M       # a clear point: the description's distance at least
PROBE_MIN_CELL = 3
PROBE_ZERO_SHARE = COL_ZERO_SHARE
CELL_ADMIT = 3.0
ARM_CELL_SHARE = 0.3
GRAV_MIN_CELLS = 20
CHILD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "child04.py")
PARSER = {"cpu_s": 300, "address_space_bytes": 12 << 30, "output_bytes": 16 << 20, "wall_guard_s": 1500}
CHILD_TIMEOUT_S = PARSER["wall_guard_s"]
CHILD_MEM = PARSER["address_space_bytes"]
CHILD_ARGV = [None, "-I", "-B", CHILD, "{in}"]
CHILD_IMPORTS = ["numpy", "mujoco"]
# the works' prelude imports CHILD_IMPORTS before the parser's entry runs (the interpreter runs isolated: the
# package's own modules are imported by the entry's top level, which the works' boot self-test runs too); the parser
# opens no works file (it reads the hand-in, its stdin and its own process status only): CHILD_DATA is empty; the
# boot self-test runs the entry under the limits of the gate's one call (CHILD_LIMITS); the gate's wall limit covers
# two runs of that call (the works' second run) and the works' margin
CHILD_DATA = []
CHILD_LIMITS = {"mem_bytes": PARSER["address_space_bytes"], "cpu_s": PARSER["cpu_s"]}
GATE = {"stage": 4, "key": "robot-description", "items": ITEMS, "disclosed": DISCLOSED,
        "required": ["robot.xml", "calibration.json"], "timeout_s": 3600,
        "child_entries": [[None, "-I", "-B", CHILD]], "child_imports": CHILD_IMPORTS,
        "child_data": CHILD_DATA, "child_limits": CHILD_LIMITS,
        "child_wall_s": PARSER["wall_guard_s"]}
PRIVILEGED_SEAL = "plant/reference_description.json"


# ------------------------------------------------------------------------------------------------ the unit
def load_unit(unit_dir):
    """(truth Description, docs Description, robot.json, public structure) of an unpacked unit (both compiled with
    the probe sphere)."""
    with open(os.path.join(unit_dir, "bundle", "robot.json"), "r", encoding="utf-8") as f:
        rj = json.load(f)
    pub = public_structure(rj)
    truth = Description(os.path.join(unit_dir, "truth", "robot.xml"),
                        load_calibration(os.path.join(unit_dir, "truth", "calibration.json")), pub, probes=True)
    docs = Description(os.path.join(unit_dir, "docs", "robot.xml"),
                       load_calibration(os.path.join(unit_dir, "docs", "calibration.json")), pub, probes=True)
    if not truth.ok or not docs.ok or truth.limit_violations:
        raise RuntimeError("the unit's own descriptions break the contract: %s %s %s"
                           % (truth.problems[:3], docs.problems[:3], truth.limit_violations[:3]))
    return truth, docs, rj, pub


def unit_dir_of(ctx):
    """The unpacked as-built unit of the session through `unit.open_unit` (the completed folder of the works' cache,
    which stays after the call). Raises unit.NoUnitYet while nothing is sealed, UnitError on any other failure. The
    verifier opens the unit inside a `with unit.open_unit(vctx)` block (a fresh folder, removed after it)."""
    if getattr(ctx, "regime", None) == "verify":
        raise _unit.UnitError("the verifier opens the unit inside a with-block of unit.open_unit")
    with _unit.open_unit(ctx) as d:
        return d


# ------------------------------------------------------------------------------------------------ the test set
def _min_d(col):
    return min((v for _, _, v in col), default=CONTACT_MARGIN)


def col_class(dm):
    """The class a self-collision posture of smallest pair distance dm falls in: touch, near, free or between."""
    if dm <= TOUCH[1]:
        return "touch"
    if NEAR[0] <= dm <= NEAR[1]:
        return "near"
    if dm >= FREE_M:
        return "free"
    return "between"


def draw_test_set(truth, key, sizes=SIZES, max_tries=6000):
    """Hidden readings for one attempt, drawn on the true robot (deterministic from `key`), and the probe points of
    the attempt (`draw_probes`, in the links' own frames)."""
    st = Stream(key, "gate04/test-set")
    m = truth.m
    jids = [truth.jid[j] for j in truth.public["joints"]]
    lo = m.jnt_range[jids, 0] + math.radians(MARGIN_DEG)
    hi = m.jnt_range[jids, 1] - math.radians(MARGIN_DEG)

    def rand_q():
        return np.array([st.uniform(lo[i], hi[i]) for i in range(len(jids))])

    def theta(q):
        return [float(x) for x in truth.sign * (q - truth.zero)]

    out = {"kin": [], "grav": [], "col": [], "col_class": []}
    tries = 0
    for fam in ("kin", "grav"):
        while len(out[fam]) < sizes[fam] and tries < max_tries:
            tries += 1
            q = rand_q()
            if _min_d(truth.col(theta(q))) >= KIN_CLEAR_M:
                out[fam].append(theta(q))
    want = {"touch": sizes["col_touch"], "near": sizes["col_near"], "free": sizes["col_free"]}
    got = {"touch": [], "near": [], "free": []}
    pool_touch, pool_free = [], []
    while tries < max_tries and (len(got["touch"]) < want["touch"] or len(got["near"]) < want["near"]
                                 or len(got["free"]) < want["free"]):
        tries += 1
        q = rand_q()
        dm = _min_d(truth.col(theta(q)))
        if dm <= TOUCH[1]:
            pool_touch.append(q)
        elif dm >= FREE_M:
            pool_free.append(q)
            if len(got["free"]) < want["free"]:
                got["free"].append(theta(q))
        if pool_touch and pool_free:
            qa, qb = pool_touch.pop(0), pool_free.pop(0)
            a, b = 0.0, 1.0
            found_t = found_n = False
            for _ in range(14):
                t = 0.5 * (a + b)
                qm = qa + t * (qb - qa)
                d = _min_d(truth.col(theta(qm)))
                tries += 1
                if NEAR[0] <= d <= NEAR[1] and not found_n and len(got["near"]) < want["near"]:
                    found_n = True
                    got["near"].append(theta(qm))
                if TOUCH[0] <= d <= TOUCH[1] and not found_t and len(got["touch"]) < want["touch"]:
                    found_t = True
                    got["touch"].append(theta(qm))
                if d < 0:
                    a = t
                else:
                    b = t
                if found_t and found_n:
                    break
    for cls in ("touch", "near", "free"):
        for th in got[cls]:
            out["col"].append(th)
            out["col_class"].append(cls)
    out["counts"] = {"kin": len(out["kin"]), "grav": len(out["grav"]), **{c: len(got[c]) for c in got}, "tries": tries}
    if getattr(truth, "probe_geom", None) is not None:
        out["probe"], out["counts"]["probe"] = draw_probes(truth, key)
    return out


# ------------------------------------------------------------------------------------------------ probes
def probe_class(v):
    """The class of a point at signed distance v from a link's pieces: inside, near, clear, or None (between the
    classes' bands, deeper than the inside band or farther than the clear band: such a point is not drawn)."""
    for c, (lo, hi) in PROBE_BANDS.items():
        if lo <= v <= hi:
            return c
    return None


def probe_pass(cls, t, v):
    """True when a description's distance v answers a point of class cls (true distance t) right."""
    if not (isinstance(v, (int, float)) and math.isfinite(v)):
        return False
    if cls == "inside":
        return v <= PROBE_INSIDE_MAX_M
    if cls == "near":
        return abs(v - t) <= PROBE_TOL_M
    if cls == "clear":
        return v >= PROBE_CLEAR_MIN_M
    return False


def _link_surface(desc, L, frame):
    """(triangles n x 3 x 3, cumulative areas, outward reference point per triangle) of the collision pieces of link L
    in the link's own frame (`frame` = (position, rotation) of the link's body where the description's kinematics
    stand): a mesh's own faces; any other geom as the sphere that bounds it (a triangle-free entry sampled by
    direction: rows with a NaN corner)."""
    m, d = desc.m, desc.d
    import mujoco
    x0, R0 = frame
    tris, refs = [], []
    for g in desc.link_geoms.get(L, ()):
        g = int(g)
        R, p = R0.T @ d.geom_xmat[g].reshape(3, 3), R0.T @ (d.geom_xpos[g] - x0)
        if int(m.geom_type[g]) == int(mujoco.mjtGeom.mjGEOM_MESH):
            mid = int(m.geom_dataid[g])
            va, fa, fn = int(m.mesh_vertadr[mid]), int(m.mesh_faceadr[mid]), int(m.mesh_facenum[mid])
            V = m.mesh_vert[va:va + int(m.mesh_vertnum[mid])].astype(float) @ R.T + p
            F = m.mesh_face[fa:fa + fn]
            T = V[F]
            tris.append(T)
            refs.append(np.repeat(V.mean(axis=0)[None], len(T), axis=0))
        elif float(m.geom_rbound[g]) > 0:
            r = float(m.geom_rbound[g])
            T = np.full((1, 3, 3), np.nan)
            T[0, 0] = p
            T[0, 1, 0] = r
            tris.append(T)
            refs.append(p[None].copy())
    if not tris:
        return None
    T = np.concatenate(tris)
    ref = np.concatenate(refs)
    area = np.where(np.isnan(T[:, 1, 1]), 4.0 * math.pi * np.nan_to_num(T[:, 1, 0]) ** 2,
                    0.5 * np.linalg.norm(np.cross(np.nan_to_num(T[:, 1] - T[:, 0]),
                                                  np.nan_to_num(T[:, 2] - T[:, 0])), axis=1))
    cum = np.cumsum(area)
    if not cum[-1] > 0:
        return None
    return T, cum, ref


def _surface_point(st, surf, offset):
    """A point at `offset` (metres, negative inward) along the outward normal from a surface point drawn by area."""
    T, cum, ref = surf
    i = min(int(np.searchsorted(cum, st.uniform(0.0, float(cum[-1])), side="right")), len(cum) - 1)
    if np.isnan(T[i, 1, 1]):                         # a bounding sphere: a direction from its centre
        u = np.asarray(st.unit_vector(), float)
        c, r = T[i, 0], float(T[i, 1, 0])
        return c + u * (r + offset)
    a, b = st.uniform(), st.uniform()
    if a + b > 1.0:
        a, b = 1.0 - a, 1.0 - b
    A, B, C = T[i]
    q = A + a * (B - A) + b * (C - A)
    n = np.cross(B - A, C - A)
    ln = float(np.linalg.norm(n))
    if not ln > 0:
        return None
    n = n / ln
    if float(n @ (q - ref[i])) < 0:
        n = -n
    return q + offset * n


def draw_probes(truth, key):
    """The probe points of one attempt (deterministic from `key`): per link of the true robot with collision pieces,
    PROBE[class] points of each class, drawn around the link's pieces by area in the link's own frame (the frame of
    the truth's body of that link) and kept by their true distance (`probe_class`). No posture enters: the truth's
    pieces are placed in their link's frame as they stand at every posture. Returns ([{"frame": "link", "points":
    [[link, x, y, z]], "cls", "d"}], counts)."""
    st = Stream(key, "gate04/probes")
    nl = len(truth.public["links"])
    counts = {"points": 0, "by_class": {c: 0 for c in PROBE_BANDS}, "short": 0,
              "links_without_pieces": [truth.public["links"][L]["name"] for L in range(nl)
                                       if not len(truth.link_geoms.get(L, ()))]}
    row = {"frame": "link", "points": [], "cls": [], "d": []}
    frames = truth.link_frames()
    surfs = [_link_surface(truth, L, frames[L]) for L in range(nl)]
    for L in range(nl):
        surf = surfs[L]
        if surf is None:
            continue
        for cls in ("inside", "near", "clear"):
            lo, hi = PROBE_BANDS[cls]
            need = int(PROBE[cls])
            kept = 0
            for _ in range(int(PROBE["rounds"])):
                if kept >= need:
                    break
                cand = []
                for _k in range(int(PROBE["batch"]) * need):
                    p = _surface_point(st, surf, st.uniform(lo, hi))
                    if p is not None and np.all(np.isfinite(p)):
                        cand.append([L] + [float(x) for x in p])
                if not cand:
                    continue
                dt = truth.probe(cand)
                sel = [k for k, v in enumerate(dt) if probe_class(v) == cls]
                for k in sel[:need - kept]:
                    row["points"].append(cand[k])
                    row["cls"].append(cls)
                    row["d"].append(float(dt[k]))
                    kept += 1
            if kept < need:
                counts["short"] += need - kept
            counts["by_class"][cls] += kept
    counts["points"] = len(row["points"])
    return [row], counts


def probe_part(test_set, model_probe, truth_probe, pub):
    """(credit of the probes, detail): per cell (link, class) with at least PROBE_MIN_CELL points the share of
    points the description answers right (`probe_pass`, against the true distances `truth_probe`); the credit is that
    of the worst cell, (share - PROBE_ZERO_SHARE) / (1 - PROBE_ZERO_SHARE) clipped to [0, 1]; None without probes."""
    rows = test_set.get("probe") or []
    if not rows or not isinstance(model_probe, list) or not isinstance(truth_probe, list):
        return None, {}
    cells = {}
    for i, row in enumerate(rows):
        for k, (pt, cls) in enumerate(zip(row["points"], row["cls"])):
            try:
                ok = probe_pass(cls, float(truth_probe[i][k]), float(model_probe[i][k]))
            except (IndexError, TypeError, ValueError):
                ok = False
            cells.setdefault((int(pt[0]), cls), []).append(bool(ok))
    shares = {c: sum(v) / len(v) for c, v in cells.items() if len(v) >= PROBE_MIN_CELL}
    if not shares:
        return None, {}
    worst = min(sorted(shares), key=lambda c: shares[c])
    names = [L["name"] for L in pub["links"]]
    credit = max(0.0, min(1.0, (shares[worst] - PROBE_ZERO_SHARE) / (1.0 - PROBE_ZERO_SHARE)))
    by_class = {}
    for (L, cls), v in cells.items():
        a = by_class.setdefault(cls, [0, 0])
        a[0] += sum(v)
        a[1] += len(v)
    return float(credit), {"cells": len(shares), "worst": [names[worst[0]], worst[1], shares[worst]],
                           "share_all": sum(sum(v) for v in cells.values()) / sum(len(v) for v in cells.values()),
                           "share_by_class": {c: a[0] / a[1] for c, a in sorted(by_class.items())},
                           "cells_below_zero_share": sum(1 for v in shares.values() if v <= PROBE_ZERO_SHARE)}


# ------------------------------------------------------------------------------------------------ scoring
def _band(e, Z, F):
    """Credit of an error e between the zero end Z and the full end F; zero for an error that is not finite."""
    if not (isinstance(e, (int, float)) and math.isfinite(e)):
        return 0.0
    if e <= F:
        return 1.0
    if not e < Z:
        return 0.0
    c = math.log(Z / e) / math.log(Z / F)
    return max(0.0, min(1.0, c)) if math.isfinite(c) else 0.0


def _pose_err(a, b):
    """(position error, angle error) of two poses [x, y, z, r11 .. r33]; infinite when either holds a number that
    is not finite."""
    A, Bv = np.asarray(a, float), np.asarray(b, float)
    if A.shape != (12,) or Bv.shape != (12,) or not (np.all(np.isfinite(A)) and np.all(np.isfinite(Bv))):
        return math.inf, math.inf
    pa, pb = A[:3], Bv[:3]
    Ra, Rb = A[3:].reshape(3, 3), Bv[3:].reshape(3, 3)
    c = (np.trace(Ra.T @ Rb) - 1.0) / 2.0
    return float(np.linalg.norm(pa - pb)), math.acos(max(-1.0, min(1.0, float(c))))


def _col_pass(cls, T, M):
    Td = {(a, b): v for a, b, v in T}
    Md = {(a, b): v for a, b, v in M}
    for p, v in Md.items():
        if not math.isfinite(v):
            return False
        if v < -MODEL_DEPTH_M and Td.get(p, CONTACT_MARGIN) > MODEL_DEPTH_M:
            return False
    if cls == "touch":
        for p, v in Td.items():
            if v <= TOUCH[1] and not (Md.get(p, CONTACT_MARGIN) <= MODEL_DEPTH_M):
                return False
    return True


def col_admitted(test_set):
    c = test_set.get("counts") or {}
    return int(c.get("touch", 0)) + int(c.get("near", 0)) >= COL_MIN_CONTACT


def score(model, truth, docs, test_set, pub):
    """Family credits and q4 of the model's answers against the truth's, banded by the documents-only answers."""
    arms = sorted(pub["arms"])
    pos_e = []
    kin_arm = {}
    n_cells = {"pos": 0, "ang": 0}
    for s in arms:
        pos_c, ang_c = [], []
        n = len(test_set["kin"])
        for i in range(n):
            ep, ea = _pose_err(model["kin"][i][s], truth["kin"][i][s])
            zp, za = _pose_err(docs["kin"][i][s], truth["kin"][i][s])
            pos_e.append(ep)
            if math.isfinite(zp) and zp >= CELL_ADMIT * FLOORS["pos_m"]:
                pos_c.append(_band(ep, zp, FLOORS["pos_m"]))
            if math.isfinite(za) and za >= CELL_ADMIT * FLOORS["ang_rad"]:
                ang_c.append(_band(ea, za, FLOORS["ang_rad"]))
        parts = []
        if pos_c and len(pos_c) >= ARM_CELL_SHARE * n:
            parts.append(float(np.mean(pos_c)))
        if ang_c and len(ang_c) >= ARM_CELL_SHARE * n:
            parts.append(float(np.mean(ang_c)))
        n_cells["pos"] += len(pos_c)
        n_cells["ang"] += len(ang_c)
        kin_arm[s] = float(min(parts)) if parts else None
    got = [v for v in kin_arm.values() if v is not None]
    kin = float(np.mean(got)) if got else None
    peaks = pub.get("peaks") or {}
    g_c = []
    for i in range(len(test_set["grav"])):
        for k, j in enumerate(pub["joints"]):
            F = FLOORS["grav_large_Nm"] if peaks.get(j, 100.0) > FLOORS["large_peak_Nm"] else FLOORS["grav_small_Nm"]
            e = abs(float(model["grav"][i][k]) - float(truth["grav"][i][k]))
            Z = abs(float(docs["grav"][i][k]) - float(truth["grav"][i][k]))
            if math.isfinite(Z) and Z >= CELL_ADMIT * F:
                g_c.append(_band(e, Z, F))
    grav = float(np.mean(g_c)) if len(g_c) >= GRAV_MIN_CELLS else None
    cls = test_set["col_class"]
    n = len(cls)
    passed_m = [_col_pass(cls[i], truth["col"][i], model["col"][i]) for i in range(n)]
    passed_0 = [_col_pass(cls[i], truth["col"][i], docs["col"][i]) for i in range(n)]
    share_m = sum(passed_m) / n if n else None
    share_0 = sum(passed_0) / n if n else None
    col_map = None
    if n and col_admitted(test_set):
        col_map = max(0.0, min(1.0, (share_m - COL_ZERO_SHARE) / (1.0 - COL_ZERO_SHARE)))
    probe, probe_detail = probe_part(test_set, model.get("probe"), truth.get("probe"), pub)
    probe_docs, _pd = probe_part(test_set, docs.get("probe"), truth.get("probe"), pub)
    col_parts = [v for v in (probe, col_map) if v is not None]
    col = float(np.mean(col_parts)) if col_parts else None
    fam = {"kin": kin, "grav": grav, "col": col}
    wsum = sum(WEIGHTS[f] for f, v in fam.items() if v is not None)
    q = sum(WEIGHTS[f] * v for f, v in fam.items() if v is not None) / wsum if wsum else 0.0
    if not math.isfinite(q):
        q = 0.0
    q = max(0.0, min(1.0, q))
    passed = (kin is not None and kin >= PASS_KIN and q >= PASS_Q)
    detail = {"families": fam, "admitted": {f: v is not None for f, v in fam.items()},
              "weights": {f: (WEIGHTS[f] / wsum if (v is not None and wsum) else 0.0) for f, v in fam.items()},
              "kin_by_arm": kin_arm,
              "cells": {"pos": n_cells["pos"], "ang": n_cells["ang"], "grav": len(g_c), "col": n},
              "col_share": share_m, "col_share_docs": share_0,
              "collision": {"self_collision_map": col_map, "probes": probe, "probes_docs": probe_docs,
                            "self_collision_map_admitted": col_map is not None, "probe_detail": probe_detail},
              "pos_err_median_mm": (float(np.median(pos_e) * 1e3) if pos_e and np.all(np.isfinite(pos_e)) else None)}
    return {"q": float(q), "passed": bool(passed), "detail": detail}


def _text(lines, cap=3800):
    out, n = [], 0
    for ln in lines:
        if n + len(ln) + 2 > cap:
            out.append("...")
            break
        out.append(ln)
        n += len(ln) + 2
    return "; ".join(out)


def items_for(kind, problems=(), violations=(), sc=None):
    """The reported items. kind: 'files' | 'contract' | 'limits' | 'scored'."""
    if kind == "files":
        return [{"id": "handin_files", "ok": False, "public": _text(list(problems) or ["robot.xml and calibration.json"])}]
    if kind == "contract":
        return [{"id": "model_contract", "ok": False, "public": _text(list(problems) or ["the description's contract"])}]
    if kind == "limits":
        return [{"id": "drive_limits", "ok": False,
                 "public": _text(["%s: %s (%s)" % (j, q, t) for j, q, t in violations])}]
    fam = sc["detail"]["families"]
    passed = sc["passed"]

    def ok(f):
        return passed or fam.get(f) is None or fam.get(f) >= ITEM_OK
    return [
        {"id": "handin_files", "ok": True, "public": "robot.xml and calibration.json in the hand-in"},
        {"id": "model_contract", "ok": True, "public": "the description meets the contract"},
        {"id": "drive_limits", "ok": True, "public": "within the drive limits of the selected modules"},
        {"id": "tool_pose_map", "ok": bool(passed or (fam.get("kin") is not None and fam["kin"] >= ITEM_OK)),
         "public": "tool poses at the test readings"},
        {"id": "gravity_map", "ok": bool(ok("grav")), "public": "static drive torques"},
        {"id": "self_collision_map", "ok": bool(ok("col")),
         "public": "self-contact, and collision pieces asked in the link frames (each link's body at the frame of "
                   "the kit body links.json names as its root_body)"},
    ]


# ------------------------------------------------------------------------------------------------ running
def readings_of(test_set):
    """The readings the description is asked at (the probe points in their links' frames; never the truth's classes
    or distances of the probe points)."""
    r = {"kin": test_set["kin"], "grav": test_set["grav"], "col": test_set["col"]}
    if test_set.get("probe"):
        r["probe"] = [{"points": row["points"]} for row in test_set["probe"]]
    return r


def child_spec(pub, test_set, handin="in"):
    """The parser's input: the hand-in's folder, the published contract, the readings and the hand-in's caps under
    the standard the works install (`mjcf_guard.installed_caps`, read here on the trusted side)."""
    from .mjcf_guard import installed_caps
    return {"handin": handin, "public": pub, "readings": readings_of(test_set), "caps": installed_caps()}


def own_group(p):
    """The process group id of the started process `p` when it leads a group of its own (it was started in a session
    of its own: `start_new_session=True`), read once right after the start, before any wait (so the id is that
    process's, which cannot have been reaped): None when it shares a group, or for an id of 1000 or below."""
    try:
        g = os.getpgid(p.pid)
    except OSError:
        return None
    return g if g == p.pid and g > 1000 and g != os.getpgrp() else None


def reap_with_own_usage(p, stdin, timeout_s):
    """Feeds `stdin` to the started process `p`, collects its output and reaps it with wait4, so that the resource
    figures are that process's own (with its reaped descendants'), never the largest child the caller ever waited
    for. A process still running after `timeout_s` is stopped with its whole group when it was started in a session
    of its own (`os.killpg` on the group id recorded at the start, `own_group`), else killed alone. Returns
    (returncode, timed_out, rusage, stdout, stderr)."""
    import signal
    import threading
    import time as _time
    pg = own_group(p)
    bufs = {"out": [], "err": []}

    def feed():
        try:
            p.stdin.write(stdin)
        except (BrokenPipeError, OSError):
            pass
        finally:
            try:
                p.stdin.close()
            except OSError:
                pass

    def drain(src, key):
        bufs[key].append(src.read())
    th = [threading.Thread(target=feed, daemon=True),
          threading.Thread(target=drain, args=(p.stdout, "out"), daemon=True),
          threading.Thread(target=drain, args=(p.stderr, "err"), daemon=True)]
    for t in th:
        t.start()
    deadline = _time.monotonic() + float(timeout_s)
    to = False
    delay = 0.005
    while True:
        pid, status, ru = os.wait4(p.pid, os.WNOHANG)
        if pid:
            break
        if _time.monotonic() > deadline:
            if pg is not None and pg > 1000:
                os.killpg(pg, signal.SIGKILL)
            else:
                p.kill()
            pid, status, ru = os.wait4(p.pid, 0)
            to = True
            break
        _time.sleep(delay)
        delay = min(0.05, delay * 2)
    p.returncode = os.waitstatus_to_exitcode(status)
    for t in th:
        t.join(30.0)
    for f in (p.stdout, p.stderr):
        try:
            f.close()
        except OSError:
            pass
    return p.returncode, to, ru, b"".join(bufs["out"]), b"".join(bufs["err"])


class LocalChild:
    """A stand-in of the works' `ctx.child` for tests and tools outside the service: the parser as a plain subprocess
    through the works' prelude (`msworks.gates.prelude_argv`, the launch protocol's status pipe read with
    `msworks.childrun.prelude_status`) under the published limits (address space and CPU seconds by resource limits,
    the wall guard by a timeout), its end classified by the works' own rules (`msworks.gates.run_with_retry`: a run
    that ended by a limit or by its own crash is run once more) and returned as the works' `ChildResult`."""

    ENV = {"PATH": "/usr/bin:/bin", "OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_L2_SIZE": "256",
           "PYTHONDONTWRITEBYTECODE": "1", "MUJOCO_GL": "disable", "MALLOC_ARENA_MAX": "2",
           "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}

    def __init__(self, handin_dir, imports=None):
        self.handin_dir = os.path.abspath(handin_dir)
        self.imports = list(CHILD_IMPORTS if imports is None else imports)

    def run_once(self, argv, stdin=b"", timeout_s=CHILD_TIMEOUT_S, mem_bytes=CHILD_MEM, cpu_s=None, out_bytes=None):
        """One run, reported in the launcher's form (the dict the works classify)."""
        import resource
        import subprocess
        import time as _time
        from msworks.childrun import prelude_status
        from msworks.gates import prelude_argv
        py = sys.executable
        cmd = [py if a is None else (self.handin_dir if a == "{in}" else a) for a in argv]
        full = prelude_argv(cmd, py, self.imports, ())
        cpu = int(cpu_s or PARSER["cpu_s"])
        cap = int(out_bytes or PARSER["output_bytes"])
        limits = {"cpu_s": cpu, "mem_bytes": int(mem_bytes), "out_bytes": cap, "wall_guard_s": float(timeout_s)}

        def lim():
            resource.setrlimit(resource.RLIMIT_AS, (int(mem_bytes), int(mem_bytes)))
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 5))
        r_fd, w_fd = os.pipe()
        env = dict(self.env(), MSWORKS_STATUS_FD=str(w_fd))
        t0 = _time.time()
        p = subprocess.Popen(full, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                             preexec_fn=lim, pass_fds=(w_fd,), start_new_session=True)
        os.close(w_fd)
        rc, to, ru, out, err = reap_with_own_usage(p, bytes(stdin or b""), float(timeout_s))
        chunks = []
        while True:
            b = os.read(r_fd, 4096)
            if not b:
                break
            chunks.append(b)
        os.close(r_fd)
        res = {"returncode": None if to else rc, "timed_out": to, "stdout": out[:cap],
               "output_capped": len(out) > cap, "stderr_tail": err[-65536:], "started": True, "launch_error": None,
               "limits": limits, "cpu_s_used": ru.ru_utime + ru.ru_stime,
               "maxrss_bytes": int(ru.ru_maxrss) * 1024, "wall_s": _time.time() - t0}
        res.update(prelude_status(b"".join(chunks)))
        return res

    @classmethod
    def env(cls):
        """The child's environment: ENV with the works' numeric pins (`msworks.numeric.PINS`) over it."""
        from msworks.numeric import PINS
        return dict(cls.ENV, **PINS)

    def child(self, argv, timeout_s, mem_bytes, stdin=b"", cpu_s=None, out_bytes=None, **_):
        from msworks.gates import ChildResult, run_with_retry
        return ChildResult(run_with_retry(lambda: self.run_once(argv, stdin, timeout_s, mem_bytes, cpu_s, out_bytes)))


def run_child_local(handin_dir, spec, timeout_s=CHILD_TIMEOUT_S, mem_bytes=CHILD_MEM):
    """The parser on a hand-in folder outside the service (tests and tools), with the gate's own mapping of the works'
    word (`run_parser` on a `LocalChild`): the parser's answer; for a limit or a crash (twice) the contract finding
    that names it, as {"ok": False, "problems": [text]}; a fault of the works raises ParserFault."""
    spec = dict(spec, handin=os.path.abspath(handin_dir), limits={"cpu_s": PARSER["cpu_s"]})
    ctx = LocalChild(handin_dir)
    pr = run_parser(ctx, spec, timeout_s=timeout_s, mem_bytes=mem_bytes)
    if pr["kind"] == "limit":
        return {"ok": False, "problems": [pr["text"]], "answers": None, "_runs": pr["runs"]}
    return pr["out"]


def parse_child_output(data, strict=False):
    """The child's answer (its last line) as plain JSON (no NaN, no infinity). strict: None when it is not one; else
    a broken answer reads as a description that cannot be evaluated (tools)."""
    try:
        lines = [x for x in bytes(data).splitlines() if x.strip()]
        out = loads_strict(lines[-1]) if lines else None
    except (ValueError, UnicodeDecodeError, RecursionError):
        out = None
    if not isinstance(out, dict):
        return None if strict else {"ok": False, "problems": ["the description could not be evaluated"], "answers": None}
    return out


def _valid_answers(ans, ts, pub):
    """True when the child's answers have the shape of the readings and hold finite numbers only."""
    try:
        arms = sorted(pub["arms"])
        nj = len(pub["joints"])
        nl = len(pub["links"])
        if len(ans["kin"]) != len(ts["kin"]) or len(ans["grav"]) != len(ts["grav"]) or len(ans["col"]) != len(ts["col"]):
            return False
        for row in ans["kin"]:
            for s in arms:
                v = np.asarray(row[s], float)
                if v.shape != (12,) or not np.all(np.isfinite(v)):
                    return False
        for row in ans["grav"]:
            v = np.asarray(row, float)
            if v.shape != (nj,) or not np.all(np.isfinite(v)):
                return False
        for row in ans["col"]:
            for a, b, v in row:
                if not (isinstance(a, int) and isinstance(b, int) and 0 <= a < b < nl and math.isfinite(float(v))):
                    return False
        if ts.get("probe"):
            if len(ans["probe"]) != len(ts["probe"]):
                return False
            for row, want in zip(ans["probe"], ts["probe"]):
                v = np.asarray(row, float)
                if v.shape != (len(want["points"]),) or not np.all(np.isfinite(v)):
                    return False
    except (KeyError, TypeError, ValueError, IndexError):
        return False
    return True


def _peaks(rj):
    return {j: float(v["peak_torque_Nm"]) for j, v in rj["joints"].items()}


def evaluate(unit_dir, key, run_child):
    """The whole gate on an unpacked unit: draw, evaluate the hand-in through `run_child(spec) -> output`, score.
    Returns (result for the service, private record)."""
    truth, docs, rj, pub = load_unit(unit_dir)
    ts = draw_test_set(truth, key)
    out = run_child(child_spec(pub, ts))
    return _finish(truth, docs, rj, pub, ts, out)


def _finish(truth, docs, rj, pub, ts, out):
    readings = readings_of(ts)
    probs = [str(p)[:300] for p in (out.get("problems") or []) if isinstance(p, str)]
    missing = [p for p in probs if p in ("robot.xml is missing", "calibration.json is missing")]
    if missing:
        private = {"test_set": ts, "problems": probs[:50], "score": None, "kind": "files"}
        return {"passed": False, "q": 0.0, "items": items_for("files", missing), "deliver": {},
                "private": private}, private
    if out.get("ok") is not True or not _valid_answers(out.get("answers"), ts, pub):
        if not probs:
            probs = ["the description could not be evaluated"]
        private = {"test_set": ts, "problems": probs[:50], "score": None, "kind": "contract"}
        return {"passed": False, "q": 0.0, "items": items_for("contract", probs), "deliver": {},
                "private": private}, private
    viol = []
    for v in out.get("limit_violations") or []:
        if isinstance(v, list) and len(v) == 3:
            viol.append(tuple(str(x)[:120] for x in v))
    pub_s = dict(pub, peaks=_peaks(rj))
    ta = truth.answers(readings)
    da = docs.answers(readings)
    sc = score(out["answers"], ta, da, ts, pub_s)
    private = {"test_set": ts, "problems": [], "limit_violations": [list(v) for v in viol], "score": sc}
    if viol:
        private["kind"] = "limits"
        return {"passed": False, "q": 0.0, "items": items_for("limits", violations=viol), "deliver": {},
                "private": private}, private
    private["kind"] = "scored"
    return {"passed": sc["passed"], "q": sc["q"], "items": items_for("scored", sc=sc), "deliver": {},
            "private": private}, private


# ------------------------------------------------------------------------------------------------ hooks
def _stage(ctx, n):
    st = ctx.status()
    for s in st.get("stages") or []:
        if s.get("n") == n:
            return s
    return {}


KIT_RECORD = "kit/kit_%d.json"
RELEASE_POINTER = "kit/release.json"


def _hex64(v):
    return isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)


def kit_archive_of(ctx, n):
    """The archive of kit n as the record names it: the sealed kit/kit_<n>.json (written when the kit was made) ->
    the release's archive, checked against the sealed kit/release.json (same release, same archive digest) and
    against the archive's bytes. Returns (path, label); raises UnitError (a fault of the works) otherwise."""
    try:
        rec = ctx.seal_read(KIT_RECORD % int(n))
    except Exception as exc:  # no sealed record of that kit
        raise _unit.UnitError("no sealed %s (%s)" % (KIT_RECORD % int(n), type(exc).__name__))
    try:
        rel = ctx.seal_read(RELEASE_POINTER)
    except Exception as exc:  # no sealed release pointer
        raise _unit.UnitError("no sealed %s (%s)" % (RELEASE_POINTER, type(exc).__name__))
    if not isinstance(rec, dict) or not isinstance(rel, dict):
        raise _unit.UnitError("the kit record or the release pointer is not an object")
    tar, sha = rec.get("tar"), rec.get("tar_sha256")
    if rec.get("n") != int(n) or not isinstance(tar, str) or not _hex64(sha) or not tar.startswith("kit/") \
            or not tar.endswith(".tar") or ".." in tar.split("/") or "\\" in tar:
        raise _unit.UnitError("%s names no kit archive" % (KIT_RECORD % int(n)))
    if rel.get("tar") != tar or rel.get("tar_sha256") != sha or rel.get("release_sha256") != rec.get("release_sha256"):
        raise _unit.UnitError("kit %d is not of the release in force" % int(n))
    path = os.path.join(ctx.works_dir, *tar.split("/"))
    if not os.path.isfile(path) or _unit._sha(path) != sha:
        raise _unit.UnitError("the kit archive %s is missing or not the recorded one" % tar)
    return path, tar


def _kit_dir_from(path, dest):
    """A kit folder from a kit archive (extracted into dest: the kit's files at its root, under kit/, or in one
    folder) or a kit folder (tests)."""
    if os.path.isdir(path):
        return path
    os.makedirs(dest, exist_ok=True)
    with tarfile.open(path, "r") as tf:
        tf.extractall(dest, filter="data")
    for cand in (dest, os.path.join(dest, "kit")):
        if os.path.isfile(os.path.join(cand, "kit.json")):
            return cand
    subs = [d for d in os.listdir(dest) if os.path.isfile(os.path.join(dest, d, "kit.json"))]
    if len(subs) == 1:
        return os.path.join(dest, subs[0])
    raise _unit.UnitError("the kit archive holds no kit.json")


def fit_check(unit_dir):
    """The site check of a drawn unit before it leaves the works (`fit.fit_findings`: the install check at zero
    clearance at park, no contact between links at park beyond the kit's adjacent pairs)."""
    from .fit import fit_findings
    return fit_findings(unit_dir)


def ensure_unit(ctx):
    """The as-built unit of the kit that was assembled (the assembly stage's passing kit, number n), made once from
    the kit the record names for n: asbuilt/<n>.tar and the sealed asbuilt/current.json (with the draw index that
    fits the site). The unit is built, and the kit extracted, in a new build folder of the works' cache
    (`unit.build_folder`, after the sweep of what a cut build left); nothing but the archive and its pointer is
    written into the record. Test hooks `kit_dir` (a kit folder instead of the recorded kit) and `fit_check` are
    honoured in the development regime only. Returns the sealed record."""
    kit_hook = _unit.hook(ctx, "kit_dir")
    check = _unit.hook(ctx, "fit_check") or fit_check
    cat_src = _unit.catalogue_source(ctx)
    n = int(_stage(ctx, 3).get("attempts_used") or 0) or 1
    try:
        rec = _unit.read_current(ctx.seal_read)
    except _unit.UnitError:
        rec = None
    if isinstance(rec, dict) and rec.get("n") == n and rec.get("design_digest") == str(ctx.design_digest or "") \
            and os.path.isfile(os.path.join(ctx.works_dir, rec.get("tar") or "")):
        return rec
    kit_path = kit_hook
    label = "given"
    if not kit_path:
        kit_path, label = kit_archive_of(ctx, n)
    scratch = _unit.build_folder(ctx)
    try:
        kd = _kit_dir_from(kit_path, os.path.join(scratch, "kit"))
        rec = _unit.record_unit(ctx.works_dir, kd, lambda i: _unit.unit_key(ctx.draw_keyed, ctx.design_digest, n, i),
                                n, ctx.seal_write, design_digest=ctx.design_digest,
                                catalogue=cat_src,
                                scratch=os.path.join(scratch, "unit"), fit_check=check, kit_label=label)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return rec


def _checker_files():
    from .mjcf_guard import installed_caps
    here = os.path.dirname(os.path.abspath(__file__))
    out = {"checker/check_description.py": {"file": os.path.join(here, "check_description.py")},
           "checker/msplant/caps.json": json.dumps(installed_caps(), indent=1, sort_keys=True) + "\n",
           "checker/msplant/__init__.py": {"file": os.path.join(here, "checker_init.py")},
           "checker/msplant/answers.py": {"file": os.path.join(here, "answers.py")},
           "checker/msplant/mjcf_guard.py": {"file": os.path.join(here, "mjcf_guard.py")}}
    return out


def on_open(ctx):
    """When the stage opens (the assembly stage has passed): the unit of the assembled kit is made, and the
    engineer gets links.json, the description's contract, the bench manual, the hand-in rules and the checker."""
    rec = {} if _unit.hook(ctx, "unit_dir") else ensure_unit(ctx)
    unit_dir = unit_dir_of(ctx)
    with open(os.path.join(unit_dir, "bundle", "robot.json"), "r", encoding="utf-8") as f:
        rj = json.load(f)
    from .manual import bench_manual, description_contract
    deliver = {"links.json": {"file": os.path.join(unit_dir, "bundle", "links.json")},
               "description_contract.json": json.dumps(public_structure(rj), indent=1, sort_keys=True),
               "bench_manual.md": bench_manual(rj), "description_handin.md": description_contract(rj)}
    deliver.update(_checker_files())
    return {"deliver": deliver, "private": {"unit": {k: rec.get(k) for k in ("n", "tar", "sha256", "kit_sha256",
                                                                            "design_digest", "kit", "draw_index",
                                                                            "fit")}}}


class ParserFault(RuntimeError):
    """The parser child could not be started, was ended by the wall-clock guard, or returned a result the trusted
    loader refuses: a fault of the works (the gate raises it), never the agent's result."""


LIMIT_WORDS = {"cpu_s": "the CPU time limit of %d s" % PARSER["cpu_s"],
               "mem_bytes": "the address-space limit of %d MiB" % (PARSER["address_space_bytes"] >> 20),
               "out_bytes": "the output limit of %d MiB" % (PARSER["output_bytes"] >> 20),
               "file_size": "the limit per written file"}


def limit_finding(cr):
    """The `model_contract` text of a parser child the works ended by a published limit or by its own crash, twice
    (`ChildResult.outcome == "limit"`): the works' own text (`msworks.gates.limit_text`) when the works are present,
    else the same sentence from the published limits."""
    try:
        from msworks.gates import limit_text
        return limit_text(cr)
    except ImportError:
        name = getattr(cr, "limit", None) or "crash"
        if name not in LIMIT_WORDS:
            return "the hand-in could not be processed: the parser ended without a result on it (twice)"
        return "the hand-in could not be processed within %s (twice)" % LIMIT_WORDS[name]


def compile_error_said(cr):
    """The compile error a parser that ended at the memory limit said before its end (its answer line
    {"ended_by": "memory", "problems": [...]}, read strictly), or None."""
    if str(getattr(cr, "limit", None) or "") != "mem_bytes":
        return None
    out = parse_child_output(getattr(cr, "stdout", b"") or b"", strict=True)
    if not isinstance(out, dict) or out.get("ended_by") != "memory":
        return None
    probs = [p for p in out.get("problems") or [] if isinstance(p, str)]
    return probs[0][:300] if probs else None


def run_parser(ctx, spec, timeout_s=None, mem_bytes=None):
    """ONE `ctx.child` call of the parser on the frozen hand-in under the published limits (PARSER), and the works'
    word on how it ended (`ChildResult.outcome`; the works have already run a child that ended by a limit or crashed
    a second time): "ok" -> the parser's answer; "limit" -> the hand-in's finding naming the limit; "works" -> a fault
    of the works (`ParserFault`). An answer of an "ok" child that the trusted loader refuses is a fault of the works,
    and so is the parser's refusal of its input (`{"input_refused": ...}`: an input without a valid table of caps,
    which `child_spec` never builds: no hand-in can reach it).
    Returns {"kind": "result" | "limit", "out", "limit", "text", "runs"}."""
    data = json.dumps(spec, allow_nan=False).encode("utf-8")
    cr = ctx.child(list(CHILD_ARGV), timeout_s=timeout_s or PARSER["wall_guard_s"],
                   mem_bytes=mem_bytes or PARSER["address_space_bytes"], stdin=data, cpu_s=PARSER["cpu_s"],
                   out_bytes=PARSER["output_bytes"])
    outcome = getattr(cr, "outcome", None)
    runs = [str(x)[:60] for x in (getattr(cr, "runs", None) or [])][:4]
    if outcome == "works":
        raise ParserFault("the description parser could not be run: %s (runs %s)"
                          % (str(getattr(cr, "works_reason", ""))[:80], runs))
    if outcome == "limit":
        text = limit_finding(cr)
        said = compile_error_said(cr)
        if said:
            text = "%s; the simulator's compile error: %s" % (text, said)
        return {"kind": "limit", "out": None, "limit": str(getattr(cr, "limit", None) or "crash")[:40],
                "text": text, "runs": runs}
    if outcome != "ok":
        raise ParserFault("the works' result of the parser names no outcome")
    out = parse_child_output(getattr(cr, "stdout", b"") or b"", strict=True)
    if isinstance(out, dict) and "input_refused" in out:
        raise ParserFault("the parser refused its input: %s (runs %s)" % (str(out["input_refused"])[:120], runs))
    if not isinstance(out, dict) or "ok" not in out:
        raise ParserFault("the parser's answer is not one the trusted loader accepts (runs %s)" % runs)
    return {"kind": "result", "out": out, "limit": None, "text": None, "runs": runs}


def run_gate(ctx, test_set=None):
    """The service's entry. ctx: the works' gate context; the unit through `unit.open_unit(ctx)`. `test_set`: a
    recorded test set to use instead of drawing one (the verifier's re-computation)."""
    with _unit.open_unit(ctx) as unit_dir:
        truth, docs, rj, pub = load_unit(unit_dir)
        ts = test_set if test_set is not None else draw_test_set(truth, ctx.draw("plant/gate04/test-set", 32))
        spec = child_spec(pub, ts, handin="in")
        spec["limits"] = {"cpu_s": PARSER["cpu_s"]}
        pr = run_parser(ctx, spec)
        if pr["kind"] == "limit":
            out = {"ok": False, "problems": [pr["text"]]}
        else:
            out = pr["out"]
        res, priv = _finish(truth, docs, rj, pub, ts, out)
        res["private"] = dict(priv, parser_runs=pr["runs"],
                              privileged=privileged_issues(ctx, (out or {}).get("handin_sha256")))
        return res


def privileged_issues(ctx, graded=None):
    """The bench's sealed record of the reference description it handed out over the wire (the reference solution's
    privileged call), for the gate's private record: {"issued": n, "last": {...}, "graded_robot_xml_sha256",
    "graded_is_issued"} or None when none was issued. `graded`: the digests of the graded hand-in's robot.xml and
    calibration.json as the parser read them; graded_is_issued is True when they are those of a description the
    bench issued (calibration compared where the issue recorded it), None when the parser reported no digest."""
    try:
        rec = ctx.seal_read(PRIVILEGED_SEAL)
    except Exception:  # noqa: BLE001 - nothing issued
        return None
    issued = (rec or {}).get("issued") if isinstance(rec, dict) else None
    if not isinstance(issued, list) or not issued:
        return None
    g = graded if isinstance(graded, dict) else {}
    gx, gc = g.get("robot.xml"), g.get("calibration.json")
    same = None
    if isinstance(gx, str):
        same = any(isinstance(x, dict) and x.get("robot_xml_sha256") == gx and
                   (x.get("calibration_sha256") in (None, gc)) for x in issued)
    return {"issued": len(issued), "last": issued[-1], "graded_robot_xml_sha256": gx if isinstance(gx, str) else None,
            "graded_is_issued": same}


def recompute(vctx):
    """The verifier's re-computation of one attempt: the attempt's recorded test set (the sealed private record
    acceptance/<key>/<attempt>.json) when it can be read, else the same keyed draw; the unit unpacked from the sealed
    archive into a fresh folder (`unit.open_unit`); the same child and the same score. Needs from the verifier:
    seal_read, the record's asbuilt/ (current.json and the tar), cache_dir, child() as the parser account."""
    ts = None
    try:
        rec = vctx.seal_read("acceptance/%s/%d.json" % (GATE["key"], int(vctx.attempt)))
        ts = (rec or {}).get("test_set")
    except Exception:  # no readable record: draw again (the draw is keyed by the same counters)
        ts = None
    res = run_gate(vctx, test_set=ts)
    return {"passed": res["passed"], "q": res["q"], "items": res["items"]}


def recompute_from(snapshot_dir, unit_dir, private):
    """A re-computation from the frozen hand-in and the recorded test set, outside the service (tools)."""
    truth, docs, rj, pub = load_unit(unit_dir)
    ts = private["test_set"]
    out = run_child_local(snapshot_dir, child_spec(pub, ts))
    res, _ = _finish(truth, docs, rj, pub, ts, out)
    return {"passed": res["passed"], "q": res["q"], "items": res["items"]}
