"""Gate 06 (environment): the agent's twin of the station against the station as installed.

The hand-in (``handin/environment/``: ``station.xml`` + ``site.json`` on the twin contract) is parsed, compiled and
measured in a confined child that holds no station data (``handin_child.py``): it is given the attempt's probes on
standard input (points, rays, boxes, segments; never what the station reads there) and runs the gate's own
instruments (``standard.py``) on the twin. This process builds nothing from agent geometry: it runs the same
instruments on the station's own reference twin and compares the two sets of numbers.

  (a) geometry   the belt's top plane and edges; the far rail, the near guides, the lip; the leg frame in the
                 robot's reach (its y face only: the mounting plate's front edge gives its x); the infeed camera's
                 housing; the set-down zone's and the indexing zone's ends and the scan line, read as the contract's
                 rows say (``standard.zone_y`` / ``standard.line_y``): of a zone, the place along the twin belt's
                 travel of the site's centre and the site's half size on its own axis that runs most nearly along
                 the travel, the ends that place less and plus that half size, on the twin's centre line; of the
                 scan line, the place along the travel of the site's centre, on the centre line; where the site
                 lies across the belt, its height, its extent across and how it is turned or tilted are not read.
                 What the documents state is not graded is listed in NOT_GRADED. Each item scores 1 within its full band, 0 at
                 or beyond its zero band (errors are rounded to 1e-9 first), linearly between. Every ray of an item
                 is checked against the station as installed: it meets the part the item names first, or it is
                 drawn again.
  (b) cameras    points drawn on and above the belt in each fixed camera's view, projected through the hand-in's
                 installed camera model and through the true camera: the median pixel error, banded.
  (c) belt       reference boxes set on the belt and carried by it in the gate's standard simulation (the gate drives
                 the belt at a drawn speed, running or indexing, for a drawn time): where each box is against where
                 it is on the true station, or that both left the belt at its end.
  (d) structure  straight sweeps of a sphere near every part of the station's structure in the robot's reach, judged
                 hit or clear in the twin and in the truth (a hit sweep meets only its part; sweeps within 8 mm of
                 grazing, or near a published structure volume, are not drawn): Youden's J of the twin's verdicts;
                 zero unless every part in reach is present in the twin (short segments inside each part, and inside
                 the unseen structure each published volume holds, must meet the twin's structure), and zero when
                 the twin's structure meets one of the free lines (a lattice of lines through the robot's bay, the
                 space over the belt and the parcels' corridor, with a drawn offset, clear of the station by a
                 margin).

q6 = 0.35 a + 0.25 b + 0.20 c + 0.20 d, and 0 when the twin's belt is not the station's belt (identity: the belt's
top within 25 mm, both edges within 40 mm, the travel within 10 deg). Pass: q6 >= 0.6, the identity rule, and every
critical item (each critical geometry item, each camera, the belt motion, the structure) at CRITICAL_FLOOR (0.6) or
more of its own credit. Every attempt draws its own probes (``ctx.draw``); the agent learns only pass / fail and
the names of the failed item groups.

The parser child runs under the contract's published limits (CPU seconds, address space, output size, the
compile's CPU seconds) and the works' wall-clock guard: the gate makes ONE ``ctx.child`` call per parse and maps the
works' answer (``childcall.outcome_of``): ``ok`` to its own judgement, ``limit`` (the works ran the child twice and
it ended the same way) to the contract finding ``limits`` naming the limit, ``works`` to a fault of the works (the
exception voids the attempt). A re-computation asks for the session's own CPU-second and address-space limits (the
works' verifier applies its factor to them, RECOMPUTE_LIMIT_FACTOR = 10 times) and widens the child's own compile
limit by the same factor; it does not re-judge an attempt whose recorded finding is ``limits``. The
hidden configuration's test hook (``limits_override``) is honoured only in the development regime.
"""

from __future__ import annotations

import json
import math
import os
import sys

import numpy as np

from . import standard as S
from .childcall import LIMIT_CODE, LocalChildren, WorksFault, outcome_of
from .truth import MissingInstallation, load_truth, true_twin_texts

__all__ = ["GATE", "run_gate", "recompute", "judge", "evaluate_folder", "describe_folder", "truth_description",
           "make_probes", "child_probes", "BANDS", "WEIGHTS", "GROUP_WEIGHTS", "PASS_AT", "ITEM_GROUPS", "REACH",
           "WorksFault", "NOT_GRADED", "reach_parts", "CRITICAL", "CRITICAL_FLOOR", "limits", "free_lines", "FREE",
           "graded_legs", "RECOMPUTE_LIMIT_FACTOR", "LIMIT_ITEM", "CHILD_WALL_S", "DEV_HOOKS", "development_regime",
           "recompute_factor", "wall_guard", "local_child_mem_bytes", "hard_address_space", "HardLimitTooLow"]

HERE = os.path.dirname(os.path.abspath(__file__))
CHILD = os.path.join(HERE, "handin_child.py")
GATE_CONFIG_REL = os.path.join("twin", "gate06.json")
PASS_AT = 0.6
GROUP_OK_AT = 0.6
# every critical item needs this share of its own credit for a pass (an item merely above zero does not pass)
CRITICAL_FLOOR = 0.6
# a re-computation's children get this many times the session's CPU-second and address-space limits (the works'
# verifier applies its own factor to what the gate asks for; the gate widens the child's own compile limit by it)
RECOMPUTE_LIMIT_FACTOR = 10
# the sum of the wall guards of the ctx.child calls of one run_gate (one call): the works check that the gate's wall
# limit covers two runs of it and their own margin; the hidden configuration's guard may not pass it
CHILD_WALL_S = 1740.0
GROUP_WEIGHTS = {"a": 0.35, "b": 0.25, "c": 0.20, "d": 0.20}
SWEEP_RADIUS = 0.025
SWEEP_MARGIN = 0.008
SWEEPS_PER_CLASS = 3
# the free lines: a lattice of lines along y with this spacing in x and z (any solid of 5 cm across lies on one),
# a drawn offset per attempt, kept this far from every part of the station and every published volume
FREE = {"spacing_m": 0.035, "margin_m": 0.03,
        "regions": {"bay": {"x": ("reach", "bay"), "y": (-0.95, 0.95), "z": (0.05, 2.30)},
                    "over_belt": {"x": ("belt", "belt"), "y": (-0.95, 0.95), "z": (0.02, 0.70)},
                    "corridor": {"x": ("belt", "belt"), "y": ("run", "run"), "z": (0.02, 0.25)}}}
# the running boxes of the belt-motion item stop this far before the belt's downstream end (no box leaves the belt
# over the published volume under its end)
RUN_END_MARGIN_M = 0.25
PRESENCE_RADIUS = 0.004
PRESENCE_PER_PART = 2
PRESENCE_CLEAR = 0.0003
ROUND = 9
# the robot's reach: the region a robot in its bay can reach (published in the contract)
REACH = {"x": (-0.45, 1.0), "y": (-0.95, 0.95), "z": (0.03, 2.35)}
IDENTITY = {"plane_m": 0.025, "edge_m": 0.040, "travel_deg": 10.0}
# the critical geometry items (what a tool that trusts the twin meets first: the belt, its guides, the lines); with
# them each camera, the belt motion and the structure: each needs CRITICAL_FLOOR of its own credit for a pass
CRITICAL = ("belt_plane", "belt_near_edge", "belt_far_edge", "far_rail", "near_guides", "lip",
            "set_down_zone", "indexing_zone", "scan_line")
