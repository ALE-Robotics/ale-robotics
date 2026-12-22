"""The rules of the build standard applied to a compiled release (review 02). Every item names its rule and the
measured value.

    items, notes, data = check_compiled(report, std, cat, urs, bom=None)
"""
import math
import os

import numpy as np
import trimesh

from . import design as dmod
from . import gateutil
from . import robotmodel
from . import sizing


def _item(iid, ok, text):
    return {"id": iid, "ok": bool(ok), "public": text}


def check_solids(rep, std):
    items = []
    c = std["solids"]["closed"]
    hw = std["hardware"]
    tri_cap = std["solids"]["max_triangles_per_body"]
    worst_wall, n_solids = 0.0, 0
    for b, m in sorted(rep["measure"].items()):
        if m.get("role") != "structure":
            continue
        ntri = 0
        for s in m["solids"]:
            n_solids += 1
            ntri += s["triangles"]
            cl = s["closure"]
            iid = "solid.%s.%d" % (b, s["solid"])
            bad = []
            if cl["boundary_length_m"] > c["max_open_boundary_m"]:
                bad.append("open boundary %.2f mm (max %.2f)" % (cl["boundary_length_m"] * 1000, c["max_open_boundary_m"] * 1000))
            if cl["vector_area_rel"] > c["max_vector_area_rel"]:
                bad.append("vector area %.2e of the area (max %.0e)" % (cl["vector_area_rel"], c["max_vector_area_rel"]))
            share = -cl["negative_volume_m3"] / max(abs(cl["volume_m3"]), 1e-18)
            if share > c["max_negative_volume_share"]:
                bad.append("shells enclosing no material hold %.2f %% of the volume (max %.1f %%; %.3f cm^3 in %d shells)"
                           % (100 * share, 100 * c["max_negative_volume_share"], -cl["negative_volume_m3"] * 1e6, cl["negative_shells"]))
            if cl["volume_m3"] <= 0:
                bad.append("volume %.3g m^3" % cl["volume_m3"])
            if bad:
                items.append(_item(iid + ".closed", False, "%s (%s): not a closed solid: %s" % (s["file"], b, "; ".join(bad))))
            if s["kind"] == "made":
                w = s["wall"]
                if w.get("unmeasured"):
                    items.append(_item(iid + ".min_wall", False, "%s (%s): %s: the rule fails" % (s["file"], b, w["unmeasured"])))
                    continue
                worst_wall = max(worst_wall, w["thin_share"])
                if w["thin_share"] > std["solids"]["min_wall"]["max_thin_share"]:
                    items.append(_item(iid + ".min_wall", False, "%s (%s): %.1f %% of the surface thinner than %.1f mm (max %.0f %%; 1st percentile %.2f mm)"
                                       % (s["file"], b, 100 * w["thin_share"], w["min_wall_m"] * 1000,
                                          100 * std["solids"]["min_wall"]["max_thin_share"], (w["p1_m"] or 0) * 1000)))
            else:
                if s["mass_kg"] > hw["max_mass_kg_per_solid"]:
                    items.append(_item(iid + ".hardware", False, "%s (%s): hardware of %.3f kg (max %.3f kg per solid)"
                                       % (s["file"], b, s["mass_kg"], hw["max_mass_kg_per_solid"])))
        if ntri > tri_cap:
            items.append(_item("body.%s.triangles" % b, False, "body %s: %d triangles (max %d)" % (b, ntri, tri_cap)))
    kinds = {"closed": "%d solids closed" % n_solids, "min_wall": "minimum wall: largest thin share %.1f %%" % (100 * worst_wall),
             "hardware": "hardware within %.2f kg per solid" % hw["max_mass_kg_per_solid"], "triangles": "triangles per body within %d" % tri_cap}
    for k, text in kinds.items():
        if not any(i["id"].endswith("." + k) for i in items):
            items.append(_item("solid.all.%s" % k, True, text))
    return items


def unit_min_width(kit, u):
    bodies = kit["bodies"]
    root = np.asarray(bodies[u]["T_design_arm"], float)[:3, 3]
    V = []
    for b in kit["units"][u]["bodies"]:
        o = np.asarray(bodies[b]["T_design_arm"], float)[:3, 3]
        for f in bodies[b].get("collision") or []:
            V.append(np.asarray(trimesh.load(os.path.join(kit["dir"], f), force="mesh").vertices) + o - root)
    if not V:
        return None
    from .geometry import min_width
    return min_width(np.vstack(V))[0]


def check_units(rep, std):
    kit = rep["kit"]
    ur = std["units_rules"]
    items = []
    for u in kit["loose"]:
        uu = kit["units"][u]
        m = uu["mass_kg"]
        items.append(_item("unit.%s.mass" % u, m <= ur["loose_unit_max_mass_kg"], "unit %s: %.3f kg (max %.2f kg)" % (u, m, ur["loose_unit_max_mass_kg"])))
        w = unit_min_width(kit, u)
        items.append(_item("unit.%s.width" % u, w is not None and w <= ur["loose_unit_max_min_width_m"],
                           "unit %s: smallest width %s (max %.0f mm, the cell's gripper opens 80 mm)"
                           % (u, ("%.1f mm" % (w * 1000)) if w is not None else "unknown (no collision pieces)", ur["loose_unit_max_min_width_m"] * 1000)))
        nmod = sum(1 for b in uu["bodies"] if kit["bodies"][b].get("role") == "module_case")
        cap = std["topology"]["max_joint_modules_per_loose_unit"]
        items.append(_item("unit.%s.modules" % u, nmod <= cap, "unit %s: %d joint modules (max %d)" % (u, nmod, cap)))
        per_arm = {}
        for b in uu["bodies"]:
            js = kit["bodies"][b].get("joint")
            if js and js["name"] in kit["joints"] and kit["bodies"][b].get("role") != "module_output":
                a = kit["joints"][js["name"]]["side"]
                per_arm[a] = per_arm.get(a, 0) + 1
        capj = std["topology"]["max_internal_joints_per_unit_per_arm"]
        worst = max(per_arm.values()) if per_arm else 0
        items.append(_item("unit.%s.internal_joints" % u, worst <= capj, "unit %s: %d joint(s) inside the unit per arm (max %d)" % (u, worst, capj)))
    return items


