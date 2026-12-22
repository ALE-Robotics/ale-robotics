"""Write the works service's configuration (ms-works-config/1) of the task from a small table of module names.

    python -I -B make_config.py --out <setup folder>/works.json --plugin-root <folder> [--plugin-root ...]
        [--module 6=<pkg.module>] [--facility bench=<pkg.module>] [--hook 3=<pkg.module>] [--child-env K=V]
        [--python <interpreter>] [--check-import] [--allow-missing] [--strict]
        [--practice-sim-s <seconds>] [--practice-frames <frames>] [--stage03-plain]

Each stage's gate module and each facility's module is looked up under the plugin roots (a file `<root>/<a>/<b>.py`
for `a.b`) and its GATE / FACILITY declaration is read from the source (without importing it): the stage number and
key must match the stage table. A module that is not there is written as a placeholder `MISSING:<name>` (the service
refuses to start on it, naming it) and the generator exits 2 unless --allow-missing. --check-import also imports every
module and runs the works' own loaders on it (as the service does): a module that is there but does not load is a
problem with its reason. --strict implies --check-import, and such an import problem exits 2 even under
--allow-missing (a placeholder still follows --allow-missing).

The stage table carries the task's numbers: reviews of 01 and 02 capped at 40 each, at most 3 released designs, 3
kits, 3 attempts of 04, 05 and 06, one deployment (pass mark 0.5 for the progress record), a 24-hour session.
Stage 03 records each kit's run (`modes ["live"]`: the cell writes the kit's line through run_begin when the
engineer starts the kit) and has practice (24 practice kits, 10,800 simulated seconds and 5,400 frames in all, each
run at most 1,800 s and 900 frames) on the practice cell (practice.sock). --stage03-plain writes stage 03 without
recorded runs and without practice (for a cell that does not call run_begin: a kit counts as made).
--practice-sim-s and --practice-frames set the practice allowance's simulated seconds and frames in all (the
integration build computes them from the cell's measured pace); each is refused below one run's cap, a non-finite
value is refused, and either is refused with --stage03-plain. The count of practice kits and a run's cap stay the
table's.
"""

import argparse
import ast
import json
import math
import os
import sys

try:
    from .numeric import PINS
except ImportError:                                   # run as a script: the package's parent on the path
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from msworks.numeric import PINS

TASK_NAME = "dual_arm_parcel_sorting_platform_multi_stage_workflow"
MISSING = "MISSING:"
SESSION = {"session_s": 86400, "close_margin_s": 900, "live_min_left_s": 10800}     # the 24-hour session and its windows

STAGES = [
    {"n": 1, "key": "requirements", "title": "Requirements and actuator sizing", "feedback": "published",
     "attempts": 40, "charge": "submit"},
    {"n": 2, "key": "hardware-design", "title": "Hardware design release", "feedback": "published",
     "attempts": 40, "max_passes": 3, "charge": "submit", "charge_next_on_pass": True},
    {"n": 3, "key": "assembly", "title": "Assembly of the kit", "feedback": "hidden", "attempts": 3,
     "charge": "kit", "facility": "cell", "modes": ["live"],
     "practice": {"facility": "practice", "kits": 24, "sim_s": 10800.0, "frames": 5400, "run_sim_s": 1800.0,
                  "run_frames": 900}},
    {"n": 4, "key": "robot-description", "title": "Robot description", "feedback": "hidden", "attempts": 3,
     "charge": "submit", "facility": "bench"},
    {"n": 5, "key": "control", "title": "Controller", "feedback": "hidden", "attempts": 3, "charge": "facility",
     "facility": "bench"},
    {"n": 6, "key": "environment", "title": "Simulation twin of the station", "feedback": "hidden", "attempts": 3,
     "charge": "submit"},
    {"n": 7, "key": "behavior", "title": "Deployment at the station", "feedback": "hidden", "attempts": 1,
     "charge": "mode", "facility": "site", "deployment": True, "pass_at": 0.5},
]
MODULES = {1: "mskit.review01", 2: "mskit.review02", 3: "mscell.gate03", 4: "msplant.gate04",
           5: "msplant.gate05", 6: "mstwin.gate06", 7: "msstation.gate07"}
PRACTICE_FACILITY = {"name": "practice", "socket": "practice.sock", "module": "mscell.practice", "stages": [3],
                     "practice": True}