# quantities the survey's pictures cannot show as the station's structure meets them (their drawn surface and their
# collision surface differ by more than a quarter of the item's limit): not graded; where they stand in the robot's
# reach their boxes are published keep-outs
NOT_GRADED = {"frame_bottom": "the frame's underside (the pictures do not show it as a tool meets it; it lies inside "
                              "the published structure volume)",
              "belt_drive": "the conveyor's drive at the discharge end (inside the published structure volume)",
              "belt_ends": "the ends of the belt's top run (the drawn belt leaves its flat before the end)",
              "leg_caps": "the leg frames' cap plates (inside the published structure volume)",
              "frame_face": "the frame's near face (below the lip it can only be reached through the published "
                            "structure volume; its presence is judged)",
              "head_mount": "the head camera's housing and drop rod as places (the site description publishes them "
                            "exactly; their presence is judged)",
              "window_ends": "the ends of the near side's access window (the requirement specification states the "
                             "work window)",
              "belt_travel": "the belt's travel direction as an item of its own (the belt travels along the "
                             "conveyor: along the station frame's +y on the installation drawing, turned from it "
                             "by the conveyor's heading as installed; the identity rule and the belt motion depend "
                             "on it)",
              "floor": "the floor's height (the station frame's origin is on the floor)",
              "tops": "the tops of the far rail, the near guides and the lip (the data sheet gives them above the "
                      "belt's top, which is graded)",
              "infeed_rod": "the infeed camera's drop rod as a place (the pictures do not show its faces as a tool "
                            "meets them; its presence is judged)"}
# the station's parts whose collision boxes differ from what the pictures show (the drawn-against-met audit): no
# structure sweep comes near them and no presence segment is drawn in them (their published keep-out boxes are
# checked instead); the frame's shell differs only in its lowest SHELL_SKIRT_M
DRAWN_DIFFERS = ("belt_drive_unit", "belt_drive_motor_cover", "belt_drive_motor", "belt_drive_motor_terminal",
                 "belt_leg_1_cap", "belt_leg_2_cap")
SHELL = "belt_shell"
SHELL_SKIRT_M = 0.06
SHELL_SKIRT_DRAWN_M = 0.042
AVOID_M = 0.05

# (full, zero) bands of each geometry item: metres, the travel in degrees
BANDS = {
    "belt_plane": (0.001, 0.004), "belt_near_edge": (0.0015, 0.008), "belt_far_edge": (0.0015, 0.008),
    "far_rail_face": (0.0015, 0.008),
    "near_guide_face": (0.0015, 0.008),
    "lip_face": (0.0015, 0.008),
    "legs": (0.0015, 0.0029),
    "infeed_mount": (0.0015, 0.0034),
    "set_down_zone": (0.0015, 0.0055), "indexing_zone": (0.0015, 0.0055), "scan_line": (0.0015, 0.0055),
    "camera_px": (0.6, 2.5), "box_m": (0.010, 0.040),
}
WEIGHTS = {"belt_plane": 2.0, "belt_near_edge": 1.0, "belt_far_edge": 1.0,
           "far_rail": 1.0, "near_guides": 1.0, "lip": 1.0, "legs": 0.5,
           "infeed_mount": 0.5, "set_down_zone": 1.0, "indexing_zone": 1.0, "scan_line": 1.0}
ITEM_GROUPS = {"geometry.belt": ["belt_plane", "belt_near_edge", "belt_far_edge"],
               "geometry.guides": ["far_rail", "near_guides", "lip"],
               "geometry.frame": ["legs"],
               "geometry.mounts": ["infeed_mount"],
               "geometry.lines": ["set_down_zone", "indexing_zone", "scan_line"]}
LIMIT_ITEM = "limits"
PUBLIC_ITEMS = ["contract", LIMIT_ITEM, "identity"] + list(ITEM_GROUPS) + ["cameras.infeed", "cameras.head", "belt_motion",
                                                                 "structure", "total"]
def _contract_limits():
    with open(os.path.join(HERE, "contract.json")) as fh:
        return json.load(fh)["limits"]


# the smallest address space and CPU seconds a call of the gate gives its child (the session's own: the contract's
# published limits; a re-computation asks for the same and the works' verifier widens them)
CHILD_LIMITS = {"mem_bytes": int(_contract_limits()["child_address_space_bytes"]),
                "cpu_s": int(round(float(_contract_limits()["child_cpu_s"])))}
GATE = {"stage": 6, "key": "environment", "items": PUBLIC_ITEMS, "required": ["station.xml", "site.json"],
        "timeout_s": 3600, "disclosed": ["contract", LIMIT_ITEM], "child_wall_s": CHILD_WALL_S,
        "child_entries": [[None, "-I", "-B", CHILD, "{in}", "{out}"]],
        "child_imports": ["numpy", "mujoco"], "child_data": ["contract.json", "standard.py"],
        "child_limits": dict(CHILD_LIMITS)}
# the test hooks of the hidden configuration: honoured only in the development regime, refused in the real one
DEV_HOOKS = ("limits_override",)
# what each graded geometry item reads, in the words of the contract and of the failed groups' texts
ITEM_WORDS = {"belt_plane": "the belt's top", "belt_near_edge": "the belt's near edge",
              "belt_far_edge": "the belt's far edge", "far_rail": "the far rail's inner face",
              "near_guides": "the near guides' inner faces", "lip": "the lip's inner face",
              "legs": "the y face of the leg frame in the robot's reach",
              "infeed_mount": "the infeed camera's housing",
              "set_down_zone": "the set-down zone's ends", "indexing_zone": "the indexing zone's ends",
              "scan_line": "the scan line"}
# the station's parts a twin must hold where they stand in the robot's reach (the presence rule), in the contract's
# words: (a part name's prefix, its words)
PART_WORDS = (("belt_rail_far", "the far rail"), ("belt_rail_near_", "the near guides"),
              ("belt_lip_near_", "the lip"), ("belt_shell", "the conveyor's frame above its lowest skirt"),
              ("belt_leg_", "the leg frame in the robot's reach"), ("infeed_camera_body", "the infeed camera's housing"),
              ("infeed_camera_bracket", "the infeed camera's plate"), ("infeed_camera_rod", "the infeed camera's rod"),
              ("head_camera_body", "the head camera's housing"), ("head_camera_rod", "the head camera's rod"))


def part_word(name):
    """The contract's words for a station part (None for a part the contract does not name)."""
    for prefix, words in PART_WORDS:
        if name.startswith(prefix):
            return words
    return None


def _group_text(members):
    w = [ITEM_WORDS[k] for k in members]
    return w[0] if len(w) == 1 else ", ".join(w[:-1]) + " or " + w[-1]


GROUP_TEXT = {
    "contract": "the hand-in does not meet the twin contract",
    "limits": "the hand-in could not be processed within a published limit of the contract",
    "identity": "the twin's belt is not where the station's belt is",
    "cameras.infeed": "the infeed camera's installed model",
    "cameras.head": "the head camera's installed model",
    "belt_motion": "parcels carried by the twin's belt",
    "structure": "where a tool meets the station's structure, or a part in the robot's reach is missing",
    "total": "the twin's quality",
}
GROUP_TEXT.update({g: _group_text(m) for g, m in ITEM_GROUPS.items()})
CONTRACT_CODES = ("files", "xml", "element", "numbers", "compile", "caps", "names", "site_json", LIMIT_CODE)
_CONTRACT_CACHE = []


def contract():
    """The twin contract (``contract.json`` beside this file): what the agent reads and what the gate enforces."""
    if not _CONTRACT_CACHE:
        with open(os.path.join(HERE, "contract.json")) as fh:
            _CONTRACT_CACHE.append(json.load(fh))
    return _CONTRACT_CACHE[0]


def limits():
    """The parser child's published limits (contract.json ``limits``)."""
    return dict(contract()["limits"])


def _band(err, key):
    full, zero = BANDS[key]
    if err is None or not math.isfinite(err):
        return 0.0
    e = round(abs(float(err)), ROUND)
    if e <= full:
        return 1.0
    if e >= zero:
        return 0.0
    return (zero - e) / (zero - full)


# ------------------------------------------------------------------------------------------------ the truth's side
_TRUTH_CACHE = {}