def check_loose_cap(rep, std):
    """the cap on a compiled kit's loose units (the standard's `units_rules.loose_units_cap`, the assembly cell's printed
    cap): one item with a fixed name, judged on the kit's list of loose units"""
    n = len(rep["kit"].get("loose") or [])
    cap = int(std["units_rules"]["loose_units_cap"])
    return [_item("units.loose_cap", n <= cap, "the kit has %d loose units (max %d, the assembly cell's cap)" % (n, cap))]


def check_fixed_unit(rep, std):
    """B2's first half: exactly one fixed unit, the base unit (the compiler makes every other unit loose)"""
    n = sum(1 for u in rep["kit"]["units"].values() if not u["free"])
    return [_item("cell.fixed_unit", n == 1, "B2 exactly one fixed unit (the base unit): %d" % n)]


def _moved_by(kit, b):
    """the hinge that moves body b relative to the base: (kind, name) of the joint of its link, else of the nearest
    body on its way to its unit's root that carries a hinge (a joint or a bearing)"""
    lk = kit["bodies"][b].get("link")
    j = ((kit.get("links") or {}).get(lk) or {}).get("parent_joint")
    if j:
        return "joint", j
    seen = set()
    while b in kit["bodies"] and b not in seen:
        seen.add(b)
        h = (kit["bodies"][b].get("joint") or {}).get("name")
        if h:
            return ("joint" if h in kit["joints"] else "bearing"), h
        b = kit["bodies"][b].get("parent")
    return "hinge", None


def check_base_unit(rep, std):
    """the base unit is rigid (the standard's topology section and rule B2): every body of the base unit lies on the
    base unit's own link, except a joint module's output flange whose case lies on it; the base unit holds no bearing
    plate (a body that turns on a bearing is refused like every other moving body). A finding names the body and the
    joint or the bearing that moves it"""
    kit = rep["kit"]
    base = std["topology"]["base_unit"]
    bodies = kit["bodies"]
    if base not in bodies or base not in kit["units"]:
        return []
    bl = bodies[base].get("link")
    bearings = kit.get("bearings") or {}
    items, n_out, n_plate = [], 0, 0
    for b in kit["units"][base]["bodies"]:
        bb = bodies[b]
        h = (bb.get("joint") or {}).get("name")
        if h in bearings:
            n_plate += 1
            items.append(_item("units.base_rigid", False, "base unit: body %s turns on bearing %s (it moves with link %s); "
                               "the base unit holds no bearing plate: a bearing lies in a loose unit (rule B2)"
                               % (b, h, bb.get("link"))))
            continue
        if bb.get("link") == bl:
            continue
        p = bb.get("parent")
        pl = bodies[p].get("link") if p in bodies else None
        if bb.get("role") == "module_output" and pl == bl:
            n_out += 1
            continue
        kind, name = _moved_by(kit, b)
        items.append(_item("units.base_rigid", False, "base unit: body %s is carried on %s %s (it moves with link %s); the "
                           "base unit is rigid (rule B2)" % (b, kind, name, bb.get("link"))))
    if not items:
        items.append(_item("units.base_rigid", True, "base unit: rigid (%d bodies on the base link, %d output flanges, %d "
                           "bearing plates)" % (len(kit["units"][base]["bodies"]) - n_out - n_plate, n_out, n_plate)))
    return items


def _unheld_and_hanging(kit, bl):
    """{arm or None: [problem]}: a body on a bearing of the kit that no mate's `co_welds` names (as carrier or part)
    turns freely; a link that is neither the base unit's link nor the distal link of a joint of a chain hangs on no
    joint (a link holding a body already named for its bearing is not named again; a link is given to each side of its
    bodies). None: a body or a link without a side (every arm's)"""
    bodies = kit["bodies"]
    bearings = kit.get("bearings") or {}
    welded = set()
    for mm in kit.get("mates") or []:
        for cw in mm.get("co_welds") or []:
            welded.add(cw.get("carrier"))
            welded.add(cw.get("part"))
    out, named = {}, set()
    for b, bb in bodies.items():
        h = (bb.get("joint") or {}).get("name")
        if h in bearings and b not in welded:
            named.add(b)
            out.setdefault(bb.get("side"), []).append(
                "body %s turns on bearing %s and no mate's co_welds names it: unfastened it turns freely" % (b, h))
    jl = kit.get("joint_links") or {}
    carried = {bl}
    for js in (kit.get("chains") or {}).values():
        for j in js:
            if j in jl and jl[j][1] in bodies:
                carried.add(bodies[jl[j][1]].get("link"))
    for lk, ll in (kit.get("links") or {}).items():
        lb = [b for b in (ll.get("bodies") or []) if b in bodies]
        if lk in carried or not lb or any(b in named for b in lb):
            continue
        sides = []
        for b in lb:
            if bodies[b].get("side") and bodies[b]["side"] not in sides:
                sides.append(bodies[b]["side"])
        text = "bod%s %s (link %s) hang%s on no joint" % ("ies" if len(lb) > 1 else "y", ", ".join(lb), lk,
                                                          "" if len(lb) > 1 else "s")
        for sd in sides or [None]:
            out.setdefault(sd, []).append(text)
    return out


