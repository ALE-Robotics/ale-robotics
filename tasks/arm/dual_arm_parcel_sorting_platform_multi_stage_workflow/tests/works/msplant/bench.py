"""The works' test bench: the as-built robot on its stand, its drives, a tool tracker and a clip-on check weight.

`Bench(bundle_dir, key, stage_key)` serves the bench's calls through `handle(method, params)` (one JSON object in,
one out; the facility and the socket server call it). The world advances only inside `step`.

Calls
  describe()                      the stand, the robot's public facts, the instruments, the budgets
  get_state()                     time, every module's reading (position, speed, torque figure, status), weights,
                                  the end effectors' commands, budgets used
  step({"frames": {joint: {"p", "v", "kp", "kd", "t"}}, "n": ticks, "grip": {arm: command}})
                                  send frames (a joint left out keeps its last frame) and, optionally, end-effector
                                  commands (0 open .. 1 closed), then advance n ticks of 20 ms (1 <= n <= 50);
                                  returns the state and the events of the ticks
  measure_tool({"arm"})           one tracker reading of the arm's tool site: position and orientation in R, with
                                  the tracker's stated noise (counted against the reading budget)
  attach_weight({"arm", "on"})    clip the check weight on (on true) or off the arm's tool (counted as WEIGHT_SWAP_S of
                                  bench time)
  home()                          the works return the robot to its park posture with every module off and
                                  protections reset (counted as HOME_S of bench time)
  acceptance_start(), next_job(), job_report({"job", "decline"}), acceptance_finish()
                                  the acceptance run of the control stage (gate05.Acceptance)

Readings are the modules' own: position and speed in each module's own sense and from its own encoder zero; the
torque figure is the drive's own (what it commands after its clamp), with the drive's noise. Fields are coded in the
module's frame bits over its register ranges.

Budgets are per stage (BUDGETS: simulated bench time, tracker readings, calls), never wall-clock time. `save()` writes
everything the bench holds (budgets, counts, the robot's state, the noise streams' positions, the grip commands) to its
state file atomically; a bench made on the same state file goes on from there (a facility restart).

Events (in a step's reply): "protection" (a module tripped: it delivers no torque until home), "self_contact" (two
links of the robot touching), "stop" (a joint hit a hard stop). On the development bench the robot goes on; in an
acceptance run any of them ends the run.
"""
import json
import math
import os
import time

import numpy as np

from .keyed import Stream
from .plant import GRIP_DEFAULT, Plant, WEIGHT

BUDGETS = {
    "robot-description": {"bench_s": 7200.0, "tracker_readings": 3000, "calls": 400000},
    "control": {"bench_s": 3600.0, "tracker_readings": 400, "calls": 400000},
}
TRACKER = {"pos_sigma_m": 0.0001, "ang_sigma_deg": 0.02}
TORQUE_NOISE_FRAC_TMAX = 0.002
MAX_TICKS = 50
HOME_S = 10.0
WEIGHT_SWAP_S = 5.0
RECORD_EVERY = 200
STATE_FORMAT = "ms-bench-state/2"
PARAMS = {"describe": set(), "get_state": set(), "step": {"frames", "n", "grip"}, "measure_tool": {"arm"},
          "attach_weight": {"arm", "on"}, "home": set(), "acceptance_start": set(), "next_job": set(),
          "job_report": {"job", "decline"}, "acceptance_finish": set()}


class BenchError(Exception):
    def __init__(self, code, detail=""):
        Exception.__init__(self, code)
        self.code, self.detail = code, detail


def _rotvec_noise(st, sigma):
    v = np.array([st.normal_like() * sigma for _ in range(3)])
    a = float(np.linalg.norm(v))
    if a < 1e-15:
        return np.eye(3)
    from .geom import rot_axis
    return rot_axis(v / a, a)


