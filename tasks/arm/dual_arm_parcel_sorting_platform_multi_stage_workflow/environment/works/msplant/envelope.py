"""The hand's envelope at park, judged the same way everywhere: the site's install check of the robot at park with its
end effectors' hands closed and with them open, at the clearance the caller already uses (the design review its
design-review clearance on the nominal robot, the unit's fit check and the station the installation clearance on
the as-built one).

The pieces of a hand:
  closed   the robot's own collision pieces of the end-effector body as they stand (the kit's hand on a nominal
           robot; the palm's and the closed fingers' pieces on a unit)
  open     the catalogue's open hand (`fingers.open_hand.collision`: a folder of convex pieces in the hand frame,
           the palm's and each finger's pieces with the fingers at the open end of their range): the one source; an
           end-effector entry with fingers that publishes no open hand is an error of the catalogue (OpenHandError)
Both are placed by the arm's tool site and the module's tool frame (`tool_frame`, in the hand frame).

The hand's own pieces are the geoms robot.json lists (`end_effector.collision_geoms`, `hand_geom_names`): no geom is
found by its name's form.

`open_hand_pieces(cat, eid)` -> (source "catalogue", [(name, points in the hand frame)]);
`envelope_findings(m, d, hands, geoms, base_geoms, cat, site, mount, footprint, clearance_m)` -> {"closed": [text],
"open": [text]} (failed items of the install check; empty lists: the hand fits both ways);
`open_hand_model(xml, rj, cat, q)` -> (model, data) of the bundle at the posture q with each hand's own pieces
replaced by the open hand's (the gap check at park uses it: one source for the open hand);
`open_hand_agreement(m, d, rj, cat)` -> {arm: (source, metres)}: how far the open hand of the source and the bench
robot's own open fingers (its model with the finger joints at the open command) lie apart, both ways.
"""
import math
import os

import numpy as np

OPEN_HAND = "open_hand"


class OpenHandError(ValueError):
    """The catalogue's end-effector entry publishes no open hand (`fingers.open_hand.collision` with pieces)."""


def _frame(z, x):
    z = np.asarray(z, float)
    z = z / np.linalg.norm(z)
    x = np.asarray(x, float)
    x = x - z * float(x @ z)
    x = x / np.linalg.norm(x)
    return np.column_stack([x, np.cross(z, x), z])


def _stl_points(path):
    from .hand import _read_stl
    return _read_stl(path).reshape(-1, 3)


def _folder(cat, rel):
    d = os.path.join(cat.get("dir") or ".", rel)
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".stl")) if os.path.isdir(d) else []


def open_angle(fg):
    """The open end of the fingers' range: the end away from the closed angle."""
    rng = [float(v) for v in fg.get("range_rad") or [0.0, 0.0]]
    closed = float(fg.get("closed_at_rad", rng[0]))
    return rng[1] if abs(rng[1] - closed) >= abs(rng[0] - closed) else rng[0]


def open_hand_pieces(cat, eid):
    """("catalogue", [(name, points (n x 3) in the hand frame)]) of the open hand the catalogue's module `eid`
    publishes (`fingers.open_hand.collision`); raises OpenHandError when it publishes none."""
    ee = ((cat or {}).get("end_effectors") or {}).get(eid) or {}
    fg = ee.get("fingers") or {}
    pub = fg.get(OPEN_HAND) if isinstance(fg, dict) else None
    files = _folder(cat, pub["collision"]) if isinstance(pub, dict) and pub.get("collision") else []
    if not files:
        raise OpenHandError("the catalogue's end effector %s publishes no open hand (fingers.%s.collision)"
                            % (eid, OPEN_HAND))
    return "catalogue", [("open_%03d" % i, _stl_points(f)) for i, f in enumerate(files)]


def hand_frame(m, d, site, tool_frame):
    """(R, p) of the hand frame in the model's world, from the tool site and the module's tool frame."""
    sid = m.site(site).id
    Rs, ps = d.site_xmat[sid].reshape(3, 3), d.site_xpos[sid]
    Rh = _frame(tool_frame["z_axis"], tool_frame["x_axis"])
    R = Rs @ Rh.T
    return R, ps - R @ np.asarray(tool_frame["pos_m"], float)


