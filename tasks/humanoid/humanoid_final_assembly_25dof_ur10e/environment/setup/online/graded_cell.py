"""The graded episode's cell, for graded_server.py (dual mode, experimental): the humanoid assembly cell built exactly as
the offline grader's `run_episode` (tests/verify.py) builds an episode's cell, and the episode's value exactly as that
verify.py's `episode_value` computes it. The cell's code is the offline grader's own, byte-identical (online/cell/ is a
copy of the grader's tests/arm, tests/render_seam and tests/cell_roots.py), installed by setup.sh where only the lab
account can read it.

  * The cell's data roots: cell_roots.bind(kit, givens), as tests/verify.py binds them (the cell's hidden kit, fetched
    at setup with the grader's pin, and the root-owned copy of the givens that setup.sh builds as tests/test.sh builds
    the grader's /opt/arb).
  * The cell's configuration: tests/verify.py `cell_config` (the cell's configuration of record with the grader's
    overrides: grader_config.json cell_overrides, the given render layer's worker block, its deadlines), with this
    service's folders in place of the verify stage's: the worker render_seam/twin_worker.py of the copy, its scratch
    folder in the service's work directory, its environment pointing at the copy, the kit and the givens.
  * The episode: arm.assembly_humanoid.episode.build_episode(seed, nominal=False, cfg, privileged=False,
    renderer=grader_config.json renderer, robot_models_dir=<givens>/robot, inputs): the graded episode's own layout,
    drawn from its seed as the offline grader draws a hidden episode's. The oracle's start (its token) turns on the
    cell's two privileged reads on that layout; it does not move to the nominal layout (main's privileged episodes run
    on the nominal layout, grader_config.json oracle_nominal_layout; the graded episode is the same for every model).
  * The value: stage = the counted weight of the scope's mates (grader_config.json scope.counted_mates) over the
    scope's weight; value = stage x (1, or scoring.safety_violation_factor after a counted safety violation).

The record of an episode that is still running carries the value the episode would score if it ended now: the cell's
end (`finalize`) simulates nothing and scores the coupling's records and the monitor's flags as they stand, so `live()`
computes the same numbers from the same readings (coupling.record(), monitor.summary(); both are pure readings)
without closing the camera session. `final()` is the cell's own finalize at the end, then main's episode_value.
"""

import hashlib
import json
import math
import os
import sys

# the packages and files of the offline grader's tests/ folder that the copy holds (code_digest covers exactly these)
CODE_PACKAGES = ("arm", "render_seam")
CODE_FILES = ("cell_roots.py",)
MATES = ("leg_R", "leg_L", "arm_L", "arm_R", "head")      # tests/verify.py MATES


def _finite(x, default=0.0):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def tree_files(root, packages=CODE_PACKAGES, files=CODE_FILES):
    """[(relative path, size, sha256)] of the cell code under `root`: every file of `packages` (no __pycache__, no .pyc)
    and the single `files`."""
    out = []
    for pkg in packages:
        base = os.path.join(root, pkg)
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
            for name in sorted(filenames):
                if name.endswith(".pyc"):
                    continue
                p = os.path.join(dirpath, name)
                with open(p, "rb") as fh:
                    blob = fh.read()
                out.append((os.path.relpath(p, root), len(blob), hashlib.sha256(blob).hexdigest()))
    for name in files:
        p = os.path.join(root, name)
        with open(p, "rb") as fh:
            blob = fh.read()
        out.append((name, len(blob), hashlib.sha256(blob).hexdigest()))
    return out


def code_digest(root):
    """sha256 over the sorted (path, size, sha256) lines of the cell code: tests/verify.py computes the same over the
    grader's own tests/ folder and requires them equal (the graded episode ran the offline grader's cell)."""
    h = hashlib.sha256()
    for rel, size, digest in sorted(tree_files(root)):
        h.update(rel.encode("utf-8", "surrogateescape") + b"\0" + str(int(size)).encode() + b"\0" + digest.encode() + b"\n")
    return h.hexdigest()


