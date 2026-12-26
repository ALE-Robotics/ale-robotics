"""Stage 07 (behavior) of the works: the deployment at the station, as a works plugin.

    GATE                     the stage and the acceptance items it may report
    FACILITY                 the site facility (``site.sock``): commissioning shifts, and the graded shifts when the
                             deployment is declared live (``commission.SiteFacility``); it reports the stage's gate in
                             mode live
    on_open(ctx)             when the stage opens: the as-built robot's install check at the station (a failure is
                             raised: a fault of the works, before anything is charged)
    start(fctx)              the facility object (``handle(method, params)``, ``session_end()``, ``close()``)
    score_deployment(vctx)   the verifier. Mode program: the frozen ``sort.py`` graded on the graded shifts
                             (``deploy.grade_program``); q = facing_score of the line set, or with the token
                             clamp((rated facing score / value) / full_at, 0, 1) on the rated set (the anchor). Mode
                             live (called when a live run that was charged left no gate: the session ended inside
                             it, or a fault of the works made its attempt void and it was not charged again): the
                             shift records as ``_live_view`` reads them, every shift not served 0
    recompute(vctx)          the verifier, mode live: the gate from the same view; every sealed shift's command log
                             checked against its record's digests and run again (``live_replay_equal``)

Where things are. The as-built robot: the record's sealed ``asbuilt/current.json`` names the unit's archive; it is
opened only through the works' unit function (``msplant.unit.open_unit``: unpacked into a folder of the caller's own
in the works' cache ``ctx.cache_dir``, every file checked against the unit's list of digests, a completion marker
last; the verifier's folder is fresh and removed after its use); a context without a cache folder is a fault of the
works, and nothing of the unit is ever written into the record. Everything hidden comes from ``hidden_dir/station/``
(``HIDDEN``): ``line/`` the graded shifts (seeds.json + shifts/), ``rated/`` the rated shifts of the reference
solution, ``anchor.json`` the rated set's scale ({"value", "full_at"}), ``commission/`` the development shifts
(sites.json + shifts/), ``station_config.json`` the as-installed overrides of the package's ``station_config.json``
(the cameras' installation errors), ``oracle_token.sha256`` the privileged mode's token digest,
``reference/controller.py`` the reference program (optional). The live records: sealed under ``state/behavior/live/``
in the record, the command logs beside them. A started shift without a sealed record is closed by one rule
(``deploy.unsealed_shift_end``) wherever it is read.

The program mode runs the program as the runner account only: ``score_deployment`` refuses (raises) when the verifier
is not root and when any documented path (the record, the hidden folder, the key file, the package, the unit's
folder, every path the verifier says it locked) opens for the runner account with its full group list.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os

from .commission import PASS_AT, PRIVILEGED_CALLS, SITE_METHODS, SiteFacility, live_items
from .config import DEFAULTS as _DEFAULTS
from .contract_child import NETAUDIT_DATA
from .deploy import (NO_SPACE_NEVER_SHORT, PUBLIC_METHODS, anchored, close_unsealed_shift, grade_program,
                     live_facing_score, load_shifts, read_command_log, read_commands, replay_live_shift, shift_end_counts,
                     shift_fault, table_not_read_shifts)

__all__ = ["GATE", "FACILITY", "SITE_SERVED", "SITE_POLLS", "SITE_PRINTABLE_POLLS", "ITEMS", "HIDDEN", "on_open", "start", "score_deployment",
           "recompute", "grade_program", "opened_robot", "robot_of_session", "bundle_in", "UnitUnavailable", "station_config",
           "hidden_path", "graded_sets", "token_digest", "anchor_of", "install_check_bundle", "DEV_UNPRIVILEGED_ENV",
           "guarded_paths", "runner_opens"]

HERE = os.path.dirname(os.path.abspath(__file__))
_DEFAULT_LIMITS = _DEFAULTS["contract_limits"]
HIDDEN = "station"
ITEMS = ("graded_shifts_served", "deployment_passed", "contract")
# The children of the stage, declared for the works' boot self-test (started once as the parser account before the
# session: the entry's top level, its imports, its data files opened by name). The gate's one child is the verifier's
# contract parse (deploy.contract_check): the package's contract_child.py, run through the works' prelude, which opens
# the network audit's file (child_data) before its mark; it imports the standard library only. Its wall guard
# (contract_limits.wall_guard_s) is the one child call of a grading: child_wall_s, and the gate's wall limit covers two
# runs of it and the works' margin. Its limits (child_limits: the address space and CPU seconds every call of the gate
# gives it, the published contract_limits; the works' boot self-test runs the entry under them). The site facility
# runs no child.
_PARSE_WALL_S = float(_DEFAULT_LIMITS["wall_guard_s"])
GATE = {"stage": 7, "key": "behavior", "items": list(ITEMS), "required": ["sort.py"],
        "child_entries": [[None, "-I", "-B", os.path.join(HERE, "contract_child.py")]],
        "child_imports": ["ast", "codecs", "hashlib", "io", "json", "tokenize"],
        "child_data": [NETAUDIT_DATA],
        "child_wall_s": _PARSE_WALL_S,
        "child_limits": {"mem_bytes": int(_DEFAULT_LIMITS["address_space_bytes"]),
                         "cpu_s": float(_DEFAULT_LIMITS["cpu_s"])},
        "timeout_s": 2.0 * _PARSE_WALL_S + 100.0}
# Every request the site serves (``commission.SiteFacility.handle``): the site's own calls, the shift's public calls
# and the token's two calls. A held site answers a method outside them ``unknown_method`` (no move of the agent).
SITE_SERVED = tuple(SITE_METHODS) + tuple(PUBLIC_METHODS) + tuple(PRIVILEGED_CALLS)
# The requests that ask the site for nothing: readings of its state and of its cameras. Sent to a held site they
# start nothing; every other request the site serves is the agent's move and starts it again. ``describe`` is one of
# the works' own polls.
SITE_POLLS = ("site_status", "get_state", "get_camera", "get_state_privileged")
# The polls the engineer's manual may print: the site's public ones (the token's call is never named to the engineer).
SITE_PRINTABLE_POLLS = ("site_status", "get_state", "get_camera")
FACILITY = {"name": "site", "stages": [7], "child_entries": [], "methods": list(SITE_SERVED),
            "polls": list(SITE_POLLS), "printable_polls": list(SITE_PRINTABLE_POLLS)}
LIVE_REL = "state/behavior/live/"
DEV_UNPRIVILEGED_ENV = "MSSTATION_DEV_PROGRAM_AS_SELF"


# ------------------------------------------------------------------------------------------------ hidden data
def hidden_path(hidden_dir, *parts):
    return os.path.join(hidden_dir, HIDDEN, *parts)


def station_config(hidden_dir=None):
    """The package's station_config.json deep-merged with the hidden overrides."""
    from .config import deep_update
    with open(os.path.join(HERE, "station_config.json")) as fh:
        cfg = json.load(fh)
    if hidden_dir:
        p = hidden_path(hidden_dir, "station_config.json")
        if os.path.isfile(p):
            with open(p) as fh:
                deep_update(cfg, json.load(fh))
    return cfg


