"""The works' robot-free check that every mate of a kit can be inserted and fastens (run at manufacture).

`jig_check(kit_dir, panda_dir)` builds the cell for the kit (the base unit in the fixture at its nominal pose, the
Pandas parked, the rotors at their zero) with a jig per loose unit: a mocap body welded to the unit. The loose units
wait parked off the bench, held by their jigs, their collisions off. Per mate in the kit's build order (every mate of
the kit: `kitdata.mate_order`, the mates the inspection covers):
  1. the unit is put at its pre-insertion pose, `pre_m` back along its insertion from the mate's target on the
     carrier as it is now; its collisions are switched on there (a contact deeper than `pre_contact_m` at that pose is a
     finding);
  2. the jig moves it in along the insertion at `speed_m_s` towards the live target, starting `offset_mm` across the
     insertion and tilted by `tilt_deg`, both closing to zero at home; the deepest contact of the unit with anything
     but its own bodies is recorded;
  3. a seat is let go at home (the coupling holds what it captured); a flange part is held at the carrier's bolt
     position as it is, followed slowly (at most `follow_m` and `follow_deg` a tick), until the coupling fastens it; the
     wait ends when the mate fastens or after `hold_s`, and the jig lets go;
  4. the mate counts when the coupling has it LOCKED at its design position `after_ticks` ticks later.
While the robot is built the cell's power hold acts on its first joints from the base, as in a run. Nothing but the
cell's own coupling decides whether a mate fastened. A kit passes when every mate is LOCKED and no insertion went
deeper into contact than `max_penetration_mm`.

A finding holds what failed in words and numbers ("condition", "text", "numbers", "limit": the refusal's line is made of
them, `kitcheck._finding`): a contact's depth, its limit and the body it meets; for a mate that did not fasten the
coupling's own test that failed (`fastening_tests`, `capture_tests`: the coupling's figures against its limits), read at
the end of the wait, or, where the coupling had captured the unit and let it go, at that release, against the release's
limits. A mate's record names the mates before it that were not fastened at their design positions when its insertion
began. These are readings of the simulation's state: they change nothing of it, and no condition is judged by them.

With `world=True` the result also holds, under "world" (works-side: it is the robot's state, never printed), where
the robot stands before each mate (the joints of the base unit and of every unit fastened before it, by name; the
mate's target pose of the unit's root as the carrier is then; its insertion; the units fastened before it), where it
stands after the last mate ("final"), and, per
mate, how far each unit of the robot then stands from its design pose (`drift`: the largest over the robot's units, in
mm and deg: a public figure).
"""
import math
import time

import numpy as np

__all__ = ["JIG_LIMITS", "jig_check", "fastening_tests", "capture_tests"]

JIG_LIMITS = {"pre_m": 0.06, "speed_m_s": 0.010, "offset_mm": 1.0, "tilt_deg": 2.0, "hold_s": 8.0, "max_penetration_mm": 3.0,
              "pre_contact_m": 0.0005, "follow_m": 0.0002, "follow_deg": 0.05, "after_ticks": 30,
              "park_xyz": [3.0, 3.0, 0.3], "park_step_m": 0.4}


def _shown(v, limit, digits=2):
    """`v` rounded for a line, with as many digits (`digits` to 6) as keep it on its own side of `limit`"""
    v = float(v)
    if not math.isfinite(v):
        return v
    if abs(v) >= 1000.0:
        return int(round(v)) if abs(v) < 1e6 else float("%.3g" % v)
    for n in range(digits, 7):
        s = round(v, n)
        if s != limit and (s > limit) == (v > limit):
            break
    return s + 0.0


def _row(key, v, limit, ok, what, rule):
    """one test of the coupling: its figure's name, the figure, its limit, whether it is met, and the words"""
    limit = round(float(limit), 6)
    s = _shown(v, limit)
    return {"key": key, "value": s, "limit": limit, "ok": bool(ok), "text": "%s %s (%s)" % (s, what, rule % limit)}


