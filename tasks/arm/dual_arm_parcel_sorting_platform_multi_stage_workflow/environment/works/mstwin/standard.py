"""The gate's own instruments on a twin description (``handin_child`` output, or the truth's): every model here is
built by this module from numbers, with fixed options, whatever the twin's file said.

  probe model   the twin's collision geoms, static, by role in geom groups (1 structure, 2 belt, 3 floor): rays
  belt          the belt's top plane, edges, ends and travel from its surface box and its slide axis (analytic)
  belt motion   the standard simulation: static station, the belt kinematic on its slide (the gate drives it), one
                reference box riding it (running or indexing), fixed contact values
  sweeps        a sphere moved along a straight segment: does it meet the station's structure
  free lines    straight lines through space the station keeps free: does any part of the twin's structure lie on
                one (a crossing of a surface along it, or its start inside a solid)
  cameras       pinhole projection through a camera model (site.json form) and through an MJCF camera
  measure       every reading of one attempt's probes on a description (run in the parser child on a hand-in,
                in the works on the station's own reference twin)
"""

from __future__ import annotations

import math

import mujoco
import numpy as np

__all__ = ["ProbeModel", "belt_frame", "belt_quantities", "simulate_box", "SweepModel", "project",
           "mjcf_camera_model", "measure", "free_hits", "self_probes", "finite_or_none", "GROUP_STRUCTURE",
           "GROUP_BELT", "GROUP_FLOOR"]

GROUP_STRUCTURE, GROUP_BELT, GROUP_FLOOR, GROUP_PROBE = 1, 2, 3, 4
OPTIONS = '<option timestep="0.002" integrator="implicitfast" cone="elliptic" impratio="10" iterations="60" ' \
          'ls_iterations="30" tolerance="1e-9"/>'


def _f(v):
    return " ".join(repr(float(x)) for x in v)


def _quat(mat):
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, np.asarray(mat, float).reshape(9))
    return q


def _geom_xml(e, name, group, extra=""):
    t = e["type"]
    q = _quat(e["mat"])
    s = list(e["size"])
    if t == "mesh":
        return '<geom name="%s" type="mesh" mesh="mesh%d" pos="%s" quat="%s" group="%d" %s/>' % (
            name, int(e["mesh"]), _f(e["pos"]), _f(q), group, extra)
    if t == "plane":
        s = [s[0] if s[0] > 0 else 0.0, s[1] if s[1] > 0 else 0.0, max(s[2], 0.01)]
        if s[0] == 0.0 or s[1] == 0.0:
            s = [0.0, 0.0, s[2]]
    elif t in ("sphere",):
        s = s[:1]
    elif t in ("capsule", "cylinder"):
        s = s[:2]
    return '<geom name="%s" type="%s" size="%s" pos="%s" quat="%s" group="%d" %s/>' % (
        name, t, _f(s), _f(e["pos"]), _f(q), group, extra)


def _assets(desc):
    out = []
    for k, v in enumerate(desc.get("meshes") or []):
        out.append('<mesh name="mesh%d" vertex="%s"/>' % (k, _f(np.asarray(v, float).ravel())))
    return ("<asset>%s</asset>" % "".join(out)) if out else ""


# ------------------------------------------------------------------------------------------------ the belt
def belt_frame(desc):
    """(top centre, up, along (downstream), across (toward +x), half sizes along / across / up) of the belt's surface
    box."""
    e = [g for g in desc["geoms"] if g["role"] == "belt"][0]
    R = np.asarray(e["mat"], float).reshape(3, 3)
    h = np.asarray(e["size"], float)
    c = np.asarray(e["pos"], float)
    k_up = int(np.argmax(np.abs(R[2, :])))
    rest = [k for k in range(3) if k != k_up]
    k_along = max(rest, key=lambda k: abs(R[1, k]))
    k_across = [k for k in rest if k != k_along][0]
    up = R[:, k_up] * (1.0 if R[2, k_up] >= 0 else -1.0)
    along = R[:, k_along] * (1.0 if R[1, k_along] >= 0 else -1.0)
    across = R[:, k_across] * (1.0 if R[0, k_across] >= 0 else -1.0)
    top = c + up * h[k_up]
    return top, up, along, across, (float(h[k_along]), float(h[k_across]), float(h[k_up]))