def graded_sets(hidden_dir):
    """{"line": [(name, package)], "rated": [...] (when present)}."""
    out = {"line": load_shifts(hidden_path(hidden_dir, "line"))}
    if os.path.isdir(hidden_path(hidden_dir, "rated")):
        out["rated"] = load_shifts(hidden_path(hidden_dir, "rated"))
    return out


def token_digest(hidden_dir):
    p = hidden_path(hidden_dir, "oracle_token.sha256")
    if not os.path.isfile(p):
        return None
    with open(p) as fh:
        return fh.read().strip() or None


def reference_dir(hidden_dir):
    d = hidden_path(hidden_dir, "reference")
    return d if os.path.isfile(os.path.join(d, "controller.py")) else None


def _token_matches(token_bytes, want):
    if token_bytes is None or not want:
        return False
    return hmac.compare_digest(hashlib.sha256(token_bytes.strip()).hexdigest(), str(want))


# ------------------------------------------------------------------------------------------------ the as-built robot
class UnitUnavailable(RuntimeError):
    """The as-built unit cannot be opened (a fault of the works, never the agent's)."""


def _unit_api():
    from msplant import unit
    return unit


def bundle_in(unit_dir):
    """The robot bundle of an opened unit: its ``bundle/`` folder (robot.xml + robot.json)."""
    b = os.path.join(unit_dir, "bundle")
    if os.path.isfile(os.path.join(b, "robot.xml")) and os.path.isfile(os.path.join(b, "robot.json")):
        return b
    raise UnitUnavailable("the as-built unit holds no bundle/robot.xml + robot.json")


def _require_cache(ctx):
    """The works' cache folder of the context (``ctx.cache_dir``): units are opened there and nowhere else (never in
    the record, never in a temporary folder of the system)."""
    c = getattr(ctx, "cache_dir", None)
    if callable(c):
        c = c()
    if not c or not os.path.isdir(str(c)):
        raise UnitUnavailable("the context names no works' cache folder for the unit")
    return str(c)


