"""Does a drawn unit fit the site? The check the works run before a unit leaves them.

`fit_findings(unit_dir, site=None)` -> [text] (empty: the unit fits):
  1. the station's install check at zero clearance at park (`msstation.install.check_bundle(bundle_dir, clearance_m)`
     when the station package offers it, else `msstation.install.check` on the bundle's collision pieces at park,
     placed in the station frame by the bundle's mount, against the published site file);
  2. no contact between two links of the robot at park other than the pairs the kit joins by one joint (and the
     pieces of one link).
`self_contact_at_park(bundle_dir, fingers)` -> [(link a, link b, distance)] of the second check.
Both checks are made with the end effectors' fingers closed and, when the bundle has fingers, again with them open:
the install check and the gap check with the open hands of ONE source (`envelope.open_hand_pieces`: the catalogue's
published open-hand pieces, `fingers.open_hand`) in place of the hands' own pieces (robot.json's list), at the installation clearance (0); the design review applies the same rule
at its own clearance, the station's install check at its own. A third check compares that open hand with the bench
robot's own open fingers (`envelope.open_hand_agreement`, within OPEN_AGREE_M both ways).
"""
import json
import math
import os

import numpy as np

PARK_CONTACT_M = 0.0
OPEN_AGREE_M = 0.002           # the self-collision map's own tolerance


def _bundle_model(bundle_dir, fingers="closed"):
    """The bundle's model at park; the end effectors' fingers closed (the model's zero) or open."""
    import mujoco
    from .answers import compile_mjcf
    m = compile_mjcf(os.path.join(bundle_dir, "robot.xml"))
    with open(os.path.join(bundle_dir, "robot.json"), "r", encoding="utf-8") as f:
        rj = json.load(f)
    d = mujoco.MjData(m)
    for j, v in rj["park"].items():
        d.qpos[m.jnt_qposadr[m.joint(j).id]] = float(v)
    for a in rj["arms"].values():
        ee = a["end_effector"]
        for fj in ee.get("fingers") or []:
            ang = float(ee["ctrl_open"] if fingers == "open" else ee["ctrl_closed"])
            jid = m.joint(fj["joint"]).id
            lo, hi = m.jnt_range[jid]
            d.qpos[m.jnt_qposadr[jid]] = min(max(ang, lo), hi)
    mujoco.mj_kinematics(m, d)
    return m, d, rj


def has_fingers(bundle_dir):
    with open(os.path.join(bundle_dir, "robot.json"), "r", encoding="utf-8") as f:
        rj = json.load(f)
    return any(a["end_effector"].get("fingers") for a in rj["arms"].values())


def self_contact_at_park(bundle_dir, fingers="closed"):
    """Link pairs of the bundle in contact at park (distance <= PARK_CONTACT_M) that are neither one link nor joined
    by one joint (the end effectors' fingers closed or open)."""
    import mujoco
    if fingers == "open":
        from . import envelope
        from .catalogue import load as load_catalogue
        with open(os.path.join(bundle_dir, "robot.json"), "r", encoding="utf-8") as f:
            rj = json.load(f)
        m, d = envelope.open_hand_model(os.path.join(bundle_dir, "robot.xml"), rj, load_catalogue(), rj["park"])
    else:
        m, d, rj = _bundle_model(bundle_dir, fingers)
    names = [L["name"] for L in rj["links"]]
    link_of = {}
    for b, v in rj["bodies"].items():
        link_of[m.body(b).id] = v["link"]
    adj = set(tuple(sorted(p)) for p in rj["adjacent_links"])

    def link(g):
        x = int(m.geom_bodyid[g])
        while x > 0 and x not in link_of:
            x = int(m.body_parentid[x])
        return link_of.get(x)
    m.geom_margin[:] = 0.0
    mujoco.mj_collision(m, d)
    out = {}
    for k in range(d.ncon):
        c = d.contact[k]
        la, lb = link(c.geom1), link(c.geom2)
        if la is None or lb is None or la == lb:
            continue
        p = tuple(sorted((la, lb)))
        if p in adj:
            continue
        if float(c.dist) <= PARK_CONTACT_M:
            out[p] = min(out.get(p, 1.0), float(c.dist))
    return [(a, b, v) for (a, b), v in sorted(out.items()) if a in names and b in names]