def _plane_z(top, up, x, y):
    if abs(up[2]) < 1e-6:
        return float("nan")
    return float(top[2] - (up[0] * (x - top[0]) + up[1] * (y - top[1])) / up[2])


def _edge_x(top, along, across, half_across, sign, y):
    p0 = top + sign * across * half_across
    if abs(along[1]) < 1e-9:
        return float("nan")
    s = (y - p0[1]) / along[1]
    return float(p0[0] + along[0] * s)


def belt_quantities(desc, xs, ys_plane, ys_edge):
    """The belt's top height at (x, y) pairs, its near and far edges' x at ys_edge, its ends' y, its travel axis."""
    top, up, along, across, (ha, hc, hu) = belt_frame(desc)
    z = [_plane_z(top, up, x, y) for x, y in zip(xs, ys_plane)]
    near = [_edge_x(top, along, across, hc, -1.0, y) for y in ys_edge]
    far = [_edge_x(top, along, across, hc, 1.0, y) for y in ys_edge]
    return {"top_z": z, "near_x": near, "far_x": far,
            "end_down_y": float((top + along * ha)[1]), "end_up_y": float((top - along * ha)[1]),
            "axis": list(desc["belt"]["axis"])}


# ------------------------------------------------------------------------------------------------ rays
class ProbeModel(object):
    """The twin's collision geoms as a static model (no joint, belt at rest); ``ray`` casts against one role."""

    def __init__(self, desc):
        parts = []
        group = {"structure": GROUP_STRUCTURE, "belt": GROUP_BELT, "floor": GROUP_FLOOR}
        for i, e in enumerate(desc["geoms"]):
            parts.append(_geom_xml(e, "g%d" % i, group[e["role"]], 'contype="0" conaffinity="0"'))
        xml = '<mujoco><compiler angle="radian" usethread="false"/>%s<worldbody>%s</worldbody></mujoco>' % (_assets(desc),
                                                                                         "".join(parts))
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = mujoco.MjData(self.model)
        mujoco.mj_kinematics(self.model, self.data)
        self._gid = np.zeros(1, np.int32)

    def ray(self, pnt, vec, group):
        """Distance along the unit direction ``vec`` from ``pnt`` to the first geom of ``group`` (inf: none)."""
        gg = np.zeros(6, np.uint8)
        gg[int(group)] = 1
        v = np.asarray(vec, float)
        v = v / np.linalg.norm(v)
        dist = mujoco.mj_ray(self.model, self.data, np.asarray(pnt, float), v, gg, 1, -1, self._gid)
        return float(dist) if dist >= 0 else float("inf")

    def hit(self, pnt, vec, group):
        """The hit point (None: no hit)."""
        d = self.ray(pnt, vec, group)
        if not math.isfinite(d):
            return None
        v = np.asarray(vec, float)
        return np.asarray(pnt, float) + v / np.linalg.norm(v) * d

    def first(self, pnt, vec, group):
        """(distance, index of the description's geom met first) along the ray (inf, -1: none)."""
        d = self.ray(pnt, vec, group)
        return (d, int(self._gid[0])) if math.isfinite(d) else (d, -1)


