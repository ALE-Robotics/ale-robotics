"""The stage machine: the stage table, the rules of every event, and the state replayed from the ledger.

The ledger is the only state of the workflow. The service replays it at every worker start (a restart comes back
with every stage as persisted) and before it appends an event (so it can never write an event the rules refuse); the
verifier replays the same ledger with the same code. `replay` raises ReplayError at the first event the rules refuse.

Stage states: locked (an earlier stage has not passed), open (attempts may be made), passed, closed (no pass and no
attempt left, the session's window ended, or a fault of the works closed the chain), submitted (the deployment
program was frozen; it is graded after the session).

How an attempt is charged (the stage's `charge`):
  submit    each submit charges the next attempt and runs the gate on the frozen hand-in
  kit       an attempt is a kit: charged by a `kit` event (when the stage opens after the previous stage's pass, on a
            later release of that stage, by order_kit, or as the replacement of a void kit); the facility reports the
            gate
  facility  the facility charges an attempt when its graded run starts (`facility_start` with an attempt)
  mode      the deployment stage: declare_mode first; in mode program the submit (the freeze) charges attempt 1 and
            the stage is graded after the session; in mode live the facility charges attempt 1 and reports the gate
A submit of a stage charged otherwise than by submit freezes the hand-in for the record of the attempt in progress.

Faults of the works (`fault` events). Faults that follow an agent's request or hand-in (AGENT_FAULTS: a gate that
raised, returned an invalid result or ran past its wall limit, a worker restart during an attempt, a facility that died
or failed three requests in a row during an attempt it charged or a kit, a plugin that asked for a child it did not
declare, a declared child that could not get ready or ended on a need of the works it did not declare, whatever the
fault's class: a fault inside an attempt is never an error of the task): the first FAULT_LIMIT of a stage make the
attempt in progress void (it keeps its number, so a retry gets fresh draws, but it is not counted); from the next one
on the attempt is charged as failed: a `fault` line without an attempt (detail `charged`, with the attempt's number)
and a `gate` line that fails with the single item CHARGED_ITEM and q 0. The deployment stage is the exception: a charged
fault there costs the run what it was doing (the facility seals it as it stood), never the deployment, so its charged
`fault` line is counted by itself and no gate line follows (the attempt stays in progress and the facility reports its
gate as usual). So no sequence of the agent's actions ends the chain. Faults without any
input of the agent (WORKS_ONLY_FAULTS: a hook on data the works made, a facility that cannot stay up on its own, the
boot's self-test, the service's end): more than FAULT_LIMIT in a stage close the session's chain (`closed`, reason
`works_fault`), after
which nothing but service starts, facility ends, closures and voids of attempts still in flight is legal.

The session's beginning (`session_begun`, one line, no stage): the worker writes it when the first request line of the
agent arrives (on the works' socket or on a facility's). From that line on, a fault of the classes SESSION_FAULTS (a
hook that failed, passed its wall limit or met a worker restart; a facility that could not be kept in service) follows
the agent's rule, since a hook and a facility's start read what the works made from a hand-in: with an attempt in
progress it is that attempt's fault (void, then charged); without one it is a SETUP fault of the stage it opens or
serves: the first ones are free (they share the stage's FAULT_LIMIT with the void attempts), from the next one on the
works charge the stage's next attempt as failed (a `fault` line with detail `charged`, `setup` and the attempt, then a
`gate` line with CHARGED_ITEM), or, where no attempt can be charged (the deployment, an attempt in progress, none left),
a `fault` line with detail `charged` and `setup` alone. Such faults never close the chain. Before that line every class
keeps the rule above. A fault's class is decided at its own line by the lines before it, so the service and the
verifier decide the same.

Retention (`retain`): a stage judged by published rules keeps the archive and the sealed gate file of every pass and
of its last failure only (`passes_and_last_failure`, the default of a `published` stage); a failed gate names the
earlier failure it drops (`detail.dropped`), whose ledger lines stay. Other stages keep every attempt (`all`).

A kit's run (a stage charged by kits whose table entry names `modes`; the one entry it may name is `live`,
KIT_MODES: the engineer drives the facility itself, by whatever means it chooses): the works write the kit's `mode`
line (attempt n, detail {mode: live, by: start}) when the graded facility begins the kit's run, before anything of
the run exists. It is the record that the kit's run began: it never changes, a kit has at most one, and every judged
gate line of the kit (all but the works' own items kit_abandoned, kit_replaced and CHARGED_ITEM) needs it. A kit
whose run never began is not counted when a new release replaces it: its `kit_replaced` gate line carries detail
`unused` (and must, in such a stage) and the kit leaves the stage's count of attempts. A stage that names no modes
keeps every rule above.

Practice (a stage whose table entry names `practice` {facility, kits, sim_s, frames, run_sim_s, run_frames}): runs of
the practice facility on the release in force, recorded by `practice` lines without an attempt: detail {at: "kit", n,
mode, release_sha256, ...} begins run n (the next number; at most `kits` of them; while the stage is open, no other
practice run open and no graded run in progress (a kit whose mode line is written and whose gate line is not); some
simulated time and frames of the allowance left; release_sha256 the design digest in force) and detail {at: "end", n,
end, sim_time_s, frames, refunded, ...} ends it. A run whose end is one of PRACTICE_WORKS_ENDS (a fault of the works)
is refunded: its time and frames are given back (it keeps its number among the `kits`); any other end adds its time
and frames, each at most the run's cap, the sums at most the allowance. A graded kit's mode line is refused while a
practice run is open. Practice lines never charge, void or count anything of the stage.
"""