def truth_description(tr):
    """The description of the truth's reference twin, made in memory by the parser's own functions in this process
    (the works' own text, never the agent's; nothing of it is written to a file)."""
    from . import handin_child as HC
    key = json.dumps([tr.data, tr.installation, tr.conveyor, tr.mount_moves], sort_keys=True)
    if key not in _TRUTH_CACHE:
        text, site = true_twin_texts(tr)
        C = HC._contract()
        desc = HC.describe(None, C, xml_text=text)
        desc["site"] = HC.read_site(None, C, text=json.dumps(site))
        desc.update(format=HC.FORMAT, ok=True)
        _TRUTH_CACHE[key] = json.loads(json.dumps(desc))
    return _TRUTH_CACHE[key]


def _in_reach(c, h, margin=0.0):
    lo = [max(float(c[i]) - float(h[i]), REACH[a][0] + margin) for i, a in enumerate("xyz")]
    hi = [min(float(c[i]) + float(h[i]), REACH[a][1] - margin) for i, a in enumerate("xyz")]
    return (lo, hi) if all(l_ < h_ for l_, h_ in zip(lo, hi)) else None


def _lohi(c, h):
    c, h = np.asarray(c, float), np.asarray(h, float)
    return c - h, c + h


def _outside_volumes(c, h, vols):
    """The largest part of the box (c, h) that lies outside every volume (c, h of the part itself when none meets
    it; None when nothing of it is outside)."""
    lo, hi = _lohi(c, h)
    for vc, vh in vols:
        vlo, vhi = _lohi(vc, vh)
        if not (np.all(lo < vhi) and np.all(hi > vlo)):
            continue
        best = None
        for k in range(3):
            for side in (0, 1):
                a, b = lo.copy(), hi.copy()
                if side == 0:
                    b[k] = min(b[k], vlo[k])
                else:
                    a[k] = max(a[k], vhi[k])
                if np.all(b - a > 1e-6):
                    vol = float(np.prod(b - a))
                    if best is None or vol > best[0]:
                        best = (vol, a, b)
        if best is None:
            return None
        lo, hi = best[1], best[2]
    return ((lo + hi) / 2).tolist(), ((hi - lo) / 2).tolist()


def _unseen_regions(tr):
    """[(truth part name, centre, half)]: the station's structure that the pictures do not show as it is met (the
    drawn-against-met audit): the drive's boxes, the leg caps that differ, the frame shell's lowest skirt."""
    out = []
    for n, c, h in tr.boxes:
        if n in DRAWN_DIFFERS:
            out.append((n, list(c), list(h)))
        elif n == SHELL:
            c2, h2 = list(c), list(h)
            bottom = float(c[2]) - float(h[2])
            c2[2], h2[2] = bottom + SHELL_SKIRT_DRAWN_M / 2, SHELL_SKIRT_DRAWN_M / 2 - 0.002
            out.append((n, c2, h2))
    return out


def reach_parts(tr):
    """[(name, centre, half, truth part names)]: every part of the station's structure that stands in the robot's
    reach (the part outside the published structure volumes), and, for every published structure volume, the
    unseen structure it holds in reach (its truth part names: the parts that hold it). A twin must meet each."""
    vols = [(c, h) for _n, c, h in tr.structure_volumes]
    out = []
    for n, c, h in tr.boxes:
        if n in DRAWN_DIFFERS:
            continue
        if n == SHELL:
            c, h = list(c), list(h)
            c[2], h[2] = c[2] + SHELL_SKIRT_M / 2, h[2] - SHELL_SKIRT_M / 2
        part = _outside_volumes(c, h, vols)
        if part is None or _in_reach(part[0], part[1]) is None:
            continue
        out.append((n, list(part[0]), list(part[1]), (n,)))
    for vn, vc, vh in tr.structure_volumes:
        vlo, vhi = _lohi(vc, vh)
        for pn, pc, ph in _unseen_regions(tr):
            plo, phi = _lohi(pc, ph)
            lo, hi = np.maximum(plo, vlo), np.minimum(phi, vhi)
            if not np.all(hi - lo > 0.004):
                continue
            c, h = ((lo + hi) / 2).tolist(), ((hi - lo) / 2).tolist()
            if _in_reach(c, h) is None:
                continue
            out.append(("volume:%s:%s" % (vn, pn), c, h, (pn,)))
    for n, c, h in tr.keep_outs:
        if _in_reach(c, h) is None:
            continue
        inside = tuple(bn for bn, bc, bh in tr.boxes
                       if all(abs(float(c[i]) - float(bc[i])) <= float(bh[i]) + 1e-9 for i in range(3)))
        if not inside:
            # a zone kept clear, not a part of the station's structure: nothing to find in a twin
            continue
        out.append(("keep_out:" + n, list(c), list(h), inside))
    return out


def _segment_meets_box(a, b, lo, hi):
    """Does the segment a -> b meet the box [lo, hi] (slab test)?"""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    t0, t1 = 0.0, 1.0
    for k in range(3):
        if abs(d[k]) < 1e-15:
            if a[k] < lo[k] or a[k] > hi[k]:
                return False
            continue
        u, v = (lo[k] - a[k]) / d[k], (hi[k] - a[k]) / d[k]
        if u > v:
            u, v = v, u
        t0, t1 = max(t0, u), min(t1, v)
        if t0 > t1:
            return False
    return True


def free_lines(tr, rng):
    """The free lines of one attempt: [[a, b]] along y on a lattice (spacing FREE["spacing_m"] in x and z, offset
    drawn from ``rng``) through the robot's bay, the space over the belt and the parcels' corridor, each piece at
    least FREE["margin_m"] from every part of the station and every published volume."""
    st = tr.data["station"]
    cx, h, hx = float(st["belt_center_x"]), tr.belt_top, float(st["belt_width"]) / 2
    L = float(st["visible_half_len"])
    bay_x = float(tr.data["bay"]["x"][1])
    sp, mg = float(FREE["spacing_m"]), float(FREE["margin_m"])
    # every part as the axis-aligned box that holds it as installed (a conveyor part is turned with the conveyor)
    obstacles = [_lohi(*tr.aabb(n)) for n, _c, _hh in tr.boxes] + \
        [_lohi(c, hh) for _n, c, hh in tr.structure_volumes]
    obstacles = [(lo - mg, hi + mg) for lo, hi in obstacles]
    xs = {"reach": REACH["x"][0], "bay": bay_x - 0.005, "belt": None}
    out = []
    for rname, R in sorted(FREE["regions"].items()):
        if R["x"][0] == "belt":
            # over the belt as installed: inside both of its edges along the whole run
            ys = (-L, L)
            x0 = max(tr.belt_edge_x(-1.0, y) for y in ys) + 0.01
            x1 = min(tr.belt_edge_x(1.0, y) for y in ys) - 0.01
        else:
            x0, x1 = xs[R["x"][0]], xs[R["x"][1]]
        if R["y"][0] == "run":
            y0, y1 = -L + 0.02, L - 0.02
        else:
            y0, y1 = float(R["y"][0]), float(R["y"][1])
        if rname == "bay":
            z0, z1 = float(R["z"][0]), float(R["z"][1])
        else:
            z0, z1 = h + float(R["z"][0]), h + float(R["z"][1])
        ox, oz = float(rng.uniform(0.0, sp)), float(rng.uniform(0.0, sp))
        x = x0 + ox
        while x <= x1:
            z = z0 + oz
            while z <= z1:
                cuts = []
                for lo, hi in obstacles:
                    if lo[0] <= x <= hi[0] and lo[2] <= z <= hi[2]:
                        cuts.append((max(y0, lo[1]), min(y1, hi[1])))
                ya = y0
                for c0, c1 in sorted(cuts):
                    if c1 < ya:
                        continue
                    if c0 - ya > 0.02:
                        out.append([[x, ya, z], [x, c0, z]])
                    ya = max(ya, c1)
                if y1 - ya > 0.02:
                    out.append([[x, ya, z], [x, y1, z]])
                z += sp
            x += sp
    return out


