"""Facilities: physical stations of the works (the assembly cell, the bench, the site) served in their own process.

The worker starts a facility while one of its stages is open: a fresh interpreter (the service's account, the
worker's seccomp filter inherited, not dumpable, killed with the worker) that receives the facility's listening
socket, a socketpair to the worker and a second one on which the worker tells it of the session's end. The host
imports the facility plugin, calls `start(fctx)` and serves the agent's connections on the socket (one at a time; a
second one is answered `busy`): one JSON line per request (strict JSON: no NaN, nesting at most 32 deep, at most
1 MiB), {"id", "method", "params"} -> {"id", "result"} or {"id", "error", "detail"}, each handled by the plugin's
`handle(method, params)`. No request can end the facility: a line that does not parse is answered `bad_request`, a
request the plugin raises on is answered `internal`, a reply that is not plain JSON with finite numbers is answered
`internal`. Three `internal` answers in a row are reported to the worker: while an attempt, a kit or a hook of the
facility's stages is in progress they are a fault of the works (that attempt is void) and the facility starts again;
otherwise they are logged and the same process goes on. The host tells the worker when the plugin's start() has
returned (`ready`) and when the first agent's request arrives (`request_seen`); a process that ends before `ready` is
a failed start, a process that ends after `ready` without having received a request is a quiet death, and a process
that ends after it received a request is started again without limit (paced). facility_max_starts failed starts or
facility_quiet_deaths quiet deaths in a row make the facility `facility_unavailable`: before the session's first
request the chain closes (it cannot stay up on its own); after it, a fault of the stage it serves (module worker:
free twice, then charged). After ANY charged fault of one of its stages the runner is `held`: the works start it
again only at the agent's next move on one of its stages (a submit, a kit order, the mode, a charge) or at a request
to its socket that asks for something (a method that is not one of its polls); a bare connection or a poll is
answered with what happened and what the next request does, and starts nothing. The hold is kept on disk. A facility
that declares FACILITY["methods"] (every request it serves) answers a method outside them, sent while it is held,
`unknown_method`: no move. A practice facility (configuration `practice: true`) is never held and its faults, deaths
and failed starts count nothing: its open practice run ends refunded, and after facility_max_starts failed starts it
rests until a request to its socket that asks for something (no fault line, nothing charged, no closed chain).
When the worker stops a facility it asks the host to close: the host calls the plugin's close() (a run still open is
recorded) and exits; after a wait the process is terminated.

The facility never holds the task secret: keyed draws and sealed files go through the worker. The plugin reaches the
worker through its context:
  fctx.status()                           the works' status (stages, attempts in progress, the mode, the clock, what
                                          is being manufactured) plus the released design's digest
  fctx.charge(stage, detail)              charge the next attempt of a stage the facility gates (written to the
                                          ledger before it returns): {"attempt": n} or raises FacilityRefused
  fctx.report(stage, attempt, result)     the gate's result (as run_gate returns it): written to the ledger; returns
                                          the public report the agent may see (a stage whose kits' runs are recorded
                                          refuses the report of a kit whose run never began: run_not_begun)
  fctx.run_begin(stage, attempt)          the graded facility begins the run of the kit on the bench: in a stage whose
                                          kits' runs are recorded the works write the kit's line first (once;
                                          `already` when it was written before); elsewhere nothing is written
                                          (`recorded` false). Refused while a practice run is open (practice_running)
  fctx.practice_begin(detail=None)        a practice facility begins its next run on the release in force; returns
                                          {stage, n, release_sha256, limits {sim_s, frames}}: the run must end
                                          within those limits. Refused while a graded run is in progress (graded_run),
                                          when the allowance is spent (practice_spent), before a release (no_release)
  fctx.practice_end(n, end, sim_time_s, frames, **counts)  a practice facility ends its open run by one of
                                          machine.PRACTICE_FACILITY_ENDS: `works_fault` (a fault of its own
                                          instrument) is refunded (its time and frames given back, never its place
                                          among the practice kits), any other adds them; beyond the limits it is
                                          recorded at them (over_cap, the works' own end). The works' other ends
                                          (facility_died, facility_unavailable, worker_restart, service_ended) and
                                          over_cap given by a facility are refused (bad_params; nothing changes)
A practice facility's report leaves it by two replies only, `inspect` and `finish`, each reply being the report: they
pass the works' filter on their way out: only the keys of PRACTICE_REPORT_KEYS (and, per mate, PRACTICE_MATE_KEYS)
with values of their kind reach the engineer; anything else is stripped and logged (a `facility` line of the service
log with what `practice_report_stripped`). From the top level of the result of every other reply of a practice
facility the keys of PRACTICE_REPORT_ONLY_KEYS are stripped and logged (what `practice_reply_stripped`); a refusal
goes out whole. A graded facility's replies are never filtered.
  fctx.draw(stage_key, attempt, purpose, n, *counters)   keyed bytes (counters start with the stage key, the attempt
                                          and the released design's digest)
  fctx.draw_keyed(purpose, counters, n)   keyed bytes for counters of the plugin's own choice
  fctx.snapshot_of(stage_key, attempt=None)  the gate-side copy of a frozen hand-in (None: the stage's passing
                                          attempt), or None: a path for fctx.child, unreadable in the facility
  fctx.child(argv, timeout_s, mem_bytes, stdin=b"", stage_key=None, attempt=None, cpu_s=None)  a confined parser
                                          on that frozen hand-in (gates.ChildResult)
  fctx.seal_write(relpath, obj) / fctx.seal_read(relpath)   sealed JSON under the record folder (written by the
                                          worker; record.json, ledger.jsonl, state.json and acceptance/ are refused)
  fctx.fault(code, why="")                a fault of the facility itself (FAULT_CODES): returns True when it counted
                                          (an attempt or a kit of its stages was in progress: void, or charged after
                                          the stage's free retries); the plugin then ends its process (a fresh one
                                          takes over). False: nothing was in progress, it is logged and the process
                                          goes on. A code outside FAULT_CODES raises ValueError. fctx.last_fault_outcome
                                          then says what the works made of it: "void" (the attempt is void and not
                                          counted), "charged" (the attempt is charged; in the deployment stage the
                                          attempt stays in progress and the run goes on: the shift that met the fault
                                          counts as it stood), "closed" (the chain is closed) or None (not counted).
  fctx.restart                            the restart context of this process: {"after": "first" | "stop" | "death",
                                          "fault": the facility's last counted fault or None} with the fault as
                                          {"code", "outcome" ("void" | "charged" | "closed"), "stage", "attempt",
                                          "seq" (the ledger line), "t_session_s"}: the same answer for a fault the
                                          facility reported itself and for one the works counted when its process died.
                                          A fault is named once: in the context of the first process started after it
                                          (kept on disk, so also after a worker's restart); later starts find None
  fctx.state_dir(stage_key), fctx.works_dir, fctx.hidden_dir, fctx.cache_dir, fctx.regime, fctx.log(**fields)
  fctx.session_over()                     True once the session's time is over
Every facility process the worker starts is logged with its process id (service.log, kind facility_spawned), and the
ledger's facility_start line of a process start says how the facility's previous process ended (detail.after: first,
stop or death).
A plugin object may define session_end(): called once when the session's time is over, to end a run as it stands
(report it) before the host refuses further traffic (`session_over`); and close(): called when the host stops the
facility. A plugin validates every parameter the agent sends and answers an error code for a bad one (it never
raises on agent input) and never takes a value the agent supplies as a gate result.
While no facility process runs, the worker answers its socket with `facility_closed`.
"""

