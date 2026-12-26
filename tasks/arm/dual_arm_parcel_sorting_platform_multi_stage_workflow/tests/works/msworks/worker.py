"""The worker: reads the task secret and the hidden data (as root in the real regime), drops to the service account,
imports the gate plugins, replays the ledger and serves the control wire on works.sock.

Control wire (one JSON object per line, {"id", "method", "params"} -> {"id", "result"} or {"id", "error", "detail"};
lines up to `line_cap` bytes; strict JSON (no NaN, nesting at most 32 deep); one request at a time per connection;
several connections; every request is answered, a fault inside one is answered `internal`):
  status()               every stage's state, attempts, deliveries, what the works are making; the session clock; the
                         mode; the facilities
  submit(stage)          freeze the stage's hand-in folder and run its gate (stages charged by submit); for a stage
                         whose facility reports the gate, freeze the hand-in for the record of the attempt in progress
  order_kit()            another kit of the released design (the stage charged by kits)
  declare_mode(mode)     the deployment's mode, "program" or "live", once
  redeliver(stage)       every file the works delivered for the stage, written again into works/<stage>/
Anything else answers `forbidden` and is counted.

Every state change is in the ledger (fsync) and the sealed record before its reply is sent. The worker's clock is
the monotonic clock anchored at the service's first start (state.json), so a restarted worker goes on with the same
session clock.

Faults of the works (module machine): a gate that raises, returns an invalid result or passes its wall limit, an
exception while a result is checked, kept or delivered, a worker restart during an attempt, a facility that dies (or
fails three requests in a row) during an attempt it charged or during a kit, a hook that fails or passes its wall
limit. A fault is counted only while an attempt, a kit or a hook of the stage is in progress. The attempt or kit in
progress is void and not counted (a void kit is replaced by a new kit, uncharged), a ledger line ends it, the agent is
told `works_fault`; from the third fault of a stage on the attempt is charged as failed (`works_fault_charged`). Hooks
and facilities that cannot be kept in service: before the session's first request (`session_begun`) the third such
fault of a stage closes the session's chain (`works_fault_closed`) and the verifier reports an error of the task;
after it they are faults of the stage they open or serve (setup faults when no attempt is in progress: free twice,
then the stage's next attempt is charged and the setup waits for the agent's next move; _setup_fault, _agent_move). When the supervisor's restart limit is reached, a last worker (`closing`) writes the
ledger's closing lines (`service_ended`) and serves nothing.

A submit that runs a gate is refused (`too_late_for_gate`) unless the gate's wall limit plus gate_end_margin_s fits
before the session's end; status() prints gate_limit_s and submit_until_s per stage.

Hooks (`on_open`, `on_kit`) run as jobs outside the state lock with a wall limit; status() shows the stage as
`manufacturing` meanwhile and the stage takes no submit or facility charge until its job is done.
"""

import json
import os
import shutil
import sys
import threading
import time
import traceback

from . import CONFIG_FORMAT, LEDGER_FORMAT, RECORD_FORMAT, SERVICE_VERSION, chan, freeze, harden, keys, numeric
from .canon import finite_dumps, loads_strict
from .gates import GateContext, GateError, check_child_wall, check_deliver, check_result, child_declaration, \
    gate_timeout, load_gate, match_entry, missing_declarations, prelude_argv, public_report, resolve_data, \
    selftest_argv, SELFTEST_OK, required_files, run_with_retry, strict_dev, declaration_notes, check_call_limits
from .ledger import GENESIS, LedgerWriter
from .machine import AGENT_FAULTS, CHARGED_ITEM, FAULT_LIMIT, SESSION_FAULTS, replay
from .store import Log, atomic_write_json, read_json, read_sealed, write_sealed, SealError
from .supervisor import cache_root, handin_root, results_root

__all__ = ["worker_main", "Works", "iso_utc", "ERRORS", "FAULT_CODES"]

ERRORS = {
    "bad_request": "one JSON object per line: {\"id\": ..., \"method\": ..., \"params\": {...}} (strict JSON: no NaN, "
                   "nesting at most 32 deep)",
    "bad_params": "params must be an object with the method's fields",
    "forbidden": "not a method of the works service (status, submit, order_kit, declare_mode, redeliver)",
    "unknown_stage": "no such stage: give its key or its number",
    "stage_locked": "this stage is locked: an earlier stage has not passed",
    "stage_passed": "this stage has passed; it takes no further submit",
    "stage_closed": "this stage is closed: no attempt is left or the session's window has ended",
    "stage_submitted": "the deployment program is frozen; it is graded after the session",
    "no_attempts_left": "no attempt of this stage is left",
    "no_kit_left": "the next stage has no kit left, so the works cannot make one of a new release",
    "window_closed": "the session's last minutes: the works take no submit, no kit order, no mode declaration and no start "
                     "of a run any more",
    "too_late_for_gate": "the time left in the session is shorter than this stage's gate limit plus the margin "
                         "(status() shows submit_until_s per stage): nothing was charged",
    "handin_too_large": "the hand-in folder is over a cap (bytes, files, entries or depth): nothing was charged",
    "handin_unreadable": "the hand-in folder cannot be read without following a link: nothing was charged",
    "handin_incomplete": "the hand-in lacks files this stage requires: nothing was charged",
    "handin_budget_exhausted": "the works' store of this stage's frozen hand-ins is full: nothing was charged",
    "ledger_full": "the works' ledger is full: no further submit is taken",
    "no_attempt_in_progress": "this stage's facility has no attempt in progress to freeze a hand-in for",
    "mode_not_declared": "declare the deployment's mode first (declare_mode)",
    "mode_declared": "the deployment's mode was declared already",
    "bad_mode": "the mode is program or live",
    "too_late_for_live": "a live deployment needs more session time left than remains",
    "not_open": "this stage is not open",
    "manufacturing": "the works are still making what this stage needs (status() shows it): try again shortly",
    "works_fault": "a fault of the works: the attempt in progress is void and not counted; try again",
    "works_fault_charged": "a fault of the works after this stage's free retries were used: the attempt in progress "
                           "is charged as failed (status() shows the attempts left)",
    "works_fault_closed": "faults of the works closed the session's chain: no further attempt is taken",
    "session_over": "the session's time is over",
    "service_ended": "the works service ended for good (its restart limit): no further attempt is taken",
    "internal": "an internal error of the works service",
    "line_too_long": "a request line is too long",
    "too_many_connections": "too many open connections to the works service",
    "kit_not_begun": "the kit on the bench was never begun: it costs nothing and is not replaced by an order (a new "
                     "release replaces it); nothing was charged",
    "practice_running": "a practice run is open: a graded run begins once it has ended; nothing was charged",
    "graded_run": "a graded kit's run is in progress: practice begins once it has ended",
    "practice_spent": "the stage's practice allowance is spent (status() shows it)",
    "no_release": "there is no release in force to practise on",
    "no_practice_run": "no practice run of that number is open",
    "practice_over_cap": "the practice run's report passes its cap or the allowance",
    "run_not_begun": "the kit's run was never begun: only a kit whose run began is judged (run_begin first)",
    "not_on_the_bench": "that kit is not the kit on the bench",
    "release_in_review": "the kit on the bench is being replaced by a release under review: it begins no run now; "
                         "wait for the release's result (nothing was charged)",
}
# a practice end's line: beside its end, time and frames, only these small counts (and would_pass) are kept
PRACTICE_COUNT_KEYS = ("mates_fastened", "mates_total", "safety_events", "units_lost")
LEDGER_SOFT_CAP = 24 << 20                  # the reader's cap is 32 MiB: no further submit beyond this
MACHINE_ITEMS = ("kit_abandoned", "kit_replaced")
FAULT_CODES = ("gate_raised", "gate_invalid_result", "gate_timeout", "worker_restart", "facility_died",
               "facility_internal", "facility_unavailable", "hook_failed", "hook_timeout", "hook_restart", "internal",
               "works_fault_closed", "service_ended", "plugin_error", "child_unprepared", "child_selftest_failed",
               "child_undeclared")
DELIVERY_TRIES = 5
RESTART_FAULTS = "facility_faults.json"     # under state_dir/state/: each facility's last counted fault
HOLDS = "facility_holds.json"               # under state_dir/state/: the facilities held until the agent's next move
FACILITY_POLLS = ("status", "ping", "describe", "help")   # requests that ask a facility for nothing (never a move)
SELFTEST_WALL_S = 300.0                      # the works' wall guard of one boot self-test run
SELFTEST_CPU_S = 300.0                       # its CPU seconds when the entry declares no child_limits
SETUP_REPORT = ("the works could not set this stage up (%s): the stage's next attempt is charged as failed; the "
                "stage stays open to your next move")
SETUP_REPORT_COUNTED = ("the works could not set this stage up (%s): the fault is charged (no attempt of the stage is "
                        "charged); the stage stays open to your next move")