# ------------------------------------------------------------------------------------------------ probes
def _streams(seed):
    """The attempt's six random streams (rays, cameras, boxes, sweeps, presence, free lines) from its seed."""
    ss = np.random.SeedSequence(int.from_bytes(bytes(seed)[:32], "big"))
    return [np.random.default_rng(s) for s in ss.spawn(6)]


def attempt_free_lines(tr, seed):
    """The free lines an attempt with this seed draws (the same as its probes')."""
    return free_lines(tr, _streams(seed)[5])


def graded_legs(tr):
    """The leg frames whose y face is graded: those whose near post stands in the robot's reach along y."""
    out = []
    for n, c, _h in tr.boxes:
        if n.startswith("belt_leg_") and n.endswith("_near") and REACH["y"][0] <= float(c[1]) <= REACH["y"][1]:
            out.append(int(n.split("_")[2]))
    return sorted(out)


def make_probes(tr, truth_desc, seed):
    """Every probe of one attempt, drawn from ``seed`` (bytes) and the truth only. Rays meet the part their item
    names first (checked on the truth, drawn again otherwise); hit sweeps meet only their part; presence segments
    lie inside their part and clear of every other part."""
    rg = _streams(seed)
    st = tr.data["station"]
    cx, h, hx = float(st["belt_center_x"]), tr.belt_top, float(st["belt_width"]) / 2
    L, W = float(st["visible_half_len"]), float(st["work_window_half"])
    RY = REACH["y"][1]
    names = [g.get("name", "") for g in truth_desc["geoms"]]
    pm = S.ProbeModel(truth_desc)
    B = {n: (np.asarray(c, float), np.asarray(hh, float)) for n, c, hh in tr.boxes}
    VOL = [(lo - 0.002, hi + 0.002) for lo, hi in (_lohi(c, hh) for _n, c, hh in tr.structure_volumes)]

    def lo(n, k):
        return float(B[n][0][k] - B[n][1][k])

    def hi(n, k):
        return float(B[n][0][k] + B[n][1][k])

    def mid(n, k, share, r):
        return float(B[n][0][k] + r.uniform(-share, share) * B[n][1][k])

    r = rg[0]
    U = r.uniform
    P = {}
    P["belt"] = {"xs": [float(v) for v in U(cx - hx + 0.02, cx + hx - 0.02, 6)],
                 "ys_plane": [float(U(-W, W)) for _ in range(4)] + [float(U(-L + 0.15, -L + 0.30)),
                                                                     float(U(L - 0.50, L - 0.30))],
                 "ys_edge": [float(U(-L + 0.15, -W)), float(U(-W, W)), float(U(-W, W)), float(U(W, L - 0.3))]}
    rays = []

    def add(item, gen, targets, k, group=S.GROUP_STRUCTURE, tag=None):
        for _ in range(400):
            o, d = gen()
            dist, gi = pm.first(o, d, group)
            if gi >= 0 and names[gi] in targets:
                hit = np.asarray(o, float) + np.asarray(d, float) / np.linalg.norm(d) * dist
                if any(_segment_meets_box(o, hit, vlo, vhi) for vlo, vhi in VOL):
                    # a graded probe never passes through a published volume
                    continue
                rays.append({"item": item, "o": [float(v) for v in o], "d": [float(v) for v in d], "group": int(group),
                             "k": int(k), "tag": tag})
                return
        raise WorksFault("no probe of %s meets its part on the station" % item)

    far, nup, ndn = "belt_rail_far", "belt_rail_near_up", "belt_rail_near_down"
    lips = tuple(n for n in ("belt_lip_near_up", "belt_lip_near_down") if n in B)
    lip_top = max(hi(n, 2) for n in lips)
    guide_top = min(hi(nup, 2), hi(ndn, 2))
    for _ in range(3):
        add("far_rail_face", lambda: ([cx, U(-RY, RY), U(h + 0.01, hi(far, 2) - 0.01)], [1, 0, 0]), {far}, 0)

    def guide_y():
        return float(U(W + 0.05, RY)) * (1.0 if r.random() < 0.5 else -1.0)

    for _ in range(4):
        add("near_guide_face", lambda: ([cx, guide_y(), U(h + 0.01, guide_top - 0.01)], [-1, 0, 0]), {nup, ndn}, 0)
    for _ in range(3):
        add("lip_face", lambda: ([cx, U(-W + 0.02, W - 0.02), U(h + 0.003, lip_top - 0.010)], [-1, 0, 0]), set(lips), 0)
    # the leg frame in reach: its near post's y face only (the mounting plate's front edge gives its x)
    for i in graded_legs(tr):
        pn = "belt_leg_%d_near" % i
        ly = float(B[pn][0][1])
        for _ in range(2):
            add("legs", lambda: ([mid(pn, 0, 0.5, r), ly - 0.3, U(0.25, 0.6)], [0, 1, 0]), {pn}, 1, tag=i)
    # the infeed camera's housing where it is fitted: its upstream-side face across the belt (x), its upstream face
    # (y) and its bottom (z); the item takes the largest error of the three
    body = "infeed_camera_body"
    add("infeed_mount", lambda: ([lo(body, 0) - 0.38, mid(body, 1, 0.5, r), mid(body, 2, 0.6, r)], [1, 0, 0]), {body}, 0)
    add("infeed_mount", lambda: ([mid(body, 0, 0.6, r), lo(body, 1) - 0.5, mid(body, 2, 0.6, r)], [0, 1, 0]), {body}, 1)
    add("infeed_mount", lambda: ([mid(body, 0, 0.6, r), mid(body, 1, 0.5, r), lo(body, 2) - 0.5], [0, 0, 1]), {body}, 2)
    P["rays"] = rays
    # camera points
    r = rg[1]
    cams = {}
    iy = float(tr.cameras["infeed"]["drawing"]["T_S_cam"][1][3])
    for name, (ylo, yhi) in (("infeed", (iy - 0.5, iy + 0.5)), ("head", (-W - 0.03, W + 0.03))):
        cam = tr.cameras[name]["installed"]
        pts = []
        while len(pts) < 120:
            p = np.array([r.uniform(cx - hx, cx + hx), r.uniform(ylo, yhi), h + (0.0 if r.random() < 0.4 else
                                                                                 r.uniform(0.0, 0.2))])
            uv = S.project(cam, p[None, :])[0]
            if np.isfinite(uv).all() and 5 <= uv[0] <= cam["width"] - 6 and 5 <= uv[1] <= cam["height"] - 6:
                pts.append(p.tolist())
        cams[name] = pts
    P["cameras"] = cams
    # boxes on the belt
    r = rg[2]
    cases = []
    zlo, _zhi = tr.lines["indexing_zone_y"]
    sd0, sd1 = tr.lines["set_down_y"]
    for k in range(10):
        mode = "indexing" if k >= 6 else "running"
        half = [r.uniform(0.08, 0.15), r.uniform(0.07, 0.13), r.uniform(0.035, 0.08)]
        yaw = r.uniform(-math.pi, math.pi)
        foot = math.hypot(half[0], half[1])
        y0 = r.uniform(sd0, sd1) if k % 2 == 0 else r.uniform(sd1 + 0.1, zlo - 0.15)
        x0 = tr.belt_x(y0) + r.uniform(-1.0, 1.0) * max(0.0, hx - foot - 0.01)
        v = r.uniform(*tr.belt["speed_range_m_s"])
        push = [0.0, 0.0]
        if k in (1, 3, 5):
            # pushed across toward a side: it meets the near lip or the far rail in the work window
            side = float(r.choice([-1.0, 1.0]))
            dx_edge = hx - foot - r.uniform(0.02, 0.05)
            y0 = r.uniform(-W + 0.07, zlo + 0.3)
            x0 = tr.belt_x(y0) + side * dx_edge
            push = [side * r.uniform(0.8, 1.2), 0.0]
        if mode == "running":
            y_end = r.uniform(-W + 0.12, L - RUN_END_MARGIN_M)
            T = max(0.5, min(10.0, (y_end - y0) / v))
        else:
            y0 = r.uniform(sd0, zlo - 0.35)
            T = min(10.0, (zlo - y0) / v + r.uniform(0.5, 2.0))
        cases.append({"half": half, "xy": [x0, y0], "yaw": yaw, "v": v, "T": T, "mode": mode, "push": push})
    P["boxes"] = cases
    # sweeps near the structure in reach, labelled on the truth
    r = rg[3]
    sw = S.SweepModel(truth_desc, SWEEP_RADIUS)
    parts = [p for p in reach_parts(tr) if not p[0].startswith(("keep_out:", "volume:"))]
    index = {n: i for i, n in enumerate(names)}
    avoid = [(B[n][0], B[n][1] + AVOID_M) for n in DRAWN_DIFFERS if n in B]
    avoid += [(np.asarray(c, float), np.asarray(hh, float) + SWEEP_MARGIN) for _n, c, hh in tr.structure_volumes]
    sc_, sh_ = B[SHELL]
    bottom = sc_[2] - sh_[2]
    avoid.append((np.array([sc_[0], sc_[1], bottom + (SHELL_SKIRT_M - 0.03) / 2]),
                  np.array([sh_[0] + 0.01, sh_[1] + 0.01, (SHELL_SKIRT_M + 0.03) / 2])))

    def near_avoid(lo_, hi_):
        return any(np.all(lo_ < ac + ah) and np.all(hi_ > ac - ah) for ac, ah in avoid)

    sweeps = []
    for tname, c, hs, _inside in parts:
        c, hs = np.asarray(c, float), np.asarray(hs, float)
        gi = index[tname]
        want = {True: SWEEPS_PER_CLASS, False: SWEEPS_PER_CLASS}
        tries = 0
        while (want[True] > 0 or want[False] > 0) and tries < 800:
            tries += 1
            ax = int(r.integers(0, 3))
            sg = float(r.choice([-1.0, 1.0]))
            p = c + hs * r.uniform(-1.0, 1.0, 3)
            p[ax] = c[ax] + sg * (hs[ax] + r.uniform(-0.015, 0.08))
            d = r.normal(0.0, 1.0, 3)
            d[ax] *= 0.35
            d /= np.linalg.norm(d)
            Ls = r.uniform(0.12, 0.35)
            a, b = p - d * Ls / 2, p + d * Ls / 2
            lo_, hi_ = np.minimum(a, b) - SWEEP_RADIUS, np.maximum(a, b) + SWEEP_RADIUS
            if any(lo_[i] < REACH[x][0] or hi_[i] > REACH[x][1] for i, x in enumerate("xyz")):
                continue
            if near_avoid(lo_, hi_):
                continue
            dist = sw.distances(a, b)
            md = min(dist.values()) if dist else 0.08
            if abs(md) < SWEEP_MARGIN:
                continue
            hit = bool(md < 0)
            if hit and (dist.get(gi, 1.0) >= 0 or any(v < SWEEP_MARGIN for j, v in dist.items() if j != gi)):
                continue
            if want[hit] <= 0:
                continue
            want[hit] -= 1
            sweeps.append({"a": a.tolist(), "b": b.tolist(), "target": tname, "hit": hit})
    P["sweeps"] = sweeps
    # free space the robot and the parcels work in: a lattice of lines a twin's structure must not meet
    P["free"] = free_lines(tr, rg[5])
    # presence: short segments inside every part in reach (and every published keep-out box in reach)
    r = rg[4]
    models = {}
    pres = []
    for pname, c, hs, inside in reach_parts(tr):
        box = _in_reach(c, hs)
        blo, bhi = np.asarray(box[0]), np.asarray(box[1])
        bc, bh = (blo + bhi) / 2, (bhi - blo) / 2
        rad = float(min(PRESENCE_RADIUS, float(bh.min()) - 0.0005))
        if rad < 0.001:
            continue
        key = repr(rad)
        if key not in models:
            models[key] = S.SweepModel(truth_desc, rad)
        m = models[key]
        inner = {index[n] for n in inside}
        ax = int(np.argmax(bh))
        got, tries = 0, 0
        while got < PRESENCE_PER_PART and tries < 400:
            tries += 1
            room = bh - rad - 0.0005
            p = bc + room * r.uniform(-0.8, 0.8, 3)
            top = min(0.075, float(room[ax]) - abs(float(p[ax] - bc[ax])))
            if top < 0.003:
                continue
            half_len = float(r.uniform(0.002, top))
            e = np.zeros(3)
            e[ax] = half_len
            a, b = p - e, p + e
            dist = m.distances(a, b)
            if not any(dist.get(i, 1.0) < 0 for i in inner):
                continue
            if any(v < PRESENCE_CLEAR for j, v in dist.items() if j not in inner):
                continue
            pres.append({"a": a.tolist(), "b": b.tolist(), "r": rad, "part": pname})
            got += 1
        if got < PRESENCE_PER_PART:
            raise WorksFault("no presence segment for %s" % pname)
    P["presence"] = pres
    return P


