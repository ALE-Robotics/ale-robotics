"""The requirements hand-in (stage 01): `requirements.json`, `bom.json`, `sketch.json`, and its review.

requirements.json  {"format": "ms-requirements/1", "work_window_S": {"x": [lo, hi], "y": [..], "z": [..]},
                    "payload_kg": m, "push_N": f, "tool_speed_m_s": v, "cycle_s": t}
                   the duty the designer derived for the station (each figure at least as demanding as the
                   requirement specification's)
bom.json           {"format": "ms-bom/1", "joints": {joint: catalogue joint module id},
                    "end_effectors": {"left": catalogue id, "right": catalogue id}}
sketch.json        {"format": "ms-sketch/1", "mount": {"xyz": [x, y, z], "yaw_deg": a},
                    "arms": {arm: {"joints": [{"name", "pivot": [x, y, z], "axis": [x, y, z], "range": [lo, hi]}, ...],
                                   "links": [{"mass_kg": m, "com": [x, y, z]}, ...]   (link i moved by joint i),
                                   "tool": {"pos": [x, y, z], "z_axis": [..], "x_axis": [..]}}},
                    "park": {joint: rad}}
                   positions in the robot frame R at the design zero (m); the link masses are the designer's estimates
                   (everything the link carries: structure, modules, the end effector on the last link)

    items, data = review_handin(handin_dir, catalogue, standard, urs)
"""
import json
import math
import os
import re

import numpy as np

from . import sizing


def _item(iid, ok, text):
    return {"id": iid, "ok": bool(ok), "public": text}


def _load(path, name, items):
    from . import gateutil
    p = os.path.join(path, name)
    if not os.path.isfile(p) or os.path.islink(p):
        items.append(_item("file.%s" % name, False, "%s missing (a regular file of the hand-in)" % name))
        return None
    gateutil.at("reading %s" % name, name)
    try:
        obj = gateutil.load_json_file(p, max_bytes=1 << 20)
    except ValueError as e:
        items.append(_item("file.%s" % name, False, "%s is not taken: %s" % (name, e)))
        return None
    if not isinstance(obj, dict):
        items.append(_item("file.%s" % name, False, "%s must hold a JSON object" % name))
        return None
    return obj


def _vec(x):
    from . import gateutil
    if not (isinstance(x, list) and len(x) == 3 and all(gateutil.finite(v) for v in x)):
        return None
    return np.asarray(x, float)


def _num(x):
    from . import gateutil
    return float(x) if gateutil.finite(x) else None


def _range(r):
    from . import gateutil
    return isinstance(r, list) and len(r) == 2 and all(gateutil.finite(v) for v in r)


def check_requirements(req, urs):
    items = []
    if req.get("format") != "ms-requirements/1":
        items.append(_item("requirements.format", False, "requirements.json: format must be ms-requirements/1"))
    du = urs["duty"]
    for key, cmp_, unit in (("payload_kg", ">=", "kg"), ("push_N", ">=", "N"), ("tool_speed_m_s", ">=", "m/s"), ("cycle_s", "<=", "s")):
        if du.get(key) is None:
            continue
        v = _num(req.get(key))
        if v is None or v < 0:
            items.append(_item("requirements.%s" % key, False, "requirements.json: %s missing or not a finite number >= 0" % key))
            continue
        ok = v >= du[key] - 1e-9 if cmp_ == ">=" else v <= du[key] + 1e-9
        items.append(_item("requirements.%s" % key, ok, "requirements.json: %s = %g %s %s the station's rated duty (%g %s)"
                           % (key, v, unit, "covers" if ok else "does NOT cover", du[key], unit)))
    ww = req.get("work_window_S")
    ok = isinstance(ww, dict)
    for ax in ("x", "y", "z"):
        r = ww.get(ax) if isinstance(ww, dict) else None
        u = du["work_window_S"][ax]
        if not (_range(r) and r[0] <= u[0] + 1e-9 and r[1] >= u[1] - 1e-9):
            ok = False
    items.append(_item("requirements.work_window", ok, "requirements.json: the work window %s the station's (%s)"
                       % ("contains" if ok else "does NOT contain", du["work_window_S"])))
    return items