# ------------------------------------------------------------------------------------------------ belt motion
def _sim_xml(desc, box_half, box_pos, box_quat, belt_friction):
    parts = []
    for i, e in enumerate(desc["geoms"]):
        if e["role"] == "belt":
            continue
        parts.append(_geom_xml(e, "s%d" % i, 1, 'contype="2" conaffinity="1" condim="3" friction="0.6 0.005 0.0001" '
                                                 'solref="0.005 1" solimp="0.95 0.99 0.001 0.5 2"'))
    be = [e for e in desc["geoms"] if e["role"] == "belt"][0]
    ax = np.asarray(desc["belt"]["axis"], float)
    belt = ('<body name="belt"><joint name="slide" type="slide" axis="%s" armature="10000" damping="0"/>%s</body>'
            % (_f(ax), _geom_xml(be, "belt", 2, 'contype="2" conaffinity="1" condim="3" friction="%r 0.005 0.0001" '
                                              'solref="0.004 1" solimp="0.95 0.99 0.001 0.5 2" mass="200"'
                                 % float(belt_friction))))
    box = ('<body name="box" pos="%s" quat="%s"><freejoint/><geom name="box" type="box" size="%s" mass="1.0" '
           'contype="1" conaffinity="2" condim="3" friction="0.6 0.005 0.0001" solref="0.005 1" '
           'solimp="0.95 0.99 0.001 0.5 2"/></body>' % (_f(box_pos), _f(box_quat), _f(box_half)))
    return ('<mujoco><compiler angle="radian" usethread="false"/>%s%s<worldbody>%s%s%s</worldbody></mujoco>'
            % (OPTIONS, _assets(desc), "".join(parts), belt, box))


def along_travel(desc, point):
    """The place of ``point`` along the twin's belt travel: its distance downstream of the belt surface's top
    centre along the travel (``belt_frame``), where it lies across the belt and in height left out."""
    top, _up, along, _across, _hs = belt_frame(desc)
    return float(along @ (np.asarray(point, float) - top))


def centre_line_y(desc, s):
    """S y of the point of the twin's centre line (through the belt surface's top centre along its travel) that
    lies ``s`` downstream of that top centre."""
    top, _up, along, _across, _hs = belt_frame(desc)
    return float((top + along * float(s))[1])


def zone_y(desc, name):
    """(lo, hi) in S y of a zone's ends, read on the twin's own centre line along its travel. The site's centre is
    taken to its place along the travel (``along_travel``: where it lies across the belt and in height left out);
    the ends lie its half size on its own box axis that runs most nearly along the travel upstream and downstream
    of that place; each end is given as the S y of the centre line's point there (``centre_line_y``). Neither where
    the site lies across the belt, nor its height, nor its extent across, nor how it is turned or tilted enters: a
    site of the same centre place and half size along reads the same ends wherever it stands across or above the
    belt and however it is turned."""
    s = desc["sites"][name]
    R = np.asarray(s["mat"], float).reshape(3, 3)
    h = np.asarray(s["size"], float)
    _top, _up, along, _across, _hs = belt_frame(desc)
    k = int(np.argmax([abs(float(R[:, j] @ along)) for j in range(3)]))
    a = along_travel(desc, s["pos"])
    ends = sorted(centre_line_y(desc, a + sg * float(h[k])) for sg in (-1.0, 1.0))
    return ends[0], ends[1]


def line_y(desc, name):
    """S y of a line site, read on the twin's own centre line: the centre line's point at the site centre's place
    along the travel (``along_travel``: where the site lies across the belt and in height left out)."""
    return centre_line_y(desc, along_travel(desc, desc["sites"][name]["pos"]))


