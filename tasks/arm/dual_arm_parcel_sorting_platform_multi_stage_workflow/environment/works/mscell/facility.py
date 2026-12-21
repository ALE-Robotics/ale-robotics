"""The assembly cell as a facility of the works service: the live form behind `cell.sock` (gate 03).

One run per kit. The kit on the bench is the one the works made for the assembly attempt in progress: its sealed
record `kit/kit_<n>.json` (written by `gate03.on_kit`) names the release archive and its digest; the cell restores
that archive, takes the kit and the bench plan that came with the release (it never computes a plan and never looks
for a kit anywhere else). The agent's `start` builds the run: the kit's base unit in the fixture, the loose units at
the plan's rests jittered by kit n's keyed draws (cameras, lighting and sensor bias from the same key). The run lives
in this process, not in a connection: a new connection resumes it. The world advances only inside `step`.

The agent's limits are the run's simulated time (1,800 s) and its camera frames (900). The run ends at `finish`,
when its simulated time is spent, or at the session's end (`session_end`); then the works inspect
(`inspection.py`) and report gate 03 for the kit: passed when every mate is fastened at its design position and no
safety event happened. The agent learns the failed items' ids only. A guard on the cell's own wall time (the time
spent inside its calls) ends a run that hangs as a fault of the works (the kit is void and the works make a new one),
never as the agent's result. A facility that starts again finds the run it had in progress void (the works voided
the kit when the facility ended) and inspects nothing of it.

A run's simulation state that fails (`episode.CellEpisode`'s state watch) ends the run at its last good tick: before
any safety event of the run it is a fault of the works (void, `void:simulation_failed`); after one, the run is
inspected as it stands under the end `simulation_failed` (the items `safety` and `run` fail). From the moment the works
accepted `run_begin`, a `start` that cannot restore the kit, draw or match its run key, build, record or reset the run
(the settle's state watch included) is a fault of the works too (`void:<reason>`, `VOID_WHY`); the cell retries
nothing. Every such fault goes to the works by `_void` with the caller's sentence; when the works count it this
process ends (`WorksEnv.fault`) and the next one answers from the run's record.

Wire: one JSON object a line, {"id", "method", "params"} -> {"id", "result"} | {"id", "error", "detail"}.
  status(), ping(), help()      polls: the kit on the bench, the run's state, its budgets used and left; the facility's
                                name; its calls and documents (never counted, never a move)
  start()                       begin the run of the kit on the bench (once per kit): the works record that the run
                                began (`fctx.run_begin`) BEFORE anything of the run exists; a refusal of theirs builds
                                nothing and is answered with its code (`wire.RUN_BEGIN_REFUSALS`)
  describe(), get_state(), set_control(robot[, mode][, stiffness_scale]), command(robot, q | tcp_pos + tcp_quat, width),
  step(n_ticks <= 500), get_camera(name, depth, encoding)      the cell's calls (`episode.CellEpisode`)
  inspect()                     answered `graded_run` (nothing is inspected before a graded run ends; not counted)
  finish()                      end the run; the works inspect and answer with the gate's public report
Any other method answers `forbidden` and is counted. Every parameter is checked (`wire.py`); a bad one is answered
with an error code and a fixed text, never with an exception. The practice cell (`practice.py`) runs the same episode
code through `build_episode` and `restore_release` below.

The run's state (`run.json`) and record (`record.json`, format ms-cell-record/1) live in the stage's state folder
(the works' account only), written atomically (temp file, fsync, rename): at the start, at most every
`record_interval_s` while it runs and at the end. The restored kit lives in a private work folder outside the record
(`private_work_dir`: made by the facility with a random name in the works' cache, removed at `close`).

`start(fctx)` is the works' facility entry point; `CellFacility(env)` takes any object with the `WorksEnv` methods
(the tests use a fake one).
"""
import hashlib
import json
import os
import shutil
import tempfile
import threading
import time

from .release import (RUN_PURPOSE, ReleaseError, extract_tar, file_sha256, kit_record_path, load_plan,
                      read_release_tree, strict_loads)
from .wire import ERRORS, POLLS, PUBLIC_METHODS, RUN_BEGIN_REFUSALS, RUN_METHODS, check_params, error

__all__ = ["FACILITY", "STAGE", "KEY", "BUDGETS", "PUBLIC_METHODS", "VOID_WHY", "VOID_CODE", "CellFacility", "WorksEnv", "start", "write_atomic",
           "serve_unix", "build_episode", "restore_release", "poll_reply", "refusal_code", "log_simulator_warnings", "RUN_STATES", "NO_RUN"]

