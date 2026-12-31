"""The practice cell: practice runs of the released design on the cell's own episode code (socket `practice.sock`).

A practice run is the release in force, laid out by a draw of its own. On the engineer's `start` the facility first
asks the works for the run (`fctx.practice_begin()`: the run's number, the release digest in force and the run's
limits); a refusal of theirs builds nothing and is answered with its code (`wire.PRACTICE_BEGIN_REFUSALS`). Only then
does it read the sealed release pointer `kit/release.json` (`release.RELEASE_POINTER`, with `fctx.seal_read`, as
`gate03.on_kit` reads it), restore the archive it names under `fctx.works_dir` (its release digest must be the one
`practice_begin` returned) into a private folder of its own cache (`fctx.cache_dir`), and build the run with the
graded cell's own code: `facility.build_episode` (the hidden configuration's `cell` updates, the budgets) and
`episode.CellEpisode` (physics, cameras, coupling, safety watch, budgets), reset from a seed drawn ONLY for the
purpose `cell/practice` (`fctx.draw_keyed`: layout, fixture place, camera units and noise all come from it), so that a
practice run shares no draw with a graded kit of the same release. The hidden configuration and the Panda model are
read as the graded cell reads them (`fctx.hidden_dir/cell`), without the reference chain's token and program: a
practice run is never privileged. A practice run costs no kit and scores nothing.

Wire (one JSON object a line, as `cell.sock`): the graded cell's calls with the same parameters (`wire.PRACTICE_METHODS`,
`wire.PRACTICE_PARAMS`: `start` takes none), and
  inspect()     during a run its state report; after a run's end that run's end report until the next run begins
                (a start the works refuse leaves it in place); before the first run `not_started`
  finish()      ends the run; the reply is the end report
A report holds only the works' list of keys (`REPORT_KEYS`; per mate `MATE_KEYS`): no pose, rest, grasp, distance,
error's size or angle. Every other reply carries exactly the keys of the graded cell's reply to the same call (a
`step` that ends a run answers without a report). Any other method answers `forbidden` (practice charges nothing).

The ends this facility gives (`machine.PRACTICE_ENDS` of the works):
  finish        the engineer's finish
  budget        the run's simulated time spent (the run's limit: the run's cap or what the allowance has left)
  session_end   the session's time is over (the works call session_end)
  stopped       the works stop the facility while a run is open (close)
  works_fault   a fault of the practice cell itself: its guard on its own wall time, a release it cannot restore
                after the works began the run, a simulation state that failed (the run ends at its last good tick),
                an end that the works did not take (below) (refunded by the works)
Never `safety` (no safety event ends a run, graded or practice: the two must give the same states), never `abandoned`
and never an end that the works write themselves. A run whose camera frames are spent goes on (`camera_budget`).

An end that the works do not take: a refusal `no_practice_run` (`NO_RUN_REFUSALS`: the works hold no such open run;
they ended it themselves) closes the run on the cell's side as before. Any other refusal, an exception of the call, or
an exception while the end report is built: the cell ends the run once more as `works_fault` with zero time and zero
frames (numbers the works cannot refuse), keeps the report with the works' end and refund, and answers the call
`works_fault`; if that call fails as well, the facility writes one line to its log and ends its own process
(`PracticeEnv.exit_process`): the works then end the open run refunded (`facility_died`) and start the facility again.

What it writes: its state folder `fctx.state_dir("assembly")` (`practice.json`: the open run's number and the last end
report; `workdir.json`) and its cache `fctx.cache_dir` (the restored release, in a private folder); nothing in the
graded cell's names, no sealed file, no `fctx.report`, no `fctx.run_begin`.
"""
import os
import threading
import time

from .facility import (BUDGETS, KEY, STAGE, _read_json, build_episode, log_simulator_warnings, poll_reply, private_work_dir,
                       refusal_code, restore_release, work_base, write_atomic)
from .release import RELEASE_POINTER, ReleaseError, check_release_pointer, load_plan
from .wire import PRACTICE_BEGIN_REFUSALS, PRACTICE_ERRORS, PRACTICE_METHODS, PRACTICE_PARAMS, POLLS, check_params, practice_error