import copy
import math

__all__ = ["STATES", "CHARGES", "FEEDBACK", "RETAIN", "FAULT_LIMIT", "AGENT_FAULTS", "WORKS_ONLY_FAULTS",
           "FAULT_CLASSES", "SESSION_FAULTS", "MODES", "KIT_MODES", "MODE_BY", "PRACTICE_ENDS", "PRACTICE_WORKS_ENDS",
           "PRACTICE_FACILITY_ENDS",
           "CHARGED_ITEM", "TableError", "ReplayError", "load_table", "StageState", "Machine", "replay"]

STATES = ("locked", "open", "passed", "closed", "submitted")
CHARGES = ("submit", "kit", "facility", "mode")
FEEDBACK = ("published", "hidden")
RETAIN = ("all", "passes_and_last_failure")
MODES = ("program", "live")             # the deployment's two forms (declare_mode)
KIT_MODES = ("live",)                   # how a kit's run begins: the engineer drives the graded facility itself
MODE_BY = {"live": "start"}             # the facility call that begins a kit's run (the mode line's `by`)
# how a practice run ends: the agent's own ends (its time and frames count) and the works' faults (refunded)
# over_cap: a report beyond the run's cap, recorded at the cap and the run closed (it counts, it is not refunded)
PRACTICE_AGENT_ENDS = ("finish", "budget", "safety", "session_end", "stopped", "abandoned", "over_cap")
PRACTICE_WORKS_ENDS = ("works_fault", "facility_died", "facility_unavailable", "worker_restart", "service_ended")
PRACTICE_ENDS = PRACTICE_AGENT_ENDS + PRACTICE_WORKS_ENDS
# the ends a practice facility may give its own run (fctx.practice_end): the engineer's ends and one refunded end, a
# fault of its own instrument; the works' other ends and over_cap are written by the works alone
PRACTICE_FACILITY_ENDS = ("finish", "budget", "safety", "session_end", "stopped", "abandoned", "works_fault")
_PRACTICE_KEYS = {"facility", "kits", "sim_s", "frames", "run_sim_s", "run_frames", "purpose"}
# the one purpose a practice facility may draw (a stage's practice entry may name another with `purpose`)
PRACTICE_PURPOSE = "cell/practice"
_EPS = 1e-6
FAULT_LIMIT = 2                         # free (void) attempts per stage; works-only faults per stage before the chain closes
# faults met while an attempt or a kit that follows an agent's request or hand-in is in progress: the first FAULT_LIMIT
# of a stage make the attempt void (free); from the next one on the attempt is charged as failed (CHARGED_ITEM)
AGENT_FAULTS = ("gate_raised", "gate_invalid_result", "gate_timeout", "worker_restart", "facility_died",
                "facility_internal", "cell_wall_guard", "facility_wall_guard", "facility_instrument", "facility_render",
                "facility_state",                # these five: a facility's own faults (facility_host.FAULT_CODES)
                "plugin_error", "child_unprepared", "child_undeclared")   # a fault of the works met inside an attempt
# faults without any input of the agent (a hook on data the works made, a facility that cannot stay up on its own, the
# boot's self-test, the service's end): more than FAULT_LIMIT of them in a stage close the chain (an error of the task)
WORKS_ONLY_FAULTS = ("hook_failed", "hook_timeout", "hook_restart", "facility_unavailable", "service_ended",
                     "works_fault_closed", "child_selftest_failed")
FAULT_CLASSES = AGENT_FAULTS + WORKS_ONLY_FAULTS
# the works-only classes that follow the agent's rule once the session has begun (a `session_begun` line before them)
SESSION_FAULTS = ("hook_failed", "hook_timeout", "hook_restart", "facility_unavailable")
CHARGED_ITEM = "works_fault_charged"
_STAGE_KEYS = {"n", "key", "title", "module", "feedback", "attempts", "max_passes", "charge", "facility",
               "charge_next_on_pass", "deployment", "pass_at", "items_note", "retain", "hooks", "budget_bytes",
               "required", "modes", "practice"}
_AFTER_WORKS_FAULT = ("service_start", "facility_end", "closed", "fault")
_MACHINE_ITEMS = ("kit_abandoned", "kit_replaced")


def _number(v):
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(float(v))


