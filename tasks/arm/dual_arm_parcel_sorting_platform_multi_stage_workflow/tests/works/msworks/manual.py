"""The works' manual for the agent (`given/works/manual.md`), printed from the stage table and the works' constants.

    python -m msworks.manual <out dir> [--config <works.json>] [--strict]     writes <out dir>/manual.md

Every number in the manual comes from a constant of the code or of the task's configuration (`bindings()`: name ->
(printed value, where it is read)); the template holds no digit of its own (the package's test checks both). With
`--config` the task's own configuration is read (and its gate modules, for each stage's gate limit); without it the
stage table and the session of the task's configuration writer (make_config) and the service's defaults.

A facility's row prints the polls the facility declares printable, read from its module: a facility module that does
not import here is printed with the works' own polls alone, and the command says so on stderr (one problem line per
module, with the reason); with `--strict` such a problem is an error: exit code 2 and no manual written.
"""

import json
import os
import re
import string
import sys

__all__ = ["bindings", "manual_text", "TEMPLATE", "template_digits", "write", "main", "MEANINGS",
           "import_problems"]


def _f(v):
    """A number as printed: integers plainly, others with at most three decimals."""
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, int) or (isinstance(v, float) and v.is_integer() and abs(v) < 1e15):
        return "%d" % int(v)
    return ("%.3f" % v).rstrip("0").rstrip(".")


def _mib(n):
    return _f(int(n) / float(1 << 20))


def _base_config():
    """The configuration the task's writer produces (without its plugin folders): stage table, session, paths."""
    from .config import DEFAULTS
    from .machine import load_table
    from . import make_config as MC
    cfg = json.loads(json.dumps(DEFAULTS))
    cfg.update(dict(MC.SESSION))
    cfg["stages"] = [dict(s) for s in MC.STAGES]
    cfg["table"] = load_table(cfg["stages"])
    cfg["paths"] = dict(MC.PATHS, run_dir=MC.PATHS["run_dir"])
    cfg["facilities"] = [dict(f) for f in MC.FACILITIES]
    cfg["_source"] = "make_config"
    return cfg


def _gate_limits(cfg):
    """{stage n: the gate's wall limit (s)} of the stages whose submit runs a gate, from the gate modules (None when
    the modules are not importable here)."""
    from .gates import gate_timeout
    import importlib
    out = {}
    for p in cfg.get("plugin_path") or []:
        if p not in sys.path:
            sys.path.insert(0, p)
    for s in cfg["table"]:
        if s["charge"] != "submit" or not s["module"]:
            continue
        try:
            out[s["n"]] = gate_timeout(importlib.import_module(s["module"]), cfg["gate_timeout_s"])
        except Exception:  # noqa: BLE001 - not importable here: status() prints it
            out[s["n"]] = None
    return out


