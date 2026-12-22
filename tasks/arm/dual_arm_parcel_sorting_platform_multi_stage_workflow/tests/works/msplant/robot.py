"""The robot bundle: the as-built robot as an MJCF model plus its descriptor, and the robot's links.

`build(kit_dir, asbuilt, out_dir, catalogue=None) -> bundle dir` writes
  robot.xml     the true as-built robot (base at R): one MJCF body per kit body, nested along the assembly (units,
                mates, joints); inertials of the as-built bodies; visual and collision geoms from the kit; one hinge
                per joint with the as-built stops, friction, damping and reflected inertia; self-collision between
                links not joined by one joint; tool sites, wrist camera sites and cameras; one actuator per joint
                that carries the drive law (its affine bias is written by `drive.DriveBank` every physics step);
                keyframe `park`.
  robot.json    the descriptor in its one form (format FORMAT, every key of REQUIRED; `load_descriptor` refuses a
                file that lacks one). Downstream code finds every robot part through it, never by a name pattern.
  links.json    the robot's links (format LINKS_FORMAT): each link's name, the kit bodies that form it, the joint
                that moves it and its parent link; the tool sites' links. Public.
  drive.json    the drive of every joint as built (sense, encoder zero, torque scale and offset, the catalogue's
                figures, envelope and protection settings): the hidden half of the drive law.
  asbuilt.json  the draw the bundle was built from.
  meshes/       the kit's mesh files the model reads.

`describe(kit_dir, asbuilt, out_dir)` writes the as-built robot as a DESCRIPTION in the hand-in form of the
robot-description stage (link level: one body per link under the link's name, robot.xml + calibration.json): the
reference description. `documents_only(kit_dir, out_dir)` writes the description an engineer gets from the documents
alone (the design as released, catalogue figures, zero offsets 0), in the same form.
"""
import json
import math
import os
import shutil

import numpy as np

from . import kitread
from .asbuilt import nominal as nominal_asbuilt
from .asbuilt import profile as _profile
from .catalogue import load as load_catalogue_file
from .geom import T_from, fmt, fmtv, inv, quat_from_R, R_from_quat, rot_axis
from .modules import module_specs

FORMAT = "ms-robot/2"
LINKS_FORMAT = "ms-links/1"
TIMESTEP = 0.002
TICK_STEPS = 10
SOLREF_STIFF = (0.004, 1.0)
SOLIMP_FRICTION = (0.9999, 0.9999, 0.001, 0.5, 2.0)
PROTECTIVE_HOLD = {"kp_frac": 0.2, "kd_frac": 0.4}
BASE_LINK = "base_link"
MATERIALS = {"alu": (0.78, 0.79, 0.80, 1.0), "steel": (0.55, 0.56, 0.58, 1.0), "dark": (0.16, 0.16, 0.17, 1.0),
             "plastic": (0.85, 0.85, 0.82, 1.0)}
REQUIRED = ("format", "mount", "base", "joint_order", "joints", "arms", "links", "drive", "protective_hold", "public")
REQUIRED_JOINT = ("actuator", "module", "peak_torque_Nm", "rated_torque_Nm", "no_load_speed_rad_s", "registers",
                  "bits", "sense", "park_rad")
REQUIRED_ARM = ("subtree_root", "joints", "tool_site", "camera", "end_effector")
REQUIRED_EE = ("actuator", "ctrl_open", "ctrl_closed", "pad_geoms", "opening", "collision_geoms")
REQUIRED_BASE = ("subtree_root", "footprint")


class DescriptorError(ValueError):
    pass


def load_descriptor(path):
    """robot.json, checked for every key of the one form (a missing key is an error, never a default)."""
    with open(path, "r", encoding="utf-8") as f:
        rj = json.load(f)
    check_descriptor(rj)
    return rj


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def mount_ok(mt):
    """True when `mt` is the one form of a mount: {"xyz": [x, y, z], "yaw_deg": psi, "riser_m": h}, finite numbers."""
    return (isinstance(mt, dict) and isinstance(mt.get("xyz"), list) and len(mt["xyz"]) == 3
            and all(_num(v) for v in mt["xyz"]) and _num(mt.get("yaw_deg")) and _num(mt.get("riser_m")))


def footprint_ok(fp):
    """True when `fp` is the one form of a base footprint: {"x": [lo, hi], "y": [lo, hi], "z": z_low}, finite, lo < hi."""
    if not isinstance(fp, dict):
        return False
    for k in ("x", "y"):
        v = fp.get(k)
        if not (isinstance(v, list) and len(v) == 2 and all(_num(a) for a in v) and float(v[0]) < float(v[1])):
            return False
    return _num(fp.get("z"))


def check_descriptor(rj):
    if not isinstance(rj, dict):
        raise DescriptorError("robot.json is an object")
    miss = [k for k in REQUIRED if k not in rj]
    if miss:
        raise DescriptorError("robot.json lacks %s" % miss)
    if rj["format"] != FORMAT:
        raise DescriptorError("robot.json: format is %r, not %r" % (rj["format"], FORMAT))
    if not mount_ok(rj["mount"]):
        raise DescriptorError("robot.json: mount is not {xyz: [x, y, z], yaw_deg, riser_m} with finite numbers")
    if not isinstance(rj["base"], dict):
        raise DescriptorError("robot.json: base is an object")
    miss = [k for k in REQUIRED_BASE if k not in rj["base"]]
    if miss:
        raise DescriptorError("robot.json base lacks %s" % miss)
    if not footprint_ok(rj["base"]["footprint"]):
        raise DescriptorError("robot.json: base.footprint is not {x: [lo, hi], y: [lo, hi], z} with finite numbers")
    for j in rj["joint_order"]:
        if j not in rj["joints"]:
            raise DescriptorError("robot.json: joint %s has no entry" % j)
        miss = [k for k in REQUIRED_JOINT if k not in rj["joints"][j]]
        if miss:
            raise DescriptorError("robot.json joint %s lacks %s" % (j, miss))
    for s, a in rj["arms"].items():
        miss = [k for k in REQUIRED_ARM if k not in a]
        if miss:
            raise DescriptorError("robot.json arm %s lacks %s" % (s, miss))
        miss = [k for k in REQUIRED_EE if k not in a["end_effector"]]
        if miss:
            raise DescriptorError("robot.json arm %s end_effector lacks %s" % (s, miss))
        cg = a["end_effector"]["collision_geoms"]
        if not (isinstance(cg, dict) and isinstance(cg.get("palm"), list) and isinstance(cg.get("fingers"), dict)
                and isinstance(cg.get("fingers_rigid"), dict) and isinstance(cg.get("kit_hand"), list)
                and all(isinstance(x, str) for x in cg["palm"] + cg["kit_hand"])
                and all(isinstance(v, list) and all(isinstance(x, str) for x in v)
                        for v in list(cg["fingers"].values()) + list(cg["fingers_rigid"].values()))):
            raise DescriptorError("robot.json arm %s end_effector.collision_geoms is not {palm: [geom], fingers: "
                                  "{finger: [geom]}, fingers_rigid: {finger: [geom]}, kit_hand: [geom]}" % s)
    for L in rj["links"]:
        miss = [k for k in ("name", "joint", "parent", "bodies") if k not in L]
        if miss:
            raise DescriptorError("robot.json link lacks %s" % miss)
    return rj