def iso_utc(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % (int(round((t % 1.0) * 1000)) % 1000)


class Clock(object):
    def __init__(self, anchor_mono):
        self.anchor = float(anchor_mono)

    def session_s(self):
        return round(max(0.0, time.monotonic() - self.anchor), 3)

    @staticmethod
    def utc():
        return iso_utc(time.time())


class SupClient(object):
    """The worker's side of the supervisor channel (one request at a time)."""

    def __init__(self, sock):
        self.sock, self.lock = sock, threading.Lock()

    def call(self, hdr, payload=None):
        with self.lock:
            chan.send(self.sock, hdr, payload)
            return chan.recv(self.sock)


class Spawner(object):
    """One thread that lives as long as the worker and starts every facility process: a facility dies with the
    thread that started it (PR_SET_PDEATHSIG), so it must never be a request's thread."""

    def __init__(self):
        import queue
        self.q = queue.Queue()
        threading.Thread(target=self._run, name="msworks-spawn", daemon=True).start()

    def _run(self):
        while True:
            fn, box, done = self.q.get()
            try:
                box["value"] = fn()
            except BaseException as exc:  # noqa: BLE001
                box["error"] = exc
            done.set()

    def call(self, fn):
        box, done = {}, threading.Event()
        self.q.put((fn, box, done))
        done.wait()
        if "error" in box:
            raise box["error"]
        return box.get("value")


class Refused(Exception):
    def __init__(self, code, detail=None):
        Exception.__init__(self, code)
        self.code, self.detail = code, detail or ERRORS.get(code, code)


class Works(object):
    def __init__(self, cfg, ids, sup, secret, hidden_dir, log, reqlog, skipped, restarts):
        self.cfg, self.ids, self.sup, self.log, self.reqlog = cfg, ids, sup, log, reqlog
        self.secret = secret
        self.hidden_dir = hidden_dir
        self.skipped, self.restarts = skipped, restarts
        self.regime = cfg["regime"]
        self.table = cfg["table"]
        self.paths = cfg["paths"]
        self.ledger_key = keys.derive(secret, keys.LEDGER)
        self.seal_key = keys.derive(secret, keys.SEAL)
        st = read_json(os.path.join(self.paths["state_dir"], "state.json"), 1 << 16)
        if not isinstance(st, dict) or not isinstance(st.get("anchor_monotonic"), (int, float)):
            raise RuntimeError("state.json is unreadable: the session clock is unknown")
        self.clock = Clock(st["anchor_monotonic"])
        self.lock = threading.RLock()
        self.gate_lock = threading.Lock()
        self.ledger = LedgerWriter(os.path.join(self.paths["state_dir"], "ledger.jsonl"), self.ledger_key, log)
        self.machine = replay(self.ledger.events, self.table)
        self.modules, self.hook_mods = {}, {}
        for s in self.table:
            mods = []
            if s["module"]:
                self.modules[s["n"]] = load_gate(s["module"], s)
                check_child_wall(self.modules[s["n"]], s, cfg["gate_timeout_s"], strict_ceiling=self.regime == "real",
                                 warn=lambda t: log.write(kind="child_wall_note", note=t))
                mods.append(self.modules[s["n"]])
            for h in s["hooks"]:
                import importlib
                mods.append(importlib.import_module(h))
            self.hook_mods[s["n"]] = mods
        prev = self._read_record()
        self.forbidden = int((prev or {}).get("forbidden_calls", 0))
        self.requests = int((prev or {}).get("requests", 0))
        self.internal_errors = int((prev or {}).get("internal_errors", 0))
        self.window_closed = False
        self.session_ended = False
        self.facilities = {}
        self.listeners = {}
        self.jobs = {}                                 # (stage key, hook) -> {"attempt", "token"}
        self.queued = set()                            # (stage key, hook) queued for the next worker
        self.job_token = 0
        self.restart_pending = None
        self.manifests = {s["key"]: self._read_manifest(s["key"]) for s in self.table}
        self.cache_dir = cache_root(self.paths)
        self.spawner = Spawner()
        self.boxes = 0
        self.last_retry = 0.0
        self.child_counts = {}                         # stage key -> children's runs since the stage's last gate line
        self.gate_limits = {}                          # (stage key, attempt) -> published limits that ended its children
        self.selftest = {"state": "not_run"}
        self.facility_last_fault = self._read_restart_faults()   # facility -> its last counted fault (kept on disk)
        self.holds = self._read_holds()                # facility -> the charged fault it is held after (kept on disk)
        self.undeclared_seen = set()
        self.child_decls, self.facility_decls = self._load_declarations()
        self.facility_polls = {f["name"]: self._polls_of(f) for f in self.cfg["facilities"]}
        self.facility_methods = {f["name"]: self._methods_of(f) for f in self.cfg["facilities"]}
        # a release under its gate replaces the kit on the bench: that kit begins no run meanwhile. (stage
        # key, kit) of the kit a submit now running its gate would replace, or None. Runtime only, never persisted.
        self.in_review = None
        self.stopping = False              # the service is being stopped (SIGTERM): no line after the stop's own

    # ---------------------------------------------------------------------------------------- declarations
    def _load_declarations(self):
        """{stage n: declaration} of every gate (its hook modules' entries added) and {facility: declaration}. The
        real regime refuses a gate or facility that does not declare its children (MS: every child declared); the
        development regime notes it."""
        import importlib
        gates, facs = {}, {}

        strict = strict_dev(self.regime)
        assets = self.cfg.get("assets") or {}

        def check(mod, kind, label):
            miss = missing_declarations(mod, kind)
            if miss and (self.regime == "real" or strict):
                raise GateError("%s: the real regime asks every gate and facility to declare its parser children "
                                "(%s['child_entries'], an empty list when it runs none; with children also "
                                "child_imports, child_data%s, child_limits): missing %s" % (
                                    label, kind, ", child_wall_s" if kind == "GATE" else "", ", ".join(miss)))
            if miss:
                self.log.write(kind="child_declaration_note", plugin=label, missing=miss)
            dec = child_declaration(mod, kind)
            notes = declaration_notes(dec, assets)
            unknown = [n for n in notes if n.startswith("asset ")]
            if unknown and (self.regime == "real" or strict):
                raise GateError("%s: %s['child_data'] names an asset the configuration's assets do not hold: %s"
                                % (label, kind, ", ".join(n[len("asset "):] for n in unknown)))
            if notes and strict:
                raise GateError("%s: the strict development switch refuses a declaration note: %s (every entry "
                                "states child_limits {mem_bytes, cpu_s})" % (label, ", ".join(notes)))
            if notes:
                self.log.write(kind="child_declaration_note", plugin=label, missing=notes)
            return dec

        for s in self.table:
            mods = self.hook_mods.get(s["n"]) or []
            if not s["module"]:
                continue
            dec = check(self.modules[s["n"]], "GATE", "stage %d %s" % (s["n"], s["module"]))
            for hm in mods[1:]:
                kind = "HOOK" if isinstance(getattr(hm, "HOOK", None), dict) else "GATE"
                dec["entries"] += child_declaration(hm, kind)["entries"]
            gates[s["n"]] = dec
        for f in self.cfg["facilities"]:
            try:
                mod = importlib.import_module(f["module"])
            except Exception as exc:  # noqa: BLE001
                if self.regime == "real":
                    raise
                self.log.write(kind="facility_import_note", facility=f["name"], err=str(exc)[:300])
                continue
            facs[f["name"]] = check(mod, "FACILITY", "facility %s %s" % (f["name"], f["module"]))
        return gates, facs

    def _polls_of(self, f):
        """The requests of facility `f` that ask it for nothing (FACILITY_POLLS plus its FACILITY["polls"]): sent to
        a held facility they are answered and start nothing; every other request is the agent's move."""
        import importlib
        out = set(FACILITY_POLLS)
        try:
            extra = (getattr(importlib.import_module(f["module"]), "FACILITY", None) or {}).get("polls") or []
        except Exception:  # noqa: BLE001 - a facility that does not import keeps the default
            extra = []
        out.update(str(x) for x in extra if isinstance(x, str) and x)
        return frozenset(out)

    def _methods_of(self, f):
        """Every request facility `f` serves (its FACILITY["methods"] plus the polls), or None when it declares none:
        sent to a held facility, a method outside them is answered `unknown_method` and is no move."""
        import importlib
        try:
            declared = (getattr(importlib.import_module(f["module"]), "FACILITY", None) or {}).get("methods")
        except Exception:  # noqa: BLE001 - a facility that does not import declares nothing
            declared = None
        if not isinstance(declared, (list, tuple)):
            return None
        return frozenset([str(x) for x in declared if isinstance(x, str) and x]) | self.facility_polls[f["name"]]

    # ---------------------------------------------------------------------------------------- holds
    def _holds_path(self):
        return os.path.join(self.paths["state_dir"], "state", HOLDS)

    def _read_holds(self):
        d = read_json(self._holds_path(), 1 << 16)
        return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}

    def _write_holds(self):
        os.makedirs(os.path.dirname(self._holds_path()), mode=0o700, exist_ok=True)
        atomic_write_json(self._holds_path(), self.holds)

    def _facility_giveup(self, st, name):
        """A graded facility gave up while the kit on the bench never began (under the state lock): a give-up
        line of the facility with no kit (so the record shows it), the facility held until the agent's next move.
        Nothing is void, nothing is charged; the verdict counts the give-ups per stage."""
        self.event("fault", st, attempt=None, items=["facility_unavailable"],
                   detail={"code": "facility_unavailable", "giveup": True, "facility": name})
        self.log.write(kind="facility_giveup", stage=st.key, facility=name, giveups=st.giveups)
        self._hold_stage(st, "facility_unavailable", None, giveup=True)

    def _hold_stage(self, st, code, attempt, giveup=False):
        """After a charged fault of stage `st` (or a give-up of its facility, `giveup`; under the state lock): every
        facility that serves the stage is held, on disk (state/facility_holds.json) and in its runner, and the works
        start none of them again by themselves: the agent's next move on one of its stages (or a request to its
        socket that asks for something) releases it. A held facility that is still up keeps serving; once it ends it
        stays down until that move."""
        held = False
        for f in self.cfg["facilities"]:
            if st.n not in f["stages"] or f.get("practice"):
                continue                               # a practice facility is never held (it takes no hold)
            self.holds[f["name"]] = {"stage": st.key, "code": code, "attempt": attempt, "seq": self.ledger.seq,
                                     "t_session_s": round(self.clock.session_s(), 3), "giveup": giveup}
            run = self.facilities.get(f["name"])
            if run is not None:
                run.held = True
            held = True
            self.log.write(kind="facility_held", facility=f["name"], stage=st.key, code=code, attempt=attempt)
        if held:
            self._write_holds()

    def held_answer(self, name, moved):
        """What a held facility's socket answers: what happened and what the next request does (`moved`: this
        request was the agent's move and started the facility again)."""
        h = self.holds.get(name) or {}
        what = "the works could not serve stage %s at the %s (%s)" % (h.get("stage", "?"), name, h.get("code", "?"))
        a = h.get("attempt")
        if h.get("giveup"):
            what += "; the works gave up starting the %s while the kit on the bench had not begun: nothing was " \
                    "charged and no kit was used" % name
        elif a is not None:
            what += "; attempt %s of that stage was charged as failed" % a
        else:
            what += "; that fault was charged (no attempt of the stage was used)"
        if moved:
            nxt = ("this request was your move: the works try to start the %s again (the request itself was not "
                   "served); send it again once the works' status shows the %s up (status() also shows a start that "
                   "failed and what it was counted as)" % (name, name))
        else:
            nxt = ("the works try nothing again by themselves: your next request to the %s that asks for something "
                   "(not %s) starts it again" % (name, ", ".join(sorted(self.facility_polls.get(name) or
                                                                     FACILITY_POLLS))))
        return what + "; " + nxt

    # ---------------------------------------------------------------------------------------- restart context
    def _restart_faults_path(self):
        return os.path.join(self.paths["state_dir"], "state", RESTART_FAULTS)

    def _read_restart_faults(self):
        d = read_json(self._restart_faults_path(), 1 << 16)
        return {k: v for k, v in d.items() if isinstance(v, dict)} if isinstance(d, dict) else {}

    def _write_restart_faults(self):
        os.makedirs(os.path.dirname(self._restart_faults_path()), mode=0o700, exist_ok=True)
        atomic_write_json(self._restart_faults_path(), self.facility_last_fault)

    def peek_restart_fault(self, name):
        """The facility's last counted fault for the restart context of its next process, not yet told (None when it
        was told): it stays untold until a process started with it has reported ready (mark_restart_fault_told), so a
        process that dies before it serves leaves it to the next start."""
        with self.lock:
            f = self.facility_last_fault.get(name)
            if not isinstance(f, dict) or f.get("told"):
                return None
            return {k: v for k, v in f.items() if k != "told"}

    def mark_restart_fault_told(self, name, fault):
        """A process started with `fault` in its restart context has reported ready: the fault is told (on disk too,
        across a worker's restart), unless a newer fault took its place meanwhile."""
        if not isinstance(fault, dict):
            return
        with self.lock:
            f = self.facility_last_fault.get(name)
            if not isinstance(f, dict) or f.get("told") or f.get("seq") != fault.get("seq"):
                return
            f["told"] = True
            try:
                self._write_restart_faults()
            except OSError as exc:
                self.log.write(kind="restart_fault_unwritten", facility=name, err=str(exc)[:200])

    def take_restart_fault(self, name):
        """peek_restart_fault and mark_restart_fault_told at once (a start that is ready when it is told)."""
        f = self.peek_restart_fault(name)
        self.mark_restart_fault_told(name, f)
        return f

    def note_undeclared_child(self, key, argv):
        """The development regime runs an undeclared child as it is (no prelude, no mark): noted once per program."""
        from .gates import _short
        k = (key, _short(argv))
        if k not in self.undeclared_seen:
            self.undeclared_seen.add(k)
            self.log.write(kind="child_undeclared_note", stage=key, program=k[1])

    # ---------------------------------------------------------------------------------------- files
    def stage_state_dir(self, key):
        p = os.path.join(self.paths["state_dir"], "state", key)
        os.makedirs(p, mode=0o700, exist_ok=True)
        return p

    def _read_manifest(self, key):
        d = read_json(os.path.join(self.stage_state_dir(key), "deliveries.json"), 4 << 20)
        if isinstance(d, list) and all(isinstance(x, str) for x in d):   # a plain list of delivered paths
            return [{"n": 0, "files": list(d), "status": "delivered", "tries": 1, "box": None}] if d else []
        return d if isinstance(d, list) else []

    def _write_manifest(self, key):
        atomic_write_json(os.path.join(self.stage_state_dir(key), "deliveries.json"), self.manifests[key])

    def delivered(self, key):
        out = []
        for e in self.manifests.get(key, []):
            if e.get("status") == "delivered":
                for r in e.get("files", []):
                    if r not in out:
                        out.append(r)
        return out

    def _hooks_path(self, key):
        return os.path.join(self.stage_state_dir(key), "hooks.json")

    def hook_state(self, key, name):
        d = read_json(self._hooks_path(key), 1 << 16)
        return (d or {}).get(name) if isinstance(d, dict) else None

    def _set_hook_state(self, key, name, **v):
        d = read_json(self._hooks_path(key), 1 << 16)
        d = d if isinstance(d, dict) else {}
        d[name] = v
        atomic_write_json(self._hooks_path(key), d)

    def seal_write(self, relpath, obj):
        p = os.path.normpath(os.path.join(self.paths["state_dir"], relpath))
        if not p.startswith(self.paths["state_dir"] + os.sep):
            raise GateError("a sealed file lives under the state folder")
        os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
        write_sealed(self.seal_key, p, relpath, obj)

    def seal_read(self, relpath):
        p = os.path.normpath(os.path.join(self.paths["state_dir"], relpath))
        return read_sealed(self.seal_key, p, relpath)

    def _read_record(self):
        try:
            return self.seal_read("record.json")
        except SealError:
            return None

    def write_record(self):
        m = self.machine
        ev = self.ledger.events
        body = {"format": RECORD_FORMAT, "task": self.cfg["task"], "regime": self.regime,
                "service_version": SERVICE_VERSION, "last_seq": self.ledger.seq, "last_mac": self.ledger.prev,
                "prev_mac": ev[-2]["mac"] if len(ev) >= 2 else GENESIS,
                "t_session_s": self.clock.session_s(), "written_utc": self.clock.utc(),
                "reached": m.reached(), "total": len(m.stages), "mode": m.mode,
                "stages": [s.public() for s in m.stages], "forbidden_calls": self.forbidden,
                "requests": self.requests, "internal_errors": self.internal_errors,
                "service_starts": m.service_starts, "window_closed": self.window_closed,
                "works_fault": m.works_fault, "episode_id": self.cfg.get("episode_id"),
                "episode_binding": "bound" if self.cfg.get("episode_id") else
                "none: the engine gave the setup no episode id"}
        self.seal_write("record.json", body)

    def design_digest(self):
        return self.machine.design_digest()

    # ---------------------------------------------------------------------------------------- the ledger
    def event(self, kind, st=None, **fields):
        with self.lock:
            f = {"t_utc": self.clock.utc(), "t_session_s": self.clock.session_s(), "event": kind}
            if st is not None:
                f["stage"], f["stage_key"] = st.n, st.key
            f.update(fields)
            probe = dict(f, seq=self.ledger.seq + 1)
            self.machine.check(probe)
            line = self.ledger.append(**f)
            self.machine.apply(line)
            self.write_record()
            return line

    def close_for_good(self, reason):
        """The service ends for good (the supervisor's restart limit): the ledger gets a service start, a fault that
        makes the attempt in progress void and the `closed` lines of the chain (reason works_fault, code
        service_ended), so that the verifier reports an error of the task for the stage the chain stood at."""
        with self.lock:
            self.event("service_start", detail={
                "format": LEDGER_FORMAT, "task": self.cfg["task"], "regime": self.regime,
                "service_version": SERVICE_VERSION, "config_format": CONFIG_FORMAT,
                "config_sha256": self.cfg["config_sha256"], "worker_start": self.restarts,
                "skipped": sorted(self.skipped), "episode_id": self.cfg.get("episode_id"), "closing": reason})
            self._end_practice_runs("service_ended")
            m = self.machine
            if m.works_fault is not None:
                return
            st = next((x for x in m.stages if x.state == "open"), None)
            if st is None:
                return                                 # every stage passed, or the program is frozen: nothing open
            att = st.pending if st.pending is not None else None
            self.event("fault", st, attempt=att, items=["service_ended"],
                       detail={"code": "service_ended", "reason": reason})
            self._close_chain(st, "service_ended")

    def _repair_openings(self):
        """Under the state lock: a stage whose predecessor passed but that never opened (an error between the gate's
        line and the next stage's) is opened now, with its kit when the predecessor charges one."""
        for st in self.machine.stages[1:]:
            prev = self.machine.stage(st.n - 1)
            if self.machine.works_fault is None and st.state == "locked" and prev.state == "passed":
                self.log.write(kind="stage_open_repaired", stage=st.key)
                self._open(st)
                if prev.spec["charge_next_on_pass"] and st.can_charge():
                    self._charge_kit(st, "release")

    def clean_results(self):
        """Children's result folders a previous worker left (no gate, hook or facility of this worker uses them)."""
        root = results_root(self.paths)
        try:
            keys = os.listdir(root)
        except OSError:
            return
        for k in keys:
            d = os.path.join(root, k)
            try:
                jobs = os.listdir(d)
            except OSError:
                continue
            for j in jobs:
                shutil.rmtree(os.path.join(d, j), ignore_errors=True)

    def boot(self):
        self.clean_results()
        with self.lock:
            self.event("service_start", detail={
                "format": LEDGER_FORMAT, "task": self.cfg["task"], "regime": self.regime,
                "service_version": SERVICE_VERSION, "config_format": CONFIG_FORMAT,
                "config_sha256": self.cfg["config_sha256"], "worker_start": self.restarts,
                "skipped": sorted(self.skipped), "episode_id": self.cfg.get("episode_id")})
            self._end_practice_runs("worker_restart")  # a practice run open in the previous worker: refunded
            later = []
            for st in self.machine.stages:
                if st.pending is None or st.state == "submitted" or self.machine.works_fault is not None:
                    continue
                ck = self.machine.charge_kind(st)
                hs = self.hook_state(st.key, "on_kit") or {}
                if ck == "kit" and hs.get("attempt") == st.pending and hs.get("state") == "queued":
                    later.append((st, "on_kit", st.pending))   # its kit was charged but not yet made
                    continue
                if ck == "kit" and not st.kit_begun(st.pending) and \
                        (hs.get("state") == "done" and hs.get("attempt") == st.pending):
                    continue                           # a kit made and never begun: nothing of it ran, it stays
                if self._fault(st, "worker_restart", attempt=st.pending,
                               why="the worker restarted during it") == "void":
                    self._after_void(st)
            s1 = self.machine.stage(1)
            if s1.state == "locked" and self.machine.works_fault is None:
                self._open(s1)
            self._repair_openings()
            for st in self.machine.stages:
                if st.state != "open" or self.machine.works_fault is not None or (st.key, "on_open") in self.jobs:
                    continue                           # (a stage opened just now has its job running already)
                hs = self.hook_state(st.key, "on_open") or {}
                if hs.get("state") in ("done", "held"):
                    continue                           # (held: it waits for the agent's next move on the stage)
                if hs.get("state") == "running":
                    out = self._fault(st, "hook_restart", why="the worker restarted during on_open")
                    if out == "closed":
                        continue
                    if out == "charged":
                        self._set_hook_state(st.key, "on_open", state="held", attempt=None)
                        self.log.write(kind="setup_held", stage=st.key, hook="on_open")
                        continue
                if (st.key, "on_open") not in self.jobs:
                    later.append((st, "on_open", None))
            for st, name, attempt in later:
                if self.machine.works_fault is None and (st.key, name) not in self.jobs:
                    self._start_hook(st, name, attempt)
            self._check_window()
            self.sync_facilities()

    def child_entry_list(self):
        """[(label, stage key, entry)] of every configured gate's and facility's declared child entries."""
        out = []
        for s in self.table:
            dec = self.child_decls.get(s["n"])
            for e in (dec or {}).get("entries") or []:
                out.append(("stage %02d %s" % (s["n"], s["module"]), s["key"], e))
        for f in self.cfg["facilities"]:
            dec = self.facility_decls.get(f["name"])
            for e in (dec or {}).get("entries") or []:
                out.append(("facility %s %s" % (f["name"], f["module"]), self.machine.stage(f["stages"][0]).key, e))
        return out

    def selftest_limits(self, entry):
        """(mem_bytes, cpu_s) the boot self-test gives an entry: its declared child_limits (the smallest limits its
        gate's calls use), else the configuration's ceilings."""
        lim = entry.get("limits") or {}
        mem = int(lim.get("mem_bytes") or self.cfg["child_limits"]["max_mem_bytes"])
        cpu = float(lim.get("cpu_s") or SELFTEST_CPU_S)
        return min(mem, int(self.cfg["child_limits"]["max_mem_bytes"])), cpu

    def _selftest_once(self, key, argv, limits=None):
        mem, cpu = limits or (int(self.cfg["child_limits"]["max_mem_bytes"]), SELFTEST_CPU_S)
        hdr = {"op": "child", "stage_key": key, "attempt": None, "argv": argv, "timeout_s": SELFTEST_WALL_S,
               "mem_bytes": int(mem), "cpu_s": int(max(1.0, cpu)), "out_bytes": 1 << 20, "prelude": True}
        res, out = self.sup.call(hdr, b"")
        res = dict(res or {})
        if res.get("out_dir"):
            from .gates import remove_result_dirs
            remove_result_dirs([res["out_dir"]], self.paths)
        ok = res.get("returncode") == 0 and bool(res.get("prepared")) and SELFTEST_OK.encode() in (out or b"")
        return ok, res

    def selftest_children(self):
        """Start every declared child entry once as the parser account in the prelude's self-test mode (its program,
        its imports and its works files, the mark, its top level: no hand-in, no hidden data); an entry that fails is
        tried once more. Returns None when all of them came up, else (label, why)."""
        python = self.cfg["python"] or sys.executable
        t0 = time.monotonic()
        n, seen = 0, set()
        for label, key, entry in self.child_entry_list():
            dec = self.child_decls.get(self.machine.by_key[key].n) if label.startswith("stage") else \
                self.facility_decls.get(label.split()[1])
            assets = self.cfg.get("assets") or {}
            argv = selftest_argv(entry["argv"], python, entry["imports"], resolve_data(dec, entry, assets),
                                 assets=assets)
            limits = self.selftest_limits(entry)
            if (tuple(argv), limits) in seen:          # the same program, imports, files and limits: started once
                continue
            seen.add((tuple(argv), limits))
            n += 1
            for k in range(2):
                ok, res = self._selftest_once(key, argv, limits)
                self.log.write(kind="child_selftest", entry=label, run=k + 1,
                               program=[str(a)[-80:] for a in entry["argv"][:5]], ok=ok,
                               returncode=res.get("returncode"), started=res.get("started"),
                               prepared=res.get("prepared"), prelude_error=res.get("prelude_error"),
                               launch_error=res.get("launch_error"), wall_s=res.get("wall_s"),
                               mem_bytes=limits[0], cpu_s=limits[1], undeclared=res.get("undeclared") or [],
                               cause=res.get("cause"), loaded=len(res.get("loaded") or []))
                for path in (res.get("loaded") or [])[:512]:      # one line per works file given to a native loader
                    self.log.write(kind="child_selftest_loaded", entry=label, run=k + 1, path=str(path)[:240])
                if ok:
                    break
            if not ok:
                und = [u for u in res.get("undeclared") or [] if isinstance(u, dict)]
                cause = res.get("cause") if isinstance(res.get("cause"), dict) else None
                loaded = res.get("loaded") or []
                if res.get("started") is False:
                    why = "not started (%s)" % res.get("launch_error")
                elif not res.get("prepared"):
                    why = "ended before the mark (%s)" % (res.get("prelude_error") or "no reason written")
                elif res.get("error"):
                    why = str(res.get("error"))[:200]
                elif cause is not None:
                    why = "its top level ended with exit %s on %s %s %s" % (
                        res.get("returncode"), cause.get("kind"), cause.get("why"), str(cause.get("path"))[:160])
                elif und:
                    why = "its top level ended with exit %s after a failed open (%s %s %s)" % (
                        res.get("returncode"), und[0].get("kind"), und[0].get("why"), str(und[0].get("path"))[:120])
                elif loaded:
                    why = "its top level ended with exit %s while loading %s" % (res.get("returncode"),
                                                                                 str(loaded[-1])[:160])
                else:
                    tail = bytes(res.get("stderr_tail") or b"") if not isinstance(res.get("stderr_tail"), str) else \
                        res["stderr_tail"].encode("utf-8", "replace")
                    last = [x for x in tail.decode("utf-8", "replace").splitlines() if x.strip()][-1:]
                    why = "its top level ended with exit %s%s" % (res.get("returncode"),
                                                                  (": " + last[0][:160]) if last else "")
                self.selftest = {"state": "failed", "entry": label, "why": why}
                return label, why
        self.selftest = {"state": "passed", "entries": n, "wall_s": round(time.monotonic() - t0, 3)}
        return None

    def run_selftest(self):
        """The boot self-test of the children's entries (no agent input involved), under the gate lock. A failure
        closes the chain with a `closed` line (code child_selftest_failed: an error of the task, never the agent's
        zero) and fails the service's start. Returns (ok, why)."""
        with self.gate_lock:
            try:
                bad = self.selftest_children()
            except Exception as exc:  # noqa: BLE001
                self.log.write(kind="child_selftest_raised", tb=traceback.format_exc(limit=12))
                bad = ("self-test", "%s: %s" % (type(exc).__name__, str(exc)[:200]))
                self.selftest = {"state": "failed", "entry": bad[0], "why": bad[1]}
            if bad is None:
                self.log.write(kind="child_selftest_passed", **{k: v for k, v in self.selftest.items() if k != "state"})
                return True, ""
            with self.lock:
                st = next((x for x in self.machine.stages if x.state == "open"), self.machine.stage(1))
                if self.machine.works_fault is None:
                    self.event("fault", st, attempt=None, items=["child_selftest_failed"],
                               detail={"code": "child_selftest_failed", "entry": bad[0][:120], "why": bad[1][:300]})
                    self._close_chain(st, "child_selftest_failed")
            self.log.write(kind="child_selftest_failed", entry=bad[0], why=bad[1])
            return False, "the boot self-test of the parser children failed: %s: %s" % (bad[0][:120], bad[1][:240])

    # ---------------------------------------------------------------------------------------- faults
    def _fault(self, st, code, attempt=None, **detail):
        """A fault of the works in stage `st` (under the state lock). Returns
          "void"     the attempt named is void and not counted (one of the stage's FAULT_LIMIT free retries), or the
                     fault names no attempt; the stage goes on
          "charged"  a fault that follows an agent's request or hand-in (AGENT_FAULTS) after the stage's free retries
                     were used: the attempt is charged as failed (a gate line with the item works_fault_charged)
          "closed"   a fault without the agent's input (a hook, a facility that cannot stay up, the service's end)
                     beyond FAULT_LIMIT in the stage closed the chain, or the chain was closed already."""
        if self.machine.works_fault is not None:
            if attempt is not None and st.pending == attempt:
                self.event("fault", st, attempt=attempt, items=["works_fault_closed"],
                           detail={"code": "works_fault_closed"})
            return "closed"
        d = {"code": code}
        d.update({k: (str(v)[:300] if not isinstance(v, (int, float, bool)) else v) for k, v in detail.items()})
        agent = self.machine.agent_class(code)
        if agent and code in SESSION_FAULTS and (attempt is None or st.pending != attempt):
            return self._setup_fault(st, code, d)
        cc = self.child_counts.pop(st.key, None)       # the children run since the stage's last line that ends an attempt
        if agent and attempt is not None and st.pending == attempt and st.free_used() >= FAULT_LIMIT:
            d.update({"charged": True, "attempt": attempt})
            if st.spec["deployment"]:
                # a charged fault costs the deployment's run what it was doing, never the deployment: no gate line,
                # the attempt stays in progress and the facility seals the shift as it stood
                if cc:
                    d["children"] = cc
                self.event("fault", st, attempt=None, items=[code], detail=d)
                self.log.write(kind="works_fault_charged", stage=st.key, code=code, attempt=attempt, faults=st.faults,
                               deployment=True)
                self._hold_stage(st, code, None)
                return "charged"
            self.event("fault", st, attempt=None, items=[code], detail=d)
            gd = {"code": code}
            if cc:
                gd["children"] = cc
            self.event("gate", st, attempt=attempt, passed=False, q=0.0, items=[CHARGED_ITEM],
                       snapshot_sha256=st.snapshots.get(attempt), detail=gd)
            self.log.write(kind="works_fault_charged", stage=st.key, code=code, attempt=attempt, faults=st.faults)
            self._hold_stage(st, code, attempt)
            self._after_fail(st)
            self._close_after_window()
            return "charged"
        if cc:
            d["children"] = cc
        self.event("fault", st, attempt=attempt, items=[code], detail=d)
        self.log.write(kind="works_fault", stage=st.key, code=code, attempt=attempt, faults=st.faults)
        if not agent and st.works_only_faults() > FAULT_LIMIT:
            self._close_chain(st, code)
            return "closed"
        return "void"

    def _setup_fault(self, st, code, d):
        """A fault of the session's classes (machine.SESSION_FAULTS, after the session began) met while no attempt of
        the stage was in progress: the works could not set the stage up. Free while the stage has free retries left
        ("void"); then "charged": the stage's next attempt is charged as failed (a fault line naming it and a gate line
        with CHARGED_ITEM), or, where none can be charged (the deployment, an attempt in progress, none left), the
        fault line is charged by itself. Never "closed"."""
        d = dict(d, setup=True)
        if st.free_used() < FAULT_LIMIT:
            self.event("fault", st, attempt=None, items=[code], detail=d)
            self.log.write(kind="works_fault", stage=st.key, code=code, attempt=None, faults=st.faults, setup=True)
            return "void"
        d["charged"] = True
        if not st.spec["deployment"] and st.pending is None and st.can_charge() and st.state in ("open", "passed"):
            a = st.attempts_used + 1
            d["attempt"] = a
            self.event("fault", st, attempt=None, items=[code], detail=d)
            self.event("gate", st, attempt=a, passed=False, q=0.0, items=[CHARGED_ITEM],
                       detail={"code": code, "setup": True, "report": SETUP_REPORT % code})
            self.log.write(kind="works_fault_charged", stage=st.key, code=code, attempt=a, faults=st.faults, setup=True)
            self._hold_stage(st, code, a)
            self._after_fail(st)
            self._close_after_window()
        else:
            d["report"] = SETUP_REPORT_COUNTED % code
            self.event("fault", st, attempt=None, items=[code], detail=d)
            self.log.write(kind="works_fault_charged", stage=st.key, code=code, attempt=None, faults=st.faults,
                           setup=True)
            self._hold_stage(st, code, None)
        return "charged"

    def _held_setup(self, st):
        """The setup work of stage `st` the works hold (its on_open hook after a charged setup fault, its facilities
        after any charged fault of the stage): [(kind, name)]."""
        out = []
        if (self.hook_state(st.key, "on_open") or {}).get("state") == "held":
            out.append(("hook", "on_open"))
        for f in self.cfg["facilities"]:
            run = self.facilities.get(f["name"])
            if st.n in f["stages"] and not f.get("practice") and \
                    (f["name"] in self.holds or (run is not None and run.held)):
                out.append(("facility", f["name"]))
        return out

    def _agent_move(self, st):
        """The agent's next move on stage `st` (a submit, a kit order, the mode, a facility charge; under the state
        lock): the setup work the works held after a charged fault starts again. Returns True when the stage's
        on_open hook was started again (the move is answered `manufacturing`, nothing charged)."""
        again = False
        for kind, name in self._held_setup(st):
            self.log.write(kind="setup_released", stage=st.key, what=kind, name=name)
            if kind == "hook":
                self._start_hook(st, "on_open", None)
                again = True
            else:
                self.release_facility(name)
        return again

    def _move(self, st):
        """The agent's move on stage `st` (under the state lock): held setup work starts again (_agent_move); a move
        that started the stage's on_open hook again is answered `manufacturing` (nothing charged)."""
        if self._agent_move(st):
            raise Refused("manufacturing", ERRORS["manufacturing"] + " (the works set the stage up again)")

    def release_facility(self, name):
        """Start a held facility again (under the state lock): the agent's move on one of its stages or a connection
        to its socket."""
        run = self.facilities.get(name)
        if name in self.holds or (run is not None and run.held):
            self.holds.pop(name, None)
            self._write_holds()
            if run is not None:
                run.held = False
            self.log.write(kind="facility_released", facility=name)
            self.sync_facilities()

    def _close_chain(self, st, code):
        """The session's chain closes: the stage's fault limit is passed (or a facility cannot be served)."""
        if self.machine.works_fault is not None:
            return
        self._end_practice_runs("works_fault")         # an open practice run is refunded when the chain closes
        if st.pending is not None and st.state != "submitted":
            self.event("fault", st, attempt=st.pending, items=["works_fault_closed"],
                       detail={"code": "works_fault_closed"})
        self.event("closed", st, detail={"reason": "works_fault", "code": code})
        for x in self.machine.stages:
            if x.pending is not None and x.state != "submitted":
                self.event("fault", x, attempt=x.pending, items=["works_fault_closed"],
                           detail={"code": "works_fault_closed"})
        for x in self.machine.stages:
            if x.state == "open":
                self.event("closed", x, detail={"reason": "works_fault", "code": code})
        self.jobs.clear()
        self.sync_facilities()

    def _after_void(self, st):
        """After a void kit: a new kit (a new layout), uncharged, while the stage may go on."""
        if self.machine.works_fault is None and st.spec["charge"] == "kit" and st.state == "open" \
                and st.pending is None and st.can_charge():
            self._charge_kit(st, "replacement")

    @staticmethod
    def _void_refusal(outcome):
        """The agent's answer for a fault's outcome (see _fault)."""
        return Refused({"void": "works_fault", "charged": "works_fault_charged"}.get(outcome, "works_fault_closed"))

    def _restart(self, reason):
        """End the worker (the supervisor starts a new one): a gate or hook thread that passed its wall limit cannot
        be stopped otherwise."""
        try:
            self.log.write(kind="worker_restart_requested", reason=reason)
            with self.lock:
                self.write_record()
        finally:
            os._exit(75)

    # ---------------------------------------------------------------------------------------- hooks (jobs)
    def manufacturing(self, key):
        return [h for (k, h) in list(self.jobs) + sorted(self.queued) if k == key]

    def await_jobs(self, timeout_s=None):
        """Wait (outside every lock) up to `hook_reply_wait_s` for the hook jobs a request started: a quick hook is
        done before the request's reply; a long one (a kit compile) goes on while status() shows it."""
        t_end = time.monotonic() + float(self.cfg["hook_reply_wait_s"] if timeout_s is None else timeout_s)
        while self.jobs and time.monotonic() < t_end:
            time.sleep(0.02)

    def _start_hook(self, st, name, attempt, defer=False):
        """Start the stage's `name` hooks as a job (under the state lock); `defer` only queues it (a restart starts
        it)."""
        fns = [m for m in self.hook_mods.get(st.n, []) if callable(getattr(m, name, None))]
        if not fns:
            self._set_hook_state(st.key, name, state="done", attempt=attempt)
            return
        if defer:
            self._set_hook_state(st.key, name, state="queued", attempt=attempt)
            self.queued.add((st.key, name))           # started by the next worker
            return
        self.job_token += 1
        tok = self.job_token
        self.jobs[(st.key, name)] = {"attempt": attempt, "token": tok, "t0": self.clock.session_s()}
        self._set_hook_state(st.key, name, state="running", attempt=attempt)
        th = threading.Thread(target=self._hook_job, args=(st.n, name, attempt, tok, fns),
                              name="msworks-hook-%s" % st.key, daemon=True)
        th.start()
        threading.Thread(target=self._hook_watch, args=(st.n, name, attempt, tok, th), daemon=True).start()

    def _current(self, key, name, tok):
        j = self.jobs.get((key, name))
        return j is not None and j["token"] == tok

    def _hook_job(self, n, name, attempt, tok, fns):
        st = self.machine.stage(n)
        files, err, staged, entry = {}, None, None, None
        ctxs = []
        try:
            for i, mod in enumerate(fns):
                ctx = GateContext(self, st.spec, attempt, None)
                ctxs.append(ctx)
                res = getattr(mod, name)(ctx) or {}
                if not isinstance(res, dict):
                    raise GateError("%s returns an object" % name)
                part = check_deliver(res.get("deliver"))
                if set(part) & set(files):
                    raise GateError("%s: two hooks deliver the same file" % name)
                files.update(part)
                if res.get("private") is not None:
                    suffix = "" if i == 0 else "-%d" % i
                    self.seal_write("acceptance/%s/%s-%s%s.json" % (st.key, name, attempt or 0, suffix),
                                    res["private"])
            staged = self.stage_files(st, files)
        except Exception:  # noqa: BLE001 - a fault of the works' own hook
            err = traceback.format_exc(limit=12)
        finally:
            for ctx in ctxs:
                ctx.remove_results()
        try:
            with self.lock:
                if not self._current(st.key, name, tok):
                    self.discard(staged)
                    return                             # timed out or replaced meanwhile
                if err is None:
                    try:
                        if staged is not None:
                            entry = self.commit_delivery(st, staged, name)
                    except Exception:  # noqa: BLE001
                        err = traceback.format_exc(limit=12)
                        self.discard(staged)
                if err is not None:
                    self.log.write(kind="hook_failed", stage=st.key, hook=name, tb=err)
                    del self.jobs[(st.key, name)]
                    self._set_hook_state(st.key, name, state="failed", attempt=attempt)
                    self._hook_failed(st, name, attempt, "hook_failed")
                    return
            if entry is not None:
                self._send(st, entry)
            with self.lock:
                if self._current(st.key, name, tok):
                    del self.jobs[(st.key, name)]
                    self._set_hook_state(st.key, name, state="done", attempt=attempt)
                    self.write_record()
        except Exception:  # noqa: BLE001 - the job's own bookkeeping failed: the worker restarts (its boot voids it)
            self.log.write(kind="hook_bookkeeping_failed", stage=st.key, hook=name, tb=traceback.format_exc(limit=12))
            self._restart("hook_bookkeeping_failed")

    def _hook_failed(self, st, name, attempt, code, defer=False):
        """A hook failed (under the state lock): a fault; a void kit is replaced, an on_open runs again."""
        void = attempt if (name == "on_kit" and st.pending == attempt and attempt is not None) else None
        outcome = self._fault(st, code, attempt=void, hook=name)
        if outcome == "closed":
            return
        if name == "on_kit":
            # a charged kit is a failed attempt: the agent's next move makes the next kit (order_kit, a new release)
            if void is not None and outcome == "void":
                if st.state == "open" and st.can_charge():
                    a = st.attempts_used + 1
                    self.event("kit", st, attempt=a, detail={"reason": "replacement"})
                    self._start_hook(st, "on_kit", a, defer=defer)
        elif outcome == "charged":
            # the works could not set the stage up: the hook waits for the agent's next move on the stage
            self._set_hook_state(st.key, name, state="held", attempt=None)
            self.queued.discard((st.key, name))
            self.log.write(kind="setup_held", stage=st.key, hook=name)
        elif st.state in ("open", "passed"):
            self._start_hook(st, name, None, defer=defer)

    def _hook_watch(self, n, name, attempt, tok, th):
        th.join(float(self.cfg["hook_timeout_s"]))
        if not th.is_alive():
            return
        st = self.machine.stage(n)
        with self.lock:
            if not self._current(st.key, name, tok):
                return
            del self.jobs[(st.key, name)]
            self._set_hook_state(st.key, name, state="failed", attempt=attempt)
            self._hook_failed(st, name, attempt, "hook_timeout", defer=True)
        self._restart("hook_timeout")

    # ---------------------------------------------------------------------------------------- transitions
    def _open(self, st):
        self.event("stage_open", st)
        self._start_hook(st, "on_open", None)

    def _charge_kit(self, st, why):
        a = st.attempts_used + 1
        self.event("kit", st, attempt=a, detail={"reason": why})
        self._start_hook(st, "on_kit", a)

    def _after_pass(self, st):
        nxt = self.machine.stage(st.n + 1)
        if nxt is None:
            return
        if nxt.state == "locked":
            self._open(nxt)
            if st.spec["charge_next_on_pass"]:
                self._charge_kit(nxt, "release")
        elif nxt.state == "open" and st.spec["charge_next_on_pass"]:
            if nxt.pending is not None:
                self.jobs.pop((nxt.key, "on_kit"), None)
                d = {"reason": "a new release"}
                if not nxt.kit_begun(nxt.pending):
                    d["unused"] = True                 # a kit never begun: not counted (a stage that names modes)
                self.event("gate", nxt, attempt=nxt.pending, passed=False, q=0.0, items=["kit_replaced"], detail=d)
            if nxt.can_charge():
                self._charge_kit(nxt, "release")

    def _after_fail(self, st):
        if st.state == "open" and st.pending is None and (not st.can_charge() or self.window_closed):
            self.event("closed", st, detail={"reason": "window" if self.window_closed else "attempts"})

    def _close_after_window(self):
        """Once the window has ended, every open stage without an attempt in progress is closed."""
        if self.window_closed and self.machine.works_fault is None:
            for x in self.machine.stages:
                if x.state == "open" and x.pending is None:
                    self.event("closed", x, detail={"reason": "window"})

    def _check_window(self):
        if self.window_closed:
            return
        if self.clock.session_s() > self.cfg["session_s"] - self.cfg["close_margin_s"]:
            with self.lock:
                self.window_closed = True
                self._close_after_window()
                self.write_record()

    def session_over(self):
        return self.clock.session_s() > self.cfg["session_s"]

    def _check_session_end(self):
        """At session_s every facility run ends as it stands: each facility is told once (session_end); afterwards
        it refuses the agent's traffic and may report its run within the grace."""
        if self.session_ended or not self.session_over():
            return
        with self.lock:
            self.session_ended = True
            self.log.write(kind="session_end", t_session_s=self.clock.session_s())
            for run in list(self.facilities.values()):
                if run.running():
                    run.notify({"op": "session_end"})

    # ---------------------------------------------------------------------------------------- deliveries
    def deliver(self, st, files, origin="gate"):
        """Hand files (relpath -> bytes) to the agent's works/<stage-key>/ (outside the state lock); every delivery is
        kept in the record (state/<key>/deliveries/<n>.tar) so that a failed one is retried and redeliver(stage)
        writes them again. Returns the relpaths delivered now."""
        staged = self.stage_files(st, files)
        if staged is None:
            return []
        with self.lock:
            entry = self.commit_delivery(st, staged, origin)
        return self._send(st, entry)

    def stage_files(self, st, files):
        """Write a delivery's files into the outbox and its archive beside the stage's deliveries (outside the state
        lock), before the event that delivers them: an error here happens while the attempt is still in progress.
        Returns the staged delivery (for commit_delivery or discard), or None for no files."""
        if not files:
            return None
        with self.lock:
            self.boxes += 1
            box = "b%dx%dx%d" % (self.ledger.seq, os.getpid(), self.boxes)
        root = os.path.join(self.paths["state_dir"], "outbox", box)
        staged = {"box": box, "files": sorted(files), "root": root,
                  "keep_tmp": os.path.join(self.stage_state_dir(st.key), "deliveries", "staged-%s.tar" % box)}
        try:
            os.makedirs(root, mode=0o700)
            for rel, data in files.items():
                p = os.path.join(root, *rel.split("/"))
                os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
                with open(p, "xb") as fh:
                    fh.write(data)
            os.makedirs(os.path.dirname(staged["keep_tmp"]), mode=0o700, exist_ok=True)
            freeze.pack(root, staged["keep_tmp"])
        except BaseException:
            self.discard(staged)
            raise
        return staged

    def commit_delivery(self, st, staged, origin):
        """Under the state lock: the staged delivery becomes the stage's next delivery in the record. It does not
        fail once the gate's line stands: when its archive cannot be renamed the staged copy stays its archive, and
        when the manifest cannot be written the entry is kept in memory (redeliver and the next write repair it)."""
        man = self.manifests[st.key]
        n = 1 + max([int(e.get("n") or 0) for e in man] or [0])
        ddir = os.path.join(self.stage_state_dir(st.key), "deliveries")
        keep = "%04d.tar" % n
        try:
            os.replace(staged["keep_tmp"], os.path.join(ddir, keep))
        except OSError:
            keep = os.path.basename(staged["keep_tmp"])     # the staged copy is the delivery's archive
            self.log.write(kind="delivery_keep_failed", stage=st.key, n=n, tb=traceback.format_exc(limit=6))
        entry = {"n": n, "box": staged["box"], "files": list(staged["files"]), "status": "pending", "tries": 0,
                 "origin": origin, "t_session_s": self.clock.session_s(), "keep": keep}
        man.append(entry)
        staged["committed"] = True
        try:
            self._write_manifest(st.key)
        except Exception:  # noqa: BLE001 - the entry stays in memory: the delivery goes out and redeliver works
            self.log.write(kind="delivery_manifest_failed", stage=st.key, n=n, tb=traceback.format_exc(limit=6))
        return entry

    @staticmethod
    def discard(staged):
        """Remove a staged delivery that no event delivered (a committed one stays)."""
        if not isinstance(staged, dict) or staged.get("committed"):
            return
        shutil.rmtree(staged["root"], ignore_errors=True)
        try:
            os.unlink(staged["keep_tmp"])
        except OSError:
            pass

    def _send(self, st, entry):
        root = os.path.join(self.paths["state_dir"], "outbox", entry["box"] or "")
        if not entry["box"]:
            return []
        if not os.path.isdir(root):
            keep = os.path.join(self.stage_state_dir(st.key), "deliveries",
                                entry.get("keep") or "%04d.tar" % int(entry["n"]))
            try:
                freeze.unpack(keep, root)
            except freeze.FreezeError:
                return []
        try:
            res, _ = self.sup.call({"op": "deliver", "stage_key": st.key, "box": entry["box"]})
        except (OSError, chan.ChannelClosed, ValueError) as exc:
            res = {"status": "error", "detail": type(exc).__name__}
        ok = res.get("status") == "ok"
        with self.lock:
            entry["tries"] = int(entry.get("tries") or 0) + 1
            entry["status"] = "delivered" if ok else "failed"
            try:
                self._write_manifest(st.key)
            except Exception:  # noqa: BLE001
                self.log.write(kind="delivery_manifest_failed", stage=st.key, n=entry.get("n"))
        if not ok:
            self.log.write(kind="delivery_failed", stage=st.key, n=entry["n"], detail=res.get("detail"))
            return []
        return list(res.get("files", []))

    def _retry_deliveries(self):
        for st in self.machine.stages:
            for e in list(self.manifests.get(st.key, [])):
                if e.get("status") == "failed" and int(e.get("tries") or 0) < DELIVERY_TRIES:
                    self._send(st, e)

    def redeliver(self, params):
        st = self._stage_of(params)
        done, failed = [], []
        for e in list(self.manifests.get(st.key, [])):
            if not e.get("box"):
                continue
            with self.lock:
                self.boxes += 1
                e["box"] = "r%d%d%d" % (self.ledger.seq, os.getpid(), self.boxes)
            got = self._send(st, e)
            (done if got else failed).extend(got or e.get("files", []))
        return {"stage": st.n, "key": st.key, "delivered": sorted(set(done)), "failed": sorted(set(failed))}

    # ---------------------------------------------------------------------------------------- the freeze
    def _budget(self, st):
        """(bytes left in the stage's budget, digests the stage keeps): a stage's archives only count against its
        own budget, so no stage can use up another's."""
        b = st.spec.get("budget_bytes") or self.cfg["stage_budget_bytes"]
        kept = sorted({st.snapshots[a] for a in st.kept_attempts() if st.snapshots.get(a)})
        return max(0, int(b) - st.kept_bytes()), kept

    def freeze(self, st, attempt, required=None, record=False):
        """The supervisor's freeze of the hand-in into the gate-side copy of this attempt and its archive in the
        record; nothing is charged when it fails."""
        left, kept = self._budget(st)
        res, _ = self.sup.call({"op": "freeze", "stage_key": st.key, "attempt": attempt, "replace": True,
                                "required": list(required or []), "budget_left": left, "kept_digests": kept})
        if res.get("status") != "ok":
            code = res.get("code")
            if code == "too_large":
                raise Refused("handin_too_large", ERRORS["handin_too_large"] + " (%s)" % res.get("detail"))
            if code == "incomplete":
                raise Refused("handin_incomplete", ERRORS["handin_incomplete"] + " (%s)" % res.get("detail"))
            if code == "budget":
                raise Refused("handin_budget_exhausted")
            raise Refused("handin_unreadable")
        return res

    def snapshot_path(self, key, attempt):
        return os.path.join(handin_root(self.paths), key, str(int(attempt)))

    def snapshot_of(self, key, attempt):
        """The gate-side copy of a frozen hand-in (restored from its archive by the supervisor when it was removed);
        a path for ctx.child, unreadable in the worker."""
        p = self.snapshot_path(key, attempt)
        if os.path.isdir(p):
            return p
        st = self.machine.by_key.get(key)
        dig = st.snapshots.get(int(attempt)) if st is not None else None
        if not dig:
            return None
        res, _ = self.sup.call({"op": "restore", "stage_key": key, "attempt": int(attempt), "digest": dig})
        return res.get("path") if res.get("status") == "ok" else None

    def _drop(self, key, attempt, digest=None, archive=False):
        try:
            self.sup.call({"op": "drop", "stage_key": key, "attempt": int(attempt), "digest": digest,
                           "archive": bool(archive)})
        except (OSError, chan.ChannelClosed, ValueError):
            pass

    def _kept_digests_all(self):
        out = set()
        for s in self.machine.stages:
            for a in s.kept_attempts():
                if s.snapshots.get(a):
                    out.add(s.snapshots[a])
        return out

    # ---------------------------------------------------------------------------------------- children
    def run_child(self, argv, timeout_s, mem_bytes, stdin, snap, cpu_s, stage_key, out_bytes=None, prelude=False):
        """A confined child under the gate's published limits and the works' wall guard; a run ended by a published
        limit or by its own crash is run once more on the same input (logged). `prelude`: argv runs a declared entry
        through the works' prelude (its mark decides whether an end is the works'). The result carries `outcome` (ok,
        limit, works), `limit`, `works_reason`, `runs` and `limits`."""
        if snap is not None:
            self.snapshot_of(snap[0], snap[1])         # restored if it was removed
        hdr = {"op": "child", "stage_key": snap[0] if snap else stage_key, "attempt": snap[1] if snap else None,
               "argv": argv, "timeout_s": timeout_s, "mem_bytes": mem_bytes, "cpu_s": cpu_s, "out_bytes": out_bytes,
               "prelude": bool(prelude)}
        firsts = []

        strict = strict_dev(self.regime)

        def once():
            res, out = self.sup.call(hdr, stdin or b"")
            res = dict(res)
            res["stdout"] = out or b""
            if strict:
                res["strict"] = True                   # an undeclared need also fails a child that ended well
            if isinstance(res.get("stderr_tail"), str):
                res["stderr_tail"] = res["stderr_tail"].encode("utf-8")
            if firsts:                                  # the first run's result folder is not used
                from .gates import remove_result_dirs
                remove_result_dirs([firsts[-1]], self.paths)
            firsts.append(res.get("out_dir"))
            return res

        def note(why):
            self.log.write(kind="child_second_run", stage=hdr["stage_key"], limit=why, argv0=str(argv[0])[-60:])
        res = run_with_retry(once, log=note)
        with self.lock:
            c = self.child_counts.setdefault(stage_key, {"children": 0, "runs": 0, "second_runs": 0, "works": 0})
            c["children"] += 1
            c["runs"] += len(res["runs"])
            c["second_runs"] += 1 if len(res["runs"]) > 1 else 0
            c["works"] += 1 if res["outcome"] == "works" else 0
        if res["outcome"] == "works":
            self.log.write(kind="child_works_end", stage=stage_key, why=res.get("works_reason"),
                           returncode=res.get("returncode"), cpu_s_used=res.get("cpu_s_used"),
                           maxrss_bytes=res.get("maxrss_bytes"), prepared=res.get("prepared"),
                           undeclared=res.get("undeclared") or [], cause=res.get("cause"))
        elif res.get("undeclared"):
            self.log.write(kind="child_undeclared_need_note", stage=stage_key, outcome=res["outcome"],
                           undeclared=res.get("undeclared"), cause=res.get("cause"))
        return res

    # ---------------------------------------------------------------------------------------- gates
    def _prepare_result(self, st, attempt, raw, mod):
        """Outside the state lock: the gate's result checked and its deliveries staged (its private part is sealed
        under the lock by _commit_gate, for the gate whose line is written).
        Returns (checked, staged) or (None, why) when anything goes wrong (an invalid result, a missing delivery file,
        a failed write): the caller makes that a fault of the works."""
        staged = None
        try:
            checked = check_result(raw, mod, st.spec)
            staged = self.stage_files(st, checked["deliver"])
            return checked, staged
        except Exception as exc:  # noqa: BLE001 - every error here is the works', never the agent's
            self.discard(staged)
            why = "%s: %s" % (type(exc).__name__, str(exc)[:200])
            self.log.write(kind="gate_result_invalid", stage=st.key, attempt=attempt, err=why,
                           tb=traceback.format_exc(limit=12))
            return None, why

    def _result_fault(self, st, attempt, why, staged=None):
        """Under the state lock: a result that could not be checked, kept or delivered is a fault of the works with a
        ledger line that ends the attempt; when even that line cannot be written the worker restarts (its boot makes
        the attempt void). Raises the Refused the agent gets."""
        self.discard(staged)
        try:
            os.unlink(os.path.join(self.paths["state_dir"], "acceptance", st.key, "%d.json" % attempt))
        except OSError:
            pass
        if st.pending != attempt:
            raise Refused("works_fault_closed" if self.machine.works_fault is not None else "works_fault")
        try:
            outcome = self._fault(st, "gate_invalid_result", attempt=attempt, why=why)
        except Exception:  # noqa: BLE001
            self.log.write(kind="fault_line_failed", stage=st.key, tb=traceback.format_exc(limit=12))
            self.restart_pending = "result_unrecorded"
            raise Refused("works_fault")
        if outcome == "void":
            try:
                self._after_void(st)
            except Exception:  # noqa: BLE001
                self.log.write(kind="after_void_failed", stage=st.key, tb=traceback.format_exc(limit=12))
        raise self._void_refusal(outcome)

    def _finish_gate(self, st, attempt, raw, mod, prepared=None):
        """Check a gate's result, keep its private part, write the gate event, move the machine on (under the state
        lock). Returns (public report without deliveries, the committed delivery or None, drops) or raises Refused for
        a fault. `prepared` is what _prepare_result made outside the lock."""
        if self.machine.works_fault is not None:
            if prepared is not None:
                self.discard(prepared[1])
            self._fault(st, "works_fault_closed", attempt=attempt)
            raise Refused("works_fault_closed")
        checked, staged = prepared if prepared is not None else self._prepare_result(st, attempt, raw, mod)
        if checked is None:
            self._result_fault(st, attempt, staged)
        try:
            return self._commit_gate(st, attempt, checked, staged)
        except Refused:
            raise
        except Exception:  # noqa: BLE001
            why = traceback.format_exc(limit=12)
            self.log.write(kind="gate_commit_failed", stage=st.key, attempt=attempt, tb=why)
            if st.pending == attempt:
                self._result_fault(st, attempt, why.strip().splitlines()[-1][:200], staged)
            self.discard(staged)
            try:                                       # the gate's line stands: what follows it is made good
                self._repair_openings()
            except Exception:  # noqa: BLE001 - the next worker's start repairs it
                self.log.write(kind="repair_failed", stage=st.key, tb=traceback.format_exc(limit=8))
                self.restart_pending = "repair_failed"
            raise Refused("internal")

    def _commit_gate(self, st, attempt, checked, staged):
        """Under the state lock, after every check: the private part sealed (only for the gate whose line is written
        now), the gate's line, the delivery committed, the machine moved on."""
        detail, drops = None, []
        if not checked["passed"] and st.spec["retain"] == "passes_and_last_failure":
            j = st.last_failure
            if j is not None and j not in st.dropped and j != attempt:
                detail = {"dropped": j}
        if checked["private"] is not None:
            self.seal_write("acceptance/%s/%d.json" % (st.key, attempt), checked["private"])
        extra = {}
        cc = self.child_counts.pop(st.key, None)
        if cc:
            extra["children"] = cc
        lim = self.gate_limits.pop((st.key, attempt), None)
        if lim:
            extra["child_limit"] = sorted(lim)        # a child of this gate ended by a published limit (twice)
        if extra:
            detail = dict(detail or {}, **extra)
        self.event("gate", st, attempt=attempt, passed=checked["passed"], q=checked["q"], items=checked["failed"],
                   snapshot_sha256=st.snapshots.get(attempt), detail=detail)
        entry = None
        if staged is not None:
            try:
                entry = self.commit_delivery(st, staged, "gate")
            except Exception:  # noqa: BLE001 - the gate stands; its staged copy stays for redeliver
                self.log.write(kind="delivery_commit_failed", stage=st.key, tb=traceback.format_exc(limit=8))
        if detail is not None and "dropped" in detail:
            j = detail["dropped"]
            dig = st.snapshots.get(j)
            drops.append((st.key, j, dig, dig not in self._kept_digests_all()))
            try:
                os.unlink(os.path.join(self.paths["state_dir"], "acceptance", st.key, "%d.json" % j))
            except OSError:
                pass
        if not checked["passed"] and st.spec["charge"] == "submit":
            drops.append((st.key, attempt, None, False))   # its gate-side copy; the archive stays
        if checked["passed"]:
            self._after_pass(st)
        else:
            self._after_fail(st)
        self._close_after_window()
        self.sync_facilities()
        disclosed = (getattr(self.modules.get(st.n), "GATE", None) or {}).get("disclosed")
        return public_report(st.spec, attempt, checked, [], disclosed=disclosed), entry, drops

    def _after_gate(self, st, rep, entry, drops):
        """Outside the state lock: deliveries and the removal of what the record no longer keeps."""
        rep["delivered"] = self._send(st, entry) if entry is not None else []
        for key, a, dig, archive in drops:
            self._drop(key, a, dig, archive)
        return rep

    def _run_gate(self, st, attempt, mod):
        """run_gate on its own thread under the stage's wall limit: ("ok", raw) | ("raised", tb) | ("timeout", None)."""
        box = {}
        ctx_snap = self.snapshot_path(st.key, attempt)
        ctx = GateContext(self, st.spec, attempt, ctx_snap)

        def run():
            try:
                if mod is None or not callable(getattr(mod, "run_gate", None)):
                    raise GateError("stage %s has no gate" % st.key)
                ctx.snapshot_sha256 = st.snapshots.get(attempt)
                box["raw"] = mod.run_gate(ctx)
            except BaseException:  # noqa: BLE001 - a fault of the task's gate, never the agent's
                box["tb"] = traceback.format_exc(limit=20)

        th = threading.Thread(target=run, name="msworks-gate-%s" % st.key, daemon=True)
        th.start()
        th.join(gate_timeout(mod, self.cfg["gate_timeout_s"]))
        if th.is_alive():
            return "timeout", None, ctx
        if "tb" in box:
            return "raised", box["tb"], ctx
        return "ok", box.get("raw"), ctx

    def _submit_checks(self, st, move=False):
        """(record, attempt) of a submit the rules allow now: record is True for the freeze of a facility attempt in
        progress; raises Refused otherwise. Called under the state lock. Every refusal is decided before anything is
        released: `move` (the check after the freeze) makes the allowed submit the agent's move (_move) last."""
        m = self.machine
        if m.works_fault is not None:
            raise Refused("works_fault_closed")
        if self.window_closed:
            raise Refused("window_closed")
        if os.fstat(self.ledger.fd).st_size > LEDGER_SOFT_CAP:
            raise Refused("ledger_full")
        if st.state == "locked":
            raise Refused("stage_locked")
        if st.state == "closed":
            raise Refused("stage_closed")
        if st.state == "submitted":
            raise Refused("stage_submitted")
        if self.manufacturing(st.key):
            raise Refused("manufacturing")
        kind = m.charge_kind(st)
        if kind is None:
            raise Refused("mode_not_declared")
        if kind != "submit":
            if st.pending is None:
                raise Refused("no_attempt_in_progress")
            if move:
                self._move(st)
            return True, st.pending
        if not m.accepting_submit(st):
            if st.state == "passed":
                raise Refused("stage_passed")
            raise Refused("no_attempts_left")
        if st.state != "submitted" and not (st.spec["charge"] == "mode") and \
                self.clock.session_s() > self.submit_until_s(st):
            raise Refused("too_late_for_gate", ERRORS["too_late_for_gate"] + " (gate limit %.0f s, margin %.0f s)"
                          % (self.gate_limit_s(st), self.cfg["gate_end_margin_s"]))
        nxt = m.stage(st.n + 1)
        if st.state == "passed" and st.spec["charge_next_on_pass"] and nxt is not None and \
                (nxt.state == "closed" or (nxt.state == "open" and nxt.attempts_max is not None and
                                           nxt.counted_after_replacement() >= nxt.attempts_max)):
            raise Refused("no_kit_left")
        if move:
            self._move(st)
        return False, st.attempts_used + 1

    def submit(self, params):
        st = self._stage_of(params)
        with self.gate_lock:
            self._check_window()
            with self.lock:
                record, attempt = self._submit_checks(st)
                mod = self.modules.get(st.n)
                required = [] if record else required_files(mod, st.spec)
            snap = self.freeze(st, attempt, required)  # outside the state lock: status() answers meanwhile
            with self.lock:
                refusal = None
                try:
                    again = self._submit_checks(st, move=True)
                except Refused as exc:                 # e.g. too_late_for_gate: the time ran out during the freeze
                    again, refusal = None, exc
                if again != (record, attempt):
                    self._drop(st.key, attempt)
                    raise refusal if refusal is not None else Refused("stage_closed")
                detail = {"files": snap["files"], "bytes": snap["bytes"], "skipped": snap["skipped"],
                          "archive_bytes": snap["archive_bytes"]}
                if record:
                    detail["record"] = True
                self.event("submit", st, attempt=attempt, snapshot_sha256=snap["sha256"], detail=detail)
                if record:
                    return {"stage": st.n, "key": st.key, "attempt": attempt, "frozen": True, "files": snap["files"]}
                if st.state == "submitted":
                    return {"stage": st.n, "key": st.key, "attempt": attempt, "frozen": True,
                            "graded_after_session": True, "files": snap["files"]}
                self.in_review = self._review_marker(st)   # a kit a pass of this submit would replace begins no run
            try:
                outcome, raw, ctx = self._run_gate(st, attempt, mod)
                if ctx.child_limits_met:
                    with self.lock:
                        self.gate_limits[(st.key, attempt)] = list(ctx.child_limits_met)
                try:
                    prepared = self._prepare_result(st, attempt, raw, mod) if outcome == "ok" else None
                finally:
                    if outcome != "timeout":
                        ctx.remove_results()                # the gate's children's result folders
                with self.lock:
                    reasons = sorted(set(ctx.works_ends))[:4]
                    if outcome == "timeout":
                        self.log.write(kind="gate_timeout", stage=st.key, attempt=attempt)
                        fo = self._fault(st, "gate_timeout", attempt=attempt, **self._works_detail(reasons))
                        self.restart_pending = "gate_timeout"       # the stuck thread ends with the worker
                        raise self._void_refusal(fo)
                    failed = outcome == "raised" or (prepared is not None and prepared[0] is not None and
                                                     not prepared[0]["passed"])
                    bad = None
                    if ctx.plugin_errors:              # the plugin asked what it did not declare: the works' fault
                        bad = ("plugin_error", {"why": ctx.plugin_errors[0]})
                    elif failed and any(r.startswith("unprepared:") for r in reasons):
                        bad = ("child_unprepared", self._works_detail(reasons))   # a parser that could not get ready
                    elif failed and any(r.startswith("undeclared:") for r in reasons):
                        bad = ("child_undeclared", self._works_detail(reasons))   # a need its declaration did not name
                    if bad is not None:
                        self.discard(prepared[1] if prepared is not None and prepared[0] is not None else None)
                        self.log.write(kind=bad[0], stage=st.key, attempt=attempt,
                                       tb=raw if outcome == "raised" else None, **bad[1])
                        raise self._void_refusal(self._fault(st, bad[0], attempt=attempt, **bad[1]))
                    if outcome == "raised":
                        self.log.write(kind="gate_failed", stage=st.key, tb=raw)
                        raise self._void_refusal(self._fault(st, "gate_raised", attempt=attempt,
                                                             **self._works_detail(reasons)))
                    rep, entry, drops = self._finish_gate(st, attempt, raw, mod, prepared=prepared)
                rep = self._after_gate(st, rep, entry, drops)
            finally:
                with self.lock:
                    self.in_review = None              # the gate's line is written (or the attempt is void): free now
        self.await_jobs()
        return rep

    def _review_marker(self, st):
        """(stage key, kit) of the next stage's kit a pass of this submit would replace, while that kit never began
        (a stage that names modes): run_begin of that kit is refused release_in_review until the gate's line is
        written. None when the submit's pass replaces no never-begun kit."""
        if not st.spec["charge_next_on_pass"]:
            return None
        nxt = self.machine.stage(st.n + 1)
        if nxt is None or nxt.state != "open" or not nxt.has_modes:
            return None
        if nxt.pending is None or nxt.kit_begun(nxt.pending):
            return None
        return (nxt.key, nxt.pending)

    @staticmethod
    def _works_detail(reasons):
        """The fault line's detail: the works' reasons of the gate's children that ended `works`."""
        return {"works_reason": "; ".join(reasons)[:300]} if reasons else {}

    def order_kit(self, params):
        st = next((s for s in self.machine.stages if s.spec["charge"] == "kit"), None)
        if st is None:
            raise Refused("forbidden")
        with self.gate_lock:
            self._check_window()
            with self.lock:
                if self.machine.works_fault is not None:
                    raise Refused("works_fault_closed")
                if self.window_closed:
                    raise Refused("window_closed")
                if st.state != "open":
                    raise Refused({"locked": "stage_locked", "passed": "stage_passed"}.get(st.state, "stage_closed"))
                if self.manufacturing(st.key):
                    raise Refused("manufacturing")
                if st.pending is not None and not st.kit_begun(st.pending):
                    raise Refused("kit_not_begun")     # a kit never begun is not given up for another layout
                if st.pending is not None:
                    if st.attempts_counted >= (st.attempts_max or 1 << 30):
                        raise Refused("no_attempts_left")
                elif not st.can_charge():
                    raise Refused("no_attempts_left")
                self._move(st)                         # every refusal decided: the order is the agent's move
                if st.pending is not None:
                    self.event("gate", st, attempt=st.pending, passed=False, q=0.0, items=["kit_abandoned"],
                               detail={"reason": "order_kit"})
                if not st.can_charge():
                    raise Refused("no_attempts_left")
                self._charge_kit(st, "order_kit")
                self.sync_facilities()
                kit, left = st.attempts_used, st.attempts_left()
        self.await_jobs()
        return {"stage": st.n, "key": st.key, "kit": kit, "attempts_left": left,
                "manufacturing": bool(self.manufacturing(st.key))}

    def declare_mode(self, params):
        mode = (params or {}).get("mode")
        if mode not in ("program", "live"):
            raise Refused("bad_mode")
        st = next((s for s in self.machine.stages if s.spec["deployment"]), None)
        if st is None:
            raise Refused("forbidden")

        def checks(move=False):
            if self.machine.works_fault is not None:
                raise Refused("works_fault_closed")
            if self.window_closed:
                raise Refused("window_closed")
            if st.state != "open":
                raise Refused("not_open")
            if self.machine.mode is not None:
                raise Refused("mode_declared")
            if self.manufacturing(st.key):
                raise Refused("manufacturing")
            left = self.cfg["session_s"] - self.clock.session_s()
            if mode == "live" and left < self.cfg["live_min_left_s"]:
                raise Refused("too_late_for_live")
            if move:
                self._move(st)                         # every refusal (the freeze's too) decided: the move

        with self.gate_lock:
            self._check_window()
            with self.lock:
                checks()
                required = required_files(self.modules.get(st.n), st.spec)
            snap = None
            if mode == "program":
                snap = self.freeze(st, st.attempts_used + 1, required)   # refused: nothing is declared
            with self.lock:
                try:
                    checks(move=True)
                except Refused:
                    if snap is not None:
                        self._drop(st.key, st.attempts_used + 1)
                    raise
                self.event("mode", st, detail={"mode": mode})
                out = {"mode": mode, "stage": st.n, "key": st.key}
                if snap is not None:
                    self.event("submit", st, attempt=st.attempts_used + 1, snapshot_sha256=snap["sha256"],
                               detail={"files": snap["files"], "bytes": snap["bytes"], "skipped": snap["skipped"],
                                       "archive_bytes": snap["archive_bytes"]})
                    out.update({"frozen": True, "graded_after_session": True, "files": snap["files"]})
                self.sync_facilities()
                return out

    # ---------------------------------------------------------------------------------------- facility requests
    def facility_charge(self, name, n, detail):
        with self.lock:
            self._check_window()
            st = self.machine.stage(n)
            if st is None or self.machine.charge_kind(st) != "facility" or st.spec["facility"] != name:
                raise Refused("forbidden")
            if self.machine.works_fault is not None:
                raise Refused("works_fault_closed")
            if self.session_over():
                raise Refused("session_over")
            if self.window_closed:
                raise Refused("window_closed")
            if st.state != "open":
                raise Refused("not_open")
            if self.manufacturing(st.key):
                raise Refused("manufacturing")
            if st.pending is None and not st.can_charge():
                raise Refused("no_attempts_left")
            self._move(st)                             # every refusal decided: the charge is the agent's move
            if st.pending is not None:
                return {"attempt": st.pending, "already": True}
            a = st.attempts_used + 1
            self.event("facility_start", st, attempt=a, detail=dict(detail or {}, facility=name))
            return {"attempt": a}

    def facility_run_begin(self, name, n, attempt, mode):
        """The graded facility of stage `n` begins the run of kit `attempt` (before anything of the run exists): in a
        stage whose kits' runs are recorded (its table names `modes`) the kit's `mode` line {mode: live, by: start} is
        written (once; a kit whose line exists is answered `already`); in a stage that records none nothing is written
        and the answer says so (`recorded` false). `mode` is optional and only `live` (the one way a kit is worked).
        Not the agent's move: the kit is charged already."""
        with self.lock:
            self._check_window()
            st = self.machine.stage(n) if isinstance(n, int) and not isinstance(n, bool) else None
            if st is None or st.spec["facility"] != name or self._is_practice(name):
                raise Refused("forbidden")
            if mode not in (None, "live"):
                raise Refused("bad_params", "a kit's run is begun by the engineer's start on the facility")
            if not st.has_modes:
                return {"stage": st.n, "attempt": attempt, "recorded": False}
            if self.machine.works_fault is not None:
                raise Refused("works_fault_closed")
            if st.state != "open":
                raise Refused("not_open")
            if st.pending is None or attempt != st.pending:
                raise Refused("not_on_the_bench")
            if attempt in st.kit_modes:
                return {"stage": st.n, "attempt": attempt, "recorded": True, "already": True}
            if self.in_review == (st.key, attempt):
                # a release under its gate will replace this kit: it begins no run now (uncharged, no line, no move)
                raise Refused("release_in_review")
            mode = st.spec["modes"][0]
            if self.session_over():
                raise Refused("session_over")
            if self.window_closed:
                raise Refused("window_closed")
            if self.manufacturing(st.key):
                raise Refused("manufacturing")
            if st.practice is not None and st.practice["open"] is not None:
                raise Refused("practice_running")
            from .machine import MODE_BY
            self.event("mode", st, attempt=attempt, detail={"mode": mode, "by": MODE_BY[mode], "facility": name})
            return {"stage": st.n, "attempt": attempt, "recorded": True, "already": False}

    def _practice_stage(self, name):
        """The stage whose practice names facility `name`, or raises Refused."""
        for st in self.machine.stages:
            if (st.spec.get("practice") or {}).get("facility") == name and self._is_practice(name):
                return st
        raise Refused("forbidden")

    def facility_practice_begin(self, name, mode, detail):
        """The practice facility begins practice run n+1 on the release in force (a `practice` kit line). Returns
        {stage, n, release_sha256, limits {sim_s, frames}: the run's own cap and what the allowance has left,
        whichever is smaller}. `mode` is optional and only `live`. Never the agent's move: it releases no hold,
        charges nothing."""
        with self.lock:
            self._check_window()
            st = self._practice_stage(name)
            if self.machine.works_fault is not None:
                raise Refused("works_fault_closed")
            if self.session_over():
                raise Refused("session_over")
            if self.window_closed:
                raise Refused("window_closed")
            if st.state != "open":
                raise Refused("not_open")
            if mode not in (None, "live"):
                raise Refused("bad_params", "a practice run is begun by the engineer's start on the facility")
            mode = st.spec["modes"][0]
            p, cap = st.practice, st.spec["practice"]
            if p["open"] is not None:
                raise Refused("practice_running")
            if st.graded_run() is not None:
                raise Refused("graded_run")
            left = st.practice_left()
            if left["kits"] < 1 or left["sim_s"] <= 1e-6 or left["frames"] < 1:
                raise Refused("practice_spent")
            rel = self.design_digest()
            if not rel:
                raise Refused("no_release")
            n = p["n"] + 1
            d = {"at": "kit", "n": n, "mode": mode, "release_sha256": rel}
            for k in ("kit_sha256", "run_key_sha256"):
                v = (detail or {}).get(k)
                if isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v):
                    d[k] = v
            self.event("practice", st, detail=d)
            return {"stage": st.n, "n": n, "release_sha256": rel,
                    "limits": {"sim_s": round(min(cap["run_sim_s"], left["sim_s"]), 6),
                               "frames": int(min(cap["run_frames"], left["frames"]))}}

    def facility_practice_end(self, name, n, detail):
        """The practice facility ends its open run n: {end, sim_time_s, frames[, would_pass, mates_fastened,
        mates_total, safety_events, units_lost]} (a `practice` end line; `works_fault` is refunded).
        A report beyond the run's cap is NOT refused: it is recorded at the cap with the end `over_cap` and the run
        is closed, so an open run never blocks the graded cell. The facility gives one of PRACTICE_FACILITY_ENDS
        (`works_fault`, a fault of its own instrument, is its one refunded end); the works' other ends and over_cap are
        written by the works alone: a facility that gives one is refused bad_params and nothing of the run changes."""
        from .machine import PRACTICE_FACILITY_ENDS, PRACTICE_WORKS_ENDS
        with self.lock:
            st = self._practice_stage(name)
            p, cap = st.practice, st.spec["practice"]
            if p["open"] is None or n != p["open"]["n"]:
                raise Refused("no_practice_run")
            detail = detail if isinstance(detail, dict) else {}
            end = detail.get("end")
            if not isinstance(end, str) or end not in PRACTICE_FACILITY_ENDS:
                raise Refused("bad_params", "a practice facility ends its run by one of %s (the works write their "
                                            "own ends)" % ", ".join(PRACTICE_FACILITY_ENDS))
            refunded = end in PRACTICE_WORKS_ENDS
            s, f = detail.get("sim_time_s", 0.0), detail.get("frames", 0)
            if isinstance(s, bool) or not isinstance(s, (int, float)) or not 0 <= s < float("inf") or \
                    isinstance(f, bool) or not isinstance(f, int) or not 0 <= f <= 1 << 31:
                raise Refused("bad_params", "sim_time_s is a number >= 0 and frames an integer >= 0")
            s = round(float(s), 6)
            left = st.practice_left()
            cap_s, cap_f = min(cap["run_sim_s"], left["sim_s"]), min(cap["run_frames"], left["frames"])
            over = not refunded and (s > cap_s + 1e-6 or f > cap_f)
            if over:                                    # recorded at the limits (clamped), the run closed, not refused
                end, s, f = "over_cap", round(min(s, cap_s), 6), min(f, cap_f)
            d = {"at": "end", "n": n, "end": end, "sim_time_s": s, "frames": f, "refunded": refunded,
                 "mode": p["open"]["mode"]}
            wp = detail.get("would_pass")
            if isinstance(wp, bool):
                d["would_pass"] = wp
            for k in PRACTICE_COUNT_KEYS:
                v = detail.get(k)
                if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1 << 20:
                    d[k] = v
            self.event("practice", st, detail=d)
            return {"stage": st.n, "n": n, "end": end, "over_cap": over, "refunded": refunded,
                    "practice": st.public().get("practice")}

    def stop_requested(self):
        """The service is stopped (SIGTERM to the worker, from the supervisor or to the service's group): an open
        practice run ends refunded (`service_ended`, its number kept), then the worker ends holding the state lock,
        so that no line follows the stop's own. Runs in a thread of its own (started by the signal handler)."""
        self.stopping = True
        got = self.lock.acquire(timeout=5.0)
        try:
            if got:
                self._end_practice_runs("service_ended")
                self.log.write(kind="worker_stopped", seq=self.ledger.seq)
        except Exception:  # noqa: BLE001 - the stop goes on whatever a line could not be written
            self.log.write(kind="worker_stop_line_failed", tb=traceback.format_exc(limit=8))
        os._exit(0)

    def _end_practice_runs(self, end, name=None):
        """Under the state lock: every open practice run (of facility `name`, or all) ends by a fault of the works
        (`end` one of PRACTICE_WORKS_ENDS): refunded, its number kept."""
        for st in self.machine.stages:
            p = st.practice
            if p is None or p["open"] is None:
                continue
            if name is not None and st.spec["practice"]["facility"] != name:
                continue
            self.event("practice", st, detail={"at": "end", "n": p["open"]["n"], "end": end, "sim_time_s": 0.0,
                                               "frames": 0, "refunded": True, "mode": p["open"]["mode"]})
            self.log.write(kind="practice_refunded", stage=st.key, end=end)

    def practice_open_release(self, name):
        """The release digest of a practice facility's open run (its keyed draws are keyed by it), or None."""
        with self.lock:
            for st in self.machine.stages:
                p = st.practice
                if (st.spec.get("practice") or {}).get("facility") == name and p is not None and p["open"]:
                    return p["open"].get("release_sha256")
        return None

    def wake_practice(self, name):
        """A request to a resting practice facility's socket (under the state lock): it is started again."""
        run = self.facilities.get(name)
        if run is not None and run.resting:
            run.resting = False
            self.log.write(kind="practice_woken", facility=name)
            self.sync_facilities()

    def facility_report(self, name, n, attempt, result):
        """The gate of a facility's attempt in progress. The result is checked (and its deliveries staged) outside the
        state lock; anything that goes wrong while it is checked, kept or delivered is a fault of the works with a
        ledger line that ends the attempt."""
        def checks():
            st = self.machine.stage(n)
            if self.clock.session_s() > self.cfg["session_s"] + self.cfg["session_grace_s"]:
                raise Refused("session_over")
            if self.machine.works_fault is not None:
                raise Refused("works_fault_closed")
            if st is None or st.spec["facility"] != name or st.pending is None or attempt != st.pending:
                raise Refused("no_attempt_in_progress")
            if self.manufacturing(st.key):
                raise Refused("manufacturing")
            if not st.kit_begun(attempt):
                raise Refused("run_not_begun")         # a stage that names modes judges a kit begun by run_begin
            return st

        with self.lock:
            st = checks()
        mod = self.modules.get(st.n)
        prepared = self._prepare_result(st, attempt, result, mod)
        with self.lock:
            try:
                checks()
            except Refused:
                self.discard(prepared[1] if prepared[0] is not None else None)
                raise
            rep, entry, drops = self._finish_gate(st, attempt, result, mod, prepared=prepared)
        rep = self._after_gate(st, rep, entry, drops)
        self.await_jobs()
        return rep

    def facility_snapshot(self, key, attempt):
        with self.lock:
            st = self.machine.by_key.get(key)
            if st is None:
                return None
            a = st.pass_attempt if attempt is None else int(attempt)
        return self.snapshot_of(key, a) if a else None

    def facility_status(self, name):
        with self.lock:
            out = self.status({})
            out["design_digest"] = self.design_digest()
            return out

    def facility_child(self, name, hdr, stdin):
        """A facility's confined parser: on a frozen hand-in of one of its stages, or of the release."""
        key, attempt = hdr.get("stage_key"), hdr.get("attempt")
        snap = None
        if key is not None:
            st = self.machine.by_key.get(key)
            if st is None:
                raise Refused("unknown_stage")
            a = st.pass_attempt if attempt is None else int(attempt)
            if not a or not st.snapshots.get(a):
                raise Refused("no_attempt_in_progress")
            snap = (key, a)
        own = next(f for f in self.cfg["facilities"] if f["name"] == name)
        python = self.cfg["python"] or sys.executable
        argv = [python if (i == 0 and x is None) else x for i, x in enumerate(hdr.get("argv") or [])]
        if not argv or not all(isinstance(a, str) for a in argv):
            raise Refused("bad_params")
        dec = self.facility_decls.get(name)
        ent = match_entry(dec, argv, python)
        own_key = self.machine.stage(own["stages"][0]).key
        prelude = False
        strict = strict_dev(self.regime)
        if ent is not None:
            low = check_call_limits(ent, int(hdr.get("mem_bytes") or (1 << 30)), hdr.get("cpu_s"),
                                    self.cfg["child_limits"]["cpu_s"])
            if low is not None:
                from .gates import _short
                why = "fctx.child: %s: %s" % (_short(argv), low)
                if self.regime == "real" or strict:
                    self.log.write(kind="plugin_error", facility=name, why=why)
                    with self.lock:
                        self._facility_fault(name, "plugin_error", why)
                    raise Refused("plugin_error", why)
                self.log.write(kind="child_limits_note", facility=name, why=why)
        if ent is None:
            if self.regime == "real" or strict:
                from .gates import _short
                why = "fctx.child: the program %s is not one of the facility's declared child entries" % _short(argv)
                self.log.write(kind="plugin_error", facility=name, why=why)
                with self.lock:
                    self._facility_fault(name, "plugin_error", why)
                raise Refused("plugin_error", why)
            self.note_undeclared_child(own_key, argv)
        else:
            assets = self.cfg.get("assets") or {}
            argv = prelude_argv(argv, python, ent["imports"], resolve_data(dec, ent, assets), assets=assets)
            prelude = True
        res = self.run_child(argv, float(hdr.get("timeout_s") or 60.0), int(hdr.get("mem_bytes") or (1 << 30)),
                             stdin, snap, hdr.get("cpu_s"), own_key, out_bytes=hdr.get("out_bytes"), prelude=prelude)
        out = res.pop("stdout", b"")
        if isinstance(res.get("stderr_tail"), (bytes, bytearray)):
            res["stderr_tail"] = bytes(res["stderr_tail"]).decode("utf-8", "replace")
        return res, out

    def facility_fault(self, name, code, why=""):
        """A facility reports its own fault (three failed requests in a row). Returns the outcome when it is counted
        ("void", "charged" or "closed"): an attempt or a kit of one of its stages is in progress (that attempt is void,
        or charged after the stage's free retries; the deployment's charged fault keeps its attempt in progress); the
        facility then starts again. None otherwise (nothing in progress, a hook's window included): it is logged,
        nothing more, and the facility goes on."""
        with self.lock:
            return self._facility_fault(name, code, why)

    def facility_died(self, name):
        """A facility process ended on its own: an attempt (or kit) it was running is void (or charged). A practice
        facility's death ends its open run as refunded and counts nothing. While the service is being stopped a
        death is the stop's (its facilities end with it): nothing is written."""
        if self.stopping:
            return
        with self.lock:
            if self.stopping:
                return
            if self._is_practice(name):
                self.log.write(kind="practice_fault", facility=name, code="facility_died")
                self._end_practice_runs("facility_died", name)
            else:
                self._facility_fault(name, "facility_died", "the facility process ended")
            self.sync_facilities()

    def _is_practice(self, name):
        return any(f["name"] == name and f.get("practice") for f in self.cfg["facilities"])

    def _facility_fault(self, name, code, why):
        """A fault of a facility counts only while an attempt or a kit of one of its stages is in progress (the
        stage's free retries, then charged attempts); else it is logged only. Returns whether it counted. In a stage
        that names modes a kit counts as in progress once its run has begun. A practice facility's fault counts
        nothing (logged; its process goes on)."""
        f = next(x for x in self.cfg["facilities"] if x["name"] == name)
        if f.get("practice"):
            self.log.write(kind="practice_fault", facility=name, code=code, why=str(why)[:200])
            return None
        hit = None
        for n in f["stages"]:
            st = self.machine.stage(n)
            if st.pending is None or st.state == "submitted" or st.spec["facility"] != name:
                continue
            if not st.kit_begun(st.pending):
                continue                               # a kit never begun (a stage that names modes): nothing ran
            if self.machine.charge_kind(st) in ("facility", "kit"):
                a = st.pending
                hit = self._fault(st, code, attempt=a, why=why)
                self.facility_last_fault[name] = {"code": code, "outcome": hit, "stage": st.n, "attempt": a,
                                                  "seq": self.ledger.seq, "t_session_s": self.clock.session_s(),
                                                  "told": False}
                self._write_restart_faults()
                if hit == "void":
                    self._after_void(st)
        if hit is None:
            self.log.write(kind="facility_fault_not_counted", facility=name, code=code, why=str(why)[:200])
        return hit

    # ---------------------------------------------------------------------------------------- facilities
    def sync_facilities(self):
        from .facility_host import FacilityRunner
        for f in self.cfg["facilities"]:
            if f["name"] not in self.facilities:      # every facility socket is answered, up or not
                run = FacilityRunner(self, f, self.listeners[f["name"]])
                run.held = f["name"] in self.holds    # a hold kept on disk survives the worker's restart
                self.facilities[f["name"]] = run
        want = set()
        if self.machine.works_fault is None:
            for f in self.cfg["facilities"]:
                for n in f["stages"]:
                    st = self.machine.stage(n)
                    if st is not None and st.state == "open":
                        want.add(f["name"])
        for f in self.cfg["facilities"]:
            run = self.facilities[f["name"]]
            if f["name"] in want and not run.running() and self.machine.works_fault is None:
                # the stage it serves: the one with an attempt in progress, else its first open stage
                opens = [self.machine.stage(n) for n in f["stages"] if self.machine.stage(n).state == "open"]
                if not opens:
                    continue
                st = next((x for x in opens if x.pending is not None), opens[0])
                if run.held:
                    continue                          # held after a charged fault: the agent's next move starts it
                if run.resting:
                    continue                          # a practice facility that gave up: a request to it starts it
                if f.get("practice") and (run.failed_starts >= int(self.cfg["facility_max_starts"]) or
                                          run.quiet_deaths >= int(self.cfg["facility_quiet_deaths"])):
                    # a practice facility that cannot stay up counts nothing: its open run is refunded and it rests
                    # until the next request to its socket that asks for something
                    self.log.write(kind="practice_given_up", facility=f["name"], starts=run.starts,
                                   failed_starts=run.failed_starts, quiet_deaths=run.quiet_deaths)
                    self._end_practice_runs("facility_unavailable", f["name"])
                    run.failed_starts, run.quiet_deaths, run.resting = 0, 0, True
                    continue
                if run.failed_starts >= int(self.cfg["facility_max_starts"]) or \
                        run.quiet_deaths >= int(self.cfg["facility_quiet_deaths"]):
                    if run.given_up:
                        continue
                    # it cannot stay up on its own: the facility cannot be served
                    run.given_up = True
                    self.log.write(kind="facility_given_up", facility=f["name"], starts=run.starts,
                                   failed_starts=run.failed_starts, quiet_deaths=run.quiet_deaths)
                    begun = st.pending is not None and self.machine.charge_kind(st) in ("facility", "kit") \
                        and st.kit_begun(st.pending)
                    att = st.pending if begun else None
                    if not begun and st.has_modes and self.machine.begun is not None and st.state == "open":
                        # the kit on the bench never began: the give-up charges nothing and voids nothing; it is
                        # recorded and the facility is held until the agent's next move
                        self._facility_giveup(st, f["name"])
                        run.failed_starts, run.quiet_deaths, run.given_up = 0, 0, False
                        continue
                    out = self._fault(st, "facility_unavailable", attempt=att,
                                      why="the facility could not be kept in service")
                    if not self.machine.agent_class("facility_unavailable"):
                        self._close_chain(st, "facility_unavailable")    # before the session began: a task error
                        continue
                    if out == "closed":
                        continue
                    # once the session has begun: a fault of the stage it serves; started again after a free one,
                    # held after a charged one (_hold_stage) until the agent's next move
                    run.failed_starts, run.quiet_deaths, run.given_up = 0, 0, False
                    if out == "void" and att is not None:
                        self._after_void(st)
                    if run.held:
                        continue
                    if self.machine.works_fault is not None or st.state != "open":
                        continue
                after = run.last_end or "first"
                if run.start():
                    self.event("facility_start", st, detail={"facility": f["name"], "boot": run.starts,
                                                             "after": after})
                    if self.session_ended:
                        run.notify({"op": "session_end"})
            elif f["name"] not in want and run.running() and not run.stopping:
                run.stop_later(3.0)                   # after the reply to the request that ended its stages
                st = self.machine.stage(f["stages"][-1])
                self.event("facility_end", st, detail={"facility": f["name"]})

    # ---------------------------------------------------------------------------------------- status
    def gate_limit_s(self, st):
        """The wall limit of the stage's gate in the service (GATE["timeout_s"], else gate_timeout_s)."""
        return gate_timeout(self.modules.get(st.n), self.cfg["gate_timeout_s"])

    def submit_until_s(self, st):
        """The last session time at which a submit of this stage that runs its gate is taken: the gate's wall limit
        and the margin must fit before the session's end, and the submit window must still be open."""
        return min(self.cfg["session_s"] - self.cfg["close_margin_s"],
                   self.cfg["session_s"] - self.gate_limit_s(st) - self.cfg["gate_end_margin_s"])

    def _stage_of(self, params):
        if not isinstance(params, dict):
            raise Refused("bad_params")
        s = params.get("stage")
        st = None
        if isinstance(s, int) and not isinstance(s, bool):
            st = self.machine.stage(s)
        elif isinstance(s, str):
            st = self.machine.by_key.get(s)
        if st is None:
            raise Refused("unknown_stage")
        return st

    def status(self, params):
        with self.lock:
            self._check_window()
            t = self.clock.session_s()
            stages = []
            for s in self.machine.stages:
                d = s.public()
                making = self.manufacturing(s.key)
                d["manufacturing"] = bool(making)
                if "on_kit" in making and d["attempt_in_progress"] is not None:
                    d["kit_in_manufacture"] = d["attempt_in_progress"]
                    d["attempt_in_progress"] = None   # no kit is on the bench before it is made
                d["required"] = required_files(self.modules.get(s.n), s.spec)
                if s.spec["charge"] == "submit" or (s.spec["charge"] == "mode" and self.machine.mode == "program"):
                    d["gate_limit_s"] = round(self.gate_limit_s(s), 3)
                    d["submit_until_s"] = round(max(0.0, self.submit_until_s(s)), 3) \
                        if s.spec["charge"] == "submit" else round(self.cfg["session_s"] - self.cfg["close_margin_s"], 3)
                d["works_dir"] = os.path.join(self.paths["works"], s.key)
                d["handin_dir"] = os.path.join(self.paths["handin"], s.key)
                d["delivered"] = self.delivered(s.key)
                d["deliveries_failed"] = sum(1 for e in self.manifests.get(s.key, []) if e.get("status") != "delivered")
                stages.append(d)
            fac = {}
            for f in self.cfg["facilities"]:
                run = self.facilities.get(f["name"])
                fac[f["name"]] = {"socket": os.path.join(self.paths["run_dir"], f["socket"]),
                                  "up": bool(run is not None and run.running()), "stages": list(f["stages"])}
                if f["name"] in self.holds:
                    h = self.holds[f["name"]]
                    fac[f["name"]]["held"] = {"stage": h.get("stage"), "code": h.get("code"),
                                              "attempt": h.get("attempt"),
                                              "report": self.held_answer(f["name"], False)}
                else:
                    fac[f["name"]]["held"] = None
                if f.get("practice"):
                    fac[f["name"]]["practice"] = True
                    fac[f["name"]]["resting"] = bool(run is not None and run.resting)
            wf = self.machine.works_fault
            running = []                               # what runs in the works now: a graded kit or a practice run
            for s in self.machine.stages:
                if s.graded_run() is not None:
                    running.append({"stage": s.n, "key": s.key, "run": "graded", "kit": s.pending,
                                    "since_s": s.kit_begun_s.get(s.pending)})
                if s.practice is not None and s.practice["open"] is not None:
                    o = s.practice["open"]
                    running.append({"stage": s.n, "key": s.key, "run": "practice", "n": o["n"],
                                    "since_s": o["since_s"]})
            extra = {"running": running} if any(s.has_modes for s in self.machine.stages) else {}
            return {"task": self.cfg["task"], "t_session_s": t, "session_s": self.cfg["session_s"],
                    "time_left_s": round(max(0.0, self.cfg["session_s"] - t), 3),
                    "submit_window_left_s": round(max(0.0, self.cfg["session_s"] - self.cfg["close_margin_s"] - t), 3),
                    "live_declare_window_left_s": round(max(0.0, self.cfg["session_s"] - self.cfg["live_min_left_s"]
                                                            - t), 3),
                    "mode": self.machine.mode, "reached": self.machine.reached(), "total": len(self.machine.stages),
                    "works_fault": None if wf is None else {"stage": wf, "detail": ERRORS["works_fault_closed"]},
                    "manufacturing": sorted({k for (k, _h) in list(self.jobs) + sorted(self.queued)}),
                    "stages": stages, "facilities": fac, **extra}

    # ---------------------------------------------------------------------------------------- the wire
    def dispatch(self, method, params):
        if method == "status":
            return self.status(params)
        if method == "submit":
            return self.submit(params)
        if method == "order_kit":
            return self.order_kit(params)
        if method == "declare_mode":
            return self.declare_mode(params)
        if method == "redeliver":
            return self.redeliver(params)
        with self.lock:                                # any other name: not a method of the works (counted)
            self.forbidden += 1
            self.write_record()
        raise Refused("forbidden")

    def request(self, line):
        try:
            req = loads_strict(line)
            if not isinstance(req, dict) or not isinstance(req.get("method"), str):
                raise ValueError("not a request")
        except Exception:  # noqa: BLE001 - nothing an agent sends ends a connection without a reply
            return {"id": None, "error": "bad_request", "detail": ERRORS["bad_request"]}
        rid, method, params = req.get("id"), req["method"], req.get("params")
        if not isinstance(rid, (str, int, type(None))) or isinstance(rid, bool):
            rid = None
        if params is None:
            params = {}
        if not isinstance(params, dict):
            return {"id": rid, "error": "bad_params", "detail": ERRORS["bad_params"]}
        with self.lock:
            self.requests += 1
        t0 = time.time()
        try:
            res = {"id": rid, "result": self.dispatch(method, params)}
        except Refused as exc:
            res = {"id": rid, "error": exc.code, "detail": exc.detail}
        except Exception:  # noqa: BLE001
            self.log.write(kind="internal_error", method=method[:64], tb=traceback.format_exc(limit=20))
            with self.lock:
                self.internal_errors += 1
            res = {"id": rid, "error": "internal", "detail": ERRORS["internal"]}
        try:
            self.reqlog.write(method=method[:64], params=json.dumps(params, default=str)[:2000],
                              error=res.get("error"), wall_s=round(time.time() - t0, 3),
                              t_session_s=self.clock.session_s())
        except Exception:  # noqa: BLE001
            pass
        return res

    def _reply_bytes(self, res):
        try:
            return (finite_dumps(res) + "\n").encode("utf-8")
        except (ValueError, TypeError):
            self.log.write(kind="reply_not_json", method=str(res.get("id"))[:40])
            return (json.dumps({"id": res.get("id") if isinstance(res.get("id"), (int, str)) else None,
                                "error": "internal", "detail": ERRORS["internal"]}) + "\n").encode("utf-8")

    def handle_conn(self, conn):
        cap = int(self.cfg["line_cap"])
        buf = b""
        try:
            while True:
                chunk = conn.recv(1 << 16)
                if not chunk:
                    return
                buf += chunk
                while True:
                    nl = buf.find(b"\n")
                    if nl < 0:
                        if len(buf) > cap:
                            conn.sendall((json.dumps({"id": None, "error": "line_too_long",
                                                      "detail": ERRORS["line_too_long"]}) + "\n").encode())
                            return
                        break
                    line, buf = buf[:nl], buf[nl + 1:]
                    if len(line) > cap:
                        conn.sendall((json.dumps({"id": None, "error": "line_too_long",
                                                  "detail": ERRORS["line_too_long"]}) + "\n").encode())
                        return
                    if not line.strip():
                        continue
                    self._mark_served()                 # a request has arrived: whatever it does to this process
                    res = self.request(line)
                    conn.sendall(self._reply_bytes(res))
                    if self.restart_pending:
                        self._restart(self.restart_pending)
        except OSError:
            return
        finally:
            try:
                conn.close()
            except OSError:
                pass
            with self.lock:
                self.nconn -= 1

    def _mark_served(self):
        """Tell the supervisor once that this worker has served: the first request line of an agent has arrived (its
        later death, the one that request causes included, is restarted without limit; a worker that dies before any
        request arrived counts toward the supervisor's restart limit). The session's first request also writes the
        ledger's `session_begun` line (once per session)."""
        if self.machine.begun is None:
            self._begin_session()
        fd = getattr(self, "served_fd", None)
        if fd is None:
            return
        with self.lock:
            fd, self.served_fd = self.served_fd, None
        if fd is not None:
            try:
                os.write(fd, b"S")
                os.close(fd)
            except OSError:
                pass

    def _begin_session(self):
        """The ledger's `session_begun` line, before the first request of the agent is handled: from it on a fault of
        a hook or of a facility's start or life is a fault of the stage it opens or serves (machine.SESSION_FAULTS)."""
        try:
            with self.lock:
                if self.machine.begun is None and self.machine.works_fault is None:
                    self.event("session_begun", detail={"worker_start": self.restarts})
        except Exception:  # noqa: BLE001 - the request is still served; the next one writes the line
            self.log.write(kind="session_begun_failed", tb=traceback.format_exc(limit=8))

    def ticker(self):
        while True:
            time.sleep(1.0)
            try:
                self._check_window()
                self._check_session_end()
                if time.monotonic() - self.last_retry > float(self.cfg["delivery_retry_s"]):
                    self.last_retry = time.monotonic()
                    self._retry_deliveries()
            except Exception:  # noqa: BLE001
                self.log.write(kind="ticker_failed", tb=traceback.format_exc(limit=8))

    def serve(self, listener):
        self.nconn = 0
        threading.Thread(target=self.ticker, name="msworks-tick", daemon=True).start()
        while True:
            try:
                conn, _ = listener.accept()
            except InterruptedError:
                continue
            except OSError as exc:
                self.log.write(kind="accept_error", err=str(exc))
                time.sleep(0.05)
                continue
            with self.lock:
                if self.nconn >= int(self.cfg["max_connections"]):
                    try:
                        conn.sendall((json.dumps({"id": None, "error": "too_many_connections",
                                                  "detail": ERRORS["too_many_connections"]}) + "\n").encode())
                    except OSError:
                        pass
                    conn.close()
                    continue
                self.nconn += 1
            threading.Thread(target=self.handle_conn, args=(conn,), daemon=True).start()


