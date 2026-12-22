"""The as-built unit: how the one robot made from a kit differs from its design.

`draw(kit, key) -> asbuilt` (a json-able dict), deterministic from the 32-byte key: each entity (a joint module, a
body, a link, a mate, a camera) has its own keyed stream, so the draw of one entity does not depend on how many others
the kit has. The ranges are `profile.json`'s; `documents()` returns the sentences printed for the engineer.

asbuilt = {
  "format": "ms-asbuilt/1", "kit_sha256": <digest of the kit's canonical json>,
  "modules": {joint: {"zero_offset_rad", "torque_scale", "torque_offset_Nm", "frictionloss", "damping", "armature",
                      "stop_lo_rad", "stop_hi_rad", "sense"}},
  "bodies":  {body: {"mass_factor", "com_offset_m": [3]}},
  "harness": {link root body: {"mass_kg", "pos_arm_m": [3]}},
  "mates":   {mate id: {"kind", "clock_rad", "shift_m": [3], "tilt_rad": [2]}},
  "cameras": {arm: {"shift_m": [3], "rotvec_rad": [3]}}  (in the end effector's frame; q_installed = dq * q_drawing),
}
"""
import hashlib
import json
import math
import os

import numpy as np

from . import kitread
from .keyed import Stream
from .modules import module_specs

_HERE = os.path.dirname(os.path.abspath(__file__))
DEG = math.pi / 180.0


def profile():
    with open(os.path.join(_HERE, "profile.json"), "r", encoding="utf-8") as f:
        return json.load(f)


def documents():
    """{item: sentence} of the profile, for the engineer's documents."""
    return {k: v["document"] for k, v in profile()["items"].items()}


def kit_digest(kit):
    clean = {k: v for k, v in kit.items() if k != "dir"}
    return hashlib.sha256(json.dumps(clean, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _module_bodies(kit, S):
    out = set()
    for jn, ji in S.joint.items():
        out.add(ji["case_body"])
        out.add(ji["hinge_body"])
    for b, bb in kit["bodies"].items():
        if bb.get("rotor_of"):
            out.add(b)
    return out


def _link_box(kit_dir, kit, S, li):
    """Axis-aligned box (robot frame, design zero) of a link's collision pieces, or of its bodies' origins."""
    pts = []
    for b in S.links[li]["bodies"]:
        bb = kit["bodies"][b]
        T = kitread.T_of(bb)
        pts.append(T[:3, 3])
        if kit_dir is None:
            continue
        for f in bb.get("collision", [])[:400]:
            v = _stl_vertices(os.path.join(kit_dir, f))
            if v is not None and len(v):
                pts.extend((T[:3, :3] @ v.T).T + T[:3, 3])
    P = np.asarray(pts, float).reshape(-1, 3)
    return P.min(axis=0), P.max(axis=0)


def _stl_vertices(path):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if len(data) >= 84 and not data[:5].lower().startswith(b"solid"):
        n = int.from_bytes(data[80:84], "little")
        if len(data) >= 84 + 50 * n:
            rec = np.frombuffer(data[84:84 + 50 * n], dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]))
            return rec["v"].reshape(-1, 3).astype(float)
    vs = []
    for line in data.decode("ascii", "ignore").splitlines():
        t = line.split()
        if len(t) == 4 and t[0] == "vertex":
            vs.append([float(t[1]), float(t[2]), float(t[3])])
    return np.asarray(vs, float) if vs else None