# ------------------------------------------------------------------------------------------------ links
def link_names(S, kit=None):
    """The links' names. When the kit names its links (`kit["links"]`: {name: {"bodies", "parent_joint"}}) those
    names, each matched to the link of the same bodies and checked against its joint; otherwise BASE_LINK for the
    base and '<arm initial>_link<i>' for the link moved by the arm's i-th joint (i from the base)."""
    kl = (kit or {}).get("links")
    if isinstance(kl, dict) and kl:
        by_bodies = {frozenset(v.get("bodies") or []): (n, v.get("parent_joint")) for n, v in kl.items()}
        out = []
        for L in S.links:
            hit = by_bodies.get(frozenset(L["bodies"]))
            if hit is None or hit[1] != L["joint"]:
                raise kitread.KitError("the kit's links do not match its bodies and joints (link of %s)"
                                       % (L["joint"] or "the base"))
            out.append(hit[0])
        if len(set(out)) != len(out) or len(out) != len(kl):
            raise kitread.KitError("the kit's links do not name every link once")
        return out
    out = []
    for li, L in enumerate(S.links):
        if li == 0:
            out.append(BASE_LINK)
        else:
            ji = S.joint[L["joint"]]
            out.append("%s_link%d" % (ji["arm"][0], int(ji["index"]) + 1))
    if len(set(out)) != len(out):
        raise kitread.KitError("two links get the same name")
    return out


FRAME_TOL = 1e-9          # m and matrix entries: two kit poses closer than this are the same frame


def kit_body_frames(kit, S):
    """robot.json's `kit_body_frames`: per link (by the works' name) the kit body whose frame is the link's frame
    (`root_body`), the link's other bodies whose design pose (`T_design_arm` in kit.json) is not that frame
    (`apart`, in the link's order), and whether that frame is parallel to R at the design zero with its origin at the
    pivot of the joint that moves the link (the base link's: at the origin of R) (`at_pivot`). Read from the kit's
    own poses and joints only; the hand-in text says from it whether every body of a link has the link's frame."""
    names = link_names(S, kit)
    B = kit["bodies"]
    out = {}
    for li, L in enumerate(S.links):
        Tr = kitread.T_of(B[L["root"]])
        apart = [b for b in L["bodies"] if b != L["root"]
                 and not np.allclose(kitread.T_of(B[b]), Tr, rtol=0.0, atol=FRAME_TOL)]
        piv = np.zeros(3) if L["joint"] is None else np.asarray(S.joint[L["joint"]]["anchor"], float)
        at_pivot = bool(np.allclose(Tr[:3, :3], np.eye(3), rtol=0.0, atol=FRAME_TOL)
                        and np.allclose(Tr[:3, 3], piv, rtol=0.0, atol=FRAME_TOL))
        out[names[li]] = {"root_body": L["root"], "apart": apart, "at_pivot": at_pivot}
    return out


def links_doc(kit, S):
    """links.json: the robot's links as the works name them."""
    names = link_names(S, kit)
    tools = {side: kitread.tool_spec(kit, S, side) for side in S.arms}
    links = []
    for li, L in enumerate(S.links):
        links.append({"name": names[li], "index": li, "arm": L["arm"], "joint": L["joint"],
                      "parent": None if L["parent"] is None else names[L["parent"]], "root_body": L["root"],
                      "bodies": list(L["bodies"])})
    adj = sorted([names[a], names[b]] for a, b in kitread.adjacent_link_pairs(S) if a != b)
    return {"format": LINKS_FORMAT, "links": links, "adjacent": adj,
            "tool_sites": {side: {"site": side + "_tool", "link": names[S.link_of[tools[side]["body"]]]}
                           for side in S.arms},
            "rule": "the description has one body per link under the link's name; every kit joint is one hinge of "
                    "that name on the body of the link it moves; a body without a hinge belongs to the link of the "
                    "nearest hinge above it; a link's body frame is the frame of the kit body named as its "
                    "root_body (the frame the collision part asks the link's pieces in); contacts are judged "
                    "between links not joined by one joint"}


# ------------------------------------------------------------------------------------------------ poses, inertials
def _mate_delta(mm, res):
    """The as-built residual of a mate as a transform in the part's body frame."""
    F = np.asarray(mm.get("frame_in_part") or np.eye(4), float)
    sh = np.asarray(res.get("shift_m", [0, 0, 0]), float)
    R = rot_axis([0, 0, 1], res.get("clock_rad", 0.0))
    t = res.get("tilt_rad", [0.0, 0.0])
    R = R @ rot_axis([1, 0, 0], t[0]) @ rot_axis([0, 1, 0], t[1])
    D = T_from(R, sh)
    return F @ D @ inv(F)