__all__ = ["FACILITY", "PRACTICE_PURPOSE", "REPORT_KEYS", "MATE_KEYS", "RUN_KEYS", "MATE_STATES", "ENDS", "LIST_MAX", "TEXT_MAX",
           "NO_RUN_REFUSALS", "RUN_STATES", "NO_RUN", "PracticeEnv", "PracticeFacility", "start", "state_report"]

FACILITY = {"name": "practice", "stages": [3], "child_entries": [], "methods": list(PRACTICE_METHODS), "polls": list(POLLS),
            "printable_polls": list(POLLS)}
# the one purpose this facility draws (the works refuse any other: draw_purpose)
PRACTICE_PURPOSE = "cell/practice"
# what a report may hold (the works' fixed list; they strip anything else)
REPORT_KEYS = ("run", "n", "end", "refunded", "would_pass", "sim_time_s", "frames", "mates", "safety_events", "units_lost",
               "units_dropped")
MATE_KEYS = ("mate", "state", "t_open_s", "t_engaged_s", "t_fastened_s")
RUN_KEYS = ("n", "sim_time_s", "frames", "limits")
MATE_STATES = ("waiting", "open", "engaged", "fastened", "fastened_off_position")
# the ends this facility gives, and the episode's end reason of each (the inspection's ends: finish, sim_cap,
# session_end); the ends after which the inspection would judge the run
ENDS = {"finish": "finish", "budget": "sim_cap", "session_end": "session_end", "stopped": "stopped", "works_fault": "works_fault"}
JUDGED_ENDS = ("finish", "budget", "session_end")
# the works' refusals of an end that say they hold no such open run (they ended it themselves)
NO_RUN_REFUSALS = ("no_practice_run",)
# what a run's call answers while no practice run is open (the dispatch's two codes): before a run (or after a restart
# that lost the last report), after a run's end while its end report is kept
NO_RUN = {"before": "not_started", "ended": "run_over"}
# the states of a practice run that `status` gives (`run.state`)
RUN_STATES = {"none": "no practice run is open and no end report is kept: none yet, or a restart of the practice cell",
              "running": "a practice run is open", "ended": "the last practice run has ended and its end report is kept"}
LIST_MAX = 64                   # entries of a report's list (the run's first ones)
TEXT_MAX = 200                  # characters of a report's text
STATE_FILE = "practice.json"
# the keys of the hidden configuration that only the graded cell's reference chain reads
PRIVILEGED_CONFIG = ("oracle_token_sha256", "privileged_program", "privileged_program_dir", "privileged_program_path")


class PracticeEnv(object):
    """The practice cell's view of the works (an adapter over the works' facility context of a practice facility).

    stage()                         {"state", ...} of the assembly stage
    begin()                         fctx.practice_begin(): {"stage", "n", "release_sha256", "limits": {"sim_s", "frames"}}
    end(n, end, sim_time_s, frames, **counts)   fctx.practice_end(...): {"stage", "n", "end", "refunded", ...}
    release_pointer()               the sealed release pointer (fctx.seal_read(RELEASE_POINTER))
    release_tar(pointer)            the path of the archive it names under fctx.works_dir
    draw(counters, n)               fctx.draw_keyed(PRACTICE_PURPOSE, counters, n)
    state_dir, work_dir             its state folder and the private folder of the restored release (in its cache)
    config                          the cell's hidden configuration without the reference chain's keys
    """

    def __init__(self, fctx):
        self.fctx = fctx
        self.state_dir = fctx.state_dir(KEY)
        self.work_dir = private_work_dir(self.state_dir, work_base(fctx))
        cfg = os.path.join(fctx.hidden_dir, "cell", "config.json")
        self.config = (_read_json(cfg) if os.path.isfile(cfg) else None) or {}
        self.config.setdefault("panda_dir", os.path.join(fctx.hidden_dir, "cell", "panda"))
        for k in PRIVILEGED_CONFIG:
            self.config.pop(k, None)

    def stage(self):
        for s in self.fctx.status().get("stages", []):
            if s.get("n") == STAGE:
                return s
        return {}

    def begin(self):
        return self.fctx.practice_begin()

    def end(self, n, end, sim_time_s, frames, **counts):
        return self.fctx.practice_end(n, end, sim_time_s, frames, **counts)

    def release_pointer(self):
        return self.fctx.seal_read(RELEASE_POINTER)

    def release_tar(self, pointer):
        return os.path.join(self.fctx.works_dir, *str(pointer["tar"]).split("/"))

    def draw(self, counters, n, purpose=PRACTICE_PURPOSE):
        return self.fctx.draw_keyed(purpose, list(counters), int(n))

    def log(self, **fields):
        self.fctx.log(**fields)

    def exit_process(self):
        """the practice facility ends its own process (the works end its open run refunded and start it again)"""
        os._exit(0)