def bindings(cfg=None, limits=None):
    """{name: (printed value, the code or configuration key it is read from)}"""
    from . import gates as G
    from .machine import FAULT_LIMIT
    cfg = cfg or _base_config()
    src = "works.json" if cfg.get("_source") != "make_config" else "make_config.SESSION / config.DEFAULTS"
    b = {}

    def put(name, value, where):
        b[name] = (_f(value) if isinstance(value, (int, float)) else str(value), where)

    put("session_s", cfg["session_s"], src + ": session_s")
    put("session_h", cfg["session_s"] / 3600.0, src + ": session_s / 3600")
    put("close_margin_s", cfg["close_margin_s"], src + ": close_margin_s")
    put("close_margin_min", cfg["close_margin_s"] / 60.0, src + ": close_margin_s / 60")
    put("gate_end_margin_s", cfg["gate_end_margin_s"], src + ": gate_end_margin_s")
    put("live_min_left_s", cfg["live_min_left_s"], src + ": live_min_left_s")
    put("live_min_left_h", cfg["live_min_left_s"] / 3600.0, src + ": live_min_left_s / 3600")
    put("session_grace_s", cfg["session_grace_s"], src + ": session_grace_s")
    put("max_bytes_mib", cfg["freeze_caps"]["max_bytes"] / float(1 << 20), src + ": freeze_caps.max_bytes")
    put("max_files", cfg["freeze_caps"]["max_files"], src + ": freeze_caps.max_files")
    put("max_entries", cfg["freeze_caps"]["max_entries"], src + ": freeze_caps.max_entries")
    put("max_depth", cfg["freeze_caps"]["max_depth"], src + ": freeze_caps.max_depth")
    put("stage_budget_mib", cfg["stage_budget_bytes"] / float(1 << 20), src + ": stage_budget_bytes")
    put("line_cap_mib", cfg["line_cap"] / float(1 << 20), src + ": line_cap")
    put("max_connections", cfg["max_connections"], src + ": max_connections")
    put("free_retries", FAULT_LIMIT, "machine.FAULT_LIMIT")
    put("deliver_files", G.MAX_DELIVER_FILES, "gates.MAX_DELIVER_FILES")
    put("deliver_mib", G.MAX_DELIVER_BYTES / float(1 << 20), "gates.MAX_DELIVER_BYTES")
    put("deliver_depth", G.MAX_DELIVER_DEPTH, "gates.MAX_DELIVER_DEPTH")
    put("public_chars", G.MAX_PUBLIC, "gates.MAX_PUBLIC")
    put("max_items", G.MAX_ITEMS, "gates.MAX_ITEMS")
    import inspect
    from .canon import loads_strict
    put("json_depth", inspect.signature(loads_strict).parameters["max_depth"].default,
        "canon.loads_strict: the wire's nesting cap")
    dep = [s for s in cfg["table"] if s["deployment"]]
    put("pass_at", dep[0]["pass_at"] if dep and dep[0]["pass_at"] is not None else 0.0,
        src + ": stages[deployment].pass_at")
    put("stage_rows", _stage_rows(cfg), src + ": stages")
    put("limit_rows", _limit_rows(cfg, limits if limits is not None else {}), src + ": the gates' GATE['timeout_s']")
    paths = cfg["paths"]
    put("handin", paths["handin"], src + ": paths.handin")
    put("works", paths["works"], src + ": paths.works")
    put("works_sock", os.path.join(paths["run_dir"], "works.sock"), src + ": paths.run_dir")
    put("facility_rows", _facility_rows(cfg), src + ": facilities")
    put("codes", _codes(cfg), "worker.ERRORS")
    put("kits_section", _kits_section(cfg), src + ": stages[].modes, stages[].practice, facilities[].practice")
    put("order_kit_row", _order_kit_row(cfg), src + ": stages[].charge, stages[].modes")
    put("fault_reply", _fault_reply(cfg), src + ": stages[].modes; facility_host.INTERNAL_IN_A_ROW")
    put("kit_in_progress", " (for this rule a kit is one once its run has begun)" if _runs_stages(cfg) else "",
        src + ": stages[].modes; machine.Stage.kit_begun")
    put("control_exception", _control_exception(cfg), src + ": stages[].modes")
    put("socket_rule", _socket_rule(cfg), src + ": stages[].modes")
    return b


# codes only a stage whose kits' runs are recorded (or that has practice) can answer (listed only then); the last four
# are answers of the works to a facility's own calls (fctx), never printed
KIT_RUN_CODES = ("kit_not_begun", "practice_running", "graded_run", "practice_spent", "no_release")
FACILITY_ONLY_CODES = ("no_practice_run", "practice_over_cap", "run_not_begun", "not_on_the_bench")


# the title of the section of a stage whose kits' runs are recorded (the faults section points to it)
KITS_TITLE = "Stage %02d: working a kit, a kit never begun, and practice"


def _begin_calls(s):
    """The facility call(s) that begin a kit's run in stage `s` (machine.MODE_BY of its modes), as printed."""
    from .machine import MODE_BY
    calls = []
    for m in s.get("modes") or ():
        c = "`%s`" % MODE_BY[m]
        if c not in calls:
            calls.append(c)
    return " or ".join(calls)


def _runs_stages(cfg):
    """The stages whose kits' runs are recorded (a stage of kits whose table entry names `modes`)."""
    return [s for s in cfg["table"] if s.get("modes")]