def asbuilt_poses(kit, S, ab):
    """{body: as-built pose in R at the design zero of every joint}."""
    B = kit["bodies"]
    mates = {mm["id"]: mm for mm in kit.get("mates") or []}
    A = {S.root: kitread.T_of(B[S.root])}
    order = [S.root]
    i = 0
    children = {}
    for b, (par, kind, data) in S.tree.items():
        if par is not None:
            children.setdefault(par, []).append(b)
    while i < len(order):
        y = order[i]
        i += 1
        for x in children.get(y, []):
            par, kind, data = S.tree[x]
            rel = inv(kitread.T_of(B[y])) @ kitread.T_of(B[x])
            if kind == "mate":
                mm = mates[data["mate"]]
                D = _mate_delta(mm, (ab.get("mates") or {}).get(mm["id"], {}))
                if data["carrier"] == y:
                    A[x] = A[y] @ rel @ D
                else:
                    A[x] = A[y] @ inv(D) @ rel
            else:
                A[x] = A[y] @ rel
            order.append(x)
    return A, order, children


def _inertial(kit, S, ab, b):
    """(mass, com, 3x3 inertia about com in body frame) of a body as built, with the link's harness folded into the
    link root."""
    bb = kit["bodies"][b]
    m0 = float(bb.get("mass_kg", 0.0))
    abb = (ab.get("bodies") or {}).get(b, {"mass_factor": 1.0, "com_offset_m": [0, 0, 0]})
    m = m0 * float(abb["mass_factor"])
    c = np.asarray(bb.get("com_m", [0, 0, 0]), float) + np.asarray(abb["com_offset_m"], float)
    if m > 0:
        R = R_from_quat(bb.get("inertia_quat", [1, 0, 0, 0]))
        I = R @ np.diag(np.maximum(np.asarray(bb.get("inertia_diag", [1e-6] * 3), float), 1e-9)) @ R.T * float(abb["mass_factor"])
    else:
        I = np.zeros((3, 3))
    h = (ab.get("harness") or {}).get(b)
    if h and h["mass_kg"] > 0:
        T = kitread.T_of(bb)
        p = (inv(T) @ np.r_[np.asarray(h["pos_arm_m"], float), 1.0])[:3]
        mh = float(h["mass_kg"])
        M = m + mh
        cn = (m * c + mh * p) / M
        d1 = c - cn
        d2 = p - cn
        I = I + m * (np.dot(d1, d1) * np.eye(3) - np.outer(d1, d1)) + mh * (np.dot(d2, d2) * np.eye(3) - np.outer(d2, d2))
        I = I + np.eye(3) * 1e-9
        m, c = M, cn
    return m, c, I


def _merge_inertials(parts):
    """(mass, com, inertia about com) of rigid parts [(m, com, I about own com, R, p)] given in one frame."""
    M = sum(m for m, *_ in parts)
    if M <= 0:
        return 0.0, np.zeros(3), np.zeros((3, 3))
    cs = [R @ c + p for m, c, I, R, p in parts]
    C = sum(m * c for (m, *_), c in zip(parts, cs)) / M
    J = np.zeros((3, 3))
    for (m, c, I, R, p), cw in zip(parts, cs):
        d = cw - C
        J += R @ I @ R.T + m * (np.dot(d, d) * np.eye(3) - np.outer(d, d))
    J = 0.5 * (J + J.T) + np.eye(3) * 1e-9
    return M, C, J


def _tool_site_xml(t):
    return t["site_pos"], t["site_quat"]


def _camera(t, ab, side):
    cam = t["camera"]
    ca = (ab.get("cameras") or {}).get(side, {"shift_m": [0, 0, 0], "rotvec_rad": [0, 0, 0]})
    Rn = R_from_quat(cam["quat"])
    rv = np.asarray(ca["rotvec_rad"], float)
    a = float(np.linalg.norm(rv))
    Rc = (rot_axis(rv / a, a) if a > 0 else np.eye(3)) @ Rn
    pc = np.asarray(cam["pos"], float) + np.asarray(ca["shift_m"], float)
    return pc, Rc, cam


def _camera_tolerance():
    cm = _profile()["items"]["camera_mount"]["draw"]
    return {"position_m": float(cm["position_mm"]) * 1e-3, "angle_deg": float(cm["angle_deg"]),
            "frame": "the end effector"}


def _header(w, model_name):
    w('<mujoco model="%s">' % model_name)
    w('  <compiler angle="radian" autolimits="true" inertiafromgeom="false" balanceinertia="true" meshdir="."/>')
    w('  <option timestep="%s" integrator="implicitfast" cone="elliptic" impratio="10" solver="Newton" iterations="100" '
      'tolerance="1e-08"/>' % fmt(TIMESTEP))
    w('  <size memory="64M"/>')
    w('  <default>')
    w('    <geom condim="3" friction="0.6 0.005 0.0001" solref="%s" solimp="0.95 0.99 0.001"/>' % fmtv(SOLREF_STIFF))
    w('    <joint solreflimit="%s" solimplimit="0.95 0.99 0.001" solreffriction="%s" solimpfriction="%s"/>'
      % (fmtv(SOLREF_STIFF), fmtv(SOLREF_STIFF), fmtv(SOLIMP_FRICTION)))
    w('  </default>')


def _hinge_xml(ind, jn, ji, md, Tb, design_range):
    anc = (inv(Tb) @ np.r_[np.asarray(ji["anchor"], float), 1.0])[:3]
    ax = Tb[:3, :3].T @ np.asarray(ji["axis"], float)
    lo_r, hi_r = md["stop_lo_rad"], md["stop_hi_rad"]
    if design_range:
        lo_r, hi_r = max(lo_r, ji["range"][0]), min(hi_r, ji["range"][1])
    return ('%s<joint name="%s" type="hinge" pos="%s" axis="%s" range="%s %s" limited="true" damping="%s" '
            'frictionloss="%s" armature="%s"/>' % (ind, jn, fmtv(anc), fmtv(ax), fmt(lo_r), fmt(hi_r),
                                                    fmt(md["damping"]), fmt(md["frictionloss"]), fmt(md["armature"])))