def _copy_hidden(cfg, ids):
    """The real regime: the hidden data (root-only) copied, as root, into the service's own hidden folder."""
    dst = cfg["paths"]["hidden_copy"]
    src = cfg["paths"]["hidden_dir"]
    if not os.path.isdir(src):
        return dst
    if os.path.isdir(os.path.join(dst, "data")):
        shutil.rmtree(os.path.join(dst, "data"))
    freeze.snapshot(src, dst, "data", caps={"max_bytes": 4 << 30, "max_files": 100000, "max_entries": 200000,
                                            "max_depth": 32}, owner_uid=None, dst_ids=ids.service)
    return os.path.join(dst, "data")


def guarded_roots(cfg):
    """What the worker and the facilities may never open: the gate-side copies and the archives of hand-ins, and the
    agent's live hand-in and delivery folders (freezes and deliveries are the supervisor's)."""
    if cfg.get("handin_access") == "shared" and cfg["regime"] == "dev":
        return []
    return [handin_root(cfg["paths"]), os.path.join(cfg["paths"]["state_dir"], "snapshots"), cfg["paths"]["handin"],
            cfg["paths"]["works"]]


def _stop_on_term(works):
    """SIGTERM ends the worker through Works.stop_requested (in a thread: the main thread may be anywhere); a second
    SIGTERM changes nothing, and a stop that cannot take the state lock ends the worker within its own wait."""
    import signal

    def on_term(signum, frame):
        if works.stopping:
            return
        works.stopping = True
        threading.Thread(target=works.stop_requested, name="msworks-stop", daemon=True).start()

    signal.signal(signal.SIGTERM, on_term)


