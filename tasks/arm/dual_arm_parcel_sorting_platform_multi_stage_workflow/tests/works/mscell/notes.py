"""The assembly notes of the design review: numbers of geometry and statics, one row a loose unit in mate order, about
the grasp that serves the unit in the review's bench plan. A note is advice: it never refuses and never changes the
review's verdict.

    rows = assembly_notes(kit, model_dir, plan, serving, world)

`plan` the bench plan of the review (its rests), `serving` {unit: the serving grasp the review's own check of that
rest found, or None}, `world` the robot as the works' jig build left it before each mate
(`jigcheck.jig_check(..., world=True)`'s "world"). A row holds exactly `NOTE_KEYS`:
  unit                      the unit
  seat_width_mm             the serving grasp's width between its two faces
  seat_flat                 whether those faces are a flat parallel pair by the cell's seat test (`reach.seat_flatness`:
                            3 x 3 ray pairs over the pads' patch)
  hold_still_share          the weight's moment about the pads' closing line, at the rest, at the place and on the turn
                            between, as a share of the hold of a unit kept still (`reach.moment_limit`: the review's
                            own condition, which blocks above 1)
  hold_turn_share           the moment the turn from the rest to the place brings on beyond what the pads held at the
                            lift (`reach.turn_moment`), as a share of the hold measured under a turn of the hand about
                            the closing line (`reach.turn_hold`, `turn_hold_m`); 0 when the turn brings none on
  weight_friction_share     the unit's weight as a share of the two pads' static friction (`pad_mu` times one finger's
                            force at the seat's width, per pad; no acceleration)
  hand_room_closed_mm       the least distance between the hand's body (every part but the pads) and the unit, the hand
                            at the grasp with its fingers at the seat's width
  hand_room_open_mm         the same with the hand open (`reach.RestReach.open_width`)
  place_clearance_mm        the least distance between the cell arm that carries the unit (every link but its base, the
                            hand and pads included) and the robot built so far (the base unit and every unit of both
                            arms fastened before, where the jig build left them), the bench and the other cell arm
                            parked, at the posture of the hand-over (the place when the hand-over is not reached), the
                            fixture at its nominal place; null when neither pose is reached (then the two below
                            are null too)
  place_clearance_play_mm   the least of the same over the four corners of the fixture's play (`fixture_play_m`; the
                            base unit and the robot moved with it), each posture solved again from the nominal one;
                            null when no corner's hand pose is reached
  retreat_clearance_mm      the least distance of the open hand (pads included), at the hand-over and `retreat_back_m`
                            back along its approach, to the unit just placed, the robot built so far, the bench and the
                            other cell arm
  cut                       true when the notes' budget of work (`notes_unit_work`) ended the row; its numbers not yet
                            computed are then null
Distances are capped at `notes_room_cap_mm` (a figure at the cap means at least that much). A row whose unit has no
serving grasp has every number null. Nothing of a pose, a rest, a grasp, an approach or another unit is in a row.
"""
import math

import numpy as np

__all__ = ["NOTE_KEYS", "assembly_notes", "empty_row", "serving_of", "walk_notes"]

NOTE_KEYS = ("unit", "seat_width_mm", "seat_flat", "hold_still_share", "hold_turn_share", "weight_friction_share",
             "hand_room_closed_mm", "hand_room_open_mm", "place_clearance_mm", "place_clearance_play_mm",
             "retreat_clearance_mm", "cut")
_G = 9.81


def empty_row(u):
    row = dict((k, None) for k in NOTE_KEYS)
    row["unit"] = u
    row["cut"] = False
    return row


def serving_of(report, u):
    """the serving grasp of unit u in a report of the review's bench plan (a fresh plan's report: its chosen rest's
    best candidate; `reach.check_plan`'s: the unit's candidate) when it carries its grasp pose, else None"""
    hid = (report or {}).get("hidden") or {}
    x = (hid.get("units") or {}).get(u)
    if not isinstance(x, dict):
        return None
    if "tried" in x and isinstance(x["tried"], list):
        for t in reversed(x["tried"]):
            c = t.get("reach") if isinstance(t, dict) else None
            if t.get("ok") and isinstance(c, dict) and c.get("ok") and c.get("grasp_T") is not None:
                return c
        return None
    if x.get("ok") and x.get("grasp_T") is not None:
        return x
    return None


def _r(x, nd=2):
    return None if x is None else round(float(x), nd)


