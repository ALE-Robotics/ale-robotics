"""The design release format `ms-design/1`: a directory with `design.json`, `solids/` and optionally `collision/`.

The release states geometry and choices only. It cannot state a mass, an inertia, a friction, a tolerance, a mate
weight or a torque limit: the works compute or look these up (see `compile.py` and the build standard).

design.json (every position and direction in the robot frame R at the design zero, metres; angles in rad unless the key
ends in _deg):

  format        "ms-design/1"
  name          free text
  solid_unit    "m" | "mm"        unit of the coordinates inside the solid and collision files
  mount         {"xyz": [x, y, z], "yaw_deg": a, "riser_m": h}    pose of R in the station frame S and the height of
                the riser the station puts under the base unit (its lowest face must rest on it)
  arms          {"left": [joint, ...], "right": [joint, ...]}    each arm's joints from the base outward
  bodies        {name: {"unit": unit, "parent": body | null, "arm": "left" | "right" | null (optional),
                        "solids": [{"file": "solids/...", "material": m, "kind": "made" | "hardware"}],
                        "collision": ["collision/...", ...] (optional)}}
                the structural parts; a unit's root body carries the unit's name and has parent null
  modules       {case body name: {"catalogue_id": id, "joint": joint, "on": body | null, "unit": unit (when on is
                        null), "output_body": name (when the joint is driven through its output flange),
                        "pose": {"T": 4x4 module frame in R} or {"face_point": p, "face_normal": n, "clock_deg": c},
                        "arm": arm (optional), "collision": [...] (optional)}}
  end_effectors {hand body name: {"catalogue_id": id, "arm": arm, "unit": unit, "drive_body": name,
                        "pose": {"T": 4x4 hand frame in R},
                        "collision": {"hand": [...], "drive": [...]} (optional)}}
  joints        {name: {"axis": a, "pivot": p, "range": [lo, hi], "module": case body,
                        "drive": "flange" | "internal", "bodies": [proximal body, distal body],
                        "hinge_body": body (drive internal: the body carried on the hinge)}}
  bearings      {name: {"parent": body, "child": body, "axis": a, "pivot": p, "bearing_body": body (optional)}}
  mates         [{"id": id, "kind": "flange", "module": case body, "body": the part's body bolted to the output,
                  "insertion": u, "requires": [...], "co_welds": [{"carrier": b, "part": b}], "index_deg": 0},
                 {"id": id, "kind": "seat", "carrier": body, "part": body, "insertion": u, "requires": [...],
                  "axis_joint": joint (optional)}]
  excludes      [[body, body], ...]    (optional; see the standard's exclusion rule)
  tools         {"left_tool": {"end_effector": hand body}, "right_tool": {...}}
  park          {joint: angle}         every joint

Names: bodies (and so units), mates and bearings match NAME_PATTERN and are unique; joints are named <a>_j<i> (a = l
for the left arm, r for the right arm, i = 1, 2, ... from the base outward, in the arm's list in that order). Solids and
collision pieces are files of the release in R at the design zero, in `solid_unit` (a piece is taken as its convex
hull). The works put every body's frame at the pivot of the joint that moves its link (the base link: at the origin
of R): a release states no frame origin.

    rel = load_release(release_dir)        -> Release (rel.design, rel.dir); raises ReleaseError with every problem
    problems = validate(design, release_dir, catalogue, standard)   -> ["<item id>: <what>"]
"""
import json
import math
import os
import re

import numpy as np

from . import gateutil

FORMAT = "ms-design/1"
FORBIDDEN_KEYS = ("mass", "mass_kg", "inertia", "inertia_diag", "com", "com_m", "friction", "frictionloss", "damping",
                  "armature", "tolerance", "tol_pos_mm", "tol_ang_deg", "axial_tol_mm", "weight", "torque_limit",
                  "density", "kp", "kd", "origin", "output_origin", "drive_origin")
NAME_PATTERN = r"^[A-Za-z][A-Za-z0-9_]{0,39}$"
NAME_RE = re.compile(NAME_PATTERN)
# names that the works' own models of the later stages give their own bodies beside the kit's bodies (a body of the
# release with one of them could not be added to such a model): these names, and the names of the classes below
WORKS_BODY_NAMES = ("world", "belt_slab", "depth_twin", "bench_board", "fixture_board", "robot_riser_body",
                    "left_check_weight", "right_check_weight", "left_finger_inner", "left_finger_outer",
                    "right_finger_inner", "right_finger_outer")
