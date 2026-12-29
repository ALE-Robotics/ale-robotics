"""The service's configuration: one JSON file (format ms-works-config/1).

Keys (defaults in DEFAULTS):
  format, task                 "ms-works-config/1"; the task's name (one constant, read by everything)
  session_s                    the agent's session budget, seconds (the service's own clock)
  close_margin_s               no submit, no kit order, no mode declaration and no start of a run on a facility in the last
                               close_margin_s of the session
  gate_end_margin_s            a submit that runs a gate is refused unless the gate's wall limit plus this margin fits
                               before the session's end (status() shows each stage's gate_limit_s and submit_until_s)
  live_min_left_s              a live deployment needs at least this much session time left at its declaration
  stages                       the stage table (module machine: n, key, title, module, feedback, attempts,
                               max_passes, charge, facility, charge_next_on_pass, deployment, pass_at; for a stage
                               charged by kits also modes ["live"] (each kit's run is recorded when the engineer
                               starts it on the facility) and practice {facility, kits, sim_s, frames, run_sim_s,
                               run_frames})
  facilities                   [{name, socket, module, stages[, practice]}]; `practice: true` marks a practice
                               facility: it serves the one stage whose practice names it, gates nothing, and its
                               faults, deaths and failed starts count nothing of that stage
  accounts                     {service, agent, child}: the service's account, the agent's, the parser children's
  paths                        run_dir, state_dir, hidden_copy, child_root, snap_work, handin, works (absolute);
                               secret_file, hidden_dir (relative to the configuration's folder, or absolute)
  python                       the interpreter for facilities and children (null: the service's own)
  plugin_path                  folders put on sys.path before plugins are imported (relative to the configuration)
  child_programs               the programs a parser child may exec (absolute paths; null entry: `python`)
  assets                       the works' asset folders a parser child may open by name: {key: folder} (absolute, or
                               relative to the configuration's folder; never rerooted by --dev-root); a declaration
                               names a file of one as {"asset": key, "path": rel}. Each must be readable by the
                               parser account by name (the install contract); the verifier gives that account a
                               named read entry on each, as on the package roots
  child_env                    the children's environment beyond PATH, HOME, TMPDIR, LANG (it reaches the worker's own
                               environment and every facility process too); the numeric pins (module numeric) are
                               added to it and it may not change them
  score                        deployment_weight (0.5) and q_tolerance: a re-computation agrees with the ledger when
                               its q lies within q_tolerance (0.02) of the ledger's (then the ledger's verdict stands)
  child_limits                 nofile, fsize_bytes, nproc, out_max_bytes (the ceiling of a gate's out_bytes),
                               out_max_files, max_mem_bytes, max_timeout_s (the ceiling of the wall guard), cpu_s
                               (the CPU limit of a child whose gate states none; it does not follow the wall guard)
  child_write_confinement      "best_effort" (a Landlock rule set confines a child's writes to its job folder where
                               the kernel offers Landlock), "required" (a child is not run without it) or "off"
                               (development regime only)
  freeze_caps                  max_bytes, max_files, max_entries, max_depth of a hand-in
  stage_budget_bytes           per stage: the archives of the hand-ins the record keeps for it (a submit beyond it is
                               refused, uncharged); a stage's `budget_bytes` overrides it. `snapshot_budget_bytes` is
                               read as the same per-stage value (its earlier meaning, one budget for all stages, is gone)
  gate_timeout_s               the wall limit of one run_gate (GATE["timeout_s"] overrides it); past it the attempt is
                               void (a fault of the works) and the worker restarts
  hook_timeout_s               the wall limit of one on_open / on_kit job
  hook_reply_wait_s            how long a request that started hook jobs waits for them before it replies
  facility_max_starts          starts of one facility process that end before its plugin is ready (start() did not
                               return); at this number the facility is `facility_unavailable`: before the session's
                               first request the chain closes (works_fault); after it, a fault of the stage it serves
                               (free twice, then charged), and the count starts again
  facility_quiet_deaths        deaths in a row of a facility process after it was ready and before it received any
                               agent's request; at this number `facility_unavailable` as above. A facility that
                               dies after it received a request is started again without limit (paced); its death is
                               a fault only when an attempt or kit of its stages was running
  session_grace_s              after session_s a facility may still report the run it ended (session_end)
  delivery_timeout_s           the wall limit of one delivery into the agent's home
  delivery_retry_s             how often a failed delivery is tried again (at most 5 tries; redeliver(stage) any time)
  handin_access                "parser_only" (agent files are read by parser children only; always so in the real
                               regime) or "shared" (development regime only: gates may read the frozen hand-in in
                               the worker)
  line_cap                     the longest request line, bytes
  max_connections              concurrent connections to works.sock
  max_restarts                 worker restarts in a row the supervisor allows for workers that die before they served
                               a request (beyond it the service ends for good); a worker that served one is
                               restarted without limit (paced)
  start_timeout_s              how long the starter waits for the service to serve

In the development regime (`--dev-root R`, no root needed) every absolute path of `paths` is taken under R and the
three accounts are the current one.
"""

import hashlib
import json
import math
import os
import re