# the facility runs no parser child (child_entries: an empty list): it reads works-made archives only, in its own
# process, and the agent's requests are wire calls, never files. Its requests (`methods`), those that ask it for nothing
# (`polls`: the works' four, never a move) and the polls the engineer's manual may print (`printable_polls`)
FACILITY = {"name": "cell", "stages": [3], "child_entries": [], "methods": list(PUBLIC_METHODS), "polls": list(POLLS),
            "printable_polls": list(POLLS)}
STAGE, KEY = 3, "assembly"
# the agent's limits per kit (simulated time, camera frames, ticks per step) and the works' guard on the cell's own
# wall time (a fault of the works when it trips; sized well above the measured cost: 16.8 ms of wall per 10 ms tick
# at a host load of 130 puts the whole 1,800 s at about 3,000 s, 900 frames at up to 4.4 s each at about 4,000 s)
BUDGETS = {"sim_cap_s": 1800.0, "camera_budget_frames": 900, "max_ticks_per_step": 500, "wall_guard_s": 21600.0}
CELL_METHODS = RUN_METHODS
# the documents of the cell (given/assembly/)
DOCUMENTS = ("given/assembly/manual.md", "given/assembly/api.md")
PRIVILEGED_METHODS = ("get_state_privileged", "describe_privileged", "reference_assemble")
RECORD_FORMAT = "ms-cell-record/1"
RUN_MARK_FORMAT = "ms-cell-run/1"
STAGE_CHECK_S = 5.0
# what a run's call answers while no run is in progress (the dispatch's two codes): before a kit's run, after a run's
# end while its kit is still the works' kit in progress, after that kit left the bench
NO_RUN = {"before": "not_started", "ended": "run_over", "kit_gone": "not_started"}
# the states of a kit's run that `status` gives (`run.state`)
RUN_STATES = {"none": "no run of a kit yet", "started": "the works began the kit's run and the cell has not built it yet",
              "running": "the run is in progress", "ended": "the run has ended"}
# the faults of the works that void a kit's run (`run.json` end_reason `void:<reason>`): the sentence told to the works
VOID_WHY = {
    "cell_wall_guard": "the cell's run of kit %(kit)s passed the cell's wall guard",
    "simulation_failed": "the simulation of kit %(kit)s's run reached a state that it cannot go on from, at %(t).3f s of "
                         "simulated time, before any safety event of the run",
    "kit_restore_failed": "the cell could not restore kit %(kit)s from its release archive after the works began its run",
    "run_key_failed": "the cell could not draw kit %(kit)s's run key, or the key differs from the one drawn when the works "
                      "made the kit",
    "run_build_failed": "the cell could not build kit %(kit)s's run after the works began it",
    "run_seal_failed": "the cell could not write kit %(kit)s's run record after the works began its run",
    "run_reset_failed": "the cell could not lay out, compile or settle kit %(kit)s's run after the works began it",
    "settle_failed": "the simulation of kit %(kit)s's run reached a state that it cannot go on from while the bench "
                     "settled, before the run's time began",
}
# the code under which the works record each of those faults (one of the codes the works take from a facility): the
# cell's own guard under its own name, a simulation state that failed under the instrument's, a start that failed
# after the works began the run under the facility's state
VOID_CODE = {"cell_wall_guard": "cell_wall_guard", "simulation_failed": "facility_instrument", "settle_failed": "facility_instrument",
             "kit_restore_failed": "facility_state", "run_key_failed": "facility_state", "run_build_failed": "facility_state",
             "run_seal_failed": "facility_state", "run_reset_failed": "facility_state"}


def write_atomic(path, obj):
    tmp = path + ".tmp"
    data = (json.dumps(obj, sort_keys=True, allow_nan=False, default=str) + "\n").encode("utf-8")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    dfd = os.open(os.path.dirname(path) or ".", os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def _read_json(path):
    try:
        with open(path, "rb") as fh:
            return strict_loads(fh.read())
    except (OSError, ValueError):
        return None


def _run_state(name):
    """a run's state as `status` gives it (one of RUN_STATES)"""
    assert name in RUN_STATES
    return name


def _utc(t=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if t is None else t))


def work_base(ctx):
    """where the cell unpacks what it needs for its own use: the works' cache (`cache_dir`, outside the record) when
    the context has one, else the stage's state folder (never the shared temporary folder)"""
    c = getattr(ctx, "cache_dir", None)
    if isinstance(c, str) and os.path.isdir(c):
        return c
    sd = ctx.state_dir(KEY) if callable(getattr(ctx, "state_dir", None)) else getattr(ctx, "state_dir", None)
    if isinstance(sd, str) and os.path.isdir(sd):
        return sd
    raise ReleaseError("the works gave the cell no folder of its own")