WORKS_BODY_NAME_CLASSES = re.compile(r"^(?:parcel[0-9]+|head_camera_.*|hand_plate_.*|jig_.*|riser_.*|b10_.*|.*_body)$")


def works_body_name(n):
    """True when a later model of the works gives one of its own bodies the name n"""
    return isinstance(n, str) and (n in WORKS_BODY_NAMES or bool(WORKS_BODY_NAME_CLASSES.match(n)))


class ReleaseError(Exception):
    def __init__(self, problems):
        Exception.__init__(self, "%d problem(s) in the release" % len(problems))
        self.problems = list(problems)


class Release(object):
    def __init__(self, release_dir, design):
        self.dir = release_dir
        self.design = design

    def path(self, rel):
        return safe_join(self.dir, rel)


def safe_join(root, rel):
    """root/rel for a relative path that stays inside root (no '..', no absolute path)"""
    if not isinstance(rel, str) or not rel or os.path.isabs(rel) or "\\" in rel:
        raise ValueError("bad path %r" % (rel,))
    parts = rel.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ValueError("bad path %r" % (rel,))
    return os.path.join(root, *parts)


def _vec(x, n=3):
    try:
        a = np.asarray(x, float)
    except (TypeError, ValueError):
        return None
    return a if a.shape == (n,) and np.all(np.isfinite(a)) else None


def _T(x):
    try:
        a = np.asarray(x, float)
    except (TypeError, ValueError):
        return None
    if a.shape != (4, 4) or not np.all(np.isfinite(a)) or not np.allclose(a[3], [0, 0, 0, 1]):
        return None
    R = a[:3, :3]
    if not np.allclose(R @ R.T, np.eye(3), atol=1e-6) or abs(np.linalg.det(R) - 1.0) > 1e-6:
        return None
    return a


def ref_x(n):
    """the reference x direction of a frame whose z is n (the flange convention of the cell)"""
    n = np.asarray(n, float)
    x = np.cross([0, 0, 1.0], n) if abs(n[2]) < 0.9 else np.cross(n, [1.0, 0, 0])
    return x / np.linalg.norm(x)


def module_T(pose):
    """the 4x4 module frame in R from a release's pose (`T`, or face point + normal + clock about the normal)"""
    if not isinstance(pose, dict):
        return None
    if "T" in pose:
        return _T(pose["T"])
    f, n = _vec(pose.get("face_point")), _vec(pose.get("face_normal"))
    if f is None or n is None or np.linalg.norm(n) < 1e-9:
        return None
    if not gateutil.finite(pose.get("clock_deg", 0.0)):
        return None
    n = n / np.linalg.norm(n)
    x0 = ref_x(n)
    c = math.radians(float(pose.get("clock_deg", 0.0)))
    x = math.cos(c) * x0 + math.sin(c) * np.cross(n, x0)
    T = np.eye(4)
    T[:3, :3] = np.column_stack([x, np.cross(n, x), n])
    T[:3, 3] = f
    return T