import json
import os
import re
import select
import socket
import subprocess
import sys
import threading
import time
import traceback

from . import canon as _canon
from . import chan

__all__ = ["FacilityRunner", "FacilityRefused", "main", "LINE_CAP", "INTERNAL_IN_A_ROW", "FAULT_CODES", "pins_for_log"]

# the codes a facility may report as its own fault (fctx.fault): what failed inside the works' station, never the
# agent's input
FAULT_CODES = ("facility_internal", "cell_wall_guard", "facility_wall_guard", "facility_instrument",
               "facility_render", "facility_state")

BOOT = ("import sys; sys.path.insert(0, sys.argv[1]); from msworks.facility_host import main; "
        "main(int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]))")
LINE_CAP = 1 << 20
INTERNAL_IN_A_ROW = 3
_SEAL_REFUSED = ("record.json", "ledger.jsonl", "state.json", "acceptance/", "snapshots/", "outbox/")
_SEAL_REFUSED_NAMES = ("deliveries.json", "hooks.json", "facility_holds.json")
HELD_READ_S = 2.0                                  # how long a held facility's socket waits for the request line
# the answer to a line the strict reader refuses, from a running facility and from a closed socket alike
BAD_LINE = "one JSON object a line (strict JSON: no NaN, at most %d deep)" % _canon.MAX_DEPTH


class FacilityRefused(Exception):
    def __init__(self, code, detail=""):
        Exception.__init__(self, code)
        self.code, self.detail = code, detail