def to_station(pieces, mount):
    """Pieces in R placed in the station frame by the mount (yaw about z, then xyz)."""
    a = math.radians(float(mount["yaw_deg"]))
    Rz = np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])
    t = np.asarray(mount["xyz"], float)
    for p in pieces:
        p["points"] = np.asarray(p["points"], float) @ Rz.T + t
    return pieces


def _failed(res):
    out = []
    for it in res or []:
        if isinstance(it, dict) and not it.get("ok", False):
            out.append("%s: %s" % (it.get("id"), str(it.get("text", ""))[:200]))
    return out


def envelope_findings(m, d, hands, geoms, base_geoms, cat, site, mount, footprint, clearance_m):
    """The install check of a model at park (kinematics computed, world = R) with the hands as they stand and with
    the open hands. `hands`: [(arm, tool site, end-effector module id, [geom ids of the hand's own pieces])]: those
    geoms are replaced by the open hand's pieces for the open check. Returns {"closed", "open", "open_source"}."""
    from msstation import install
    closed = to_station(install.pieces_from_model(m, d, geoms, base_geoms), mount)
    drop = set(int(g) for _a, _s, _e, gs in hands for g in gs)
    rest = [g for g in geoms if int(g) not in drop]
    opened = install.pieces_from_model(m, d, rest, [g for g in base_geoms if int(g) not in drop])
    sources = set()
    for arm, site_name, eid, _gs in hands:
        ee = cat["end_effectors"][eid]
        R, p = hand_frame(m, d, site_name, ee["tool_frame"])
        src, pcs = open_hand_pieces(cat, eid)
        sources.add(src)
        for name, P in pcs:
            opened.append({"name": "open_hand_%s_%s" % (arm, name), "points": P @ R.T + p, "base": False})
    to_station(opened, mount)
    return {"closed": _failed(install.check(closed, site, mount, footprint, clearance_m=clearance_m)),
            "open": _failed(install.check(opened, site, mount, footprint, clearance_m=clearance_m)),
            "open_source": "+".join(sorted(sources)) or None}


FORMS = ("bundle", "unit", "kit")


def hand_geom_names(rj, arm, form):
    """The names of an arm's hand pieces in a model of the given form (robot.json `end_effector.collision_geoms`):
    "bundle" the bundle (the palm and the finger bodies' pads), "unit" a description of the unit in the works' own
    form (the palm and the closed fingers as rigid parts of the end-effector body), "kit" a model with the kit's hand
    (the kit body's own pieces: the nominal robot, the documents-only description, a description from the kit)."""
    cg = rj["arms"][arm]["end_effector"]["collision_geoms"]
    if form == "bundle":
        return list(cg["palm"]) + [g for _f, v in sorted(cg["fingers"].items()) for g in v]
    if form == "unit":
        return list(cg["palm"]) + [g for _f, v in sorted(cg["fingers_rigid"].items()) for g in v]
    if form == "kit":
        return list(cg["kit_hand"])
    raise ValueError("form is one of %s" % (FORMS,))


def geom_ids(m, names):
    """The ids of the named geoms; a name the model does not hold raises ValueError."""
    out = []
    for n in names:
        try:
            out.append(int(m.geom(n).id))
        except KeyError:
            raise ValueError("geom %s that robot.json lists is not in the model" % n)
    return out


def bundle_hands(m, rj):
    """`hands` of envelope_findings for a robot bundle: each arm's palm and finger pads (robot.json's list)."""
    out = []
    for arm, a in sorted(rj["arms"].items()):
        ee = a["end_effector"]
        if not ee.get("fingers") or not ee.get("module"):
            continue
        out.append((arm, a["tool_site"], ee["module"], geom_ids(m, hand_geom_names(rj, arm, "bundle"))))
    return out