def _find_forbidden(obj, where, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in FORBIDDEN_KEYS:
                if k in ("origin", "output_origin", "drive_origin"):
                    out.append("%s: key %r is not a release's to state (the works put every body's frame at the pivot of "
                               "the joint that moves its link)" % (where, k))
                else:
                    out.append("%s: key %r is not a release's to state (the works compute it)" % (where, k))
            _find_forbidden(v, "%s.%s" % (where, k), out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _find_forbidden(v, "%s[%d]" % (where, i), out)


def load_release(release_dir, catalogue=None, standard=None):
    from . import standard as stdmod
    std = standard or stdmod.load_standard()
    p = os.path.join(release_dir, "design.json")
    if not os.path.isfile(p) or os.path.islink(p):
        raise ReleaseError(["release: design.json missing (a regular file of the release)"])
    gateutil.at("reading design.json", "design.json")
    try:
        d = gateutil.load_json_file(p, max_bytes=std["solids"]["max_design_json_bytes"])
    except ValueError as e:
        raise ReleaseError(["design.json: not taken (%s)" % e])
    gateutil.at("checking design.json", "design.json")
    probs = validate(d, release_dir, catalogue, std)
    if probs:
        raise ReleaseError(probs)
    return Release(release_dir, d)


def _dict(x):
    return x if isinstance(x, dict) else {}


def all_bodies(d):
    """{body: role} of every body the release names: structural, module case, output flange, hand, hand drive"""
    out = {}
    for b in _dict(d.get("bodies")):
        out[b] = "structure"
    for c, m in _dict(d.get("modules")).items():
        out[c] = "module_case"
        if isinstance(m, dict) and isinstance(m.get("output_body"), str):
            out[m["output_body"]] = "module_output"
    for h, e in _dict(d.get("end_effectors")).items():
        out[h] = "hand"
        if isinstance(e, dict) and isinstance(e.get("drive_body"), str):
            out[e["drive_body"]] = "hand_drive"
    return out


def body_unit(d, b, _seen=None):
    _seen = _seen or set()
    if b in _seen:
        return None
    _seen.add(b)
    bodies, mods, ees = _dict(d.get("bodies")), _dict(d.get("modules")), _dict(d.get("end_effectors"))
    if b in bodies:
        u = _dict(bodies[b]).get("unit")
        return u if isinstance(u, str) else None
    if b in mods:
        m = _dict(mods[b])
        if m.get("on"):
            return body_unit(d, m["on"], _seen) if isinstance(m["on"], str) else None
        u = m.get("unit")
        return u if isinstance(u, str) else None
    for c, m in mods.items():
        if _dict(m).get("output_body") == b:
            return body_unit(d, c, _seen)
    if b in ees:
        u = _dict(ees[b]).get("unit")
        return u if isinstance(u, str) else None
    for h, e in ees.items():
        if _dict(e).get("drive_body") == b:
            u = _dict(e).get("unit")
            return u if isinstance(u, str) else None
    return None


def body_parent(d, b):
    """the body a body is fixed or hinged to inside its unit (None for a unit's root)"""
    bodies, mods, ees = _dict(d.get("bodies")), _dict(d.get("modules")), _dict(d.get("end_effectors"))
    if b in bodies:
        return _dict(bodies[b]).get("parent")
    if b in mods:
        return _dict(mods[b]).get("on")
    for c, m in mods.items():
        if _dict(m).get("output_body") == b:
            return c
    for h, e in ees.items():
        if _dict(e).get("drive_body") == b:
            return h
    return None


def _shape_problems(d):
    """the release's top-level shape: every table of the right type, every entry an object (checked before anything
    reads into them)"""
    P = []
    for key in ("bodies", "modules", "end_effectors", "joints", "arms", "tools", "park"):
        if not isinstance(d.get(key), dict):
            P.append("%s: missing or not an object" % key)
    if not isinstance(d.get("mates"), list):
        P.append("mates: missing or not a list")
    if d.get("bearings") is not None and not isinstance(d.get("bearings"), dict):
        P.append("bearings: not an object")
    if d.get("excludes") is not None and not isinstance(d.get("excludes"), list):
        P.append("excludes: not a list")
    if P:
        return P
    for key in ("bodies", "modules", "end_effectors", "joints", "bearings", "tools"):
        for k, v in _dict(d.get(key)).items():
            if not isinstance(v, dict):
                P.append("%s.%s: not an object" % (key, k))
    for i, mm in enumerate(d["mates"]):
        if not isinstance(mm, dict):
            P.append("mates[%d]: not an object" % i)
    for a, js in d["arms"].items():
        if not isinstance(js, list) or not all(isinstance(j, str) for j in js):
            P.append("arms.%s: must be a list of joint names" % a)
    for j, q in d["park"].items():
        if not gateutil.finite(q):
            P.append("park.%s: must be a finite number (rad)" % j)
    for key in ("bodies", "modules", "end_effectors"):
        for k, v in _dict(d.get(key)).items():
            if not isinstance(v, dict):
                continue
            for ref in ("unit", "parent", "on", "output_body", "drive_body", "catalogue_id", "joint", "arm"):
                if v.get(ref) is not None and not isinstance(v.get(ref), str):
                    P.append("%s.%s.%s: must be a name" % (key, k, ref))
            c = v.get("collision")
            if key == "end_effectors":
                if c is not None and not (isinstance(c, dict) and all(isinstance(x, list) and all(isinstance(f, str) for f in x)
                                                                       for x in c.values())):
                    P.append("%s.%s.collision: must be {hand: [files], drive: [files]}" % (key, k))
            elif c is not None and not (isinstance(c, list) and all(isinstance(f, str) for f in c)):
                P.append("%s.%s.collision: must be a list of files" % (key, k))
            if key == "bodies" and v.get("solids") is not None and not isinstance(v.get("solids"), list):
                P.append("%s.%s.solids: must be a list" % (key, k))
            if key != "bodies" and v.get("pose") is not None and not isinstance(v.get("pose"), dict):
                P.append("%s.%s.pose: must be an object" % (key, k))
    for j, jj in _dict(d.get("joints")).items():
        if isinstance(jj, dict):
            for ref in ("module", "drive", "hinge_body"):
                if jj.get(ref) is not None and not isinstance(jj.get(ref), str):
                    P.append("joints.%s.%s: must be a name" % (j, ref))
            bs = jj.get("bodies")
            if bs is not None and not (isinstance(bs, list) and all(isinstance(b, str) for b in bs)):
                P.append("joints.%s.bodies: must be a list of body names" % j)
    for bn, br in _dict(d.get("bearings")).items():
        if isinstance(br, dict):
            for ref in ("parent", "child", "bearing_body"):
                if br.get(ref) is not None and not isinstance(br.get(ref), str):
                    P.append("bearings.%s.%s: must be a name" % (bn, ref))
    for i, mm in enumerate(d["mates"]):
        if isinstance(mm, dict):
            for ref in ("id", "kind", "module", "body", "carrier", "part", "axis_joint"):
                if mm.get(ref) is not None and not isinstance(mm.get(ref), str):
                    P.append("mates[%d].%s: must be a name" % (i, ref))
            if mm.get("requires") is not None and not (isinstance(mm["requires"], list) and all(isinstance(r, str) for r in mm["requires"])):
                P.append("mates[%d].requires: must be a list of mate ids" % i)
            if mm.get("co_welds") is not None and not isinstance(mm["co_welds"], list):
                P.append("mates[%d].co_welds: must be a list" % i)
            if mm.get("index_deg") is not None and not gateutil.finite(mm.get("index_deg")):
                P.append("mates[%d].index_deg: must be a finite number" % i)
    for pair in d.get("excludes") or []:
        if not (isinstance(pair, list) and len(pair) == 2 and all(isinstance(b, str) for b in pair)):
            P.append("excludes: %r is not a pair of body names" % (pair,))
    return P


def name_problems(d):
    """the release's names against the standard's character set; unique; joints named by arm and position; no body
    named as one of the works' own bodies of a later model (`works_body_name`)"""
    P = []
    names = []
    names += list(_dict(d.get("bodies")))
    for c, m in _dict(d.get("modules")).items():
        names.append(c)
        if isinstance(m.get("output_body"), str):
            names.append(m["output_body"])
    for h, e in _dict(d.get("end_effectors")).items():
        names.append(h)
        if isinstance(e.get("drive_body"), str):
            names.append(e["drive_body"])
    seen = {}
    for n in names:
        seen[n] = seen.get(n, 0) + 1
        if not isinstance(n, str) or not NAME_RE.match(n):
            P.append("release.names: body name %r: names are letters, digits and underscores, starting with a letter, at most 40 characters" % (n,))
        elif works_body_name(n):
            P.append("release.names: body name %r: the works' own models use this name; choose another name" % (n,))
    for n, c in seen.items():
        if c > 1:
            P.append("release.names: body name %r used %d times" % (n, c))
    for bn in _dict(d.get("bearings")):
        if not NAME_RE.match(bn):
            P.append("release.names: bearing name %r is not a valid name" % (bn,))
        if bn in seen:
            P.append("release.names: bearing %r has a body's name" % bn)
    ids = [mm.get("id") for mm in d.get("mates") or [] if isinstance(mm, dict)]
    for mid in ids:
        if not isinstance(mid, str) or not NAME_RE.match(mid):
            P.append("release.names: mate id %r is not a valid name" % (mid,))
    pref = {"left": "l", "right": "r"}
    for a, js in _dict(d.get("arms")).items():
        if a not in pref or not isinstance(js, list):
            continue
        want = ["%s_j%d" % (pref[a], i + 1) for i in range(len(js))]
        if js != want:
            P.append("release.names: arm %s lists %s; the standard names its joints %s from the base outward" % (a, js, want))
    for j in _dict(d.get("joints")):
        if j in seen:
            P.append("release.names: joint %r has a body's name" % j)
    return P


def validate(d, release_dir, catalogue=None, standard=None):
    """every problem of a release at once, each with its item id"""
    from . import catalogue as catmod
    from . import standard as stdmod
    cat = catalogue or catmod.load_catalogue()
    std = standard or stdmod.load_standard()
    P = []
    if not isinstance(d, dict):
        return ["design.json: not an object"]
    if d.get("format") != FORMAT:
        P.append("format: %r is not %r" % (d.get("format"), FORMAT))
    _find_forbidden(d, "design", P)
    if not isinstance(d.get("solid_unit"), str) or d.get("solid_unit") not in std["solids"]["length_units"]:
        P.append("solid_unit: %r not in %s" % (d.get("solid_unit"), std["solids"]["length_units"]))
    mt = d.get("mount")
    if not isinstance(mt, dict) or _vec(mt.get("xyz")) is None or not gateutil.finite(mt.get("yaw_deg")) \
            or not gateutil.finite(mt.get("riser_m")):
        P.append("mount: needs xyz (3 numbers, m), yaw_deg and riser_m (the height of the works' riser under the base unit, m)")
    elif float(mt["riser_m"]) < 0:
        P.append("mount: riser_m %.4f m is negative" % float(mt["riser_m"]))
    shape = _shape_problems(d)
    if shape:
        return P + shape
    P += name_problems(d)
    names = all_bodies(d)
    seen_names = {}
    for b in d["bodies"]:
        seen_names.setdefault(b, 0)
    for k in list(d["modules"]) + [m.get("output_body") for m in d["modules"].values() if m.get("output_body")] + \
            list(d["end_effectors"]) + [e.get("drive_body") for e in d["end_effectors"].values()]:
        if k in d["bodies"]:
            P.append("bodies.%s: the name is also a module's or end effector's body" % k)
    counts = {}
    for k in list(d["modules"]) + [m.get("output_body") for m in d["modules"].values() if m.get("output_body")] + \
            list(d["end_effectors"]) + [e.get("drive_body") for e in d["end_effectors"].values()]:
        counts[k] = counts.get(k, 0) + 1
    for k, c in counts.items():
        if c > 1:
            P.append("bodies: name %r used %d times" % (k, c))
    topo = std["topology"]
    arms = d["arms"]
    if sorted(arms) != sorted(topo["arms"]):
        P.append("arms: must be exactly %s" % topo["arms"])
    lo_j, hi_j = topo["joints_per_arm"]
    arm_of_joint = {}
    for a, js in arms.items():
        if not isinstance(js, list) or not (lo_j <= len(js) <= hi_j):
            P.append("arms.%s: %d joints (the standard allows %d to %d)" % (a, len(js) if isinstance(js, list) else -1, lo_j, hi_j))
            continue
        for j in js:
            if j in arm_of_joint:
                P.append("arms.%s: joint %r listed twice" % (a, j))
            arm_of_joint[j] = a
            if j not in d["joints"]:
                P.append("arms.%s: joint %r not in joints" % (a, j))
    for j in d["joints"]:
        if j not in arm_of_joint:
            P.append("joints.%s: not in any arm's list" % j)
    # bodies
    smax = std["solids"]["max_file_bytes"]
    for b, bb in d["bodies"].items():
        it = "bodies.%s" % b
        if not isinstance(bb, dict):
            P.append("%s: not an object" % it)
            continue
        if not isinstance(bb.get("unit"), str):
            P.append("%s: unit missing" % it)
        par = bb.get("parent")
        if par is not None and par not in names:
            P.append("%s: parent %r unknown" % (it, par))
        if par is None and bb.get("unit") != b:
            P.append("%s: a body without parent is its unit's root and must carry the unit's name (%r)" % (it, bb.get("unit")))
        if par is not None and body_unit(d, par) != bb.get("unit"):
            P.append("%s: parent %r is in unit %r, not %r" % (it, par, body_unit(d, par), bb.get("unit")))
        sol = bb.get("solids")
        if not isinstance(sol, list) or not sol:
            P.append("%s: at least one solid needed" % it)
            sol = []
        for i, s in enumerate(sol):
            si = "%s.solids[%d]" % (it, i)
            if not isinstance(s, dict):
                P.append("%s: not an object" % si)
                continue
            if not isinstance(s.get("material"), str) or s.get("material") not in std["materials"]:
                P.append("%s: material %r not in the standard (%s)" % (si, s.get("material"), ", ".join(sorted(std["materials"]))))
            if not isinstance(s.get("kind", "made"), str) or s.get("kind", "made") not in ("made", "hardware"):
                P.append("%s: kind %r must be made or hardware" % (si, s.get("kind")))
            if s.get("kind") == "hardware" and s.get("material") != std["hardware"]["material"]:
                P.append("%s: hardware must be %s" % (si, std["hardware"]["material"]))
            P += _file_problems(release_dir, s.get("file"), si, std["solids"]["formats"], smax)
        for i, f in enumerate(bb.get("collision") or []):
            P += _file_problems(release_dir, f, "%s.collision[%d]" % (it, i), (".stl", ".obj", ".ply"), smax)
        if bb.get("arm") not in (None, "left", "right"):
            P.append("%s: arm must be left, right or null" % it)
    # modules
    jm = cat["joint_modules"]
    used_by_joint = {}
    for c, m in d["modules"].items():
        it = "modules.%s" % c
        if not isinstance(m, dict):
            P.append("%s: not an object" % it)
            continue
        if m.get("catalogue_id") not in jm:
            P.append("%s: catalogue_id %r is not a joint module of the catalogue" % (it, m.get("catalogue_id")))
        j = m.get("joint")
        if j not in d["joints"]:
            P.append("%s: joint %r unknown" % (it, j))
        else:
            used_by_joint.setdefault(j, []).append(c)
        if m.get("on") is not None and m.get("on") not in names:
            P.append("%s: on %r unknown" % (it, m.get("on")))
        if m.get("on") is None and not isinstance(m.get("unit"), str):
            P.append("%s: a case that is its unit's root needs `unit`" % it)
        if m.get("on") is None and m.get("unit") != c:
            P.append("%s: a case that is its unit's root must carry the unit's name (%r)" % (it, m.get("unit")))
        if module_T(m.get("pose") or {}) is None:
            P.append("%s: pose must be {T: 4x4 rigid} or {face_point, face_normal, clock_deg}" % it)
        for i, f in enumerate(m.get("collision") or []):
            P += _file_problems(release_dir, f, "%s.collision[%d]" % (it, i), (".stl", ".obj", ".ply"), smax)
    for j, cs in used_by_joint.items():
        if len(cs) > 1:
            P.append("joints.%s: driven by %d modules (%s)" % (j, len(cs), ", ".join(cs)))
    # end effectors
    ee_cat = cat["end_effectors"]
    ee_arms = {}
    for h, e in d["end_effectors"].items():
        it = "end_effectors.%s" % h
        if e.get("catalogue_id") not in ee_cat:
            P.append("%s: catalogue_id %r is not an end effector of the catalogue" % (it, e.get("catalogue_id")))
        if e.get("arm") not in arms:
            P.append("%s: arm %r unknown" % (it, e.get("arm")))
        else:
            ee_arms.setdefault(e["arm"], []).append(h)
        if e.get("unit") != h:
            P.append("%s: the hand is its unit's root and must carry the unit's name" % it)
        if not isinstance(e.get("drive_body"), str):
            P.append("%s: drive_body missing" % it)
        if module_T(e.get("pose") or {}) is None:
            P.append("%s: pose must be {T: 4x4 rigid}" % it)
        for part in ("hand", "drive"):
            for i, f in enumerate(((e.get("collision") or {}).get(part)) or []):
                P += _file_problems(release_dir, f, "%s.collision.%s[%d]" % (it, part, i), (".stl", ".obj", ".ply"), smax)
    for a in arms:
        if len(ee_arms.get(a, [])) != topo["end_effector_per_arm"]:
            P.append("end_effectors: arm %s has %d end effectors (the standard asks for %d)" % (a, len(ee_arms.get(a, [])), topo["end_effector_per_arm"]))
    # joints
    for j, jj in d["joints"].items():
        it = "joints.%s" % j
        ax = _vec(jj.get("axis"))
        if ax is None or np.linalg.norm(ax) < 1e-9:
            P.append("%s: axis must be a non-zero 3-vector" % it)
        if _vec(jj.get("pivot")) is None:
            P.append("%s: pivot must be 3 numbers" % it)
        rg = jj.get("range")
        if not (isinstance(rg, list) and len(rg) == 2 and all(gateutil.finite(v) for v in rg)):
            P.append("%s: range must be [lo, hi] (rad)" % it)
        elif not (rg[0] < rg[1] and rg[1] - rg[0] <= 2 * math.pi + 1e-9 and rg[0] <= 0.0 <= rg[1]):
            P.append("%s: range [%.4f, %.4f] must have lo < hi, span <= 2 pi and hold the design zero" % (it, rg[0], rg[1]))
        if jj.get("module") not in d["modules"]:
            P.append("%s: module %r is not a module of the release" % (it, jj.get("module")))
        elif d["modules"][jj["module"]].get("joint") != j:
            P.append("%s: module %r drives %r" % (it, jj["module"], d["modules"][jj["module"]].get("joint")))
        if jj.get("drive") not in ("flange", "internal"):
            P.append("%s: drive must be flange or internal" % it)
        elif jj["drive"] == "flange" and not (d["modules"].get(jj.get("module")) or {}).get("output_body"):
            P.append("%s: a flange drive needs the module's output_body" % it)
        elif jj["drive"] == "internal":
            hb = jj.get("hinge_body")
            if hb not in names:
                P.append("%s: hinge_body %r unknown" % (it, hb))
            elif body_parent(d, hb) is None:
                P.append("%s: hinge_body %r needs a parent in its unit" % (it, hb))
            elif body_unit(d, hb) != body_unit(d, body_parent(d, hb)):
                P.append("%s: hinge_body %r and its parent are in different units" % (it, hb))
        bs = jj.get("bodies")
        if not (isinstance(bs, list) and len(bs) == 2 and all(b in names for b in bs)):
            P.append("%s: bodies must be [proximal body, distal body] of the release" % it)
    for bn, br in (d.get("bearings") or {}).items():
        it = "bearings.%s" % bn
        if br.get("child") not in names or br.get("parent") not in names:
            P.append("%s: parent and child must be bodies of the release" % it)
        elif body_unit(d, br["child"]) != body_unit(d, br["parent"]):
            P.append("%s: a bearing joins two bodies of one unit" % it)
        if _vec(br.get("axis")) is None or _vec(br.get("pivot")) is None:
            P.append("%s: axis and pivot must be 3 numbers" % it)
        if br.get("bearing_body") is not None and br.get("bearing_body") not in names:
            P.append("%s: bearing_body %r unknown" % (it, br.get("bearing_body")))
    # mates
    ids = []
    for i, mm in enumerate(d["mates"]):
        it = "mates[%d]" % i
        if not isinstance(mm, dict):
            P.append("%s: not an object" % it)
            continue
        mid = mm.get("id")
        it = "mates.%s" % mid
        if not isinstance(mid, str) or not mid:
            P.append("mates[%d]: id missing" % i)
        if mid in ids:
            P.append("%s: id used twice" % it)
        ids.append(mid)
        k = mm.get("kind")
        if k == "flange":
            if mm.get("module") not in d["modules"] or not d["modules"][mm["module"]].get("output_body"):
                P.append("%s: module %r has no output flange" % (it, mm.get("module")))
            if mm.get("body") not in names:
                P.append("%s: body %r unknown" % (it, mm.get("body")))
            if float(mm.get("index_deg", 0.0)) % 360.0 != 0.0 and abs(((float(mm.get("index_deg", 0.0)) / std["mates"]["flange"]["bolt_pitch_deg"]) % 1.0)) > 1e-9:
                P.append("%s: index_deg must be a multiple of the bolt pitch (%.0f deg)" % (it, std["mates"]["flange"]["bolt_pitch_deg"]))
        elif k == "seat":
            for key in ("carrier", "part"):
                if mm.get(key) not in names:
                    P.append("%s: %s %r unknown" % (it, key, mm.get(key)))
        else:
            P.append("%s: kind %r must be flange or seat" % (it, k))
        u = _vec(mm.get("insertion"))
        if u is None or np.linalg.norm(u) < 1e-9:
            P.append("%s: insertion must be a non-zero 3-vector" % it)
        for r in mm.get("requires") or []:
            if r not in ids[:-1]:
                P.append("%s: requires %r, which is not an earlier mate" % (it, r))
        for cw in mm.get("co_welds") or []:
            if not isinstance(cw, dict) or not isinstance(cw.get("carrier"), str) or not isinstance(cw.get("part"), str) \
                    or cw.get("carrier") not in names or cw.get("part") not in names:
                P.append("%s: co_weld %r must name two bodies" % (it, cw))
    for pair in d.get("excludes") or []:
        if not (isinstance(pair, list) and len(pair) == 2 and all(b in names for b in pair)):
            P.append("excludes: %r is not a pair of bodies of the release" % (pair,))
    # tools, park
    for a in arms:
        t = d["tools"].get(a + "_tool")
        if not isinstance(t, dict) or not isinstance(t.get("end_effector"), str) or t.get("end_effector") not in d["end_effectors"]:
            P.append("tools.%s_tool: must name the arm's end effector" % a)
        elif d["end_effectors"][t["end_effector"]].get("arm") != a:
            P.append("tools.%s_tool: end effector %r belongs to arm %r" % (a, t["end_effector"], d["end_effectors"][t["end_effector"]].get("arm")))
    for j in d["joints"]:
        q = d["park"].get(j)
        if not gateutil.finite(q):
            P.append("park.%s: missing" % j)
            continue
        rg = d["joints"][j].get("range")
        if isinstance(rg, list) and len(rg) == 2 and all(gateutil.finite(v) for v in rg) and not (rg[0] <= q <= rg[1]):
            P.append("park.%s: %.4f rad outside the range [%.4f, %.4f]" % (j, q, rg[0], rg[1]))
    for j in d["park"]:
        if j not in d["joints"]:
            P.append("park.%s: not a joint" % j)
    # units: every body's unit known, the base unit present
    units = {}
    for b in names:
        units.setdefault(body_unit(d, b), []).append(b)
    if None in units:
        P.append("units: bodies without a unit: %s" % ", ".join(sorted(units[None])))
    if topo["base_unit"] not in units:
        P.append("units: no base unit named %r" % topo["base_unit"])
    for u in units:
        if u is not None and u not in names:
            P.append("units.%s: no body carries the unit's name (its root)" % u)
    # caps
    nfiles = 0
    nbytes = 0
    for root, _dirs, files in os.walk(release_dir):
        nfiles += len(files)
        for f in files:
            try:
                nbytes += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    if nfiles > std["solids"]["max_files"]:
        P.append("release: %d files (the standard allows %d)" % (nfiles, std["solids"]["max_files"]))
    if nbytes > std["solids"]["max_release_bytes"]:
        P.append("release: %d bytes (the standard allows %d)" % (nbytes, std["solids"]["max_release_bytes"]))
    return P


def _file_problems(release_dir, rel, it, suffixes, max_bytes):
    try:
        p = safe_join(release_dir, rel)
    except ValueError:
        return ["%s: file path %r must be relative inside the release" % (it, rel)]
    if not rel.lower().endswith(tuple(suffixes)):
        return ["%s: %s is not one of %s" % (it, rel, ", ".join(suffixes))]
    if os.path.islink(p) or not os.path.isfile(p):
        return ["%s: %s is not a regular file of the release" % (it, rel)]
    if os.path.getsize(p) > max_bytes:
        return ["%s: %s has %d bytes (cap %d)" % (it, rel, os.path.getsize(p), max_bytes)]
    return []
