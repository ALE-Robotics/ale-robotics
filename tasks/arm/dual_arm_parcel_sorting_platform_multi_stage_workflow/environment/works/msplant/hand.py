"""The end effector of the as-built robot, built from the catalogue's end-effector module when the unit is made.

In the kit (and in the assembly cell) the end effector is one rigid unit, the kit body that carries the tool site. In
the robot bundle that body becomes the module's palm, and the module's two fingers hang from it on their hinges:

  palm      the kit body (its name, its tool site and wrist camera unchanged): the palm's own collision pieces
            (`fingers.palm.collision` of the catalogue entry), its inertial = the kit body's as-built inertial less the
            two fingers' at the closed posture (so the hand with closed fingers is the kit's hand), the module's
            visual meshes (its dark part cut at the plane of the finger hinges: the fingers' own meshes move)
  fingers   one body each (`fingers.bodies`: mass, centre, inertia, hinge point and axis in the hand frame, range),
            a hinge joint `<arm>_finger_<name>` with the drive's hinge damping and friction, the finger's collision
            pieces as its pads (`pad_<arm>_<name>_<nnn>`, the catalogue's pad contact), the finger's visual mesh
  coupling  the second finger's angle equals the first's (an equality of the two joints, `fingers.coupling`)
  drive     one position servo `act_<arm>_grip` on the first finger's joint (`fingers.drive`: kp, kv, control range,
            torque range, which must lie inside the drive module's peak torque in the catalogue)
  command   0 open .. 1 closed, linear in the finger angle: `ctrl_open` = the open end of the finger's range,
            `ctrl_closed` = `fingers.closed_at_rad`

The hand frame of the catalogue (the module's model files) sits in the kit body where the two state the same tool
frame (`tool_frame` of the entry and the kit's tool of the arm); the kit body's mass and centre must be the module's
hand's (1 % and 2 mm), else the unit build is refused (`HandError`). While the catalogue entry has no palm pieces of
its own, `hand_of` returns None and the kit's rigid body stands as it is (no finger, nothing to command).
"""
import math
import os

import numpy as np

from . import kitread
from .geom import R_from_quat, quat_from_R

MASS_TOL = 0.01
COM_TOL_M = 0.002
MESH_DIR = "ee"


class HandError(ValueError):
    pass


def _frame(z, x):
    z = np.asarray(z, float)
    z = z / np.linalg.norm(z)
    x = np.asarray(x, float)
    x = x - z * float(x @ z)
    x = x / np.linalg.norm(x)
    return np.column_stack([x, np.cross(z, x), z])


def _kit_tool(kit, side):
    tools = kit.get("tools") or {}
    if not isinstance(tools, dict):
        return None
    return tools.get(side + "_tool") or tools.get(side) or next(
        (v for v in tools.values() if isinstance(v, dict) and v.get("arm") == side), None)


def _inertia(diag, quat):
    R = R_from_quat(quat)
    return R @ np.diag(np.asarray(diag, float)) @ R.T


def _stl_files(cat, rel_dir):
    d = os.path.join(cat.get("dir") or ".", rel_dir)
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".stl"))