def check_chain(rep, std):
    """each arm is one serial chain (the standard's topology section): a joint's two bodies are the two links its hinge
    joins; the first joint hangs on the base unit's link, every further one on the link the joint before it moves, and
    no joint moves the base unit's link; a body that turns on a bearing is held by a mate's `co_welds` (it names the
    body as carrier or part: unfastened such a body turns freely), and every link of the kit is the base unit's link
    or the distal link of a joint of a chain (a body or a link without a side fails every arm's item)"""
    kit = rep["kit"]
    base = std["topology"]["base_unit"]
    bodies = kit["bodies"]
    if base not in bodies:
        return []
    bl = bodies[base].get("link")
    hinge = {}
    for b, bb in bodies.items():
        j = (bb.get("joint") or {}).get("name")
        if j in kit["joints"]:
            p = bb.get("parent")
            hinge[j] = (bb.get("link"), bodies[p].get("link") if p in bodies else None)
    loose_ends = _unheld_and_hanging(kit, bl)
    items = []
    for arm, js in kit["chains"].items():
        probs = []
        prev, prev_j = bl, None
        for j in js:
            pb, db = kit["joint_links"][j]
            pl, dl = bodies[pb].get("link"), bodies[db].get("link")
            h = hinge.get(j)
            if h is None or set(h) != {pl, dl}:
                probs.append("joint %s: its bodies %s and %s lie in links %s and %s, but its hinge joins %s"
                             % (j, pb, db, pl, dl, " and ".join(str(x) for x in (h or ("nothing",)))))
            if pl != prev:
                probs.append("joint %s hangs on link %s, not on %s" % (
                    j, pl, "the base unit's link %s" % bl if prev_j is None else "link %s, which joint %s moves" % (prev, prev_j)))
            if dl == bl:
                probs.append("joint %s moves the base unit's link %s" % (j, bl))
            prev, prev_j = dl, j
        probs += loose_ends.get(arm, []) + loose_ends.get(None, [])
        items.append(_item("topology.chain", not probs, "arm %s: %s" % (
            arm, ("one serial chain from the base unit's link, %d joints" % len(js)) if not probs
            else "; ".join(probs) + "; each arm is one serial chain (the standard's topology)")))
    return items


def check_joint_axes(rep, std, design):
    kit = rep["kit"]
    lim = std["joints"]["axis_to_module"]
    items = []
    for j, v in kit["joints"].items():
        jj = design["joints"][j]
        T = np.asarray(kit["modules"][jj["module"]]["T_module_arm"], float)
        ax = np.asarray(v["axis_arm"], float)
        z = T[:3, 2]
        ang = math.degrees(math.acos(min(1.0, abs(float(np.dot(ax, z))))))
        if jj["drive"] == "flange":
            p0 = np.asarray(v["anchor_arm"], float)
            dv = T[:3, 3] - p0
            line = float(np.linalg.norm(dv - np.dot(dv, ax) * ax))
            ok = ang <= lim["max_angle_deg"] and line <= lim["max_line_distance_m"]
            items.append(_item("joint.%s.module_axis" % j, ok, "joint %s: module output axis %.2f deg from the joint axis (max %.0f), face centre %.2f mm from the axis line (max %.0f)"
                               % (j, ang, lim["max_angle_deg"], line * 1000, lim["max_line_distance_m"] * 1000)))
        else:
            ok = ang <= lim["max_angle_deg"]
            items.append(_item("joint.%s.module_axis" % j, ok, "joint %s (driven inside its unit): module axis %.2f deg from the joint axis (max %.0f)"
                               % (j, ang, lim["max_angle_deg"])))
    return items


def flange_pad(kit, mate, n=600, seed=3, band=0.001):
    """(contact share, penetration m) of the part's pad on the module's output disc"""
    bodies = kit["bodies"]
    rotor = mate["rotor"]
    other = mate["part"] if mate["carrier"] == rotor else mate["carrier"]
    rb = bodies[rotor]
    To = np.asarray(rb["T_design_arm"], float)[:3, 3]
    f = To + np.asarray(rb["face_m"], float)
    nrm = np.asarray(rb["disc"]["normal"], float)
    r = float(rb["disc"]["radius_m"])
    ob = bodies[other]
    oo = np.asarray(ob["T_design_arm"], float)[:3, 3]
    ms = []
    for fpath in ob.get("visual", {}).values():
        mm = trimesh.load(os.path.join(kit["dir"], fpath), force="mesh")
        mm.apply_translation(oo)
        ms.append(mm)
    if not ms:
        return 0.0, 0.0
    M = trimesh.util.concatenate(ms)
    x = dmod.ref_x(nrm)
    y = np.cross(nrm, x)
    rng = np.random.default_rng(seed)
    rr = r * np.sqrt(rng.random(n))
    th = 2 * math.pi * rng.random(n)
    P = f + np.outer(rr * np.cos(th), x) + np.outer(rr * np.sin(th), y)
    pq = trimesh.proximity.ProximityQuery(M)
    _, dist, _ = pq.on_surface(P)
    share = float(np.mean(dist <= band))
    V = M.vertices
    s = (V - f) @ nrm
    rad = np.linalg.norm((V - f) - np.outer(s, nrm), axis=1)
    inside = rad < r
    pen = float(max(0.0, -s[inside].min())) if np.any(inside) else 0.0
    return share, pen


def check_flanges(rep, std):
    kit = rep["kit"]
    pad = std["mates"]["flange"]["pad"]
    items = []
    for mm in kit["mates"]:
        if mm["kind"] != "flange":
            continue
        share, pen = flange_pad(kit, mm, band=pad["contact_band_m"])
        ok = share >= pad["min_contact_share"] and pen <= pad["max_penetration_m"]
        items.append(_item("mate.%s.pad" % mm["id"], ok, "mate %s: the part has material within %.1f mm of the output face over %.0f %% of the output disc (min %.0f %%) and reaches %.2f mm below the face inside the disc (max %.1f)"
                           % (mm["id"], pad["contact_band_m"] * 1000, 100 * share, 100 * pad["min_contact_share"], pen * 1000, pad["max_penetration_m"] * 1000)))
    return items


def postures(kit, step_deg=4.0):
    """(label, {joint: q}) of the standard's postures: zero, park, each joint alone over its range"""
    out = [("zero", {}), ("park", dict(kit["park"]))]
    for arm, js in kit["chains"].items():
        for j in js:
            lo, hi = kit["joints"][j]["range"]
            n = max(2, int(math.ceil((hi - lo) / math.radians(step_deg))) + 1)
            for q in np.linspace(lo, hi, n):
                out.append(("%s=%.3f" % (j, q), {j: float(q)}))
    return out


