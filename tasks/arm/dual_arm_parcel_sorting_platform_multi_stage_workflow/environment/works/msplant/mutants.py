"""Mutants of a description hand-in (for the gate's proofs): a copy of the hand-in with one fault put in.

`make(src_dir, dst_dir, kind, size, target)` writes the mutant; mesh files are hard links to the source's.
  zero      calibration: zero_offset_rad of joint `target` moved by `size` degrees
  link      the distal body of joint `target` moved by `size` mm along the link (from the previous joint's anchor)
  mass      every body of arm `target` heavier by the fraction `size` (inertia scaled alike)
  nocol     the collision geoms of the bodies of link `target` (index) removed
  bloat     the collision pieces of the bodies of link `target` grown by `size` mm (every vertex pushed out from the
            piece's centroid by that distance; new mesh files)
  nocol_all the collision geoms of every link removed
  grow_all  every collision piece grown by `size` mm: the convex hull of the piece's faces each moved out along its
            normal by that distance (new mesh files)
  shift     the collision geoms of link `target` (index) moved by `size` mm along an axis of the link's frame
            (`target` "<index>:<x|y|z>")
  nocol_hands  the hands' collision geoms removed (robot.json's lists, the form of a description of the unit:
            the palm's and the closed fingers' pieces)
  reframe   the frame of link `target`'s body moved by `size` mm along an axis of its own frame (`target`
            "<index>:<x|y|z>") with everything the body holds (geoms, sites, joints, its inertial and its child
            bodies) moved back by as much: every piece, site, axis and mass stays where it was in the world
  force     the force range of joint `target`'s actuator multiplied by `size`
  unlimited the force range of joint `target`'s actuator removed
  range     the range of joint `target` widened by `size` degrees at both ends
The description is the link-level form (one body per link under the link's name, see robot.links_doc).

`numeric(src_dir, dst_dir, field, value)` writes a copy with one number replaced by `value` (a text such as "nan",
"inf", "-inf", "1e999" or "-5"): field one of NUMERIC_FIELDS (an actuator's gain or force range, a joint's range,
friction, damping or reflected inertia, a tool site's position or orientation, a link's mass or inertia, a mesh's
scale, the calibration's zero or sign).
"""
import json
import math
import os
import shutil

import numpy as np


def _clone(src, dst):
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        os.makedirs(os.path.join(dst, rel), exist_ok=True)
        for fn in files:
            s = os.path.join(root, fn)
            d = os.path.join(dst, rel, fn)
            if fn in ("robot.xml", "calibration.json"):
                shutil.copyfile(s, d)
            else:
                os.link(s, d)


def _grow_stl(path, delta):
    """Rewrite a binary STL with every vertex moved `delta` away from the vertices' centroid (a new file)."""
    with open(path, "rb") as f:
        data = f.read()
    n = int.from_bytes(data[80:84], "little")
    dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec = np.frombuffer(data[84:84 + 50 * n], dtype=dt).copy()
    v = rec["v"].reshape(-1, 3).astype(float)
    c = v.mean(axis=0)
    r = v - c
    nr = np.linalg.norm(r, axis=1, keepdims=True)
    v2 = c + r * (1.0 + delta / np.maximum(nr, 1e-9))
    rec["v"] = v2.reshape(-1, 3, 3).astype("<f4")
    os.unlink(path)
    with open(path, "wb") as f:
        f.write(data[:84])
        f.write(rec.tobytes())


def _grow_hull_stl(path, delta):
    """Rewrite a binary STL as the convex hull of its piece's faces each moved `delta` out along its normal."""
    from scipy.spatial import ConvexHull
    with open(path, "rb") as f:
        data = f.read()
    n = int.from_bytes(data[80:84], "little")
    dt = np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    v = np.frombuffer(data[84:84 + 50 * n], dtype=dt)["v"].reshape(-1, 3).astype(float)
    h = ConvexHull(v)
    pts = np.concatenate([h.points[s_] + delta * e[:3] for s_, e in zip(h.simplices, h.equations)])
    h2 = ConvexHull(pts)
    tris = h2.points[h2.simplices]
    c = h2.points[h2.vertices].mean(axis=0)
    nrm = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    flip = np.einsum("ij,ij->i", nrm, tris.mean(axis=1) - c) < 0
    tris[flip] = tris[flip][:, ::-1]
    rec = np.zeros(len(tris), dtype=dt)
    rec["v"] = tris.astype("<f4")
    os.unlink(path)
    with open(path, "wb") as f:
        f.write(b"\0" * 80 + np.array([len(tris)], "<u4").tobytes() + rec.tobytes())


