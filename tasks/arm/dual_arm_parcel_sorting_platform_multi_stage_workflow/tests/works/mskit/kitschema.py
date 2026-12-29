"""The kit format `ms-kit/1`: loader, defaults and validation.

A kit is a directory: `kit.json`, `meshes/visual/`, `meshes/collision/`, `parts/`. The format is the assembly cell's
earlier kit format (version tag `<name>-kit/2`, which loads unchanged) plus the keys `modules`, `tools`, `park`, `mount`,
`base_footprint`, `links`, `standard` and `chains`. Every key of a compiled kit, its meaning, unit and frame: KIT_FORMAT.md,
shipped with this package.

    kit = load_kit(kit_dir)               # dict, kit["dir"] = kit_dir, defaults of the new keys filled in
    problems = validate_kit(kit)          # [] when the kit is well formed; else ["<item id>: <what>", ...]
    chains(kit) -> {"left": [joint, ...], "right": [...]}   joints of each arm from the base outward
"""
import copy
import json
import math
import os
import re

import numpy as np

FORMAT = "ms-kit/1"
LEGACY_VERSION = re.compile(r"^[a-z0-9]+-kit/2$")
BASE_UNIT = "base"
TOP_KEYS = ("kit_version", "arms", "units", "loose", "bodies", "mates", "order", "joints", "bearings", "joint_links",
            "hinge", "extra_excludes", "arm_mount")
NEW_KEYS = ("modules", "tools", "park", "mount", "standard", "chains")
MATE_KINDS = ("seat", "flange")
# the tool frame of an end effector when a kit does not state one (the palm point of the two grippers of the
# catalogue): 0.170 m out along the hand axis, +z of the tool along -z of the hand frame
DEFAULT_TOOL = {"pos_m": [0.0, 0.0, -0.17], "z_axis": [0.0, 0.0, -1.0], "x_axis": [1.0, 0.0, 0.0]}


def load_kit(kit_dir, fill=True):
    """the kit at `kit_dir` (kit.json read as is; with fill=True the new keys' defaults are added where missing)"""
    with open(os.path.join(kit_dir, "kit.json")) as f:
        kit = json.load(f)
    kit["dir"] = kit_dir
    if fill:
        kit = with_defaults(kit)
    return kit


def _joint_index(name):
    m = re.search(r"(\d+)$", name)
    return int(m.group(1)) if m else 0


def chains(kit):
    """{arm: [joint names from the base outward]}: the kit's `chains` key when present, else the joints of each side
    ordered by walking joint_links from the base unit (ties by the joint name's trailing number)"""
    if kit.get("chains"):
        return {a: list(v) for a, v in kit["chains"].items()}
    out = {}
    jl = kit.get("joint_links", {})
    link_of = _link_tree(kit)
    for arm in kit.get("arms", []):
        js = sorted((j for j, v in kit["joints"].items() if v.get("side") == arm), key=_joint_index)
        pl = {j: link_of.get(jl.get(j, [None, None])[0]) for j in js}
        dl = {j: link_of.get(jl.get(j, [None, None])[1]) for j in js}
        # the chain: start at the joint whose proximal link is no joint's distal link, then follow distal -> proximal
        starts = [j for j in js if pl[j] not in set(dl.values())]
        order = []
        cur = starts[0] if starts else (js[0] if js else None)
        while cur is not None and cur not in order:
            order.append(cur)
            nxt = [j for j in js if j not in order and pl[j] == dl[cur]]
            cur = nxt[0] if nxt else None
        order += [j for j in js if j not in order]
        out[arm] = order
    return out


def _link_tree(kit):
    """{body: the body that names its rigid link} (bodies joined without a joint share one link: the kit's `link` field,
    else the body itself)"""
    return {b: (bb.get("link") or b) for b, bb in kit["bodies"].items()}


def with_defaults(kit):
    """a copy of the kit with the new keys filled in where absent (the conventions of the cell's earlier kits)"""
    k = copy.deepcopy(kit)
    if "chains" not in k:
        k["chains"] = chains(k)
    if "modules" not in k:
        k["modules"] = derive_modules(k)
    if "tools" not in k:
        tools = {}
        for arm, js in k["chains"].items():
            if not js:
                continue
            last = k["joint_links"].get(js[-1], [None, None])[1]
            if last is None:
                continue
            tools[arm + "_tool"] = dict(DEFAULT_TOOL, arm=arm, body=last, end_effector=None)
        k["tools"] = tools
    if "park" not in k:
        k["park"] = {j: 0.0 for j in k["joints"]}
    if "mount" not in k:
        k["mount"] = None
    if "standard" not in k:
        k["standard"] = None
    return k