def check_interference(rep, std, rm=None, cat=None):
    """the deepest penetration per posture class, separately for adjacent links (the two links of one joint) and for
    every other pair"""
    kit = rep["kit"]
    it = std["interference"]
    lim = {"adjacent": it["max_penetration_adjacent_m"], "other": it["max_penetration_m"]}
    rm = rm or robotmodel.RobotModel(kit)
    lk = {b: (bb.get("link") or b) for b, bb in kit["bodies"].items()}
    adj = set()
    for j, (pb, db) in kit["joint_links"].items():
        adj.add(frozenset((lk[pb], lk[db])))
    worst = {}
    for label, q in postures(kit):
        rm.set_q(q)
        key = "zero" if label == "zero" else ("park" if label == "park" else "sweep:" + label.split("=")[0])
        for depth, a, b in rm.penetrations():
            cls = "adjacent" if frozenset((lk[a], lk[b])) in adj else "other"
            k2 = (key, cls)
            if depth > worst.get(k2, (0.0,))[0]:
                worst[k2] = (depth, a, b, label)
    # at park, links that are not neighbours keep the standard's gap
    gap_min = float(it["park_gap_m"])
    rm.set_q(dict(kit["park"]))
    gap = None
    for g, a, b in rm.gaps(gap_min):
        if frozenset((lk[a], lk[b])) in adj or lk[a] == lk[b]:
            continue
        if gap is None or g < gap[0]:
            gap = (g, a, b)
    items = []
    items.append(_item("interference.park.gap", gap is None or gap[0] >= gap_min,
                       "park, fingers closed: links that are not neighbours keep a gap of at least %.1f mm: %s" % (
                           gap_min * 1000, "yes (no pair closer)" if gap is None else "%.2f mm between %s and %s" % (gap[0] * 1000, gap[1], gap[2]))))
    items += _park_gap_open(kit, cat, gap_min, adj, lk)
    keys = ["zero", "park"] + ["sweep:" + j for arm, js in kit["chains"].items() for j in js]
    for k in keys:
        parts, ok = [], True
        for cls in ("adjacent", "other"):
            w = worst.get((k, cls))
            if w is None:
                parts.append("%s links: none" % cls)
            else:
                ok = ok and w[0] <= lim[cls]
                parts.append("%s links: %.2f mm between %s and %s at %s (max %.1f mm)" % (cls, w[0] * 1000, w[1], w[2], w[3], lim[cls] * 1000))
        items.append(_item("interference.%s" % k, ok, "%s: deepest penetration of the collision pieces, %s" % (k, "; ".join(parts))))
    return items


def _frame(z, x):
    z = np.asarray(z, float)
    z = z / np.linalg.norm(z)
    x = np.asarray(x, float)
    x = x - z * float(x @ z)
    x = x / np.linalg.norm(x)
    return np.column_stack([x, np.cross(z, x), z])


def open_hand_kit(kit, cat, work_dir):
    """a copy of the kit whose end-effector hand bodies carry the catalogue's open hand instead of their own pieces
    (fingers.open_hand: the palm's pieces and the fingers at the open end of their range, in the hand frame), placed
    in the body's frame by the tool frame (the kit's tool site against the module's tool_frame); the pieces are written
    to `work_dir` (outside the kit). -> (kit copy, [hand bodies])"""
    import copy
    from . import geometry as G
    k2 = copy.deepcopy(kit)
    k2.pop("world_meshes", None)
    bodies = []
    for tname, t in sorted(kit["tools"].items()):
        ee = cat["end_effectors"].get(t.get("end_effector") or "")
        oh = ((ee or {}).get("fingers") or {}).get("open_hand")
        if not oh:
            continue
        tf = ee["tool_frame"]
        R = _frame(t["z_axis"], t["x_axis"]) @ _frame(tf["z_axis"], tf["x_axis"]).T     # hand frame -> body frame
        p = np.asarray(t["pos_m"], float) - R @ np.asarray(tf["pos_m"], float)
        folder = os.path.join(cat.get("dir") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "catalogue"),
                              oh["collision"])
        files = []
        for f in sorted(x for x in os.listdir(folder) if x.endswith(".stl")):
            m = G.load_mesh(os.path.join(folder, f))
            m = trimesh.Trimesh(np.asarray(m.vertices, float) @ R.T + p, np.asarray(m.faces), process=False).convex_hull
            out = os.path.join(work_dir, "%s_open_%s" % (t["body"], f))
            G.write_stl(m, out)
            files.append(out)
        k2["bodies"][t["body"]]["collision"] = files
        bodies.append(t["body"])
    return k2, bodies


def _install_findings(kit, std, site, clearance):
    """the site's install check on the robot at park: its findings, or a `gateutil.Unjudged` record when the
    station's code raised while it judged the robot (either of its two calls on the kit)"""
    from msstation import install
    from . import gateutil
    rm = robotmodel.RobotModel(kit, mount=kit["mount"])
    rm.set_q(kit["park"])
    geoms = [g for g in range(rm.model.ngeom) if rm.gb[g] is not None]
    base = set(kit["units"][std["topology"]["base_unit"]]["bodies"])
    base_g = [g for g in geoms if rm.gb[g] in base]
    pieces = gateutil.result_or_unjudged("the site's install check (its pieces)", (), install.pieces_from_model, rm.model,
                                         rm.data, geoms, base_g)
    if isinstance(pieces, gateutil.Unjudged):
        return pieces
    return gateutil.result_or_unjudged("the site's install check", (), install.check, pieces, site, kit["mount"],
                                       kit["base_footprint"], clearance_m=clearance)


def _unjudged_install_item(iid, unjudged, hands):
    return _item(iid, False, "%s (%s)" % (gateutil.unjudged_text("the site's installation check", unjudged), hands))