def _count(v):
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def _load_practice(i, p):
    """The checked practice entry of stage i (1-based) or None."""
    if p is None:
        return None
    if not isinstance(p, dict) or not {"facility", "kits", "sim_s", "frames"} <= set(p) or set(p) - _PRACTICE_KEYS:
        raise TableError("stage %d: practice is {facility, kits, sim_s, frames[, run_sim_s, run_frames, purpose]}" % i)
    out = {"facility": p["facility"], "kits": p["kits"], "sim_s": p["sim_s"], "frames": p["frames"],
           "run_sim_s": p.get("run_sim_s", p["sim_s"]), "run_frames": p.get("run_frames", p["frames"])}
    if "purpose" in p:                                 # kept only when named: a table without it loads as before
        if not isinstance(p["purpose"], str) or not p["purpose"] or len(p["purpose"]) > 64:
            raise TableError("stage %d: practice.purpose names the purpose of the practice facility's draws" % i)
        out["purpose"] = p["purpose"]
    if not isinstance(out["facility"], str) or not out["facility"]:
        raise TableError("stage %d: practice.facility names the practice facility" % i)
    for k in ("kits", "frames", "run_frames"):
        if not _count(out[k]) or out[k] < 1:
            raise TableError("stage %d: practice.%s is a positive integer" % (i, k))
    for k in ("sim_s", "run_sim_s"):
        if not _number(out[k]) or float(out[k]) <= 0:
            raise TableError("stage %d: practice.%s is a positive number" % (i, k))
        out[k] = float(out[k])
    if out["run_sim_s"] > out["sim_s"] or out["run_frames"] > out["frames"]:
        raise TableError("stage %d: a practice run's cap is at most the allowance" % i)
    return out


class TableError(ValueError):
    """The stage table of the configuration is malformed."""


class ReplayError(Exception):
    """An event the rules refuse (seq: its line number)."""

    def __init__(self, seq, why):
        Exception.__init__(self, "event %s: %s" % (seq, why))
        self.seq, self.why = seq, why


def load_table(stages):
    """The checked stage table (a list of dicts, in order 1..N)."""
    if not isinstance(stages, list) or not stages:
        raise TableError("the stage table is a non-empty list")
    out, keys = [], set()
    for i, s in enumerate(stages):
        if not isinstance(s, dict):
            raise TableError("stage %d is not an object" % (i + 1))
        unknown = set(s) - _STAGE_KEYS
        if unknown:
            raise TableError("stage %d: unknown keys %s" % (i + 1, sorted(unknown)))
        fb = s.get("feedback", "hidden")
        t = {"n": s.get("n"), "key": s.get("key"), "title": s.get("title", ""), "module": s.get("module"),
             "feedback": fb, "attempts": s.get("attempts"),
             "max_passes": int(s.get("max_passes", 1)), "charge": s.get("charge", "submit"),
             "facility": s.get("facility"), "charge_next_on_pass": bool(s.get("charge_next_on_pass", False)),
             "deployment": bool(s.get("deployment", False)), "pass_at": s.get("pass_at"),
             "retain": s.get("retain", "passes_and_last_failure" if fb == "published" else "all"),
             "hooks": list(s.get("hooks") or []), "budget_bytes": s.get("budget_bytes"),
             "required": s.get("required"), "modes": s.get("modes"), "practice": s.get("practice")}
        mo = t["modes"]
        if mo is not None:
            if not isinstance(mo, list) or not mo or len(set(mo)) != len(mo) or not all(m in KIT_MODES for m in mo):
                raise TableError("stage %d: modes is a list of %s" % (i + 1, KIT_MODES))
            if t["charge"] != "kit":
                raise TableError("stage %d: modes are named by a stage charged by kits" % (i + 1))
            t["modes"] = list(mo)
        t["practice"] = _load_practice(i + 1, t["practice"])
        if t["practice"] is not None and t["modes"] is None:
            raise TableError("stage %d: a stage with practice names its modes" % (i + 1))
        if t["n"] != i + 1:
            raise TableError("stage %d: n must be %d" % (i + 1, i + 1))
        if not isinstance(t["key"], str) or not t["key"] or t["key"] in keys:
            raise TableError("stage %d: a unique key is needed" % (i + 1))
        keys.add(t["key"])
        if t["feedback"] not in FEEDBACK:
            raise TableError("stage %d: feedback is one of %s" % (i + 1, FEEDBACK))
        if t["charge"] not in CHARGES:
            raise TableError("stage %d: charge is one of %s" % (i + 1, CHARGES))
        if t["retain"] not in RETAIN:
            raise TableError("stage %d: retain is one of %s" % (i + 1, RETAIN))
        if t["retain"] != "all" and t["charge"] != "submit":
            raise TableError("stage %d: only a stage charged by submit drops old failures" % (i + 1))
        if not all(isinstance(h, str) and h for h in t["hooks"]):
            raise TableError("stage %d: hooks is a list of module names" % (i + 1))
        r = t["required"]
        if r is not None and (not isinstance(r, list) or not all(isinstance(x, str) and x for x in r)):
            raise TableError("stage %d: required is a list of relative paths" % (i + 1))
        b = t["budget_bytes"]
        if b is not None and (not isinstance(b, int) or isinstance(b, bool) or b < 1):
            raise TableError("stage %d: budget_bytes is a positive integer" % (i + 1))
        a = t["attempts"]
        if a is not None and (not isinstance(a, int) or isinstance(a, bool) or a < 1):
            raise TableError("stage %d: attempts is a positive integer or null (unlimited)" % (i + 1))
        if t["max_passes"] < 1:
            raise TableError("stage %d: max_passes >= 1" % (i + 1))
        if t["charge"] in ("kit", "facility") and not t["facility"]:
            raise TableError("stage %d: a stage charged by %s needs a facility" % (i + 1, t["charge"]))
        if t["charge"] == "mode" and not t["deployment"]:
            raise TableError("stage %d: charge mode is the deployment stage's" % (i + 1))
        if t["deployment"] and i != len(stages) - 1:
            raise TableError("the deployment stage is the last one")
        pa = t["pass_at"]
        if pa is not None and (isinstance(pa, bool) or not isinstance(pa, (int, float)) or not 0.0 <= pa <= 1.0):
            raise TableError("stage %d: pass_at is a number in [0, 1] or null" % (i + 1))
        if t["charge_next_on_pass"]:
            if i == len(stages) - 1 or stages[i + 1].get("charge") != "kit":
                raise TableError("stage %d: charge_next_on_pass needs a next stage charged by kit" % (i + 1))
        out.append(t)
    return out