def description_hands(m, rj, form="kit"):
    """`hands` of envelope_findings for a description of the robot (link level; form "kit": the kit's hand, "unit":
    the unit's own hand as the works write it): each arm's hand pieces (robot.json's list)."""
    out = []
    for arm, a in sorted(rj["arms"].items()):
        ee = a["end_effector"]
        if not ee.get("module"):
            continue
        out.append((arm, a["tool_site"], ee["module"], geom_ids(m, hand_geom_names(rj, arm, form))))
    return out


def open_hand_model(xml, rj, cat, q):
    """(model, data) of the bundle `xml` at the posture q ({joint: value}; the fingers wherever q leaves them) with
    each arm's hand pieces (robot.json's list) replaced by the open hand's pieces (`open_hand_pieces`), as meshes on
    the end-effector body placed by the tool site and the module's tool frame; kinematics computed."""
    import mujoco
    from .answers import compile_mjcf
    m0 = compile_mjcf(xml)
    d0 = mujoco.MjData(m0)
    for j, v in q.items():
        d0.qpos[m0.jnt_qposadr[m0.joint(j).id]] = float(v)
    mujoco.mj_kinematics(m0, d0)
    spec = mujoco.MjSpec.from_file(xml)
    spec.compiler.usethread = False
    drop = set()
    adds = []
    for arm, a in sorted(rj["arms"].items()):
        ee = a["end_effector"]
        if not ee.get("fingers") or not ee.get("module"):
            continue
        drop.update(hand_geom_names(rj, arm, "bundle"))
        R, p = hand_frame(m0, d0, a["tool_site"], cat["end_effectors"][ee["module"]]["tool_frame"])
        b = m0.body(ee["body"]).id
        Rb, pb = d0.xmat[b].reshape(3, 3), d0.xpos[b]
        _src, pcs = open_hand_pieces(cat, ee["module"])
        for name, P in pcs:
            adds.append((ee["body"], "open_hand_%s_%s" % (arm, name), ((P @ R.T + p) - pb) @ Rb))
    for g in list(spec.geoms):
        if g.name in drop:
            spec.delete(g)
    for body, name, V in adds:
        spec.add_mesh(name=name, uservert=[float(x) for x in np.asarray(V, float).ravel()])
        g = spec.body(body).add_geom()
        g.name = name
        g.type = mujoco.mjtGeom.mjGEOM_MESH
        g.meshname = name
        g.contype = 1
        g.conaffinity = 1
        g.group = 3
        g.mass = 0.0
    m = spec.compile()
    d = mujoco.MjData(m)
    for j, v in q.items():
        d.qpos[m.jnt_qposadr[m.joint(j).id]] = float(v)
    mujoco.mj_kinematics(m, d)
    return m, d


def open_hand_agreement(m, d, rj, cat):
    """{arm: (source, largest distance in metres)} between the open hand of the source (`open_hand_pieces`, placed by
    the tool site) and the bench robot's own open hand (its hand pieces as the model `m`, `d` stands: the bundle with
    its finger joints at the open command), both ways (exact distances to unions of convex pieces)."""
    from . import handshape as hs
    out = {}
    for arm, site, eid, gs in bundle_hands(m, rj):
        R, p = hand_frame(m, d, site, cat["end_effectors"][eid]["tool_frame"])
        src, pcs = open_hand_pieces(cat, eid)
        A = [hs.Piece(n, P @ R.T + p) for n, P in pcs]
        B = hs._geom_pieces(m, d, [m.geom(x).name for x in gs], np.eye(3), np.zeros(3))
        out[arm] = (src, max(hs.reach_beyond(A, B)[0], hs.reach_beyond(B, A)[0]))
    return out


__all__ = ["OPEN_HAND", "OpenHandError", "FORMS", "open_angle", "open_hand_pieces", "hand_frame", "to_station", "envelope_findings",
           "hand_geom_names", "geom_ids", "bundle_hands", "description_hands", "open_hand_model",
           "open_hand_agreement"]
