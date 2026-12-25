"""Reading a kit directory for the assembly cell, and the cell's own standard constants.

A kit is a directory: `kit.json` (format `ms-kit/1`; the cell reads the keys listed in INTERFACE.md), `meshes/visual/`,
`meshes/collision/`, `parts/`. Everything the cell needs to know about a kit comes from its tables, never from a body
or unit name pattern:

  * the base unit: the one unit with `free: false` (it stands in the cell's fixture); its root body from `units`;
  * the height of the robot frame above the bench top when the base unit stands in the fixture: `arm_mount`;
  * the rigid links of the built robot: from the kit's `links` (every link's bodies and the joint that moves it) where
    the kit holds `links` and `chains` (every compiled kit); a joint's two bodies in `joint_links` are any body of
    each of the two links its hinge joins;
  * the order of the joints from the base on each arm: by links where the kit holds them (a joint whose proximal
    body lies in the base unit's link is the first; a joint whose proximal body lies in the link that joint n moves
    is joint n + 1; equal to the joint's place in `chains`), else from `joint_links` and the bodies' units (a kit
    without links: the proximal body on the base unit, or the very body another joint names as its distal body);
  * the joints powered while the robot is built: the first `power_hold.from_base` joints of each arm counted from the
    base (a rule of the cell's standard, `CELL_STANDARD`), with the gains of their position from the base;
  * contact classes: a body belongs to the unit its `bodies[...]["unit"]` names.

The mates' tolerances, capture and fastening constants are the cell's (`CELL_STANDARD["mate"]`): `apply_standard`
writes them over whatever the kit carries, so no kit field changes how a mate fastens.
"""
import copy
import json
import os

__all__ = ["KitError", "CELL_STANDARD", "load_kit", "check_tables", "base_unit", "base_root", "frame_above_bench_m",
           "joint_order", "power_hold_table", "apply_standard", "unit_bodies", "loose_units", "mate_order",
           "body_links"]


class KitError(ValueError):
    """A kit the cell cannot build (the message names the table and the entry)."""


# The cell's standard: the numbers a kit cannot change.
CELL_STANDARD = {
    # every mate: the tolerances of the fastening predicate (seat: pose; flange: axis, face, clock on the bolt pitch)
    "mate": {"tol_pos_mm": 1.5, "tol_ang_deg": 3.0, "axial_tol_mm": 1.5, "bolt_pitch_deg": 60.0},
    # the coupling: capture region, hold time, rest speeds, release hysteresis, the soft hold's stiffness
    "coupling": {"hold_ticks": 50, "rel_speed_max_m_s": 0.005, "rest_ang_speed_max_deg_s": 2.0, "capture_pos_m": 0.004,
                 "capture_ang_deg": 8.0, "capture_axial_m": 0.004, "capture_seat_depth_m": 0.003, "release_factor": 2.0,
                 "soft_solref": [0.04, 1.0]},
    # while a robot is built the drives of the first joints of each arm from the base hold the angle they were
    # fastened at (kp N m/rad, kd N m s/rad, max N m by position from the base); the others are unpowered
    "power_hold": {"from_base": 3, "gains": [[40.0, 1.5, 10.0], [40.0, 1.5, 10.0], [25.0, 1.0, 5.0]]},
    # the base unit stands in the fixture with the robot frame turned by this yaw about the vertical (the robot's
    # front towards the two Pandas)
    "fixture": {"yaw_deg": 180.0, "jitter_m": 0.01},
    # the robot frame's height above the bench top is `arm_mount.frame_above_bench_m`; a kit that gives only the
    # pedestal top (the frame's height above the base plate's top face) stands 1 mm higher (the plate)
    "plate_m": 0.001,
    # a kit holds at most this many mates (the inspection's items mate.01 .. mate.48)
    "max_mates": 48,
}


def load_kit(kit_dir):
    """the kit's table with "dir" set. The loader is strict: `kit.json` must be JSON with finite numbers only (no
    NaN, no infinity, no overflowing literal), an object with the tables the cell reads, at most
    1 to `CELL_STANDARD["max_mates"]` mates with unique ids, a build order naming each mate once, and contact exclusions
    between two bodies of one unit, or (on a kit that holds `links` and `chains`) of one rigid link. Raises KitError
    naming the table and the entry."""
    from .release import strict_load_file
    p = os.path.join(kit_dir, "kit.json")
    if not os.path.isfile(p):
        raise KitError("no kit.json in the kit directory")
    try:
        kit = strict_load_file(p)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise KitError("kit.json does not load: %s" % str(e)[:200])
    if not isinstance(kit, dict):
        raise KitError("kit.json is not an object")
    for k in ("units", "loose", "bodies", "mates", "joints"):
        if k not in kit:
            raise KitError("kit.json has no '%s'" % k)
    check_tables(kit)
    kit["dir"] = kit_dir
    return kit