# -------------------------------------------------------------------------------------------- the worker's side
class FacilityRunner(object):
    def __init__(self, works, spec, listener):
        self.works, self.spec, self.listener = works, spec, listener
        self.proc = None
        self.sock = None
        self.ctl = None
        self.starts = 0
        self.failed_starts = 0                         # starts whose process ended before its plugin was ready
        self.quiet_deaths = 0                          # deaths in a row after `ready` with no request received
        self.short_deaths = 0                          # deaths in a row within 5 s of a start (the restarts' pace)
        self.got_request = False                       # this process has received an agent's request
        self.ready = False
        self.t_start = 0.0
        self.stopping = False
        self.given_up = False
        self.held = False                              # not started again until the agent's next move (worker)
        self.resting = False                           # a practice facility that gave up: a request to it wakes it
        self.fault_reported = False
        self.inflight = 0                              # requests of the facility the worker is still answering
        self.results = []                              # result folders of this process's children
        self.last_end = None                           # how this runner's previous process ended: stop | death
        threading.Thread(target=self._closed_answer, name="msworks-fac-" + spec["name"], daemon=True).start()

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def start(self):
        w = self.works
        python = w.cfg["python"] or sys.executable
        pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        mine, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        ctl_mine, ctl_theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
        from .numeric import child_env
        env = child_env({"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "HOME": w.paths["state_dir"]},
                        w.cfg["child_env"])            # the configuration's child_env, then the numeric pins
        lfd = self.listener.fileno()
        argv = [python, "-I", "-B", "-c", BOOT, pkg_parent, str(lfd), str(theirs.fileno()), str(ctl_theirs.fileno())]

        def spawn():
            return subprocess.Popen(argv, pass_fds=(lfd, theirs.fileno(), ctl_theirs.fileno()), close_fds=True,
                                    cwd="/", env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
        try:
            spawner = getattr(w, "spawner", None)     # the worker's long-lived thread (the facility dies with it)
            self.proc = spawner.call(spawn) if spawner is not None else spawn()
        except Exception as exc:  # noqa: BLE001 - an OSError of the spawn, or the spawner thread's own failure
            w.log.write(kind="facility_spawn_failed", facility=self.spec["name"], err=str(exc)[:200])
            for s in (mine, theirs, ctl_mine, ctl_theirs):
                s.close()
            self.starts += 1
            self._spawn_failed()
            return False
        theirs.close()
        ctl_theirs.close()
        self.starts += 1
        w.log.write(kind="facility_spawned", facility=self.spec["name"], pid=self.proc.pid, start=self.starts,
                    after=self.last_end or "first")
        self.sock, self.ctl = mine, ctl_mine
        self.stopping = False
        self.fault_reported = False
        self.ready = False
        self.got_request = False
        self.t_start = time.monotonic()
        from .worker import guarded_roots
        init = {"op": "init", "name": self.spec["name"], "module": self.spec["module"],
                "plugin_path": w.cfg["plugin_path"], "stages": self.spec["stages"], "table": w.table,
                "paths": w.paths, "hidden_dir": w.hidden_dir, "cache_dir": self._cache_dir(w), "regime": w.regime,
                "practice": bool(self.spec.get("practice")),
                "guard": guarded_roots(w.cfg),
                "line_cap": int(w.cfg["line_cap"]),
                "restart": {"after": self.last_end or "first", "fault": self._restart_fault(w)}}
        self.restart_told = init["restart"]["fault"]    # marked as told once this process reports ready
        chan.send(mine, init)
        threading.Thread(target=self._serve, args=(mine, self.proc), daemon=True).start()
        return True

    def _spawn_failed(self):
        """A start whose process could not be spawned is a failed start, as a process that ends before `ready` is:
        it counts toward facility_max_starts, is tried again at the restarts' pace (on its own thread, never under the
        caller's lock) through the worker's death path, and the give-up after facility_max_starts is a fault of the
        stage the facility serves (sync_facilities). A hold set meanwhile is kept (sync_facilities starts nothing)."""
        self.stopping = False
        self.last_end = "death"
        self.failed_starts += 1
        self.short_deaths += 1
        delay = min(4.0, 0.5 * (2 ** min(self.short_deaths, 3)))
        name = self.spec["name"]

        def again():
            time.sleep(delay)
            if self.stopping or self.running():
                return
            w = self.works
            try:
                w.log.write(kind="facility_died", facility=name, code=None, ready=False, spawned=False)
                w.facility_died(name)
            except Exception:  # noqa: BLE001
                try:
                    w.log.write(kind="facility_retry_failed", facility=name, tb=traceback.format_exc(limit=6))
                except Exception:  # noqa: BLE001
                    pass

        threading.Thread(target=again, name="msworks-fac-retry-" + name, daemon=True).start()

    def _restart_fault(self, w):
        peek = getattr(w, "peek_restart_fault", None)
        if peek is not None:
            return peek(self.spec["name"])
        return dict(getattr(w, "facility_last_fault", {}).get(self.spec["name"]) or {}) or None

    def notify(self, msg):
        try:
            if self.ctl is not None:
                chan.send(self.ctl, msg)
        except OSError:
            pass

    def stop_later(self, delay_s):
        self.stopping = True
        t = threading.Timer(delay_s, self.stop)
        t.daemon = True
        t.start()

    def stop(self, close_wait_s=30.0):
        """End the facility process once the request it is waiting on has been answered (its last report's reply
        may wait for deliveries and hooks), at most 120 s later. The process is first told to close: the host calls
        the plugin's close() (a run still open can be recorded) and exits; after `close_wait_s` it is terminated."""
        self.stopping = True
        t_end = time.monotonic() + 120.0
        while self.inflight and time.monotonic() < t_end:
            time.sleep(0.05)
        time.sleep(0.5 if self.inflight == 0 else 0.0)  # its own reply to the agent goes out meanwhile
        p = self.proc
        if p is not None and p.poll() is None:
            self.notify({"op": "close"})
            try:
                p.wait(timeout=close_wait_s)
            except subprocess.TimeoutExpired:
                self.works.log.write(kind="facility_close_timeout", facility=self.spec["name"])
        self.last_end = "stop"
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=10)
        for s in (self.sock, self.ctl):
            try:
                if s is not None:
                    s.close()
            except OSError:
                pass
        self.remove_results()

    def remove_results(self):
        """The result folders of this facility's children (none is used once its process has ended)."""
        from .gates import remove_result_dirs
        left, self.results = self.results, []
        remove_result_dirs(left, self.works.paths)

    def _serve(self, sock, proc):
        from .worker import Refused
        w, name = self.works, self.spec["name"]
        while True:
            try:
                hdr, payload = chan.recv(sock)
            except (chan.ChannelClosed, OSError, ValueError):
                break
            op = hdr.get("op")
            out = None
            self.inflight += 1
            try:
                if op == "status":
                    res = {"result": w.facility_status(name)}
                elif op == "charge":
                    res = {"result": w.facility_charge(name, hdr.get("stage"), hdr.get("detail"))}
                elif op == "report":
                    res = {"result": w.facility_report(name, hdr.get("stage"), hdr.get("attempt"),
                                                       hdr.get("result"))}
                elif op == "run_begin":
                    res = {"result": w.facility_run_begin(name, hdr.get("stage"), hdr.get("attempt"),
                                                          hdr.get("mode"))}
                elif op == "practice_begin":
                    res = {"result": w.facility_practice_begin(name, hdr.get("mode"), hdr.get("detail"))}
                elif op == "practice_end":
                    res = {"result": w.facility_practice_end(name, hdr.get("n"), hdr.get("detail"))}
                elif op == "snapshot":
                    res = {"result": w.facility_snapshot(hdr.get("stage_key"), hdr.get("attempt"))}
                elif op == "draw":
                    res, out = self._draw(hdr)
                elif op == "seal_write":
                    from .canon import loads_strict
                    rel = self._seal_rel(hdr.get("relpath"))
                    w.seal_write(rel, loads_strict(payload, max_depth=64) if payload else None)
                    res = {"result": True}
                elif op == "seal_read":
                    rel = self._seal_rel(hdr.get("relpath"))
                    out = json.dumps(w.seal_read(rel), allow_nan=False).encode("utf-8")
                    res = {"result": True}
                elif op == "child":
                    r, out = w.facility_child(name, hdr, payload)
                    if r.get("out_dir"):
                        self.results.append(r["out_dir"])
                    res = {"result": r}
                elif op == "ready":
                    self.ready = True
                    pins = hdr.get("pins")
                    if isinstance(pins, dict):
                        w.log.write(kind="facility_pins", facility=name, pid=proc.pid, pins=pins_for_log(pins))
                    mark = getattr(w, "mark_restart_fault_told", None)
                    if mark is not None and getattr(self, "restart_told", None) is not None:
                        mark(name, self.restart_told)   # the fault reached a process that serves
                    res = {"result": True}
                elif op == "request_seen":
                    self.got_request = True             # an agent's request arrived: its later death is restarted
                    self.quiet_deaths = 0
                    w._mark_served()
                    res = {"result": True}
                elif op == "fault":
                    code = str(hdr.get("code") or "facility_internal")[:40]
                    if code not in FAULT_CODES:
                        code = "facility_internal"
                    outcome = w.facility_fault(name, code, str(hdr.get("why"))[:200])
                    self.fault_reported = outcome is not None
                    res = {"result": outcome is not None, "outcome": outcome}
                elif op == "log":
                    w.log.write(kind="facility", facility=name, **{k: v for k, v in (hdr.get("fields") or {}).items()
                                                                  if isinstance(k, str)})
                    res = {"result": True}
                else:
                    res = {"error": "unknown", "detail": "unknown request"}
            except Refused as exc:
                res = {"error": exc.code, "detail": exc.detail}
            except Exception as exc:  # noqa: BLE001
                from .store import SealError
                if isinstance(exc, SealError):
                    res = {"error": "seal", "detail": str(exc)[:200]}
                else:
                    w.log.write(kind="facility_request_failed", facility=name, tb=traceback.format_exc(limit=12))
                    res = {"error": "internal", "detail": "internal error of the works"}
            finally:
                self.inflight -= 1
            try:
                chan.send(sock, res, out)
            except (OSError, chan.ChannelClosed):
                break
            except (TypeError, ValueError):               # a reply that is not JSON: answered as an internal error
                w.log.write(kind="facility_reply_not_json", facility=name, op=str(op)[:32])
                try:
                    chan.send(sock, {"error": "internal", "detail": "internal error of the works"})
                except (OSError, ValueError):
                    break
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        self.remove_results()
        if not self.stopping:
            self.last_end = "death"
        if not self.stopping and not self.ready:
            self.failed_starts += 1                    # it never came up: counted toward facility_max_starts
        elif not self.stopping and not self.got_request:
            self.quiet_deaths += 1                     # up, then dead with no request: toward facility_quiet_deaths
        if not self.stopping:
            lived = time.monotonic() - self.t_start
            self.short_deaths = self.short_deaths + 1 if lived < 5.0 else 0
            if self.short_deaths:
                time.sleep(min(4.0, 0.5 * (2 ** min(self.short_deaths, 3))))    # paced restarts, never a tight loop
        if not self.stopping and not self.fault_reported:
            w.log.write(kind="facility_died", facility=name, code=proc.poll(), ready=self.ready)
            w.facility_died(name)
        elif not self.stopping:
            w.log.write(kind="facility_restarted_after_fault", facility=name)
            with w.lock:
                w.sync_facilities()

    def _cache_dir(self, w):
        """The facility's kit cache: the works' cache for a graded facility; for a practice facility its own folder
        in the practice caches (a sibling of the works' cache, keyed by the facility's name), made here."""
        if not self.spec.get("practice"):
            return w.cache_dir
        from .supervisor import practice_cache_root
        d = os.path.join(practice_cache_root(w.paths), self.spec["name"])
        try:
            os.makedirs(d, mode=0o700, exist_ok=True)
        except OSError:
            pass
        return d

    def practice_purpose(self):
        """The one purpose a practice facility may draw: the one its stage's practice names (machine.PRACTICE_PURPOSE
        unless the entry names another)."""
        from .machine import PRACTICE_PURPOSE
        for s in self.works.table:
            p = s.get("practice") or {}
            if p.get("facility") == self.spec["name"]:
                return p.get("purpose") or PRACTICE_PURPOSE
        return PRACTICE_PURPOSE

    def _draw(self, hdr):
        from .draw import draw
        w = self.works
        n = int(hdr.get("n") or 0)
        if not 0 <= n <= 1 << 24:
            raise ValueError("a draw of 0 to 16 MiB")
        if self.spec.get("practice"):
            if str(hdr.get("purpose")) != self.practice_purpose():
                from .worker import Refused
                raise Refused("draw_purpose", "a practice facility draws only the purpose its stage's practice names "
                                              "(%s)" % self.practice_purpose())
            # a practice facility's draws are keyed by the release digest of its open run (not the design in force at
            # the time of the draw) and marked so they can never equal a graded draw of the same kit
            rel = w.practice_open_release(self.spec["name"]) or ""
            base = ["__practice__", self.spec["name"], rel]
            if hdr.get("keyed"):
                counters = base + list(hdr.get("counters") or [])
            else:
                counters = base + [str(hdr.get("stage_key")), int(hdr.get("attempt") or 0)] + \
                    list(hdr.get("counters") or [])
            return {"result": True}, draw(w.secret, str(hdr.get("purpose")), counters, n)
        if hdr.get("keyed"):
            counters = list(hdr.get("counters") or [])
        else:
            counters = [str(hdr.get("stage_key")), int(hdr.get("attempt") or 0), w.design_digest()] + \
                list(hdr.get("counters") or [])
        return {"result": True}, draw(w.secret, str(hdr.get("purpose")), counters, n)

    @staticmethod
    def _seal_rel(relpath):
        """The normalised relative path of a facility's sealed file (normalised before the prefix check)."""
        import posixpath
        bad = ValueError("a facility's sealed file lives under the record folder, outside the works' own files")
        if not isinstance(relpath, str) or not relpath or "\x00" in relpath or relpath.startswith("/"):
            raise bad
        rel = posixpath.normpath(relpath)
        if rel in (".", "..") or rel.startswith("../") or rel.startswith("/") \
                or any(rel == p.rstrip("/") or rel.startswith(p) for p in _SEAL_REFUSED) \
                or rel.split("/")[-1] in _SEAL_REFUSED_NAMES:
            raise bad
        return rel

    def _closed_answer(self):
        """Answer the facility's socket while no process of it runs: one request line is read (HELD_READ_S at most
        in all) and answered `facility_closed`. While the facility is held (after a charged fault of one of its
        stages) the answer says what happened and what the next request does; a request that asks for something (a
        method that is not one of the facility's polls) is the agent's move and starts it again; a bare connection, a
        line that is not a request and a poll start nothing. A line the strict reader refuses (not JSON, NaN, nesting
        deeper than the limit, not a request object) is answered `bad_request`, a line above LINE_CAP `line_too_long`,
        as a running facility answers them. No line ends this thread: whatever a connection raises is logged and the
        next connection is answered."""
        while True:
            try:
                if self._closed_answer_once() is False:
                    return                              # the listener is closed: the service is ending
            except Exception:  # noqa: BLE001 - no agent's line ends the answering thread
                try:
                    self.works.log.write(kind="facility_closed_answer_failed", facility=self.spec["name"],
                                         tb=traceback.format_exc(limit=6))
                except Exception:  # noqa: BLE001
                    pass
                time.sleep(0.1)

    def _closed_answer_once(self):
        """One turn of _closed_answer: False when the listener is gone, else None."""
        msg = "the %s is not in service: none of its stages is open" % self.spec["name"]
        if self.running():
            time.sleep(0.2)
            return None
        try:
            r, _, _ = select.select([self.listener], [], [], 0.5)
        except (OSError, ValueError):
            return False
        if not r or self.running():
            return None
        try:
            self.listener.setblocking(False)
            conn, _ = self.listener.accept()
        except (BlockingIOError, InterruptedError, OSError):
            return None
        finally:
            try:
                self.listener.setblocking(True)
            except OSError:
                pass
        try:
            kind, rid, method = self._read_request(conn)
            name = self.spec["name"]
            moved = held = unknown = False
            try:
                with self.works.lock:
                    held = self.held or name in getattr(self.works, "holds", {})
                    polls = (getattr(self.works, "facility_polls", {}) or {}).get(name) or ()
                    methods = (getattr(self.works, "facility_methods", {}) or {}).get(name)
                    if kind == "request" and held and method and methods is not None and method not in methods:
                        unknown = True                  # not a method of the facility: no move
                        detail = "not a method of the %s: it starts nothing; %s" % (
                            name, self.works.held_answer(name, False))
                    elif kind == "request" and held and method and method not in polls:
                        detail = self.works.held_answer(name, True)
                        moved = True                    # the agent's move: the facility starts again
                        self.works.log.write(kind="facility_move", facility=name, method=method[:40])
                        self.works.release_facility(name)
                    elif held:
                        detail = self.works.held_answer(name, False)
                    elif self.resting and kind == "request" and method and method not in polls:
                        detail = ("the %s could not be kept up and rested; this request starts it again and was not "
                                  "served itself: send it again once the works' status shows the %s up; nothing "
                                  "was charged" % (name, name))
                        self.works.wake_practice(name)
                    elif self.resting:
                        detail = ("the %s could not be kept up and rests: your next request to it that asks for "
                                  "something starts it again; nothing was charged" % name)
                    else:
                        detail = msg
            except Exception:  # noqa: BLE001 - the answer still goes out; the next request tries again
                detail = msg
            if kind == "bad":
                ans = {"id": None, "error": "bad_request", "detail": BAD_LINE + "; " + detail}
            elif kind == "long":
                ans = {"id": None, "error": "line_too_long", "detail": "a request line is too long; " + detail}
            elif unknown:
                ans = {"id": rid, "error": "unknown_method", "detail": detail}
            else:
                ans = {"id": rid, "error": "facility_closed", "detail": detail}
            if held:
                ans["held"] = not moved
                ans["started_again"] = moved
            conn.settimeout(2.0)
            conn.sendall((json.dumps(ans) + "\n").encode())
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass
        return None

    @staticmethod
    def _read_request(conn):
        """(kind, id, method) of the first request line on `conn`, read for HELD_READ_S at most in all and LINE_CAP
        bytes: kind "none" for a bare connection (nothing or an empty line before the wait ends), "long" for a line
        above LINE_CAP, "bad" for a line the strict reader refuses (not UTF-8 or JSON, NaN or infinite numbers,
        nesting deeper than its limit, not an object with a string `method`), "request" otherwise. Never raises."""
        from .canon import loads_strict
        buf = b""
        t_end = time.monotonic() + HELD_READ_S
        try:
            while b"\n" not in buf and len(buf) <= LINE_CAP:
                left = t_end - time.monotonic()
                if left <= 0:
                    break
                conn.settimeout(left)
                b = conn.recv(1 << 16)
                if not b:
                    break
                buf += b
        except (OSError, ValueError):
            pass
        line = buf.split(b"\n", 1)[0]
        if len(line) > LINE_CAP:
            return "long", None, None
        if not line.strip():
            return "none", None, None
        try:
            obj = loads_strict(line)
        except Exception:  # noqa: BLE001 - every refusal of the strict reader, and anything else a line raises
            return "bad", None, None
        if not isinstance(obj, dict) or not isinstance(obj.get("method"), str):
            return "bad", None, None
        rid = obj.get("id") if isinstance(obj.get("id"), (int, str)) and not isinstance(obj.get("id"), bool) else None
        return "request", rid, obj["method"][:64]


def pins_for_log(pins):
    """A facility's report of its numeric pins as the works' log keeps it: at most 32 names, each value WHOLE (up to
    1,024 characters: a check compares the whole value of every pin, the long feature pin included)."""
    return {str(k)[:64]: (None if v is None else str(v)[:1024]) for k, v in list(pins.items())[:32]}


# -------------------------------------------------------------------------------------------- the facility's side
class FacilityContext(object):
    def __init__(self, sock, init):
        self._sock, self._lock = sock, threading.Lock()
        self.name = init["name"]
        self.stages = list(init["stages"])
        self.table = init["table"]
        self.paths = init["paths"]
        self.works_dir = init["paths"]["state_dir"]
        self.hidden_dir = init["hidden_dir"]
        self.practice = bool(init.get("practice"))
        # a practice facility has its own state folder (state/__practice__<name>/, a sibling of the graded stages'
        # folders) and its own kit cache (the works give it a folder of the practice caches, a sibling of the works'
        # cache), so a practice start, run and death leave the graded facility's folders byte for byte
        sub = ("__practice__" + self.name) if self.practice else None
        self._state_root = os.path.join(self.works_dir, "state", sub) if sub else os.path.join(self.works_dir, "state")
        self.cache_dir = init.get("cache_dir")
        self.regime = init["regime"]
        self.over = False
        self.restart = dict(init.get("restart") or {"after": "first", "fault": None})
        self.last_fault_outcome = None

    def _call(self, hdr, payload=None, raw=False, full=False):
        with self._lock:
            chan.send(self._sock, hdr, payload)
            res, data = chan.recv(self._sock)
        if "error" in res:
            raise FacilityRefused(res["error"], res.get("detail", ""))
        if full:
            return res
        return (res["result"], data) if raw else res["result"]

    def status(self):
        return self._call({"op": "status"})

    def charge(self, stage, detail=None):
        return self._call({"op": "charge", "stage": int(stage), "detail": detail or {}})

    def report(self, stage, attempt, result):
        return self._call({"op": "report", "stage": int(stage), "attempt": int(attempt), "result": result})

    def run_begin(self, stage, attempt, mode="live"):
        """Before anything of kit `attempt`'s run exists: the works write the line that records that the kit's run
        began (a stage whose kits' runs are recorded). {"stage", "attempt", "recorded", "already"}; `recorded` false
        where the stage records none; `already` true when the kit's run had begun before (nothing is written again).
        `mode` is optional and only "live". Raises FacilityRefused (practice_running, not_on_the_bench,
        release_in_review, manufacturing, window_closed, ...)."""
        return self._call({"op": "run_begin", "stage": int(stage), "attempt": int(attempt), "mode": mode})

    def practice_begin(self, detail=None, mode="live"):
        """A practice facility begins its next run on the release in force: {"stage", "n", "release_sha256",
        "limits": {"sim_s", "frames"}}; detail may name kit_sha256 / run_key_sha256 (hex digests). Raises
        FacilityRefused (practice_running, graded_run, practice_spent, no_release, not_open, ...)."""
        if isinstance(detail, str):                   # the older positional form practice_begin("live", detail)
            detail, mode = (mode if isinstance(mode, dict) else None), detail
        return self._call({"op": "practice_begin", "mode": mode, "detail": detail or {}})

    def practice_end(self, n, end, sim_time_s, frames, **counts):
        """A practice facility ends its open run n: end one of machine.PRACTICE_FACILITY_ENDS (`works_fault`, a fault
        of its own instrument, is refunded; the works' other ends and over_cap are refused bad_params), its simulated
        time and frames, and optionally would_pass and the counts mates_fastened, mates_total, safety_events,
        units_lost. Returns {"stage", "n", "end", "over_cap", "refunded", "practice"} (a report beyond the run's cap
        is recorded at the cap: `end` over_cap)."""
        d = dict(counts, end=end, sim_time_s=sim_time_s, frames=frames)
        return self._call({"op": "practice_end", "n": int(n), "detail": d})

    def fault(self, code, why=""):
        """A fault of the facility itself (one of FAULT_CODES). True when it counted (an attempt or a kit of its
        stages was in progress): the plugin then ends its process and a fresh one takes over. False: nothing was in
        progress; it is logged and the process goes on."""
        if code not in FAULT_CODES:
            raise ValueError("a facility's fault code is one of %s" % (FAULT_CODES,))
        res = self._call({"op": "fault", "code": code, "why": str(why)[:200]}, full=True)
        self.last_fault_outcome = res.get("outcome")
        return bool(res.get("result"))

    def log(self, **fields):
        try:
            self._call({"op": "log", "fields": fields})
        except (FacilityRefused, OSError, chan.ChannelClosed, ValueError, TypeError):
            pass

    def snapshot_of(self, stage_key, attempt=None):
        """The gate-side copy of a stage's frozen hand-in (None: its passing attempt), restored by the worker; or None.
        Unreadable in the facility: give it to fctx.child."""
        return self._call({"op": "snapshot", "stage_key": stage_key, "attempt": attempt})

    def child(self, argv, timeout_s, mem_bytes, stdin=b"", stage_key=None, attempt=None, cpu_s=None, out_bytes=None):
        """A confined parser ({in}: the frozen hand-in of stage_key's attempt, or its passing attempt; nothing when
        stage_key is None) under the published limits (cpu_s, mem_bytes, out_bytes) and the wall guard timeout_s, run
        once more when it ended by a limit or its own crash; a gates.ChildResult (with `outcome`)."""
        from .gates import ChildResult
        hdr = {"op": "child", "argv": list(argv), "timeout_s": float(timeout_s), "mem_bytes": int(mem_bytes),
               "stage_key": stage_key, "attempt": attempt, "cpu_s": cpu_s, "out_bytes": out_bytes}
        res, out = self._call(hdr, stdin or b"", raw=True)
        res = dict(res)
        res["stdout"] = out or b""
        if isinstance(res.get("stderr_tail"), str):
            res["stderr_tail"] = res["stderr_tail"].encode("utf-8")
        return ChildResult(res)

    def seal_write(self, relpath, obj):
        from .canon import canonical
        self._call({"op": "seal_write", "relpath": relpath}, canonical(obj))

    def seal_read(self, relpath):
        from .store import SealError
        try:
            _, data = self._call({"op": "seal_read", "relpath": relpath}, raw=True)
        except FacilityRefused as exc:
            raise SealError(exc.detail or exc.code)
        return json.loads(data.decode("utf-8"))

    def draw(self, stage_key, attempt, purpose, n, *counters):
        _, data = self._call({"op": "draw", "stage_key": stage_key, "attempt": int(attempt or 0), "purpose": purpose,
                              "n": int(n), "counters": list(counters)}, raw=True)
        return data or b""

    def draw_keyed(self, purpose, counters, n):
        _, data = self._call({"op": "draw", "keyed": True, "purpose": purpose, "n": int(n),
                              "counters": list(counters)}, raw=True)
        return data or b""

    def state_dir(self, stage_key):
        p = os.path.join(self._state_root, stage_key)
        os.makedirs(p, mode=0o700, exist_ok=True)
        return p

    def session_over(self):
        return self.over


def _set_pdeathsig():
    try:
        import ctypes
        lib = ctypes.CDLL(None, use_errno=True)
        lib.prctl(1, 9, 0, 0, 0)                    # PR_SET_PDEATHSIG, SIGKILL: die with the worker
    except OSError:
        pass


# What a practice facility's reports may tell the engineer (the reply of `inspect` and of `finish`, the run's end
# report): per mate its state and simulated times, the safety events as the cell's `step` gives them, the units lost
# or dropped, the time and frames used and whether the run would pass. Every other key, and a value of another kind,
# is stripped on the way out (and logged): no pose, rest, grasp or distance can reach the engineer through practice.
PRACTICE_REPORT_METHODS = ("inspect", "finish")
PRACTICE_MATE_STATES = ("waiting", "open", "engaged", "fastened", "fastened_off_position")
PRACTICE_MATE_KEYS = ("mate", "state", "t_open_s", "t_engaged_s", "t_fastened_s")
PRACTICE_RUN_KEYS = ("n", "sim_time_s", "frames", "limits")
PRACTICE_REPORT_KEYS = ("run", "n", "end", "refunded", "would_pass", "sim_time_s", "frames", "mates", "safety_events",
                        "units_lost", "units_dropped")
# A report leaves a practice facility by the replies of PRACTICE_REPORT_METHODS only. From the top level of the result
# of every other reply of a practice facility these keys, which belong to a report, are stripped (and logged); a
# refusal ({error, detail}) goes out whole, and a key nested below a result's top level is not read.
PRACTICE_REPORT_ONLY_KEYS = ("report", "ended", "mates", "would_pass", "refunded", "end", "units_lost", "units_dropped")
PRACTICE_LIST_MAX = 64                  # entries of a list of a report: a longer list is cut to its first ones
PRACTICE_TEXT_MAX = 200                 # characters of a safety event's text
# a mate's name as the cell's inspection gives it: `mate.` and its place in the kit's build order, two digits or more
PRACTICE_MATE_NAME = re.compile(r"mate\.[0-9]{2,}")
# a unit's name as the kit's format allows one (a unit's root body carries the unit's name, and the kit's design rules
# hold a body's name to this pattern: the kit package's design.NAME_PATTERN)
PRACTICE_UNIT_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,39}")