def private_work_dir(state_dir, base=None):
    """the facility's private folder for the restored kit: a new folder of a random name made by this process in
    `base` (the works' cache; else the stage's state folder), 0700, so no other account can have made or entered it;
    the folder an earlier facility process made is removed when it is still ours. Its path is kept in
    `state_dir/workdir.json`."""
    rec = os.path.join(state_dir, "workdir.json")
    old = _read_json(rec)
    if isinstance(old, dict) and isinstance(old.get("path"), str):
        try:
            st = os.lstat(old["path"])
            import stat as _st
            if _st.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and os.path.basename(old["path"]).startswith("mscell-"):
                shutil.rmtree(old["path"], ignore_errors=True)
        except OSError:
            pass
    d = tempfile.mkdtemp(prefix="mscell-", dir=base or state_dir)
    write_atomic(rec, {"path": d})
    return d


def refusal_code(exc):
    """the code of a refusal of the works (their context raises it with `code` and `detail`), or None"""
    c = getattr(exc, "code", None)
    return c if isinstance(c, str) else None


def poll_reply(method, name, methods):
    """the reply of a poll of a cell's socket: `ping` names the facility; `help` lists its calls, its polls and the
    cell's documents"""
    if method == "ping":
        return {"ok": True, "facility": name}
    return {"facility": name, "calls": list(methods), "polls": list(POLLS), "documents": list(DOCUMENTS)}


def restore_release(work_dir, tag, tar, tar_sha256, kit_sha256=None):
    """(kit_dir, plan path, kit digest) of a release archive restored as `work_dir/<tag>` (the facility's private
    folder; `tag` is "<kind>_<n>"): a tree whose digest mark holds is used again, every other tree of the same kind is
    removed first; the archive's digest is checked on every use, the kit's against `kit_sha256` when one is named. A
    release that is not what the works made raises ReleaseError (a fault of the works)."""
    from .benchplan import kit_digest
    root = os.path.join(work_dir, tag)
    mark = os.path.join(work_dir, tag + ".sha256")
    if not os.path.isdir(work_dir):
        raise ReleaseError("the facility's work folder is gone")
    kind = tag.split("_")[0] + "_"
    ok = os.path.isfile(mark) and open(mark).read().strip() == tar_sha256 and os.path.isdir(root)
    for f in os.listdir(work_dir):
        # only the tree in use is kept (an earlier one, and this one when its mark does not hold)
        if f.startswith(kind) and (not ok or (f != tag and not f.startswith(tag + "."))):
            p = os.path.join(work_dir, f)
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.unlink(p)
    if not ok:
        extract_tar(tar, root, expect_sha256=tar_sha256)
        kit_dir, plan_path = read_release_tree(root)
        with open(mark + ".tmp", "w") as fh:
            fh.write(tar_sha256 + "\n")
        os.replace(mark + ".tmp", mark)
    else:
        if file_sha256(tar) != tar_sha256:
            raise ReleaseError("the release archive changed")
        kit_dir, plan_path = read_release_tree(root)
    dg = kit_digest(kit_dir)
    if kit_sha256 not in (None, dg):
        raise ReleaseError("the restored kit is not the kit its record names")
    return kit_dir, plan_path, dg


def build_episode(cfg, budgets, kit_dir, plan, log, privileged=False, program=None):
    """the run's episode (`episode.CellEpisode`) as both cells build it: the hidden configuration's `cell` updates, the
    run's budgets (simulated time, camera frames, ticks a call), the renderer's folder, the state watch; not yet reset"""
    from .episode import CellEpisode
    ccfg = dict(cfg.get("cell") or {})
    ccfg.update({"sim_cap_s": budgets["sim_cap_s"], "camera_budget_frames": budgets["camera_budget_frames"],
                 "max_ticks_per_step": budgets["max_ticks_per_step"]})
    if cfg.get("render_dir"):
        os.environ.setdefault("MSCELL_RENDER_DIR", cfg["render_dir"])
    return CellEpisode(kit_dir, cfg["panda_dir"], plan, config=ccfg, privileged=privileged, render=bool(cfg.get("render", True)),
                       log=log, privileged_program=program, watch_state=True)