def simulate_box(desc, case, belt_friction=0.9, ramp=7.0):
    """One reference box on the twin's belt: case = {"half": [3], "xy": [2], "yaw": rad, "v": m/s, "T": s, "mode":
    "running" | "indexing", "push": [vx, vy] initial velocity}. Returns {"pos": [3], "left": bool, "t": s}."""
    top, up, along, across, _ = belt_frame(desc)
    x, y = float(case["xy"][0]), float(case["xy"][1])
    zt = _plane_z(top, up, x, y)
    if not math.isfinite(zt):
        return {"pos": [x, y, float("nan")], "left": True, "t": 0.0}
    half = [float(v) for v in case["half"]]
    pos = [x, y, zt + half[2] + 0.002]
    yaw = float(case["yaw"])
    quat = [math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)]
    m = mujoco.MjModel.from_xml_string(_sim_xml(desc, half, pos, quat, belt_friction))
    d = mujoco.MjData(m)
    jb = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, "slide")
    qb, vb = int(m.jnt_qposadr[jb]), int(m.jnt_dofadr[jb])
    bid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "box")
    jf = int(m.body_jntadr[bid])
    vf = int(m.jnt_dofadr[jf])
    push = case.get("push") or [0.0, 0.0]
    d.qvel[vf:vf + 3] = [float(push[0]), float(push[1]), 0.0]
    lo, hi = zone_y(desc, "indexing_zone") if case["mode"] == "indexing" else (None, None)
    v_belt, v_set = 0.0, float(case["v"])
    v_belt = v_set
    dt = m.opt.timestep
    n = int(round(float(case["T"]) / dt))
    left = False
    for k in range(n):
        yb = float(d.xpos[bid][1])
        cmd = v_set
        if lo is not None and lo < yb < hi:
            cmd = 0.0
        dv = ramp * dt
        v_belt += max(-dv, min(dv, cmd - v_belt))
        d.qvel[vb] = v_belt
        q = d.qpos[qb]
        d.qpos[qb] = q - 0.01 * round(q / 0.01)
        mujoco.mj_step(m, d)
        if d.xpos[bid][2] < zt - 0.10 or abs(d.xpos[bid][1]) > 3.0:
            left = True
            break
        if not np.isfinite(d.qpos).all():
            left = True
            break
    return {"pos": [float(v) for v in d.xpos[bid]], "left": bool(left), "t": round((k + 1) * dt, 4)}