def draw(kit, key, kit_dir=None, catalogue=None):
    """The as-built unit of `kit` for `key` (bytes). `kit_dir` (optional) lets the harness placement use the link's
    collision pieces for its bounding box; without it the bodies' origins are used. `catalogue`: the works'
    catalogue (dict) when there is one."""
    if kit_dir is None:
        kit_dir = kit.get("dir")
    S = kitread.structure(kit)
    specs = module_specs(kit, S, catalogue)
    items = profile()["items"]
    out = {"format": "ms-asbuilt/1", "kit_sha256": kit_digest(kit), "modules": {}, "bodies": {}, "harness": {},
           "mates": {}, "cameras": {}}
    for jn in S.joints:
        st = Stream(key, "asbuilt/module/" + jn)
        spec = specs[jn]
        nh = spec["nominal_hinge"]
        z = st.symmetric(items["module_zero_deg"]["draw"]["half"]) * DEG
        it = items["module_torque_scale"]["draw"]
        k = st.uniform(it["lo"], it["hi"])
        b = st.symmetric(items["module_torque_offset"]["draw"]["half"] * spec["peak_Nm"])
        it = items["module_friction"]["draw"]
        fr = nh["frictionloss"] * st.log_uniform(it["lo"], it["hi"])
        it = items["module_damping"]["draw"]
        dm = nh["damping"] * st.uniform(it["lo"], it["hi"])
        it = items["module_armature"]["draw"]
        ar = nh["armature"] * st.uniform(it["lo"], it["hi"])
        hs = items["joint_stop_deg"]["draw"]["half"] * DEG
        lo, hi = S.joint[jn]["range"]
        out["modules"][jn] = {"zero_offset_rad": z, "torque_scale": k, "torque_offset_Nm": b, "frictionloss": fr,
                              "damping": dm, "armature": ar, "stop_lo_rad": lo + st.symmetric(hs),
                              "stop_hi_rad": hi + st.symmetric(hs), "sense": S.joint[jn]["sense"]}
    modb = _module_bodies(kit, S)
    it = items["body_mass_frac"]["draw"]
    hc = items["body_com_mm"]["draw"]["half"] * 1e-3
    for bn in S.bodies:
        st = Stream(key, "asbuilt/body/" + bn)
        half = it["half_module"] if bn in modb else it["half_structural"]
        f = 1.0 + st.symmetric(half)
        c = [st.symmetric(hc), st.symmetric(hc), st.symmetric(hc)]
        if float(kit["bodies"][bn].get("mass_kg", 0.0)) <= 0.0:
            f, c = 1.0, [0.0, 0.0, 0.0]
        out["bodies"][bn] = {"mass_factor": f, "com_offset_m": c}
    it = items["link_harness"]["draw"]
    for li, L in enumerate(S.links):
        if li == 0:
            continue
        st = Stream(key, "asbuilt/harness/" + L["root"])
        m = st.uniform(it["lo"], it["hi"])
        lo, hi = _link_box(kit_dir, kit, S, li)
        p = [float(lo[i] + (hi[i] - lo[i]) * st.uniform()) for i in range(3)]
        out["harness"][L["root"]] = {"mass_kg": m, "pos_arm_m": p}
    fl = items["mate_flange"]["draw"]
    se = items["mate_seat"]["draw"]
    for mm in kit.get("mates") or []:
        st = Stream(key, "asbuilt/mate/" + mm["id"])
        if mm.get("kind") == "flange":
            r = fl["radial_mm"] * 1e-3
            out["mates"][mm["id"]] = {"kind": "flange", "clock_rad": st.symmetric(fl["clock_deg"]) * DEG,
                                      "shift_m": [st.symmetric(r), st.symmetric(r), 0.0],
                                      "tilt_rad": [st.symmetric(fl["tilt_deg"]) * DEG, st.symmetric(fl["tilt_deg"]) * DEG]}
        else:
            r = se["shift_mm"] * 1e-3
            out["mates"][mm["id"]] = {"kind": mm.get("kind", "seat"), "clock_rad": st.symmetric(se["turn_deg"]) * DEG,
                                      "shift_m": [st.symmetric(r), st.symmetric(r), st.symmetric(r)],
                                      "tilt_rad": [st.symmetric(se["turn_deg"]) * DEG, st.symmetric(se["turn_deg"]) * DEG]}
    cm = items["camera_mount"]["draw"]
    for side in S.arms:
        st = Stream(key, "asbuilt/camera/" + side)
        d = st.unit_vector()
        r = cm["position_mm"] * 1e-3 * st.uniform(cm["min_frac"], 1.0)
        ax = st.unit_vector()
        a = cm["angle_deg"] * DEG * st.uniform(cm["min_frac"], 1.0)
        out["cameras"][side] = {"shift_m": [float(c * r) for c in d], "rotvec_rad": [float(c * a) for c in ax]}
    return out


def nominal(kit, catalogue=None):
    """The design as released: no deviation (zero offsets 0, torque scale 1, catalogue friction, design stops)."""
    S = kitread.structure(kit)
    specs = module_specs(kit, S, catalogue)
    out = {"format": "ms-asbuilt/1", "kit_sha256": kit_digest(kit), "modules": {}, "bodies": {}, "harness": {},
           "mates": {}, "cameras": {}}
    for jn in S.joints:
        nh = specs[jn]["nominal_hinge"]
        lo, hi = S.joint[jn]["range"]
        out["modules"][jn] = {"zero_offset_rad": 0.0, "torque_scale": 1.0, "torque_offset_Nm": 0.0,
                              "frictionloss": nh["frictionloss"], "damping": nh["damping"], "armature": nh["armature"],
                              "stop_lo_rad": lo, "stop_hi_rad": hi, "sense": S.joint[jn]["sense"]}
    for bn in S.bodies:
        out["bodies"][bn] = {"mass_factor": 1.0, "com_offset_m": [0.0, 0.0, 0.0]}
    for side in S.arms:
        out["cameras"][side] = {"shift_m": [0.0, 0.0, 0.0], "rotvec_rad": [0.0, 0.0, 0.0]}
    return out