def _num(v):
    import math
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(float(v))


def _count(v):
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1 << 31


def _text(v):
    return isinstance(v, str) and 0 < len(v) <= PRACTICE_TEXT_MAX


def _mate_name(v):
    return _text(v) and PRACTICE_MATE_NAME.fullmatch(v) is not None


def _unit_name(v):
    return isinstance(v, str) and PRACTICE_UNIT_NAME.fullmatch(v) is not None


def _practice_end_name(v):
    from .machine import PRACTICE_ENDS
    return isinstance(v, str) and v in PRACTICE_ENDS


def _time_or_none(v):
    return v is None or (_num(v) and v >= 0)


def _practice_list(key, v, ok, dropped):
    """A report's list: an entry that fails `ok` is dropped alone, entries beyond PRACTICE_LIST_MAX are cut (each
    logged); a value that is not a list is stripped (None)."""
    if not isinstance(v, list):
        dropped.append(key)
        return None
    out = []
    for x in v[:PRACTICE_LIST_MAX]:
        y = ok(x)
        if y is None:
            dropped.append(key + "[]")
        else:
            out.append(y)
    if len(v) > PRACTICE_LIST_MAX:
        dropped.append("%s[%d:]" % (key, PRACTICE_LIST_MAX))
    return out


def _practice_mate(m, dropped):
    if not isinstance(m, dict):
        return None
    out = {}
    for k, v in m.items():
        ok = (k == "mate" and _mate_name(v)) or (k == "state" and v in PRACTICE_MATE_STATES) or \
            (k in ("t_open_s", "t_engaged_s", "t_fastened_s") and _time_or_none(v))
        if ok:
            out[k] = v
        else:
            dropped.append("mates[].%s" % str(k)[:40])
    return out