def _xml_robot(kit, S, ab, specs, mesh_prefix="meshes", hands=None):
    """The MJCF text of the true robot (one body per kit body): drive actuators with a bias the drive law rewrites
    every step. `hands`: {kit body: (end effector of `hand.hand_of`, its meshes' paths under meshes/)} for the end
    effectors built from the catalogue module (palm, fingers, coupling, grip drive); the others stay rigid."""
    B = kit["bodies"]
    hands = hands or {}
    A, order, children = asbuilt_poses(kit, S, ab)
    L = []
    w = L.append
    _header(w, "robot")
    w('  <asset>')
    for mname, rgba in MATERIALS.items():
        w('    <material name="mat_%s" rgba="%s"/>' % (mname, fmtv(rgba)))
    for b in S.bodies:
        bb = B[b]
        if b in hands:
            h, rel = hands[b]
            for mat in sorted(h["palm_visual"]):
                w('    <mesh name="vis_%s_%s" file="%s/%s"/>' % (b, mat, mesh_prefix, rel["palm_vis_%s" % mat]))
            for i in range(len(h["palm_collision"])):
                w('    <mesh name="col_%s_%03d" file="%s/%s"/>' % (b, i, mesh_prefix, rel["palm_col_%d" % i]))
            for f in h["fingers"]:
                for mat in sorted(f["visual"]):
                    w('    <mesh name="vis_%s_%s" file="%s/%s"/>' % (f["body"], mat, mesh_prefix,
                                                                     rel["%s_vis_%s" % (f["name"], mat)]))
                for i, pad in enumerate(f["pads"]):
                    w('    <mesh name="%s" file="%s/%s"/>' % (pad, mesh_prefix, rel["%s_col_%d" % (f["name"], i)]))
            continue
        for mat, f in sorted((bb.get("visual") or {}).items()):
            w('    <mesh name="vis_%s_%s" file="%s/%s"/>' % (b, mat, mesh_prefix, f.split("meshes/", 1)[-1]))
        for i, f in enumerate(bb.get("collision") or []):
            w('    <mesh name="col_%s_%03d" file="%s/%s"/>' % (b, i, mesh_prefix, f.split("meshes/", 1)[-1]))
    w('  </asset>')
    w('  <worldbody>')
    tools = {side: kitread.tool_spec(kit, S, side) for side in S.arms}
    tool_body = {tools[s]["body"]: s for s in S.arms}
    joint_at = {ji["dist_body"]: jn for jn, ji in S.joint.items()}
    q_order = []          # the model's joints in the order the compiler numbers them (the keyframe's order)
    park_q = kitread.park_posture(kit, S)

    def body(b, depth):
        ind = "  " * depth
        par = S.tree[b][0]
        rel = A[b] if par is None else inv(A[par]) @ A[b]
        w('%s<body name="%s" pos="%s" quat="%s">' % (ind, b, fmtv(rel[:3, 3]), fmtv(quat_from_R(rel[:3, :3]))))
        m, c, I = _inertial(kit, S, ab, b)
        h = hands[b][0] if b in hands else None
        if h is not None:
            from .hand import palm_inertial
            m, c, I = palm_inertial(h, m, c, I)
        if m > 0:
            w('%s  <inertial pos="%s" mass="%s" fullinertia="%s"/>' % (
                ind, fmtv(c), fmt(m), fmtv([I[0, 0], I[1, 1], I[2, 2], I[0, 1], I[0, 2], I[1, 2]])))
        if b in joint_at:
            jn = joint_at[b]
            w(_hinge_xml(ind + "  ", jn, S.joint[jn], ab["modules"][jn], kitread.T_of(B[b]), False))
            q_order.append((jn, park_q[jn]))
        bb = B[b]
        if h is not None:
            hp, hq = h["T"][:3, 3], quat_from_R(h["T"][:3, :3])
            for mat in sorted(h["palm_visual"]):
                mt = mat if mat in MATERIALS else "alu"
                w('%s  <geom name="vis_%s_%s" type="mesh" mesh="vis_%s_%s" pos="%s" quat="%s" contype="0" '
                  'conaffinity="0" group="2" material="mat_%s"/>' % (ind, b, mat, b, mat, fmtv(hp), fmtv(hq), mt))
            for i in range(len(h["palm_collision"])):
                w('%s  <geom name="col_%s_%03d" type="mesh" mesh="col_%s_%03d" pos="%s" quat="%s" contype="1" '
                  'conaffinity="1" group="3" rgba="0.9 0.3 0.3 0.3"/>' % (ind, b, i, b, i, fmtv(hp), fmtv(hq)))
        for mat, f in ([] if h is not None else sorted((bb.get("visual") or {}).items())):
            mt = mat if mat in MATERIALS else "alu"
            w('%s  <geom name="vis_%s_%s" type="mesh" mesh="vis_%s_%s" contype="0" conaffinity="0" group="2" material="mat_%s"/>'
              % (ind, b, mat, b, mat, mt))
        for i, f in enumerate([] if h is not None else (bb.get("collision") or [])):
            w('%s  <geom name="col_%s_%03d" type="mesh" mesh="col_%s_%03d" contype="1" conaffinity="1" group="3" '
              'rgba="0.9 0.3 0.3 0.3"/>' % (ind, b, i, b, i))
        if b in tool_body:
            side = tool_body[b]
            t = tools[side]
            sp, sq = _tool_site_xml(t)
            w('%s  <site name="%s_tool" pos="%s" quat="%s" size="0.006" group="4" rgba="0.2 0.9 0.2 0.6"/>'
              % (ind, side, fmtv(sp), fmtv(sq)))
            pc, Rc, cam = _camera(t, ab, side)
            w('%s  <site name="%s_wrist_cam" pos="%s" quat="%s" size="0.004" group="4"/>' % (ind, side, fmtv(pc), fmtv(quat_from_R(Rc))))
            w('%s  <camera name="%s_wrist_cam" pos="%s" quat="%s" fovy="%s" resolution="%d %d"/>' % (
                ind, side, fmtv(pc), fmtv(quat_from_R(Rc)), fmt(cam["fovy"]), int(cam["resolution"][0]), int(cam["resolution"][1])))
        for x in children.get(b, []):
            body(x, depth + 1)
        if h is not None:
            _fingers_xml(w, ind + "  ", h)
            for f in h["fingers"]:
                q_order.append((f["joint"], h["ctrl_closed"]))
        w('%s</body>' % ind)

    body(S.root, 2)
    w('  </worldbody>')
    adj = kitread.adjacent_link_pairs(S)
    col_bodies = [b for b in S.bodies if B[b].get("collision")]
    pairs = []
    for i, a in enumerate(col_bodies):
        for b in col_bodies[i + 1:]:
            la, lb = sorted((S.link_of[a], S.link_of[b]))
            if (la, lb) in adj:
                pairs.append((a, b))
    seen = set((a, b) for a, b in pairs) | set((b, a) for a, b in pairs)
    for a, b in kit.get("extra_excludes") or []:
        if (a, b) not in seen and a in B and b in B and a != b:
            pairs.append((a, b))
            seen.add((a, b))
            seen.add((b, a))
    for hb, (h, _rel) in sorted(hands.items()):
        # a finger is part of its end effector's link: no contact with that link's bodies, the links joined to it,
        # or the other finger
        li = S.link_of[hb]
        near = [x for x in col_bodies if (min(li, S.link_of[x]), max(li, S.link_of[x])) in adj]
        fb = [f["body"] for f in h["fingers"]]
        for k, f in enumerate(fb):
            for x in near + fb[k + 1:]:
                if (f, x) not in seen:
                    pairs.append((f, x))
                    seen.add((f, x))
                    seen.add((x, f))
    w('  <contact>')
    for a, b in pairs:
        w('    <exclude body1="%s" body2="%s"/>' % (a, b))
    w('  </contact>')
    if hands:
        w('  <equality>')
        for hb, (h, _rel) in sorted(hands.items()):
            f0, f1 = h["fingers"][0], h["fingers"][1]
            w('    <joint name="%s_coupling" joint1="%s" joint2="%s" polycoef="%s"/>'
              % (h["side"], f1["joint"], f0["joint"], fmtv(h["coupling"])))
        w('  </equality>')
    w('  <actuator>')
    for jn in S.joints:
        w('    <general name="act_%s" joint="%s" gainprm="0" biastype="affine" biasprm="0 0 0"/>' % (jn, jn))
    for hb, (h, _rel) in sorted(hands.items()):
        d = h["drive"]
        w('    <position name="%s" joint="%s" kp="%s" kv="%s" ctrlrange="%s %s" forcerange="%s %s" ctrllimited="true" '
          'forcelimited="true"/>' % (h["actuator"], h["fingers"][0]["joint"], fmt(d["kp"]), fmt(d["kv"]),
                                     fmt(d["ctrl_range"][0]), fmt(d["ctrl_range"][1]), fmt(d["torque_range"][0]),
                                     fmt(d["torque_range"][1])))
    w('  </actuator>')
    w('  <keyframe>')
    w('    <key name="park" qpos="%s"/>' % fmtv([v for _j, v in q_order]))
    w('  </keyframe>')
    w('</mujoco>')
    return "\n".join(L) + "\n"


