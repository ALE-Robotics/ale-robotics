"""The works' robot-free check that every mate of a kit can be inserted and fastens (run at manufacture).

`jig_check(kit_dir, panda_dir)` builds the cell for the kit (the base unit in the fixture at its nominal pose, the
Pandas parked, the rotors at their zero) with a jig per loose unit: a mocap body welded to the unit. The loose units
wait parked off the bench, held by their jigs, their collisions off. Per mate in the kit's build order (every mate of
the kit: `kitdata.mate_order`, the mates the inspection covers):
  1. the unit is put at its pre-insertion pose, `pre_m` back along its insertion from the mate's target on the
     carrier as it is now; its collisions are switched on there (a pre-insertion pose that is not free is a finding);
  2. the jig moves it in along the insertion at `speed_m_s` towards the live target, starting `offset_mm` across the
     insertion and tilted by `tilt_deg`, both closing to zero at home; the deepest contact of the unit with anything
     but its own bodies is recorded;
  3. a seat is let go at home (the coupling holds what it captured); a flange part is held at the carrier's bolt
     position as it is, followed slowly, until the coupling fastens it (at most `hold_s`);
  4. the mate counts when the coupling has it LOCKED at its design position.
While the robot is built the cell's power hold acts on its first joints from the base, as in a run. Nothing but the
cell's own coupling decides whether a mate fastened. A kit passes when every mate is LOCKED and no insertion went
deeper into contact than `max_penetration_mm`.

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

__all__ = ["JIG_LIMITS", "jig_check"]

JIG_LIMITS = {"pre_m": 0.06, "speed_m_s": 0.010, "offset_mm": 1.0, "tilt_deg": 2.0, "hold_s": 8.0, "max_penetration_mm": 3.0,
              "park_xyz": [3.0, 3.0, 0.3], "park_step_m": 0.4}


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

    def contact_depth(u):
        """the deepest contact (m, <= 0) of the unit with anything but its own unit"""
        p = 0.0
        for k in range(d.ncon):
            c = d.contact[k]
            u1, u2 = unit_of.get(m.geom_bodyid[c.geom1]), unit_of.get(m.geom_bodyid[c.geom2])
            if (u1 == u) != (u2 == u):
                p = min(p, float(c.dist))
        return p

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
        rec = {"unit": u, "kind": mm["kind"]}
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
        pre = contact_depth(u)
        rec["pre_contact_mm"] = round(-pre * 1e3, 3)
        if pre < -0.0005:
            findings.append({"mate": mid, "item": "pre_insertion_blocked", "depth_mm": rec["pre_contact_mm"]})
        for _ in range(20):
            tick()
        e = np.cross(dn, [0, 0, 1.0]) if abs(dn[2]) < 0.9 else np.cross(dn, [1.0, 0, 0])
        e /= np.linalg.norm(e)
        pen, engaged = 0.0, None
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
            tick()
            pen = min(pen, contact_depth(u))
            if engaged is None and sm.state[mid] in ("ENGAGED", "HOLDING", "LOCKED", "LOCKED_OFF"):
                engaged = float(d.time)
            if s <= 0.0:
                break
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
                if ndp > 0.0002:
                    dp *= 0.0002 / ndp
                rv = Rotation.from_matrix(Tg[:3, :3] @ Tj[:3, :3].T).as_rotvec()
                nr = np.linalg.norm(rv)
                if nr > math.radians(0.05):
                    rv *= math.radians(0.05) / nr
                Tn = np.eye(4)
                Tn[:3, :3] = Rotation.from_rotvec(rv).as_matrix() @ Tj[:3, :3]
                Tn[:3, 3] = Tj[:3, 3] + dp
                set_jig(u, Tn)
            tick()
            if sm.state[mid] in ("LOCKED", "LOCKED_OFF"):
                break
        d.eq_active[jig_e[u]] = 0
        for _ in range(30):
            tick()
        st = sm.rec[mid]
        rec.update({"state": sm.state[mid], "engaged_t": engaged, "locked_t": st["t_s"], "penetration_mm": round(-pen * 1e3, 3),
                    "pos_err_mm": st["pos_err_mm"], "ang_err_deg": st["ang_err_deg"], "achieved": bool(st["achieved"])})
        if not st["achieved"]:
            ev = sm.evaluate(sm.by_id[mid])
            findings.append({"mate": mid, "item": "not_fastened", "state": sm.state[mid],
                             "last": {k: round(float(v), 5) for k, v in ev.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}})
        if -pen * 1e3 > L["max_penetration_mm"]:
            findings.append({"mate": mid, "item": "insertion_jams", "depth_mm": round(-pen * 1e3, 3)})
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