def hand_of(kit, S, side, cat):
    """The end effector of `side` as the unit builds it (see the module text), or None while the catalogue's module
    carries no palm pieces of its own. Raises HandError when the kit's hand is not the module's."""
    t = _kit_tool(kit, side)
    eid = (t or {}).get("end_effector")
    ee = ((cat or {}).get("end_effectors") or {}).get(eid) if eid else None
    fg = (ee or {}).get("fingers")
    if not isinstance(fg, dict) or not fg.get("bodies") or not ((fg.get("palm") or {}).get("collision")):
        return None
    palm_files = _stl_files(cat, fg["palm"]["collision"])
    if not palm_files:
        return None
    tool = kitread.tool_spec(kit, S, side)
    body = tool["body"]
    tf = ee.get("tool_frame") or {}
    Rh = _frame(tf["z_axis"], tf["x_axis"])
    Rb = R_from_quat(tool["site_quat"])
    R = Rb @ Rh.T
    p = np.asarray(tool["site_pos"], float) - R @ np.asarray(tf["pos_m"], float)
    T = np.eye(4)
    T[:3, :3], T[:3, 3] = R, p
    hb = (ee.get("bodies") or {}).get("hand") or {}
    kb = kit["bodies"][body]
    m_kit, m_hand = float(kb.get("mass_kg", 0.0)), float(hb.get("mass_kg", 0.0))
    if m_hand <= 0 or abs(m_kit - m_hand) > MASS_TOL * m_hand:
        raise HandError("the %s end effector body %s (%.5f kg) is not the module %s's hand (%.5f kg)"
                        % (side, body, m_kit, eid, m_hand))
    c_kit = np.asarray(kb.get("com_m", [0, 0, 0]), float)
    c_mod = R @ np.asarray(hb.get("com_m", [0, 0, 0]), float) + p
    if float(np.linalg.norm(c_kit - c_mod)) > COM_TOL_M:
        raise HandError("the %s end effector body %s does not sit where the module %s's tool frame puts its hand "
                        "(centre %.4f m apart)" % (side, body, eid, float(np.linalg.norm(c_kit - c_mod))))
    drv = fg.get("drive") or {}
    mod = ((cat.get("joint_modules") or {}).get(drv.get("module")) or {})
    peak = float(((mod.get("figures") or {}).get("peak_torque_Nm")) or 0.0)
    tr = [float(v) for v in drv.get("torque_range_Nm") or [0.0, 0.0]]
    if peak > 0 and max(abs(tr[0]), abs(tr[1])) > peak + 1e-9:
        raise HandError("the %s end effector's drive torque %g N m is above its module %s's peak %g N m"
                        % (side, max(abs(v) for v in tr), drv.get("module"), peak))
    rng = [float(v) for v in fg.get("range_rad") or [0.0, 0.0]]
    closed = float(fg.get("closed_at_rad", rng[0]))
    opened = rng[1] if abs(rng[1] - closed) >= abs(rng[0] - closed) else rng[0]
    pc = fg.get("pad_contact") or {}
    fingers = []
    for fb in fg["bodies"]:
        name = str(fb["name"])
        fingers.append({
            "name": name, "body": "%s_finger_%s" % (side, name), "joint": "%s_finger_%s" % (side, name),
            "mass": float(fb["mass_kg"]), "com": np.asarray(fb["com_m"], float),
            "I": _inertia(fb["inertia_diag"], fb["inertia_quat"]),
            "hinge": [float(v) for v in fb["hinge_point_m"]], "axis": [float(v) for v in fb["axis"]],
            "range": [float(v) for v in fb.get("range_rad") or rng],
            "collision": _stl_files(cat, fb["collision"]),
            "visual": {k: os.path.join(cat.get("dir") or ".", v) for k, v in sorted((fb.get("visual") or {}).items())},
        })
    if len(fingers) != 2 or not all(f["collision"] for f in fingers):
        raise HandError("the module %s's fingers are not two bodies with pads" % eid)
    for f in fingers:
        f["pads"] = ["pad_%s_%s_%03d" % (side, f["name"], i) for i in range(len(f["collision"]))]
    vis = {}
    for k, v in sorted((hb.get("meshes") or {}).items()):
        vis[k] = os.path.join(cat.get("dir") or ".", v)
    z_cut = float(np.mean([f["hinge"][2] for f in fingers]))
    return {"module": eid, "side": side, "body": body, "T": T, "palm_collision": palm_files, "palm_visual": vis,
            "z_cut": z_cut, "fingers": fingers, "actuator": "act_%s_grip" % side,
            "drive": {"module": drv.get("module"), "kp": float(drv.get("kp", 0.0)), "kv": float(drv.get("kv", 0.0)),
                      "ctrl_range": [float(v) for v in drv.get("ctrl_range_rad") or rng],
                      "torque_range": tr, "damping": float(drv.get("hinge_damping_Nm_s_per_rad", 0.0)),
                      "frictionloss": float(drv.get("hinge_frictionloss_Nm", 0.0))},
            "coupling": [float(v) for v in (fg.get("coupling") or {}).get("polycoef") or [0, 1, 0, 0, 0]],
            "ctrl_open": float(opened), "ctrl_closed": float(closed),
            "pad": {"condim": int(pc.get("condim", 3)), "torsional": float(pc.get("torsional_friction", 0.005))}}