def _hand_geoms(h, rel):
    """[(mesh name, mesh file under meshes/, 4x4 pose in the kit body)] of an end effector built from the catalogue
    module at its closed command: the palm's pieces in the hand frame and each finger's pieces turned about its hinge
    to the closed angle (a rigid part of the kit body)."""
    T = h["T"]
    out = [("col_%s_%03d" % (h["body"], i), rel["palm_col_%d" % i], T) for i in range(len(h["palm_collision"]))]
    for f in h["fingers"]:
        a = float(min(max(h["ctrl_closed"], f["range"][0]), f["range"][1]))
        c = np.asarray(f["hinge"], float)
        Rf = rot_axis(np.asarray(f["axis"], float), a)
        Tf = T_from(Rf, c - Rf @ c)
        for i in range(len(f["collision"])):
            out.append(("col_%s_%s_%03d" % (h["body"], f["name"], i), rel["%s_col_%d" % (f["name"], i)], T @ Tf))
    return out


def hand_mesh_rels(h):
    """The meshes' paths under meshes/ that `hand.write_meshes` gives an end effector's collision pieces."""
    from .hand import MESH_DIR
    side = h["side"]
    rel = {"palm_col_%d" % i: "%s/%s/palm_%03d.stl" % (MESH_DIR, side, i) for i in range(len(h["palm_collision"]))}
    for f in h["fingers"]:
        for i in range(len(f["collision"])):
            rel["%s_col_%d" % (f["name"], i)] = "%s/%s/%s_%03d.stl" % (MESH_DIR, side, f["name"], i)
    return rel