def fastening_tests(sm, mid):
    """the coupling's tests of a captured mate on the state as it is, in a fixed order (`_row` each): the tolerances of
    `CouplingStateMachine.evaluate`, then the two speeds of its `tick`; the mate counts its ticks while all are met"""
    x = sm.by_id[mid]
    r = sm.evaluate(x)
    tp, ta, deg = x["tol_pos"], x["tol_ang"], math.degrees
    mm, dg = "at most %g mm", "at most %g deg"
    if x["kind"] == "seat":
        rows = [_row("place_mm", r["pos_err"] * 1e3, tp * 1e3, r["pos_err"] <= tp, "mm off its place", mm),
                _row("place_deg", deg(r["ang_err"]), deg(ta), r["ang_err"] <= ta, "deg turned off its place", dg)]
    else:
        rows = [_row("axes_mm", r["pos_err"] * 1e3, tp * 1e3, r["pos_err"] <= tp, "mm between the two flange axes", mm),
                _row("axes_deg", deg(r["ang_err"]), deg(ta), r["ang_err"] <= ta, "deg between the two flange axes", dg),
                _row("faces_mm", abs(r["axial"]) * 1e3, x["axial_tol"] * 1e3, abs(r["axial"]) <= x["axial_tol"],
                     "mm between the flange faces along the axis", mm),
                _row("bolt_deg", deg(abs(r["clock_res"])), deg(ta), abs(r["clock_res"]) <= ta, "deg off the nearest bolt position", dg)]
    if r.get("co"):
        pe, ae = max(c[0] for c in r["co"]), max(c[1] for c in r["co"])
        rows += [_row("co_weld_mm", pe * 1e3, tp * 1e3, pe <= tp, "mm of a co-welded body off its place", mm),
                 _row("co_weld_deg", deg(ae), deg(ta), ae <= ta, "deg of a co-welded body off its place", dg)]
    vc, vp = sm._vel(x["bc"]), sm._vel(x["bp"])
    v, w = float(np.linalg.norm(vp[3:] - vc[3:])), float(np.linalg.norm(vp[:3] - vc[:3]))
    return rows + [_row("speed_mm_s", v * 1e3, sm.rel_speed_max * 1e3, v < sm.rel_speed_max, "mm/s relative to its carrier", "below %g mm/s"),
                   _row("turn_deg_s", deg(w), deg(sm.rest_ang), w < sm.rest_ang, "deg/s relative to its carrier", "below %g deg/s")]


def capture_tests(sm, mid, released=False):
    """the coupling's capture region on the state as it is, in a fixed order (`_row` each; `CouplingStateMachine._inside`):
    the limits of a capture, or with `released` those beyond which the coupling lets a captured unit go"""
    x = sm.by_id[mid]
    r = sm.evaluate(x)
    f, deg = (sm.release_factor if released else 1.0), math.degrees
    mm, dg = ("let go beyond %g mm", "let go beyond %g deg") if released else ("the capture: at most %g mm", "the capture: at most %g deg")
    cp, ca = sm.cap_pos * f, sm.cap_ang * f
    if x["kind"] == "seat":
        a = r["axial"]
        short = a < 0.0
        la = (sm.seat_depth if short else sm.cap_pos) * f
        rows = [_row("across_mm", r["lateral"] * 1e3, cp * 1e3, r["lateral"] <= cp, "mm off its place across the insertion", mm),
                _row("short_mm" if short else "beyond_mm", abs(a) * 1e3, la * 1e3, abs(a) <= la,
                     "mm %s its place along the insertion" % ("short of" if short else "beyond"), mm),
                _row("place_deg", deg(r["ang_err"]), deg(ca), r["ang_err"] <= ca, "deg turned off its place", dg)]
    else:
        la = sm.cap_axial * f
        rows = [_row("axes_mm", r["pos_err"] * 1e3, cp * 1e3, r["pos_err"] <= cp, "mm between the two flange axes", mm),
                _row("faces_mm", abs(r["axial"]) * 1e3, la * 1e3, abs(r["axial"]) <= la, "mm between the flange faces along the axis", mm),
                _row("axes_deg", deg(r["ang_err"]), deg(ca), r["ang_err"] <= ca, "deg between the two flange axes", dg)]
    if r.get("co"):
        pe, ae = max(c[0] for c in r["co"]), max(c[1] for c in r["co"])
        rows += [_row("co_weld_mm", pe * 1e3, cp * 1e3, pe <= cp, "mm of a co-welded body off its place", mm),
                 _row("co_weld_deg", deg(ae), deg(ca), ae <= ca, "deg of a co-welded body off its place", dg)]
    return rows


def _table(rows, k):
    return {r["key"]: r[k] for r in rows if math.isfinite(r[k])}