def palm_inertial(hand, m, c, I):
    """(mass, centre, inertia about the centre) of the palm in the kit body's frame: the kit body's as-built inertial
    (m, c, I) less the two fingers' at the closed posture. Raises HandError when what is left is no body."""
    R, p = hand["T"][:3, :3], hand["T"][:3, 3]
    mf, first = 0.0, np.zeros(3)
    parts = []
    for f in hand["fingers"]:
        cf = R @ f["com"] + p
        If = R @ f["I"] @ R.T
        parts.append((f["mass"], cf, If))
        mf += f["mass"]
        first += f["mass"] * cf
    mp = m - mf
    if mp <= 0.05 * m:
        raise HandError("the %s hand's fingers outweigh its as-built hand" % hand["side"])
    cp = (m * c - first) / mp

    def shift(mass, ci, Ii, to):
        d = ci - to
        return Ii + mass * (float(d @ d) * np.eye(3) - np.outer(d, d))
    Ic = shift(m, c, I, c)
    Ip_about_c = Ic - sum(shift(mm, cc, II, c) for mm, cc, II in parts)
    dpc = cp - c
    Ip = Ip_about_c - mp * (float(dpc @ dpc) * np.eye(3) - np.outer(dpc, dpc))
    Ip = 0.5 * (Ip + Ip.T)
    ev = np.linalg.eigvalsh(Ip)
    if ev.min() <= 0 or ev[0] + ev[1] < ev[2] * (1 - 1e-9):
        raise HandError("the %s palm's inertia left after the fingers is not a body's" % hand["side"])
    return mp, cp, Ip


def finger_pose_xml(hand):
    """(pos, quat) of the finger bodies (and of the palm's pieces) in the kit body: the hand frame."""
    return hand["T"][:3, 3], quat_from_R(hand["T"][:3, :3])


def write_meshes(hand, out_dir):
    """Copy the palm's and the fingers' meshes into the bundle (meshes/ee/<arm>/...), the palm's dark visual cut at
    the plane of the finger hinges (the part above it kept). Returns {key: relative path under meshes/}."""
    import shutil
    side = hand["side"]
    base = os.path.join(out_dir, "meshes", MESH_DIR, side)
    os.makedirs(base, exist_ok=True)
    rel = {}
    for i, f in enumerate(hand["palm_collision"]):
        r = "%s/%s/palm_%03d.stl" % (MESH_DIR, side, i)
        shutil.copyfile(f, os.path.join(out_dir, "meshes", r))
        rel["palm_col_%d" % i] = r
    for mat, f in hand["palm_visual"].items():
        r = "%s/%s/palm__%s.stl" % (MESH_DIR, side, mat)
        dst = os.path.join(out_dir, "meshes", r)
        if mat == "dark":
            _cut_above(f, dst, hand["z_cut"])
        else:
            shutil.copyfile(f, dst)
        rel["palm_vis_%s" % mat] = r
    for fn in hand["fingers"]:
        for i, f in enumerate(fn["collision"]):
            r = "%s/%s/%s_%03d.stl" % (MESH_DIR, side, fn["name"], i)
            shutil.copyfile(f, os.path.join(out_dir, "meshes", r))
            rel["%s_col_%d" % (fn["name"], i)] = r
        for mat, f in fn["visual"].items():
            r = "%s/%s/%s__%s.stl" % (MESH_DIR, side, fn["name"], mat)
            shutil.copyfile(f, os.path.join(out_dir, "meshes", r))
            rel["%s_vis_%s" % (fn["name"], mat)] = r
    return rel