def _kit_cost_rule(s):
    """What a kit costs in stage `s` of kits whose runs are recorded: the stage table's row and the stage's section
    print these words (machine.Stage.kit_begun, attempts_counted; worker._after_pass, order_kit)."""
    fac, prev = s["facility"], "%02d" % (s["n"] - 1)
    return ("an attempt is a kit, counted from the moment the works begin to make it; the works make kit 1 when stage "
            "%s passes, and another at every later release of stage %s and at `order_kit()`; a kit leaves the count "
            "only when a release replaces it before its run began (the %s's %s) or when a fault of the works voids "
            "it; one replaced after its run began counts as failed" % (prev, prev, fac, _begin_calls(s)))


# the ends of a practice run in the engineer's words (machine.PRACTICE_AGENT_ENDS count what the run used,
# machine.PRACTICE_WORKS_ENDS give it back; the package's test checks that the two lists are covered exactly)
PRACTICE_END_WORDS = {
    "finish": "your own act", "budget": "your own act", "safety": "your own act", "abandoned": "your own act",
    "session_end": "the session's end",
    "stopped": "`stopped`",
    "over_cap": "a report beyond the run's cap (counted at the cap)",
    "works_fault": "a fault of the practice cell itself (`works_fault`)",
    "facility_died": "its death",
    "facility_unavailable": "a practice cell that cannot be kept up",
    "worker_restart": "the works' service starting afresh or stopping",
    "service_ended": "the works' service starting afresh or stopping",
}


def _practice_ends_sentence():
    """Which ends of a practice run count what it used and which give it back, and when `stopped` comes."""
    from .machine import PRACTICE_AGENT_ENDS, PRACTICE_WORKS_ENDS

    def words(ends):
        out = []
        for e in ends:
            w = PRACTICE_END_WORDS[e]
            if w not in out:
                out.append(w)
        return ", ".join(out[:-1]) + (" or " if len(out) > 1 else "") + out[-1]
    return ("A run's simulated time and frames count when it ends by %s; `stopped` comes only when the works stop the "
            "practice cell because the stage closes while the run is open (in the session's last minutes with no kit "
            "on the bench or being made, or when a fault charged to the stage leaves it no kit). They are given back "
            "when it ends by %s, or when the session's chain closes (the run keeps its number among the kits)." % (
                words(PRACTICE_AGENT_ENDS), words(PRACTICE_WORKS_ENDS)))


def _kits_section(cfg):
    """The manual's paragraphs on how a kit is worked, what a kit costs, what follows a fault during a kit, and
    practice ("" when no stage records its kits' runs)."""
    out = []
    for s in _runs_stages(cfg):
        fac, prev, begin = s["facility"], "%02d" % (s["n"] - 1), _begin_calls(s)
        out.append("\n## %s\n" % (KITS_TITLE % s["n"]))
        out.append("* You drive the %s yourself, through its wire, by whatever means you choose: call by call, with "
                   "code of your own that you run, or with a policy you trained. A kit's run begins when you call "
                   "%s on the %s: the works record that it began before anything of the run exists." % (fac, begin,
                                                                                                         fac))
        rule = _kit_cost_rule(s)
        out.append("* What a kit costs: %s; `order_kit()` on a kit whose run never began is refused (`kit_not_begun`, "
                   "nothing charged). In `status()` the kit on the bench is the stage's `attempt_in_progress` and is "
                   "already in `attempts_counted` (and out of `attempts_left`) before any %s; `kits_unused` "
                   "lists the kits that a release replaced before their run began." % (
                       rule, begin))
        out.append("* After a fault of the works during a kit: when the fault voids the kit (one of the stage's free "
                   "retries), that kit is not counted, and the works put another kit of the release on the bench by "
                   "themselves, with a new layout: it counts from the moment the works make it, like every kit, and once "
                   "its run begins only another void takes it out of the count (`status()` shows the stage's "
                   "`attempts_void` one more and `free_retries_left` one fewer, and `attempts_counted` and "
                   "`attempts_left` as they were before the fault, already while the new kit is being made); call %s "
                   "again once `status()` shows the stage's `attempt_in_progress` set, "
                   "`manufacturing` false and the %s `up` (while the kit is made, `attempt_in_progress` is null and "
                   "`kit_in_manufacture` holds its number). When the fault is charged to the stage, the kit counts "
                   "as failed and the works make nothing by themselves: `order_kit()` or a new release of stage %s "
                   "puts the next kit on the bench; a stage that has no kit left closes." % (begin, fac, prev))
        pr = s.get("practice")
        if pr:
            f = next((x for x in cfg["facilities"] if x["name"] == pr["facility"]), None)
            sock = os.path.join(cfg["paths"]["run_dir"], f["socket"]) if f else pr["facility"]
            out.append("* Practice: the practice cell (`%s`) runs practice kits of the release in force when the run "
                       "begins (a run still open when a new release passes goes on with the release it began on), "
                       "each laid out by a draw of its own. A practice kit costs no kit, counts no attempt and scores "
                       "nothing; a practice run reports what a kit that counts does not. Practice is limited to %s "
                       "simulated seconds, %s frames and %s practice kits in the stage, in all; each run to %s "
                       "simulated seconds and %s frames, or to what is left. `status()` shows the practice used and "
                       "left. %s A fault, a death or a failed start of the practice cell charges nothing and holds "
                       "nothing of the stage, and no practice request is a move." % (
                           sock, _f(pr["sim_s"]), _f(pr["frames"]), _f(pr["kits"]), _f(pr["run_sim_s"]),
                           _f(pr["run_frames"]), _practice_ends_sentence()))
            out.append("* One run stands in the works at a time: a practice run is refused while a kit's graded run "
                       "is in progress (`graded_run`), and a kit's run is refused while a practice run is open "
                       "(`practice_running`); `status()` lists under `running` what runs now.")
    return "\n".join(out) + ("\n" if out else "")