class WorksEnv(object):
    """The facility's view of the works (an adapter over the works' facility context).

    stage()                     {"state", "attempt_in_progress"} of the assembly stage
    window_left_s()             the session time left for a new start (the works' submit window)
    kit_record(attempt)         the sealed kit record kit/kit_<attempt>.json, or None
    release_tar(record)         the path of the release archive the record names
    draw(attempt, purpose, n)   keyed bytes of this kit
    run_begin(attempt)          the works record that the kit's run began (raises their refusal)
    report(attempt, result)     the gate's result -> the public report
    fault(code, why)            a fault of the works during the kit in progress (the kit is void; the facility ends)
    seal_write(relpath, obj)    a sealed file in the record
    state_dir                   the stage's private folder
    work_dir                    a private folder outside the record for the restored kit
    config                      the cell's hidden configuration (panda_dir, render_dir, render, oracle_token_sha256,
                                privileged_program, privileged_program_dir, cell, budgets, record_interval_s)
    """

    def __init__(self, fctx):
        self.fctx = fctx
        self.state_dir = fctx.state_dir(KEY)
        self.work_dir = private_work_dir(self.state_dir, work_base(fctx))
        cfg = os.path.join(fctx.hidden_dir, "cell", "config.json")
        self.config = (_read_json(cfg) if os.path.isfile(cfg) else None) or {}
        self.config.setdefault("panda_dir", os.path.join(fctx.hidden_dir, "cell", "panda"))
        tok = os.path.join(fctx.hidden_dir, "cell", "oracle_token.sha256")
        if os.path.isfile(tok):
            with open(tok) as fh:
                self.config.setdefault("oracle_token_sha256", fh.read().strip())
        rel = self.config.get("privileged_program_dir")
        if isinstance(rel, str) and rel:
            # the folder of the privileged program, relative to the hidden folder (and inside it)
            root = os.path.realpath(fctx.hidden_dir)
            d = os.path.realpath(os.path.join(root, rel))
            if d.startswith(root + os.sep) and os.path.isdir(d):
                self.config["privileged_program_path"] = d

    def _status(self):
        return self.fctx.status()

    def stage(self):
        for s in self._status().get("stages", []):
            if s.get("n") == STAGE:
                return s
        return {}

    def window_left_s(self):
        v = self._status().get("submit_window_left_s")
        return float(v) if isinstance(v, (int, float)) else float("inf")

    def kit_record(self, attempt):
        try:
            return self.fctx.seal_read(kit_record_path(attempt))
        except Exception:  # noqa: BLE001 - missing or not sealed by the works
            return None

    def release_tar(self, record):
        return os.path.join(self.fctx.works_dir, *str(record["tar"]).split("/"))

    def draw(self, attempt, purpose, n):
        return self.fctx.draw(KEY, attempt, purpose, n)

    def report(self, attempt, result):
        return self.fctx.report(STAGE, attempt, result)

    def run_begin(self, attempt):
        """the works record that kit `attempt`'s run began (before anything of the run exists); raises their refusal"""
        return self.fctx.run_begin(STAGE, int(attempt))

    def fault(self, code, why):
        """tells the works of a fault during the kit in progress; when the works count it (the kit is void) this
        process ends and a fresh facility takes over, as after three failed requests in a row"""
        counted = False
        try:
            counted = bool(self.fctx._call({"op": "fault", "code": str(code)[:40], "why": str(why)[:200]}))
        except Exception:  # noqa: BLE001 - the works could not be told: start afresh
            counted = True
        if counted:
            os._exit(0)
        return counted

    def seal_write(self, relpath, obj):
        self.fctx.seal_write(relpath, obj)

    def log(self, **fields):
        self.fctx.log(**fields)