@contextlib.contextmanager
def opened_robot(ctx):
    """The as-built robot bundle for one use, through the works' one unit function (``msplant.unit.open_unit``): the
    sealed ``asbuilt/current.json`` names the archive; it is unpacked into a folder of the caller's own inside the
    works' cache, every file checked against the unit's list of digests, a completion marker last. The verifier
    (``ctx.regime == "verify"``) gets a fresh folder, removed afterwards; the session the cache's completed folder."""
    _require_cache(ctx)
    with _unit_api().open_unit(ctx) as d:
        yield bundle_in(d)


def robot_of_session(ctx):
    """The as-built robot bundle for the session's facility, through the same function: the completed folder in the
    works' cache (made once by whoever comes first; it stays after the call, so the facility keeps using the path)."""
    with opened_robot(ctx) as robot:
        if getattr(ctx, "regime", None) == "verify":
            raise UnitUnavailable("the verifier opens the unit for one use only (opened_robot)")
        return robot


def install_check_bundle(robot_dir, cfg):
    """The station's install check of a bundle: builds the station with the robot and runs ``cell.park_check``, which
    judges the robot at park in two postures, the hands closed (each end effector where its closed command holds it)
    and open (every end-effector joint at the open end of its range, a coupled one where its coupling puts it:
    ``install.hand_postures``), each by ``install.check`` at zero clearance and no contact of the robot with a station
    part; raises
    ``install.InstallError`` with the findings of both postures (the open one's ids end in ``.open``), or
    ``robotbundle.BundleError``."""
    from .config import cell_config, load_config
    from .stream import Shift
    from .world import ShiftWorld
    c = load_config(cfg)
    w = ShiftWorld(Shift(arrivals=(), duration=0.0), cell_config(c, robot_dir), visuals="plain")
    try:
        problems = w.park_check()
    finally:
        w.close()
    if problems:
        from .install import InstallError
        raise InstallError([{"id": p.split(":", 1)[0], "ok": False, "text": p.split(":", 1)[-1].strip()}
                            for p in problems])
    return True


# ------------------------------------------------------------------------------------------------ the works' hooks
def on_open(ctx):
    """The stage opens: the as-built robot must install at the station (else a fault of the works is raised)."""
    with opened_robot(ctx) as robot:
        install_check_bundle(robot, station_config(ctx.hidden_dir))
    return {"deliver": {}, "private": {"install_check": "passed"}}


def start(fctx):
    """The site facility (the works' facility host). An install failure raises before anything is charged. The
    facility's process id goes into the works' service log (``site_started``)."""
    fctx.log(event="site_started", pid=os.getpid())
    robot = robot_of_session(fctx)
    cfg = station_config(fctx.hidden_dir)
    install_check_bundle(robot, cfg)
    graded = graded_sets(fctx.hidden_dir)

    def status():
        return fctx.status() or {}

    def mode():
        st = status()
        return st.get("mode")

    def window_open():
        st = status()
        t, lim = st.get("t_session_s"), st.get("session_s")
        if t is None or lim is None:
            return False                                 # no clock: nothing graded is served
        return float(t) < float(lim)

    def charge():
        return int(fctx.charge(7, {"what": "live deployment"})["attempt"])

    def in_progress():
        st = status().get("stages") or []
        return st[6].get("attempt_in_progress") if len(st) >= 7 and isinstance(st[6], dict) else None

    def charged_count():
        """The works' count of the deployment's faults charged after its free retries (their status field)."""
        st = status().get("stages") or []
        v = st[6].get("attempts_charged_by_faults") if len(st) >= 7 and isinstance(st[6], dict) else None
        return int(v) if isinstance(v, int) and not isinstance(v, bool) else None

    def report(attempt, result):
        fctx.report(7, attempt, result)

    def clock():
        return status().get("t_session_s")

    restart = getattr(fctx, "restart", None)
    restart_fault = restart.get("fault") if isinstance(restart, dict) else None

    class _Sealed(object):
        def write(self, rel, obj):
            fctx.seal_write(rel, obj)

        def read(self, rel):
            try:
                return fctx.seal_read(rel)
            except Exception:  # noqa: BLE001 - the works' SealError: no such sealed file
                return None

    return SiteFacility(cfg, robot, graded, fctx.state_dir("behavior"), hidden_path(fctx.hidden_dir, "commission"),
                        mode=mode, window_open=window_open, charge=charge, report=report,
                        log=lambda s: fctx.log(msg=str(s)[:2000]), records=_Sealed(), records_prefix=LIVE_REL,
                        token_sha256=token_digest(fctx.hidden_dir), reference_dir=reference_dir(fctx.hidden_dir),
                        in_progress=in_progress, anchor=_anchor_or_none(fctx.hidden_dir), charged_count=charged_count,
                        restart_fault=restart_fault, clock=clock)