def check_bom_sketch(bom, sk, cat, std):
    items = []
    topo = std["topology"]
    jm, ee = cat["joint_modules"], cat["end_effectors"]
    if bom.get("format") != "ms-bom/1":
        items.append(_item("bom.format", False, "bom.json: format must be ms-bom/1"))
    if not isinstance(bom.get("joints"), dict) or not isinstance(bom.get("end_effectors"), dict):
        items.append(_item("bom.shape", False, "bom.json: joints and end_effectors must be objects"))
        return items
    if sk.get("format") != "ms-sketch/1":
        items.append(_item("sketch.format", False, "sketch.json: format must be ms-sketch/1"))
    arms = sk.get("arms")
    if not isinstance(arms, dict) or sorted(arms) != sorted(topo["arms"]) or not all(isinstance(A, dict) for A in arms.values()):
        items.append(_item("sketch.arms", False, "sketch.json: arms must be an object with exactly %s, each an object" % topo["arms"]))
        return items
    mt = sk.get("mount")
    if not isinstance(mt, dict) or _vec(mt.get("xyz")) is None or _num(mt.get("yaw_deg")) is None:
        items.append(_item("sketch.mount", False, "sketch.json: mount needs xyz (3 finite numbers) and yaw_deg"))
    prefix = {"left": "l", "right": "r"}
    refused = {"joints": set(), "end_effectors": set()}      # the BOM's entries that an item below refuses
    for arm, A in arms.items():
        js = A.get("joints")
        if not isinstance(js, list) or not all(isinstance(j, dict) for j in js):
            items.append(_item("sketch.%s.joints" % arm, False, "arm %s: joints must be a list of objects" % arm))
            continue
        lo, hi = topo["joints_per_arm"]
        items.append(_item("sketch.%s.joints" % arm, lo <= len(js) <= hi, "arm %s: %d joints (%d to %d allowed)" % (arm, len(js), lo, hi)))
        for i, j in enumerate(js):
            want = "%s_j%d" % (prefix[arm], i + 1)
            bad = []
            if j.get("name") != want:
                bad.append("name %r (the standard names it %s)" % (j.get("name"), want))
            if _vec(j.get("pivot")) is None:
                bad.append("pivot (3 finite numbers)")
            ax = _vec(j.get("axis"))
            if ax is None or np.linalg.norm(ax) < 1e-9:
                bad.append("axis (a non-zero 3-vector)")
            r = j.get("range")
            if not (_range(r) and r[0] < r[1] and r[0] <= 0 <= r[1] and r[1] - r[0] <= 2 * math.pi + 1e-9):
                bad.append("range (lo < 0 < hi, span <= 2 pi)")
            if bad:
                items.append(_item("sketch.%s.%s" % (arm, want), False, "arm %s joint %d: %s" % (arm, i + 1, "; ".join(bad))))
        links = A.get("links")
        if not isinstance(links, list) or not all(isinstance(L, dict) for L in links):
            items.append(_item("sketch.%s.links" % arm, False, "arm %s: links must be a list of objects" % arm))
            links = []
        elif len(links) != len(js):
            items.append(_item("sketch.%s.links" % arm, False, "arm %s: %d links for %d joints" % (arm, len(links), len(js))))
        for i, L in enumerate(links):
            m = _num(L.get("mass_kg"))
            if m is None or m <= 0 or m > 1000 or _vec(L.get("com")) is None:
                items.append(_item("sketch.%s.link%d" % (arm, i + 1), False, "arm %s link %d: needs mass_kg (0 to 1000 kg) and com (3 finite numbers)" % (arm, i + 1)))
        t = A.get("tool")
        t = t if isinstance(t, dict) else {}
        z, x = _vec(t.get("z_axis")), _vec(t.get("x_axis"))
        if _vec(t.get("pos")) is None or z is None or x is None or np.linalg.norm(z) < 1e-9 or np.linalg.norm(x) < 1e-9 \
                or abs(float(np.dot(z, x))) > 1e-3 * np.linalg.norm(z) * np.linalg.norm(x):
            items.append(_item("sketch.%s.tool" % arm, False, "arm %s: tool needs pos, z_axis and an x_axis at right angles to it" % arm))
        # the BOM: a catalogue module per joint and an end effector per arm
        msum = 0.0
        for k, j in enumerate(js):
            mid = bom["joints"].get(j.get("name")) if isinstance(j.get("name"), str) else None
            ok = isinstance(mid, str) and mid in jm
            if not ok:
                if isinstance(j.get("name"), str):
                    refused["joints"].add(j["name"])
                items.append(_item("bom.%s" % gateutil_safe(j.get("name")), False, "bom.json: joint %s has %r, not a joint module of the catalogue" % (j.get("name"), mid)))
            elif k > 0:
                # every module but the first joint's (which may sit on the base) moves with the arm
                msum += float(jm[mid]["figures"]["mass_kg"])
        e = bom["end_effectors"].get(arm)
        if not isinstance(e, str) or e not in ee:
            refused["end_effectors"].add(arm)
            items.append(_item("bom.%s_end_effector" % arm, False, "bom.json: arm %s end effector %r is not in the catalogue" % (arm, e)))
        else:
            msum += float(ee[e]["figures"]["mass_kg"])
        est = sum(_num(L.get("mass_kg")) or 0.0 for L in links)
        items.append(_item("sketch.%s.mass_floor" % arm, est >= msum - 1e-9, "arm %s: estimated moving mass %.3f kg against the moving bought modules alone (joints 2 on and the end effector) %.3f kg"
                           % (arm, est, msum)))
    for j in bom["joints"]:
        if not any(j == jj.get("name") for A in arms.values() for jj in (A.get("joints") if isinstance(A.get("joints"), list) else []) if isinstance(jj, dict)):
            refused["joints"].add(j)
            items.append(_item("bom.%s" % gateutil_safe(j), False, "bom.json: joint %s is not in the sketch" % j))
    # an entry that is no string and that no item above refuses (an extra entry of end_effectors): the BOM of a passed
    # review holds strings only
    loose = ["%s.%s" % (part, gateutil_safe(k)) for part in ("joints", "end_effectors") for k, v in bom[part].items()
             if not isinstance(v, str) and k not in refused[part]]
    if loose:
        items.append(_item("bom.entries", False, "bom.json: " + "; ".join("%s must be a string" % k for k in loose[:3])
                           + ("; and %d more" % (len(loose) - 3) if len(loose) > 3 else "")))
    park = sk.get("park")
    park = park if isinstance(park, dict) else {}
    for arm, A in arms.items():
        for j in A.get("joints") if isinstance(A.get("joints"), list) else []:
            if not isinstance(j, dict):
                continue
            q = _num(park.get(j.get("name"))) if isinstance(j.get("name"), str) else None
            r = j.get("range")
            if q is None or not _range(r) or not (r[0] <= q <= r[1]):
                items.append(_item("sketch.park.%s" % gateutil_safe(j.get("name")), False, "sketch.json: park of %s missing or outside its range" % j.get("name")))
    return items