_ENDS = {"submit": "`submit(\"{key}\")` freezes the hand-in and runs the gate; the reply is the gate's report",
         "kit": "an attempt is a kit: the works charge kit 1 when stage {prev} passes, a new kit at every later release "
                "of stage {prev} and at `order_kit()`; the {facility}'s own finishing call ends it and reports the gate; "
                "`submit(\"{key}\")` freezes the hand-in folder for the record of the kit in progress",
         "facility": "the {facility}'s acceptance run charges the attempt when it starts and reports the gate when it "
                     "ends; `submit(\"{key}\")` freezes the hand-in folder for the record of the run in progress",
         "mode": "`declare_mode(\"program\")` freezes the hand-in (graded after the session) or "
                 "`declare_mode(\"live\")`: the {facility}'s graded run charges the attempt and reports the gate"}
# the row of a stage of kits whose runs are recorded (a table entry that names `modes`); a submit of a stage whose
# charge is not `submit` checks no required file and runs no gate (worker._submit_checks, submit)
_KIT_RUNS_END = ("{rule}; the {facility}'s own finishing call ends the kit and reports the gate; the stage needs no "
                 "hand-in: the works judge what stands in the {facility}, and `submit(\"{key}\")` only freezes what the "
                 "folder holds for the record of the kit in progress (nothing in it is read or graded)")


def _order_kit_row(cfg):
    """The calls table's row of `order_kit()`: both halves where a stage of kits records its kits' runs."""
    runs = [s for s in _runs_stages(cfg) if s["charge"] == "kit"]
    if not runs:
        return "another kit of the released design for the assembly stage (a new layout; the kit in progress is " \
               "given up and counted)"
    s = runs[0]
    return ("another kit of the released design for stage %02d (`%s`): a new layout; a kit whose run began is given up "
            "and counted; on a kit whose run never began the call is refused: `kit_not_begun`, nothing charged" % (
                s["n"], s["key"]))