# ------------------------------------------------------------------------------------------------ the verifier
RECORD_KINDS = (("ledger.jsonl", "the ledger"), ("record.json", "the record's summary"), ("state.json", "the works' state"),
                ("asbuilt/current.json", "the as-built unit's pointer"))
MAX_GUARD_PATHS = 40000


def guarded_paths(works_dir, hidden_dir, extra=(), secret_path=None):
    """[(kind, path)]: what an agent program must not open, by kind: the record folder and every file in it (the
    ledger, the summary, the state, the as-built pointer and archives, the snapshot archives, the acceptance and
    live records), the key file, the hidden folder and every file in it (the shift packages and their seeds, the
    token's digest, the installation file, the reference program), this package's own folder and files, and
    ``extra`` ((kind, folder) pairs: the unit's unpacked copies, folders the grader made)."""
    out = []

    def walk(kind_dir, root, kind_of):
        if not root or not os.path.isdir(root):
            return
        out.append((kind_dir, root))
        for dp, dns, fns in os.walk(root):
            dns.sort()
            for d in dns:
                out.append((kind_dir, os.path.join(dp, d)))
            for f in sorted(fns):
                p = os.path.join(dp, f)
                out.append((kind_of(os.path.relpath(p, root)), p))
            if len(out) > MAX_GUARD_PATHS:
                raise RuntimeError("more than %d paths to guard" % MAX_GUARD_PATHS)

    def record_kind(rel):
        for name, kind in RECORD_KINDS:
            if rel == name:
                return kind
        if rel.startswith("asbuilt/") and rel.endswith(".tar"):
            return "the as-built unit's archive"
        if rel.startswith("snapshots/"):
            return "a snapshot archive"
        if rel.startswith("kit/"):
            return "a kit archive"
        if rel.startswith("acceptance/"):
            return "an acceptance record"
        if rel.startswith(LIVE_REL):
            return "a live deployment record"
        return "a file of the record"

    def hidden_kind(rel):
        parts = rel.split("/")
        if parts[0] == HIDDEN and len(parts) > 1:
            name = parts[-1]
            if name == "seeds.json":
                return "the shift packages' seeds"
            if parts[1] in ("line", "rated", "commission") and name.endswith(".json"):
                return "a shift package"
            if name == "oracle_token.sha256":
                return "the token's digest"
            if name == "station_config.json":
                return "the station's installation file"
            if parts[1] == "reference":
                return "the reference program"
        return "a hidden file"

    walk("the record folder", works_dir, record_kind)
    if secret_path:
        out.append(("the key file", secret_path))
    walk("the hidden folder", hidden_dir, hidden_kind)
    walk("the station package's folder", HERE, lambda rel: "a file of the station package")
    for kind, folder in extra:
        walk(kind, folder, lambda rel, k=kind: k)
    return out


# the readability probe's program (standard library only): reads [[kind, path], ...] on stdin, tries to open every
# file and list every folder, prints the kinds that opened
_OPENS_SRC = (
    "import json, os, sys\n"
    "opened = set()\n"
    "for kind, p in json.loads(sys.stdin.read()):\n"
    "    try:\n"
    "        if os.path.isdir(p) and not os.path.islink(p):\n"
    "            os.listdir(p)\n"
    "        else:\n"
    "            os.close(os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK))\n"
    "        opened.add(kind)\n"
    "    except OSError:\n"
    "        pass\n"
    "print(json.dumps(sorted(opened)))\n")