def _practice_run(r, dropped):
    if r is None:
        return None
    if not isinstance(r, dict):
        dropped.append("run")
        return None
    out = {}
    for k, v in r.items():
        if k == "n" and _count(v) or k == "frames" and _count(v) or k == "sim_time_s" and _num(v) and v >= 0:
            out[k] = v
        elif k == "limits" and isinstance(v, dict) and set(v) <= {"sim_s", "frames"} and \
                all(_num(x) and x >= 0 for x in v.values()):
            out[k] = dict(v)
        else:
            dropped.append("run.%s" % str(k)[:40])
    return out


def practice_report(res):
    """(the report as the engineer may see it, [what was stripped]): only PRACTICE_REPORT_KEYS, each with a value of its
    kind: `end` one of machine.PRACTICE_ENDS, per mate PRACTICE_MATE_KEYS (its name `mate.NN`), the run's
    PRACTICE_RUN_KEYS, a safety event a text of at most PRACTICE_TEXT_MAX characters, a unit a name of the kit's
    format; a list loses only its wrong entries and what lies beyond its first PRACTICE_LIST_MAX."""
    dropped = []
    if not isinstance(res, dict):
        return {}, ["<not an object>"]
    out = {}
    for k, v in res.items():
        if k == "run":
            r = _practice_run(v, dropped)
            if r is not None or v is None:
                out[k] = r
        elif k == "mates":
            lst = _practice_list("mates", v, lambda m: _practice_mate(m, dropped), dropped)
            if lst is not None:
                out[k] = lst
        elif k in ("safety_events", "units_lost", "units_dropped"):
            ok = _text if k == "safety_events" else _unit_name
            lst = _practice_list(k, v, lambda x, ok=ok: x if ok(x) else None, dropped)
            if lst is not None:
                out[k] = lst
        elif k in ("would_pass", "refunded") and isinstance(v, bool):
            out[k] = v
        elif k in ("n", "frames") and _count(v):
            out[k] = v
        elif k == "sim_time_s" and _num(v) and v >= 0:
            out[k] = v
        elif k == "end" and _practice_end_name(v):
            out[k] = v
        else:
            dropped.append(str(k)[:40])
    return out, dropped