def check_tables(kit):
    """the kit's tables as the cell needs them (KitError otherwise)"""
    if not all(isinstance(kit[k], dict) for k in ("units", "bodies", "joints")) or not isinstance(kit["mates"], list) \
            or not isinstance(kit["loose"], list):
        raise KitError("units, bodies and joints are tables, mates and loose are lists")
    for bn, bb in kit["bodies"].items():
        if not isinstance(bb, dict) or bb.get("unit") not in kit["units"]:
            raise KitError("bodies[%s]: its unit is not in units" % bn)
    for u in kit["loose"]:
        if u not in kit["units"] or u not in kit["bodies"]:
            raise KitError("loose unit %s: not a unit with a root body" % u)
    n_max = int(CELL_STANDARD["max_mates"])
    if not kit["mates"]:
        raise KitError("the kit holds no mate (a robot is built by its mates: at least one)")
    if len(kit["mates"]) > n_max:
        raise KitError("the kit holds %d mates; the standard allows at most %d" % (len(kit["mates"]), n_max))
    ids = []
    for mm in kit["mates"]:
        if not isinstance(mm, dict) or not isinstance(mm.get("id"), str):
            raise KitError("a mate without an id")
        for k in ("carrier", "part"):
            if mm.get(k) not in kit["bodies"]:
                raise KitError("mate %s: its %s is not a body of the kit" % (mm["id"], k))
        ids.append(mm["id"])
    if len(set(ids)) != len(ids):
        raise KitError("two mates with one id")
    order = kit.get("order")
    if order is not None:
        if not isinstance(order, list) or len(set(order)) != len(order) or any(o not in ids for o in order):
            raise KitError("order: each mate of the kit at most once, and only mates of the kit")
    link_of = None
    for pair in kit.get("extra_excludes") or []:
        if not (isinstance(pair, list) and len(pair) == 2 and all(b in kit["bodies"] for b in pair)):
            raise KitError("extra_excludes: pairs of bodies of the kit")
        ua, ub = (kit["bodies"][b]["unit"] for b in pair)
        if ua != ub:
            # two bodies of one rigid link in two units (a seated part and its carrier, a bearing's body in another
            # unit of its link): loaded on a kit that states its links; the cell adds no exclusion for the pair
            if link_of is None:
                link_of = body_links(kit) or {}
            la, lb = link_of.get(pair[0]), link_of.get(pair[1])
            if la is not None and la == lb:
                continue
            if not link_of:
                raise KitError("extra_excludes: %s and %s belong to two units (a contact exclusion joins two bodies of "
                               "one unit only)" % tuple(pair))
            raise KitError("extra_excludes: %s and %s belong to two units and two links (a contact exclusion joins two "
                           "bodies of one unit or of one rigid link)" % tuple(pair))
    return kit


def body_links(kit):
    """{body: link} from the kit's `links` table (each link with its `bodies` and `parent_joint`), or None for a kit
    that holds no `links` and `chains` (such a kit is read by its bodies and units). Raises KitError for a `links`
    table the cell cannot read (a link without its list of bodies, a body in two links)."""
    links, chains = kit.get("links"), kit.get("chains")
    if not isinstance(links, dict) or not isinstance(chains, dict):
        return None
    out = {}
    for ln, ll in links.items():
        if not isinstance(ll, dict) or not isinstance(ll.get("bodies"), list):
            raise KitError("links[%s]: a link names its bodies" % ln)
        for b in ll["bodies"]:
            if b in out:
                raise KitError("links: body %s lies in two links (%s and %s)" % (b, out[b], ln))
            out[b] = ln
    return out


def base_unit(kit):
    """the unit that stands in the fixture: the one unit with free false"""
    fixed = [u for u, uu in kit["units"].items() if not uu.get("free", True)]
    if len(fixed) != 1:
        raise KitError("a kit has exactly one fixed unit (units[...].free false); this one has %d" % len(fixed))
    return fixed[0]


def base_root(kit):
    u = base_unit(kit)
    root = kit["units"][u].get("root", u)
    if root not in kit["bodies"]:
        raise KitError("the base unit's root body %r is not in bodies" % root)
    return root


def unit_bodies(kit):
    """{unit: [bodies]} from the bodies' own unit field"""
    out = {}
    for bn, bb in kit["bodies"].items():
        out.setdefault(bb["unit"], []).append(bn)
    return out


def loose_units(kit):
    return list(kit["loose"])


def mate_order(kit):
    """every mate of the kit in its build order: the kit's `order`, then the mates it does not list"""
    order = list(kit.get("order") or [])
    return order + [mm["id"] for mm in kit["mates"] if mm["id"] not in order]


def frame_above_bench_m(kit):
    """the robot frame's height above the bench top with the base unit in the fixture (m)"""
    am = kit.get("arm_mount") or {}
    if am.get("frame_above_bench_m") is not None:
        return float(am["frame_above_bench_m"])
    if am.get("pedestal_top_m") is not None:
        return float(am["pedestal_top_m"]) + CELL_STANDARD["plate_m"]
    raise KitError("arm_mount gives neither frame_above_bench_m nor pedestal_top_m")