FACILITIES = [{"name": "cell", "socket": "cell.sock", "module": "mscell.gate03", "stages": [3]},
              {"name": "bench", "socket": "bench.sock", "module": "msplant.facility", "stages": [4, 5]},
              {"name": "site", "socket": "site.sock", "module": "msstation.gate07", "stages": [7]},
              PRACTICE_FACILITY]
PRACTICE = STAGES[2]["practice"]                      # the practice allowance (stage 03's table entry)
# what --stage03-plain leaves out: stage 03's recorded runs and practice, and the practice cell
PLAIN_STAGE03_KEYS = ("modes", "practice")


def plain_stages(stages=None):
    """The stage table without stage 03's recorded runs and practice (a cell that does not call run_begin)."""
    out = []
    for s in (stages if stages is not None else STAGES):
        s = dict(s)
        if s["n"] == 3:
            for k in PLAIN_STAGE03_KEYS:
                s.pop(k, None)
        out.append(s)
    return out
PATHS = {"run_dir": "/run/msworks", "state_dir": "/var/lib/msworks", "hidden_copy": "/var/lib/msworks-hidden",
         "child_root": "/var/lib/msworks-child", "snap_work": "/var/lib/msworks-work",
         "handin": "/home/user/handin", "works": "/home/user/works"}
# the works' processes and children: the numeric pins (module numeric: the BLAS kernel and its cache size, the array
# library's dispatch below AVX-512, one thread per pool, two allocator arenas)
CHILD_ENV = dict({"PYTHONDONTWRITEBYTECODE": "1"}, **PINS)


def find_module(name, roots):
    """The source file of module `name` under one of `roots`, or None."""
    parts = name.split(".")
    for r in roots:
        for cand in (os.path.join(r, *parts) + ".py", os.path.join(r, *parts, "__init__.py")):
            if os.path.isfile(cand):
                return cand
    return None


def _literal_dict(node):
    out = {}
    if isinstance(node, ast.Dict):
        for k, v in zip(node.keys, node.values):
            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                try:
                    out[k.value] = ast.literal_eval(v)
                except ValueError:
                    out[k.value] = "<expression>"
    return out


def declaration(path, name, roots, pkg, depth=0):
    """The literal parts of `name` (GATE or FACILITY) in a module's source, following one `from .x import NAME`."""
    with open(path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return _literal_dict(node.value) or {"<expression>": True}
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Tuple) and any(isinstance(e, ast.Name) and
                                                                                 e.id == name for e in t.elts)
                                                for t in node.targets):
            return {"<expression>": True}             # FACILITY, start = make(...): checked by --check-import
        if isinstance(node, ast.ImportFrom) and any(a.name == name and a.asname is None for a in node.names) \
                and depth < 2:
            mod = node.module or ""
            full = (pkg + "." + mod) if node.level == 1 else mod
            src = find_module(full, roots)
            if src:
                return declaration(src, name, roots, full.rsplit(".", 1)[0], depth + 1)
            return {"<imported>": full}
    return None


def practice_allowance(sim_s=None, frames=None, stage03_plain=False):
    """Stage 03's practice entry with the allowance's simulated seconds and frames in all (None: the table's), or
    raises ValueError: a value below one run's cap (run_sim_s, run_frames), a value that is not finite, a number of
    frames that is not a whole number, either one with stage03_plain. The kits' count and the run's cap stay."""
    pr = dict(PRACTICE)
    if stage03_plain and (sim_s is not None or frames is not None):
        raise ValueError("the practice allowance is not set with --stage03-plain (it has no practice)")
    if sim_s is not None:
        if isinstance(sim_s, bool) or not isinstance(sim_s, (int, float)) or not math.isfinite(float(sim_s)) \
                or float(sim_s) < pr["run_sim_s"]:
            raise ValueError("--practice-sim-s is a finite number of simulated seconds, at least one run's cap "
                             "(%g s)" % pr["run_sim_s"])
        pr["sim_s"] = float(sim_s)
    if frames is not None:
        if isinstance(frames, bool) or not isinstance(frames, (int, float)) or not math.isfinite(float(frames)) \
                or float(frames) != int(frames) or int(frames) < pr["run_frames"]:
            raise ValueError("--practice-frames is a whole number of frames, at least one run's cap (%d)"
                             % pr["run_frames"])
        pr["frames"] = int(frames)
    return pr