# ------------------------------------------------------------------------------------------------ sweeps
class SweepModel(object):
    """The twin's structure (collision geoms but the belt and the floor) and a probe sphere on a mocap body."""

    def __init__(self, desc, radius):
        parts = [_geom_xml(e, "s%d" % i, 1, 'contype="1" conaffinity="1"')
                 for i, e in enumerate(desc["geoms"]) if e["role"] == "structure"]
        xml = ('<mujoco><compiler angle="radian" usethread="false"/>%s<worldbody>%s<body name="probe" mocap="true" pos="0 0 -10">'
               '<geom name="probe" type="sphere" size="%r" contype="1" conaffinity="1"/></body></worldbody></mujoco>'
               % (_assets(desc), "".join(parts), float(radius)))
        self.model = mujoco.MjModel.from_xml_string(xml)
        self.data = mujoco.MjData(self.model)
        self.radius = float(radius)
        self.probe = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_GEOM, "probe")
        self.structure = [g for g in range(self.model.ngeom) if g != self.probe]
        self.desc_index = [i for i, e in enumerate(desc["geoms"]) if e["role"] == "structure"]
        mujoco.mj_kinematics(self.model, self.data)
        self.xpos = np.array([self.data.geom_xpos[g] for g in self.structure]) if self.structure else np.zeros((0, 3))
        self.rb = np.array([self.model.geom_rbound[g] if self.model.geom_rbound[g] > 0 else 1e9
                            for g in self.structure]) if self.structure else np.zeros(0)
        self._ft = np.zeros(6)

    def min_distance(self, a, b, step=0.004, distmax=0.08):
        """The smallest signed distance between the sphere and the structure along the segment a -> b."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        L = float(np.linalg.norm(b - a))
        n = max(2, int(math.ceil(L / step)) + 1)
        if not self.structure:
            return distmax
        seg = b - a
        t = np.clip(((self.xpos - a) @ seg) / max(L * L, 1e-12), 0.0, 1.0)
        near = np.linalg.norm(self.xpos - (a + t[:, None] * seg), axis=1) <= self.rb + self.radius + distmax
        cand = [g for g, ok in zip(self.structure, near) if ok]
        best = distmax
        if not cand:
            return best
        m, d = self.model, self.data
        for k in range(n):
            p = a + seg * (k / (n - 1))
            d.mocap_pos[0] = p
            mujoco.mj_kinematics(m, d)
            for g in cand:
                dist = mujoco.mj_geomDistance(m, d, self.probe, g, distmax, self._ft)
                if dist < best:
                    best = dist
            if best < -0.02:
                break
        return float(best)

    def distances(self, a, b, step=0.004, distmax=0.08):
        """{index of the description's geom: smallest signed distance to the sphere along a -> b} for the geoms
        that come within ``distmax``."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        L = float(np.linalg.norm(b - a))
        n = max(2, int(math.ceil(L / step)) + 1)
        out = {}
        if not self.structure:
            return out
        seg = b - a
        t = np.clip(((self.xpos - a) @ seg) / max(L * L, 1e-12), 0.0, 1.0)
        near = np.linalg.norm(self.xpos - (a + t[:, None] * seg), axis=1) <= self.rb + self.radius + distmax
        cand = [(g, self.desc_index[k]) for k, (g, ok) in enumerate(zip(self.structure, near)) if ok]
        m, d = self.model, self.data
        for k in range(n):
            d.mocap_pos[0] = a + seg * (k / (n - 1))
            mujoco.mj_kinematics(m, d)
            for g, i in cand:
                dist = mujoco.mj_geomDistance(m, d, self.probe, g, distmax, self._ft)
                if dist < out.get(i, distmax):
                    out[i] = float(dist)
        return out


# ------------------------------------------------------------------------------------------------ cameras
def project(cam, P):
    """Pixels (N x 2) of world points P (N x 3) through a camera model {"fx", "fy", "cx", "cy", "T_S_cam"} (OpenCV);
    a point behind the camera gives nan."""
    T = np.asarray(cam["T_S_cam"], float)
    R, t = T[:3, :3], T[:3, 3]
    Pc = (np.asarray(P, float) - t) @ R
    z = Pc[:, 2]
    with np.errstate(divide="ignore", invalid="ignore"):
        u = cam["fx"] * Pc[:, 0] / z + cam["cx"]
        v = cam["fy"] * Pc[:, 1] / z + cam["cy"]
    out = np.column_stack([u, v])
    out[z <= 1e-6] = np.nan
    return out


def mjcf_camera_model(c, size):
    """The camera model of an MJCF camera (position, frame, vertical field; principal point at the centre)."""
    W, H = int(size[0]), int(size[1])
    f = 0.5 * H / math.tan(math.radians(float(c["fovy_deg"])) / 2.0)
    T = np.eye(4)
    T[:3, :3] = np.asarray(c["mat"], float).reshape(3, 3) @ np.diag([1.0, -1.0, -1.0])
    T[:3, 3] = np.asarray(c["pos"], float)
    return {"width": W, "height": H, "fx": f, "fy": f, "cx": 0.5 * W - 0.5, "cy": 0.5 * H - 0.5, "T_S_cam": T}


# ------------------------------------------------------------------------------------------------ measuring
def finite_or_none(v):
    """A JSON value with every non-finite number made None (the description's readings travel as strict JSON)."""
    if isinstance(v, dict):
        return {str(k): finite_or_none(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [finite_or_none(x) for x in v]
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return float(v) if math.isfinite(float(v)) else None
    return v


def measure(desc, P):
    """Every reading of one attempt's probes ``P`` (``mstwin-probes/1``: belt points, rays, line sites, boxes,
    sweeps, presence segments) on a description: {"belt", "rays" (hit points or None), "lines", "boxes",
    "sweeps" (met or not), "presence" (met or not)}."""
    out = {}
    b = P["belt"]
    out["belt"] = belt_quantities(desc, b["xs"], b["ys_plane"], b["ys_edge"])
    pm = ProbeModel(desc)
    rays = []
    for o, d, g in P["rays"]:
        hp = pm.hit(o, d, g)
        rays.append(None if hp is None else [float(v) for v in hp])
    out["rays"] = rays
    out["lines"] = {"set_down_zone": list(zone_y(desc, "setdown_zone")),
                    "indexing_zone": list(zone_y(desc, "indexing_zone")),
                    "scan_line": [line_y(desc, "scan_line")]}
    out["boxes"] = [simulate_box(desc, c) for c in P["boxes"]]
    sw = SweepModel(desc, float(P["sweep_radius"]))
    out["sweeps"] = [bool(sw.min_distance(a, bb) < 0) for a, bb in P["sweeps"]]
    models = {}
    pres = []
    for a, bb, r in P["presence"]:
        key = repr(float(r))
        if key not in models:
            models[key] = SweepModel(desc, float(r))
        pres.append(bool(models[key].min_distance(a, bb) < 0))
    out["presence"] = pres
    out["free"] = free_hits(desc, P.get("free") or [])
    return finite_or_none(out)


def free_hits(desc, lines):
    """For each line [a, b]: True when the twin's structure meets it (a surface crossed between a and b, or a
    inside a solid)."""
    if not lines:
        return []
    pm = ProbeModel(desc)
    inside = SweepModel(desc, 0.0005)
    out = []
    for a, b in lines:
        a, b = np.asarray(a, float), np.asarray(b, float)
        L = float(np.linalg.norm(b - a))
        hit = False
        if L > 0:
            dist = pm.ray(a, (b - a) / L, GROUP_STRUCTURE)
            hit = math.isfinite(dist) and dist <= L
        if not hit:
            hit = inside.min_distance(a, a) < 0
        out.append(bool(hit))
    return out


def self_probes(desc):
    """Probes made from a description's own geometry (no station data): what the format check runs the instruments
    on, so that it meets what the gate's run would meet."""
    top, up, along, across, (ha, hc, hu) = belt_frame(desc)
    xs = [float(top[0] - 0.5 * hc), float(top[0]), float(top[0] + 0.5 * hc)]
    ys = [float(top[1] - 0.5 * ha), float(top[1]), float(top[1] + 0.5 * ha)]
    st = [e for e in desc["geoms"] if e["role"] == "structure"][:24]
    rays = []
    for e in st:
        c = np.asarray(e["pos"], float)
        for d in ([1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, -1.0]):
            rays.append([(c - 0.4 * np.asarray(d)).tolist(), d, GROUP_STRUCTURE])
    rays.append([[float(top[0]), float(top[1]), float(top[2]) + 0.5], [0.0, 0.0, -1.0], GROUP_FLOOR])
    half = [0.1, 0.08, 0.05]
    boxes = [{"half": half, "xy": [float(top[0]), float(top[1])], "yaw": 0.3, "v": 0.2, "T": 1.0,
              "mode": "running", "push": [0.0, 0.0]},
             {"half": half, "xy": [float(top[0]), float(top[1])], "yaw": 0.0, "v": 0.1, "T": 1.0,
              "mode": "indexing", "push": [0.5, 0.0]}]
    sweeps, pres, free = [], [], []
    for e in st[:12]:
        c = np.asarray(e["pos"], float)
        sweeps.append([(c - [0.1, 0.0, 0.0]).tolist(), (c + [0.1, 0.0, 0.0]).tolist()])
        pres.append([(c - [0.002, 0.0, 0.0]).tolist(), (c + [0.002, 0.0, 0.0]).tolist(), 0.001])
        free.append([(c + [0.0, -0.3, 0.2]).tolist(), (c + [0.0, 0.3, 0.2]).tolist()])
    return {"format": "mstwin-probes/1", "belt": {"xs": xs, "ys_plane": ys, "ys_edge": ys}, "rays": rays,
            "boxes": boxes, "sweep_radius": 0.025, "sweeps": sweeps, "presence": pres, "free": free}