from . import CONFIG_FORMAT
from .canon import loads_strict
from .machine import load_table

__all__ = ["ConfigError", "load_config", "DEFAULTS", "check_episode_id"]

DEFAULTS = {
    "session_s": 86400.0, "close_margin_s": 900.0, "gate_end_margin_s": 300.0, "live_min_left_s": 10800.0,
    "facilities": [], "python": None, "plugin_path": [], "child_programs": [None], "child_env": {}, "assets": {},
    "child_limits": {"nofile": 256, "fsize_bytes": 1 << 30, "nproc": 64, "out_max_bytes": 256 << 20,
                     "out_max_files": 5000, "max_mem_bytes": 16 << 30, "max_timeout_s": 3600.0, "cpu_s": 600},
    "freeze_caps": {"max_bytes": 400 << 20, "max_files": 5000, "max_entries": 20000, "max_depth": 16},
    "line_cap": 1 << 20, "max_connections": 16, "max_restarts": 10, "start_timeout_s": 900.0,
    "gate_timeout_s": 7200.0, "hook_timeout_s": 3600.0, "facility_max_starts": 12, "facility_quiet_deaths": 5,
    "session_grace_s": 60.0,
    "delivery_timeout_s": 600.0, "handin_access": "parser_only", "hook_reply_wait_s": 5.0, "delivery_retry_s": 30.0,
    "accounts": {"service": "msworks", "agent": "user", "child": "msparse"},
    "requests_log_cap": 32 << 20, "max_log_bytes": 16 << 20,
    "score": {"deployment_weight": 0.5, "q_tolerance": 0.02},
    "stage_budget_bytes": 4 << 30, "snapshot_budget_bytes": None, "child_write_confinement": "best_effort",
}
REQUIRED = ("format", "task", "stages", "paths")
PATH_ABS = ("run_dir", "state_dir", "hidden_copy", "child_root", "snap_work", "handin", "works")
PATH_REL = ("secret_file", "hidden_dir")


_ASSET_KEY = re.compile(r"\A[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}\Z")


class ConfigError(ValueError):
    pass


def _reroot(root, p):
    return os.path.normpath(os.path.join(root, p.lstrip("/")))