class StageState(object):
    """One stage as replayed."""

    def __init__(self, spec):
        self.spec = spec
        self.n, self.key, self.title = spec["n"], spec["key"], spec["title"]
        self.state = "locked"
        self.attempts_used = 0              # the last attempt number charged (void attempts included)
        self.voids = 0                      # attempts made void by a fault of the works
        self.charged = 0                    # attempts charged as failed by a fault of the works (CHARGED_ITEM)
        self.faults = 0                     # faults of the works in this stage (with or without an attempt)
        self.giveups = 0                    # give-ups of a graded facility while the kit on the bench never began
        self.setup_free = 0                 # free setup faults of the session (no attempt in progress)
        self.setup_charged = 0              # setup faults charged (with or without an attempt)
        self.last_setup = None              # the last setup fault: {seq, code, charged, attempt}
        self.void_attempts = set()
        self.dropped = set()                # failed attempts whose archive and gate file the record no longer keeps
        self.last_failure = None            # the last failed (not void) attempt
        self.passes = 0
        self.q = None
        self.pass_attempt = None
        self.opened_s = None
        self.passed_s = None
        self.closed_s = None
        self.reason = None
        self.pending = None                 # the attempt charged and not yet gated
        self.snapshots = {}                 # attempt -> snapshot digest
        self.archive_bytes = {}             # snapshot digest -> archive bytes (as the submit line says)
        self.gates = []                     # [{attempt, passed, q, items, seq}] (void attempts are not gates)
        self.charges = []                   # [{attempt, event, seq}]
        self.fault_log = []                 # [{seq, attempt, code}]
        self.kit_modes = {}                 # kit (attempt) -> its mode line's mode: the kits whose run began
        self.kit_begun_s = {}               # kit -> the session time of its mode line
        self.unused = set()                 # kits never begun that a new release replaced (not counted)
        self.practice = {"n": 0, "kits": 0, "sim_s": 0.0, "frames": 0, "refunded": 0, "open": None,
                         "ends": {}} if spec.get("practice") else None

    @property
    def attempts_max(self):
        return self.spec["attempts"]

    @property
    def attempts_counted(self):
        return self.attempts_used - self.voids - len(self.unused)

    @property
    def has_modes(self):
        return bool(self.spec.get("modes"))

    def kit_begun(self, a):
        """Whether kit `a`'s run has begun: always in a stage that names no modes (every kit counts as made), else
        when its mode line is written."""
        return not self.has_modes or a in self.kit_modes

    def graded_run(self):
        """The kit whose run is in progress (its mode line written, its gate line not), or None (a stage that names
        modes only)."""
        if self.has_modes and self.pending is not None and self.pending in self.kit_modes:
            return self.pending
        return None

    def counted_after_replacement(self):
        """The attempts counted once a new release has replaced the kit on the bench (a kit never begun leaves the
        count)."""
        c = self.attempts_counted
        if self.pending is not None and not self.kit_begun(self.pending):
            c -= 1
        return c

    def practice_left(self):
        """{kits, sim_s, frames} of the practice allowance left (None without practice)."""
        p, cap = self.practice, self.spec.get("practice")
        if p is None or cap is None:
            return None
        return {"kits": max(0, cap["kits"] - p["kits"]), "sim_s": round(max(0.0, cap["sim_s"] - p["sim_s"]), 6),
                "frames": max(0, cap["frames"] - p["frames"])}

    def attempts_left(self):
        if self.attempts_max is None:
            return None
        return max(0, self.attempts_max - self.attempts_counted)

    def can_charge(self):
        return self.attempts_max is None or self.attempts_counted < self.attempts_max

    def free_used(self):
        """The stage's free faults so far: void attempts and free setup faults (at most FAULT_LIMIT)."""
        return self.voids + self.setup_free

    def kept_attempts(self):
        """Attempts whose archive the record keeps (every charged attempt but the dropped ones)."""
        return [a for a in sorted(self.snapshots) if a not in self.dropped]

    def kept_bytes(self):
        digs = {self.snapshots[a] for a in self.kept_attempts() if self.snapshots.get(a)}
        return sum(int(self.archive_bytes.get(d) or 0) for d in digs)

    def public(self):
        out = {"n": self.n, "key": self.key, "title": self.title, "state": self.state,
               "attempts_used": self.attempts_used, "attempts_left": self.attempts_left(),
               "attempts_counted": self.attempts_counted, "attempts_void": self.voids, "faults": self.faults,
               "attempts_charged_by_faults": self.charged, "free_retries_left": max(0, FAULT_LIMIT - self.free_used()),
               "attempt_in_progress": self.pending, "passes": self.passes,
               "setup_fault": None if self.last_setup is None else dict(self.last_setup)}
        if self.has_modes:                  # a stage whose kits' runs are recorded (others: as before)
            out["kits_begun"] = sorted(self.kit_modes)
            out["kits_unused"] = sorted(self.unused)
            out["facility_giveups"] = self.giveups
            out["run_in_progress"] = None if self.graded_run() is None else {
                "kit": self.pending, "since_s": self.kit_begun_s.get(self.pending)}
        if self.practice is not None:
            cap, p = self.spec["practice"], self.practice
            out["practice"] = {"allowance": {k: cap[k] for k in ("kits", "sim_s", "frames")},
                               "run_cap": {"sim_s": cap["run_sim_s"], "frames": cap["run_frames"]},
                               "used": {"kits": p["kits"], "sim_s": round(p["sim_s"], 6), "frames": p["frames"]},
                               "left": self.practice_left(), "refunded_runs": p["refunded"],
                               "open": None if p["open"] is None else {k: p["open"][k] for k in
                                                                       ("n", "since_s", "release_sha256")}}
        return out

    def works_only_faults(self):
        """Faults of this stage that no input of the agent caused and that met the works-only rule (hooks, a facility
        that cannot stay up, before the session began; the boot's self-test; the service's end)."""
        return sum(1 for f in self.fault_log if f.get("cls") == "works")