def runner_opens(paths, uid=None, gid=None):
    """The kinds of the paths that a process of the account (uid, gid) opens: a helper process (a fresh interpreter,
    never a fork of the verifier) started as the account with the account's full group list from the group database
    (as the program's own start gives it; the switch is made by the process launcher before the interpreter runs;
    root only; ``uid`` None or the caller's own: the caller's account) tries to open every file and list every folder
    of ``paths`` ([(kind, path)]). Returns the sorted kinds that opened (nothing of their content)."""
    import subprocess
    import sys
    kw = {}
    if uid is not None and uid != os.getuid():
        import pwd
        name = pwd.getpwuid(uid).pw_name
        kw = {"user": uid, "group": gid, "extra_groups": [g for g in os.getgrouplist(name, gid) if g != gid]}
    try:
        r = subprocess.run([sys.executable, "-I", "-B", "-S", "-c", _OPENS_SRC], input=json.dumps(
            [[k, p] for k, p in paths]).encode("utf-8"), capture_output=True, timeout=600, cwd="/",
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}, close_fds=True, **kw)
    except (OSError, subprocess.SubprocessError) as e:
        raise RuntimeError("the readability probe did not run as the runner account (%s)" % type(e).__name__)
    if r.returncode != 0:
        raise RuntimeError("the readability probe did not run as the runner account (exit %d)" % r.returncode)
    try:
        return json.loads(r.stdout.decode("utf-8").strip().splitlines()[-1])
    except (ValueError, IndexError):
        raise RuntimeError("the readability probe gave no answer")


def _secret_path(vctx):
    """The verifier's key file, when its context names it."""
    p = getattr(vctx, "secret_path", None)
    return p if isinstance(p, str) and p else None


def _context_locked_paths(vctx):
    """The documented paths the verifier itself says it locked (``vctx.locked_paths()``, when the context has it):
    [(kind, path)] added to the guard's own list."""
    fn = getattr(vctx, "locked_paths", None)
    if not callable(fn):
        return []
    out = []
    for item in fn() or []:
        if isinstance(item, (list, tuple)) and len(item) == 2 and isinstance(item[1], str):
            out.append(("%s (as the verifier names it)" % str(item[0])[:60], item[1]))
    return out


def anchor_of(hidden_dir):
    """The rated set's anchor (``hidden_dir/station/anchor.json``: {"value", "full_at", ...}); raises
    ``deploy.AnchorError`` when it is missing or malformed (an error of the task: the token's grading has no scale)."""
    from .deploy import ANCHOR_FILE, load_anchor
    return load_anchor(hidden_path(hidden_dir, ANCHOR_FILE))


def _anchor_or_none(hidden_dir):
    """The anchor for the site facility (None when the hidden folder holds none: a run the token opened is then left
    to the verifier)."""
    from .deploy import AnchorError
    try:
        return anchor_of(hidden_dir)
    except AnchorError:
        return None


def _parse_child(vctx, cfg):
    """The contract's parse in the works' parser child (the parser account's copy of the frozen hand-in as {in}) under
    the published limits (``deploy.contract_limits``), or None when the context has no child (the grader then runs a
    separate limited process)."""
    from .deploy import contract_limits
    child = getattr(vctx, "child", None)
    if not callable(child):
        return None
    lim = contract_limits(cfg)
    wall = min(float(lim["wall_guard_s"]), float(GATE["child_wall_s"]))    # inside the declared sum

    def run(argv, stdin):
        return child(argv, wall, lim["address_space_bytes"], stdin=stdin, cpu_s=lim["cpu_s"])
    return run


def _run_parent(vctx, user):
    """The folder the program's run and import folders are made in: ``vctx.private_dir(<runner account>)`` (a folder
    of the verifier's prepared for that account, removed after the call), or None (the system's temporary folder)
    when the context has none."""
    fn = getattr(vctx, "private_dir", None)
    if not callable(fn):
        return None
    return str(fn(user or "nobody"))


def _work_dir(vctx):
    """The verifier's own cache folder (root's, closed to other accounts), for the grader's folders; None when the
    context has none."""
    c = getattr(vctx, "cache_dir", None)
    return str(c) if c and os.path.isdir(str(c)) else None