def child_probes(P) -> dict:
    """What the parser child is given: where to look, never what the station reads there."""
    return {"format": "mstwin-probes/1", "belt": P["belt"],
            "rays": [[x["o"], x["d"], x["group"]] for x in P["rays"]], "boxes": P["boxes"],
            "sweep_radius": SWEEP_RADIUS, "sweeps": [[s["a"], s["b"]] for s in P["sweeps"]],
            "presence": [[s["a"], s["b"], s["r"]] for s in P["presence"]], "free": P["free"]}


# ------------------------------------------------------------------------------------------------ checking the child
def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and abs(v) <= 1e4


def _vec(v, n):
    return isinstance(v, list) and len(v) == n and all(_num(x) for x in v)


def _opt_num(v):
    return v is None or _num(v)


_CAPS_CACHE = []


def _CAPS():
    if not _CAPS_CACHE:
        with open(os.path.join(HERE, "contract.json")) as fh:
            _CAPS_CACHE.append(json.load(fh)["caps"])
    return _CAPS_CACHE[0]


def check_numbers(desc):
    """Every field of the description the gate reads, checked for type, shape and size (this process trusts
    nothing the child wrote)."""
    try:
        caps = _CAPS()
        geoms = desc.get("geoms")
        if not isinstance(geoms, list) or len(geoms) > caps["collision_geoms"] + 2:
            return False
        for g in geoms:
            if not isinstance(g, dict) or g.get("role") not in ("belt", "floor", "structure") or g.get("type") not in (
                    "plane", "box", "sphere", "capsule", "cylinder", "ellipsoid", "mesh"):
                return False
            if not (_vec(g.get("size"), 3) and _vec(g.get("pos"), 3) and _vec(g.get("mat"), 9)):
                return False
        roles = [g["role"] for g in geoms]
        if roles.count("belt") != 1 or roles.count("floor") != 1:
            return False
        if [g for g in geoms if g["role"] == "belt"][0]["type"] != "box":
            return False
        b = desc.get("belt")
        if not isinstance(b, dict) or not _vec(b.get("axis"), 3) or abs(float(np.linalg.norm(b["axis"])) - 1) > 1e-6:
            return False
        sites = desc.get("sites")
        if not isinstance(sites, dict):
            return False
        for n in ("setdown_zone", "indexing_zone", "scan_line"):
            e = sites.get(n)
            if not (isinstance(e, dict) and _vec(e.get("pos"), 3) and _vec(e.get("mat"), 9) and
                    _vec(e.get("size"), 3)):
                return False
        cams = desc.get("cameras")
        site = desc.get("site")
        if not isinstance(cams, dict) or not isinstance(site, dict) or not isinstance(site.get("cameras"), dict):
            return False
        for n in ("infeed", "head"):
            c = cams.get(n)
            if not (isinstance(c, dict) and _vec(c.get("pos"), 3) and _vec(c.get("mat"), 9) and
                    _num(c.get("fovy_deg")) and 0 < c["fovy_deg"] < 180):
                return False
            rr = c.get("resolution")
            if not (isinstance(rr, list) and len(rr) == 2 and all(isinstance(x, int) and not isinstance(x, bool)
                                                                   for x in rr)):
                return False
            sc = site["cameras"].get(n)
            if not isinstance(sc, dict):
                return False
            rg = contract()["site_json"]["ranges"]
            for k in ("fx", "fy", "cx", "cy"):
                if not (_num(sc.get(k)) and rg[k][0] <= sc[k] <= rg[k][1]):
                    return False
            if not all(isinstance(sc.get(k), int) and not isinstance(sc.get(k), bool) and
                       rg[k][0] <= sc[k] <= rg[k][1] for k in ("width", "height")):
                return False
            T = sc.get("T_S_cam")
            lo, hi = rg["T_S_cam"]
            if not (isinstance(T, list) and len(T) == 4 and all(_vec(row, 4) for row in T) and
                    all(lo <= x <= hi for row in T for x in row)):
                return False
        return True
    except (TypeError, KeyError, AttributeError, ValueError):
        return False