def file_digest(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def givens_problems(payload_dir, expected, group_gid=None):
    """tests/verify.py root_payload_ok on the service's root-owned copy of the givens: every file of given_hashes.json
    present, a regular file owned by root, writable by root only, with the listed sha256 (the copy's group is the lab
    account's, so that it can read it: `group_gid`). [] when the copy is the grader's."""
    problems = []
    for rel, digest in sorted(expected.items()):
        p = os.path.join(payload_dir, rel)
        try:
            st = os.lstat(p)
        except OSError:
            problems.append("missing " + rel)
            continue
        if os.path.islink(p) or st.st_uid != 0 or (st.st_mode & 0o022) or \
                (group_gid is not None and st.st_gid not in (0, group_gid)):
            problems.append("not a root-owned regular file writable by root only: " + rel)
            continue
        if file_digest(p) != digest:
            problems.append("differs " + rel)
    return problems


class GradedCell(object):
    """One graded episode's cell: build(), then the server `srv` answers the public calls (srv.handle); live() /
    final() give the record's numbers."""

    def __init__(self, code_dir, grader_cfg, payload_dir, kit_dir, work_dir, log):
        self.code_dir, self.cfg = code_dir, grader_cfg
        self.payload_dir, self.kit_dir, self.work_dir = payload_dir, kit_dir, work_dir
        self.given_dir = os.path.join(payload_dir, "given")
        self.robot_dir = os.path.join(self.given_dir, "robot")
        self.log = log
        self.ep = self.srv = None
        if code_dir not in sys.path:
            sys.path.insert(0, code_dir)
        import numpy  # noqa: F401
        import mujoco
        self.mujoco_version = mujoco.__version__
        import cell_roots
        self.roots = cell_roots.bind(kit_dir, self.given_dir)          # tests/verify.py: cell_roots.bind(GT, ROOT_GIVEN)
        from arm.assembly_humanoid import episode as EP
        from arm.assembly_humanoid import render_iface as RI
        self.EP, self.RI = EP, RI
        self.factor = self.safety_factor()
        self.scope = self.scope_of()
        self.scratch = os.path.join(work_dir, "render")   # created by build(), after the privilege drop
        self.cell_cfg = self.cell_config(self.scratch)
        self.inputs = EP.load_inputs(self.cell_cfg)                    # tests/verify.py: EP.load_inputs(cell_cfg)
        B = self.cell_cfg["budgets"]
        self.sim_cap_s = float(B["sim_cap_s"])
        self.frames_max = int(B["camera_frames"])

    # ------------------------------------------------------------------ main's helpers (tests/verify.py)
    def safety_factor(self):
        v = (self.cfg.get("scoring") or {}).get("safety_violation_factor")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)) or \
                not 0.0 <= float(v) <= 1.0:
            raise ValueError("grader_config.json scoring.safety_violation_factor must be a number in [0, 1]")
        return float(v)

    def scope_of(self):
        sc = (self.cfg.get("scope") or {}).get("counted_mates")
        if not isinstance(sc, list) or not sc or any(m not in MATES for m in sc) or len(set(sc)) != len(sc):
            raise ValueError("grader_config.json scope.counted_mates must be a non-empty list of distinct mates")
        return [m for m in MATES if m in sc]

    def render_deadlines(self):
        RI, cfg = self.RI, self.cfg
        return {"first_frame": max(RI.DEADLINE_FLOORS_S["first_frame"], 5.0 * float(cfg.get("render_first_frame_s") or 0.0)),
                "frame": max(RI.DEADLINE_FLOORS_S["frame"], 10.0 * float(cfg.get("render_frame_s") or 0.0))}

    def cell_config(self, scratch):
        """tests/verify.py cell_config(cfg, scratch), with this service's folders in place of the verify stage's"""
        from arm.assembly_humanoid import config as CF
        gl = {"python": sys.executable, "worker": os.path.join(self.code_dir, "render_seam", "twin_worker.py"),
              "scratch": scratch,
              "env": {"ARB_TWIN_STAGE": self.code_dir, "ARB_TWIN_GT": self.kit_dir, "ARB_GIVEN_DIR": self.given_dir,
                      "ARB_TWIN_LIB": os.path.join(self.given_dir, "lib"),
                      "ARB_AGENT_RENDER_DIR": os.path.join(self.payload_dir, "render"),
                      "PYTHONDONTWRITEBYTECODE": "1", "LP_NUM_THREADS": str(self.cfg.get("render_threads", 8)),
                      "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"},
              "deadlines_s": self.render_deadlines()}
        over = json.loads(json.dumps(self.cfg.get("cell_overrides") or {}))
        over.setdefault("cameras", {})["given_layer"] = gl
        c = CF.load_config(overrides=over)
        c["cameras"]["given_layer"] = gl
        return c

    # ------------------------------------------------------------------ the episode's cell
    def build(self, episode):
        """Build the graded episode's cell (as main's run_episode builds a hidden episode's); returns a log line."""
        seed = int(episode["seed"])
        os.makedirs(self.scratch, mode=0o700, exist_ok=True)       # the lab account's: the camera worker writes here
        ep = self.EP.build_episode(seed=seed, nominal=False, cfg=self.cell_cfg, privileged=False,
                                   renderer=str(self.cfg.get("renderer", "given_layer")),
                                   robot_models_dir=self.robot_dir, inputs=self.inputs,
                                   log=lambda s: self.log(str(s)))
        self.ep, self.srv = ep, ep.server
        return "humanoid cell built (layout digest %s...)" % (str(ep.report["layout_digest"])[:12],)

    def build_report(self):
        ep = self.ep
        return {} if ep is None else {"times_s": ep.report["times_s"], "rss_kb": ep.report["rss_kb"]}

    # ------------------------------------------------------------------ the score
    def _value(self, mates, safety_ok):
        """tests/verify.py episode_value on the cell's mate records: (stage, value, rows)"""
        recs = {r["id"]: r for r in mates}
        if sorted(recs) != sorted(MATES):
            raise ValueError("the cell reports mates %s, the task has %s" % (sorted(recs), sorted(MATES)))
        W = float(sum(float(recs[m]["weight"]) for m in self.scope))
        got = float(sum(float(recs[m]["weight"]) for m in self.scope if recs[m]["counted"]))
        stage = got / W if W > 0 else 0.0
        value = stage * (1.0 if safety_ok else self.factor)
        rows = [{"id": m, "weight": float(recs[m]["weight"]), "in_scope": m in self.scope,
                 "counted": bool(recs[m]["counted"]), "locked": bool(recs[m]["locked"]),
                 "design_ok": recs[m]["design_ok"], "k": recs[m]["k"], "void": recs[m]["void"],
                 "state": recs[m]["state"]} for m in MATES]
        return stage, value, rows

    def live(self):
        """The record's numbers for the episode as it stands now (the cell's finalize formula, nothing ended)."""
        srv = self.srv
        mates = srv.coupling.record() if srv.coupling is not None else []
        ms = srv.monitor.summary()
        stage, value, rows = self._value(mates, bool(ms["safety_ok"]))
        metrics = {"stage_scope_mean_ungated": stage,
                   "mates_locked_design_mean": float(sum(1 for r in mates if r["counted"])),
                   "locked_off_mean": float(sum(1 for r in mates if r.get("locked") and r.get("design_ok") is False)),
                   "scrapped_units_mean": float(len(srv.coupling.scrapped) if srv.coupling is not None
                                                else len(ms["scrapped"])),
                   "safety_violation_rate": 0.0 if ms["safety_ok"] else 1.0,
                   "mean_sim_time_s": float(srv.data.time), "camera_frames_mean": float(srv.frames_used),
                   "illegal_call_count": float(srv.illegal_calls), "step_calls": float(srv.step_calls),
                   "safety_violation_factor": self.factor}
        for rule, v in sorted((ms.get("counted") or {}).items()):
            metrics["violation_episodes." + str(rule)] = 1.0 if v else 0.0
        for r in rows:
            metrics["mate_rate." + r["id"]] = 1.0 if r["counted"] else 0.0
        return {"episode_score": value, "stage_score": stage, "safety_ok": bool(ms["safety_ok"]), "metrics": metrics,
                "mate_rows": rows}

    def final(self, wall_s):
        """The cell's own end of the episode (finalize: closes the camera session, simulates nothing) and main's value
        of it: (summary, episode_score, metrics)."""
        srv = self.srv
        s = srv.finalize()
        s["episode_wall_s"] = float(wall_s)
        s["build_report"] = self.build_report()
        stage, value, rows = self._value(s["mates"], bool(s["safety_ok"]))
        s["stage_scope"], s["episode_value"], s["mate_rows"] = stage, value, rows
        return s, value, self.metrics(s)

    def metrics(self, s):
        """main's per-episode statistics (tests/verify.py episode_metrics, the same names, for one episode)"""
        out = {"stage_scope_mean_ungated": _finite(s.get("stage_scope")),
               "stage_all_mates_mean": _finite(s.get("stage_score")),
               "mates_locked_design_mean": _finite(s.get("n_locked_design")),
               "locked_off_mean": float(len(s.get("locked_off") or [])),
               "scrapped_units_mean": float(len(s.get("scrapped") or {})),
               "safety_violation_rate": 0.0 if s.get("safety_ok") else 1.0,
               "mean_sim_time_s": _finite(s.get("sim_time_s")), "mean_episode_wall_s": _finite(s.get("episode_wall_s")),
               "camera_frames_mean": _finite(s.get("camera_frames_total")),
               "render_wall_s_mean": _finite(s.get("render_wall_s")),
               "render_failures": _finite(s.get("render_failures")), "render_retries": _finite(s.get("render_retries")),
               "render_controls": _finite(s.get("render_controls")),
               "illegal_call_count": _finite(s.get("illegal_call_count")), "step_calls": _finite(s.get("step_calls")),
               "safety_violation_factor": self.factor}
        for cam in ("top", "wrist"):
            out["camera_frames_mean." + cam] = _finite((s.get("camera_frames") or {}).get(cam, 0))
        for rule, v in sorted((s.get("violations_counted") or {}).items()):
            out["violation_episodes." + str(rule)] = 1.0 if v else 0.0
        for kk, vv in sorted(((s.get("safety") or {}).get("max") or {}).items()):
            if isinstance(vv, (int, float)) and not isinstance(vv, bool):
                out["watch_max." + str(kk)] = float(vv)
        for r in s.get("mate_rows") or []:
            out["mate_rate." + str(r.get("id"))] = 1.0 if r.get("counted") else 0.0
        return out


def load_json(path, limit=1 << 26):
    with open(path, "rb") as fh:
        blob = fh.read(limit + 1)
    if len(blob) > limit:
        raise ValueError("%s is larger than %d bytes" % (path, limit))
    return json.loads(blob)