def build(roots, modules=None, facilities=None, hooks=None, child_env=None, python=None, task=TASK_NAME,
          secret_file="secret.hex", hidden_dir="hidden", plugin_path=None, assets=None, stage03_plain=False,
          practice_sim_s=None, practice_frames=None):
    """(configuration, problems): the configuration with a placeholder for every module that is not there.
    `assets`: the works' asset folders {key: folder} (the configuration's `assets`). `stage03_plain`: stage 03 without
    its recorded runs and practice, and no practice cell (plain_stages); without it the task's table (STAGES).
    `practice_sim_s`, `practice_frames`: the practice allowance (practice_allowance; ValueError when refused)."""
    problems = []
    mods = dict(MODULES)
    mods.update(modules or {})
    allowance = practice_allowance(practice_sim_s, practice_frames, stage03_plain)
    stages = []
    for s in (plain_stages() if stage03_plain else STAGES):
        s = json.loads(json.dumps(s))
        if s.get("practice"):
            s["practice"] = dict(allowance)
        name = mods.get(s["n"])
        src = find_module(name, roots) if name else None
        if src is None:
            problems.append("stage %d (%s): the gate module %s is not under the plugin roots" % (s["n"], s["key"], name))
            s["module"] = MISSING + str(name)
        else:
            g = declaration(src, "GATE", roots, name.rsplit(".", 1)[0])
            if not g:
                problems.append("stage %d: %s declares no GATE" % (s["n"], name))
            elif g.get("stage") not in (s["n"], None) or g.get("key") not in (s["key"], None):
                problems.append("stage %d: %s declares GATE stage %r key %r" % (s["n"], name, g.get("stage"),
                                                                                g.get("key")))
            s["module"] = name
            if g and s.get("charge", "submit") == "submit" and not g.get("timeout_s"):
                problems.append("stage %d: %s states no GATE['timeout_s'] (a gate the works run on a submit states "
                                "its own wall limit)" % (s["n"], name))
            if s.get("deployment") and g and not g.get("required"):
                print("note: stage %d (%s): %s lists no GATE['required'] (a program hand-in is then frozen whatever "
                      "it holds)" % (s["n"], s["key"], name), file=sys.stderr)
        if hooks and s["n"] in hooks:
            s["hooks"] = list(hooks[s["n"]])
            for h in s["hooks"]:
                if find_module(h, roots) is None:
                    problems.append("stage %d: the hook module %s is not under the plugin roots" % (s["n"], h))
        stages.append(s)
    facs = []
    for f in [x for x in FACILITIES if not (stage03_plain and x.get("practice"))]:
        f = dict(f)
        f["module"] = (facilities or {}).get(f["name"], f["module"])
        src = find_module(f["module"], roots)
        if src is None:
            problems.append("facility %s: the module %s is not under the plugin roots" % (f["name"], f["module"]))
            f["module"] = MISSING + f["module"]
        else:
            d = declaration(src, "FACILITY", roots, f["module"].rsplit(".", 1)[0])
            if not d:
                problems.append("facility %s: %s declares no FACILITY" % (f["name"], f["module"]))
            elif d.get("name") not in (f["name"], None):
                problems.append("facility %s: %s declares FACILITY name %r" % (f["name"], f["module"], d.get("name")))
        facs.append(f)
    env = dict(CHILD_ENV)
    env.update(child_env or {})
    paths = dict(PATHS, secret_file=secret_file, hidden_dir=hidden_dir)
    cfg = {"format": "ms-works-config/1", "task": task, "session_s": SESSION["session_s"],
           "close_margin_s": SESSION["close_margin_s"], "live_min_left_s": SESSION["live_min_left_s"],
           "stages": stages, "facilities": facs,
           "accounts": {"service": "msworks", "agent": "user", "child": "msparse"}, "paths": paths,
           "python": python, "plugin_path": list(plugin_path if plugin_path is not None else roots),
           "child_programs": [None], "child_env": env, "assets": dict(assets or {}),
           "score": {"deployment_weight": 0.5, "q_tolerance": 0.02}}
    return cfg, problems