def _park_gap_open(kit, cat, gap_min, adj, lk):
    """the gap between links at park with the catalogue's open hands in place of the hands' own pieces (the same rule
    and margin as with the fingers closed)"""
    import shutil
    import tempfile
    from . import catalogue as catmod
    from . import gateutil
    cat = cat or catmod.load_catalogue()
    work = tempfile.mkdtemp(prefix="open_hand_")
    try:
        k2, hands = open_hand_kit(kit, cat, work)
        if not hands:
            return []
        gateutil.at("checking the gap between links at park with the fingers open")
        rm = robotmodel.RobotModel(k2, mount=None)
        rm.set_q(dict(kit["park"]))
        gap = None
        for g, a, b in rm.gaps(gap_min):
            if frozenset((lk[a], lk[b])) in adj or lk[a] == lk[b]:
                continue
            if gap is None or g < gap[0]:
                gap = (g, a, b)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return [_item("interference.park.gap_open", gap is None or gap[0] >= gap_min,
                  "park, fingers open (the catalogue's open hand on %s): links that are not neighbours keep a gap of at least "
                  "%.1f mm: %s" % (", ".join(hands), gap_min * 1000, "yes (no pair closer)" if gap is None else
                                   "%.2f mm between %s and %s" % (gap[0] * 1000, gap[1], gap[2])))]


def check_install(rep, std, cat=None):
    """the site's install check (one function with the station's) on the nominal robot at park, with the published
    design-review clearance, twice: with the end effectors' hands as the kit has them (fingers closed) and with the
    catalogue's open hands in their place (fingers at the open end of their range: the same check at the same
    clearance, the rule the unit's build and the station apply). When the station's code raises while it judges the
    robot (an ordinary exception of either of its two calls on the kit), the rule fails and says so: one failed item
    `install.mount` that names the exception's type and that the item was not measured (with the fingers open:
    `install.mount.open`, the items of the closed hands kept). A failure of the station's own side stays the works'
    (WorksSideError): its public sheet that does not load, an ImportError or an OSError inside a call"""
    import shutil
    import tempfile
    from msstation import install
    from . import gateutil
    from . import catalogue as catmod
    kit = rep["kit"]
    cat = cat or catmod.load_catalogue()
    site = gateutil.works_call("the site's install check (its public sheet)", install.load_site)
    clearance = float(site["install_check"]["design_review_clearance_m"])
    found = _install_findings(kit, std, site, clearance)
    if isinstance(found, gateutil.Unjudged):
        items = [_unjudged_install_item("install.mount", found, "fingers closed")]
    else:
        items = [_item(f["id"], f["ok"], "%s (fingers closed; clearance %.0f mm)" % (f["text"], clearance * 1000))
                 for f in found]
    work = tempfile.mkdtemp(prefix="open_hand_")
    try:
        k2, hands = open_hand_kit(kit, cat, work)
        if hands:
            gateutil.at("checking the installation at the site with the fingers open")
            found = _install_findings(k2, std, site, clearance)
            if isinstance(found, gateutil.Unjudged):
                items.append(_unjudged_install_item("install.mount.open", found, "fingers open: the catalogue's open hand "
                                                    "on %s" % ", ".join(hands)))
                found = []
            for f in found:
                items.append(_item(f["id"] + ".open", f["ok"], "%s (fingers open: the catalogue's open hand on %s; clearance %.0f mm)"
                                   % (f["text"], ", ".join(hands), clearance * 1000)))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return items


def check_hardware_share(rep, std):
    """bought hardware at most the standard's share of the mass of its link's structural solids"""
    kit = rep["kit"]
    cap = std["hardware"]["max_share_of_link"]
    per = {}
    for b, m in rep["measure"].items():
        if m.get("role") != "structure":
            continue
        lk = kit["bodies"][b].get("link") or b
        for s in m["solids"]:
            acc = per.setdefault(lk, [0.0, 0.0])
            acc[1 if s["kind"] == "hardware" else 0] += float(s["mass_kg"])
    items = []
    for lk, (made, hw) in sorted(per.items()):
        if hw <= 0:
            continue
        share = hw / max(made + hw, 1e-12)
        items.append(_item("solid.link.%s.hardware" % lk, share <= cap, "link %s: bought hardware %.3f kg of %.3f kg of structural "
                           "solids (%.0f %%, max %.0f %%)" % (lk, hw, made + hw, 100 * share, 100 * cap)))
    return items


def check_topology(rep, std, design):
    kit = rep["kit"]
    items = []
    for arm, js in kit["chains"].items():
        last = js[-1]
        case = design["joints"][last]["module"]
        out_b = design["modules"][case].get("output_body")
        h = design["tools"][arm + "_tool"]["end_effector"]
        ok = False
        for mm in kit["mates"]:
            if mm["kind"] == "flange" and mm["rotor"] == out_b and h in (mm["carrier"], mm["part"]):
                ok = True
        items.append(_item("topology.%s.end_effector" % arm, ok, "arm %s: the end effector %s bolted on the output of the last joint's module (%s): %s"
                           % (arm, h, case, "yes" if ok else "NO")))
    return items


def check_bom(design, bom):
    """the release against the requirements review's BOM: the same joints and arms; a module or end effector changed
    is a re-sizing (accepted: the procedure is repeated with the works' masses under sizing.*)"""
    if bom is None:
        return []
    items = []
    bj = bom.get("joints") or {}
    for j, jj in design["joints"].items():
        want = bj.get(j)
        have = design["modules"][jj["module"]]["catalogue_id"]
        if want is None:
            items.append(_item("bom.%s" % j, False, "joint %s: not in the requirements review's BOM" % j))
        else:
            items.append(_item("bom.%s" % j, True, "joint %s: module %s%s" % (j, have, "" if want == have else " (re-sized from %s)" % want)))
    for j in bj:
        if j not in design["joints"]:
            items.append(_item("bom.%s" % j, False, "joint %s of the requirements review's BOM is not in the release" % j))
    for h, e in design["end_effectors"].items():
        want = (bom.get("end_effectors") or {}).get(e["arm"])
        items.append(_item("bom.%s_end_effector" % e["arm"], want is not None, "arm %s: end effector %s%s" % (
            e["arm"], e["catalogue_id"], "" if want == e["catalogue_id"] else " (BOM: %s)" % want)))
    return items