def _xml_description(kit, S, ab, specs, mesh_prefix="meshes", hands=None):
    """The MJCF text of a description in the hand-in form (link level): one body per link under the link's name
    (the link's kit bodies merged: their collision pieces at their as-built poses, one inertial), the hinge of the
    link's joint on it, static drive actuators tau = gear (gain u + bias) with the module's force range, the tool
    sites on the arms' last links. `hands`: {kit body: (end effector of `hand.hand_of`, its meshes' paths under
    meshes/)}: those bodies carry the unit's own hand (the palm's and the closed fingers' pieces) instead of the
    kit's hand pieces; the inertial stays the kit body's as-built one (the hand with closed fingers)."""
    B = kit["bodies"]
    hands = hands or {}
    A, _, _ = asbuilt_poses(kit, S, ab)
    names = link_names(S, kit)
    tools = {side: kitread.tool_spec(kit, S, side) for side in S.arms}
    hand_geoms = {b: _hand_geoms(h, rel) for b, (h, rel) in hands.items()}
    L = []
    w = L.append
    _header(w, "description")
    w('  <asset>')
    for b in S.bodies:
        if b in hand_geoms:
            for nm, rel, _T in hand_geoms[b]:
                w('    <mesh name="%s" file="%s/%s"/>' % (nm, mesh_prefix, rel))
            continue
        for i, f in enumerate(B[b].get("collision") or []):
            w('    <mesh name="col_%s_%03d" file="%s/%s"/>' % (b, i, mesh_prefix, f.split("meshes/", 1)[-1]))
    w('  </asset>')
    w('  <worldbody>')
    kids = {}
    for li, Lk in enumerate(S.links):
        if Lk["parent"] is not None:
            kids.setdefault(Lk["parent"], []).append(li)

    def link(li, depth):
        ind = "  " * depth
        Lk = S.links[li]
        root = Lk["root"]
        Tl = A[root]
        rel = Tl if Lk["parent"] is None else inv(A[S.links[Lk["parent"]]["root"]]) @ Tl
        w('%s<body name="%s" pos="%s" quat="%s">' % (ind, names[li], fmtv(rel[:3, 3]), fmtv(quat_from_R(rel[:3, :3]))))
        parts = []
        geoms = []
        for b in Lk["bodies"]:
            P = inv(Tl) @ A[b]
            m, c, I = _inertial(kit, S, ab, b)
            if m > 0:
                parts.append((m, c, I, P[:3, :3], P[:3, 3]))
            if b in hand_geoms:
                for nm, _rel, Th in hand_geoms[b]:
                    G = P @ Th
                    geoms.append('%s  <geom name="%s" type="mesh" mesh="%s" pos="%s" quat="%s" contype="1" '
                                 'conaffinity="1" group="3"/>' % (ind, nm, nm, fmtv(G[:3, 3]), fmtv(quat_from_R(G[:3, :3]))))
                continue
            for i, f in enumerate(B[b].get("collision") or []):
                geoms.append('%s  <geom name="col_%s_%03d" type="mesh" mesh="col_%s_%03d" pos="%s" quat="%s" contype="1" '
                             'conaffinity="1" group="3"/>' % (ind, b, i, b, i, fmtv(P[:3, 3]), fmtv(quat_from_R(P[:3, :3]))))
        M, C, J = _merge_inertials(parts)
        if M > 0:
            w('%s  <inertial pos="%s" mass="%s" fullinertia="%s"/>' % (
                ind, fmtv(C), fmt(M), fmtv([J[0, 0], J[1, 1], J[2, 2], J[0, 1], J[0, 2], J[1, 2]])))
        if Lk["joint"] is not None:
            jn = Lk["joint"]
            w(_hinge_xml(ind + "  ", jn, S.joint[jn], ab["modules"][jn], kitread.T_of(B[root]), True))
        for g in geoms:
            w(g)
        for side in S.arms:
            t = tools[side]
            if S.link_of[t["body"]] == li:
                P = inv(Tl) @ A[t["body"]]
                Ts = P @ T_from(R_from_quat(t["site_quat"]), t["site_pos"])
                w('%s  <site name="%s_tool" pos="%s" quat="%s" size="0.006"/>' % (ind, side, fmtv(Ts[:3, 3]),
                                                                                   fmtv(quat_from_R(Ts[:3, :3]))))
        for x in kids.get(li, []):
            link(x, depth + 1)
        w('%s</body>' % ind)

    link(0, 2)
    w('  </worldbody>')
    w('  <actuator>')
    for jn in S.joints:
        md = ab["modules"][jn]
        pk = specs[jn]["peak_Nm"]
        w('    <general name="act_%s" joint="%s" gear="%s" gainprm="%s" biastype="affine" biasprm="%s 0 0" '
          'forcelimited="true" forcerange="%s %s"/>' % (jn, jn, fmt(md["sense"]), fmt(md["torque_scale"]),
                                                        fmt(md["torque_offset_Nm"]), fmt(-pk), fmt(pk)))
    w('  </actuator>')
    w('</mujoco>')
    return "\n".join(L) + "\n"