def _pieces_in_S(bundle_dir, fingers="closed"):
    """The bundle's collision pieces at park in the station frame S (the mount's pose of R)."""
    from msstation import install
    m, d, rj = _bundle_model(bundle_dir, fingers)
    base_bodies = set(m.body(b).id for b in rj["base"]["bodies"])
    geoms = [g for g in range(m.ngeom) if m.geom_contype[g] or m.geom_conaffinity[g]]
    base = [g for g in geoms if int(m.geom_bodyid[g]) in base_bodies]
    pieces = install.pieces_from_model(m, d, geoms, base)
    mt = rj["mount"]
    a = math.radians(float(mt["yaw_deg"]))
    Rz = np.array([[math.cos(a), -math.sin(a), 0.0], [math.sin(a), math.cos(a), 0.0], [0.0, 0.0, 1.0]])
    t = np.asarray(mt["xyz"], float)
    for p in pieces:
        p["points"] = np.asarray(p["points"], float) @ Rz.T + t
    return pieces, rj


def open_hand_findings(bundle_dir, site=None, clearance_m=0.0, catalogue=None):
    """Failed items of the install check of the bundle at park with its hands open, by the one rule of the hand's
    envelope (`envelope.envelope_findings`: the hands' own pieces replaced by the catalogue's open hand, placed by
    the tool sites)."""
    import mujoco
    from msstation import install
    from . import envelope
    from .answers import compile_mjcf
    from .catalogue import load as load_catalogue
    cat = load_catalogue(catalogue)
    m = compile_mjcf(os.path.join(bundle_dir, "robot.xml"))
    with open(os.path.join(bundle_dir, "robot.json"), "r", encoding="utf-8") as f:
        rj = json.load(f)
    d = mujoco.MjData(m)
    for j, v in rj["park"].items():
        d.qpos[m.jnt_qposadr[m.joint(j).id]] = float(v)
    mujoco.mj_kinematics(m, d)
    geoms = [g for g in range(m.ngeom) if m.geom_contype[g] or m.geom_conaffinity[g]]
    base_bodies = set(m.body(b).id for b in rj["base"]["bodies"])
    base = [g for g in geoms if int(m.geom_bodyid[g]) in base_bodies]
    r = envelope.envelope_findings(m, d, envelope.bundle_hands(m, rj), geoms, base, cat,
                                   site if site is not None else install.load_site(), rj["mount"],
                                   rj["base"]["footprint"], clearance_m)
    return r["open"]


def install_findings(bundle_dir, site=None, clearance_m=0.0, fingers="closed", catalogue=None):
    """Failed items of the station's install check of the bundle at park (the fingers closed: the station's own
    check of the bundle; open: the hand's envelope rule with the open hands, `open_hand_findings`)."""
    from msstation import install
    if fingers == "open":
        return open_hand_findings(bundle_dir, site=site, clearance_m=clearance_m, catalogue=catalogue)
    if site is None and hasattr(install, "check_bundle"):
        res = install.check_bundle(bundle_dir, clearance_m=clearance_m)
    else:
        pieces, rj = _pieces_in_S(bundle_dir, fingers)
        res = install.check(pieces, site if site is not None else install.load_site(), rj["mount"],
                            rj["base"]["footprint"], clearance_m=clearance_m)
    bad = []
    for it in res or []:
        if isinstance(it, dict):
            if not it.get("ok", False):
                bad.append("%s: %s" % (it.get("id"), str(it.get("text", ""))[:160]))
        else:
            bad.append(str(it)[:200])
    return bad


def fit_findings(unit_dir, site=None):
    """Both checks at park, with the end effectors' fingers closed and, where the bundle has fingers, open."""
    bundle = os.path.join(unit_dir, "bundle")
    postures = ["closed"] + (["open"] if has_fingers(bundle) else [])
    out = []
    for fp in postures:
        tag = "" if fp == "closed" else " (fingers open)"
        out += ["install%s: %s" % (tag, t) for t in install_findings(bundle, site=site, fingers=fp)]
        for a, b, v in self_contact_at_park(bundle, fingers=fp):
            out.append("links %s and %s touch at park%s (%.4f m)" % (a, b, tag, v))
    if "open" in postures:
        out += open_agreement_findings(bundle)
    return out


def open_agreement_findings(bundle_dir):
    """[text] of the arms whose open hand (of the one source) and the bench robot's own open fingers lie more than
    OPEN_AGREE_M apart (either way)."""
    from . import envelope
    from .catalogue import load as load_catalogue
    m, d, rj = _bundle_model(bundle_dir, "open")
    out = []
    for arm, (src, dist) in sorted(envelope.open_hand_agreement(m, d, rj, load_catalogue()).items()):
        if not dist <= OPEN_AGREE_M:
            out.append("open hand (%s): the %s arm's open hand and the bench robot's open fingers lie %.1f mm apart"
                       % (src, arm, dist * 1e3))
    return out