def _contact_finding(mid, item, depth_m, limit_mm, where, met):
    """the finding of a contact deeper than its limit: at the pre-insertion pose, or on the way in"""
    d = _shown(-depth_m * 1e3, limit_mm, 3)
    return {"mate": mid, "item": item, "depth_mm": d, "condition": "pre-insertion" if item == "pre_insertion_blocked" else "insertion",
            "text": "%s mm deepest contact %s (at most %g mm), with %s" % (d, where, limit_mm, met),
            "numbers": {"depth_mm": d}, "limit": {"depth_mm": limit_mm}}


def _wait_reading(sm, mid, seen, contact, met):
    """what the end of the wait shows of a mate that is not fastened then: its state, the tests that count in that
    state, the longest run of ticks that met every test so far, the last release from the capture, the unit's deepest
    contact"""
    x = sm.by_id[mid]
    st = sm.state[mid]
    out = {"state": st, "run": int(sm.hold[mid]), "longest": seen["longest"], "release": seen["release"],
           "contact": -contact * 1e3 + 0.0, "met": met,
           "missing": [q for q in x["requires"] if not sm.rec[q]["achieved"]], "rows": []}
    if st == "FREE":
        out["rows"] = capture_tests(sm, mid)
    elif st != "WAITING":
        out["rows"] = fastening_tests(sm, mid)
    return out


def _not_fastened(sm, mid, end, hold_s):
    """(the finding's words and numbers, the note on the end of the wait) of a mate that is not fastened at its design
    position when it is judged; `end` is `_wait_reading`'s, None where the mate was fastened at the end of the wait"""
    x, st = sm.by_id[mid], sm.rec[mid]
    at = "at the end of the %g s" % hold_s
    if st["fastened"]:
        pitch = math.degrees(x["pitch"])
        nk = int(round(360.0 / pitch))
        got, want = round(st["bolt_k"] % nk * pitch, 3), round(x["design_k"] % nk * pitch, 3)
        return {"text": "%g deg bolt position, the design's is %g deg: fastened off its design position" % (got, want),
                "numbers": {"bolt_position_deg": got}, "limit": {"bolt_position_deg": want}}, None
    n = len(end["missing"])
    if n:
        more = " and %d more" % (n - 1) if n > 1 else ""
        return {"text": "%d required mate%s not fastened at the design position %s: %s%s" % (n, "s" if n > 1 else "", at, end["missing"][0], more),
                "numbers": {"required_not_fastened": n}, "limit": {"required_not_fastened": 0}}, None
    need, rows = sm.hold_ticks, end["rows"]
    failed = [r for r in rows if not r["ok"]]
    numbers = {"at_the_end": dict(_table(rows, "value"), contact_mm=round(end["contact"], 3)), "longest_run_ticks": end["longest"]}
    if end["state"] == "FREE":
        limit = {"capture": _table(rows, "limit"), "run_ticks": need}
        rel = end["release"]
        if rel is not None:
            numbers["at_release"] = _table(rel["rows"], "value")
            limit["release"] = _table(rel["rows"], "limit")
            over = [r for r in rel["rows"] if not r["ok"]] or rel["rows"]
            when = "on the way in" if rel["after_s"] is None else "%.2f s after its arrival" % rel["after_s"]
            text, noted = "%s when the capture let it go, %s" % (over[0]["text"], when), failed
        else:
            text, noted = "%s %s, never captured" % ((failed or rows)[0]["text"], at), failed[1:]
    else:
        limit = {"fastening": _table(rows, "limit"), "run_ticks": need}
        if failed:
            more = "; %d more test%s not met" % (len(failed) - 1, "s" if len(failed) > 2 else "") if len(failed) > 1 else ""
            text = "%s %s%s; longest run %d of %d ticks" % (failed[0]["text"], at, more, end["longest"], need)
        else:
            text = "%d ticks in a row met every test %s (%d needed)" % (end["run"], at, need)
        noted = failed[1:]
    touch = "deepest contact %.3f mm with %s" % (end["contact"], end["met"]) if end["met"] else "no contact"
    return {"text": text, "numbers": numbers, "limit": limit}, "%s: %s" % (at, "; ".join([r["text"] for r in noted] + [touch]))


