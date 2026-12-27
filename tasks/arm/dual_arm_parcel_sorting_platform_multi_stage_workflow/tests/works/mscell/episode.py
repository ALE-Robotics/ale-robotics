"""One run of the assembly cell behind the camera-only API (`CellEpisode`).

The physics is `cell.KitCell`: the kit's base unit in the fixture, the loose units resting on the bench, two Pandas
(`left` and `right`; each Panda builds the arm on its side, either may help the other), the coupling state machine
(`coupling.py`). While the robot is built the drives of the first joints of each arm from the base hold the angle
they were fastened at (a PD hold within the drive's cap, `kitdata.CELL_STANDARD["power_hold"]`); the other joints are
unpowered and back-drive against their friction. The observation side: a top RGB-D camera over the bench and one
RGB-D camera on each Panda's hand, uncalibrated (mounts, intrinsics and optical distortion drawn per run), the noisy
flange F/T sensors, the Pandas' joint states; no unit poses, no mate events.

Per run the bench layout is drawn around the works' bench plan from the run seed (`layout.jitter_layout`); the run
seed comes from the caller's key (`draws.seed_from_key`). In the privileged mode with `oracle_nominal_layout` the
layout is the bench plan itself and `reference_assemble()` runs the privileged program the caller registered, inside
the cell, through the same control ticks and safety watch.

The end of a run (`finalize`): every mate's record (fastened, achieved at its design position), the safety events,
the budgets used.

A facility's run watches the simulation's state (`watch_state=True`, `build_episode`): the cell's model with the
simulator's own reset of a bad state switched off (`cell.no_autoreset`, unless `keep_simulator_reset`), the settle and
every tick checked after the simulator's steps and before the coupling's account (`cell.KitCell.check_state`). A state
that fails in a tick ends the run there (`done_reason` `simulation_failed`, `failed`): nothing of that tick enters the
account, the run's time stays the last good tick's (`run_time()`), the world is set back to that tick's state and
nothing steps it again (no stand check). A failed state inside the stand check after a run's end stops that check at its
last good tick (`stand_check` `cut`) and changes nothing of the run's end.
"""
import base64
import json
import math
import time

import numpy as np

__all__ = ["CellEpisode", "CELL_VERSION", "DEFAULT_CONFIG", "PUBLIC_METHODS", "PRIVILEGED_METHODS", "ROBOTS", "PANDAS", "BENCH_XY",
           "PARK_Q", "GRIPPER_PADS_M", "SETTLE_S", "WATCH_RECORD_S", "FAILED_END", "panda_keepouts"]

CELL_VERSION = "ms-assembly-cell/1.0.0"
PUBLIC_METHODS = ("describe", "get_state", "set_control", "command", "step", "get_camera", "finish")
PRIVILEGED_METHODS = ("get_state_privileged", "describe_privileged", "reference_assemble")
ROBOTS = {"left": "pl", "right": "pr"}           # the API's robot names -> the model's prefixes
CAMERAS = ("top", "wrist_left", "wrist_right")
PANDAS = [{"name": "pl", "pos": [-0.275, -0.476, 0.0], "yaw_deg": 60.0, "arm": "left"},
          {"name": "pr", "pos": [-0.275, 0.476, 0.0], "yaw_deg": -60.0, "arm": "right"}]
BENCH_XY = (1.6, 1.4)
# the Pandas' posture while they wait folded back (the cell's start posture)
PARK_Q = [0.0, -1.76, 0.0, -3.0, 0.0, 1.5, 0.785]
# the fingertip pads (width, height in m)
# the main pad of each finger (the given model's largest box shape of a finger: its face, along the hand's x and z)
GRIPPER_PADS_M = [0.017, 0.017]
# the simulated time the bench settles before a run's time starts (the Pandas folded back)
SETTLE_S = 1.5
# the safety watch keeps one record per pair of bodies and this many seconds while a link rests on something
WATCH_RECORD_S = 0.5
# the end of a run whose simulation state failed (not one of the inspection's judged ends)
FAILED_END = "simulation_failed"


class CellInternalError(RuntimeError):
    """an error of the cell's own code during a call (never the caller's request): answered `internal`"""


def panda_keepouts(half_m=0.13):
    """the bench boxes (x0, x1, y0, y1) around each Panda's base axis no unit may rest in"""
    return [(p["pos"][0] - half_m, p["pos"][0] + half_m, p["pos"][1] - half_m, p["pos"][1] + half_m) for p in PANDAS]

DEFAULT_CONFIG = {
    "sim_cap_s": 1800.0,
    "max_ticks_per_step": 500,
    "camera_budget_frames": 900,
    "bench_jitter": {"xy_m": 0.03, "yaw_deg": 30.0, "gap_m": 0.006},
    "fixture_jitter_m": 0.01,
    "oracle_nominal_layout": True,
    "agent_renderer": "filament",
    "safety": {"panda_force_N": 30.0, "part_speed_m_s": 3.0},
    "damage": {"part_force_N": 150.0, "ticks": 20},
    "held": {"force_N": 1.0, "ticks": 5},
    "drop": {"speed_m_s": 0.25, "watch_ticks": 50},
    "lost_z_m": -0.05,
    "info_layout": {
        "camera_draw": {"c_rel": 0.02, "f_rel": 0.03, "k1": [-0.08, 0.02], "k2": [-0.02, 0.02], "mount_ang_deg": 3.0, "mount_pos_m": 0.03,
                        "p": 0.001, "wrist_ang_deg": 1.0, "wrist_pos_m": 0.002},
        "cameras": {"top": {"depth": True, "eye": [-0.05, 0.0, 1.55], "hfov_deg": 70.0, "size": [1280, 960], "target": [-0.05, 0.0, 0.0],
                            "up": [0.0, 1.0, 0.0]},
                    "wrist": {"depth": True, "hfov_deg": 80.0, "offset_m": 0.05720137772977594, "size": [640, 480],
                              "tilt_deg": 16.921104305540013, "z_m": 0.041169104589646295}},
    },
    "photo": {},
}