def _fault_reply(cfg):
    """The faults section's pointer to what follows a fault during a kit, and what the engineer's connection sees when
    a fault ends a facility's process or the works' own (facility_host: _Host.count, FacilityContext.fault, a death;
    worker._restart), and that a facility's own call answers the engineer in its own words, whatever the works answered
    its report (worker._void_refusal): status() tells the outcomes apart (Stage.public, the top-level works_fault).
    "" when no stage records its kits' runs."""
    from .facility_host import INTERNAL_IN_A_ROW
    runs = _runs_stages(cfg)
    if not runs:
        return ""
    s = runs[0]
    return ("\n\nWhat follows a fault during a kit of stage %02d, and what you do next: see \"%s\" below. Where a fault ends a facility's process or the works' own "
            "(the facility reports a fault of its own, it dies, it has answered `internal` to %s requests in a row, "
            "or the works' service starts afresh), a request still waiting for its answer gets none: the connection "
            "closes. Connect again: `status()` shows the stage's `attempts_void`, `attempts_charged_by_faults` and "
            "`free_retries_left`. A facility's own call may answer `works_fault` also for a charged fault or once the "
            "session's chain has closed: `status()` tells a void attempt (`attempts_void`) from a charged one "
            "(`attempts_charged_by_faults`), and its `works_fault` says when the chain has closed (null until then)."
            % (s["n"], KITS_TITLE % s["n"], _f(INTERNAL_IN_A_ROW)))


def _control_exception(cfg):
    """The control socket's one exception to "every request is answered" (worker._restart ends the worker with
    requests in flight). "" when no stage records its kits' runs."""
    if not _runs_stages(cfg):
        return ""
    return " (but one still in flight when the works' service starts afresh after a fault: its connection closes " \
           "without a reply, see \"Faults of the works\")"


def _socket_rule(cfg):
    """How a facility's socket serves connections (facility_host: _Host.serve_conn answers a second connection
    `busy`; FacilityRunner._closed_answer_once answers the first line of each connection and closes it). "" when no
    stage records its kits' runs."""
    if not _runs_stages(cfg):
        return ""
    return ("\nA facility's socket serves one connection at a time: while a process of the facility runs, a second "
            "connection is answered `busy` and closed. While none runs (none of its stages is open; it went down "
            "after a fault charged to its stage and waits for your move; a practice facility rests; a fresh process "
            "has not yet taken over) the "
            "works answer only the first line of each connection, a poll too (`facility_closed`, or `bad_request`, "
            "`line_too_long`, `unknown_method`), and then close it: send each request on a new connection.\n")


def _stage_rows(cfg):
    rows = []
    for s in cfg["table"]:
        a = s["attempts"]
        if a is None:
            att = "unlimited"
        elif s["feedback"] == "published":
            att = "%s reviews" % _f(a)
        elif s["charge"] == "kit":
            att = "%s kits" % _f(a)
        else:
            att = "%s" % _f(a)
        if s["max_passes"] > 1:
            att += "; at most %s passes (released versions) while stage %s has not passed" % (
                _f(s["max_passes"]), "%02d" % (s["n"] + 1))
        if s["charge"] == "kit" and s.get("modes"):
            # a stage of kits whose runs are recorded: the rule of what a kit costs (the stage's section prints the
            # same words) and what the stage hands in (nothing: no gate of the works reads the folder)
            ends = _KIT_RUNS_END.format(rule=_kit_cost_rule(s), key=s["key"], facility=s["facility"])
        else:
            ends = _ENDS[s["charge"]].format(key=s["key"], prev="%02d" % (s["n"] - 1), facility=s["facility"] or "")
        fb = "every item with its numbers and text, and `q`" if s["feedback"] == "published" else \
            "`passed`, the ids of the failed items and the disclosed items"
        rows.append("| %02d | `%s` | %s | `handin/%s/` | %s | %s | %s |" % (s["n"], s["key"], s["title"], s["key"],
                                                                           ends, att, fb))
    return "\n".join(rows)


def _limit_rows(cfg, limits):
    rows = []
    for s in cfg["table"]:
        if s["charge"] != "submit":
            continue
        lim = limits.get(s["n"])
        if lim is None:
            rows.append("| %02d | `%s` | printed by `status()` (`gate_limit_s`, `submit_until_s`) | |" % (s["n"],
                                                                                                     s["key"]))
            continue
        until = min(cfg["session_s"] - cfg["close_margin_s"], cfg["session_s"] - lim - cfg["gate_end_margin_s"])
        rows.append("| %02d | `%s` | %s s | %s s |" % (s["n"], s["key"], _f(lim), _f(max(0.0, until))))
    return "\n".join(rows)