def make(src_dir, dst_dir, kind, size, target, robot_json):
    import mujoco
    _clone(src_dir, dst_dir)
    xml = os.path.join(dst_dir, "robot.xml")
    if kind == "zero":
        p = os.path.join(dst_dir, "calibration.json")
        cal = json.load(open(p))
        cal["joints"][target]["zero_offset_rad"] += math.radians(size)
        json.dump(cal, open(p, "w"), indent=1, sort_keys=True)
        return dst_dir
    spec = mujoco.MjSpec.from_file(xml)
    rj = robot_json
    if kind == "link":
        j = rj["joints"][target]
        arm = rj["arms"][j["arm"]]["joints"]
        i = arm.index(target)
        body = j["link"]
        b = spec.body(body)
        m = spec.compile()
        d = mujoco.MjData(m)
        mujoco.mj_kinematics(m, d)
        ja = d.xanchor[m.joint(target).id]
        jp = d.xanchor[m.joint(arm[i - 1]).id] if i > 0 else d.xpos[m.body(rj["base"]["subtree_root"]).id]
        v = ja - jp
        v = v / max(np.linalg.norm(v), 1e-9)
        par = m.body_parentid[m.body(body).id]
        Rp = d.xmat[par].reshape(3, 3)
        b.pos = (np.asarray(b.pos) + Rp.T @ v * size * 1e-3).tolist()
    elif kind == "mass":
        side = target
        names = [L["name"] for L in rj["links"] if L["arm"] == side]
        for bn in names:
            b = spec.body(bn)
            if b.mass > 0:
                b.mass = b.mass * (1.0 + size)
                b.fullinertia = (np.asarray(b.fullinertia) * (1.0 + size)).tolist()
    elif kind in ("nocol", "bloat"):
        names = {rj["links"][int(target)]["name"]}
        for g in list(spec.geoms):
            if g.parent.name in names and (g.contype or g.conaffinity):
                if kind == "nocol":
                    spec.delete(g)
                else:
                    mesh = spec.mesh(g.meshname)
                    rel = mesh.file
                    path = os.path.join(dst_dir, rel)
                    _grow_stl(path, size * 1e-3)
    elif kind in ("nocol_all", "grow_all"):
        done = set()
        for g in list(spec.geoms):
            if g.contype or g.conaffinity:
                if kind == "nocol_all":
                    spec.delete(g)
                elif g.meshname and g.meshname not in done:
                    done.add(g.meshname)
                    _grow_hull_stl(os.path.join(dst_dir, spec.mesh(g.meshname).file), size * 1e-3)
    elif kind == "shift":
        li, ax = str(target).split(":")
        names = {rj["links"][int(li)]["name"]}
        e = {"x": 0, "y": 1, "z": 2}[ax]
        for g in list(spec.geoms):
            if g.parent.name in names and (g.contype or g.conaffinity):
                p = np.asarray(g.pos, float).copy()
                p[e] += size * 1e-3
                g.pos = p.tolist()
    elif kind == "nocol_hands":
        names = set()
        for a in rj["arms"].values():
            cg = a["end_effector"]["collision_geoms"]
            names.update(cg["palm"])
            for v in cg["fingers_rigid"].values():
                names.update(v)
        for g in list(spec.geoms):
            if g.name in names:
                spec.delete(g)
    elif kind == "reframe":
        li, ax = str(target).split(":")
        b = spec.body(rj["links"][int(li)]["name"])
        e = np.zeros(3)
        e[{"x": 0, "y": 1, "z": 2}[ax]] = size * 1e-3
        q = np.asarray(b.quat, float)
        R = np.zeros(9)
        mujoco.mju_quat2Mat(R, q / np.linalg.norm(q))
        b.pos = (np.asarray(b.pos, float) + R.reshape(3, 3) @ e).tolist()
        for el in list(b.geoms) + list(b.sites) + list(b.joints) + list(b.bodies):
            el.pos = (np.asarray(el.pos, float) - e).tolist()
        b.ipos = (np.asarray(b.ipos, float) - e).tolist()
    elif kind in ("force", "unlimited"):
        for a in spec.actuators:
            if a.target == target:
                if kind == "force":
                    a.forcerange = (np.asarray(a.forcerange) * size).tolist()
                else:
                    import mujoco as _mj
                    a.forcelimited = _mj.mjtLimited.mjLIMITED_FALSE
    elif kind == "range":
        j = spec.joint(target)
        j.range = [j.range[0] - math.radians(size), j.range[1] + math.radians(size)]
    else:
        raise ValueError(kind)
    with open(xml, "w", encoding="utf-8") as f:
        f.write(spec.to_xml())
    return dst_dir