class CellFacility(object):
    def __init__(self, env, log=None):
        self.env = env
        self.log = log or (lambda s: None)
        self.lock = threading.Lock()
        self.ep = None
        self.kit = None
        self.run = _read_json(self._p("run.json")) or {}
        self.forbidden = int(self.run.get("forbidden_calls", 0) or 0)
        self.requests = 0
        self.cell_wall = float(self.run.get("cell_wall_s", 0.0) or 0.0)
        self._last_rec = 0.0
        self._last_stage_check = 0.0
        cfg = dict(BUDGETS)
        cfg.update({k: v for k, v in (env.config.get("budgets") or {}).items() if k in BUDGETS})
        self.budgets = cfg
        self.record_interval_s = float(env.config.get("record_interval_s", 0.5))
        from . import numenv
        self.numeric_env = numenv.state()
        if self.run.get("started") and not self.run.get("reported") and not self.run.get("void") \
                and self.run.get("end_reason") != "kit_replaced" and not self.run.get("report_refused"):
            # the facility ended while this kit's run was in progress (or before its report reached the works): the
            # works voided the kit (a fault of the works); nothing of the run is inspected or reported
            if self.run.get("ended"):
                self.run.update({"void": True, "report_lost": True})
            else:
                self.run.update({"ended": True, "void": True, "end_reason": "interrupted", "ended_utc": _utc()})
            self._save_run()
            self._record(force=True)

    def _p(self, name):
        return os.path.join(self.env.state_dir, name)

    def _save_run(self):
        self.run["forbidden_calls"] = self.forbidden
        self.run["cell_wall_s"] = round(self.cell_wall, 3)
        write_atomic(self._p("run.json"), self.run)

    # ------------------------------------------------------------------ the record
    def _record(self, force=False, final=None):
        now = time.time()
        if not force and now - self._last_rec < self.record_interval_s:
            return
        self._last_rec = now
        ep = self.ep
        rec = {"format": RECORD_FORMAT, "attempt": self.run.get("attempt"), "kit_sha256": self.run.get("kit_sha256"),
               "release_sha256": self.run.get("release_sha256"), "from_store": bool(self.run.get("from_store")),
               "started_utc": self.run.get("started_utc"), "ended": bool(self.run.get("ended")), "end_reason": self.run.get("end_reason"),
               "void": bool(self.run.get("void")), "requests": self.requests, "forbidden_calls": self.forbidden,
               "cell_wall_s": round(self.cell_wall, 3), "privileged": bool(self.run.get("privileged")), "written_utc": _utc(now),
               "numeric_env": self.numeric_env}
        if final is not None:
            # the end record: the states the inspection saw
            rec.update({"sim_time_s": round(float(final["sim_time_s"]), 4), "steps": int(final["step_calls"]),
                        "frames": int(final["camera_frames_total"]), "states": dict(final["states"]),
                        "fastened": {r["id"]: bool(r["fastened"]) for r in final["mates"]},
                        "achieved": {r["id"]: bool(r["achieved"]) for r in final["mates"]}, "violations": len(final["violations"]),
                        "violation_what": [v["what"] for v in final["violations"]][:20]})
        elif ep is not None:
            rec.update({"sim_time_s": round(ep.run_time(), 4), "steps": int(ep.step_calls), "frames": int(ep.frames_used),
                        "states": dict(ep.sm.state), "fastened": {k: bool(v["fastened"]) for k, v in ep.sm.rec.items()},
                        "achieved": {k: bool(v["achieved"]) for k, v in ep.sm.rec.items()}, "violations": len(ep.violations),
                        "violation_what": [v["what"] for v in ep.violations][:20]})
        else:
            old = _read_json(self._p("record.json")) or {}
            for k in ("sim_time_s", "steps", "frames", "states", "fastened", "achieved", "violations", "violation_what"):
                if k in old and old.get("attempt") == rec["attempt"]:
                    rec[k] = old[k]
        write_atomic(self._p("record.json"), rec)

    # ------------------------------------------------------------------ status and start
    def _budgets_left(self):
        ep = self.ep
        if ep is not None:
            sim, frames = ep.run_time(), int(ep.frames_used)
        elif self.run.get("ended"):
            rec = _read_json(self._p("record.json")) or {}
            sim, frames = float(rec.get("sim_time_s", 0.0) or 0.0), int(rec.get("frames", 0) or 0)
        else:
            sim, frames = 0.0, 0
        return {"sim_time_s": {"used": round(sim, 3), "cap": float(self.budgets["sim_cap_s"])},
                "camera_frames": {"used": frames, "cap": int(self.budgets["camera_budget_frames"])}}

    def status(self):
        st = self.env.stage()
        run = {"state": _run_state("none")}
        if self.run.get("attempt") is not None:
            state = _run_state("ended" if self.run.get("ended") else ("running" if self.ep is not None else "started"))
            run = {"kit": self.run.get("attempt"), "state": state, "end_reason": self.run.get("end_reason"),
                   "report": self.run.get("public_report")}
        return {"facility": FACILITY["name"], "stage": {"n": STAGE, "key": KEY, "state": st.get("state"),
                                                         "kit_on_bench": st.get("attempt_in_progress")},
                "run": run, "budgets": self._budgets_left(), "forbidden_calls": self.forbidden}

    def _kit_of(self, a):
        """(kit_dir, plan, record) of kit a: the sealed record, the release archive it names (digest checked), the
        kit and the plan in it (the plan checked against the kit). A kit that is not what its record says is a fault
        of the works (raises)."""
        from .cell import load_kit
        rec = self.env.kit_record(a)
        if not isinstance(rec, dict) or rec.get("n") != a or not isinstance(rec.get("tar"), str):
            raise ReleaseError("kit %s has no record of the works" % a)
        tar = self.env.release_tar(rec)
        kit_dir, plan_path, dg = restore_release(self.env.work_dir, "kit_%d" % int(a), tar, rec["tar_sha256"],
                                                 kit_sha256=rec.get("kit_sha256"))
        kit = load_kit(kit_dir)
        plan = load_plan(plan_path, kit, kit_sha256=dg)
        return kit_dir, plan, rec

    def start(self, params):
        bad = check_params("start", params)
        if bad:
            return bad
        token = params.get("oracle_token")
        st = self.env.stage()
        a = st.get("attempt_in_progress")
        if st.get("state") != "open" or a is None:
            return error("no_kit")
        if self.run.get("attempt") == a:
            if self.run.get("ended"):
                return error("run_over")
            return error("already_started")
        if self.env.window_left_s() <= 0.0:
            return error("window_closed")
        if self.ep is not None:
            self._kit_replaced()                 # a run of an earlier kit the works replaced
        # the works record that the kit's run began before anything of the run exists (no layout, state or draw yet);
        # a refusal of theirs builds nothing
        try:
            self.env.run_begin(a)
        except Exception as exc:  # noqa: BLE001 - the works' refusal (its code), else a fault of the works
            code = refusal_code(exc)
            if code in RUN_BEGIN_REFUSALS:
                return error(code)
            raise
        # from here on the works hold kit a's run as begun: a failure of the cell before the run runs is the works' own
        # (a fault of the works by the void path, with a reason of its own; the cell retries nothing)
        from .cell import SimulationFailed
        from .draws import seed_from_bytes
        cfg = self.env.config
        privileged = False
        want = cfg.get("oracle_token_sha256")
        if token is not None and want:
            import hmac
            privileged = hmac.compare_digest(hashlib.sha256(str(token).encode()).hexdigest(), str(want))
        rec, reason = {}, "kit_restore_failed"
        try:
            kit_dir, plan, rec = self._kit_of(a)
            reason = "run_key_failed"
            run_key = self.env.draw(a, RUN_PURPOSE, 8)
            if rec.get("run_key_sha256") not in (None, hashlib.sha256(bytes(run_key)).hexdigest()):
                raise ReleaseError("kit %d's run key differs from the one drawn when it was made" % a)
            seed = seed_from_bytes(run_key)
            reason = "run_build_failed"
            program = None
            if privileged and cfg.get("privileged_program"):
                import importlib
                import sys
                pp = cfg.get("privileged_program_path")
                if pp and pp not in sys.path:
                    sys.path.insert(0, pp)
                mod, _, fn = str(cfg["privileged_program"]).partition(":")
                program = getattr(importlib.import_module(mod), fn)
            ep = build_episode(cfg, self.budgets, kit_dir, plan, self.log, privileged=privileged, program=program)
            from .benchplan import kit_digest
            dg = kit_digest(kit_dir)
        except Exception as exc:  # noqa: BLE001 - the works' kit, key or build: a fault of the works
            self.log("[cell] kit %s: %s after the works began its run: %r" % (a, reason, exc))
            return self._start_failed(a, reason, rec, privileged)
        # the run is recorded as started before anything is simulated
        self.run = {"attempt": a, "kit_sha256": dg, "release_sha256": rec.get("release_sha256"), "from_store": bool(rec.get("from_store")),
                    "started": True, "ended": False, "reported": False, "void": False, "privileged": privileged, "started_utc": _utc()}
        self.cell_wall = 0.0
        self.forbidden = 0
        t0 = time.time()
        try:
            reason = "run_seal_failed"
            self._save_run()
            self.env.seal_write("cell/run_%d.json" % int(a), {"format": RUN_MARK_FORMAT, "n": int(a), "privileged": privileged,
                                                            "kit_sha256": dg, "release_sha256": rec.get("release_sha256"),
                                                            "from_store": bool(rec.get("from_store")), "started_utc": self.run["started_utc"]})
            reason = "run_reset_failed"
            t0 = time.time()
            ep.reset(seed)
        except Exception as exc:  # noqa: BLE001 - the run's record, layout, compile or settle: a fault of the works
            self.cell_wall += time.time() - t0
            reason = "settle_failed" if isinstance(exc, SimulationFailed) else reason
            self.log("[cell] kit %s: %s after the works began its run: %r" % (a, reason, exc))
            return self._void(reason)
        self.cell_wall += time.time() - t0
        self.ep, self.kit = ep, ep.kit
        self._last_stage_check = time.time()
        # the record is also written from inside long calls (at most every record_interval_s of wall time)
        ep.fa.hooks.append(self._record)
        self._record(force=True)
        return {"ok": True, "kit": a, "budgets": self._budgets_left()}

    # ------------------------------------------------------------------ the end of a run
    def _end(self, reason):
        from .inspection import gate_result, inspect_run
        ep = self.ep
        if not ep.done:
            ep._end(reason)
        fin = ep.finalize()
        ins = inspect_run(fin, self.kit)
        info = {"end": fin["done_reason"], "sim_time_s": fin["sim_time_s"], "frames": fin["camera_frames_total"],
                "cell_wall_s": round(self.cell_wall, 3), "forbidden_calls": self.forbidden, "privileged": bool(self.run.get("privileged")),
                "from_store": bool(self.run.get("from_store")), "release_sha256": self.run.get("release_sha256"),
                "kit_sha256": self.run.get("kit_sha256"), "stand_after_power_off_deg": fin["stand_after_power_off_deg"],
                "numeric_env": self.numeric_env}
        for k in ("stand_check", "failed"):
            if k in fin:
                info[k] = fin[k]              # a stand check cut or not run; a run whose state failed (finite figures)
        res = gate_result(ins, self.kit, run_info=info)
        self.run.update({"ended": True, "end_reason": fin["done_reason"], "ended_utc": _utc()})
        self._save_run()
        self.ep = None
        self._record(force=True, final=fin)
        try:
            pub = self.env.report(self.run["attempt"], res)
        except Exception as exc:  # noqa: BLE001 - the works took no report for this kit (replaced, or their fault)
            code = getattr(exc, "code", None) or "works_fault"
            self.run.update({"report_refused": str(code)[:40]})
            self._save_run()
            return {"refused": str(code)[:40]}
        self.run.update({"reported": True, "public_report": pub})
        self._save_run()
        return pub

    def _void(self, reason, t_s=None):
        """a fault of the works during a kit's run or its start (`VOID_WHY`: the guard on the cell's wall time, a
        simulation state that failed before any safety event, a start that failed after the works began the run): the
        run is void (`void:<reason>`), nothing is inspected; the works are told (the reason's code of `VOID_CODE`, its
        sentence as the why) and void the kit"""
        self.run.update({"ended": True, "void": True, "end_reason": "void:" + reason, "ended_utc": _utc()})
        self._save_run()
        self._record(force=True)
        self.ep = None
        why = VOID_WHY[reason] % {"kit": self.run.get("attempt"), "t": float(t_s or 0.0)}
        self.env.fault(VOID_CODE[reason], why)
        return error("works_fault")

    def _start_failed(self, a, reason, rec, privileged):
        """a start that failed after the works accepted kit a's run_begin, before the run's record was written: kit a's
        run record first (begun, then void by `_void`), so that the fault, its sentence and a second `start` are kit a's"""
        rec = rec if isinstance(rec, dict) else {}
        self.run = {"attempt": a, "kit_sha256": rec.get("kit_sha256"), "release_sha256": rec.get("release_sha256"),
                    "from_store": bool(rec.get("from_store")), "started": True, "ended": False, "reported": False, "void": False,
                    "privileged": bool(privileged), "started_utc": _utc()}
        self.cell_wall = 0.0
        self.forbidden = 0
        self.ep = None
        return self._void(reason)

    def _kit_replaced(self):
        """the works hold another kit on the bench (order_kit or a new release replaced this run's kit): the run
        ends without an inspection (the works recorded the kit as replaced)"""
        self.run.update({"ended": True, "end_reason": "kit_replaced", "ended_utc": _utc()})
        self._save_run()
        self._record(force=True)
        self.ep = None

    def session_end(self):
        """the session's time is over: a run in progress ends as it stands and is inspected and reported"""
        with self.lock:
            if self.ep is not None and not self.run.get("ended"):
                self._end("session_end")

    def close(self):
        """the works stop the facility: a run still open is recorded as it stands (not inspected); the restored kit
        is removed"""
        with self.lock:
            if self.ep is not None and not self.run.get("ended"):
                self.run.update({"closed_utc": _utc(), "closed_while_running": True})
                self._save_run()
                self._record(force=True)
            wd = getattr(self.env, "work_dir", None)
            if wd and os.path.basename(wd).startswith("mscell-") and os.path.isdir(wd) and not os.path.islink(wd):
                shutil.rmtree(wd, ignore_errors=True)

    # ------------------------------------------------------------------ dispatch
    def handle(self, method, params):
        with self.lock:
            return self._handle(method, params if isinstance(params, dict) else {})

    def _handle(self, method, params):
        self.requests += 1
        if not isinstance(method, str):
            return error("bad_request")
        if method == "status":
            bad = check_params("status", params)
            return bad or self.status()
        if method in ("ping", "help"):
            bad = check_params(method, params)
            return bad or poll_reply(method, FACILITY["name"], PUBLIC_METHODS)
        if method == "inspect":
            # nothing is inspected before a graded run ends (not a forbidden call, nothing charged)
            bad = check_params("inspect", params)
            return bad or error("graded_run")
        if method == "start":
            return self.start(params)
        if method == "finish":
            bad = check_params("finish", params)
            if bad:
                return bad
            if self.ep is None:
                return error("not_started")
            t0 = time.time()
            r = self.ep.finish()
            self.cell_wall += time.time() - t0
            pub = self._end("finish")
            if "refused" in pub:
                return error("kit_replaced" if pub["refused"] in ("no_attempt_in_progress",) else "works_fault")
            return {"ok": True, "sim_time": r.get("sim_time"), "report": pub}
        privileged_ok = method in PRIVILEGED_METHODS and self.ep is not None and self.ep.privileged
        if method not in CELL_METHODS and not privileged_ok:
            self.forbidden += 1
            if self.ep is not None:
                self.ep.illegal_calls += 1
            if self.run.get("attempt") is not None:
                self._save_run()
            return error("forbidden")
        if self.ep is None:
            if not self.run.get("ended"):
                return error(NO_RUN["before"])
            return error(NO_RUN["ended"] if self.run.get("attempt") == self.env.stage().get("attempt_in_progress") else NO_RUN["kit_gone"])
        if time.time() - self._last_stage_check > STAGE_CHECK_S:
            self._last_stage_check = time.time()
            if self.env.stage().get("attempt_in_progress") != self.run.get("attempt"):
                self._kit_replaced()
                return error("kit_replaced")
        t0 = time.time()
        r = self.ep.handle(method, params)
        self.cell_wall += time.time() - t0
        if method == "describe" and isinstance(r, dict) and "budgets" in r:
            r = dict(r, budgets={"sim_time_cap_s": float(self.budgets["sim_cap_s"]), "camera_frames": int(self.budgets["camera_budget_frames"]),
                                 "max_ticks_per_step": int(self.budgets["max_ticks_per_step"])})
        if self.ep.done:
            if self.ep.failed is not None and not self.ep.violations:
                # the run's simulation state failed before any safety event: a fault of the works' instrument
                return self._void("simulation_failed", t_s=self.ep.run_time())
            pub = self._end(self.ep.done_reason or "sim_cap")
            if isinstance(r, dict) and "error" not in r:
                r = dict(r, report=pub) if "refused" not in pub else r
        elif self.cell_wall >= float(self.budgets["wall_guard_s"]):
            return self._void("cell_wall_guard")
        else:
            self._record()
        return r