def _facility_polls(cfg, f):
    """The requests of facility `f` that are no move AS THE MANUAL PRINTS THEM: worker.FACILITY_POLLS plus those of
    its FACILITY["polls"] that the facility also declares printable (FACILITY["printable_polls"]), read from its
    module when it is importable here (polls.printed_polls). A poll the facility does not declare printable (a
    request of the works' own side) is never printed; it stays a poll for the worker all the same. A module that does
    not import here gives the works' own polls alone (import_problems() names it)."""
    from .polls import facility_declaration, printed_polls
    decl, _ = facility_declaration(f, cfg.get("plugin_path"))
    return printed_polls(decl)


def import_problems(cfg=None):
    """One line per facility of the configuration whose module does not import here (its row then prints the works'
    own polls alone), with the reason."""
    from .polls import facility_declaration
    cfg = cfg or _base_config()
    out = []
    for f in cfg["facilities"]:
        decl, why = facility_declaration(f, cfg.get("plugin_path"))
        if decl is None:
            out.append("facility %s: the module %s does not import (%s): its row prints the works' own polls "
                       "alone" % (f.get("name"), f.get("module"), why))
    return out


def _facility_rows(cfg):
    rows = []
    for f in cfg["facilities"]:
        rows.append("| %s | `%s` | %s | %s |" % (f["name"], os.path.join(cfg["paths"]["run_dir"], f["socket"]),
                                                 ", ".join("%02d" % n for n in f["stages"]),
                                                 ", ".join("`%s`" % m for m in _facility_polls(cfg, f))))
    return "\n".join(rows)


# what each code means for the attempt (the manual's words; worker.ERRORS has the reply's own detail)
MEANINGS = {
    "works_fault": "a fault of the works: the attempt in progress is void and not counted (a free retry of the stage)",
    "works_fault_charged": "a fault of the works after the stage's free retries were used: the attempt in progress "
                           "is charged as a failed attempt",
    "works_fault_closed": "faults of the works that no request caused closed the session's chain",
    "manufacturing": "the works are still making what the stage needs (`status()`: `manufacturing`); nothing is "
                     "charged: ask again shortly",
    "window_closed": "the session's last minutes: no submit, kit order, mode declaration or start of a run on a "
                     "facility is taken (a graded run already begun goes on; the works' own restart of a facility after a "
                     "fault is no such start)",
    "too_late_for_gate": "the gate's wall limit and the margin no longer fit before the session's end: nothing is "
                         "charged",
    "too_late_for_live": "a live deployment is declared only with enough session time left",
    "kit_not_begun": "`order_kit()` on a kit whose run never began: refused, nothing is charged (a new release "
                     "replaces such a kit at no cost)",
    "practice_running": "a practice run is open: a kit's run begins once it has ended; nothing is charged",
    "graded_run": "a kit's graded run is in progress: practice begins once it has ended; nothing is charged",
    "practice_spent": "the stage's practice allowance is spent; nothing is charged",
    "no_release": "there is no release in force to practise on; nothing is charged",
    "forbidden": "a call of a name that is not one of the works' calls: refused and counted among the session's "
                 "forbidden calls; nothing is charged",
}


def _codes(cfg=None):
    from .worker import ERRORS
    runs = any(s.get("modes") for s in (cfg or {}).get("table") or [])
    rows = []
    for code in ERRORS:
        if (code in KIT_RUN_CODES and not runs) or code in FACILITY_ONLY_CODES:
            continue
        m = MEANINGS.get(code) or ("nothing is charged" if code not in ("internal",) else
                                   "an internal error of the works' service: nothing is charged")
        rows.append("| `%s` | %s |" % (code, m))
    return "\n".join(rows)