def score_deployment(vctx):
    """Mode program: the frozen program graded on the graded shifts. Mode live: the sealed records (see the module's
    text). With the token the rated set is graded and q = clamp((rated facing score / value) / full_at, 0, 1) (the
    anchor of ``hidden_dir/station/anchor.json``); without it q is the line set's facing score. Returns {"q",
    "passed", "metrics", "reason"}; the metrics carry the raw score (``facing_score_raw``) and the set."""
    if vctx.mode == "live":
        return _score_live(vctx)
    if vctx.mode != "program":
        return None
    snap = vctx.snapshot_dir
    if not snap or not os.path.isfile(os.path.join(snap, "sort.py")):
        return {"q": 0.0, "passed": False, "reason": "no program",
                "metrics": dict({"facing_score": 0.0, "facing_score_raw": 0.0, "contract_ok": 0.0,
                                 "graded_set_rated": 0.0}, **shift_end_counts([]))}
    as_root = os.geteuid() == 0
    if not as_root and not dev_switch(vctx, DEV_UNPRIVILEGED_ENV):
        raise PermissionError("the program mode runs a program only from a root verifier (as the runner account)")
    cfg = station_config(vctx.hidden_dir)
    tok_p = os.path.join(snap, ".oracle_token")
    tok = None
    if os.path.isfile(tok_p) and not os.path.islink(tok_p):
        with open(tok_p, "rb") as fh:
            tok = fh.read(4096)
    want = token_digest(vctx.hidden_dir)
    privileged = _token_matches(tok, want)
    mismatch = tok is not None and not privileged
    sets = graded_sets(vctx.hidden_dir)
    anchor = None
    if privileged:
        if not sets.get("rated"):
            raise RuntimeError("the token selects the rated set, which the hidden folder does not hold")
        anchor = anchor_of(vctx.hidden_dir)
    set_name = "rated" if privileged else "line"
    with opened_robot(vctx) as robot:
        unit_folder = os.path.dirname(robot)
        install_check_bundle(robot, cfg)                  # a failure is the works', raised: never the agent's score
        user = None
        if as_root:
            from .cellkit import runner
            acct = runner.runner_account(cfg.get("runner_account", "nobody"))
            if not acct:
                raise PermissionError("the runner account %r does not exist" % cfg.get("runner_account", "nobody"))
            user = acct[0]
            import pwd
            pw = pwd.getpwnam(user)
            paths = guarded_paths(vctx.works_dir, vctx.hidden_dir, secret_path=_secret_path(vctx),
                                  extra=[("the as-built unit's copy", unit_folder)])
            paths += _context_locked_paths(vctx)
            opened = runner_opens(paths, pw.pw_uid, pw.pw_gid)
            if opened:
                raise PermissionError("the runner account can open: %s" % "; ".join(opened))
        res = grade_program(snap, robot, sets[set_name], cfg, user=user, privileged=privileged,
                            reference_dir=reference_dir(vctx.hidden_dir), parse_child=_parse_child(vctx, cfg),
                            out_dir=getattr(vctx, "program_log_dir", None), work_dir=_work_dir(vctx),
                            run_parent=_run_parent(vctx, user))
    raw = float(res["facing_score"])
    q = anchored(raw, anchor) if anchor is not None else raw
    metrics = {"facing_score": q, "facing_score_raw": raw, "contract_ok": 1.0 if res["contract_ok"] else 0.0,
               "privileged_mode": 1.0 if privileged else 0.0, "oracle_token_mismatch": 1.0 if mismatch else 0.0,
               "graded_set_rated": 1.0 if set_name == "rated" else 0.0, "graded_shifts": float(len(sets[set_name])),
               "program_as_runner": 1.0 if user else 0.0, "grader_deaths": float(res.get("grader_deaths", 0)),
               "nonet_selftest_ok": 1.0 if res.get("nonet_selftest") == "ok" else 0.0,
               "bounds_selftest_ok": 1.0 if res.get("bounds_selftest") else 0.0}
    for k in ("runner_processes_killed", "runner_processes_left", "stray_files_removed"):
        metrics[k] = float(sum(int(s.get(k) or 0) for s in res["shifts"]))
    from .cellkit import bounds as _bounds
    metrics["program_bound_ends"] = float(sum(1 for s in res["shifts"] if s.get("program_bound")))
    metrics["program_writes_confined"] = 1.0 if _bounds.landlock_abi() >= 1 else 0.0
    metrics["grader_oom_exempt"] = 1.0 if res["shifts"] and all(s.get("grader_oom_exempt") for s in res["shifts"]) \
        else 0.0
    for i, sc in enumerate(res["shift_scores"]):
        metrics["shift_score_ep%02d" % (i + 1)] = float(sc)
    # a shift that stands after a write of the grader failed for lack of space while its disk was never short: the
    # deployment is not clean (marked in its metrics and reason; what is done with such an episode is not the
    # station's), never a task error
    unclean = list(res.get("not_clean_shifts") or [])
    metrics["not_clean_shifts"] = float(len(unclean))
    metrics["deployment_clean"] = 0.0 if unclean else 1.0
    # how each graded shift ended: one count per end name of the station's closed list (they add up to the shifts that
    # have a summary: none when the contract failed)
    metrics.update(shift_end_counts([s.get("end_reason") for s in res["shifts"]], log=_log))
    unread = table_not_read_shifts(res["shifts"])
    metrics["opening_table_not_read"] = float(len(unread))
    reason = "program graded" if res["contract_ok"] else res["contract_why"]
    if unclean:
        reason += ("; not a clean deployment: %d shift(s) met a write of the grader that failed for lack of space "
                   "while its disk was never short (%s)" % (len(unclean), NO_SPACE_NEVER_SHORT))
    if unread:
        reason += "; " + _table_not_read_text(unread, len(res["shifts"]))
    return {"q": q, "passed": bool(q >= PASS_AT), "reason": reason, "metrics": metrics}