def check_sizing(rep, std, cat, urs):
    kit = rep["kit"]
    robot = sizing.robot_from_kit(kit)
    modules = {j: v["motor"] for j, v in kit["joints"].items()}
    r = sizing.acceptance(robot, urs, cat, modules, kit["park"], bay=None)
    for it in r["items"]:
        it["id"] = "sizing." + it["id"]
        it["public"] = "with the works' computed masses: " + it["public"]
    return r["items"], r


def check_structure(rep, std, urs):
    from . import structure
    kit = rep["kit"]
    st = std["structure"]
    r = structure.check(kit, std, urs, stations=st["stations_per_link"])
    items = []
    tool_roles = set(st["exempt_link_roles"])
    for row in r["links"]:
        if "utilisation" not in row:
            roles = set(kit["bodies"][b].get("role") for b in kit["bodies"] if (kit["bodies"][b].get("link") or b) == row["link"])
            if row["skipped"] == "no span":
                items.append(_item("structure.%s.section" % row["joint"], True, "link moved by %s: its load path is shorter than %.0f mm (no bending lever)"
                                   % (row["joint"], 1000 * st["min_span_m"])))
            elif roles and roles <= tool_roles:
                items.append(_item("structure.%s.section" % row["joint"], True, "link moved by %s: the catalogue end effector alone (its maker rates it)"
                                   % row["joint"]))
            else:
                items.append(_item("structure.%s.section" % row["joint"], False, "link moved by %s (%s): %s: the works cannot section it, so it "
                                   "carries no rated load (made structural solids must run along its load path from %s to the next joint)"
                                   % (row["joint"], row["link"], row["skipped"], row["joint"])))
            continue
        ok = row["utilisation"] <= 1.0
        items.append(_item("structure.%s.stress" % row["joint"], ok,
                           "link moved by %s: largest bending stress %.1f MPa at %s (allowed %.1f MPa = %s yield / %.1f), section %.0f mm^2"
                           % (row["joint"], row["stress_MPa"], row["station_m"], row["allowed_MPa"], row["material"], st["safety_factor"], row["area_mm2"])))
    for arm, dv in r["tool_deflection_m"].items():
        items.append(_item("structure.%s.deflection" % arm, dv <= st["tool_deflection_max_m"],
                           "arm %s: the tool point's static deflection under the rated payload %.2f mm (max %.1f mm)"
                           % (arm, dv * 1000, st["tool_deflection_max_m"] * 1000)))
    return items, r



# ------------------------------------------------------------------ one piece, a module mounted, a seat, the neck
def _mm2(a):
    return "{:,.0f} mm^2".format(a * 1e6)


def _gap_text(gap, reach, what):
    if gap is None:
        return "%s more than %.0f mm away" % (what, reach * 1000)
    return "%s %.2f mm away" % (what, gap * 1000)


def _measured(fn, *args):
    """a measurement's result, or (None, the reason) when it did not complete (the rule then fails and says so); a
    refused allocation leaves the review as the works' memory limit"""
    try:
        return fn(*args), None
    except MemoryError:
        raise
    except Exception as e:  # noqa: BLE001 - a measurement that did not complete fails its item
        return None, "%s: %s" % (type(e).__name__, str(e).replace("\n", " ")[:200])


def check_one_piece(rep, std, cells):
    """rule solids.one_piece: every unit (all its bodies) and every rigid link (all bodies of one link): every solid
    of its bodies (made, hardware, the catalogue's) filled each on its own on one grid; the largest piece of cells
    that touch holds at least the standard's share of the cells"""
    from . import structure
    kit = rep["kit"]
    bodies = kit["bodies"]
    op = std["structure"]["one_piece"]
    link = {b: bb.get("link") or b for b, bb in bodies.items()}
    groups = [("unit", u, sorted(kit["units"][u]["bodies"])) for u in sorted(kit["units"])]
    groups += [("link", lk, sorted(b for b in bodies if link[b] == lk)) for lk in sorted(set(link.values()))]
    items, data = [], {}
    for kind, name, bs in groups:
        ms = [(b, mat, m) for b in bs for mat, m in cells.meshes(b)]
        if not ms:
            continue
        iid = "%s.%s.one_piece" % (kind, name)
        pitch = structure.group_pitch([m for _b, _mat, m in ms], std)

        def measure():
            return structure.pieces([cells.cells(b, mat, m, pitch) for b, mat, m in ms], pitch)
        r, why = _measured(measure)
        if r is None:
            items.append(_item(iid, False, "%s %s: its solids could not be filled as voxels (%s): the rule fails" % (kind, name, why)))
            continue
        data[iid] = {"pieces": r["pieces"], "largest_share": r["largest_share"], "cells": r["cells"], "pitch_m": pitch}
        ok = r["largest_share"] >= op["min_largest_share"]
        text = ("%s %s: its solids (%d bodies, hardware and catalogue parts included) filled as voxels of %.2f mm are %d "
                "piece%s, the largest holding %.4f of the cells (min %.2f)" % (
                    kind, name, len(set(b for b, _mat, _m in ms)), pitch * 1000, r["pieces"], "" if r["pieces"] == 1 else "s",
                    r["largest_share"], op["min_largest_share"]))
        if not ok:
            text += "; the next largest piece holds %.4f, around (%s) m in R" % (
                r["shares"][1], ", ".join("%.3f" % v for v in r["next_at_m"]))
        items.append(_item(iid, ok, text))
    return items, data