def _atomic_json(path, obj, sync=False):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, sort_keys=True, allow_nan=False)
        if sync:
            f.flush()
            os.fsync(f.fileno())
    os.replace(tmp, path)


class Bench:
    def __init__(self, bundle_dir, key, stage_key="robot-description", record_path=None, acceptance=None,
                 budgets=None, acceptance_factory=None, state_path=None):
        """acceptance: an Acceptance for this bench; or acceptance_factory() -> a fresh Acceptance, made at every
        acceptance_start after the previous run has finished (one per attempt). state_path: the bench's state file
        (restored when it exists)."""
        self.plant = Plant(bundle_dir)
        self.rj = self.plant.rj
        self.budgets = budgets or BUDGETS
        self.stage_key = stage_key
        self.used_by_stage = {k: {"bench_s": 0.0, "tracker_readings": 0, "calls": 0} for k in self.budgets}
        self.counts = {}
        self.events = []
        self.record_path = record_path
        self.state_path = state_path
        self._torque_noise = Stream(key, "bench/torque-noise")
        self._tracker = Stream(key, "bench/tracker")
        d = self.plant.drive
        self.tnoise_sigma = TORQUE_NOISE_FRAC_TMAX * d.TM
        self.grip = {s: float(self.plant.grip_cmd[s]) for s in self.rj["arms"]}
        self.acceptance = acceptance
        self.acceptance_factory = acceptance_factory
        self.runs = []
        if acceptance is not None:
            acceptance.attach(self)
        self._since_record = 0
        self.restored = False
        if state_path and os.path.isfile(state_path):
            self._restore(state_path)

    # ------------------------------------------------------------------ state
    @property
    def budget(self):
        return self.budgets.get(self.stage_key, self.budgets["robot-description"])

    @property
    def used(self):
        return self.used_by_stage.setdefault(self.stage_key, {"bench_s": 0.0, "tracker_readings": 0, "calls": 0})

    def state(self):
        run = self.acceptance if self.in_acceptance() else None
        return {"format": STATE_FORMAT, "stage": self.stage_key, "used": self.used_by_stage, "counts": self.counts,
                "plant": self.plant.state(), "streams": {"torque": self._torque_noise.position(),
                                                         "tracker": self._tracker.position()},
                "grip": self.grip, "runs": self.runs[-20:], "events": self.events[-200:],
                "run_in_progress": run is not None, "run_weights": run.weights_placed() if run is not None else []}

    def save(self):
        if self.state_path:
            _atomic_json(self.state_path, self.state())

    def _restore(self, path):
        with open(path, "r", encoding="utf-8") as f:
            st = json.load(f)
        if st.get("format") != STATE_FORMAT:
            raise ValueError("the bench's state file is not %s" % STATE_FORMAT)
        self.used_by_stage.update({k: dict(v) for k, v in st["used"].items()})
        self.counts = dict(st.get("counts") or {})
        self.plant.set_state(st["plant"])
        self._torque_noise.seek(st["streams"]["torque"])
        self._tracker.seek(st["streams"]["tracker"])
        self.grip = {s: float(v) for s, v in (st.get("grip") or {}).items() if s in self.grip} or self.grip
        for s, g in self.grip.items():
            self.plant.set_grip(s, g)
        self.runs = list(st.get("runs") or [])
        self.events = list(st.get("events") or [])
        for side in st.get("run_weights") or []:
            if side in self.grip:          # a run in progress is void after a restart: the works take its weight off
                self.plant.set_weight(side, False)
        self.restored = True

    # ------------------------------------------------------------------ dispatch
    def handle(self, method, params=None):
        if params is None:
            params = {}
        if not isinstance(method, str) or not isinstance(params, dict):
            return {"error": "bad_params", "detail": "a request is a method name and an object of parameters"}
        fn = {"describe": self.describe, "get_state": self.get_state, "step": self.step,
              "measure_tool": self.measure_tool, "attach_weight": self.attach_weight, "home": self.home,
              "acceptance_start": self._acc("start"), "next_job": self._acc("next_job"),
              "job_report": self._acc("job_report"), "acceptance_finish": self._acc("finish")}.get(method)
        self.used["calls"] += 1
        if fn is None:
            self.counts["forbidden"] = self.counts.get("forbidden", 0) + 1
            return {"error": "forbidden", "detail": "unknown method"}
        self.counts[method] = self.counts.get(method, 0) + 1
        if self.used["calls"] > self.budget["calls"]:
            return {"error": "budget_exhausted", "detail": "calls"}
        bad = sorted(k for k in params if k not in PARAMS[method])
        if bad:
            return {"error": "bad_params", "detail": "%s takes %s" % (method, sorted(PARAMS[method]) or "no parameters")}
        acc = self.acceptance if self.in_acceptance() else None
        t0 = time.monotonic()
        try:
            out = fn(params)
        except BenchError as exc:
            out = {"error": exc.code, "detail": exc.detail}
        if acc is not None:
            acc.add_busy(time.monotonic() - t0)
            if acc.running and acc.check_limits():
                if isinstance(out, dict) and "error" not in out:
                    out = dict(out, run_ended=acc.run_end or "works_fault")
        self._since_record += 1
        if method != "step" or self._since_record >= RECORD_EVERY:
            self.write_record()
        self.save()
        return out

    def _acc(self, name):
        def call(params):
            if name == "start" and self.acceptance_factory is not None and \
                    (self.acceptance is None or self.acceptance.finished):
                if self.acceptance is not None:
                    self.runs.append(self.acceptance.record())
                self.acceptance = self.acceptance_factory()
                self.acceptance.attach(self)
            if self.acceptance is None:
                raise BenchError("forbidden", "no acceptance run on this bench")
            return getattr(self.acceptance, name)(params)
        return call

    def in_acceptance(self):
        return self.acceptance is not None and self.acceptance.running

    # ------------------------------------------------------------------ calls
    def set_stage(self, stage_key):
        """Switch the bench to another stage's budgets (the robot stays as it is; each stage counts its own)."""
        self.stage_key = stage_key

    def describe(self, params=None):
        rj = self.rj
        joints = {}
        for j in rj["joint_order"]:
            v = rj["joints"][j]
            regs, bits = v["registers"], v["bits"]
            joints[j] = {"arm": v["arm"], "index": v["index"], "module": v["module"], "link": v["link"],
                         "range_rad": v["range_rad"], "peak_torque_Nm": v["peak_torque_Nm"],
                         "rated_torque_Nm": v["rated_torque_Nm"], "no_load_speed_rad_s": v["no_load_speed_rad_s"],
                         "speed_limit_rad_s": v["no_load_speed_rad_s"],
                         "frame": {k: [regs[k][0], regs[k][1], int(bits[k])] for k in ("p", "v", "t", "kp", "kd")},
                         "envelope_rad_s_Nm": v["envelope_rad_s_Nm"], "protection": v["protection"]}
        return {
            "stand": "the robot's base unit bolted to the bench's stand; frame R is the robot frame; nothing else in reach",
            "tick_s": rj["tick_s"], "max_ticks_per_step": MAX_TICKS,
            "arms": {s: {"joints": a["joints"], "tool_site": a["tool_site"],
                         "end_effector": {"module": a["end_effector"]["module"],
                                          "command": a["end_effector"].get("command") or "grip: 0 open .. 1 closed",
                                          "grip_at_start": GRIP_DEFAULT,
                                          "fingers_modelled": bool(a["end_effector"]["actuator"])}}
                     for s, a in rj["arms"].items()},
            "links": [{"name": L["name"], "joint": L["joint"], "parent": L["parent"]} for L in rj["links"]],
            "joints": joints,
            "drive_law": "each module evaluates u = clamp(kp (p - pos) + kd (v - vel) + t) at the physics rate, the "
                         "clamp being its speed-torque envelope (never above the peak), "
                         "on the last frame it received and reports u as its torque figure; a module that has received "
                         "no frame since home delivers no torque",
            "protection": {"thermal": "the drive's winding estimate h follows dh/dt = ((u / rated)^2 - h) / tau and "
                                      "trips at the module's trip level (the rated torque is the continuous rating)",
                           "per_module": "joints.<joint>.protection (from the catalogue)",
                           "envelope": "u is limited by the module's speed-torque envelope (joints.<joint>.envelope_rad_s_Nm)"},
            "tracker": {"what": "pose of the arm's tool site in R", "pos_sigma_m": TRACKER["pos_sigma_m"],
                        "ang_sigma_deg": TRACKER["ang_sigma_deg"]},
            "check_weight": {"mass_kg": WEIGHT["mass_kg"], "centre": "on the tool site's +z axis, %.3f m beyond the "
                             "tool point" % WEIGHT["offset_m"]},
            "torque_figure_noise_sigma_Nm": {j: float(s) for j, s in zip(rj["joint_order"], self.tnoise_sigma)},
            "budgets": {k: dict(v) for k, v in self.budgets.items()}, "home_s": HOME_S, "weight_swap_s": WEIGHT_SWAP_S,
            "stage": self.stage_key,
        }

    def _state(self):
        p = self.plant
        d = p.drive
        pos = d.read_position(p.data)
        vel = d.read_speed(p.data)
        noise = np.array([self._torque_noise.normal_like() for _ in range(d.n)]) * self.tnoise_sigma
        tau = d.read_torque(noise)
        st = {}
        for i, j in enumerate(p.joints):
            status = "tripped" if d.tripped[i] else ("on" if d.enabled[i] else "off")
            st[j] = {"pos": float(pos[i]), "vel": float(vel[i]), "tau": float(tau[i]), "status": status}
        return {"t_s": round(p.time_s(), 6), "joints": st, "weights": dict(p.weight_on), "grip": dict(self.grip),
                "stage": self.stage_key,
                "budget_used": {"bench_s": round(self.used["bench_s"], 6),
                                "tracker_readings": self.used["tracker_readings"], "calls": self.used["calls"]}}

    def get_state(self, params=None):
        return self._state()

    def _charge_time(self, s):
        if self.used["bench_s"] + s > self.budget["bench_s"] + 1e-9:
            raise BenchError("budget_exhausted", "bench time")
        self.used["bench_s"] += s

    def step(self, params):
        n = params.get("n", 1)
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= MAX_TICKS:
            raise BenchError("bad_params", "n is an integer from 1 to %d" % MAX_TICKS)
        frames = params.get("frames") or {}
        if not isinstance(frames, dict):
            raise BenchError("bad_params", "frames maps joint names to frames")
        clean = {}
        if len(frames) > len(self.plant.joints):
            raise BenchError("bad_params", "frames maps joint names to frames")
        for j, fr in frames.items():
            if not isinstance(j, str) or j not in self.plant.joints:
                raise BenchError("bad_params", "unknown joint %r" % (str(j)[:40],))
            if not isinstance(fr, dict) or set(fr) - {"p", "v", "kp", "kd", "t"}:
                raise BenchError("bad_params", "a frame is {p, v, kp, kd, t}")
            vals = {}
            for k, v in fr.items():
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                    raise BenchError("bad_params", "frame fields are finite numbers")
                vals[k] = float(v)
            clean[j] = vals
        grip = params.get("grip") or {}
        if not isinstance(grip, dict):
            raise BenchError("bad_params", "grip maps arms to a command from 0 (open) to 1 (closed)")
        gclean = {}
        for s, v in grip.items():
            if not isinstance(s, str) or s not in self.grip or isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise BenchError("bad_params", "grip maps arms to a finite command from 0 (open) to 1 (closed)")
            gclean[s] = min(1.0, max(0.0, float(v)))
        charged = not self.in_acceptance()
        if charged and self.used["bench_s"] + n * self.rj["tick_s"] > self.budget["bench_s"] + 1e-9:
            raise BenchError("budget_exhausted", "bench time")
        self.plant.drive.set_frames(clean)
        self.grip.update(gclean)
        for s, g in gclean.items():
            self.plant.set_grip(s, g)
        acc = self.acceptance if self.in_acceptance() else None
        t0 = self.plant.t_steps
        ev = self.plant.step_ticks(n, watch=True, on_tick=(acc.on_tick if acc else None))
        ran = (self.plant.t_steps - t0) // self.plant.tick_steps
        if charged:
            self.used["bench_s"] += ran * self.rj["tick_s"]
        if acc:
            acc.after_step()
        out = self._state()
        if ev:
            kinds = sorted(set(e["kind"] for e in ev))
            self.events.append({"t_s": ev[0]["t_s"], "kinds": kinds})
            out["events"] = [{"kind": e["kind"], "t_s": e["t_s"],
                              "joints": e["detail"] if e["kind"] in ("protection", "stop") else None} for e in ev[:8]]
            if acc:
                acc.on_event(ev)
        if acc:
            out["job"] = acc.job_status()
        return out

    def measure_tool(self, params):
        if self.in_acceptance():
            raise BenchError("forbidden", "the tracker is not available during an acceptance run")
        side = params.get("arm")
        if not isinstance(side, str) or side not in self.plant.site:
            raise BenchError("bad_params", "arm is one of %s" % sorted(self.plant.site))
        if self.used["tracker_readings"] >= self.budget["tracker_readings"]:
            raise BenchError("budget_exhausted", "tracker readings")
        self.used["tracker_readings"] += 1
        T = self.plant.tool_pose(side)
        st = self._tracker
        p = T[:3, 3] + np.array([st.normal_like() for _ in range(3)]) * TRACKER["pos_sigma_m"]
        R = _rotvec_noise(st, math.radians(TRACKER["ang_sigma_deg"])) @ T[:3, :3]
        from .geom import quat_from_R
        return {"arm": side, "t_s": round(self.plant.time_s(), 6), "pos": [float(x) for x in p],
                "quat": [float(x) for x in quat_from_R(R)]}

    def attach_weight(self, params):
        if self.in_acceptance():
            raise BenchError("forbidden", "the works place the weight during an acceptance run")
        side = params.get("arm")
        on = params.get("on")
        if not isinstance(side, str) or side not in self.plant.site or not isinstance(on, bool):
            raise BenchError("bad_params", "{arm, on: bool}")
        self._charge_time(WEIGHT_SWAP_S)
        self.plant.set_weight(side, on)
        return {"arm": side, "on": on}

    def home(self, params=None):
        if self.in_acceptance():
            raise BenchError("forbidden", "no homing during an acceptance run")
        self._charge_time(HOME_S)
        for s in self.grip:                 # the works close the end effectors too (the command at the start)
            self.grip[s] = GRIP_DEFAULT
            self.plant.set_grip(s, GRIP_DEFAULT)
        self.plant.reset_park(cool_s=HOME_S)
        return self._state()

    # ------------------------------------------------------------------ record
    def record(self):
        return {"format": "ms-bench-record/2", "stage": self.stage_key, "t_s": round(self.plant.time_s(), 6),
                "used": {k: dict(v) for k, v in self.used_by_stage.items()},
                "budget": {k: dict(v) for k, v in self.budgets.items()}, "counts": dict(self.counts),
                "events": self.events[-200:], "n_events": len(self.events), "restored": self.restored,
                "acceptance": self.acceptance.record() if self.acceptance is not None else None,
                "earlier_runs": self.runs}

    def write_record(self):
        self._since_record = 0
        if not self.record_path:
            return
        _atomic_json(self.record_path, self.record(), sync=True)