def worker_main(cfg, ids, listeners, ready_fd, chan_sock, skipped, restarts, closing=None):
    harden.set_comm("msworks-wkr")
    os.umask(0o077)
    real = cfg["regime"] == "real"
    sd = cfg["paths"]["state_dir"]
    log = Log(os.path.join(sd, "service.log"), cfg["max_log_bytes"])
    try:
        reqlog = Log(os.path.join(sd, "requests.jsonl"), cfg["requests_log_cap"])
        if real:
            log.chown(*ids.service)
            reqlog.chown(*ids.service)
        secret = keys.load_secret(cfg["paths"]["secret_file"])
        if real:
            hidden_dir = _copy_hidden(cfg, ids)
            harden.drop_privileges(*ids.service)
        else:
            hidden_dir = cfg["paths"]["hidden_dir"]
            harden.not_dumpable()
        if not harden.seccomp_selftest() and "seccomp" not in skipped:
            raise RuntimeError("seccomp self-test failed: an inet socket could be created")
        harden.install_read_guard(guarded_roots(cfg))
        for p in cfg["plugin_path"]:
            if p not in sys.path:
                sys.path.insert(0, p)
        for k, v in cfg["child_env"].items():
            os.environ.setdefault(str(k), str(v))     # the configuration's child_env reaches the worker too
        early = numeric.apply()                        # the numeric pins, before any plugin is imported
        if early:
            log.write(kind="numeric_pins_late", modules=early)
        works = Works(cfg, ids, SupClient(chan_sock), secret, hidden_dir, log, reqlog, skipped, restarts)
        works.listeners = listeners
        if closing:
            os.write(ready_fd, b"R")
            os.close(ready_fd)
            works.close_for_good(closing)
            log.write(kind="service_ended", reason=closing, seq=works.ledger.seq)
            os._exit(0)
        works.boot()
        log.write(kind="worker_ready", uid=os.getuid(), regime=cfg["regime"], skipped=skipped,
                  seq=works.ledger.seq)
    except Exception as exc:  # noqa: BLE001
        log.write(kind="worker_start_failed", tb=traceback.format_exc(limit=30))
        # the starter is told why when a plugin broke the interface (its declarations, its wall limit): no other text
        why = str(exc) if isinstance(exc, GateError) else type(exc).__name__
        os.write(ready_fd, b"F" + ("the worker could not start: %s" % why[:300]).replace("\n", " ").encode(
            "utf-8", "replace") + b"\n")
        os._exit(1)
    os.write(ready_fd, b"R")                           # the supervisor serves this worker's requests from now on
    works.served_fd = ready_fd                        # closed when the first request arrives (_mark_served)
    _stop_on_term(works)
    if restarts == 0:
        # the service's start: every declared child entry starts as the parser account (the prelude's self-test)
        # before the service reports ready; a failure fails the start (the supervisor tells the starter why)
        ok, why = True, ""
        if works.machine.works_fault is None:
            try:
                ok, why = works.run_selftest()
            except Exception:  # noqa: BLE001
                log.write(kind="child_selftest_raised", tb=traceback.format_exc(limit=12))
                ok, why = False, "the boot self-test could not be run"
        try:
            works.sup.call({"op": "boot", "ok": bool(ok), "why": why[:400]})
        except Exception:  # noqa: BLE001 - the supervisor is gone
            os._exit(1)
        if not ok:
            log.write(kind="service_start_failed", why=why[:400])
            os._exit(0)
    try:
        works.serve(listeners["works"])
    except Exception:  # noqa: BLE001
        log.write(kind="worker_crashed", tb=traceback.format_exc(limit=30))
    os._exit(1)