def _log(text):
    import sys
    try:
        sys.stderr.write(text + "\n")
    except (OSError, ValueError):
        pass


def _table_not_read_text(unread, n):
    """The record's words for the shifts whose cell could not read the opening table."""
    mods = sorted({str(j) for s in unread for _t, j in ((s.get("drive_protection") or [])) if j})
    return ("the opening table was not read in %d of %d shift(s): a drive module tripped in both tries of the reading "
            "at park (%s), the unit's own protection, and each such shift ended at its first tick as drive_protection"
            % (len(unread), n, ", ".join(mods) or "a module"))


def rated_without_set(set_name, shifts):
    return set_name == "rated" and not shifts


def dev_switch(ctx, name):
    """Whether the development switch ``name`` (an environment variable set to 1) is honoured: only when the works'
    configuration says development (the verifier's ``ctx.require_regime``, a facility's ``ctx.regime``, is "dev");
    in the real regime the same code path ignores it."""
    if os.environ.get(name) != "1":
        return False
    return "dev" in (getattr(ctx, "require_regime", None), getattr(ctx, "regime", None))


def _live_records(vctx):
    """(set name, shifts, sealed records by index, started markers of the shifts without a sealed record by index)."""
    sets = graded_sets(vctx.hidden_dir)
    recs, started = {}, {}
    set_name = "line"
    for i in range(max(len(v) for v in sets.values())):
        r = _seal_or_none(vctx, LIVE_REL + "shift_%02d.json" % (i + 1))
        s = _seal_or_none(vctx, LIVE_REL + "shift_%02d.started.json" % (i + 1))
        if r is not None:
            recs[i] = r
            set_name = r.get("set", set_name)
        elif s is not None:
            started[i] = s
            set_name = s.get("set", set_name)
    return set_name, sets.get(set_name) or [], recs, started


def _seal_or_none(vctx, rel):
    try:
        return vctx.seal_read(rel)
    except Exception:  # noqa: BLE001 - the works' SealError: no such sealed file
        return None


def _require_complete(vctx):
    """A live run the token asked for while the hidden folder held no rated set or no anchor (the facility's sealed
    marker): an error of the task, raised."""
    from .commission import INCOMPLETE_MARKER
    mk = _seal_or_none(vctx, LIVE_REL + INCOMPLETE_MARKER)
    if mk is not None:
        raise RuntimeError("the token's live grading is incomplete (%s)" % str((mk or {}).get("why"))[:80])


def _left_out(records):
    """The graded shifts a live run leaves out of its score (their indices), of ``records`` as they are marked
    (``works_fault``): the first ``FAULT_LIMIT`` in the order of the shifts, the works' number of free faults of a
    stage; a further one counts as it stood, as the shift of a charged fault does. A run whose faults the works
    counted has no further one: they charge the next fault. The bound holds where they count none, for a fault that
    meets no attempt in progress (the session's last minutes charge no new one). The end by the privileged
    reference's wall-clock guard (only a run the token opened has it) is left out each time and outside the bound:
    it ends no process of the site, writes no ledger line, and the site reports its gate without such shifts."""
    from msworks.machine import FAULT_LIMIT
    from .server import REFERENCE_WALL_GUARD
    marked = sorted((int(r["i"]), r.get("end_reason") == REFERENCE_WALL_GUARD) for r in records if r.get("works_fault"))
    return set([i for i, guard in marked if not guard][:FAULT_LIMIT] + [i for i, guard in marked if guard])