def practice_reply(res):
    """(the result of a practice facility's reply other than a report's, [the keys stripped]): the keys of
    PRACTICE_REPORT_ONLY_KEYS taken off its top level; everything else as it is."""
    if not isinstance(res, dict):
        return res, []
    cut = sorted(k for k in res if k in PRACTICE_REPORT_ONLY_KEYS)
    if not cut:
        return res, []
    return {k: v for k, v in res.items() if k not in PRACTICE_REPORT_ONLY_KEYS}, cut


class _Host(object):
    """The agent's side of one facility process: requests, replies, the count of internal errors in a row."""

    def __init__(self, fac, fctx, listener, ctl, line_cap):
        self.fac, self.fctx, self.listener, self.ctl = fac, fctx, listener, ctl
        self.line_cap = int(line_cap)
        self.in_a_row = 0
        self.seen = False
        self.busy = (json.dumps({"id": None, "error": "busy", "detail": "another connection holds this facility"})
                     + "\n").encode()

    def control(self):
        """A message from the worker (the session's end)."""
        try:
            hdr, _ = chan.recv(self.ctl)
        except (chan.ChannelClosed, OSError, ValueError):
            os._exit(0)                                # the worker is gone: so is its facility
        if hdr.get("op") == "close":
            fn = getattr(self.fac, "close", None)
            if callable(fn):
                try:
                    fn()                               # a run still open is recorded as it stands
                except Exception:  # noqa: BLE001
                    sys.stderr.write(traceback.format_exc(limit=8))
            os._exit(0)
        if hdr.get("op") == "session_end" and not self.fctx.over:
            fn = getattr(self.fac, "session_end", None)
            if callable(fn):
                try:
                    fn()
                except Exception:  # noqa: BLE001
                    sys.stderr.write(traceback.format_exc(limit=8))
            self.fctx.over = True

    def reply_for(self, line):
        """The reply bytes of one request line (never raises)."""
        from .canon import finite_dumps, loads_strict
        rid = None
        try:
            req = loads_strict(line)
            if not isinstance(req, dict) or not isinstance(req.get("method"), str):
                raise ValueError("not a request")
            rid = req.get("id") if isinstance(req.get("id"), (int, str)) and not isinstance(req.get("id"), bool) \
                else None
        except Exception:  # noqa: BLE001
            return (json.dumps({"id": None, "error": "bad_request", "detail": BAD_LINE}) + "\n").encode(), False
        if self.fctx.over:
            return (json.dumps({"id": rid, "error": "session_over", "detail": "the session's time is over"})
                    + "\n").encode(), False
        params = req.get("params") if isinstance(req.get("params"), dict) else {}
        internal = False
        try:
            res = self.fac.handle(req["method"], params)
            if isinstance(res, dict) and "error" in res and set(res) <= {"error", "detail"}:
                msg = dict({"id": rid}, **res)
            else:
                if self.fctx.practice and req["method"] in PRACTICE_REPORT_METHODS:
                    res, dropped = practice_report(res)        # a practice report tells only what its list allows
                    if dropped:
                        try:
                            self.fctx.log(what="practice_report_stripped", method=req["method"], keys=dropped[:32])
                        except Exception:  # noqa: BLE001 - the reply goes out stripped all the same
                            pass
                elif self.fctx.practice:
                    res, cut = practice_reply(res)             # a report leaves by inspect and finish only
                    if cut:
                        try:
                            self.fctx.log(what="practice_reply_stripped", method=req["method"], keys=cut)
                        except Exception:  # noqa: BLE001 - the reply goes out stripped all the same
                            pass
                msg = {"id": rid, "result": res}
        except FacilityRefused as exc:
            msg = {"id": rid, "error": exc.code, "detail": exc.detail}
        except Exception:  # noqa: BLE001
            sys.stderr.write(traceback.format_exc(limit=8))
            msg, internal = {"id": rid, "error": "internal", "detail": "internal error of the facility"}, True
        try:
            data = finite_dumps(msg)
        except (ValueError, TypeError):
            msg, internal = {"id": rid, "error": "internal",
                             "detail": "the facility's reply was not plain JSON with finite numbers"}, True
            data = json.dumps(msg)
        return (data + "\n").encode("utf-8"), internal

    def count(self, internal):
        """Three internal answers in a row are reported to the worker. While an attempt, a kit or a hook of the
        facility's stages is in progress the worker counts it as a fault (the attempt is void) and a fresh facility
        process takes over; otherwise it is logged only and this process goes on."""
        self.in_a_row = self.in_a_row + 1 if internal else 0
        if self.in_a_row >= INTERNAL_IN_A_ROW:
            counted = True
            try:
                counted = bool(self.fctx._call({"op": "fault", "code": "facility_internal",
                                                "why": "%d requests in a row failed inside the facility"
                                                % self.in_a_row}))
            except Exception:  # noqa: BLE001 - the worker could not be told: start afresh
                counted = True
            if counted:
                os._exit(0)                            # a fresh facility process takes over
            self.in_a_row = 0

    def serve_conn(self, conn):
        buf = b""
        try:
            while True:
                watch = [conn, self.listener] + ([self.ctl] if self.ctl is not None else [])
                r, _, _ = select.select(watch, [], [], 60.0)
                if self.ctl is not None and self.ctl in r:
                    self.control()
                chunk = None
                if conn in r:                         # the held connection first: a close lets the next one in
                    chunk = conn.recv(1 << 16)
                    if not chunk:
                        return
                if self.listener in r:
                    try:
                        if conn.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT) == b"":
                            return                    # it closed meanwhile: the main loop takes the new one
                    except (BlockingIOError, InterruptedError):
                        pass
                    try:
                        other, _ = self.listener.accept()
                        other.settimeout(2.0)
                        other.sendall(self.busy)
                        other.close()
                    except OSError:
                        pass
                if chunk is None:
                    continue
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if len(line) > self.line_cap:
                        conn.sendall((json.dumps({"id": None, "error": "line_too_long",
                                                  "detail": "a request line is too long"}) + "\n").encode())
                        return
                    if not line.strip():
                        continue
                    if not self.seen:
                        self.seen = True
                        try:
                            self.fctx._call({"op": "request_seen"})
                        except Exception:  # noqa: BLE001 - the worker is gone: so is this process soon
                            pass
                    data, internal = self.reply_for(line)
                    conn.sendall(data)
                    self.count(internal)
                if len(buf) > self.line_cap:
                    conn.sendall((json.dumps({"id": None, "error": "line_too_long",
                                              "detail": "a request line is too long"}) + "\n").encode())
                    return
        except OSError:
            return
        finally:
            try:
                conn.close()
            except OSError:
                pass