class _Notes(object):
    def __init__(self, rr):
        from .reach import REACH_LIMITS
        self.rr = rr
        self.cap = float(REACH_LIMITS["notes_room_cap_mm"]) * 1e-3

    def _min_dist(self, d, mine, others):
        best = self.cap
        for ga in mine:
            dist, _w = self.rr._dist(d, ga, others, best)
            best = min(best, dist)
        return best * 1e3

    def hand_room(self, u, G, width_m):
        """the least distance (mm) of the hand's parts but the pads to unit u, the hand at grasp G (unit parked) with
        its fingers `width_m` apart"""
        from .reach import _quat, _quat_mat
        rr = self.rr
        m, d = rr.cell.m, rr.scratch
        d.qpos[:] = rr.cell.d.qpos
        T_u = np.eye(4)
        T_u[:3, :3] = _quat_mat(rr.far[u][1])
        T_u[:3, 3] = rr.far[u][0]
        T_h = T_u @ G @ rr.T_tcp_inv
        d.mocap_pos[rr.probe_mocap] = T_h[:3, 3]
        d.mocap_quat[rr.probe_mocap] = _quat(T_h[:3, :3])
        for a in rr.probe_fingers:
            d.qpos[a] = min(0.04, float(width_m) / 2.0)
        rr.mj.mj_kinematics(m, d)
        rr.clearances += 1
        rr.spend(rr_limits()["clearance_work"])
        out = self._min_dist(d, rr.probe_nonpad, sorted(rr.unit_geoms.get(u, ())))
        d.mocap_pos[rr.probe_mocap] = [0.0, 0.0, -20.0]
        return out

    def arm_room(self, pc, q, width_m, u, T_u, shift=None):
        """the least distance (mm) of the cell arm pc's links (all but its base) at posture q, fingers `width_m` apart,
        unit u held at T_u, to the robot built so far, the bench and the other cell arm (`RestReach._scene`)"""
        rr = self.rr
        m, d = rr.cell.m, rr.scratch
        geoms, other, _ng, _bg = rr._scene(d, u, T_u, shift=shift)
        try:
            ct = rr._ik(pc)
            d.qpos[ct.qadr] = q
            for a in rr.arm_fingers[pc["name"]]:
                d.qpos[a] = min(0.04, float(width_m) / 2.0)
            rr.mj.mj_kinematics(m, d)
            rr.clearances += 1
            rr.spend(rr_limits()["clearance_work"])
            own = set(rr.panda_geoms.get(pc["name"], ()))
            robot = geoms + [g for g in other if g not in own]
            return self._min_dist(d, [g for g, _p in rr.arm_geoms[pc["name"]]], robot)
        finally:
            rr._unscene()

    def retreat_room(self, u, G, width_m, T_hand_u):
        """the least distance (mm) of the open hand (pads included) at the hand-over and `retreat_back_m` back along its
        approach to the unit just placed and the robot built so far, the bench and the other cell arm"""
        from .reach import _quat
        rr = self.rr
        L = rr_limits()
        m, d = rr.cell.m, rr.scratch
        geoms, other, _ng, _bg = rr._scene(d, u, T_hand_u)
        try:
            Tt = T_hand_u @ G
            wo = rr.open_width(width_m)
            best = self.cap * 1e3
            against = sorted(rr.unit_geoms.get(u, ())) + geoms + other
            for back in (0.0, float(L["retreat_back_m"])):
                T = Tt.copy()
                T[:3, 3] = Tt[:3, 3] - Tt[:3, 2] * back
                T_h = T @ rr.T_tcp_inv
                d.mocap_pos[rr.probe_mocap] = T_h[:3, 3]
                d.mocap_quat[rr.probe_mocap] = _quat(T_h[:3, :3])
                for a in rr.probe_fingers:
                    d.qpos[a] = min(0.04, float(wo) / 2.0)
                rr.mj.mj_kinematics(m, d)
                rr.clearances += 1
                rr.spend(L["clearance_work"])
                best = min(best, self._min_dist(d, rr.probe_all, against))
            d.mocap_pos[rr.probe_mocap] = [0.0, 0.0, -20.0]
        finally:
            rr._unscene()
        return best


def rr_limits():
    from .reach import LIMITS_ALL
    return LIMITS_ALL


