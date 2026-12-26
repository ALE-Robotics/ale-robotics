"""The site facility of the deployment stage (``site.sock``): the station with the as-built robot installed, for the
commissioning shifts and, when the deployment is declared live, for the graded shifts.

Commissioning. ``reset(site)`` starts a development shift (the development set's ``sites.json``: line shifts of their
own seeds, shared with nothing a graded set uses); then the cell's public calls (describe, get_state, step,
get_camera, finish) on it. A session has ``shiftsets.COMMISSIONING_SHIFTS`` commissioning shifts (a development set that states another count
is refused); one shift is open at a time (a new
reset ends the open one); the count survives a restart of the facility (``commission.json`` in its state). The world
advances only inside ``step``. Until the deployment is declared live, a commissioning shift runs under the graded
program's budgets (program time = the wall clock since the reset minus the cell's own time, at most factor x duration
+ allowance; one silence of at most silence_s between a reply and the next request; checked at every request: a shift
past a budget is ended with that reason); with the deployment declared live, without them (as the live shifts). It
answers no truth, no score and no debrief; a shift's end is answered {"error": "shift_over", "detail": <reason>}.

Live deployment. ``graded_start()`` (the deployment declared live) starts the next graded shift
(``deploy.LiveDeployment``): each graded shift once, in their order, no program-time and no silence budget, ended at
its list's end, at ``finish``, when the live window closes or when the facility stops. The first graded start charges
the stage's attempt and closes commissioning for good. When the last graded shift has closed (or the window closed),
the facility reports the stage's gate: q = facing_score over the graded shifts a fault of the works did not void
(with the token: clamp((rated facing score / value) / full_at, 0, 1), the rated set's anchor), passed at q >= pass_at
(0.5). A facility started over a graded shift that was started and not sealed closes it by the one rule for such a
shift (``deploy.unsealed_shift_end``: a restart, so void).

The privileged mode (the reference solution's): ``reset(site, oracle_token)`` and ``graded_start(oracle_token)`` with
the token whose sha256 the hidden data holds open the cell's privileged calls (``get_state_privileged``,
``reference_run``: the hidden reference program, ``no_reference`` without one); the first privileged graded start
also selects the rated set for the live deployment. A token that does not match is answered exactly as an unknown
argument (``bad_params`` with the call's own text; nothing charged, nothing started), and a privileged call on a cell
the token did not open exactly as an unknown method (``forbidden``). A matching token at the first graded start
while the hidden folder holds no rated set or no anchor is an error of the task: nothing is charged or started, a
sealed marker (``privileged_incomplete.json`` among the live records) tells the verifier, which then raises.

    fac = SiteFacility(config, robot_dir, graded_sets, state_dir, sites_dir, mode=lambda: "live", charge=..., report=...)
    fac.handle("reset", {"site": 4}); fac.handle("step", {"n": 50}); ...

``site_status()`` gives the commissioning shifts used and left, the open shift and the live deployment's progress.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import traceback

from .shiftsets import public_sites
from .deploy import (LIVE_REQUEST_MAX_BYTES, LiveDeployment, PUBLIC_METHODS, anchored, atomic_write_json, facing_score,
                     program_regime)

__all__ = ["SiteFacility", "load_sites", "SITE_METHODS", "PASS_AT", "live_items", "TOKEN_PARAM", "INCOMPLETE_MARKER"]

SITE_METHODS = ("site_status", "reset", "graded_start")
PRIVILEGED_CALLS = ("get_state_privileged", "reference_run")
TOKEN_PARAM = "oracle_token"
INCOMPLETE_MARKER = "privileged_incomplete.json"
PASS_AT = 0.5


def load_sites(folder):
    """(sites.json, {site: package}) of the development shifts."""
    with open(os.path.join(folder, "sites.json")) as fh:
        sd = json.load(fh)
    out = {}
    for s in sd["sites"]:
        with open(os.path.join(folder, s["package"])) as fh:
            out[int(s["site"])] = json.load(fh)
    return sd, out


def live_items(served, total, q, pass_at=PASS_AT):
    return [{"id": "graded_shifts_served", "ok": served == total, "public": "%d of %d graded shifts served"
             % (served, total)},
            {"id": "deployment_passed", "ok": q >= pass_at, "public": "the deployment met the station's pass line"}]


class SiteFacility(object):
    """The site. ``graded``: {"line": [(name, package)], "rated": [...]} (or a list: the line set); ``mode()`` gives
    the declared deployment mode (None, "program" or "live"); ``window_open()`` says whether the live window is open;
    ``charge()`` charges the stage's attempt (returns the attempt number); ``report(attempt, result)`` reports the
    stage's gate (a gate result dict); ``records``: the live records' store (``deploy.PlainRecords`` or the works'
    sealed one); ``token_sha256``: the privileged mode's token digest (None: no privileged mode);
    ``reference_dir``: the reference program's folder; ``anchor``: {"value", "full_at"} of the rated set (a run the
    token opened is reported as clamp((facing score / value) / full_at, 0, 1); without an anchor such a run is left
    to the verifier, which treats the missing anchor as an error of the task)."""

    def __init__(self, cfg, robot_dir, graded, state_dir, sites_dir, mode=None, window_open=None, charge=None,
                 report=None, render=True, look=None, visuals=None, log=None, records=None, records_prefix="",
                 token_sha256=None, reference_dir=None, pass_at=PASS_AT, in_progress=None, anchor=None,
                 charged_count=None, restart_fault=None, clock=None):
        from .config import load_config
        self.cfg = load_config(cfg)
        self.robot_dir = robot_dir
        self.graded = dict(graded) if isinstance(graded, dict) else {"line": list(graded)}
        self.state_dir = state_dir
        os.makedirs(state_dir, exist_ok=True)
        self.mode = mode or (lambda: None)
        self.window_open = window_open or (lambda: True)
        self.charge = charge or (lambda: 1)
        self.report = report or (lambda attempt, result: None)
        self.render, self.look, self.visuals = render, look, visuals
        self.log = log or (lambda s: None)
        self.records, self.records_prefix = records, records_prefix
        self.token_sha256 = token_sha256
        self.reference_dir = reference_dir
        self.pass_at = float(pass_at)
        self.in_progress = in_progress            # the works' attempt in progress of the stage (None: unknown)
        self.anchor = anchor
        self.charged_count = charged_count        # the works' count of the stage's charged faults (None: unknown)
        self.restart_fault = restart_fault        # the works' restart context: the last fault they counted, or None
        self.clock = clock                        # the session clock (t_session_s), or None
        self.sites, self.packages = load_sites(sites_dir)
        from .shiftsets import check_commissioning_count
        self.budget_shifts = check_commissioning_count(self.sites)
        self._state_path = os.path.join(state_dir, "commission.json")
        self.state = {"used": 0, "practice_closed": False, "attempt": None, "reported": False, "runs": [],
                      "set": "line", "privileged": False}
        if os.path.isfile(self._state_path):
            with open(self._state_path) as fh:
                self.state.update(json.load(fh))
        self.server = None
        self.site = None
        self.live = None
        self._privileged_cell = False
        if self.state["practice_closed"]:
            self._live()
            self._maybe_report()

    # ---------------------------------------------------------------- state
    def _save(self):
        atomic_write_json(self._state_path, self.state)

    def _token_ok(self, token):
        """Whether ``token`` is the privileged mode's (its sha256 against the hidden digest; the digest is computed
        for every string so that a match and a mismatch take the same time)."""
        if not isinstance(token, str) or len(token) > 4096:
            return False
        got = hashlib.sha256(token.encode("utf-8", "replace")).hexdigest()
        return bool(self.token_sha256) and hmac.compare_digest(got, str(self.token_sha256))

    def _extra(self, params, allowed):
        """The parameter names a call does not take: the token's name is taken only with the matching token, so a
        token that does not match is answered exactly as an unknown argument."""
        extra = set(params) - set(allowed)
        if TOKEN_PARAM in extra and self._token_ok(params.get(TOKEN_PARAM)):
            extra.discard(TOKEN_PARAM)
        return extra

    def _live(self):
        if self.live is None:
            from .deploy import PlainRecords
            st = self.state
            self.live = LiveDeployment(self.cfg, self.robot_dir, self.graded[st["set"]],
                                       os.path.join(self.state_dir, "live"), window_open=self.window_open,
                                       render=self.render, look=self.look, visuals=self.visuals, log=self.log,
                                       records=self.records or PlainRecords(os.path.join(self.state_dir, "live")),
                                       prefix=self.records_prefix, privileged=bool(st["privileged"]),
                                       reference_dir=self.reference_dir, set_name=st["set"],
                                       charged_count=self.charged_count, restart_fault=self.restart_fault,
                                       clock=self.clock)
        return self.live

    def status(self):
        out = {"commissioning": {"shifts": self.budget_shifts, "used": int(self.state["used"]),
                                 "left": max(0, self.budget_shifts - int(self.state["used"])),
                                 "closed": bool(self.state["practice_closed"]),
                                 "open_site": self.site,
                                 "sites": public_sites(self.sites["sites"])},
               "mode": self.mode(), "live": None,
               "limits": {"request_bytes": LIVE_REQUEST_MAX_BYTES,
                          "commissioning_shifts": self.budget_shifts},
               "program": program_regime(self.cfg)}
        if self.live is not None:
            out["live"] = self.live.status()
        return out

    # ---------------------------------------------------------------- commissioning
    def _close_commissioning(self, reason):
        srv = self.server
        if srv is None:
            return
        try:
            if not srv.done:
                srv._end(reason)
            s = srv.finalize()
            self.state["runs"].append({"site": self.site, "end": reason, "t_end": s.get("t_end"),
                                       "frames": (s.get("frames") or {}).get("used"),
                                       "stops": (s.get("safety") or {}).get("protective_stop_count")})
            self._save()
        except Exception:  # noqa: BLE001 - a record of a commissioning shift is never a scoring input
            self.log("[site] commissioning shift record failed\n%s" % traceback.format_exc())
        finally:
            srv.close()
            self.server = None
            self.site = None

    def _reset(self, params):
        if self.state["practice_closed"]:
            return {"error": "practice_closed", "detail": "commissioning closed at the live deployment's start"}
        if self._extra(params, ("site",)):
            return {"error": "bad_params", "detail": "reset takes site (a whole number)"}
        try:
            site = int(params.get("site"))
        except (TypeError, ValueError):
            return {"error": "bad_params", "detail": "site is a whole number"}
        if site not in self.packages:
            return {"error": "bad_params", "detail": "site must be one of %s" % sorted(self.packages)}
        if int(self.state["used"]) >= self.budget_shifts:
            return {"error": "no_shifts_left", "detail": "the session's %d commissioning shifts are used"
                    % self.budget_shifts}
        self._close_commissioning("abandoned")
        privileged = TOKEN_PARAM in params                 # present only when it matched (_extra)
        from .server import ParcelCellServer
        srv = ParcelCellServer(config=self.cfg, robot=self.robot_dir, mode="hidden", render=self.render,
                               look=self.look, visuals=self.visuals, log=self.log, privileged=privileged,
                               reference_dir=self.reference_dir if privileged else None)
        d = srv.reset(self.packages[site])
        self.state["used"] = int(self.state["used"]) + 1
        self._save()
        self.server, self.site = srv, site
        self._privileged_cell = privileged
        self._budgeted = self.mode() != "live" and not privileged
        now = time.time()
        srv.wall_start = now
        self._t_reset, self._t_reply = now, now
        self._first = True
        return {"ok": True, "site": site, "shifts_left": self.budget_shifts - int(self.state["used"]), "describe": d}

    def _over_budget(self):
        """The commissioning shift's budgets (program time, silence, start window), checked at a request."""
        if not self._budgeted:
            return None
        srv = self.server
        b = srv.cfg["budgets"]
        now = time.time()
        gap = now - self._t_reply
        if self._first and gap > float(b.get("start_s", 120.0)):
            return "stalled"
        if not self._first and gap > float(b.get("silence_s", 20.0)):
            return "stalled"
        if srv.program_time() > float(srv.program_budget_s):
            return "program_time"
        return None

    def _commissioning_call(self, method, params):
        srv = self.server
        why = self._over_budget()
        if why is not None:
            self._close_commissioning(why)
            return {"error": "shift_over", "detail": why}
        self._first = False
        res = srv.handle(method, params)
        self._t_reply = time.time()
        if srv.done:
            reason = srv.done_reason or "shift_end"
            self._close_commissioning(reason)
            if method != "finish" and isinstance(res, dict):
                res = dict(res)
                res["shift_over"] = True
                res["over_reason"] = reason
        return res

    # ---------------------------------------------------------------- live
    def _graded_start(self, params):
        if self.mode() != "live":
            return {"error": "not_live", "detail": "the deployment is not declared live"}
        if self._extra(params, ()):
            return {"error": "bad_params", "detail": "graded_start takes no parameters"}
        if self.state["practice_closed"] and not self.state["reported"] and self.in_progress is not None:
            cur = self.in_progress()
            if cur != self.state["attempt"]:
                # the attempt the live run was charged on was made void by a fault of the works: the run goes on
                # (no started shift is served again) on a new attempt; when the works charge none (a fault charged
                # after the free retries keeps the deployment's one attempt), it goes on on its own attempt
                try:
                    self.state["attempt"] = self.charge()
                except Exception as e:  # noqa: BLE001 - the works refused a new charge
                    self.log("[site] no new attempt charged (%s): the run goes on on attempt %s"
                             % (e, self.state["attempt"]))
                self._save()
        if not self.state["practice_closed"]:
            if not self.window_open():
                return {"error": "window_closed", "detail": "the live window is closed"}
            privileged = TOKEN_PARAM in params             # present only when it matched (_extra)
            if privileged and (not self.graded.get("rated") or self.anchor is None):
                # a token without its rated set or its anchor: an error of the task, never a run on the line set
                # with the privileged calls open (nothing charged, nothing started; the verifier reads the marker)
                why = "no rated set" if not self.graded.get("rated") else "no anchor"
                from .deploy import PlainRecords
                recs = self.records or PlainRecords(os.path.join(self.state_dir, "live"))
                recs.write(self.records_prefix + INCOMPLETE_MARKER, {"why": why, "t": time.time()})
                self.log("[site] the token's grading is incomplete (%s): an error of the task" % why)
                return {"error": "task_error", "detail": "the privileged grading is incomplete (%s)" % why}
            attempt = self.charge()
            self._close_commissioning("practice_closed")
            self.state.update({"practice_closed": True, "attempt": attempt, "privileged": privileged,
                               "set": "rated" if privileged else "line"})
            self._save()
        lv = self._live()
        res = lv.start_next(attempt=self.state["attempt"])
        self._maybe_report()
        return res

    def _run_over(self):
        lv = self.live
        return lv is not None and (lv.finished or (lv.current is None and (lv.closed_window or not self.window_open())))

    def _maybe_report(self):
        """Report the gate as soon as every graded shift is sealed (or the window closed with none open): on any
        request, at the session's end and when the facility stops. When the works made the run's attempt void (a fault
        of the works), the run is charged again first (a refused charge, in the session's last minutes or after its
        end, leaves the sealed records to the verifier)."""
        lv = self.live
        if lv is None or self.state["reported"] or self.state["attempt"] is None:
            return
        if not self._run_over():
            return
        if self.in_progress is not None and self.in_progress() != self.state["attempt"]:
            try:
                self.state["attempt"] = self.charge()
            except Exception as e:  # noqa: BLE001 - the works refused the charge (the last minutes on): no gate line
                self.log("[site] the live run's attempt could not be charged again (%s)" % e)
                return
            self._save()
        if self._run_over():
            raw = lv.facing_score()
            rated = self.state["set"] == "rated"
            if rated and self.anchor is None:
                self.log("[site] the rated set's anchor is missing: the gate is left to the verifier")
                return
            q = anchored(raw, self.anchor) if rated else raw
            recs = lv.records()
            result = {"passed": bool(q >= self.pass_at), "q": float(q),
                      "items": live_items(len(recs), len(lv.shifts), q, self.pass_at), "deliver": {},
                      "private": {"mode": "live", "facing_score": q, "facing_score_raw": raw,
                                  "set": self.state["set"],
                                  "works_fault_shifts": lv.works_fault_shifts(),
                                  "privileged": bool(self.state["privileged"]),
                                  "shifts": [{"i": r["i"], "name": r["name"], "end_reason": r["end_reason"],
                                              "works_fault": bool(r.get("works_fault")),
                                              "shift_score": r["summary"]["shift_score"],
                                              "commands_sha256": r["commands_sha256"]} for r in recs]}}
            try:
                self.report(self.state["attempt"], result)
            except Exception:  # noqa: BLE001 - the works refused it (a void attempt): reported after a re-charge
                self.log("[site] the gate could not be reported\n%s" % traceback.format_exc())
                return
            self.state["reported"] = True
            self._save()

    # ---------------------------------------------------------------- dispatch
    def handle(self, method, params):
        params = params if isinstance(params, dict) else {}
        if self.live is not None and self.live.current is None and not self.state["reported"]:
            self._maybe_report()
        if method == "site_status":
            return self.status()
        if method == "reset":
            return self._reset(params)
        if method == "graded_start":
            return self._graded_start(params)
        if method not in PUBLIC_METHODS and not (method in PRIVILEGED_CALLS and self._privileged_now()):
            return {"error": "forbidden"}                  # a privileged call the token did not open: as unknown
        if self.live is not None and self.live.current is not None:
            res = self.live.handle(method, params)
            self._maybe_report()
            return res
        if self.server is not None:
            return self._commissioning_call(method, params)
        if self.live is not None:
            self._maybe_report()
        return {"error": "no_shift", "detail": "no shift is open (reset or graded_start)"}

    def _privileged_now(self):
        """Whether the shift open now was opened by the token."""
        if self.live is not None and self.live.current is not None:
            return bool(self.live.privileged)
        return self.server is not None and bool(self._privileged_cell)

    def session_end(self):
        """The session's time is over (the works tell the facility once): an open shift is ended as it stands, the
        live run is over and its gate is reported."""
        self._close_commissioning("session_end")
        if self.live is not None:
            self.live.closed_window = True
            self.live.close("window_closed")
            self._maybe_report()

    def close(self):
        """The facility stops (the session's end, the service's stop): an open shift is recorded as it stands; the
        gate is reported when the live run is over or its window has closed."""
        self._close_commissioning("facility_closed")
        if self.live is not None:
            if self.window_open():                 # the works stop the facility inside the window: not the agent's
                self.live.close("facility_closed", works_fault=True)
            else:
                self.live.close("window_closed")
            self._maybe_report()


__all__ += ["facing_score"]