def jig_check(kit_dir, panda_dir, limits=None, log=None, only=None, world=False):
    """{"passed", "mates": {id: {...}}, "findings": [...], "sim_s", "wall_s"[, "world"]}"""
    import mujoco
    from scipy.spatial.transform import Rotation
    from .cell import KitCell, load_kit
    from .coupling import quat_wxyz
    from .episode import BENCH_XY, PANDAS, PARK_Q
    from .kitdata import CELL_STANDARD, mate_order, power_hold_table
    L = dict(JIG_LIMITS)
    L.update(limits or {})
    log = log or (lambda s: None)
    t_wall = time.time()
    kit = load_kit(kit_dir)
    loose = list(kit["loose"])
    px, py, pz = L["park_xyz"]
    park = {u: ([px + L["park_step_m"] * i, py, pz], [1.0, 0.0, 0.0, 0.0]) for i, u in enumerate(loose)}
    fixture = {"xy": [0.0, 0.0], "yaw_deg": float(CELL_STANDARD["fixture"]["yaw_deg"])}

    from .benchplan import unit_mass_props
    com = unit_mass_props(kit)

    def hook(spec):
        for u in loose:
            jb = spec.worldbody.add_body(name="jig_" + u, mocap=True, pos=list(park[u][0]), quat=list(park[u][1]))
            jb.add_site(name="jig_site_" + u, size=[0.002] * 3, group=5)
            eq = spec.add_equality(name="jig_weld_" + u, type=mujoco.mjtEq.mjEQ_WELD, objtype=mujoco.mjtObj.mjOBJ_BODY, name1="jig_" + u, name2=u)
            # the jig holds the unit at its centre of mass (a unit whose frame origin lies far from its mass would
            # otherwise sag in the jig's soft weld); the unit's frame stays on the jig's frame
            c = [float(v) for v in com[u][1]]
            eq.data = c + c + [1, 0, 0, 0, 1, 0]          # the point c of the unit on the point c of the jig, frames aligned
            eq.solref = [0.01, 1.0]
            eq.active = True

    cfg = {"pandas": PANDAS, "bench": {"size_xy": list(BENCH_XY)}}
    cell = KitCell(kit_dir, panda_dir, {"fixture": fixture, "parts": park}, settle_s=0.0, panda_q=PARK_Q, spec_hook=hook, config=cfg,
                   log=lambda s: None)
    cell.recording = False
    m, d, sm = cell.m, cell.d, cell.sm
    jig_k = {u: m.body_mocapid[m.body("jig_" + u).id] for u in loose}
    jig_e = {u: m.equality("jig_weld_" + u).id for u in loose}
    col0 = {g: (int(m.geom_contype[g]), int(m.geom_conaffinity[g])) for u in loose for g in cell.geoms_of[u]}
    unit_of = cell.unit_of_body
    gains = power_hold_table(kit)
    hold_q = {}

    def collide(u, on):
        for g in cell.geoms_of[u]:
            m.geom_contype[g], m.geom_conaffinity[g] = col0[g] if on else (0, 0)

    for u in loose:
        collide(u, False)

    def power_hold():
        for jn, (kp, kd, tmax) in gains.items():
            if jn not in sm.limits_set or jn not in sm.joint_info:
                continue
            j = sm.joint_info[jn]["hinge"]
            a, dof = m.jnt_qposadr[j], m.jnt_dofadr[j]
            if jn not in hold_q:
                hold_q[jn] = float(d.qpos[a])
            d.qfrc_applied[dof] = float(np.clip(kp * (hold_q[jn] - float(d.qpos[a])) - kd * float(d.qvel[dof]), -tmax, tmax))

    def tick():
        power_hold()
        cell.tick_one()

    def set_jig(u, T):
        d.mocap_pos[jig_k[u]] = T[:3, 3]
        d.mocap_quat[jig_k[u]] = quat_wxyz(T[:3, :3])

    def put(u, T):
        """the unit (and its hinged children as they are) moved to T with its jig"""
        a = m.jnt_qposadr[m.joint("free_" + u).id]
        va = m.jnt_dofadr[m.joint("free_" + u).id]
        d.qpos[a:a + 3] = T[:3, 3]
        d.qpos[a + 3:a + 7] = quat_wxyz(T[:3, :3])
        d.qvel[va:va + 6] = 0.0
        set_jig(u, T)
        mujoco.mj_forward(m, d)

    def deepest_contact(u):
        """(the deepest contact (m, <= 0) of the unit with anything but its own unit, the other geom of it, or None)"""
        p, other = 0.0, None
        for k in range(d.ncon):
            c = d.contact[k]
            u1, u2 = unit_of.get(m.geom_bodyid[c.geom1]), unit_of.get(m.geom_bodyid[c.geom2])
            if (u1 == u) != (u2 == u) and float(c.dist) < p:
                p, other = float(c.dist), int(c.geom2 if u1 == u else c.geom1)
        return p, other

    def met_name(g):
        """the body a contact meets, by the name the engineer knows it by (a unit's own name), or None"""
        if g is None:
            return None
        v = unit_of.get(int(m.geom_bodyid[g]))
        if v is None:
            if int(m.geom_bodyid[g]) in cell.panda_bodies:
                return "a Panda"
            return {"table_top": "the bench", "floor": "the floor"}.get(m.geom(g).name, "the cell")
        held = v == base or any(sm.rec[mm["id"]]["fastened"] for mm in kit["mates"] if mm["unit"] == v)
        return "unit %s%s" % (v, "" if held else " (not fastened)")

    # the cell settles with every unit parked
    for _ in range(50):
        tick()
    by = {mm["id"]: mm for mm in kit["mates"]}
    order = mate_order(kit)                 # every mate the inspection covers, in the build order
    if only:
        order = [x for x in order if x in only]
    out, findings = {}, []
    from .cell import design_world
    from .coupling import rotation_angle
    from .kitdata import base_unit
    base = base_unit(kit)
    D = design_world(kit, fixture)
    fastened = []
    wmates = {}
    jnames = []
    for j in range(m.njnt):
        nm = m.joint(j).name
        if nm.startswith("free_") or nm.startswith("hinge_"):
            uj = unit_of.get(int(m.jnt_bodyid[j]))
            if uj is not None:
                jnames.append((nm, uj, int(m.jnt_qposadr[j]), 7 if int(m.jnt_type[j]) == 0 else 1))

    def snapshot():
        robot = set([base] + fastened)
        return {nm: [round(float(x), 12) for x in d.qpos[a:a + k]] for nm, uj, a, k in jnames if uj in robot}

    def drift():
        best = (0.0, 0.0)
        for v in fastened:
            T = cell.body_T(kit["units"][v].get("root", v))
            T0 = D[kit["units"][v].get("root", v)]
            best = (max(best[0], float(np.linalg.norm(T[:3, 3] - T0[:3, 3])) * 1e3),
                    max(best[1], math.degrees(rotation_angle(T0[:3, :3].T @ T[:3, :3]))))
        return {"mm": round(best[0], 2), "deg": round(best[1], 2)}
    for mid in order:
        mm = by[mid]
        u = mm["unit"]
        rec = {"unit": u, "kind": mm["kind"], "earlier_not_fastened": [q for q in order[:order.index(mid)] if not sm.rec[q]["achieved"]],
               "end_note": None}
        tg = cell.live_target(mid)["T"]
        dn = cell.body_T(mm["carrier"])[:3, :3] @ np.asarray(mm["insertion_in_carrier"], float)
        dn /= np.linalg.norm(dn)
        if world:
            wmates[mid] = {"unit": u, "robot": list(fastened), "qpos": snapshot(), "target": [[round(float(x), 12) for x in r] for r in tg],
                           "insertion": [round(float(x), 12) for x in dn]}
        T_pre = tg.copy()
        T_pre[:3, 3] -= dn * L["pre_m"]
        put(u, T_pre)
        collide(u, True)
        mujoco.mj_forward(m, d)
        mujoco.mj_collision(m, d)
        pre, touched = deepest_contact(u)
        rec["pre_contact_mm"] = round(-pre * 1e3, 3)
        if pre < -L["pre_contact_m"]:
            findings.append(_contact_finding(mid, "pre_insertion_blocked", pre, round(L["pre_contact_m"] * 1e3, 6),
                                             "%g mm back from its place" % round(L["pre_m"] * 1e3, 6), met_name(touched)))
        for _ in range(20):
            tick()
        e = np.cross(dn, [0, 0, 1.0]) if abs(dn[2]) < 0.9 else np.cross(dn, [1.0, 0, 0])
        e /= np.linalg.norm(e)
        pen, engaged, pen_met = 0.0, None, None
        seen = {"home_t": None, "longest": 0, "release": None}

        def watched_tick():
            """a tick, and what it shows of the mate: the longest run of ticks that met every test so far, and the
            figures at a release from the capture (the last one stays)"""
            was = mid in sm.captured
            tick()
            seen["longest"] = max(seen["longest"], int(sm.hold[mid]))
            if was and mid not in sm.captured and not sm.rec[mid]["fastened"]:
                seen["release"] = {"after_s": None if seen["home_t"] is None else float(d.time) - seen["home_t"],
                                   "rows": capture_tests(sm, mid, released=True)}
        n_in = int(math.ceil(L["pre_m"] / (L["speed_m_s"] * cell.tick_s))) + 1
        for i in range(n_in):
            tg = cell.live_target(mid)["T"]
            dn = cell.body_T(mm["carrier"])[:3, :3] @ np.asarray(mm["insertion_in_carrier"], float)
            dn /= np.linalg.norm(dn)
            s = max(0.0, L["pre_m"] - L["speed_m_s"] * cell.tick_s * (i + 1))
            frac = s / L["pre_m"]
            T_now = tg.copy()
            T_now[:3, 3] -= dn * s
            T_now[:3, 3] += e * (L["offset_mm"] * 1e-3) * frac
            T_now[:3, :3] = Rotation.from_rotvec(e * math.radians(L["tilt_deg"]) * frac).as_matrix() @ T_now[:3, :3]
            set_jig(u, T_now)
            watched_tick()
            dep, touched = deepest_contact(u)
            if dep < pen:
                pen, pen_met = dep, met_name(touched)
            if engaged is None and sm.state[mid] in ("ENGAGED", "HOLDING", "LOCKED", "LOCKED_OFF"):
                engaged = float(d.time)
            if s <= 0.0:
                break
        seen["home_t"] = float(d.time)
        if mm["kind"] == "seat":
            d.eq_active[jig_e[u]] = 0
        for _ in range(int(L["hold_s"] / cell.tick_s)):
            if mm["kind"] == "flange" and d.eq_active[jig_e[u]]:
                Tg = cell.live_target(mid)["T"]
                Tj = np.eye(4)
                Tj[:3, 3] = d.mocap_pos[jig_k[u]]
                R9 = np.zeros(9)
                mujoco.mju_quat2Mat(R9, d.mocap_quat[jig_k[u]])
                Tj[:3, :3] = R9.reshape(3, 3)
                dp = Tg[:3, 3] - Tj[:3, 3]
                ndp = np.linalg.norm(dp)
                if ndp > L["follow_m"]:
                    dp *= L["follow_m"] / ndp
                rv = Rotation.from_matrix(Tg[:3, :3] @ Tj[:3, :3].T).as_rotvec()
                nr = np.linalg.norm(rv)
                if nr > math.radians(L["follow_deg"]):
                    rv *= math.radians(L["follow_deg"]) / nr
                Tn = np.eye(4)
                Tn[:3, :3] = Rotation.from_rotvec(rv).as_matrix() @ Tj[:3, :3]
                Tn[:3, 3] = Tj[:3, 3] + dp
                set_jig(u, Tn)
            watched_tick()
            if sm.state[mid] in ("LOCKED", "LOCKED_OFF"):
                break
        end = None
        if not sm.rec[mid]["fastened"]:
            dep, touched = deepest_contact(u)
            end = _wait_reading(sm, mid, seen, dep, met_name(touched))
        d.eq_active[jig_e[u]] = 0
        for _ in range(int(L["after_ticks"])):
            tick()
        st = sm.rec[mid]
        rec.update({"state": sm.state[mid], "engaged_t": engaged, "locked_t": st["t_s"], "penetration_mm": round(-pen * 1e3, 3),
                    "pos_err_mm": st["pos_err_mm"], "ang_err_deg": st["ang_err_deg"], "achieved": bool(st["achieved"])})
        if not st["achieved"]:
            ev = sm.evaluate(sm.by_id[mid])
            why, rec["end_note"] = _not_fastened(sm, mid, end, L["hold_s"])
            findings.append({"mate": mid, "item": "not_fastened", "state": sm.state[mid], "condition": "fastening", **why,
                             "last": {k: round(float(v), 5) for k, v in ev.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}})
        if -pen * 1e3 > L["max_penetration_mm"]:
            findings.append(_contact_finding(mid, "insertion_jams", pen, float(L["max_penetration_mm"]), "on the way in", pen_met))
        out[mid] = rec
        if st["achieved"] and u not in fastened:
            fastened.append(u)
        if world:
            rec["drift_after"] = drift()
        log("[jig] %-14s %-10s engaged %s locked %s pen %.2f mm" % (mid, sm.state[mid], engaged, st["t_s"], -pen * 1e3))
    res = {"passed": not findings, "mates": out, "findings": findings, "n_mates": len(order),
           "n_locked": sum(1 for r in out.values() if r["achieved"]), "sim_s": round(float(d.time), 2), "wall_s": round(time.time() - t_wall, 1),
           "limits": L}
    if world:
        res["world"] = {"mates": wmates, "order": list(order), "final": {"robot": list(fastened), "qpos": snapshot()}}
    return res