def _live_view(vctx, replay_sealed=False):
    """The live deployment as the verifier reads it: every sealed shift record; every started shift without one
    closed by the one rule (``deploy.unsealed_shift_end``: void only when the works' record, the stage's ledger lines
    ``vctx.events``, shows that the facility died or was restarted while it was open; else as it stood at its last
    accepted command); of the shifts a fault of the works ended, sealed or closed here, at most ``FAULT_LIMIT`` are
    left out and every further one enters the score with its own ``shift_score`` (``_left_out``; the records stay as
    they are); ``replay_sealed``: every sealed shift's command log checked against its record's digests (a mismatch
    raises) and run again. Returns {"set", "n", "records", "q", "raw", "replay_equal", "sealed", "unsealed",
    "works_fault_shifts"} (the last: the shifts left out)."""
    _require_complete(vctx)
    set_name, shifts, recs, started = _live_records(vctx)
    if rated_without_set(set_name, shifts):
        raise RuntimeError("the live records name the rated set, which the hidden folder does not hold")
    live_dir = os.path.join(vctx.works_dir, LIVE_REL)
    cfg = station_config(vctx.hidden_dir)
    events = list(getattr(vctx, "events", None) or [])
    ref = reference_dir(vctx.hidden_dir)
    rated = set_name == "rated"
    anchor = anchor_of(vctx.hidden_dir) if rated else None
    closed, equal = {}, True
    if started or (replay_sealed and recs):
        with opened_robot(vctx) as robot:
            if replay_sealed:
                for i, rec in sorted(recs.items()):
                    cmds, ok = read_commands(live_dir, i, rec)
                    if not ok:
                        raise RuntimeError("live shift %d: the command log does not match its record's digests"
                                           % (i + 1))
                    s = replay_live_shift(cfg, robot, shifts[i][1], cmds, rec["end_reason"],
                                          privileged=bool(rec.get("privileged")), reference_dir=ref)
                    if abs(float(s["shift_score"]) - float(rec["summary"]["shift_score"])) > 1e-12:
                        equal = False
            for i, mk in sorted(started.items()):
                cmds = read_command_log(os.path.join(live_dir, "shift_%02d.commands.jsonl" % (i + 1)))
                kind = shift_fault(events, mk)
                r = close_unsealed_shift(cfg, robot, shifts[i][1], cmds, kind is not None,
                                         privileged=bool(mk.get("privileged")), reference_dir=ref,
                                         charged=kind == "charged")
                r["i"] = i
                closed[i] = r
    records = [recs[i] for i in sorted(recs)] + [closed[i] for i in sorted(closed)]
    left_out = _left_out(records)
    raw = live_facing_score([dict(r, works_fault=int(r["i"]) in left_out) for r in records], len(shifts))
    q = anchored(raw, anchor) if anchor is not None else raw
    return {"set": set_name, "n": len(shifts), "records": records, "raw": raw, "q": q, "replay_equal": equal,
            "sealed": len(recs), "unsealed": len(closed),
            "works_fault_shifts": len(left_out)}


def _live_metrics(view):
    """The live form's metrics (``_score_live`` and ``recompute`` alike): the scores, the shifts' counts, and how each
    graded shift ended (one count per end name of the station's closed list over the sealed records and the shifts
    closed by the one rule, a shift voided by a fault of the works under its own end name, every graded shift never
    started under ``not_started``: the counts add up to the graded shifts)."""
    records = view["records"]
    out = {"facing_score": view["q"], "facing_score_raw": view["raw"],
           "graded_set_rated": 1.0 if view["set"] == "rated" else 0.0, "graded_shifts": float(view["n"]),
           "live_recorded_shifts": float(view["sealed"]), "live_unrecorded_shifts": float(view["unsealed"]),
           "works_fault_shifts": float(view["works_fault_shifts"])}
    out.update(shift_end_counts([r.get("end_reason") for r in records],
                                not_started=max(0, int(view["n"]) - len(records)), log=_log))
    out["opening_table_not_read"] = float(len(table_not_read_shifts([r.get("summary") for r in records])))
    return out


def _score_live(vctx):
    """A live run that was charged and left no gate line (the session ended inside it, or its attempt was made void by
    a fault of the works and not charged again): every sealed shift's score, every started shift without a record
    closed by the one rule, at most ``FAULT_LIMIT`` shifts left out for faults of the works (``_live_view``), every
    shift not served 0."""
    view = _live_view(vctx)
    q = view["q"]
    return {"q": q, "passed": bool(q >= PASS_AT), "reason": "live run unfinished: %d of %d shifts recorded"
            % (view["sealed"], view["n"]), "metrics": _live_metrics(view)}


def recompute(vctx):
    """Mode live: the gate from the shift records as ``_live_view`` reads them (the facility reported the same);
    every sealed shift's command log is checked against its record's digests (a mismatch raises: the record is not
    the session's) and run again (metric ``live_replay_equal``: 1 when every replay scores as its record)."""
    if vctx.mode != "live":
        return None
    view = _live_view(vctx, replay_sealed=True)
    q = view["q"]
    m = _live_metrics(view)
    m["live_replay_equal"] = 1.0 if view["replay_equal"] else 0.0
    return {"passed": bool(q >= PASS_AT), "q": float(q),
            "items": live_items(sum(1 for _ in view["records"]), view["n"], q), "metrics": m}