def _t(v):
    return None if v is None else round(float(v), 3)


def _state(name):
    """a run's state as `status` gives it (one of RUN_STATES)"""
    assert name in RUN_STATES
    return name


def state_report(ep, kit, run):
    """the report of a run as it stands: per mate in the kit's build order (`mate.NN`) its state and simulated times,
    the safety events as `step` gave them (the run's first LIST_MAX), the units lost and dropped, the time and frames
    used, whether the inspection would pass it now; `run` = {"n", "limits"}. Only the keys of REPORT_KEYS."""
    from .inspection import mate_item, mate_order
    sm = ep.sm
    engaged = {}
    for t, e in sm.events:
        if isinstance(e, str) and e.startswith("ENGAGED "):
            engaged.setdefault(e.split(" ", 1)[1], float(t))
    mates = []
    for mid in mate_order(kit):
        r, x = sm.rec[mid], sm.by_id[mid]
        req = list(x.get("requires") or [])
        is_open = all(sm.rec[q]["achieved"] for q in req)
        if r["fastened"]:
            state = "fastened" if r["achieved"] else "fastened_off_position"
        elif not is_open:
            state = "waiting"
        elif mid in sm.captured:
            state = "engaged"
        else:
            state = "open"
        t_open = (max(float(sm.rec[q]["t_s"]) for q in req) if req else 0.0) if is_open else None
        mates.append({"mate": mate_item(kit, mid), "state": state, "t_open_s": _t(t_open), "t_engaged_s": _t(engaged.get(mid)),
                      "t_fastened_s": _t(r["t_s"] if r["fastened"] else None)})
    safety = [e[:TEXT_MAX] for _t_, e in ep.events_log if e.startswith("safety:")][:LIST_MAX]
    sim, frames = round(ep.run_time(), 4), int(ep.frames_used)
    would = all(sm.rec[m]["achieved"] for m in sm.rec) and not ep.violations
    return {"run": {"n": int(run["n"]), "sim_time_s": sim, "frames": frames, "limits": dict(run["limits"])}, "n": int(run["n"]),
            "would_pass": bool(would), "sim_time_s": sim, "frames": frames, "mates": mates, "safety_events": safety,
            "units_lost": sorted(ep._lost)[:LIST_MAX], "units_dropped": sorted(ep._dropped)[:LIST_MAX]}