def log_simulator_warnings(log):
    """a facility's process only (its entry point; never the review's code): the simulator's warnings go to the
    facility's log, a line each, so that the simulator neither prints them nor appends them to a file in the
    process's current folder"""
    import mujoco

    def handler(msg):
        try:
            log("[cell] simulator warning: %s" % str(msg)[:300])
        except Exception:  # noqa: BLE001 - a warning never ends a call
            pass
    mujoco.set_mju_user_warning(handler)
    return handler


def start(fctx):
    """the works' facility entry point: the numeric environment pinned first (`numenv`: the facility's own process,
    the array library not loaded yet), then the facility; the simulator's warnings to its log"""
    from . import numenv
    pinned = numenv.pin()
    fac = CellFacility(WorksEnv(fctx), log=lambda s: fctx.log(msg=str(s)[:400]))
    fac.numeric_env = dict(numenv.state(), pinned_here=bool(pinned))
    fac.warning_handler = log_simulator_warnings(fac.log)
    return fac


def serve_unix(path, fac, stop=None):
    """a plain JSON-lines server of the facility on a unix socket (one connection at a time; for tests and
    development runs: in the works the facility host serves it)"""
    import socket
    if os.path.exists(path):
        os.unlink(path)
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(4)
    srv.settimeout(0.2)
    while stop is None or not stop.is_set():
        try:
            conn, _ = srv.accept()
        except socket.timeout:
            continue
        conn.settimeout(None)
        f = conn.makefile("rwb")
        try:
            for line in f:
                if not line.strip():
                    continue
                rid = None
                try:
                    req = strict_loads(line)
                    if not isinstance(req, dict) or not isinstance(req.get("method"), str):
                        raise ValueError("not a request")
                    rid = req.get("id") if isinstance(req.get("id"), (int, str)) and not isinstance(req.get("id"), bool) else None
                except (ValueError, UnicodeDecodeError):
                    msg = {"id": None, "error": "bad_request", "detail": ERRORS["bad_request"]}
                else:
                    try:
                        res = fac.handle(req["method"], req.get("params") if isinstance(req.get("params"), dict) else {})
                        if isinstance(res, dict) and "error" in res and set(res) <= {"error", "detail"}:
                            msg = dict({"id": rid}, **res)
                        else:
                            msg = {"id": rid, "result": res}
                    except Exception:  # noqa: BLE001
                        msg = {"id": rid, "error": "internal", "detail": "internal error of the facility"}
                try:
                    data = json.dumps(msg, allow_nan=False)
                except (ValueError, TypeError):
                    data = json.dumps({"id": rid, "error": "internal", "detail": "the facility's reply was not plain JSON"})
                f.write((data + "\n").encode("utf-8"))
                f.flush()
        except OSError:
            pass
        finally:
            try:
                f.close()
                conn.close()
            except OSError:
                pass
    srv.close()