def joint_order(kit):
    """{joint: {"side", "n"}}: the joints' places from the base on each arm. A kit that holds `links` and `chains`
    (every compiled kit) is read by its links: n = 1 for a joint whose proximal body lies in the base unit's link,
    n + 1 for a joint whose proximal body lies in the link that a joint n moves (its distal link), whichever body of
    the link `joint_links` names; n equals the joint's place in its arm's `chains` (KitError where they disagree).
    Any other kit is read by its bodies: n = 1 for a joint whose proximal body belongs to the base unit, n + 1 for a
    joint whose proximal body is the distal body of a joint n. A proximal body in neither place, and a loop, raise
    KitError naming the joint and the body."""
    link_of = body_links(kit)
    if link_of is not None:
        return _joint_order_by_links(kit, link_of)
    links = kit.get("joint_links") or {}
    base = base_unit(kit)
    unit_of = {bn: bb["unit"] for bn, bb in kit["bodies"].items()}
    by_dist = {}
    for jn, pd in links.items():
        by_dist.setdefault(pd[1], []).append(jn)
    out = {}

    def depth(jn, seen):
        if jn in out:
            return out[jn]["n"]
        if jn in seen:
            raise KitError("joint_links has a loop at %s" % jn)
        prox = links[jn][0]
        if unit_of.get(prox) == base:
            n = 1
        else:
            up = by_dist.get(prox) or []
            if len(up) != 1:
                raise KitError("joint %s: its proximal link %s is neither on the base unit nor the distal link of one joint" % (jn, prox))
            n = depth(up[0], seen | {jn}) + 1
        side = (kit["joints"].get(jn) or {}).get("side")
        out[jn] = {"side": side, "n": n}
        return n

    for jn in links:
        if jn in kit["joints"]:
            depth(jn, set())
    return out


def _joint_order_by_links(kit, link_of):
    """joint_order on a kit that states its links (`links`, `chains`)"""
    jl = kit.get("joint_links") or {}
    base_link = link_of.get(base_root(kit))
    if base_link is None or kit["links"][base_link].get("parent_joint") is not None:
        raise KitError("links: the base unit's root body lies in no link without a parent joint")
    moved_by = {}
    for ln, ll in kit["links"].items():
        pj = ll.get("parent_joint")
        if pj is not None:
            moved_by.setdefault(ln, []).append(pj)
    out = {}

    def depth(jn, seen):
        if jn in out:
            return out[jn]["n"]
        if jn in seen:
            raise KitError("joint_links has a loop at %s" % jn)
        prox = jl[jn][0]
        pl = link_of.get(prox)
        if pl is not None and pl == base_link:
            n = 1
        else:
            up = [j for j in moved_by.get(pl, []) if j in jl and j in kit["joints"]]
            if pl is None or len(up) != 1:
                raise KitError("joint %s: its proximal body %s lies neither in the base unit's link nor in the link one "
                               "joint moves" % (jn, prox))
            n = depth(up[0], seen | {jn}) + 1
        side = (kit["joints"].get(jn) or {}).get("side")
        out[jn] = {"side": side, "n": n}
        return n

    for jn in jl:
        if jn in kit["joints"]:
            depth(jn, set())
    place = {}
    for arm, js in kit["chains"].items():
        for i, jn in enumerate(js if isinstance(js, list) else []):
            place[jn] = (arm, i + 1)
    for jn, o in out.items():
        if jn not in place:
            raise KitError("joint %s: in no arm of chains" % jn)
        if place[jn][1] != o["n"]:
            raise KitError("joint %s: %d from the base by its links, %d in chains[%s]" % (jn, o["n"], place[jn][1],
                                                                                       place[jn][0]))
    return out


def power_hold_table(kit, standard=None):
    """{joint: (kp, kd, max)} of the joints held under power while the robot is built"""
    ph = (standard or CELL_STANDARD)["power_hold"]
    n_max = int(ph["from_base"])
    gains = ph["gains"]
    out = {}
    for jn, o in joint_order(kit).items():
        if o["n"] <= n_max:
            out[jn] = tuple(float(v) for v in gains[o["n"] - 1])
    return out


def apply_standard(kit, standard=None):
    """a copy of the kit with the cell's mate constants written over the mates' own"""
    st = (standard or CELL_STANDARD)["mate"]
    k = copy.copy(kit)
    k["mates"] = []
    for mm in kit["mates"]:
        x = dict(mm)
        x["tol_pos_mm"] = float(st["tol_pos_mm"])
        x["tol_ang_deg"] = float(st["tol_ang_deg"])
        if x.get("kind") == "flange":
            x["axial_tol_mm"] = float(st["axial_tol_mm"])
            x["bolt_pitch_deg"] = float(st["bolt_pitch_deg"])
            x.setdefault("design_clock_deg", 0.0)
        x.setdefault("requires", [])
        x.setdefault("co_welds", [])
        x.setdefault("weight", 1.0)
        k["mates"].append(x)
    return k