def _deep_update(base, upd):
    for k, v in (upd or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _deep_update(base[k], v)
        else:
            base[k] = v
    return base


def _mat_quat(R):
    import mujoco
    q = np.zeros(4)
    mujoco.mju_mat2Quat(q, np.asarray(R, float).reshape(9))
    return q


class CellEpisode(object):
    """`kit_dir` = the kit, `panda_dir` = the Panda model, `bench_plan` = the works' bench plan ({"rest", "risers",
    optional "keepouts"}), `config` = updates of DEFAULT_CONFIG, `privileged_program(cell_physics, plan, log)` = the
    program `reference_assemble` runs (privileged mode only)."""

    def __init__(self, kit_dir, panda_dir, bench_plan, config=None, privileged=False, render=True, log=None, privileged_program=None,
                 watch_state=False, keep_simulator_reset=False):
        import mujoco
        from .cameras import PHOTO_CONFIG
        from .cell import load_kit
        from .kitdata import power_hold_table
        self.mujoco = mujoco
        self.kit_dir, self.panda_dir = kit_dir, panda_dir
        self.kit = load_kit(kit_dir)
        self.hold_gains = power_hold_table(self.kit)
        cfg = json.loads(json.dumps(DEFAULT_CONFIG))
        cfg["photo"] = json.loads(json.dumps(PHOTO_CONFIG))
        self.cfg = _deep_update(cfg, config or {})
        self.bench_plan = bench_plan
        self.privileged = bool(privileged)
        self.privileged_program = privileged_program
        self.render_enabled = bool(render)
        self.log = log or (lambda s: None)
        self.fa = None
        self.session = None
        self.done = True
        self._outlines = None
        # the state watch of a facility's run, and what it keeps: the last good tick's time and state
        self.watch_state = bool(watch_state)
        self.keep_simulator_reset = bool(keep_simulator_reset)
        self.failed = None
        self.t_run = 0.0
        self._good = None
        self.stand_state = None

    # ------------------------------------------------------------------ episode setup
    def reset(self, seed):
        from . import cameras as LI
        from .cell import KitCell, no_autoreset
        from .kitdata import CELL_STANDARD
        from .layout import jitter_layout, unit_outlines
        self._close_session()
        seed = int(seed)
        self.ep_seed = seed
        self.episode = LI.draw_episode(seed, self.cfg.get("info_layout"), strict=False)
        c = LI.merge_config(self.cfg.get("info_layout"))
        # each Panda's wrist camera is its own unit: its own mount error
        self.wrist_draw = {"left": self.episode["cameras"].get("wrist"),
                           "right": LI.draw_cameras((seed ^ 0x2B7E151628AED2A6) & ((1 << 63) - 1), c, strict=False).get("wrist")}
        if self.render_enabled and (self.episode["cameras"].get("top") is None or None in self.wrist_draw.values()):
            raise LI.MissingMount("the cell's config lacks a top or wrist camera mount")
        nominal = bool(self.privileged and self.cfg.get("oracle_nominal_layout", True))
        if self._outlines is None:
            self._outlines = unit_outlines(self.kit)
        bj = self.cfg["bench_jitter"]
        amp = 0.0 if nominal else 1.0
        keep = self.bench_plan.get("keepouts")
        keep = [tuple(float(v) for v in k) for k in keep] if keep else panda_keepouts()
        lay = jitter_layout(self.kit, self.bench_plan, seed, xy_m=amp * float(bj["xy_m"]), yaw_deg=amp * float(bj["yaw_deg"]),
                            gap_m=float(bj["gap_m"]), bench_xy=BENCH_XY, keepouts=keep, outlines=self._outlines)
        rng = np.random.default_rng([seed & 0xFFFFFFFF, (seed >> 32) & 0xFFFFFFFF, 0xF1C7])
        fj = 0.0 if nominal else float(self.cfg.get("fixture_jitter_m", CELL_STANDARD["fixture"]["jitter_m"]))
        fixture = {"xy": [float(rng.uniform(-fj, fj)), float(rng.uniform(-fj, fj))], "yaw_deg": float(CELL_STANDARD["fixture"]["yaw_deg"])}
        t0 = time.time()
        cell_cfg = {"pandas": PANDAS, "bench": {"size_xy": list(BENCH_XY)}}
        hook = no_autoreset if self.watch_state and not self.keep_simulator_reset else None
        self.fa = fa = KitCell(self.kit_dir, self.panda_dir, {"fixture": fixture, "parts": lay["parts"], "risers": lay["risers"]},
                               settle_s=SETTLE_S, config=cell_cfg, panda_q=PARK_Q, log=self.log, spec_hook=hook,
                               watch_state=self.watch_state)
        fa.recording = False
        self.log("[cell] kit cell built and settled in %.0f s (layout: %d tries)" % (time.time() - t0, lay["tries"]))
        self.model, self.data, self.sm = fa.m, fa.d, fa.sm
        self.layout = {"fixture": fixture, "parts": lay["parts"], "risers": lay["risers"], "draw": lay["draw"], "nominal": nominal}
        self.tick_s = fa.tick_s
        self._init_state(seed)
        if self.watch_state:
            # the last good tick's state (the simulator's integration state: a copy a tick)
            self._state_kind = int(self.mujoco.mjtState.mjSTATE_INTEGRATION)
            self._good = np.empty(self.mujoco.mj_stateSize(self.model, self._state_kind))
            self.mujoco.mj_getState(self.model, self.data, self._good, self._state_kind)
        raw = fa.tick_one
        self._raw_tick = raw

        def routed():
            self.physics_tick()
        fa.tick_one = routed          # every control tick goes through the watch, whoever drives it
        return {"ok": True}

    def _init_state(self, seed):
        m, fa = self.model, self.fa
        self.done = False
        self.done_reason = None
        self.failed = None
        self.stand_state = None
        self._good = None
        self.t_run = float(self.data.time)
        self.tick_count = 0
        self.events_log = []
        self.violations = []
        self._watch_last = {}            # {pair of bodies: the time of its last record as a link's press}
        self.illegal_calls = 0
        self.calls = {}
        self.step_calls = 0
        self.wall_used = 0.0
        self.frames_used = 0
        self.frames_by_camera = {n: 0 for n in CAMERAS}
        self.render_wall_s = 0.0
        self.renderer = None
        self.ctrls = {api: fa.ctrls[pn] for api, pn in ROBOTS.items()}
        pc = {p["name"]: p for p in fa.pandas}
        self.sensors = {api: (m.sensor(pc[pn]["force"]).id, m.sensor(pc[pn]["torque"]).id) for api, pn in ROBOTS.items()}
        self.wrench_bias = {}
        wn = self.episode["config"]["wrench_noise"]
        for i, api in enumerate(ROBOTS):
            r = np.random.default_rng([seed & 0xFFFFFFFF, (seed >> 32) & 0xFFFFFFFF, 0xB1A5 + i])
            self.wrench_bias[api] = np.array(list(r.uniform(-wn["bias_f_N"], wn["bias_f_N"], 3)) + list(r.uniform(-wn["bias_t_Nm"], wn["bias_t_Nm"], 3)))
        self._wrench_rng = np.random.default_rng([seed & 0xFFFFFFFF, (seed >> 32) & 0xFFFFFFFF, 0x3E17C4])
        # contact classes: 1 a Panda link (not a pad), 2 a pad, 4 a loose unit (or a riser), 5 the static environment
        self.geom_class = np.zeros(m.ngeom, dtype=np.int8)
        self.geom_owner = {}               # geom -> the Panda (API name) / the unit
        pg = fa.meta["pad_geoms"]
        pads = set(n for v in pg.values() for n in v) if isinstance(pg, dict) else set(pg)
        pn_of = {pn: api for api, pn in ROBOTS.items()}
        panda_of_body = {b: pn_of[pn] for pn, bs in fa.panda_bodies_of.items() for b in bs}
        loose_of = dict(fa.unit_of_body)
        risers = fa.riser_bodies
        self.base_unit = fa.base_unit
        for g in range(m.ngeom):
            if not (m.geom_contype[g] or m.geom_conaffinity[g]):
                continue
            b = int(m.geom_bodyid[g])
            nm = m.body(b).name
            if b in panda_of_body:
                self.geom_class[g] = 2 if m.geom(g).name in pads else 1
                self.geom_owner[g] = panda_of_body[b]
            elif b in loose_of and loose_of[b] in fa.loose:
                self.geom_class[g] = 4
                self.geom_owner[g] = loose_of[b]
            elif b in risers:
                self.geom_class[g] = 4
                self.geom_owner[g] = nm
            else:
                self.geom_class[g] = 5
                if loose_of.get(b) == self.base_unit:
                    self.geom_owner[g] = self.base_unit     # the base unit (the bench: no owner)
        self.part_vadr = {u: m.jnt_dofadr[m.joint("free_" + u).id] for u in fa.loose}
        self.part_qadr = {u: m.jnt_qposadr[m.joint("free_" + u).id] for u in fa.loose}
        self._f6 = np.zeros(6)
        self.held = {api: None for api in ROBOTS}
        self._held_cand = {api: (None, 0) for api in ROBOTS}
        self._drop_watch = {}
        self._lost, self._dropped = set(), set()
        self._part_hist = []
        self.dmg = {"max_link_force_N": 0.0, "max_pad_force_N": 0.0, "max_part_force_N": 0.0, "max_part_force_sustained_N": 0.0}
        # the PD hold of the joints powered while the robot is built: the hinge of each, its angle once fastened
        self.hold = {}
        self.powered = True
        self._hold_keys = {jn: jn for jn in self.sm.joint_info if jn in self.hold_gains}

    # ------------------------------------------------------------------ physics
    def _power_hold(self):
        m, d = self.model, self.data
        for jn, key in self._hold_keys.items():
            if jn not in self.sm.limits_set:
                continue
            j = self.sm.joint_info[jn]["hinge"]
            dof = m.jnt_dofadr[j]
            if jn not in self.hold:
                self.hold[jn] = float(d.qpos[m.jnt_qposadr[j]])
            if not self.powered:
                d.qfrc_applied[dof] = 0.0
                continue
            kp, kd, tmax = self.hold_gains[key]
            tau = kp * (self.hold[jn] - float(d.qpos[m.jnt_qposadr[j]])) - kd * float(d.qvel[dof])
            d.qfrc_applied[dof] = float(np.clip(tau, -tmax, tmax))

    def physics_tick(self, track=True):
        from .cell import SimulationFailed
        if self.done:
            return []
        n0 = len(self.sm.events)
        self._power_hold()
        try:
            self._raw_tick()
        except SimulationFailed as exc:
            self._state_failed(exc.what)
            return []
        self.tick_count += 1
        self.t_run = float(self.data.time)
        if self._good is not None:
            self.mujoco.mj_getState(self.model, self.data, self._good, self._state_kind)
        events = ["%s" % e for _t, e in self.sm.events[n0:]]
        events += self._watch(self.data)
        for e in events:
            self.events_log.append((float(self.data.time), e))
        if self.data.time >= float(self.cfg["sim_cap_s"]) - 1e-9:
            self._end("sim_cap")
        return events

    def run_time(self):
        """the run's simulated time: the data's clock while the state is good, the last good tick's after a failed one"""
        return float(self.data.time) if self.failed is None else float(self.t_run)

    def _restore_good(self):
        """the world set back to the last good tick's state (its derived quantities computed again; nothing steps)"""
        if self._good is not None:
            self.mujoco.mj_setState(self.model, self.data, self._good, self._state_kind)
            self.mujoco.mj_forward(self.model, self.data)

    def _state_failed(self, what):
        """the simulation's state failed in this tick: the run ends at the last good tick (its time, the coupling's
        account and the safety watch's records as they stood); the world goes back to that tick's state"""
        self.failed = {"what": str(what), "t_s": float(self.t_run), "ticks": int(self.tick_count)}
        self._restore_good()
        self.log("[cell] the simulation state failed (%s) after %.3f s of the run: the run ends" % (what, self.t_run))
        self._end(FAILED_END)

    def _watch(self, d):
        """safety: a Panda link other than its pads pressing on the bench, the fixture, a unit or the other Panda above
        `panda_force_N`; a unit faster than `part_speed_m_s`; a unit pressed on the environment or another unit above
        `part_force_N` for `ticks` consecutive ticks. Bookkeeping: held (both pads of a Panda on a unit), dropped, lost."""
        m = self.model
        events = []
        thr = float(self.cfg["safety"]["panda_force_N"])
        pads = {api: {} for api in ROBOTS}
        part_sum = {}
        for i in range(d.ncon):
            con = d.contact[i]
            g1, g2 = con.geom1, con.geom2
            c1, c2 = int(self.geom_class[g1]), int(self.geom_class[g2])
            if c1 == 0 and c2 == 0:
                continue
            self.mujoco.mj_contactForce(m, d, i, self._f6)
            fn = abs(float(self._f6[0]))
            for ca, ga, cb, gb in ((c1, g1, c2, g2), (c2, g2, c1, g1)):
                if ca == 1 and (cb in (4, 5) or (cb in (1, 2) and self.geom_owner.get(gb) != self.geom_owner.get(ga))):
                    self.dmg["max_link_force_N"] = max(self.dmg["max_link_force_N"], fn)
                    if fn > thr:
                        na, nb = m.body(m.geom_bodyid[ga]).name, m.body(m.geom_bodyid[gb]).name
                        what = "panda_contact:%s:%s:%.0fN" % (na, nb, fn)
                        pair = (min(na, nb), max(na, nb))
                        t_last = self._watch_last.get(pair)
                        if t_last is None or t_last < d.time - WATCH_RECORD_S:
                            self._watch_last[pair] = float(d.time)
                            self.violations.append({"t": float(d.time), "what": what, "force_N": fn})
                            events.append("safety:" + what)
                if ca == 2 and cb == 4:
                    self.dmg["max_pad_force_N"] = max(self.dmg["max_pad_force_N"], fn)
                    api, u = self.geom_owner[ga], self.geom_owner[gb]
                    side = "L" if "pad_left" in m.geom(ga).name else "R"
                    pads[api].setdefault(u, {"L": 0.0, "R": 0.0})[side] += fn
            if (c1 == 4 and c2 in (4, 5)) or (c2 == 4 and c1 in (4, 5)):
                gp, go = (g1, g2) if c1 == 4 else (g2, g1)
                if self._bolted(self.geom_owner[gp], self.geom_owner.get(go)):
                    continue                 # (two units joined at their interface: not a unit pressed on another)
                key = (self.geom_owner[gp], int(m.geom_bodyid[go]))
                part_sum[key] = part_sum.get(key, 0.0) + fn
        pm = max(part_sum.values()) if part_sum else 0.0
        if pm > float(self.cfg["damage"]["part_force_N"]):
            k_ = max(part_sum, key=part_sum.get)
            self._part_pair = "%s:%s" % (k_[0], m.body(k_[1]).name)
        self.dmg["max_part_force_N"] = max(self.dmg["max_part_force_N"], pm)
        ticks = int(self.cfg["damage"]["ticks"])
        self._part_hist.append(pm)
        if len(self._part_hist) > ticks:
            del self._part_hist[0]
        if len(self._part_hist) == ticks:
            sus = min(self._part_hist)
            self.dmg["max_part_force_sustained_N"] = max(self.dmg["max_part_force_sustained_N"], sus)
            if sus > float(self.cfg["damage"]["part_force_N"]) and not any(v["what"].startswith("part_force") and v["t"] > d.time - 1.0 for v in self.violations):
                self.violations.append({"t": float(d.time), "what": "part_force:%s:%.0fN" % (getattr(self, "_part_pair", "?"), sus), "force_N": sus})
                events.append("safety:part_force:%.0fN" % sus)
        # held / released per Panda
        hf, ht = float(self.cfg["held"]["force_N"]), int(self.cfg["held"]["ticks"])
        for api in ROBOTS:
            cand = None
            best = 0.0
            for u, f in pads[api].items():
                s = min(f["L"], f["R"])
                if s >= hf and s > best:
                    cand, best = u, s
            pc, n = self._held_cand[api]
            n = n + 1 if (cand is not None and cand == pc) else (1 if cand is not None else 0)
            self._held_cand[api] = (cand, n)
            new = cand if n >= ht else None
            if new != self.held[api]:
                if self.held[api] is not None and self.held[api] in self.part_vadr:
                    self._drop_watch[self.held[api]] = {"t0": self.tick_count, "vmax": 0.0}
                self.held[api] = new
        thr_v = float(self.cfg["safety"]["part_speed_m_s"])
        for u, va in self.part_vadr.items():
            v = float(np.linalg.norm(d.qvel[va:va + 3]))
            if v > thr_v and not any(x["what"].startswith("part_speed:" + u) for x in self.violations[-3:]):
                self.violations.append({"t": float(d.time), "what": "part_speed:%s:%.1fm/s" % (u, v), "speed": v})
                events.append("safety:part_speed:%s" % u)
            if float(d.qpos[self.part_qadr[u] + 2]) < float(self.cfg["lost_z_m"]) and u not in self._lost:
                self._lost.add(u)
            w = self._drop_watch.get(u)
            if w is not None:
                w["vmax"] = max(w["vmax"], v)
                if self.tick_count - w["t0"] >= int(self.cfg["drop"]["watch_ticks"]):
                    del self._drop_watch[u]
                    if w["vmax"] > float(self.cfg["drop"]["speed_m_s"]) and not any(self.sm.rec[mid]["fastened"] for mid in self.sm.rec
                                                                                 if self.fa.mates[mid]["unit"] == u):
                        self._dropped.add(u)
        return events

    def _bolted(self, a, b):
        """True when units a and b (or the base unit) are joined through mates fastened or on their feature"""
        if a is None or b is None:
            return False
        n = self.tick_count
        if getattr(self, "_groups_n", -1) != n:
            parent = {}

            def find(x):
                while parent.get(x, x) != x:
                    x = parent[x]
                return x
            for mid, r in self.sm.rec.items():
                # fastened, or on its feature (held by the cell: a unit pressed into its seat fights its carrier's pieces
                # with large contact forces while it goes from ENGAGED to LOCKED)
                if r["fastened"] or self.sm.state.get(mid) in ("ENGAGED", "HOLDING"):
                    mm = self.fa.mates[mid]
                    ua = self.fa.unit_of_body.get(self.model.body(mm["carrier"]).id, self.base_unit)
                    ra, rb = find(mm["unit"]), find(ua)
                    if ra != rb:
                        parent[ra] = rb
            self._groups = {x: find(x) for x in list(self.fa.loose) + [self.base_unit]}
            self._groups_n = n
        return a in self._groups and b in self._groups and self._groups[a] == self._groups[b]

    # ------------------------------------------------------------------ the API
    def _robot(self, robot):
        r = str(robot)
        if r not in ROBOTS:
            raise ValueError("robot must be one of %s" % ", ".join(ROBOTS))
        return r

    def describe(self):
        from .cell import CELL_CONFIG
        from .controller import CART_V_MAX, CART_W_MAX, GRIPPER_RATE_M_S, RATE_LIMIT_RAD_S
        from .wire import LIMITS as WIRE_LIMITS
        m = self.model
        cams = {}
        for n in CAMERAS:
            c = self.episode["config"]["cameras"]["top" if n == "top" else "wrist"]
            cams[n] = {"resolution": list(c["size"]), "rgb": True, "depth": bool(c.get("depth", True)), "nominal_hfov_deg": round(float(c["hfov_deg"])),
                       "mount": ("overhead, high above the middle of the bench, looking straight down at the whole bench" if n == "top" else
                                 "on the %s Panda's hand, a few centimetres off the flange axis, tilted towards the fingertips" % n.split("_")[1])}
        robots = {}
        for api, pn in ROBOTS.items():
            ct = self.ctrls[api]
            p = [x for x in PANDAS if x["name"] == pn][0]
            robots[api] = {"model": "7-DoF Panda (given model: panda/)", "base_pos": list(p["pos"]), "base_yaw_deg": float(p["yaw_deg"]),
                           "builds": "the %s arm" % api, "joints": ["%s/joint%d" % (pn, i + 1) for i in range(7)],
                           "joint_range": [[float(m.jnt_range[j][0]), float(m.jnt_range[j][1])] for j in ct.joints],
                           "home_q": [float(v) for v in ct.q_cmd], "tcp_offset_in_hand_m": [0.0, 0.0, 0.1034],
                           "gripper": {"max_width_m": ct.max_width, "rate_m_s": GRIPPER_RATE_M_S, "pad_size_m": list(GRIPPER_PADS_M),
                                       "force_model": "%g N/m x (object width - target width) / 4 per finger, capped at %g N per finger"
                                       % (CELL_CONFIG["gripper"]["kp"], CELL_CONFIG["gripper"]["max_force_N"] / 2)},
                           "gravity_compensated": True,
                           "ft_sensor": "6-axis at the hand flange (hand frame); noise ~0.3 N / 0.02 N m rms, an unknown per-episode bias up to 1 N / 0.05 N m"}
        return {
            "cell_version": CELL_VERSION, "units": {"length": "m", "angle": "rad", "quaternion": "wxyz"},
            "task": "assemble the robot of the kit on its base unit in the fixture: mount every loose unit at its design position",
            "robots": robots,
            "control": {"tick_s": self.tick_s, "joint_rate_limit_rad_s": RATE_LIMIT_RAD_S, "cartesian_speed_limit_m_s": CART_V_MAX,
                        "cartesian_angular_limit_rad_s": CART_W_MAX, "stiffness_scale_range": list(WIRE_LIMITS["stiffness_scale"]),
                        "modes": ["joint", "cartesian"], "per_robot": True},
            "cameras": cams, "camera_budget_frames": int(self.cfg["camera_budget_frames"]),
            "bench": {"size_xy_m": list(BENCH_XY), "top_z_m": 0.0,
                      "fixture": "the origin of the robot frame at about (0, 0) m (+-10 mm), the robot frame turned 180 deg about the vertical, %.3f m above the bench" % self._frame_z()},
            "budgets": {"sim_time_cap_s": float(self.cfg["sim_cap_s"]), "max_ticks_per_step": int(self.cfg["max_ticks_per_step"]),
                        "camera_frames": int(self.cfg["camera_budget_frames"])},
            "safety": {"panda_force_N": float(self.cfg["safety"]["panda_force_N"]), "part_speed_m_s": float(self.cfg["safety"]["part_speed_m_s"]),
                       "part_force_N": float(self.cfg["damage"]["part_force_N"]), "part_force_window_s": self.tick_s * int(self.cfg["damage"]["ticks"])},
        }

    def get_state(self):
        d = self.data
        out = {"sim_time": self.run_time(), "done": bool(self.done), "robots": {}}
        wn = self.episode["config"]["wrench_noise"]
        sig = np.array([wn["sigma_f_N"]] * 3 + [wn["sigma_t_Nm"]] * 3)
        for api, ct in self.ctrls.items():
            p, R = ct.tcp_actual()
            fs, ts = self.sensors[api]
            adr = self.model.sensor_adr
            w = np.array(list(d.sensordata[adr[fs]:adr[fs] + 3]) + list(d.sensordata[adr[ts]:adr[ts] + 3]))
            w = w + self.wrench_bias[api] + self._wrench_rng.normal(0.0, 1.0, 6) * sig
            out["robots"][api] = {"q": [float(v) for v in ct.q()], "dq": [float(v) for v in ct.dq()], "cmd_q": [float(v) for v in ct.q_cmd],
                                  "gripper_width": float(ct.width()), "tcp_pos": [float(v) for v in p], "tcp_quat": [float(v) for v in _mat_quat(R)],
                                  "wrench": [float(v) for v in w], "mode": ct.mode, "stiffness_scale": float(ct.stiffness_scale)}
        return out

    def set_control(self, robot="left", mode=None, stiffness_scale=None):
        """the robot's control mode and stiffness: only what the call gives changes (an absent one keeps the robot's
        current value)"""
        ct = self.ctrls[self._robot(robot)]
        if mode is not None:
            ct.set_mode(str(mode))
        if stiffness_scale is not None:
            ct.set_stiffness(float(stiffness_scale))
        return {"ok": True, "robot": str(robot), "mode": ct.mode, "stiffness_scale": float(ct.stiffness_scale)}

    def command(self, robot="left", q=None, tcp_pos=None, tcp_quat=None, width=None):
        from .wire import error
        if self.done:
            return error("episode_over")
        ct = self.ctrls[self._robot(robot)]
        if q is not None and ct.mode != "joint":
            return error("wrong_mode")
        if tcp_pos is not None or tcp_quat is not None:
            if ct.mode != "cartesian":
                return error("wrong_mode")
            if tcp_pos is None or tcp_quat is None:
                return error("pose_pair")
        if q is not None:
            ct.command_joint(q)
        if tcp_pos is not None:
            ct.command_cartesian(tcp_pos, tcp_quat)
        if width is not None:
            ct.command_width(width)
        return {"ok": True}

    def step(self, n_ticks=1):
        n = int(n_ticks)
        if n < 1:
            from .wire import error
            return error("bad_params")
        n = min(n, int(self.cfg["max_ticks_per_step"]))
        self.step_calls += 1
        ev = []
        for _ in range(n):
            if self.done:
                break
            ev += [e for e in self.physics_tick() if e.startswith("safety:")]
        if self.done:
            ev.append("episode_over")
        return {"sim_time": self.run_time(), "done": bool(self.done), "events": ev}

    def finish(self):
        self._end("finish")
        return {"ok": True, "sim_time": self.run_time()}

    def _end(self, reason):
        if not self.done:
            self.done = True
            self.done_reason = reason

    # ------------------------------------------------------------------ cameras
    def _close_session(self):
        if self.session is not None:
            try:
                self.session.close()
            except Exception:  # noqa: BLE001
                pass
        self.session = None

    def _session(self):
        if self.session is None:
            from .view import agent_render
            t = time.time()
            want = str(self.cfg.get("agent_renderer", "filament"))
            ok, why = agent_render.available() if want == "filament" else (False, "configured")
            if want == "filament" and not ok:
                raise RuntimeError("agent renderer filament unavailable: %s" % why)
            self.session = agent_render.open_session(self, filament=ok)
            self.renderer = "filament" if ok else "mujoco"
            self.render_wall_s += time.time() - t
            self.log("[cell] %s render session opened in %.1f s" % (self.renderer, time.time() - t))
        return self.session

    def camera_spec(self, name):
        from .view.render.spec import CameraSpec
        if name == "top":
            c = self.episode["cameras"]["top"]
            W = np.asarray(c["world_T_cam"], float)
        else:
            api = name.split("_")[1]
            c = self.wrist_draw[api]
            b = self.model.body(ROBOTS[api] + "/hand").id
            T = np.eye(4)
            T[:3, :3] = self.data.xmat[b].reshape(3, 3)
            T[:3, 3] = self.data.xpos[b]
            W = T @ np.asarray(c["hand_T_cam"], float)
        intr = c["intrinsics"]
        return CameraSpec(name=name, width=intr["width"], height=intr["height"], fx=intr["fx"], fy=intr["fy"], cx=intr["cx"], cy=intr["cy"],
                          world_T_cam=W.tolist(), k1=intr["k1"], k2=intr["k2"], p1=intr["p1"], p2=intr["p2"])

    def photo_spec(self, name):
        """the photo pipeline (noise, blur, vignetting, colour jitter, the depth sensor); the colour jitter drawn once per
        camera unit and episode, the sensor noise per frame"""
        from .view.render.spec import BlurSpec, ColourJitterSpec, DepthSensorSpec, NoiseSpec, PhotoSpec, derive_seed
        ph = self.cfg["photo"]
        dk = dict(ph["depth_common"])
        dk.update(ph["depth_near"] if name.startswith("wrist") else ph["depth_fixed"])
        sensor = DepthSensorSpec(unit_seed=derive_seed(self.ep_seed, "depth_unit", name), **dk)
        cj = dict(ph["jitter"])
        return PhotoSpec(noise=NoiseSpec(**ph["noise"]), blur=BlurSpec(defocus_px=float(ph["defocus_px"])), vignetting=float(ph["vignetting"]),
                         colour_jitter=ColourJitterSpec(seed=derive_seed(self.ep_seed, "colour_unit", name), **cj), image_format="png",
                         depth_sensor=sensor, png_compress_level=int(ph.get("png_compress_level", 1)))

    def get_camera(self, name="top", depth=True, encoding="png"):
        from .view.render.spec import derive_seed
        from .wire import error
        name = str(name)
        if name not in CAMERAS:
            return error("bad_params")
        if not self.render_enabled:
            return error("camera_unavailable")
        if self.frames_used >= int(self.cfg["camera_budget_frames"]):
            return error("camera_budget")
        # a frame is charged when it was rendered: a renderer that fails (its session or the frame) charges nothing and
        # is an error of the cell's own (it raises; the works answer `internal`)
        k = self.frames_used
        t = time.time()
        try:
            s = self._session()
            s.sync_from(self.model, self.data)
            outputs = ("rgb", "sensor_depth") if depth else ("rgb",)
            r = s.render([self.camera_spec(name)], photo=self.photo_spec(name), seed=derive_seed(self.ep_seed, "frame", k), outputs=outputs)
            v = r.agent_view()
        except Exception as e:
            self.log("[cell] %s frame %d not rendered: %r" % (name, k, e))
            self.render_wall_s += time.time() - t
            raise CellInternalError("camera %s: the frame was not rendered" % name)
        self.frames_used += 1
        self.frames_by_camera[name] += 1
        out = {"ok": True, "camera": name, "frame_index": int(k), "width": int(v["rgb"][0].shape[1]), "height": int(v["rgb"][0].shape[0])}
        if str(encoding) == "zlib":
            # the same pixels, raw and zlib-compressed (decoded with numpy alone)
            import zlib
            out["format"] = "zlib"
            out["rgb_zlib_b64"] = base64.b64encode(zlib.compress(np.ascontiguousarray(v["rgb"][0], np.uint8).tobytes(), 1)).decode("ascii")
            if depth:
                m_ = np.asarray(v["sensor_depth"][0], float)          # metres (NaN: no reading) -> the PNG's mm counts
                sd = np.ascontiguousarray(np.clip(np.where(np.isfinite(m_), np.round(m_ / 0.001), 0), 0, 65535), "<u2")
                out["sensor_depth_u16_mm_zlib_b64"] = base64.b64encode(zlib.compress(sd.tobytes(), 1)).decode("ascii")
        else:
            out["format"] = "png"
            out["rgb_png_b64"] = base64.b64encode(v["encoded"][0]).decode("ascii")
            if depth:
                out["sensor_depth_u16_mm_b64"] = base64.b64encode(v["sensor_depth_encoded"][0]).decode("ascii")
        if depth:
            out["depth_unit_m"] = 0.001
            out["depth_invalid_value"] = 0
        self.render_wall_s += time.time() - t
        return out

    def _frame_z(self):
        from .kitdata import frame_above_bench_m
        return frame_above_bench_m(self.kit)

    # ------------------------------------------------------------------ privileged
    def describe_privileged(self):
        out = {"layout": self.layout, "mates": list(self.kit["mates"]), "states": dict(self.sm.state), "score": self.sm.score()}
        return json.loads(json.dumps(out, default=lambda x: x.tolist() if hasattr(x, "tolist") else str(x)))

    def get_state_privileged(self):
        """the truth: every loose unit's pose, every mate's state and its live target (the pose of the mate's unit at
        the design position on its carrier as the carrier is now, and the insertion direction in the world)"""
        d = self.data
        parts = {u: {"pos": [float(v) for v in d.xpos[self.model.body(u).id]], "quat": [float(v) for v in d.xquat[self.model.body(u).id]]}
                 for u in self.fa.loose}
        targets = {}
        for mid, mm in self.fa.mates.items():
            T = self.fa.live_target(mid)["T"]
            ins = self.fa.body_T(mm["carrier"])[:3, :3] @ np.asarray(mm.get("insertion_in_carrier") or [0.0, 0.0, -1.0], float)
            ins = ins / max(float(np.linalg.norm(ins)), 1e-12)
            targets[mid] = {"unit": mm["unit"], "pos": [float(v) for v in T[:3, 3]], "quat": [float(v) for v in _mat_quat(T[:3, :3])],
                            "insertion": [float(v) for v in ins]}
        return {"sim_time": float(d.time), "parts": parts, "states": dict(self.sm.state), "score": self.sm.score(), "targets": targets,
                "fixture": dict(self.layout["fixture"])}

    def reference_assemble(self):
        """the registered privileged program on this run (privileged mode only), through the cell's own ticks"""
        if self.privileged_program is None:
            return {"error": "no privileged program"}
        report = self.privileged_program(self.fa, self.bench_plan, self.log) or {}
        return {"ok": True, "score": float(self.sm.score()), "placed_by_panda": int(report.get("placed_by_panda", 0)),
                "unplanned_contacts": int(report.get("unplanned_contacts_total", 0))}

    # ------------------------------------------------------------------ dispatch
    def handle(self, method, params):
        """one call of the wire: its parameters checked first (`wire.check_params`); a bad one is answered with an
        error code and a fixed text"""
        from .wire import check_params, error
        if not isinstance(method, str):
            return error("bad_request")
        if method in PRIVILEGED_METHODS:
            self.calls[method] = self.calls.get(method, 0) + 1
            if not self.privileged:
                self.illegal_calls += 1
                return error("forbidden")
            return check_params(method, params) or getattr(self, method)()
        if method not in PUBLIC_METHODS:
            self.illegal_calls += 1
            return error("forbidden")
        self.calls[method] = self.calls.get(method, 0) + 1
        bad = check_params(method, params)
        if bad:
            return bad
        # the parameters are checked: an exception from here on is the cell's own (it propagates; the works answer
        # `internal` and count it)
        return getattr(self, method)(**(params or {}))

    # ------------------------------------------------------------------ end of episode
    def stand_check(self, seconds=3.0):
        """the drives off, the robot left to stand: the change of every fastened joint (deg). A failed state on the
        way stops it at its last good tick (`stand_state` {"state": "cut", "what", "after_s", "of_s"}); the world then
        goes back to the run's last good tick"""
        from .cell import SimulationFailed
        m, d = self.model, self.data
        qa = {jn: m.jnt_qposadr[self.sm.joint_info[jn]["hinge"]] for jn in self.sm.limits_set}
        q0 = {jn: float(d.qpos[a]) for jn, a in qa.items()}
        q_last = dict(q0)
        self.powered = False
        self.stand_state = None
        done, self.done = self.done, False
        for i in range(int(round(seconds / self.tick_s))):
            self._power_hold()
            try:
                self._raw_tick()
            except SimulationFailed as exc:
                self.stand_state = {"state": "cut", "what": exc.what, "after_s": round(i * self.tick_s, 6), "of_s": float(seconds)}
                self._restore_good()
                break
            if self.watch_state:
                q_last = {jn: float(d.qpos[a]) for jn, a in qa.items()}
        self.done = done
        if self.stand_state is not None:
            return {jn: round(math.degrees(q_last[jn] - q0[jn]), 3) for jn in qa}
        return {jn: round(math.degrees(float(d.qpos[qa[jn]]) - q0[jn]), 3) for jn in qa}

    def finalize(self, functional_rng=None, run_functional_check=False):
        self._close_session()
        if not self.done:
            self._end("solve_returned")
        rec = self.sm.record()
        states = dict(self.sm.state)          # the states the inspection sees (before the stand check below)
        t_end = self.run_time()
        weights = {r["id"]: float(r["weight"]) for r in rec}
        W = sum(weights.values())
        achieved = sum(weights[r["id"]] for r in rec if r["achieved"])
        if self.failed is None:
            stand = self.stand_check()
        else:
            # the run's state failed: nothing steps its world again
            stand, self.stand_state = {}, {"state": "not_run", "what": FAILED_END}
        out = {
            "cell_version": CELL_VERSION, "seed": int(self.ep_seed), "done_reason": self.done_reason,
            "sim_time_s": t_end, "ticks": int(self.tick_count),
            "mates": rec, "states": states, "weights": weights, "stage_score": achieved / W if W else 0.0,
            "n_achieved": int(sum(1 for r in rec if r["achieved"])), "n_fastened": int(sum(1 for r in rec if r["fastened"])),
            "n_mates": len(rec), "all_mates": bool(all(r["achieved"] for r in rec)),
            "violations": list(self.violations), "safety_ok": len(self.violations) == 0,
            "illegal_call_count": int(self.illegal_calls), "calls": dict(self.calls), "step_calls": int(self.step_calls),
            "lost_parts": sorted(self._lost), "dropped_parts": sorted(self._dropped),
            "events": [[t, e] for t, e in self.events_log][-400:], "coupling_events": [list(e) for e in self.sm.events],
            "layout": self.layout, "damage": dict(self.dmg), "stand_after_power_off_deg": stand,
            "camera_frames": dict(self.frames_by_camera), "camera_frames_total": int(self.frames_used),
            "render_wall_s": float(self.render_wall_s), "renderer": self.renderer, "privileged_mode": bool(self.privileged),
        }
        if self.stand_state is not None:
            out["stand_check"] = dict(self.stand_state)
        if self.failed is not None:
            out["failed"] = dict(self.failed)
        return out