def derive_modules(kit):
    """the joint modules of a kit that does not list them: every output-flange body (`rotor_of`) with the case it turns
    in (its parent), and every joint whose `motor` has no output body (a module driving a hinge inside its unit)"""
    mods = {}
    have = set()
    for b, bb in kit["bodies"].items():
        if bb.get("rotor_of"):
            j = (bb.get("joint") or {}).get("name")
            mods[bb.get("parent") or b] = {"catalogue_id": bb["rotor_of"], "joint": j, "case_body": bb.get("parent"),
                                           "output_body": b}
            have.add(j)
    for j, v in kit["joints"].items():
        if j not in have and v.get("motor"):
            mods["joint:" + j] = {"catalogue_id": v["motor"], "joint": j, "case_body": None, "output_body": None}
    return mods


def _is_T(x):
    try:
        a = np.asarray(x, float)
    except (TypeError, ValueError):
        return False
    return a.shape == (4, 4) and np.all(np.isfinite(a)) and np.allclose(a[3], [0, 0, 0, 1])


def _is_rot(T, tol=1e-6):
    R = np.asarray(T, float)[:3, :3]
    return np.allclose(R @ R.T, np.eye(3), atol=1e-6) and abs(np.linalg.det(R) - 1.0) < 1e-6


def _vec(x, n=3):
    try:
        a = np.asarray(x, float)
    except (TypeError, ValueError):
        return None
    return a if a.shape == (n,) and np.all(np.isfinite(a)) else None