def load_config(path, dev_root=None):
    path = os.path.abspath(path)
    with open(path, "rb") as fh:
        data = fh.read(4 << 20)
    try:
        raw = loads_strict(data)
    except ValueError as exc:
        raise ConfigError("the configuration is not JSON (%s)" % exc)
    if not isinstance(raw, dict):
        raise ConfigError("the configuration is an object")
    missing = [k for k in REQUIRED if k not in raw]
    unknown = set(raw) - set(REQUIRED) - set(DEFAULTS)
    if missing or unknown:
        raise ConfigError("configuration keys: missing %s, unknown %s" % (missing, sorted(unknown)))
    if raw["format"] != CONFIG_FORMAT:
        raise ConfigError("the configuration's format is %s" % CONFIG_FORMAT)
    cfg = json.loads(json.dumps(DEFAULTS))
    for k, v in raw.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict) and k not in ("paths",):
            cfg[k].update(v)
        else:
            cfg[k] = v
    cfg["config_path"] = path
    cfg["config_sha256"] = hashlib.sha256(data).hexdigest()
    base = os.path.dirname(path)
    if not isinstance(cfg["task"], str) or not cfg["task"]:
        raise ConfigError("task is the task's name")
    try:
        cfg["table"] = load_table(cfg["stages"])
    except ValueError as exc:
        raise ConfigError(str(exc))
    for k in ("session_s", "close_margin_s", "live_min_left_s", "gate_end_margin_s"):
        cfg[k] = float(cfg[k])
        if not math.isfinite(cfg[k]) or cfg[k] < 0:
            raise ConfigError("%s is a non-negative number" % k)
    if cfg["close_margin_s"] >= cfg["session_s"]:
        raise ConfigError("close_margin_s is shorter than the session")
    if cfg["snapshot_budget_bytes"] is not None:
        cfg["stage_budget_bytes"] = cfg["snapshot_budget_bytes"]
    for k in ("stage_budget_bytes", "facility_max_starts", "facility_quiet_deaths", "max_restarts"):
        if isinstance(cfg[k], bool) or not isinstance(cfg[k], int) or cfg[k] < 1:
            raise ConfigError("%s is a positive integer" % k)
    for k in ("gate_timeout_s", "hook_timeout_s", "session_grace_s", "delivery_timeout_s", "hook_reply_wait_s",
              "delivery_retry_s"):
        cfg[k] = float(cfg[k])
        if not math.isfinite(cfg[k]) or cfg[k] <= 0:
            raise ConfigError("%s is a positive number" % k)
    if not isinstance(cfg["child_env"], dict):
        raise ConfigError("child_env maps names to values")
    from .numeric import check_child_env
    bad = check_child_env(cfg["child_env"])
    if bad:
        raise ConfigError("child_env may not change the works' numeric pins: %s" % ", ".join(
            "%s=%s (pinned %s)" % b for b in bad))
    tol = cfg["score"].get("q_tolerance")
    if isinstance(tol, bool) or not isinstance(tol, (int, float)) or not 0 <= float(tol) <= 0.1:
        raise ConfigError("score.q_tolerance is a number in [0, 0.1]")
    if cfg["child_write_confinement"] not in ("best_effort", "required", "off"):
        raise ConfigError("child_write_confinement is best_effort, required or off")
    if cfg["handin_access"] not in ("parser_only", "shared"):
        raise ConfigError("handin_access is parser_only or shared")
    paths = dict(cfg["paths"])
    for k in PATH_ABS:
        p = paths.get(k)
        if not isinstance(p, str) or not os.path.isabs(p):
            raise ConfigError("paths.%s is an absolute path" % k)
        if os.path.dirname(p.rstrip("/")) in ("/", "/tmp", "/var/tmp", "/dev/shm") and k in ("run_dir", "state_dir"):
            raise ConfigError("paths.%s lives in its own folder under a root-owned parent" % k)
        paths[k] = _reroot(dev_root, p) if dev_root else os.path.normpath(p)
    for k in PATH_REL:
        p = paths.get(k)
        if not isinstance(p, str) or not p:
            raise ConfigError("paths.%s is a path" % k)
        paths[k] = os.path.normpath(os.path.join(base, p))
    cfg["paths"] = paths
    cfg["plugin_path"] = [os.path.normpath(os.path.join(base, p)) for p in cfg["plugin_path"]]
    if not isinstance(cfg["assets"], dict):
        raise ConfigError("assets maps keys to folders")
    assets = {}
    for k, v in cfg["assets"].items():
        if not isinstance(k, str) or not _ASSET_KEY.match(k) or not isinstance(v, str) or not v:
            raise ConfigError("assets: a key of letters, digits and _.- and a folder (%r)" % (k,))
        assets[k] = os.path.normpath(os.path.join(base, v))
    cfg["assets"] = assets
    keys = {s["key"] for s in cfg["table"]}
    fac_names = set()
    practice_facs = set()
    for f in cfg["facilities"]:
        if not isinstance(f, dict) or not {"name", "socket", "module", "stages"} <= set(f) or \
                set(f) - {"name", "socket", "module", "stages", "practice"}:
            raise ConfigError("a facility is {name, socket, module, stages[, practice]}")
        if not isinstance(f.get("practice", False), bool):
            raise ConfigError("facility %r: practice is true or false" % f.get("name"))
        if f["name"] in fac_names or "/" in f["socket"] or not f["socket"].endswith(".sock"):
            raise ConfigError("facility %r: a unique name and a socket file name" % f.get("name"))
        fac_names.add(f["name"])
        if f.get("practice"):
            practice_facs.add(f["name"])
        for n in f["stages"]:
            if not isinstance(n, int) or not 1 <= n <= len(cfg["table"]):
                raise ConfigError("facility %s: an unknown stage %r" % (f["name"], n))
    for s in cfg["table"]:
        if s["facility"] is not None and s["facility"] not in fac_names:
            raise ConfigError("stage %s names an unknown facility %s" % (s["key"], s["facility"]))
        if s["facility"] in practice_facs:
            raise ConfigError("stage %s: a practice facility gates no stage" % s["key"])
        pr = s.get("practice")
        if pr is not None:
            f = next((x for x in cfg["facilities"] if x["name"] == pr["facility"]), None)
            if f is None or not f.get("practice") or f["stages"] != [s["n"]]:
                raise ConfigError("stage %s: practice.facility is a practice facility that serves this stage only"
                                  % s["key"])
        for m in [s["module"]] + list(s["hooks"]):
            if isinstance(m, str) and m.startswith("MISSING:"):
                raise ConfigError("stage %s: the module %s is not built yet (a placeholder of the configuration)"
                                  % (s["key"], m[len("MISSING:"):]))
    for name in practice_facs:
        if not any((s.get("practice") or {}).get("facility") == name for s in cfg["table"]):
            raise ConfigError("the practice facility %s is named by no stage's practice" % name)
    for f in cfg["facilities"]:
        if isinstance(f["module"], str) and f["module"].startswith("MISSING:"):
            raise ConfigError("facility %s: the module %s is not built yet (a placeholder of the configuration)"
                              % (f["name"], f["module"][len("MISSING:"):]))
    del keys
    if dev_root:
        cfg["regime"] = "dev"
        cfg["dev_root"] = os.path.abspath(dev_root)
    else:
        cfg["regime"] = "real"
        if cfg["handin_access"] != "parser_only":
            raise ConfigError("the real regime reads agent files in parser children only (handin_access)")
        if cfg["child_write_confinement"] == "off":
            raise ConfigError("the real regime confines the children's writes where the kernel can "
                              "(child_write_confinement best_effort or required)")
    cfg["episode_id"] = None
    return cfg


def check_episode_id(value):
    """The episode id the engine gave the setup (letters, digits and ._:- only, at most 128), or None."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or len(value) > 128 or not all(c.isalnum() or c in "._:-" for c in value):
        raise ConfigError("the episode id is letters, digits and ._:- (at most 128)")
    return value