def gateutil_safe(x):
    from . import gateutil
    return gateutil.safe_id(str(x))


def site_bay():
    """the robot bay of the site's public sheet, in the procedure's form"""
    from msstation import install
    s = install.load_site()
    b = s["robot_bay"]
    return {"robot_keep_in_S": {"x": b["x"], "y": b["y"], "z": b["z"]}}


def review_handin(handin_dir, cat, std, urs):
    from . import gateutil
    items = []
    req = _load(handin_dir, "requirements.json", items)
    bom = _load(handin_dir, "bom.json", items)
    sk = _load(handin_dir, "sketch.json", items)
    if req is None or bom is None or sk is None:
        return items, {}
    gateutil.at("checking requirements.json", "requirements.json")
    items += check_requirements(req, urs)
    gateutil.at("checking bom.json and sketch.json", "sketch.json")
    items += check_bom_sketch(bom, sk, cat, std)
    if any(not i["ok"] for i in items if i["id"].startswith(("sketch.", "bom.", "file."))):
        return items, {}
    gateutil.at("the acceptance procedure on the sketch", "sketch.json")
    robot = sizing.robot_from_sketch(sk)
    modules = dict(bom["joints"])
    r = sizing.acceptance(robot, urs, cat, modules, sk.get("park") or {}, bay=site_bay())
    items += r["items"]
    return items, {"poses": r["poses"]}


def sketch_from_kit(kit, urs):
    """a requirements hand-in written from a compiled kit (the works' masses): (requirements, bom, sketch) dicts; the
    duty as the specification states it, each joint's module and each arm's end effector, link masses and centres
    of the bodies rigidly joined to each joint's distal side"""
    req = {"format": "ms-requirements/1"}
    req.update({k: urs["duty"][k] for k in ("work_window_S", "payload_kg", "push_N", "tool_speed_m_s", "cycle_s") if k in urs["duty"]})
    bom = {"format": "ms-bom/1", "joints": {j: v["motor"] for j, v in kit["joints"].items()},
           "end_effectors": {t["arm"]: t["end_effector"] for t in kit["tools"].values()}}
    bodies = kit["bodies"]
    link = {b: bb.get("link") or b for b, bb in bodies.items()}
    arms = {}
    for arm, js in kit["chains"].items():
        joints, links = [], []
        for j in js:
            v = kit["joints"][j]
            joints.append({"name": j, "pivot": v["anchor_arm"], "axis": v["axis_arm"], "range": v["range"]})
            dl = link[kit["joint_links"][j][1]]
            M, mom = 0.0, np.zeros(3)
            for b, bb in bodies.items():
                if link[b] == dl and bb["mass_kg"] > 0:
                    m = float(bb["mass_kg"])
                    M += m
                    mom += m * (np.asarray(bb["T_design_arm"], float)[:3, 3] + np.asarray(bb["com_m"], float))
            links.append({"mass_kg": round(M, 4), "com": (mom / max(M, 1e-12)).round(5).tolist()})
        t = kit["tools"][arm + "_tool"]
        o = np.asarray(bodies[t["body"]]["T_design_arm"], float)[:3, 3]
        arms[arm] = {"joints": joints, "links": links,
                     "tool": {"pos": (o + np.asarray(t["pos_m"], float)).round(6).tolist(), "z_axis": t["z_axis"], "x_axis": t["x_axis"]}}
    mt = kit["mount"]
    sk = {"format": "ms-sketch/1", "mount": dict(mt), "arms": arms, "park": dict(kit["park"])}
    return req, bom, sk