def check_readings(rd, P):
    """The child's readings, checked against the probes they answer (count, shape, finite numbers or None)."""
    try:
        if not isinstance(rd, dict):
            return False
        b = rd["belt"]
        nb = P["belt"]
        if not (isinstance(b, dict) and isinstance(b.get("top_z"), list) and len(b["top_z"]) == len(nb["xs"])):
            return False
        for k, n in (("near_x", len(nb["ys_edge"])), ("far_x", len(nb["ys_edge"]))):
            if not (isinstance(b.get(k), list) and len(b[k]) == n and all(_opt_num(v) for v in b[k])):
                return False
        if not all(_opt_num(v) for v in b["top_z"]) or not _opt_num(b.get("end_down_y")) or \
                not _opt_num(b.get("end_up_y")) or not _vec(b.get("axis"), 3):
            return False
        rays = rd["rays"]
        if not (isinstance(rays, list) and len(rays) == len(P["rays"]) and all(v is None or _vec(v, 3) for v in rays)):
            return False
        ln = rd["lines"]
        if not (_vec(ln.get("set_down_zone"), 2) and _vec(ln.get("indexing_zone"), 2) and
                _vec(ln.get("scan_line"), 1)):
            return False
        bx = rd["boxes"]
        if not (isinstance(bx, list) and len(bx) == len(P["boxes"])):
            return False
        for x in bx:
            if not (isinstance(x, dict) and isinstance(x.get("left"), bool) and isinstance(x.get("pos"), list) and
                    len(x["pos"]) == 3 and all(_opt_num(v) for v in x["pos"])):
                return False
        for k in ("sweeps", "presence", "free"):
            v = rd[k]
            if not (isinstance(v, list) and len(v) == len(P[k]) and all(isinstance(t, bool) for t in v)):
                return False
        return True
    except (TypeError, KeyError, AttributeError, ValueError):
        return False


def _reject_constant(name):
    raise ValueError("non-finite number %s" % name)


def load_desc(raw, max_bytes=64 << 20):
    """The child's result file, parsed strictly (no NaN or infinity, a size cap); None when it is not JSON."""
    if raw is None or len(raw) > max_bytes:
        return None
    try:
        return json.loads(bytes(raw).decode("utf-8"), parse_constant=_reject_constant)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None


# ------------------------------------------------------------------------------------------------ scoring
def _angle_deg(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    c = float(a @ b / max(1e-12, np.linalg.norm(a) * np.linalg.norm(b)))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _err(a, b):
    if a is None or b is None:
        return float("inf")
    return abs(float(a) - float(b))


def _cam_score(tr, P, name, site_cam, mjcf_cam):
    true = tr.cameras[name]["installed"]
    W, H = tr.cameras[name]["size"]
    info = {}
    if int(site_cam["width"]) != W or int(site_cam["height"]) != H:
        return 0.0, {"reason": "resolution"}
    if mjcf_cam is None or list(mjcf_cam["resolution"]) != [W, H]:
        return 0.0, {"reason": "mjcf_resolution"}
    pts = np.asarray(P["cameras"][name], float)
    uv_t = S.project(true, pts)
    uv_s = S.project(site_cam, pts)
    uv_m = S.project(S.mjcf_camera_model(mjcf_cam, (W, H)), pts)
    err = np.linalg.norm(uv_s - uv_t, axis=1)
    err[~np.isfinite(err)] = 1e3
    cons = np.linalg.norm(uv_s - uv_m, axis=1)
    cons[~np.isfinite(cons)] = 1e3
    info["median_px"] = float(np.median(err))
    info["mjcf_vs_site_px"] = float(np.median(cons))
    if info["mjcf_vs_site_px"] > 1.5:
        info["reason"] = "mjcf_mismatch"
        return 0.0, info
    return _band(info["median_px"], "camera_px"), info


def score(tr, P, mt, mx, twin_desc):
    """(q, passed, groups, detail): the twin's readings ``mt`` against the truth's ``mx``."""
    det = {}
    items = {}
    bt, bx = mt["belt"], mx["belt"]
    e_plane = max(_err(a, b) for a, b in zip(bt["top_z"], bx["top_z"]))
    e_near = max(_err(a, b) for a, b in zip(bt["near_x"], bx["near_x"]))
    e_far = max(_err(a, b) for a, b in zip(bt["far_x"], bx["far_x"]))
    e_trav = _angle_deg(bt["axis"], bx["axis"])
    det.update(belt_plane_m=e_plane, belt_near_edge_m=e_near, belt_far_edge_m=e_far, belt_travel_deg=e_trav)
    identity = (math.isfinite(e_plane) and e_plane < IDENTITY["plane_m"] and math.isfinite(e_near)
                and e_near < IDENTITY["edge_m"] and math.isfinite(e_far) and e_far < IDENTITY["edge_m"]
                and e_trav < IDENTITY["travel_deg"])
    items["belt_plane"] = _band(e_plane, "belt_plane")
    items["belt_near_edge"] = _band(e_near, "belt_near_edge")
    items["belt_far_edge"] = _band(e_far, "belt_far_edge")
    # rays: per probe kind the largest error (a miss is an infinite error)
    errs, legs = {}, {}
    for ray, vt, vx in zip(P["rays"], mt["rays"], mx["rays"]):
        if vx is None:
            raise WorksFault("a probe of %s misses the station" % ray["item"])
        e = float("inf") if vt is None else abs(float(vt[ray["k"]]) - float(vx[ray["k"]]))
        if ray["item"] == "legs":
            legs.setdefault(ray["tag"], []).append(e)
        else:
            errs.setdefault(ray["item"], []).append(e)
    pk = {n: max(v) for n, v in errs.items()}
    det["rays_m"] = {n: (v if math.isfinite(v) else None) for n, v in pk.items()}
    sc = {n: _band(v, n) for n, v in pk.items()}
    items["far_rail"] = sc["far_rail_face"]
    items["near_guides"] = sc["near_guide_face"]
    items["lip"] = sc["lip_face"]
    items["legs"] = float(np.mean([min(_band(e, "legs") for e in v) for _k, v in sorted(legs.items())]))
    items["infeed_mount"] = sc["infeed_mount"]
    for n in ("set_down_zone", "indexing_zone", "scan_line"):
        e = max(abs(a - b) for a, b in zip(mt["lines"][n], mx["lines"][n]))
        det[n + "_m"] = e
        items[n] = _band(e, n)
    wsum = sum(WEIGHTS.values())
    a = sum(WEIGHTS[k] * items[k] for k in WEIGHTS) / wsum
    # cameras
    cam = {}
    for name in ("infeed", "head"):
        s, info = _cam_score(tr, P, name, twin_desc["site"]["cameras"][name], twin_desc["cameras"].get(name))
        cam[name] = s
        det["camera_" + name] = info
    b = 0.5 * (cam["infeed"] + cam["head"])
    # belt motion
    cs = []
    for rt, rx in zip(mt["boxes"], mx["boxes"]):
        if rt["left"] or rx["left"]:
            cs.append(1.0 if (rt["left"] and rx["left"]) else 0.0)
        elif any(v is None for v in rt["pos"][:2]):
            cs.append(0.0)
        else:
            e = float(np.linalg.norm(np.asarray(rt["pos"][:2], float) - np.asarray(rx["pos"][:2], float)))
            cs.append(_band(e, "box_m"))
    det["boxes"] = cs
    c = float(np.mean(cs)) if cs else 0.0
    # structure: Youden's J of the sweeps; zero when a part in reach is missing
    truth_hits = [s["hit"] for s in P["sweeps"]]
    tp = sum(1 for t, v in zip(truth_hits, mt["sweeps"]) if t and v)
    tn = sum(1 for t, v in zip(truth_hits, mt["sweeps"]) if (not t) and (not v))
    npos = sum(truth_hits)
    nneg = len(truth_hits) - npos
    J = (tp / npos if npos else 1.0) + (tn / nneg if nneg else 1.0) - 1.0
    if not all(mx["presence"]):
        raise WorksFault("a presence segment misses the station")
    absent = sorted({p["part"] for p, v in zip(P["presence"], mt["presence"]) if not v})
    if any(mx["free"]):
        raise WorksFault("a free line meets the station")
    free_hit = sum(1 for v in mt["free"] if v)
    d = max(0.0, J) if not (absent or free_hit) else 0.0
    det["sweeps"] = {"n": len(truth_hits), "hits": npos, "tp": tp, "tn": tn, "J": J}
    det["absent_parts"] = absent
    det["free"] = {"n": len(mt["free"]), "met": free_hit}
    q = GROUP_WEIGHTS["a"] * a + GROUP_WEIGHTS["b"] * b + GROUP_WEIGHTS["c"] * c + GROUP_WEIGHTS["d"] * d
    if not identity:
        q = 0.0
    q = float(min(1.0, max(0.0, q)))
    groups = {"identity": 1.0 if identity else 0.0}
    for gname, members in ITEM_GROUPS.items():
        groups[gname] = float(sum(WEIGHTS[k] * items[k] for k in members) / sum(WEIGHTS[k] for k in members))
    groups["cameras.infeed"] = cam["infeed"]
    groups["cameras.head"] = cam["head"]
    groups["belt_motion"] = c
    groups["structure"] = d
    det.update(items=items, a=a, b=b, c=c, d=d)
    credit = {k: items[k] for k in CRITICAL}
    credit.update({"camera_infeed": cam["infeed"], "camera_head": cam["head"], "belt_motion": c, "structure": d})
    floors = {k: bool(v >= CRITICAL_FLOOR) for k, v in credit.items()}
    det["floors"] = floors
    passed = bool(identity and q >= PASS_AT and all(floors.values()))
    for gname, members in ITEM_GROUPS.items():
        if any(not floors.get(k, True) for k in members):
            # a group that holds a critical item below its floor is reported as failed
            groups[gname] = min(groups[gname], 0.0)
    return q, passed, groups, det


def _contract_failure(desc):
    group = LIMIT_ITEM if desc.get("error") == LIMIT_CODE else "contract"
    return {"q": 0.0, "passed": False, "groups": {group: 0.0},
            "detail": {"contract": {"error": desc.get("error"), "detail": desc.get("detail"),
                                    "limit": desc.get("limit")}}}


def _public_text(s, n=300):
    """A text the works may show: printable ASCII, at most ``n`` characters."""
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in str(s))[:n]