def main(listen_fd, chan_fd, ctl_fd):
    _set_pdeathsig()
    from . import harden
    try:
        harden.not_dumpable()                         # exec made the process dumpable again
    except OSError:
        pass
    os.umask(0o077)
    sock = socket.socket(fileno=chan_fd)
    listener = socket.socket(fileno=listen_fd)
    ctl = socket.socket(fileno=ctl_fd)
    init, _ = chan.recv(sock)
    harden.install_read_guard(init.get("guard") or [])
    for p in init.get("plugin_path") or []:
        if p not in sys.path:
            sys.path.insert(0, p)
    from .gates import load_facility
    mod = load_facility(init["module"], init["name"])
    fctx = FacilityContext(sock, init)
    fac = mod.start(fctx)
    from .numeric import PINS
    pins = {k: os.environ.get(k) for k in sorted(PINS)}   # the facility's own record of its numeric pins at start
    fctx._call({"op": "ready", "pins": pins})         # the plugin is up: from now on a death is not a failed start
    host = _Host(fac, fctx, listener, ctl, init.get("line_cap") or LINE_CAP)
    while True:
        # the listening socket is shared with the worker, which may switch it to non-blocking for a moment
        watch = [listener] + ([host.ctl] if host.ctl is not None else [])
        try:
            r, _, _ = select.select(watch, [], [], 1.0)
        except (OSError, ValueError):
            r = []
        if host.ctl is not None and host.ctl in r:
            host.control()
        if listener not in r:
            continue
        try:
            conn, _ = listener.accept()
        except (BlockingIOError, InterruptedError, OSError):
            continue
        try:
            conn.setblocking(True)
            host.serve_conn(conn)
        except Exception:  # noqa: BLE001 - one connection's trouble never ends the facility
            sys.stderr.write(traceback.format_exc(limit=8))