def _copy_meshes(kit_dir, kit, out_dir, collision_only=False):
    done = []
    for b, bb in kit["bodies"].items():
        files = ([] if collision_only else list((bb.get("visual") or {}).values())) + list(bb.get("collision") or [])
        for f in files:
            rel = f.split("meshes/", 1)[-1]
            dst = os.path.join(out_dir, "meshes", rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(os.path.join(kit_dir, f), dst)
            done.append(rel)
    return done


# ------------------------------------------------------------------------------------------------ the descriptor
def _footprint(kit_dir, kit, S, allow_fallback=False):
    """The base unit's footprint in R: the kit's `base_footprint`, copied. Only with `allow_fallback` (tests on a kit
    that states none) the xy box and the lowest point of the base link's collision pieces."""
    fp = kit.get("base_footprint")
    if isinstance(fp, dict):
        out = {k: fp[k] for k in ("x", "y", "z") if k in fp}
        out["source"] = "kit"
        return out
    if not allow_fallback:
        raise kitread.KitError("the kit states no base_footprint")
    from .asbuilt import _stl_vertices
    pts = []
    for b in S.links[0]["bodies"]:
        bb = kit["bodies"][b]
        T = kitread.T_of(bb)
        for f in bb.get("collision") or []:
            v = _stl_vertices(os.path.join(kit_dir, f)) if kit_dir else None
            if v is not None and len(v):
                pts.append((T[:3, :3] @ v.T).T + T[:3, 3])
    if not pts:
        return {"x": None, "y": None, "z": None, "source": "none"}
    P = np.concatenate(pts)
    return {"x": [float(P[:, 0].min()), float(P[:, 0].max())], "y": [float(P[:, 1].min()), float(P[:, 1].max())],
            "z": float(P[:, 2].min()), "source": "collision"}


def _fingers_xml(w, ind, h):
    """The two finger bodies of an end effector built from the catalogue module (in the hand frame)."""
    hp, hq = h["T"][:3, 3], quat_from_R(h["T"][:3, :3])
    d = h["drive"]
    pad = h["pad"]
    for f in h["fingers"]:
        I = f["I"]
        w('%s<body name="%s" pos="%s" quat="%s">' % (ind, f["body"], fmtv(hp), fmtv(hq)))
        w('%s  <inertial pos="%s" mass="%s" fullinertia="%s"/>' % (
            ind, fmtv(f["com"]), fmt(f["mass"]), fmtv([I[0, 0], I[1, 1], I[2, 2], I[0, 1], I[0, 2], I[1, 2]])))
        w('%s  <joint name="%s" type="hinge" pos="%s" axis="%s" range="%s %s" limited="true" damping="%s" '
          'frictionloss="%s"/>' % (ind, f["joint"], fmtv(f["hinge"]), fmtv(f["axis"]), fmt(f["range"][0]),
                                   fmt(f["range"][1]), fmt(d["damping"]), fmt(d["frictionloss"])))
        for mat in sorted(f["visual"]):
            mt = mat if mat in MATERIALS else "dark"
            w('%s  <geom name="vis_%s_%s" type="mesh" mesh="vis_%s_%s" contype="0" conaffinity="0" group="2" '
              'material="mat_%s"/>' % (ind, f["body"], mat, f["body"], mat, mt))
        for p in f["pads"]:
            w('%s  <geom name="%s" type="mesh" mesh="%s" contype="1" conaffinity="1" group="3" condim="%d" '
              'friction="1 %s 0.0001" rgba="0.3 0.3 0.9 0.3"/>' % (ind, p, p, int(pad["condim"]), fmt(pad["torsional"])))
        w('%s</body>' % ind)


def hands_of(kit, S, cat):
    """{kit body: end effector} of the arms whose end-effector module the catalogue builds with fingers."""
    from .hand import hand_of
    out = {}
    for side in S.arms:
        h = hand_of(kit, S, side, cat)
        if h is not None:
            out[h["body"]] = h
    return out


def _end_effector(kit, S, side, tool, cat, hand=None):
    """The end effector of an arm in the descriptor's form. The catalogue's end-effector entry gives its module;
    finger bodies, their drive and pad geoms are built only when the entry carries them (`fingers.bodies`)."""
    t = None
    tools = kit.get("tools") or {}
    if isinstance(tools, dict):
        t = tools.get(side + "_tool") or tools.get(side) or next(
            (v for v in tools.values() if isinstance(v, dict) and v.get("arm") == side), None)
    eid = (t or {}).get("end_effector")
    ee = ((cat or {}).get("end_effectors") or {}).get(eid) if eid else None
    fingers = ((ee or {}).get("fingers") or {}).get("bodies") if isinstance((ee or {}).get("fingers"), dict) else None
    kit_hand = ["col_%s_%03d" % (tool["body"], i)
                for i in range(len((kit["bodies"].get(tool["body"]) or {}).get("collision") or []))]
    if hand is not None:
        from .hand import descriptor_part
        out = descriptor_part(hand)
        out["collision_geoms"]["kit_hand"] = kit_hand
        return out
    out = {"module": eid, "body": tool["body"], "actuator": None, "ctrl_open": 0.0, "ctrl_closed": 1.0,
           "pad_geoms": [], "opening": {"kind": "none", "pairs": []}, "fingers": [], "fingers_modelled": False,
           "collision_geoms": {"palm": list(kit_hand), "fingers": {}, "fingers_rigid": {}, "kit_hand": kit_hand}}
    if fingers:
        out["fingers_in_catalogue"] = len(fingers)
    return out


def descriptor(kit_dir, kit, S, specs, cat=None, allow_footprint_fallback=False, test_mount=None, hands=None):
    tools = {side: kitread.tool_spec(kit, S, side) for side in S.arms}
    hands = hands or {}
    hand_by_side = {h["side"]: h for h in hands.values()}
    park = kitread.park_posture(kit, S)
    names = link_names(S, kit)
    ld = links_doc(kit, S)
    arms = {}
    for side in S.arms:
        js = S.joint_order[side]
        first = S.joint[js[0]]
        arms[side] = {
            "joints": js, "actuators": ["act_" + j for j in js],
            "tool_site": side + "_tool", "tool_body": tools[side]["body"],
            "camera": side + "_wrist_cam", "camera_site": side + "_wrist_cam", "camera_name": side + "_wrist_cam",
            "camera_resolution": [int(v) for v in tools[side]["camera"]["resolution"]],
            "camera_fovy_deg": float(tools[side]["camera"]["fovy"]),
            "subtree_root": first["dist_body"],
            "end_effector": _end_effector(kit, S, side, tools[side], cat, hand_by_side.get(side)),
        }
    joints = {}
    for jn in S.joints:
        ji = S.joint[jn]
        sp = specs[jn]
        fr = sp["frame_ranges"]
        regs = {"p": [-fr["p"], fr["p"]], "v": [-fr["v"], fr["v"]], "t": [-fr["t"], fr["t"]],
                "kp": [0.0, fr["kp"]], "kd": [0.0, fr["kd"]]}
        joints[jn] = {"arm": ji["arm"], "index": ji["index"], "actuator": "act_" + jn, "module": sp["designation"],
                      "peak_torque_Nm": sp["peak_Nm"], "rated_torque_Nm": sp["rated_Nm"],
                      "no_load_speed_rad_s": sp["no_load_rad_s"], "speed_limit_rad_s": sp["no_load_rad_s"],
                      "registers": regs, "bits": dict(sp["frame_bits"]), "frame_ranges": dict(fr),
                      "sense": int(ji["sense"]), "park_rad": float(park[jn]), "range_rad": list(ji["range"]),
                      "link": names[ji["dist_link"]], "prox_link": ji["prox_link"], "dist_link": ji["dist_link"],
                      "envelope_rad_s_Nm": sp["envelope_rad_s_Nm"], "protection": dict(sp["protection"]),
                      "nominal_hinge": dict(sp["nominal_hinge"]), "hinge_bands": dict(sp["hinge_bands"])}
    public = {
        "arms": {s: {"joints": a["joints"], "tool_site": a["tool_site"], "end_effector": a["end_effector"]["module"],
                     "camera_nominal": {"body": tools[s]["body"], "pos": [float(v) for v in tools[s]["camera"]["pos"]],
                                        "quat": [float(v) for v in tools[s]["camera"]["quat"]],
                                        "tolerance": _camera_tolerance()}}
                 for s, a in arms.items()},
        "joints": {j: {k: v[k] for k in ("arm", "index", "module", "peak_torque_Nm", "rated_torque_Nm",
                                          "no_load_speed_rad_s", "registers", "bits", "range_rad", "link",
                                          "envelope_rad_s_Nm", "protection", "nominal_hinge", "hinge_bands")}
                   for j, v in joints.items()},
        "links": ld, "tick_s": TIMESTEP * TICK_STEPS,
        "mount": kit.get("mount") if kit.get("mount") is not None else test_mount,
    }
    return {
        "format": FORMAT, "frame": "R", "units": "SI",
        "timestep_s": TIMESTEP, "tick_s": TIMESTEP * TICK_STEPS,
        "mount": kit.get("mount") if kit.get("mount") is not None else test_mount,
        "base": {"subtree_root": S.root, "link": BASE_LINK, "bodies": list(S.links[0]["bodies"]),
                 "footprint": _footprint(kit_dir, kit, S, allow_footprint_fallback)},
        "joint_order": S.joints, "joints": joints, "arms": arms,
        "links": ld["links"], "kit_body_frames": kit_body_frames(kit, S), "adjacent_links": ld["adjacent"],
        "adjacent_link_index": sorted([list(p) for p in kitread.adjacent_link_pairs(S) if p[0] != p[1]]),
        "bodies": dict({b: {"unit": kit["bodies"][b].get("unit"), "link": names[S.link_of[b]], "link_index": S.link_of[b]}
                        for b in S.bodies},
                       **{f["body"]: {"unit": kit["bodies"][hb].get("unit"), "link": names[S.link_of[hb]],
                                      "link_index": S.link_of[hb], "end_effector": h["module"]}
                          for hb, h in hands.items() for f in h["fingers"]}),
        "park": park,
        "drive": "drive.json",
        "protective_hold": dict(PROTECTIVE_HOLD),
        "public": public,
    }


def drive_table(kit, S, ab, specs):
    out = {"format": "ms-drive/2", "joints": {}}
    for jn in S.joints:
        md = ab["modules"][jn]
        sp = specs[jn]
        out["joints"][jn] = {"sense": int(md["sense"]), "zero_offset_rad": md["zero_offset_rad"],
                             "torque_scale": md["torque_scale"], "torque_offset_Nm": md["torque_offset_Nm"],
                             "peak_Nm": sp["peak_Nm"], "rated_Nm": sp["rated_Nm"],
                             "speed_limit_rad_s": sp["no_load_rad_s"], "frame_ranges": dict(sp["frame_ranges"]),
                             "frame_bits": dict(sp["frame_bits"]),
                             "envelope_rad_s_Nm": sp["envelope_rad_s_Nm"], "protection": dict(sp["protection"]),
                             "thermal_time_constant_s": sp["protection"]["thermal_time_constant_s"]}
    return out


def _dump(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, sort_keys=True, allow_nan=False)
        f.write("\n")
    os.replace(tmp, path)


def load_catalogue(kit_dir=None, catalogue=None):
    """The works' catalogue (a dict, a path, or None for the shipped one)."""
    return load_catalogue_file(catalogue)


TEST_MOUNT = {"xyz": [0.0, 0.0, 1.0], "yaw_deg": 0.0, "riser_m": 0.0}


def build(kit_dir, asbuilt, out_dir, catalogue=None, allow_footprint_fallback=False):
    """The robot bundle. `allow_footprint_fallback` only in tests: a kit without base_footprint and mount then gets
    the collision box of its base link and TEST_MOUNT."""
    kit = kitread.load_kit(kit_dir)
    S = kitread.structure(kit)
    cat = load_catalogue(kit_dir, catalogue)
    specs = module_specs(kit, S, cat)
    os.makedirs(out_dir, exist_ok=True)
    _copy_meshes(kit_dir, kit, out_dir)
    hands = hands_of(kit, S, cat)
    from .hand import write_meshes
    with_meshes = {b: (h, write_meshes(h, out_dir)) for b, h in hands.items()}
    with open(os.path.join(out_dir, "robot.xml"), "w", encoding="utf-8") as f:
        f.write(_xml_robot(kit, S, asbuilt, specs, hands=with_meshes))
    rj = descriptor(kit_dir, kit, S, specs, cat, allow_footprint_fallback=allow_footprint_fallback,
                    test_mount=TEST_MOUNT if allow_footprint_fallback else None, hands=hands)
    check_descriptor(rj)
    _dump(os.path.join(out_dir, "robot.json"), rj)
    _dump(os.path.join(out_dir, "links.json"), links_doc(kit, S))
    _dump(os.path.join(out_dir, "drive.json"), drive_table(kit, S, asbuilt, specs))
    _dump(os.path.join(out_dir, "asbuilt.json"), asbuilt)
    return out_dir


def _calibration(S, ab):
    return {"format": "ms-calibration/1",
            "joints": {jn: {"sign": int(ab["modules"][jn]["sense"]), "zero_offset_rad": ab["modules"][jn]["zero_offset_rad"]}
                       for jn in S.joints}}


def describe(kit_dir, asbuilt, out_dir, mesh_prefix=None, catalogue=None, hand="kit", name="robot.xml"):
    """The reference description of the as-built robot (the hand-in form of the robot-description stage). With
    `mesh_prefix` None the kit's collision meshes are copied into out_dir/meshes (a self-contained hand-in);
    otherwise the model reads them under that relative prefix and nothing is copied. `hand`: "kit" (the kit's hand
    pieces) or "unit" (the end effectors the unit builds from the catalogue module, at the closed command: the
    palm's and the closed fingers' pieces, their meshes as `hand.write_meshes` places them in the bundle)."""
    kit = kitread.load_kit(kit_dir)
    S = kitread.structure(kit)
    cat = load_catalogue(kit_dir, catalogue)
    specs = module_specs(kit, S, cat)
    os.makedirs(out_dir, exist_ok=True)
    hands = {}
    if hand == "unit":
        from .hand import write_meshes
        for b, h in hands_of(kit, S, cat).items():
            hands[b] = (h, write_meshes(h, out_dir) if mesh_prefix is None else hand_mesh_rels(h))
    if mesh_prefix is None:
        _copy_meshes(kit_dir, kit, out_dir, collision_only=True)
    with open(os.path.join(out_dir, name), "w", encoding="utf-8") as f:
        f.write(_xml_description(kit, S, asbuilt, specs, mesh_prefix=mesh_prefix or "meshes", hands=hands))
    _dump(os.path.join(out_dir, "calibration.json"), _calibration(S, asbuilt))
    return out_dir


def documents_only(kit_dir, out_dir, mesh_prefix=None, catalogue=None):
    """The description from the documents alone: the released design, catalogue figures, zero offsets 0."""
    kit = kitread.load_kit(kit_dir)
    cat = load_catalogue(kit_dir, catalogue)
    return describe(kit_dir, nominal_asbuilt(kit, cat), out_dir, mesh_prefix=mesh_prefix, catalogue=cat)