def judge(tr, P, desc, truth_desc=None):
    """{"q", "passed", "groups", "detail"} of the child's result ``desc`` for the probes ``P``. Raises WorksFault
    when the result is not one the child can give for a valid run (the works' side failed)."""
    if not isinstance(desc, dict):
        raise WorksFault("the parser gave no description")
    if not desc.get("ok"):
        if desc.get("error") in CONTRACT_CODES:
            out = _contract_failure(desc)
            out["detail"]["child_stats"] = desc.get("run")
            return out
        raise WorksFault("the parser failed: %s" % str(desc.get("error"))[:80])
    if not check_numbers(desc) or not check_readings(desc.get("readings"), P):
        raise WorksFault("the parser's result does not meet its own format")
    truth_desc = truth_desc or truth_description(tr)
    mx = S.measure(truth_desc, child_probes(P))
    q, passed, groups, det = score(tr, P, desc["readings"], mx, desc)
    groups["contract"] = 1.0
    det["child_stats"] = desc.get("stats")
    return {"q": q, "passed": passed, "groups": groups, "detail": det}


# ------------------------------------------------------------------------------------------------ tooling
def _child_env():
    return {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_L2_SIZE": "256",
            "OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
            "PYTHONDONTWRITEBYTECODE": "1", "MALLOC_ARENA_MAX": "2"}


def _child_argv(probes, scale=1.0):
    argv = [None, "-I", "-B", CHILD, "{in}", "{out}"] + (["--probes"] if probes else [])
    if scale != 1.0:
        argv.append("--limit-scale=%g" % float(scale))
    return argv


def parse(ctx, L, guard_s, stdin, scale=1.0, compile_scale=None):
    """ONE call of ``ctx.child`` (the works', or LocalChildren) on the attempt's hand-in under the limits ``L`` (times
    ``scale`` for the CPU seconds and the address space), the child's own compile limit times ``compile_scale``
    (``scale`` when not given) and the wall-clock guard ``guard_s``: (the child's result: a description or a contract
    finding, the works' list of its runs). Raises WorksFault for a fault of the works."""
    cpu = int(round(float(L["child_cpu_s"]) * scale))
    mem = int(float(L["child_address_space_bytes"]) * scale)
    out_bytes = int(L["output_bytes"]) + (1 << 20)
    cs = scale if compile_scale is None else compile_scale
    res = ctx.child(_child_argv(stdin is not None, cs), float(guard_s), mem,
                    stdin=b"" if stdin is None else stdin, cpu_s=cpu, out_bytes=out_bytes)
    return outcome_of(res, L)


class HardLimitTooLow(RuntimeError):
    """This process's hard address-space limit is below the session's own limit of the child: the local runner
    cannot give the child its session's address space (the message names the limit needed)."""


def hard_address_space():
    """This process's hard address-space limit in bytes, None when unlimited (a child cannot be given more)."""
    import resource
    hard = resource.getrlimit(resource.RLIMIT_AS)[1]
    return None if hard == resource.RLIM_INFINITY or hard < 0 else int(hard)


def local_child_mem_bytes(session_mem, want, hard):
    """The address space the local runner gives a child asked ``want`` whose session limit is ``session_mem``, under
    the hard limit ``hard`` (None: unlimited): ``want``, or the hard limit when that is smaller, never below
    ``session_mem``: the rule by which the works' verifier gives a re-computation's child its address space. A hard
    limit below ``session_mem`` raises HardLimitTooLow naming the limit needed."""
    want, session_mem = int(want), int(session_mem)
    if hard is None or int(hard) >= want:
        return want
    if int(hard) < session_mem:
        raise HardLimitTooLow("the child's session address space is %d bytes (%.1f GiB): run under a hard "
                              "address-space limit of at least that, or none (this process: %d bytes)"
                              % (session_mem, session_mem / float(1 << 30), int(hard)))
    return int(hard)


class _ClampedChildren(object):
    """``ctx.child`` of the local runner with the address space clamped by ``local_child_mem_bytes``."""

    def __init__(self, runner, session_mem, hard):
        self.runner, self.session_mem, self.hard = runner, int(session_mem), hard

    def child(self, argv, timeout_s, mem_bytes, **kw):
        return self.runner.child(argv, timeout_s, local_child_mem_bytes(self.session_mem, mem_bytes, self.hard), **kw)