def check_module_mount(rep, std, cells):
    """rule structure.module_mount: the case of every joint module bears on the made structural solids of its own
    link: the sampled points of the case's surface inside them or within the contact band stand for at least the
    standard's area"""
    from . import structure
    kit = rep["kit"]
    bodies = kit["bodies"]
    mm = std["structure"]["module_mount"]
    band = float(std["mates"]["flange"]["pad"]["contact_band_m"])
    reach = float(mm["distance_reported_up_to_m"])
    link = {b: bb.get("link") or b for b, bb in bodies.items()}
    items, data = [], {}
    for b in sorted(bodies):
        if bodies[b].get("role") != "module_case":
            continue
        lk = link[b]
        iid = "structure.%s.mount" % b
        case = [m for _mat, m in cells.meshes(b)]
        made = [m for o in sorted(bodies) if link[o] == lk and bodies[o].get("role") == "structure" for _mat, m in cells.made(o)]
        head = "module case %s (link %s)" % (b, lk)
        if not case:
            items.append(_item(iid, False, "%s: the case has no solid to sample: the rule fails" % head))
            continue
        if not made:
            data[iid] = {"area_m2": 0.0, "gap_m": None}
            items.append(_item(iid, False, "%s: 0 mm^2 of the case bears on made material (min %s): the link has no made "
                               "structural solid" % (head, _mm2(mm["min_area_m2"]))))
            continue
        r, why = _measured(structure.contact, case, made, band, reach, int(mm["points"]), int(mm["points_per_mesh_min"]), int(mm["seed"]))
        if r is None:
            items.append(_item(iid, False, "%s: the contact could not be measured (%s): the rule fails" % (head, why)))
            continue
        data[iid] = {"area_m2": r["area_m2"], "gap_m": r["gap_m"]}
        ok = r["area_m2"] >= mm["min_area_m2"]
        items.append(_item(iid, ok, "%s: %s of the case's surface lies inside or within %.1f mm of the link's made "
                           "structural solids (min %s; %d points); %s" % (
                               head, _mm2(r["area_m2"]), band * 1000, _mm2(mm["min_area_m2"]), r["points"],
                               _gap_text(r["gap_m"], reach, "the nearest made material"))))
    return items, data


def check_seat_contact(rep, std, cells):
    """rule mates.seat_contact: the moved unit of every seat mate bears on its carrier's unit (every solid of both,
    hardware included): the sampled points of the moved unit's surface inside the carrier unit's solids or within
    the contact band stand for at least the standard's area"""
    from . import structure
    kit = rep["kit"]
    bodies = kit["bodies"]
    sc = std["mates"]["seat"]["contact"]
    mm = std["structure"]["module_mount"]
    band = float(std["mates"]["flange"]["pad"]["contact_band_m"])
    reach = float(mm["distance_reported_up_to_m"])
    items, data = [], {}
    for mate in kit["mates"]:
        if mate.get("kind") != "seat":
            continue
        iid = "mate.%s.contact" % mate["id"]
        pu = mate["unit"]
        cu = bodies[mate["carrier"]]["unit"]
        part = [m for b in sorted(kit["units"][pu]["bodies"]) for _mat, m in cells.meshes(b)]
        car = [m for b in sorted(kit["units"][cu]["bodies"]) for _mat, m in cells.meshes(b)]
        head = "mate %s (seat): unit %s on unit %s" % (mate["id"], pu, cu)
        if not part or not car:
            data[iid] = {"area_m2": 0.0, "gap_m": None}
            items.append(_item(iid, False, "%s: 0 mm^2 in contact (min %s): unit %s has no solid" % (
                head, _mm2(sc["min_area_m2"]), pu if not part else cu)))
            continue
        r, why = _measured(structure.contact, part, car, band, reach, int(mm["points"]), int(mm["points_per_mesh_min"]), int(mm["seed"]))
        if r is None:
            items.append(_item(iid, False, "%s: the contact could not be measured (%s): the rule fails" % (head, why)))
            continue
        data[iid] = {"area_m2": r["area_m2"], "gap_m": r["gap_m"]}
        ok = r["area_m2"] >= sc["min_area_m2"]
        items.append(_item(iid, ok, "%s: %s of %s's surface lies inside or within %.1f mm of the solids of unit %s (min %s; "
                           "%d points); %s" % (head, _mm2(r["area_m2"]), pu, band * 1000, cu, _mm2(sc["min_area_m2"]),
                                               r["points"], _gap_text(r["gap_m"], reach, "the nearest solid of the carrier's unit"))))
    return items, data


def _neck_text(r, std):
    st = std["structure"]
    two = " and ".join("%s (%s)" % (b, w) for b, w in r["bodies"])
    head = "link moved by %s (%s)" % (r["joint"], r["link"])
    c = r["case"]
    if c == "fewer_bodies":
        return "%s: fewer than two catalogue bodies bring its load in and take it out on this link (%s): no section between two of them" % (
            head, two or "none")
    if c == "too_many_bodies":
        return "%s: %d catalogue bodies of the two joints' modules lie on this link (%s), the rule takes one of each: the rule fails" % (
            head, len(r["bodies"]), two)
    if c == "bolted":
        return "%s: %s are bolted to each other (flange mate %s): no section of the link's material lies between them" % (head, two, r["mate"])
    if c == "unmeasured":
        return "%s: the narrowest section between %s could not be measured (%s): the rule fails" % (head, two, r["why"])
    grid = "voxels of %.2f mm%s" % (r["pitch_m"] * 1000, (", coarsened %d times to the cap of %s cells" % (
        r["coarsened"], "{:,}".format(int(st["neck"]["max_material_cells"])))) if r["coarsened"] > 1 else "")
    if c == "no_patch":
        return "%s: %s bear%s on no material of the link (no cell of its solids, hardware included, within one cell of it; %s)" % (
            head, " and ".join(r["empty"]), "s" if len(r["empty"]) == 1 else "", grid)
    if c == "not_joined":
        return "%s: no material of the link joins %s (its solids, hardware included, as %s)" % (head, two, grid)
    return ("%s: the narrowest section of its material between %s is %s%s at (%s) m in R, normal (%s); the largest bending "
            "stress there %.1f MPa (allowed %.1f MPa = %s yield / %.1f; %s)" % (
                head, two, _mm2(r["neck_area_m2"]), " (the two bodies clamp one layer of material)" if c == "layer" else "",
                ", ".join("%.3f" % v for v in r["at_m"]), ", ".join("%.2f" % v for v in r["normal"]), r["stress_Pa"] / 1e6,
                r["allowed_Pa"] / 1e6, r["material"], st["safety_factor"], grid))