NUMERIC_FIELDS = ("gain", "gear", "forcerange", "jointrange", "friction", "damping", "armature", "site_pos", "site_quat",
                  "mass", "inertia", "mesh_scale", "cal_zero", "cal_sign")


def _sub_first(text, tag, attr, new_value, after=0):
    """The text with the first <tag ...> element at or after `after` getting attr="new_value"."""
    import re
    m = re.compile(r"<%s\b[^>]*>" % tag).search(text, after)
    if m is None:
        raise ValueError("no <%s> element" % tag)
    el = m.group(0)
    if re.search(r'\b%s="[^"]*"' % attr, el):
        el2 = re.sub(r'\b%s="[^"]*"' % attr, '%s="%s"' % (attr, new_value), el, count=1)
    else:
        el2 = el[:-2] + ' %s="%s"/>' % (attr, new_value) if el.endswith("/>") else el[:-1] + ' %s="%s">' % (attr, new_value)
    return text[:m.start()] + el2 + text[m.end():]


def numeric(src_dir, dst_dir, field, value):
    _clone(src_dir, dst_dir)
    xml = os.path.join(dst_dir, "robot.xml")
    if field in ("cal_zero", "cal_sign"):
        p = os.path.join(dst_dir, "calibration.json")
        cal = json.load(open(p))
        j = sorted(cal["joints"])[0]
        cal["joints"][j]["zero_offset_rad" if field == "cal_zero" else "sign"] = float(value)
        with open(p, "w") as f:
            json.dump(cal, f, indent=1, sort_keys=True)          # NaN and Infinity as their JSON-like tokens
        return dst_dir
    text = open(xml, encoding="utf-8").read()
    v = value
    if field == "gain":
        text = _sub_first(text, "general", "gainprm", v)
    elif field == "gear":
        text = _sub_first(text, "general", "gear", v)
    elif field == "forcerange":
        text = _sub_first(text, "general", "forcerange", "-1 %s" % v)
    elif field == "jointrange":
        text = _sub_first(text, "joint", "range", "-0.5 %s" % v, after=text.index("<worldbody"))
    elif field == "friction":
        text = _sub_first(text, "joint", "frictionloss", v, after=text.index("<worldbody"))
    elif field == "damping":
        text = _sub_first(text, "joint", "damping", v, after=text.index("<worldbody"))
    elif field == "armature":
        text = _sub_first(text, "joint", "armature", v, after=text.index("<worldbody"))
    elif field == "site_pos":
        text = _sub_first(text, "site", "pos", "%s 0 0" % v, after=text.index("<worldbody"))
    elif field == "site_quat":
        text = _sub_first(text, "site", "quat", "%s 0 0 0" % v, after=text.index("<worldbody"))
    elif field == "mass":
        text = _sub_first(text, "inertial", "mass", v, after=text.index("<body", text.index("<body") + 1))
    elif field == "inertia":
        text = _sub_first(text, "inertial", "fullinertia", "%s %s %s 0 0 0" % (v, v, v),
                          after=text.index("<body", text.index("<body") + 1))
    elif field == "mesh_scale":
        text = _sub_first(text, "mesh", "scale", "%s 1 1" % v)
    else:
        raise ValueError(field)
    with open(xml, "w", encoding="utf-8") as f:
        f.write(text)
    return dst_dir