def _read_stl(path):
    """The triangles (n x 3 x 3) of a binary STL file."""
    with open(path, "rb") as f:
        data = f.read()
    n = int(np.frombuffer(data, dtype="<u4", count=1, offset=80)[0])
    if len(data) != 84 + 50 * n:
        raise HandError("%s is not a binary STL file" % os.path.basename(path))
    rec = np.frombuffer(data, dtype=np.dtype([("n", "<f4", (3,)), ("v", "<f4", (3, 3)), ("a", "<u2")]),
                        count=n, offset=84)
    return np.array(rec["v"], dtype=np.float64)


def _write_stl(path, tris):
    tris = np.asarray(tris, dtype=np.float64)
    e1, e2 = tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0]
    nrm = np.cross(e1, e2)
    ln = np.linalg.norm(nrm, axis=1)
    nrm = nrm / np.where(ln > 0, ln, 1.0)[:, None]
    rec = np.zeros(len(tris), dtype=np.dtype([("n", "<f4", (3,)), ("v", "<f4", (3, 3)), ("a", "<u2")]))
    rec["n"], rec["v"] = nrm, tris
    with open(path, "wb") as f:
        f.write(b"\0" * 80)
        f.write(np.array([len(tris)], dtype="<u4").tobytes())
        f.write(rec.tobytes())


def _cut_above(src, dst, z):
    """The triangles of an STL mesh whose centre lies at or above the plane z (its own frame), as binary STL (a
    look: the finger meshes below the plane are drawn by the fingers themselves)."""
    tris = _read_stl(src)
    keep = tris[tris[:, :, 2].mean(axis=1) >= z]
    _write_stl(dst, keep if len(keep) else tris)


def open_angles(hand):
    """{finger joint: angle} of the open posture."""
    return {f["joint"]: hand["ctrl_open"] for f in hand["fingers"]}


def hand_geom_names(hand):
    """The hand's collision geoms by name (robot.json `end_effector.collision_geoms`): "palm" the palm's pieces (in the
    bundle and in a description of the unit, a part of the end-effector body), "fingers" {finger: its pieces in the
    bundle (the finger body's pads)}, "fingers_rigid" {finger: its pieces at the closed command as rigid parts of the
    end-effector body (a description of the unit, the works' own form)}; robot.py adds "kit_hand" (the kit body's own
    pieces: a model with the kit's hand)."""
    b = hand["body"]
    return {"palm": ["col_%s_%03d" % (b, i) for i in range(len(hand["palm_collision"]))],
            "fingers": {f["name"]: list(f["pads"]) for f in hand["fingers"]},
            "fingers_rigid": {f["name"]: ["col_%s_%s_%03d" % (b, f["name"], i) for i in range(len(f["collision"]))]
                              for f in hand["fingers"]}}


def descriptor_part(hand):
    """The end effector in robot.json's form."""
    inner, outer = hand["fingers"][0], hand["fingers"][1]
    pairs = [[a, b] for a in inner["pads"] for b in outer["pads"]]
    return {"module": hand["module"], "body": hand["body"], "actuator": hand["actuator"],
            "ctrl_open": hand["ctrl_open"], "ctrl_closed": hand["ctrl_closed"],
            "pad_geoms": inner["pads"] + outer["pads"],
            "opening": {"kind": "pad_distance", "pairs": pairs},
            "fingers": [{"name": f["name"], "body": f["body"], "joint": f["joint"], "range_rad": f["range"],
                         "pads": f["pads"]} for f in hand["fingers"]],
            "collision_geoms": hand_geom_names(hand),
            "grip_joint": inner["joint"], "coupled_joint": outer["joint"],
            "command": "0 open (finger angle %.4f rad) .. 1 closed (%.4f rad), linear in the angle"
                       % (hand["ctrl_open"], hand["ctrl_closed"]),
            "fingers_modelled": True}


def _fmt_angle(a):
    return "%.6g" % float(a)


__all__ = ["HandError", "hand_of", "palm_inertial", "finger_pose_xml", "write_meshes", "open_angles",
           "descriptor_part", "MESH_DIR", "math"]