def _row(N, u, cand, R_rest, riser):
    """the notes of unit u: `cand` its serving grasp (or None: then the review's check of its rest is run here, inside
    the budget), R_rest the rotation of its rest in the plan"""
    from .reach import FIXTURE_CORNERS, finger_force_N, moment_limit, seat_matches, turn_hold, turn_moment, weight_moment
    rr = N.rr
    L = rr_limits()
    row = empty_row(u)
    rr.begin(u, mode="notes")
    if cand is None:
        res = rr.check_rest(u, R_rest, riser=riser)
        if rr.out_of_work():
            row["cut"] = True
            return row
        cand = res["best"] if res.get("ok") else None
    if cand is None or cand.get("grasp_T") is None:
        return row
    G = np.asarray(cand["grasp_T"], float)
    w = float(cand["width_m"])
    mk, com = rr.mass[u]
    row["seat_width_mm"] = _r(w * 1e3, 1)
    seat = rr.seat(u, G, book="notes")
    row["seat_flat"] = bool(seat.get("flat") and seat_matches(w, seat))
    up_rest = np.asarray(R_rest, float).T @ np.array([0.0, 0.0, 1.0])
    up_place = rr.places[u][:3, :3].T @ np.array([0.0, 0.0, 1.0])
    row["hold_still_share"] = _r(weight_moment(G, mk, com, up_rest, up_place) / max(1e-12, moment_limit(w)), 3)
    row["hold_turn_share"] = _r(turn_moment(G, mk, com, up_rest, up_place)[2] / max(1e-12, turn_hold(w)), 3)
    f = finger_force_N(w)
    row["weight_friction_share"] = _r(float(mk) * _G / max(1e-12, 2.0 * float(L["pad_mu"]) * f), 3)
    row["hand_room_closed_mm"] = _r(N.hand_room(u, G, w))
    row["hand_room_open_mm"] = _r(N.hand_room(u, G, rr.open_width(w)))
    # the place side in the jig's world
    pc = rr.pandas.get(cand.get("panda"))
    if pc is None:
        return row
    q0 = np.asarray(cand.get("q_place"), float)
    tol = (float(L["tol_pos_mm"]), float(L["tol_ang_deg"]))

    def reached(r):
        return r[0] <= tol[0] and r[1] <= tol[1]

    def handover(shift, q_start):
        """(posture, unit pose) at the hand-over (the place when the hand-over is not reached), or None"""
        sh = np.zeros(3) if shift is None else shift
        T_h = rr.standoff_pose(u, back_m=rr.handover_m(u))
        T_h[:3, 3] += sh
        r = rr.ik_solve(pc, T_h @ G, starts=(q_start,))
        if reached(r):
            return r[2], T_h
        T_p = rr.place_T(u)
        T_p[:3, 3] += sh
        r = rr.ik_solve(pc, T_p @ G, starts=(q_start,))
        if reached(r):
            return r[2], T_p
        return None
    if rr.out_of_work():
        row["cut"] = True
        return row
    h = handover(None, q0)
    if rr.out_of_work():
        row["cut"] = True
        return row
    if h is None:
        return row
    q_nom, T_nom = h
    row["place_clearance_mm"] = _r(N.arm_room(pc, q_nom, w, u, T_nom))
    p = float(L["fixture_play_m"])
    worst = None
    for sx, sy in FIXTURE_CORNERS:
        if rr.out_of_work():
            row["cut"] = True
            return row
        sh = np.array([sx * p, sy * p, 0.0])
        hc = handover(sh, q_nom)
        if rr.out_of_work():
            row["cut"] = True
            return row
        if hc is None:
            continue
        v = N.arm_room(pc, hc[0], w, u, hc[1], shift=sh)
        worst = v if worst is None else min(worst, v)
    row["place_clearance_play_mm"] = _r(worst)
    if rr.out_of_work():
        row["cut"] = True
        return row
    row["retreat_clearance_mm"] = _r(N.retreat_room(u, G, w, T_nom))
    return row


def assembly_notes(kit, model_dir, plan, serving, world, on_row=None):
    """[row] one a loose unit in mate order (see the module doc), and the cost {"cpu_s", "work": {unit: work},
    "cut": [unit]}"""
    import time
    from .reach import RestReach, _quat_mat
    t0 = time.process_time()
    rr = RestReach(kit, model_dir)
    rr.set_world(world)
    N = _Notes(rr)
    from .assembly_part import mate_units
    rows = []
    for u in mate_units(kit):
        if plan is None or u not in (plan.get("rest") or {}):
            row = empty_row(u)
        else:
            R = _quat_mat(plan["rest"][u][1])
            riser = ("riser_" + u) in (plan.get("risers") or {})
            row = _row(N, u, (serving or {}).get(u), R, riser)
        rr.begin(None)
        rows.append(row)
        if on_row is not None:
            on_row(row)
    cost = {"cpu_s": round(time.process_time() - t0, 2), "work": dict(rr.notes_work), "cut": [r["unit"] for r in rows if r["cut"]],
            "ik_ticks": rr.ik_ticks, "clearances": rr.clearances}
    return rows, cost


def walk_notes(rows, kit_units):
    """the content check of notes rows: [problem] (a key outside NOTE_KEYS or missing, a value that is not a number, a
    flag or null, a unit name other than the row's own, a list or a mapping)"""
    out = []
    for r in rows:
        if tuple(sorted(r)) != tuple(sorted(NOTE_KEYS)):
            out.append("keys %s" % sorted(set(r) ^ set(NOTE_KEYS)))
        for k, v in r.items():
            if k == "unit":
                if v not in kit_units:
                    out.append("unit %r" % (v,))
                continue
            if k in ("seat_flat", "cut"):
                if v is not None and not isinstance(v, bool):
                    out.append("%s not a flag" % k)
                continue
            if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v))):
                out.append("%s: %r" % (k, v))
    return out