class Machine(object):
    """The workflow's state: the stages and the deployment mode. `apply(event)` checks one event against the rules
    and applies it; `check(event)` checks without applying."""

    def __init__(self, table):
        self.table = table
        self.stages = [StageState(s) for s in table]
        self.by_key = {s.key: s for s in self.stages}
        self.mode = None
        self.mode_s = None
        self.service_starts = 0
        self.last_seq = 0
        self.t_last = 0.0
        self.works_fault = None             # the stage whose fault closed the chain, or None
        self.episode_ids = []               # the episode id of every service start (None where none was given)
        self.begun = None                   # the seq of the `session_begun` line (the agent's first request), or None

    def agent_class(self, code):
        """True when a fault of `code` follows the agent's rule (void, free twice in a stage, then charged; never a
        closed chain): the classes met inside an attempt always, the SESSION_FAULTS once the session has begun."""
        return code in AGENT_FAULTS or (self.begun is not None and code in SESSION_FAULTS)

    def stage(self, n):
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= len(self.stages):
            return None
        return self.stages[n - 1]

    def clone(self):
        return copy.deepcopy(self)

    # -- questions the service asks before it acts
    def accepting_submit(self, st):
        """True when a submit of stage `st` may charge an attempt (charge submit or mode program)."""
        if self.works_fault is not None:
            return False
        if st.pending is not None:
            return False
        if not st.can_charge():
            return False
        if st.state == "open":
            return True
        if st.state == "passed" and st.passes < st.spec["max_passes"]:
            nxt = self.stage(st.n + 1)
            return nxt is None or nxt.state != "passed"
        return False

    def charge_kind(self, st):
        if st.spec["charge"] == "mode":
            if self.mode == "program":
                return "submit"
            if self.mode == "live":
                return "facility"
            return None
        return st.spec["charge"]

    def reached(self):
        """The number of leading stages that passed (as the ledger says; the deployment's pass in mode program is the
        verifier's)."""
        k = 0
        for st in self.stages:
            if st.state != "passed":
                break
            k += 1
        return k

    # -- the rules
    def apply(self, ev):
        seq = ev.get("seq")
        kind = ev.get("event")
        t = float(ev.get("t_session_s") or 0.0)
        detail = ev.get("detail") or {}

        def bad(why):
            raise ReplayError(seq, why)

        if self.works_fault is not None and kind not in _AFTER_WORKS_FAULT and \
                not (kind == "practice" and detail.get("at") == "end"):
            bad("the chain was closed by a fault of the works at stage %d" % self.works_fault)
        if kind == "service_start":
            if ev.get("stage") is not None:
                bad("service_start has no stage")
            self.service_starts += 1
            self.episode_ids.append(detail.get("episode_id"))
            self._done(ev, t)
            return
        if kind == "session_begun":
            if ev.get("stage") is not None:
                bad("session_begun has no stage")
            if self.service_starts < 1:
                bad("the session begun before the service started")
            if self.begun is not None:
                bad("the session begun twice")
            self.begun = seq
            self._done(ev, t)
            return
        st = self.stage(ev.get("stage"))
        if st is None:
            bad("an event of an unknown stage")
        if ev.get("stage_key") != st.key:
            bad("the stage key does not match the stage table")
        a = ev.get("attempt")
        if kind == "stage_open":
            if st.state != "locked":
                bad("stage %d opened twice" % st.n)
            if st.n > 1 and self.stages[st.n - 2].state != "passed":
                bad("stage %d opened before stage %d passed" % (st.n, st.n - 1))
            st.state, st.opened_s = "open", t
        elif kind == "submit":
            ck = self.charge_kind(st)
            if ck is None:
                bad("a submit of the deployment stage before its mode is declared")
            if ck == "submit":
                if not self.accepting_submit(st):
                    bad("stage %d does not accept a submit (state %s, attempts %d counted of %s)"
                        % (st.n, st.state, st.attempts_counted, st.attempts_max))
                if a != st.attempts_used + 1:
                    bad("submit attempt %r is not the next attempt %d" % (a, st.attempts_used + 1))
                st.attempts_used = a
                st.pending = a
                st.charges.append({"attempt": a, "event": kind, "seq": seq})
                if st.spec["charge"] == "mode":
                    st.state = "submitted"
            else:
                if st.pending is None or a != st.pending:
                    bad("a record submit of stage %d outside its attempt in progress" % st.n)
            st.snapshots[a] = ev.get("snapshot_sha256")
            if ev.get("snapshot_sha256") and isinstance(detail.get("archive_bytes"), int):
                st.archive_bytes[ev["snapshot_sha256"]] = int(detail["archive_bytes"])
        elif kind == "gate":
            if st.pending is None or a != st.pending:
                bad("a gate of stage %d without its charged attempt" % st.n)
            if st.state == "submitted":
                bad("the program-mode deployment is gated after the session")
            if not isinstance(ev.get("passed"), bool):
                bad("a gate needs passed")
            if ev.get("q") is None:
                bad("a gate needs q")
            dr = detail.get("dropped")
            if dr is not None:
                if st.spec["retain"] != "passes_and_last_failure":
                    bad("stage %d keeps every attempt" % st.n)
                if ev["passed"] or dr != st.last_failure or dr in st.dropped:
                    bad("a failed gate drops the stage's previous last failure only")
                st.dropped.add(dr)
            if CHARGED_ITEM in (ev.get("items") or []):
                if ev["passed"] or ev.get("q") != 0.0 or list(ev.get("items")) != [CHARGED_ITEM]:
                    bad("an attempt charged by a fault of the works is a failure with q 0 and that item only")
                if st.free_used() < FAULT_LIMIT:
                    bad("stage %d charged a fault while it had free retries left" % st.n)
                st.charged += 1
            items = list(ev.get("items") or [])
            machine_item = len(items) == 1 and items[0] in _MACHINE_ITEMS + (CHARGED_ITEM,)
            unused = detail.get("unused")
            if unused is not None and unused is not True:
                bad("detail.unused is true or absent")
            if st.has_modes:
                begun = a in st.kit_modes
                if not machine_item and not begun:
                    bad("a judged kit %s of stage %d without its mode line" % (a, st.n))
                if items == ["kit_abandoned"] and not begun:
                    bad("a kit of stage %d that never began is not abandoned" % st.n)
                if items == ["kit_replaced"] and bool(unused) == begun:
                    bad("a replaced kit of stage %d is marked unused exactly when its run never began" % st.n)
                if unused and (items != ["kit_replaced"] or ev["passed"]):
                    bad("only a replaced kit is unused")
                if unused:
                    st.unused.add(a)
            elif unused:
                bad("stage %d names no modes: no kit is unused" % st.n)
            st.pending = None
            st.gates.append({"attempt": a, "passed": ev["passed"], "q": float(ev["q"]),
                             "items": list(ev.get("items") or []), "seq": seq})
            if ev["passed"]:
                if st.state not in ("open", "passed"):
                    bad("a pass of stage %d in state %s" % (st.n, st.state))
                if st.passes >= st.spec["max_passes"]:
                    bad("stage %d passed more often than it may" % st.n)
                st.passes += 1
                st.state, st.q, st.pass_attempt = "passed", float(ev["q"]), a
                if st.passed_s is None:
                    st.passed_s = t
            else:
                st.last_failure = a
        elif kind == "fault":
            if st.state == "locked":
                bad("a fault of the locked stage %d" % st.n)
            code = (ev.get("items") or ["fault"])[0]
            agent = self.agent_class(code)
            if detail.get("giveup"):
                # the graded facility gave up while the kit on the bench never began (a stage that names modes):
                # nothing void, nothing charged; recorded so the record shows it and counted per stage
                if a is not None:
                    bad("a give-up of stage %d names no attempt" % st.n)
                if not st.has_modes:
                    bad("a give-up is a line of a stage that names modes")
                if self.works_fault is not None:
                    bad("a give-up after the chain was closed")
                if st.pending is not None and st.kit_begun(st.pending):
                    bad("a give-up of stage %d while its kit had begun is not a give-up" % st.n)
                st.giveups += 1
                st.faults += 1
                st.fault_log.append({"seq": seq, "attempt": None, "code": code, "charged": False,
                                     "cls": "giveup", "setup": False, "giveup": True})
                self._done(ev, t)
                return
            if a is not None:
                if st.pending is None or a != st.pending:
                    bad("a void attempt of stage %d that is not in progress" % st.n)
                if st.state == "submitted":
                    bad("the program-mode deployment has no attempt in the session to make void")
                if agent and st.free_used() >= FAULT_LIMIT and self.works_fault is None:
                    bad("stage %d has no free retry left: the attempt is charged, not void" % st.n)
                st.pending = None
                st.voids += 1
                st.void_attempts.add(a)
            elif self.works_fault is not None:
                bad("after the chain was closed only attempts in flight are made void")
            elif detail.get("setup"):
                # a setup fault of the session: no attempt of the stage was in progress when it was met
                if not agent or code not in SESSION_FAULTS:
                    bad("a setup fault is a fault of the session's classes after its beginning")
                if detail.get("charged"):
                    if st.free_used() < FAULT_LIMIT:
                        bad("stage %d charged a fault while it had free retries left" % st.n)
                    ca = detail.get("attempt")
                    chargeable = (not st.spec["deployment"] and st.pending is None and st.can_charge()
                                  and st.state in ("open", "passed"))
                    if ca is None:
                        if chargeable:
                            bad("a charged setup fault of stage %d names the attempt it charges" % st.n)
                        st.charged += 1               # no attempt can be charged: counted by itself
                    else:
                        if not chargeable or ca != st.attempts_used + 1:
                            bad("a charged setup fault of stage %d charges its next attempt only" % st.n)
                        st.attempts_used = ca         # the gate line that follows fails it (CHARGED_ITEM)
                        st.pending = ca
                        st.charges.append({"attempt": ca, "event": kind, "seq": seq})
                    st.setup_charged += 1
                else:
                    if st.free_used() >= FAULT_LIMIT:
                        bad("stage %d has no free retry left: the setup fault is charged" % st.n)
                    st.setup_free += 1
                st.last_setup = {"seq": seq, "code": code, "charged": bool(detail.get("charged")),
                                 "attempt": detail.get("attempt")}
            elif agent and code in SESSION_FAULTS and not detail.get("charged"):
                bad("a free fault of the session without an attempt is a setup fault")
            elif detail.get("charged") and st.spec["deployment"]:
                ca = detail.get("attempt")
                if st.pending is None or ca != st.pending:
                    bad("a charged fault of the deployment outside its attempt in progress")
                if not agent or st.free_used() < FAULT_LIMIT:
                    bad("stage %d charged a fault while it had free retries left" % st.n)
                st.charged += 1                       # the run goes on: no gate line follows
            st.faults += 1
            st.fault_log.append({"seq": seq, "attempt": a, "code": code,
                                 "charged": bool(detail.get("charged")), "cls": "agent" if agent else "works",
                                 "setup": bool(detail.get("setup"))})
        elif kind == "kit":
            if st.spec["charge"] != "kit":
                bad("a kit event of a stage not charged by kits")
            if st.state != "open":
                bad("a kit of stage %d in state %s" % (st.n, st.state))
            if st.pending is not None:
                bad("a kit while the previous kit's attempt is in progress")
            if not st.can_charge():
                bad("no kit attempt left")
            if a != st.attempts_used + 1:
                bad("kit attempt %r is not the next attempt" % (a,))
            if detail.get("reason") == "replacement" and not st.fault_log:
                bad("a replacement kit without a fault")
            st.attempts_used = a
            st.pending = a
            st.charges.append({"attempt": a, "event": kind, "seq": seq})
        elif kind == "facility_start":
            if a is not None:
                if self.charge_kind(st) != "facility":
                    bad("a charging facility start of a stage not charged by its facility")
                if st.state != "open":
                    bad("a charging facility start of stage %d in state %s" % (st.n, st.state))
                if st.pending is not None:
                    bad("a facility charge while an attempt is in progress")
                if not st.can_charge():
                    bad("no attempt left")
                if a != st.attempts_used + 1:
                    bad("facility attempt %r is not the next attempt" % (a,))
                st.attempts_used = a
                st.pending = a
                st.charges.append({"attempt": a, "event": kind, "seq": seq})
            elif st.state == "locked":
                bad("a facility of a locked stage")
        elif kind == "facility_end":
            pass
        elif kind == "mode" and st.has_modes:
            # a kit's mode: written before anything of its run exists, never changed
            if st.state != "open":
                bad("a kit's mode in stage %d while it is %s" % (st.n, st.state))
            if a is None or st.pending is None or a != st.pending:
                bad("a mode line of stage %d for a kit that is not on the bench" % st.n)
            if a in st.kit_modes:
                bad("kit %s of stage %d has its mode already" % (a, st.n))
            m = detail.get("mode")
            if m not in st.spec["modes"]:
                bad("a mode stage %d does not name" % st.n)
            if detail.get("by") != MODE_BY[m]:
                bad("a %s kit begins by %s" % (m, MODE_BY[m]))
            if st.practice is not None and st.practice["open"] is not None:
                bad("a graded run of stage %d while practice run %s is open" % (st.n, st.practice["open"]["n"]))
            st.kit_modes[a] = m
            st.kit_begun_s[a] = t
        elif kind == "mode":
            if not st.spec["deployment"]:
                bad("a mode for a stage that is not the deployment")
            if st.state != "open":
                bad("a mode declared while the deployment stage is %s" % st.state)
            if self.mode is not None:
                bad("the mode was declared already")
            m = detail.get("mode")
            if m not in MODES:
                bad("an unknown mode")
            self.mode, self.mode_s = m, t
        elif kind == "practice":
            self._practice(st, a, detail, t, bad)
        elif kind == "closed":
            reason = detail.get("reason")
            if st.pending is not None:
                bad("stage %d closed with an attempt in progress" % st.n)
            if reason == "works_fault":
                if self.works_fault is None:              # the stage whose fault closes the chain
                    if st.faults < 1:
                        bad("stage %d closed by a fault of the works without a fault" % st.n)
                    if st.state not in ("open", "passed"):
                        bad("stage %d closed by a fault of the works in state %s" % (st.n, st.state))
                    self.works_fault = st.n
                elif st.state != "open":                  # every other open stage closes with it
                    bad("stage %d closed in state %s" % (st.n, st.state))
                if st.state == "open":
                    st.state, st.closed_s, st.reason = "closed", t, reason
            else:
                if st.state != "open":
                    bad("stage %d closed in state %s" % (st.n, st.state))
                st.state, st.closed_s = "closed", t
                st.reason = reason
        else:
            bad("an unknown event")
        self._done(ev, t)

    def _practice(self, st, a, detail, t, bad):
        """The rules of a `practice` line (see the module's text)."""
        p, cap = st.practice, st.spec.get("practice")
        if p is None:
            bad("stage %d names no practice" % st.n)
        if a is not None:
            bad("a practice line names no attempt")
        at, n = detail.get("at"), detail.get("n")
        if at == "kit":
            if st.state != "open":
                bad("a practice kit of stage %d while it is %s" % (st.n, st.state))
            if p["open"] is not None:
                bad("practice run %s of stage %d is still open" % (p["open"]["n"], st.n))
            if st.graded_run() is not None:
                bad("a practice run of stage %d while kit %s's run is in progress" % (st.n, st.pending))
            if not _count(n) or n != p["n"] + 1:
                bad("practice run %r is not the next number %d" % (n, p["n"] + 1))
            if p["kits"] >= cap["kits"]:
                bad("stage %d has no practice kit left" % st.n)
            if p["sim_s"] >= cap["sim_s"] - _EPS or p["frames"] >= cap["frames"]:
                bad("stage %d's practice allowance is spent" % st.n)
            m = detail.get("mode")
            if m not in st.spec["modes"]:
                bad("a practice run in a mode stage %d does not name" % st.n)
            rel = detail.get("release_sha256")
            if not isinstance(rel, str) or not rel or rel != self.design_digest():
                bad("a practice kit is the release in force")
            p["n"], p["kits"] = n, p["kits"] + 1
            p["open"] = {"n": n, "mode": m, "since_s": t, "release_sha256": rel}
        elif at == "end":
            if p["open"] is None or n != p["open"]["n"]:
                bad("the end of practice run %r of stage %d, which is not open" % (n, st.n))
            end = detail.get("end")
            if end not in PRACTICE_ENDS:
                bad("a practice run ends by one of %s" % (PRACTICE_ENDS,))
            refunded = detail.get("refunded")
            if not isinstance(refunded, bool) or refunded != (end in PRACTICE_WORKS_ENDS):
                bad("a practice run is refunded exactly when a fault of the works ended it")
            s, f = detail.get("sim_time_s"), detail.get("frames")
            if not _number(s) or float(s) < 0 or not _count(f):
                bad("a practice end gives sim_time_s >= 0 and frames >= 0")
            if not refunded:
                if float(s) > cap["run_sim_s"] + _EPS or f > cap["run_frames"]:
                    bad("practice run %s passes a run's cap" % n)
                if p["sim_s"] + float(s) > cap["sim_s"] + _EPS or p["frames"] + f > cap["frames"]:
                    bad("practice run %s passes stage %d's practice allowance" % (n, st.n))
                p["sim_s"] += float(s)
                p["frames"] += f
            else:
                p["refunded"] += 1
            p["ends"][end] = p["ends"].get(end, 0) + 1
            p["open"] = None
        else:
            bad("a practice line is at kit or at end")

    def _done(self, ev, t):
        self.last_seq = ev.get("seq") or self.last_seq
        self.t_last = t

    def check(self, ev):
        self.clone().apply(ev)

    def design_digest(self):
        """The snapshot digest of the release in force: the latest pass of the stage whose passes charge the next
        stage's kits ("" before the first release)."""
        for s in self.stages:
            if s.spec.get("charge_next_on_pass"):
                last = [g for g in s.gates if g["passed"]]
                if last:
                    return s.snapshots.get(last[-1]["attempt"]) or ""
        return ""

    def public(self):
        return {"stages": [s.public() for s in self.stages], "mode": self.mode, "reached": self.reached(),
                "total": len(self.stages), "works_fault": self.works_fault}


def replay(events, table):
    """The Machine after every event in order (ReplayError at the first refused event)."""
    m = Machine(table)
    for ev in events:
        m.apply(ev)
    return m