def validate_kit(kit, check_files=True):
    """every problem of the kit at once: ["<item>: <what>"]; [] = well formed"""
    P = []
    for key in TOP_KEYS:
        if key not in kit:
            P.append("kit: key %r missing" % key)
    if P:
        return P
    if kit["kit_version"] != FORMAT and not LEGACY_VERSION.match(str(kit["kit_version"])):
        P.append("kit_version: %r is neither %s nor an earlier <name>-kit/2" % (kit["kit_version"], FORMAT))
    bodies, units, joints, bearings = kit["bodies"], kit["units"], kit["joints"], kit["bearings"]
    kd = kit.get("dir")
    # units
    if BASE_UNIT not in units:
        P.append("units: no fixed unit named %r" % BASE_UNIT)
    elif units[BASE_UNIT].get("free", True):
        P.append("units.%s: the base unit must be fixed (free false)" % BASE_UNIT)
    if "base" not in bodies:
        P.append("bodies: no body named 'base' (the fixed unit's root)")
    for u, uu in units.items():
        for b in uu.get("bodies", []):
            if b not in bodies:
                P.append("units.%s: body %r not in bodies" % (u, b))
            elif bodies[b].get("unit") != u:
                P.append("units.%s: body %r says unit %r" % (u, b, bodies[b].get("unit")))
        if uu.get("root") not in uu.get("bodies", []):
            P.append("units.%s: root %r not among its bodies" % (u, uu.get("root")))
        if u != uu.get("root"):
            P.append("units.%s: the root body must carry the unit's name (cell rule), found %r" % (u, uu.get("root")))
    free = sorted(u for u, uu in units.items() if uu.get("free"))
    if sorted(kit["loose"]) != free:
        P.append("loose: %s differs from the free units %s" % (sorted(kit["loose"]), free))
    # bodies
    for b, bb in bodies.items():
        it = "bodies.%s" % b
        if bb.get("unit") not in units:
            P.append("%s: unit %r unknown" % (it, bb.get("unit")))
        elif b not in units[bb["unit"]].get("bodies", []):
            P.append("%s: not listed in units.%s.bodies" % (it, bb["unit"]))
        T = bb.get("T_design_arm")
        if not _is_T(T):
            P.append("%s: T_design_arm is not a 4x4 transform" % it)
        elif not np.allclose(np.asarray(T, float)[:3, :3], np.eye(3), atol=1e-9):
            P.append("%s: T_design_arm must be a translation only (every body frame parallel to the robot frame at the design zero)" % it)
        for k in ("mass_kg",):
            if not isinstance(bb.get(k), (int, float)) or bb[k] < 0 or not math.isfinite(bb[k]):
                P.append("%s: %s must be a number >= 0" % (it, k))
        if _vec(bb.get("com_m")) is None:
            P.append("%s: com_m must be 3 numbers" % it)
        if _vec(bb.get("inertia_diag")) is None or np.any(np.asarray(bb.get("inertia_diag", [0, 0, 0]), float) < 0):
            P.append("%s: inertia_diag must be 3 numbers >= 0" % it)
        q = _vec(bb.get("inertia_quat"), 4)
        if q is None or abs(np.linalg.norm(q) - 1.0) > 1e-4:
            P.append("%s: inertia_quat must be a unit quaternion (w x y z)" % it)
        par = bb.get("parent")
        if par is not None and par not in bodies:
            P.append("%s: parent %r unknown" % (it, par))
        if par is not None and par in bodies and bodies[par].get("unit") != bb.get("unit"):
            P.append("%s: parent %r is in another unit" % (it, par))
        js = bb.get("joint")
        if js is not None:
            if par is None:
                P.append("%s: a hinged body needs a parent" % it)
            if js.get("name") not in joints and js.get("name") not in bearings:
                P.append("%s: joint %r is neither in joints nor in bearings" % (it, js.get("name")))
            ax = _vec(js.get("axis"))
            if ax is None or abs(np.linalg.norm(ax) - 1.0) > 1e-3:
                P.append("%s: joint.axis must be a unit vector" % it)
            if _vec(js.get("anchor_arm")) is None:
                P.append("%s: joint.anchor_arm must be 3 numbers" % it)
        if bb.get("rotor_of") is not None:
            d = bb.get("disc")
            if not isinstance(d, dict) or _vec(d.get("centre_m")) is None or _vec(d.get("normal")) is None:
                P.append("%s: an output body needs disc.centre_m and disc.normal" % it)
            if js is None:
                P.append("%s: an output body needs its hinge" % it)
        if check_files and kd:
            for mat, f in (bb.get("visual") or {}).items():
                if not os.path.isfile(os.path.join(kd, f)):
                    P.append("%s: visual file %s missing" % (it, f))
            for f in bb.get("collision") or []:
                if not os.path.isfile(os.path.join(kd, f)):
                    P.append("%s: collision file %s missing" % (it, f))
    # roots: a unit's root has no parent; every other body of the unit has one inside it
    for u, uu in units.items():
        r = uu.get("root")
        if r in bodies and bodies[r].get("parent") is not None:
            P.append("units.%s: root %r has a parent" % (u, r))
        for b in uu.get("bodies", []):
            if b != r and b in bodies and bodies[b].get("parent") is None:
                P.append("units.%s: body %r has no parent (only the root may)" % (u, b))
    # joints, bearings, joint links
    for j, v in list(joints.items()) + list(bearings.items()):
        it = ("joints.%s" if j in joints else "bearings.%s") % j
        ax = _vec(v.get("axis_arm"))
        if ax is None or abs(np.linalg.norm(ax) - 1.0) > 1e-3:
            P.append("%s: axis_arm must be a unit vector" % it)
        if _vec(v.get("anchor_arm")) is None:
            P.append("%s: anchor_arm must be 3 numbers" % it)
        rg = v.get("range")
        if j in joints:
            if not (isinstance(rg, (list, tuple)) and len(rg) == 2 and float(rg[0]) < float(rg[1])):
                P.append("%s: range must be [lo, hi] with lo < hi (rad)" % it)
            hg = v.get("hinge") or kit["hinge"].get(v.get("motor"))
            if not isinstance(hg, dict) or any(k not in hg for k in ("frictionloss", "damping", "armature")):
                P.append("%s: no hinge data (frictionloss, damping, armature) for motor %r" % (it, v.get("motor")))
        hinged = [b for b, bb in bodies.items() if (bb.get("joint") or {}).get("name") == j]
        if len(hinged) != 1:
            P.append("%s: %d bodies carry this hinge (one expected)" % (it, len(hinged)))
    for j, pd in kit["joint_links"].items():
        if j not in joints:
            P.append("joint_links.%s: not a joint" % j)
        if not (isinstance(pd, list) and len(pd) == 2 and all(b in bodies for b in pd)):
            P.append("joint_links.%s: must be [proximal body, distal body] of known bodies" % j)
    for j in joints:
        if j not in kit["joint_links"]:
            P.append("joint_links: joint %r missing" % j)
    # mates and order
    ids = [m.get("id") for m in kit["mates"]]
    if len(set(ids)) != len(ids):
        P.append("mates: ids not unique")
    seen = set()
    for m in kit["mates"]:
        it = "mates.%s" % m.get("id")
        if m.get("kind") not in MATE_KINDS:
            P.append("%s: kind %r not in %s" % (it, m.get("kind"), MATE_KINDS))
        for k in ("carrier", "part"):
            if m.get(k) not in bodies:
                P.append("%s: %s %r unknown" % (it, k, m.get(k)))
        if m.get("part") in bodies and m.get("unit") != bodies[m["part"]].get("unit"):
            P.append("%s: unit %r is not the part's unit" % (it, m.get("unit")))
        if m.get("unit") not in kit["loose"]:
            P.append("%s: the moved unit %r is not loose" % (it, m.get("unit")))
        for k in ("T_part_in_carrier", "frame_in_carrier", "frame_in_part"):
            if not _is_T(m.get(k)):
                P.append("%s: %s is not a 4x4 transform" % (it, k))
        for k in ("tol_pos_mm", "tol_ang_deg", "weight"):
            if not isinstance(m.get(k), (int, float)) or m[k] <= 0:
                P.append("%s: %s must be a number > 0" % (it, k))
        if m.get("kind") == "flange":
            for k in ("rotor", "joint", "bolt_pitch_deg", "axial_tol_mm"):
                if k not in m:
                    P.append("%s: a flange needs %r" % (it, k))
            if m.get("rotor") not in (m.get("carrier"), m.get("part")):
                P.append("%s: rotor %r is neither the carrier nor the part" % (it, m.get("rotor")))
        for r in m.get("requires", []):
            if r not in seen:
                P.append("%s: requires %r, which does not come earlier" % (it, r))
        for cw in m.get("co_welds", []):
            if cw.get("carrier") not in bodies or cw.get("part") not in bodies or not _is_T(cw.get("T_part_in_carrier")):
                P.append("%s: co_weld %r malformed" % (it, cw))
        ins = _vec(m.get("insertion_in_carrier"))
        if ins is not None and abs(np.linalg.norm(ins) - 1.0) > 1e-3:
            P.append("%s: insertion_in_carrier must be a unit vector" % it)
        seen.add(m.get("id"))
    if sorted(kit["order"]) != sorted(ids):
        P.append("order: not a permutation of the mate ids")
    for pair in kit["extra_excludes"]:
        if not (isinstance(pair, list) and len(pair) == 2 and all(b in bodies for b in pair)):
            P.append("extra_excludes: %r is not a pair of known bodies" % (pair,))
    am = kit["arm_mount"]
    if not isinstance(am, dict) or not isinstance(am.get("pedestal_top_m"), (int, float)):
        P.append("arm_mount: pedestal_top_m missing")
    # the new keys (when present)
    for t, tv in (kit.get("tools") or {}).items():
        if tv.get("body") not in bodies:
            P.append("tools.%s: body %r unknown" % (t, tv.get("body")))
        for k in ("pos_m", "z_axis", "x_axis"):
            if _vec(tv.get(k)) is None:
                P.append("tools.%s: %s must be 3 numbers" % (t, k))
    for j, q in (kit.get("park") or {}).items():
        if j not in joints:
            P.append("park.%s: not a joint" % j)
        elif not (float(joints[j]["range"][0]) - 1e-9 <= float(q) <= float(joints[j]["range"][1]) + 1e-9):
            P.append("park.%s: %.4f rad outside the joint's range" % (j, float(q)))
    mt = kit.get("mount")
    if mt is not None:
        if _vec(mt.get("xyz")) is None or not isinstance(mt.get("yaw_deg"), (int, float)):
            P.append("mount: needs xyz (3 numbers, m) and yaw_deg")
    for arm, js in (kit.get("chains") or {}).items():
        for j in js:
            if j not in joints:
                P.append("chains.%s: %r is not a joint" % (arm, j))
    return P


def T_world(kit, mount=None):
    """the robot frame R in the station frame S from `mount` (xyz, yaw_deg) or the kit's own"""
    mt = mount or kit.get("mount")
    T = np.eye(4)
    if not mt:
        return T
    a = math.radians(float(mt["yaw_deg"]))
    T[:3, :3] = [[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]]
    T[:3, 3] = mt["xyz"]
    return T