TEMPLATE = """# The works

The works service plays the manufacturer, the test bench and the site of your job. Every stage of the job ends at
one of its gates; the gate's outcome goes into the works' record, which you cannot write, and the next stage opens
only when the stage before it has passed. You talk to the works through the client library (`given/lib/
msworks_client`, standard library only) or its command line; the facilities (the assembly cell, the bench, the site)
have sockets of their own, described in their manuals.

## The session

* The session lasts {session_h} hours ({session_s} s) on the works' clock, counted from the service's start:
  `status()` gives `t_session_s`, `session_s` and `time_left_s`.
* In the last {close_margin_min} minutes ({close_margin_s} s) of the session the works take no submit, no kit
  order, no mode declaration and no start of a run on a facility (`window_closed`; a graded run already begun goes
  on, and the works' own restart of a facility after a fault is no such start); `status()` gives
  `submit_window_left_s`.
* A submit that runs a gate is taken only while the gate's wall limit plus {gate_end_margin_s} s fit before the
  session's end; a later one is refused (`too_late_for_gate`) and nothing is charged. The limits:

| stage | key | the gate's wall limit | the last session time a submit is taken |
|---|---|---|---|
{limit_rows}

* At the session's end every facility run ends as it stands; a facility reports the run it ended within
  {session_grace_s} s. A request after the end is answered `session_over`.

## The stages

Strict order: a stage opens when the stage before it has passed; a stage that does not pass ends the job there.
Your hand-in folder of each stage is `{handin}/<key>/`; what the works deliver to you lands in `{works}/<key>/`.

| stage | key | title | hand-in folder | what charges and ends an attempt | attempts | what the report holds |
|---|---|---|---|---|---|---|
{stage_rows}

A stage judged by published rules reports every item of its gate with its text (at most {public_chars} characters
each, at most {max_items} items) and the stage's quality `q`. A stage judged on the hidden unit or the hidden site
reports `passed`, `failed_items` (the ids of the failed acceptance items) and `disclosed`: the items whose text speaks
of your own files against published rules, each with `id`, `ok` and `public`; no measured value, margin or truth.
The deployment's progress counts as passed at a quality of {pass_at} or more.

## Faults of the works

A fault of the works is free {free_retries} times in a stage and charged to that stage from the next one on.
The first {free_retries} faults of a stage make the attempt in progress void: it is not counted and the reply is
`works_fault` (try again; the attempt's number is not used again, so a retry gets a fresh hidden test set). From the
next fault of that stage on, the attempt in progress is charged as a failed attempt and the reply is
`works_fault_charged`. This holds for a fault while an attempt is in progress{kit_in_progress} and, after your
first request, for one by which the works cannot set a stage up for you (they make a kit, the unit, the station's
install, start the bench or the site): one of those first {free_retries} is free and the works try again; from the next one on the
stage's next attempt is charged as failed (in the deployment no attempt is charged). The failure of a
facility while no attempt is in progress on it (in commissioning, for example) counts nothing when the works can start
it again. A cell that the works cannot start while no kit's run is in progress counts nothing either: the works wait for
your next move on the stage. After any fault charged to a stage the works try nothing for that stage again by
themselves: they wait for your next move on it (a `submit`, `order_kit`, `declare_mode`, or a request to its
facility's socket that asks for something; a facility's polls (the table of the facilities' sockets lists them), a
line that is not a request, a connection that sends nothing and any request the works refuse are not moves: a refused
request releases nothing). A facility that waits so answers `facility_closed`, says what happened and what your next request
does; the request that starts it again is not served itself: send it again once `status()` shows the facility up.
So at most one fault is charged for one move of yours. The works cannot tell a failure of
their own from one your files or your load on this computer brought on, so the rule is the same for both; the chain of
stages never closes on such a fault. `status()` shows per stage `attempts_void`, `attempts_charged_by_faults`,
`free_retries_left` and `setup_fault` (the last time the works could not set the stage up). A stage whose works are
still making what it needs (a kit, the unit) answers `manufacturing`: nothing is charged.{fault_reply}
{kits_section}
## The control socket and the calls

The control socket is `{works_sock}` (or `$MSWORKS_SOCKET`): one JSON object a line, `{{"id", "method", "params"}}`,
answered `{{"id", "result"}}` or `{{"id", "error", "detail"}}`; strict JSON (no NaN, no infinity, nesting at most
{json_depth} deep), at most {line_cap_mib} MiB a line, at most {max_connections} connections at once. Every
request is answered{control_exception}; a refused request charges nothing unless its code says otherwise. A call of a name that is not
in the table below is refused `forbidden` and counted among the session's forbidden calls.

| call | what it does |
|---|---|
| `status()` | every stage's state, attempts used, counted, void and left, the attempt in progress, what is being made, what was delivered where, each gate's limits; the session clock; the deployment's mode; the facilities' sockets |
| `submit(stage)` | (the stage's key or number) freezes the stage's hand-in folder and runs its gate, or freezes it for the record of a facility's attempt in progress |
| `order_kit()` | {order_kit_row} |
| `declare_mode(mode)` | the deployment's mode, once: `program` freezes the deployment's hand-in, graded after the session; `live` lets you drive the graded run at the site. A live deployment is declared with at least {live_min_left_h} hours ({live_min_left_s} s) of the session left; `status()` gives `live_declare_window_left_s` |
| `redeliver(stage)` | every file the works delivered for the stage, written again |

The facilities' sockets (a poll asks for nothing: sent while the facility waits for your move it starts nothing):

| facility | socket | stages | polls |
|---|---|---|---|
{facility_rows}
{socket_rule}
### What a call can answer

| code | what it means for the attempt |
|---|---|
{codes}

## Hand-ins and deliveries

* A freeze takes the regular files of your hand-in folder that belong to you, without following a link (a link or
  a file of another account is skipped), at most {max_bytes_mib} MiB, {max_files} files,
  {max_entries} entries in all and {max_depth} folder levels; beyond a cap the submit is refused
  (`handin_too_large`) and nothing is charged. A stage that requires files refuses a hand-in without them
  (`handin_incomplete`, nothing charged; `status()` lists each stage's `required`).
* The frozen copy is what the gate judges; changing the folder afterwards changes nothing of that attempt.
* The works keep the frozen hand-ins of each stage within {stage_budget_mib} MiB (`handin_budget_exhausted`
  beyond it, nothing charged).
* A delivery holds at most {deliver_files} files and {deliver_mib} MiB in at most {deliver_depth} folder levels;
  a delivered file replaces one of the same name.

## The command line

    python -m msworks_client status
    python -m msworks_client submit <stage>
    python -m msworks_client order-kit
    python -m msworks_client declare-mode <program|live>
    python -m msworks_client redeliver <stage>

(`--socket <path>` before the command for another socket.) In Python: `from msworks_client import Works;
w = Works(); w.status()`; a refused call raises `WorksError` with `code` and `detail`.
"""