class PracticeFacility(object):
    """The practice cell over a `PracticeEnv` (or any object with its methods: the tests use a double of the works)."""

    def __init__(self, env, log=None):
        self.env = env
        self.log = log or (lambda s: None)
        self.lock = threading.Lock()
        self.ep = None
        self.kit = None
        self.cur = None                       # the open run: {"n", "limits", "release_sha256", "budgets"}
        self.cell_wall = 0.0
        cfg = dict(BUDGETS)
        cfg.update({k: v for k, v in (env.config.get("budgets") or {}).items() if k in BUDGETS})
        self.budgets = cfg
        from . import numenv
        self.numeric_env = numenv.state()
        st = _read_json(self._p(STATE_FILE)) or {}
        # an open run of an earlier process of this facility was ended by the works (refunded): its report is lost
        self.last = st.get("last") if isinstance(st.get("last"), dict) and not st.get("open") else None
        if st.get("open"):
            self._save()

    def _p(self, name):
        return os.path.join(self.env.state_dir, name)

    def _save(self):
        cur = self.cur
        write_atomic(self._p(STATE_FILE), {"open": None if cur is None else {k: cur[k] for k in ("n", "limits", "release_sha256")},
                                           "last": self.last})

    # ------------------------------------------------------------------ status and start
    def _budgets_left(self):
        b = (self.cur or {}).get("budgets") or self.budgets
        if self.ep is not None:
            sim, frames = self.ep.run_time(), int(self.ep.frames_used)
        elif self.last is not None:
            sim, frames = float(self.last.get("sim_time_s", 0.0)), int(self.last.get("frames", 0))
        else:
            sim, frames = 0.0, 0
        return {"sim_time_s": {"used": round(sim, 3), "cap": float(b["sim_cap_s"])},
                "camera_frames": {"used": frames, "cap": int(b["camera_budget_frames"])}}

    def status(self):
        st = self.env.stage()
        if self.ep is not None:
            run = {"n": self.cur["n"], "state": _state("running"), "end_reason": None}
        elif self.last is not None:
            run = {"n": self.last.get("n"), "state": _state("ended"), "end_reason": self.last.get("end")}
        else:
            run = {"state": _state("none")}
        return {"facility": FACILITY["name"], "stage": {"n": STAGE, "key": KEY, "state": st.get("state")}, "run": run,
                "budgets": self._budgets_left()}

    def _run_budgets(self, limits):
        """the run's budgets: the cell's, within the works' limits for this run (a simulated time cut to whole ticks)"""
        from .cell import CELL_CONFIG
        b = dict(self.budgets)
        lim_s, lim_f = float(limits["sim_s"]), int(limits["frames"])
        if lim_s < float(b["sim_cap_s"]):
            tick = float(CELL_CONFIG["timestep"]) * int(CELL_CONFIG["tick_steps"])
            b["sim_cap_s"] = int(lim_s / tick + 1e-9) * tick
        b["camera_budget_frames"] = min(int(b["camera_budget_frames"]), lim_f)
        return b

    def _build(self, n, limits, release_sha256):
        """the run's episode on the release in force (the pointer's release must be the one the works named), reset
        from the practice draw of run n"""
        from .cell import load_kit
        from .draws import seed_from_bytes
        ptr = self.env.release_pointer()
        probs = check_release_pointer(ptr) if isinstance(ptr, dict) else ["not an object"]
        if probs:
            raise ReleaseError("the release pointer is not well formed: %s" % ", ".join(probs))
        if ptr["release_sha256"] != release_sha256:
            raise ReleaseError("the release in force is not the release the works began the practice run on")
        tar = self.env.release_tar(ptr)
        kit_dir, plan_path, dg = restore_release(self.env.work_dir, "practice_%s" % ptr["tar_sha256"][:16], tar, ptr["tar_sha256"])
        plan = load_plan(plan_path, load_kit(kit_dir), kit_sha256=dg)
        seed = seed_from_bytes(self.env.draw(["run", int(n)], 8))
        b = self._run_budgets(limits)
        ep = build_episode(self.env.config, b, kit_dir, plan, self.log)
        t0 = time.time()
        ep.reset(seed)
        self.cell_wall = time.time() - t0
        self.cur["budgets"] = b
        self.ep, self.kit = ep, ep.kit

    def start(self):
        if self.ep is not None:
            return practice_error("already_started")
        try:
            got = self.env.begin()
        except Exception as exc:  # noqa: BLE001 - the works' refusal (its code), else a fault of the works
            code = refusal_code(exc)
            if code in PRACTICE_BEGIN_REFUSALS:
                return practice_error(code)
            raise
        n = int(got["n"])
        self.cur = {"n": n, "limits": {"sim_s": float(got["limits"]["sim_s"]), "frames": int(got["limits"]["frames"])},
                    "release_sha256": str(got["release_sha256"])}
        self.last = None
        self._save()
        try:
            self._build(n, self.cur["limits"], self.cur["release_sha256"])
        except Exception as exc:  # noqa: BLE001 - a fault of the practice cell (the settle's state watch included): refunded
            self.log("[practice] run %d could not be built: %r" % (n, exc))
            self.ep = None
            self._close_run("works_fault", None)
            return practice_error("works_fault")
        self.log("[practice] run %d built (release %s)" % (n, self.cur["release_sha256"][:12]))
        return {"ok": True, "run": n, "budgets": self._budgets_left()}

    # ------------------------------------------------------------------ the end of a run
    def _blank_report(self):
        cur = self.cur
        return {"run": {"n": cur["n"], "sim_time_s": 0.0, "frames": 0, "limits": dict(cur["limits"])}, "n": cur["n"],
                "would_pass": False, "sim_time_s": 0.0, "frames": 0, "mates": [], "safety_events": [], "units_lost": [],
                "units_dropped": []}

    def _closed(self, report):
        self.last, self.cur, self.ep = report, None, None
        self._save()
        return report

    def _close_run(self, end, report, would_pass=False, counts=None, may_exit=True):
        """tells the works that the open run ended (`end`), with its time and frames within the run's limits; the
        report's `end` and `refunded` are the works' reply (a run recorded at its cap answers `over_cap`). Returns
        (report, taken): taken False when the works did not take that end and the run ended as `works_fault`
        (`_fault_end`; the call is then answered `works_fault`)"""
        cur = self.cur
        if report is None:
            report = self._blank_report()
        sim = min(round(float(report["sim_time_s"]), 6), float(cur["limits"]["sim_s"]))
        frames = min(int(report["frames"]), int(cur["limits"]["frames"]))
        try:
            res = self.env.end(cur["n"], end, sim, frames, would_pass=bool(would_pass), **(counts or {}))
        except Exception as exc:  # noqa: BLE001 - a refusal (its code) or a failed call
            code = refusal_code(exc)
            self.log("[practice] the works took no end %s of run %d: %s" % (end, cur["n"], code or repr(exc)))
            if code not in NO_RUN_REFUSALS:
                # the works may hold the run open still: it ends once more, as a fault of the practice cell
                return self._fault_end(report, may_exit), False
            res = {}                                  # the works hold no such run: they ended it themselves
        return self._closed(dict(report, end=str(res.get("end") or end), refunded=bool(res.get("refunded", end == "works_fault")))), True

    def _fault_end(self, report, may_exit=True):
        """the open run ends as `works_fault` with zero time and zero frames (an end and numbers the works cannot
        refuse); the report keeps the works' end and refund. If that call fails too, the facility writes one line to
        its log and ends its own process (`may_exit`; the works then end the run refunded and start the facility
        again)"""
        cur = self.cur
        try:
            res = self.env.end(cur["n"], "works_fault", 0.0, 0)
        except Exception as exc:  # noqa: BLE001
            code = refusal_code(exc)
            if code not in NO_RUN_REFUSALS:
                self.log("[practice] the works took no end of run %d at all (%s): the practice cell ends its process"
                         % (cur["n"], code or repr(exc)))
                if may_exit:
                    self.env.exit_process()
            res = {}
        return self._closed(dict(report or self._blank_report(), end=str(res.get("end") or "works_fault"),
                                 refunded=bool(res.get("refunded", True))))

    def _end(self, end, may_exit=True):
        """the run ends (`end` one of ENDS): its report as it stands at the end, then the episode's own end (the
        inspection's record), then the works' end line. Returns (report, taken) as `_close_run`; a report that cannot
        be built ends the run as `works_fault` (`_fault_end`)"""
        from .inspection import inspect_run
        ep, n = self.ep, self.cur["n"]
        try:
            if not ep.done:
                ep._end(ENDS[end])
            report = state_report(ep, self.kit, self.cur)
            fin = ep.finalize()
            ins = inspect_run(fin, self.kit)
            would = bool(ins["passed"]) and end in JUDGED_ENDS
            report["would_pass"] = would
            counts = {"mates_fastened": len(ins["accepted"]), "mates_total": int(ins["n_mates"]),
                      "safety_events": int(ins["safety_events"]), "units_lost": len(ins["lost"])}
            self.log("[practice] run %d ended (%s) at %.2f s, %d frames" % (n, end, fin["sim_time_s"], fin["camera_frames_total"]))
        except Exception as exc:  # noqa: BLE001 - the cell's own fault: the run must not stay open
            self.log("[practice] the end report of run %d could not be built: %r" % (n, exc))
            try:
                ep._close_session()
            except Exception:  # noqa: BLE001
                pass
            return self._fault_end(None, may_exit), False
        return self._close_run(end, report, would_pass=would, counts=counts, may_exit=may_exit)

    def inspect(self):
        if self.ep is not None:
            return state_report(self.ep, self.kit, self.cur)
        if self.last is not None:
            return dict(self.last)
        return practice_error(NO_RUN["before"])

    def finish(self):
        if self.ep is None:
            return practice_error(NO_RUN["ended"] if self.last is not None else NO_RUN["before"])
        t0 = time.time()
        self.ep.finish()
        self.cell_wall += time.time() - t0
        report, taken = self._end("finish")
        return report if taken else practice_error("works_fault")

    def session_end(self):
        """the session's time is over: a run in progress ends as it stands"""
        with self.lock:
            if self.ep is not None:
                self._end("session_end")

    def close(self):
        """the works stop the facility: a run in progress ends (stopped); the restored release is removed"""
        import shutil
        with self.lock:
            if self.ep is not None:
                try:
                    self._end("stopped", may_exit=False)
                except Exception as exc:  # noqa: BLE001 - the stop goes on
                    self.log("[practice] the stop could not end the run: %r" % (exc,))
            wd = getattr(self.env, "work_dir", None)
            if wd and os.path.basename(wd).startswith("mscell-") and os.path.isdir(wd) and not os.path.islink(wd):
                shutil.rmtree(wd, ignore_errors=True)

    # ------------------------------------------------------------------ dispatch
    def handle(self, method, params):
        with self.lock:
            return self._handle(method, params if isinstance(params, dict) else {})

    def _handle(self, method, params):
        if not isinstance(method, str):
            return practice_error("bad_request")
        if method not in PRACTICE_METHODS:
            return practice_error("forbidden")
        bad = check_params(method, params, PRACTICE_PARAMS)
        if bad:
            return bad
        if method in ("ping", "help"):
            return poll_reply(method, FACILITY["name"], PRACTICE_METHODS)
        if method == "status":
            return self.status()
        if method == "start":
            return self.start()
        if method == "inspect":
            return self.inspect()
        if method == "finish":
            return self.finish()
        if self.ep is None:
            return practice_error(NO_RUN["ended"] if self.last is not None else NO_RUN["before"])
        t0 = time.time()
        r = self.ep.handle(method, params)
        self.cell_wall += time.time() - t0
        if method == "describe" and isinstance(r, dict) and "budgets" in r:
            b = self.cur["budgets"]
            r = dict(r, budgets={"sim_time_cap_s": float(b["sim_cap_s"]), "camera_frames": int(b["camera_budget_frames"]),
                                 "max_ticks_per_step": int(b["max_ticks_per_step"])})
        if isinstance(r, dict) and set(r) <= {"error", "detail"} and r.get("error") in PRACTICE_ERRORS:
            r = practice_error(r["error"])            # the practice cell's words for the same code
        if self.ep.done and self.ep.failed is not None:
            # the run's simulation state failed: nothing is judged in practice, the run is refunded
            self.log("[practice] run %d: the simulation state failed (%s)" % (self.cur["n"], self.ep.failed["what"]))
            self._end("works_fault")
            return practice_error("works_fault")
        if self.ep.done:
            _report, taken = self._end("budget")      # the step answers as a graded step does, without a report
            if not taken:
                return practice_error("works_fault")
        elif self.cell_wall >= float(self.budgets["wall_guard_s"]):
            self.log("[practice] run %d passed the cell's wall guard" % self.cur["n"])
            self._end("works_fault")
            return practice_error("works_fault")
        return r


def start(fctx):
    """the works' facility entry point of the practice cell: the numeric environment pinned first, then the facility;
    the simulator's warnings to its log"""
    from . import numenv
    pinned = numenv.pin()
    fac = PracticeFacility(PracticeEnv(fctx), log=lambda s: fctx.log(msg=str(s)[:400]))
    fac.numeric_env = dict(numenv.state(), pinned_here=bool(pinned))
    fac.warning_handler = log_simulator_warnings(fac.log)
    return fac