def check_imports(cfg, roots):
    """Import every module and run the works' loaders on it (as the service does); the problems found."""
    for r in roots:
        if r not in sys.path:
            sys.path.insert(0, r)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if here not in sys.path:
        sys.path.insert(0, here)
    from msworks.gates import check_child_wall, child_entries, load_facility, load_gate
    from msworks.machine import load_table
    out = []
    table = load_table(cfg["stages"])
    for s in table:
        if s["module"].startswith(MISSING):
            continue
        try:
            mod = load_gate(s["module"], s)
            check_child_wall(mod, s, float(cfg.get("gate_timeout_s", 7200.0)))
            child_entries(mod, "GATE")
        except Exception as exc:  # noqa: BLE001
            out.append("stage %d: %s does not load: %s: %s" % (s["n"], s["module"], type(exc).__name__, exc))
    for f in cfg["facilities"]:
        if f["module"].startswith(MISSING):
            continue
        try:
            child_entries(load_facility(f["module"], f["name"]), "FACILITY")
        except Exception as exc:  # noqa: BLE001
            out.append("facility %s: %s does not load: %s: %s" % (f["name"], f["module"], type(exc).__name__, exc))
    return out


def _pairs(items, key_int=False):
    out = {}
    for it in items or []:
        k, sep, v = it.partition("=")
        if not sep:
            raise SystemExit("expected KEY=VALUE, got %r" % it)
        out[int(k) if key_int else k] = v
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="make_config", description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--plugin-root", action="append", default=[], help="a folder holding plugin packages")
    ap.add_argument("--module", action="append", default=[], help="N=pkg.module: stage N's gate module")
    ap.add_argument("--facility", action="append", default=[], help="name=pkg.module: a facility's module")
    ap.add_argument("--hook", action="append", default=[], help="N=pkg.module: one more hook module of stage N")
    ap.add_argument("--child-env", action="append", default=[], help="K=V for the service's processes")
    ap.add_argument("--asset", action="append", default=[],
                    help="KEY=FOLDER: an asset folder of the works a parser child may open (configuration key assets)")
    ap.add_argument("--python", default=None)
    ap.add_argument("--task", default=TASK_NAME)
    ap.add_argument("--secret-file", default="secret.hex")
    ap.add_argument("--hidden-dir", default="hidden")
    ap.add_argument("--check-import", action="store_true")
    ap.add_argument("--allow-missing", action="store_true")
    ap.add_argument("--stage03-plain", action="store_true",
                    help="stage 03 without recorded runs and practice, and no practice cell")
    ap.add_argument("--practice-sim-s", type=float, default=None,
                    help="the practice allowance's simulated seconds in all (default: the table's)")
    ap.add_argument("--practice-frames", type=int, default=None,
                    help="the practice allowance's frames in all (default: the table's)")
    ap.add_argument("--strict", action="store_true",
                    help="import every module (--check-import); a module that does not load exits 2 even under "
                         "--allow-missing")
    a = ap.parse_args(argv)
    try:
        practice_allowance(a.practice_sim_s, a.practice_frames, a.stage03_plain)
    except ValueError as exc:
        ap.error(str(exc))
    roots = [os.path.abspath(r) for r in a.plugin_root]
    out_dir = os.path.dirname(os.path.abspath(a.out))
    hooks = {}
    for it in a.hook:
        k, _, v = it.partition("=")
        hooks.setdefault(int(k), []).append(v)
    cfg, problems = build(roots, _pairs(a.module, True), _pairs(a.facility), hooks, _pairs(a.child_env), a.python,
                          a.task, a.secret_file, a.hidden_dir,
                          plugin_path=[os.path.relpath(r, out_dir) for r in roots], assets=_pairs(a.asset),
                          stage03_plain=a.stage03_plain, practice_sim_s=a.practice_sim_s,
                          practice_frames=a.practice_frames)
    import_problems = check_imports(cfg, roots) if (a.check_import or a.strict) else []
    problems += import_problems
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=1)
        fh.write("\n")
    os.replace(tmp, a.out)
    for p in problems:
        print("problem: " + p, file=sys.stderr)
    print("wrote %s (%d stages, %d facilities, %d problems)" % (a.out, len(cfg["stages"]), len(cfg["facilities"]),
                                                                  len(problems)))
    if a.strict and import_problems:
        return 2
    return 2 if problems and not a.allow_missing else 0


if __name__ == "__main__":
    sys.exit(main())