def check_neck(rep, std, urs, cells):
    """rule structure.neck: for every link a joint moves that has a made structural solid, the narrowest section of
    its material (made and hardware) between the two catalogue bodies that bring its load in and take it out, and
    the bending stress there under the stations' loads, below the weakest made material's yield / safety factor"""
    from . import structure
    rows, why = _measured(structure.necks, rep["kit"], std, urs, cells)
    if rows is None:
        return [_item("structure.all.neck", False, "the narrowest sections could not be measured (%s): the rule fails" % why)], {}
    items, data = [], {}
    for r in rows:
        iid = "structure.%s.neck" % r["joint"]
        items.append(_item(iid, r["ok"], _neck_text(r, std)))
        data[iid] = {k: r[k] for k in ("case", "neck_area_m2", "section_area_m2", "stress_Pa", "utilisation", "material_cells",
                                       "pitch_m", "coarsened") if k in r}
    return items, data


CELL_NEEDS_SOUND = ("compile", "solids.closed", "solids.triangles", "units.loose_cap", "units.base_rigid", "topology.chain")
CELL_RULE_STATEMENT = ("the three rules the assembly cell judges with its own simulator are not judged by this checker: the "
                       "bench plan (rules B3 to B6 and B8: cell.stable_rest, cell.graspable, cell.riser, "
                       "cell.bench_space, cell.mate_reach), rule B10 (cell.rest_reach) and the jig check (rule B7: cell.jig); "
                       "the works judge them at the design review by the rules the standard prints")


def check_body_frames(rep, std):
    """B9: every body frame a translation of R; the visual materials from the cell's list"""
    kit = rep["kit"]
    allowed = set(std["assembly"]["visual_materials"])
    bad = []
    for b, bb in kit["bodies"].items():
        T = np.asarray(bb["T_design_arm"], float)
        if not np.allclose(T[:3, :3], np.eye(3), atol=1e-9):
            bad.append("%s: rotated frame" % b)
        for mat in bb.get("visual") or {}:
            if mat not in allowed:
                bad.append("%s: visual material %s" % (b, mat))
    return [_item("cell.body_frames", not bad, "B9 body frames parallel to R and visual materials from %s: %s"
                  % (sorted(allowed), "yes" if not bad else "; ".join(bad[:20])))]


def check_compiled(rep, std, cat, urs, design, bom=None, cell_rules=None):
    """every rule of the design review on a compiled release; `cell_rules` (rep, std) -> (items, data) judges the
    assembly cell's rules (the works' review gives it; without it they are stated as not judged here)"""
    items = []
    for p in rep["problems"]:
        items.append(_item("compile", False, p))
    items += check_solids(rep, std)
    items += check_fixed_unit(rep, std)
    items += check_units(rep, std)
    items += check_loose_cap(rep, std)
    items += check_base_unit(rep, std)
    items += check_joint_axes(rep, std, design)
    items += check_topology(rep, std, design)
    items += check_chain(rep, std)
    items += check_flanges(rep, std)
    items += check_hardware_share(rep, std)
    gateutil.at("checking interference over the joints' ranges")
    items += check_interference(rep, std, cat=cat)
    gateutil.at("checking the installation at the site")
    items += check_install(rep, std, cat)
    gateutil.at("checking the structure")
    si_, sr_ = check_structure(rep, std, urs)
    items += si_
    from . import structure
    cells = structure.Cells(rep["kit"])          # the kit's meshes and their cells, shared by the next four rules
    gateutil.at("checking that every unit and every link is one piece")
    i_, d_one = check_one_piece(rep, std, cells)
    items += i_
    gateutil.at("checking that every joint module's case bears on its link")
    i_, d_mount = check_module_mount(rep, std, cells)
    items += i_
    gateutil.at("checking that every seated part touches its carrier")
    i_, d_seat = check_seat_contact(rep, std, cells)
    items += i_
    gateutil.at("checking the narrowest section of every link")
    i_, d_neck = check_neck(rep, std, urs, cells)
    items += i_
    del cells
    items += check_bom(design, bom)
    gateutil.at("repeating the requirements procedure with the works' masses")
    si, sr = check_sizing(rep, std, cat, urs)
    items += si
    items += check_body_frames(rep, std)
    cr = None
    notes = []
    unsound = sorted(set(gateutil.rule02(i["id"]) for i in items if not i["ok"]) & set(CELL_NEEDS_SOUND))
    if cell_rules is not None and unsound:
        cr = {"skipped": unsound}
        notes.append("the assembly cell's rules B1, B3 to B8 and B10 were not run: the kit breaks %s (the cell builds only a "
                     "kit whose solids and pieces the works take, whose loose units are within the cap and whose base unit "
                     "and arms the topology allows); they run once those pass" % ", ".join(unsound))
    elif cell_rules is not None:
        import gc
        rep.pop("world_meshes", None)
        gc.collect()
        ci, cr = cell_rules(rep, std)
        items += ci
    else:
        notes.append(CELL_RULE_STATEMENT)
    for b, m in sorted(rep["measure"].items()):
        p = m.get("pieces") or {}
        fit = p.get("designer_fit")
        if fit and fit.get("refused"):
            notes.append("body %s: your collision pieces were not used (%s); the works' pieces were (%s)" % (b, fit["refused"], p.get("route")))
    return items, notes, {"sizing": sr, "structure": sr_, "cell": cr,
                          "solids_as_material": {"one_piece": d_one, "module_mount": d_mount, "seat_contact": d_seat, "neck": d_neck}}