def run_child(folder, probes=None, guard_s=None, lim=None, work_dir=None, scale=1.0):
    """The child on a twin folder as the gate runs it (one call; the local runner runs it once more on a limit or a
    crash end, as the works do): (its result, its runs, the number of calls). Its address space is the session
    limit times ``scale``, clamped to this process's hard limit as the works' verifier clamps it
    (``local_child_mem_bytes``; HardLimitTooLow when the hard limit is below the session's own). Raises WorksFault
    for a fault of the works."""
    L = dict(limits(), **(lim or {}))
    runner = LocalChildren(folder, work_dir, env=_child_env())
    try:
        stdin = None if probes is None else json.dumps(probes, allow_nan=False).encode("utf-8")
        ctx = _ClampedChildren(runner, L["child_address_space_bytes"], hard_address_space())
        desc, runs = parse(ctx, L, float(guard_s or 6.0 * L["child_cpu_s"] * scale), stdin, scale)
        return desc, runs, runner.calls
    finally:
        runner.close()


def describe_folder(folder, lim=None):
    """The description of a twin folder without probes (the format checker's result)."""
    return run_child(folder, None, lim=lim)[0]


def evaluate_folder(tr, folder, seed, truth_desc=None, lim=None, guard_s=None, scale=1.0):
    """A twin folder judged as the gate judges it under one attempt's seed (the child measures, this process
    compares)."""
    truth_desc = truth_desc or truth_description(tr)
    P = make_probes(tr, truth_desc, seed)
    desc, runs, calls = run_child(folder, child_probes(P), guard_s=guard_s, lim=lim, scale=scale)
    res = judge(tr, P, desc, truth_desc)
    res["detail"]["child_runs"] = runs
    res["detail"]["child_calls"] = calls
    return res


# ------------------------------------------------------------------------------------------------ the plugin
def _items(res):
    out = []
    g = res["groups"]
    for name in PUBLIC_ITEMS:
        if name == "total":
            ok = bool(res["passed"])
        elif name not in g:
            continue
        else:
            ok = g[name] >= (1.0 if name in ("contract", LIMIT_ITEM, "identity") else GROUP_OK_AT)
        text = GROUP_TEXT[name] if not ok else ""
        if name in ("contract", LIMIT_ITEM) and not ok:
            c = res["detail"].get("contract") or {}
            text = _public_text("%s (%s): %s" % (GROUP_TEXT[name], c.get("error"), c.get("detail") or ""))
        out.append({"id": name, "ok": ok, "public": text})
    return out


SEED_PURPOSE = "twin/gate06-probes"


def development_regime(ctx):
    """True when the works' context runs in the development regime (the session's ``regime`` "dev"; the verifier's
    ``require_regime`` "dev")."""
    regime = getattr(ctx, "regime", None)
    if regime == "verify":
        regime = getattr(ctx, "require_regime", "real")
    return regime == "dev"


def _gate_config(hidden_dir, dev=False):
    """(the wall-clock guard on one run of the child, the limits to apply, whether a test hook changed them). The
    limits are the contract's; a test configuration may name others (``limits_override``, never written by the
    task's build), honoured only in the development regime (``dev``): in the real regime a configuration that names
    a test hook is refused (a fault of the works). The guard may not pass CHILD_WALL_S."""
    p = os.path.join(hidden_dir, GATE_CONFIG_REL)
    try:
        with open(p) as fh:
            cfg = json.load(fh)
        guard = float(cfg["child_wall_guard_s"])
        over = cfg.get("limits_override") or {}
        if not isinstance(over, dict):
            raise TypeError("limits_override")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise WorksFault("the gate's configuration in the hidden folder is missing: %s" % type(exc).__name__)
    hooks = sorted(k for k in DEV_HOOKS if k in cfg)
    if hooks and not dev:
        raise WorksFault("the gate's configuration names a test hook outside the development regime: %s"
                         % ", ".join(hooks))
    if not (math.isfinite(guard) and 0.0 < guard <= CHILD_WALL_S):
        raise WorksFault("the gate's wall guard on its child is not in (0, %g] s" % CHILD_WALL_S)
    return guard, dict(limits(), **over), bool(over)


def wall_guard(guard, guard_scale=1.0):
    """The wall-clock guard of one child call: the configured guard times ``guard_scale``, never beyond the wall the
    gate declares for its children (CHILD_WALL_S, which the works' verifier and the session both accept)."""
    return min(float(guard) * float(guard_scale), CHILD_WALL_S)


def _run(ctx, compile_scale=1.0, guard_scale=1.0):
    """The gate on one attempt: the child asked for the session's own published limits (a verifier widens them by
    its own factor), its own compile limit times ``compile_scale``, the wall guard times ``guard_scale`` up to the
    declared wall (wall_guard)."""
    try:
        tr = load_truth(ctx.hidden_dir)
    except MissingInstallation as exc:
        # a hidden folder without the station's installation is refused (in every regime), never read as drawn
        raise WorksFault(str(exc))
    guard, L, overridden = _gate_config(ctx.hidden_dir, development_regime(ctx))
    truth_desc = truth_description(tr)
    seed = ctx.draw(SEED_PURPOSE, 32)
    P = make_probes(tr, truth_desc, seed)
    stdin = json.dumps(child_probes(P), allow_nan=False).encode("utf-8")
    desc, runs = parse(ctx, L, wall_guard(guard, guard_scale), stdin, 1.0, compile_scale)
    res = judge(tr, P, desc, truth_desc)
    res["detail"]["child_runs"] = runs
    res["detail"]["child_calls"] = 1
    if overridden:
        res["detail"]["limits_override"] = L
    if compile_scale != 1.0:
        res["detail"]["compile_limit_scale"] = compile_scale
    return res


def _plain(v):
    """A JSON value with every non-finite or numpy number made plain (non-finite: None)."""
    return S.finite_or_none(v if not isinstance(v, np.ndarray) else v.tolist())


def run_gate(ctx):
    res = _run(ctx)
    private = _plain({"q": res["q"], "groups": res["groups"], "detail": res["detail"]})
    return {"passed": bool(res["passed"]), "q": float(res["q"]), "items": _items(res), "private": private}


def recompute_factor():
    """The factor the works' verifier applies to a re-computation's CPU-second and address-space limits
    (RECOMPUTE_LIMIT_FACTOR where the works' verifier is not importable)."""
    try:
        from msworks.verify import VERIFY_LIMIT_FACTOR
        return float(VERIFY_LIMIT_FACTOR)
    except ImportError:
        return float(RECOMPUTE_LIMIT_FACTOR)


def verifier_scales_wall_guard():
    """Does the works' verifier widen a re-computed child's wall guard itself (``VERIFY_WALL_FACTOR``)?"""
    try:
        from msworks.verify import VERIFY_WALL_FACTOR  # noqa: F401
        return True
    except ImportError:
        return False


def recompute(vctx):
    """The verifier's re-computation of one gate line. A line whose recorded finding is ``limits`` is not re-judged:
    the session's finding stands (its snapshot's digest is checked by the works, which skip a line with a recorded
    limit themselves). Otherwise the gate asks for the session's own CPU-second and address-space limits and the
    session's own wall guard (the works' verifier widens all three: its factor on the CPU seconds, the smaller of
    its factor and its own hard limit on the address space, ``VERIFY_WALL_FACTOR`` on the guard) and widens only the
    child's own compile limit by the verifier's CPU factor, so that a re-computation never meets a limit the session
    did not meet. Where the works' verifier does not widen the guard itself, the gate widens it by the same factor up
    to the wall it declares (CHILD_WALL_S)."""
    gate = getattr(vctx, "gate", None) or {}
    recorded = [str(i) for i in (gate.get("items") or [])]
    if LIMIT_ITEM in recorded:
        return {"passed": False, "q": float(gate.get("q") or 0.0),
                "items": [{"id": i, "ok": False} for i in recorded]}
    f = recompute_factor()
    res = _run(vctx, compile_scale=f, guard_scale=1.0 if verifier_scales_wall_guard() else f)
    return {"passed": bool(res["passed"]), "q": float(res["q"]), "items": _items(res)}