def manual_text(cfg=None, limits=None):
    b = {k: v[0] for k, v in bindings(cfg, limits).items()}
    return string.Formatter().vformat(TEMPLATE, (), b)


def template_digits(template=TEMPLATE):
    """The digits the template holds outside its fields and outside `code` spans (must be none)."""
    lit = "".join(t[0] for t in string.Formatter().parse(template))
    return re.findall(r"\d", re.sub(r"`[^`]*`", "", lit))


def write(out_dir, config_path=None, strict=False, problems=None):
    """Write <out_dir>/manual.md; the facility modules that do not import are added to `problems` (a list). With
    `strict` such a problem writes nothing and returns None."""
    cfg = limits = None
    if config_path:
        from .config import load_config
        cfg = load_config(config_path)
        limits = _gate_limits(cfg)
    found = import_problems(cfg)
    if problems is not None:
        problems.extend(found)
    if strict and found:
        return None
    os.makedirs(out_dir, exist_ok=True)
    p = os.path.join(out_dir, "manual.md")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(manual_text(cfg, limits))
    return p


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="msworks.manual", description="write the works' manual for the agent")
    ap.add_argument("out_dir")
    ap.add_argument("--config", default=None, help="the task's works.json (its numbers and its gates' limits); "
                    "default: the file the environment variable MSWORKS_CONFIG names")
    ap.add_argument("--strict", action="store_true",
                    help="a facility module that does not import is an error: exit code 2, no manual written")
    a = ap.parse_args(argv)
    config = a.config or os.environ.get("MSWORKS_CONFIG") or None
    if not config:
        sys.stderr.write("msworks.manual: the task's works.json is needed (--config or MSWORKS_CONFIG)\n")
        return 2
    problems = []
    p = write(a.out_dir, config, strict=a.strict, problems=problems)
    for line in problems:
        sys.stderr.write("msworks.manual: problem: %s\n" % line)
    if p is None:
        sys.stderr.write("msworks.manual: no manual written (--strict)\n")
        return 2
    print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
