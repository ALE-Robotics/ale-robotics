"""The verifier's side: authenticate the ledger, check the snapshots, re-compute the gates that can be re-computed,
score, build the progress record and write the verdict.

    result = evaluate(config_path, state_dir, secret_path, hidden_dir)     # a dict, nothing written
    write_result(result, writer=None)                                       # through ale_verify.write by default

Steps:
  1. The ledger (state_dir/ledger.jsonl) is authenticated under the ledger key (module ledger); the sealed record
     (state_dir/record.json) names the last line, so a ledger cut at a line boundary is found too. The first event
     must be of the regime the verifier expects ("real" unless told otherwise).
  2. The authenticated events are replayed through the stage machine (module machine): an illegal order is a fault.
  3. Every snapshot named in the ledger is digested again and compared with its line.
  4. For the pass the chain rests on of every stage whose plugin has `recompute(vctx)` (that stage's last passing
     gate line; for the deployment its last gate line, passed or not, since its q is scored; its failed lines and the passes a later release replaced are authenticated, their snapshots digested
     and their lines replayed, never computed again: the metric gates_replayed_not_recomputed counts them), the gate
     is computed again on the frozen hand-in with the same keyed draws, its parser children under ten
     times the
     session's CPU-second and address-space limits (VERIFY_LIMIT_FACTOR; the address space is the smaller of that
     and the hard limit the verifier's own process has, never below the session's: a verifier whose hard limit is
     below the configuration's child ceiling ends at its start with `verifier_address_space`; the metrics
     recompute_mem_hard_limit_bytes and recompute_children_mem_at_hard_limit say which was used) and four times its wall guard
     (VERIFY_WALL_FACTOR: a guard the session's host met is not met first by a slower verifier host). It agrees with the ledger when its q lies
     within score.q_tolerance (0.02) of the ledger's q: then the ledger's passed and q stand (the agent was told that
     verdict and acted on it); a larger difference is an error of the task (recompute_mismatch). A gate line that
     records a child ended by a published limit (detail.child_limit) is not re-computed (its snapshot's digest is still
     checked; the metric recompute_skipped_limit counts it): the session's finding stands. Void attempts (faults of
     the works) have no gate and are not re-computed; a stage counts by its passing gate, whatever faults came before
     it.
     A re-computation that raises, returns nothing or returns an invalid result (q not a finite number in [0, 1],
     passed not a bool, items not {id, ok}) is an error of the task (recompute_raised / recompute_invalid).
  5. The deployment: mode program -> the plugin's `score_deployment(vctx)` grades the frozen program; mode live ->
     the gate the facility wrote. Its q counts when every earlier stage passed; its pass (for the progress record) is
     the hook's `passed` (else q >= pass_at, or q > 0 without pass_at). A live run that was charged and left no gate
     line is graded by the same hook on its sealed shifts, whether its last charged attempt is still in progress or a
     fault of the works made it void; a live run never charged scores 0. A grader result whose q is not a finite
     number in [0, 1] (or whose metrics are not finite numbers) is an error of the task (deployment_invalid_result),
     never a score.
  6. Score (the prefix rule): q_k = 0 for every stage at or after the first one that did not pass;
         reward = (1 - w) * mean(q_1 .. q_{N-1}) + w * q_N,   w = score.deployment_weight (0.5)
  7. A fault found in stage k (of the evidence, a re-computation that disagrees, or a chain closed by faults of the
     works) is an error of the task for stage k: the stages before k keep their verdict (written for the record),
     stage k and every later stage count 0, the result carries task_error {stage, code, detail}, the reward is 0
     (the per-stage verdicts before k stay in the progress record), and the verifier exits non-zero (exit_code) so
     that the engine reports an error of the task, not a score. A chain the service closed when it ended for good
     (its restart limit) is the error `service_ended` at the stage the chain stood at. A fault of the ledger
     itself is attributed to the stage of the line where it was found (0: before any stage). An unterminated last
     ledger line is dropped (never acknowledged), and a sealed record one line behind or ahead of the ledger is
     accepted when the MACs it names match.

The result: {"reward", "metrics" (flat floats), "progress" (schema ale-multistage-progress/1), "diagnostic",
"task_error" (or null), "episode_clean"}. Where a stage records its kits' runs (its table names `modes`) or has
practice, that stage's entry of the progress object also holds `kits` ([{n, passed, counted, end}], module function
kit_records) and `practice` (kits, sim_time_s, frames, refunded_runs, open, ends, allowance); the metrics add, below
the stage's prefix, kits_begun, kits_unused, practice_kits, practice_sim_s, practice_frames, practice_refunded.
No stage charged by kits has a re-computation. `episode_clean` (also the metric `episode_clean`, 1.0 or 0.0, and
progress.episode.clean) is true when no fault of the works was charged, no stage's graded facility gave up more than
FAULT_LIMIT times, the deployment's grading does not mark itself not clean (its metric `deployment_clean` 0.0, read
where the deployment's result carries it; a result without it is clean as before) and the verdict carries no error of
the task: the metric `works_faults_charged` (every charged gate line and every charged fault line of the ledger, the
deployment's and the setup faults' included) is 0 and `task_error` is null. An episode that is not clean should be
run again before its reward is reported. The metric `gates_with_child_limit` counts the gate lines that record a child
ended by a published limit (a measurement that did not complete) and the diagnostic names their number; it changes
neither `episode_clean` nor the score. Nothing hidden (no secret, no draw, no truth) is written; the stages' q are written (the
agent never reads the verdict).
"""

import atexit
import os
import shutil
import tempfile

from . import PROGRESS_SCHEMA, childrun, freeze, keys, lockdown, numeric
from .config import load_config
from .draw import Drawer, draw as _draw
from .gates import ChildResult, GateError, as_number, child_declaration, is_bool, run_with_retry
from .canon import finite_number
from .ledger import GENESIS, read_ledger
from .machine import CHARGED_ITEM, FAULT_CLASSES, FAULT_LIMIT, Machine, ReplayError
from .store import SealError, read_sealed

__all__ = ["evaluate", "write_result", "exit_code", "VerifyContext", "score_stages", "metric_name", "main",
           "lock_inputs", "package_roots", "locked_paths_of", "NOTE_NAME", "asset_roots"]

NOTE_NAME = "service_ended.json"                       # the supervisor's note when the service ended for good
VERIFY_LIMIT_FACTOR = 10                               # a re-computation's children: CPU seconds and address space
VERIFY_WALL_FACTOR = 4      # a re-computation's children: their wall guard (the session's guard times this factor)


def address_space_hard_limit():
    """The hard address-space limit of this process in bytes (None when unlimited): a re-computation's child cannot
    be given more (a process without the privilege to raise its own hard limit, as root in a container usually is)."""
    import resource
    hard = resource.getrlimit(resource.RLIMIT_AS)[1]
    return None if hard == resource.RLIM_INFINITY or hard < 0 else int(hard)


def recompute_mem_bytes(session_mem, hard=None):
    """(address space, rule) of a re-computation's child whose session limit was `session_mem`: VERIFY_LIMIT_FACTOR
    times it ("factor"), or the verifier's hard limit when that is smaller ("hard_limit"), never below the session's
    own limit (a hard limit below it is refused at the verifier's start)."""
    want = int(session_mem) * VERIFY_LIMIT_FACTOR
    if hard is not None and hard < want:
        return max(int(session_mem), int(hard)), "hard_limit"
    return want, "factor"
# Why 4 and not 10: the CPU and memory limits only have to stay out of the way (a child that needs them uses them),
# while the wall guard also bounds how long a stuck child holds the verifier. The same review run twice on one loaded
# host has taken twice the CPU time of the other run; 4 keeps a margin of two over that spread, and a stuck child of
# the largest guard (max_timeout_s, 3600 s) ends within 4 hours instead of 10.
# folders no package root may be or lie in (the verifier locks every package root)
_SYSTEM_TREES = ("/proc", "/sys", "/dev", "/etc", "/bin", "/sbin", "/lib", "/lib32", "/lib64", "/boot", "/usr", "/run",
                 "/root")


_LEFT = []                                            # children's result folders, removed when the verifier exits


@atexit.register
def _cleanup():
    for p in _LEFT:
        shutil.rmtree(p, ignore_errors=True)


class _Fault(Exception):
    def __init__(self, stage, code, detail=""):
        Exception.__init__(self, "%s: %s" % (code, detail))
        self.stage, self.code, self.detail = stage, code, detail


class SnapshotStore(object):
    """The record's archives of frozen hand-ins (snapshots/<digest>.tar), restored on demand into a temporary folder
    (each once) and digested again."""

    def __init__(self, state_dir, parent=None):
        self.dir = os.path.join(state_dir, "snapshots")
        self.tmp = tempfile.mkdtemp(prefix="msworks-snapshots-", dir=parent)
        self.paths = {}
        self.digests = {}

    def path(self, digest):
        """The restored folder of `digest`, or None when its archive is missing or does not restore."""
        if digest in self.paths:
            return self.paths[digest]
        arch = os.path.join(self.dir, "%s.tar" % digest)
        out = None
        if isinstance(digest, str) and len(digest) == 64 and os.path.isfile(arch) and not os.path.islink(arch):
            dest = os.path.join(self.tmp, digest)
            try:
                freeze.unpack(arch, dest)
                out = dest
            except freeze.FreezeError:
                out = None
        self.paths[digest] = out
        return out

    def check(self, digest):
        """True when the archive of `digest` restores to files whose digest is `digest`."""
        if digest not in self.digests:
            p = self.path(digest)
            self.digests[digest] = p is not None and freeze.tree_digest(p)[2] == digest
        return self.digests[digest]

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def metric_name(n, key, what):
    return "stage_%02d_%s_%s" % (n, key.replace("-", "_"), what)


class VerifyContext(object):
    """What `recompute(vctx)` and `score_deployment(vctx)` receive: the fields of the gate context that can be
    rebuilt after the session (stage, key, title, attempt, snapshot_dir, state_dir, works_dir, hidden_dir,
    design_digest, draw, drawer, draw_keyed, child, seal_read, snapshot_of), plus `mode`, `events` (the stage's
    ledger lines) and `gate` (the ledger's gate line being re-computed, or None)."""

    def __init__(self, ev_stage, attempt, state_dir, hidden_dir, secret, seal_key, design_digest, cfg, mode=None,
                 events=(), gate=None, store=None, machine=None, require_regime="real", work=None, secret_path=None,
                 locked=None, decl=None):
        self.stage, self.key, self.title = ev_stage["n"], ev_stage["key"], ev_stage["title"]
        self._decl = decl                             # the gate's declared child entries (gates.child_declaration)
        self.require_regime = require_regime
        self._results = []
        self._work = work if work is not None else _work_root(None)
        self.cache_dir = self._work["cache"]
        self.secret_path = secret_path
        self._locked = list(locked or [])
        self.child_runs = []                          # each child's runs ("ok", "limit:<name>", "works:<why>")
        self.mem_rules = []                           # each child run's address-space rule: factor | hard_limit
        self.attempt = attempt
        self.works_dir = state_dir
        self._store, self._machine = store, machine
        self.snapshot_dir = self.snapshot_of(self.key, attempt) if attempt else None
        self.state_dir = os.path.join(state_dir, "state", self.key)
        self.hidden_dir = hidden_dir
        self.design_digest = design_digest
        self.regime = "verify"
        self.mode = mode
        self.events = list(events)
        self.gate = gate
        self._secret, self._seal_key, self._cfg = secret, seal_key, cfg
        self._counters = (self.key, int(attempt or 0), design_digest)
        self.drawer = Drawer(secret, self._counters)
        # the works' digest of the frozen hand-in (the gate line's, checked against the kept archive)
        self.snapshot_sha256 = (gate or {}).get("snapshot_sha256")

    def draw(self, purpose, n, *counters):
        return _draw(self._secret, purpose, list(self._counters) + list(counters), n)

    def draw_keyed(self, purpose, counters, n):
        return _draw(self._secret, purpose, list(counters), n)

    def snapshot_of(self, stage_key, attempt):
        if self._store is None or self._machine is None:
            return None
        st = self._machine.by_key.get(stage_key)
        dig = st.snapshots.get(int(attempt)) if st is not None else None
        return self._store.path(dig) if dig else None

    def seal_read(self, relpath):
        p = os.path.normpath(os.path.join(self.works_dir, relpath))
        return read_sealed(self._seal_key, p, relpath)

    def private_dir(self, account):
        """A new folder prepared for one process of `account` (a name of the image's accounts, e.g. the runner account
        of an agent program): owned by that account, 0700, below the verifier's locked work folder, removed after this
        re-computation or grading. The plugin copies into it what that process may read; it never points a process of
        another account at a folder of the works. In the development regime the folder is the verifier's own."""
        uid = gid = None
        if self.require_regime == "real":
            if os.geteuid() != 0:
                raise PermissionError("a real-regime verifier prepares folders for other accounts only as root")
            import pwd
            pw = pwd.getpwnam(str(account))
            uid, gid = pw.pw_uid, pw.pw_gid
        d = lockdown.private_folder(self._work["private"], uid, gid, prefix="p")
        self._results.append(d)
        return d

    def locked_paths(self):
        """[(kind, path)] of the documented paths the verifier locked (root's, no access for any other account): the
        ledger, the record, the key file, the unit's pointer and archives, the kit archives, the snapshot archives, the
        hidden folder and its files, the package roots and the verifier's own work folders. A plugin that starts a
        process of another account opens them as that account first (lockdown.opens_as): a path that opens is an error
        of the task, with ONE exemption: the package roots (kind `package_root`) and the configuration's asset folders
        (kind `asset_root`) keep a named read entry for the parser account (accounts.child), whose children run the
        packages' code and open the declared works files, so they open as that account by design; for every other
        account they are closed like the rest."""
        return list(self._locked) + [("verifier_work_folder", self._work[k]) for k in ("snapshots", "cache",
                                                                                       "results")]

    def child(self, argv, timeout_s, mem_bytes, stdin=b"", with_snapshot=True, cpu_s=None, snapshot=None,
              out_bytes=None):
        """The same confined child as in the session (no socket, no IPC object, the gate's published limits cpu_s,
        mem_bytes and out_bytes, the wall guard timeout_s, each scaled for a re-computation, writes confined to its job folder, a run ended by a
        published limit or by its own crash run once more): in a verifier that runs as root it runs as the parser
        account (accounts.child) with the process limit, and every process of that account is killed afterwards; in
        the development regime as the verifier's own account. A real-regime verifier that is not root runs no child
        (the result carries `error`). argv[0] None stands for the configured interpreter; `snapshot=(stage_key,
        attempt)` gives it another stage's frozen hand-in. Its data reaches it only by copy into its job folder."""
        import sys
        from .gates import child_argv, match_entry, prelude_argv, resolve_data, strict_dev
        python = self._cfg["python"] or sys.executable
        argv = child_argv(argv, python)
        ids = self._child_ids()
        if ids is False:
            return ChildResult({"error": "a real-regime verifier runs parser children only as root (as the parser "
                                         "account)"})
        ent = match_entry(self._decl, argv, python)
        prelude = False
        strict = strict_dev("dev" if self.require_regime != "real" else "real")
        if ent is not None:
            assets = self._cfg.get("assets") or {}
            argv = prelude_argv(argv, python, ent["imports"], resolve_data(self._decl, ent, assets), assets=assets)
            prelude = True
        elif self.require_regime == "real" or strict:
            self.child_runs.append(["works:undeclared"])
            return ChildResult({"error": "the program is not one of the gate's declared child entries"})
        cuid, cgid = ids if ids else (None, None)
        src = self.snapshot_of(snapshot[0], snapshot[1]) if snapshot is not None else \
            (self.snapshot_dir if with_snapshot else None)
        firsts = []

        def once():
            r = self._child_once(argv, timeout_s, mem_bytes, stdin, cpu_s, out_bytes, cuid, cgid, src, prelude)
            if strict:
                r["strict"] = True
            if firsts and firsts[-1]:
                shutil.rmtree(os.path.dirname(firsts[-1]), ignore_errors=True)
            firsts.append(r.get("out_dir"))
            return r
        res = run_with_retry(once)
        self.child_runs.append(list(res["runs"]))
        return ChildResult(res)

    def _child_once(self, argv, timeout_s, mem_bytes, stdin, cpu_s, out_bytes, cuid, cgid, src, prelude=False):
        import sys
        lim = self._cfg["child_limits"]
        session_cpu, session_mem = int(cpu_s or lim["cpu_s"]), min(int(mem_bytes), int(lim["max_mem_bytes"]))
        cpu = session_cpu * VERIFY_LIMIT_FACTOR       # a re-computation never meets the session's limits
        mem_bytes, mem_rule = recompute_mem_bytes(session_mem, address_space_hard_limit())
        self.mem_rules.append(mem_rule)
        ob = min(int(out_bytes or lim["out_max_bytes"]), int(lim["out_max_bytes"]))
        job = tempfile.mkdtemp(prefix="j", dir=self._work["private"])
        try:
            for sub in ("out", "tmp"):
                os.mkdir(os.path.join(job, sub), 0o700)
            if src:
                freeze.snapshot(src, job, "in", caps=self._cfg["freeze_caps"],
                                dst_ids=(cuid, cgid) if cuid is not None else None)
            else:
                os.mkdir(os.path.join(job, "in"), 0o700)
            if cuid is not None:
                for sub in ("", "out", "tmp", "in"):
                    os.chown(os.path.join(job, sub), cuid, cgid)
            subst = {"{job}": job, "{in}": os.path.join(job, "in"), "{out}": os.path.join(job, "out"),
                     "{tmp}": os.path.join(job, "tmp")}
            argv2 = []
            for a in argv:
                for k, v in subst.items():
                    a = a.replace(k, v)
                argv2.append(a)
            env = numeric.child_env({"PATH": "/usr/bin:/bin", "HOME": subst["{tmp}"], "TMPDIR": subst["{tmp}"],
                                     "LANG": "C.UTF-8"}, self._cfg["child_env"])
            session_wall = min(float(timeout_s), float(lim["max_timeout_s"]))
            # the session's host met this guard; a slower or loaded verifier host must not meet it first (its end
            # would be an error of the task): the guard is scaled (VERIFY_WALL_FACTOR)
            timeout_s = session_wall * VERIFY_WALL_FACTOR
            spec = {"uid": cuid, "gid": cgid, "cwd": job, "mem_bytes": int(mem_bytes),
                    "cpu_s": cpu, "nofile": int(lim["nofile"]),
                    "fsize_bytes": int(lim["fsize_bytes"]), "nproc": int(lim["nproc"]) if cuid is not None else None,
                    "confine_writes": self._cfg.get("child_write_confinement", "best_effort"),
                    "argv": argv2, "env": env, "prelude": bool(prelude)}
            sweep = (lambda pgid: _sweep_account(cuid, cgid)) if cuid is not None else None
            res = childrun.run_confined(self._cfg["python"] or sys.executable, spec, stdin or b"", float(timeout_s),
                                        after_kill=sweep, stdout_cap=min(16 << 20, ob))
            res["limits"] = {"cpu_s": cpu, "mem_bytes": int(mem_bytes), "mem_rule": mem_rule, "out_bytes": ob,
                             "file_size": int(lim["fsize_bytes"]), "wall_guard_s": timeout_s}
            res["session_limits"] = {"cpu_s": session_cpu, "mem_bytes": session_mem, "wall_guard_s": session_wall}
            out = os.path.join(job, "out")
            keep = None
            if any(os.scandir(out)):
                parent = tempfile.mkdtemp(prefix="o", dir=self._work["results"])
                try:
                    caps = {"max_bytes": ob, "max_files": int(lim["out_max_files"])}
                    r = freeze.snapshot(out, parent, "out", caps=caps, owner_uid=cuid)
                    keep = os.path.join(parent, "out") if r["files"] else None
                except freeze.FreezeError as exc:
                    res["out_error"] = exc.code
                _LEFT.append(parent)
                self._results.append(parent)
            res["out_dir"] = keep
            return res
        except (OSError, freeze.FreezeError) as exc:
            return {"error": "the child could not be run (%s)" % type(exc).__name__}
        finally:
            shutil.rmtree(job, ignore_errors=True)

    def _child_ids(self):
        """(uid, gid) of the parser account when the verifier is root; None (own account) in the development regime;
        False when a real-regime verifier is not root."""
        if self.require_regime != "real":
            return None
        if os.geteuid() != 0:
            return False
        import pwd
        pw = pwd.getpwnam(self._cfg["accounts"]["child"])
        return pw.pw_uid, pw.pw_gid

    def remove_results(self):
        """The result folders of this context's children (removed after each re-computation and grading)."""
        left, self._results = self._results, []
        for p in left:
            shutil.rmtree(p, ignore_errors=True)


def _work_root(parent):
    """The verifier's own work folder (root's in the real regime): snapshots/, cache/ and results/ (0700) for what it
    restores, unpacks and copies back, private/ (0711: entered, never listed) for the folders it prepares for one
    process of another account (a parser child's job folder, a program's run folder)."""
    root = tempfile.mkdtemp(prefix="msworks-verify-", dir=parent)
    os.chmod(root, 0o711)
    out = {"root": root}
    for k, mode in (("snapshots", 0o700), ("cache", 0o700), ("results", 0o700), ("private", 0o711)):
        out[k] = os.path.join(root, k)
        os.mkdir(out[k], mode)
        os.chmod(out[k], mode)
    _LEFT.append(root)
    return out


def package_roots(cfg, plugin_path=()):
    """The folders of the installed packages: every plugin folder of the call and of the configuration (the task's
    verifier names the folder holding this package among them)."""
    out = []
    for p in list(plugin_path or []) + list(cfg.get("plugin_path") or []):
        p = os.path.normpath(os.path.abspath(p))
        if os.path.isdir(p) and p not in out:
            out.append(p)
    return out


def asset_roots(cfg):
    """The configuration's asset folders that exist (each gets the parser account's named read entry, as a package
    root)."""
    out = []
    for k in sorted(cfg.get("assets") or {}):
        p = os.path.normpath(os.path.abspath(cfg["assets"][k]))
        if os.path.isdir(p) and p not in out:
            out.append(p)
    return out


def locked_paths_of(state_dir, hidden_dir, secret_path, packages, assets=()):
    """[(kind, path)]: the documented paths the verifier locks, by kind (`assets`: the asset folders, kind
    `asset_root`)."""
    out = [("record_folder", state_dir), ("ledger", os.path.join(state_dir, "ledger.jsonl")),
           ("record", os.path.join(state_dir, "record.json")), ("state", os.path.join(state_dir, "state.json"))]
    if secret_path:
        out.append(("key_file", secret_path))
    for sub, kind in (("asbuilt", "unit_archive"), ("kit", "kit_archive"), ("snapshots", "snapshot_archive")):
        d = os.path.join(state_dir, sub)
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        out.append((kind.replace("archive", "folder"), d))
        for n in names:
            if n == "current.json":
                out.append(("unit_pointer", os.path.join(d, n)))
            elif n.endswith(".tar"):
                out.append((kind, os.path.join(d, n)))
    for sub in ("acceptance", "live", "state"):
        d = os.path.join(state_dir, sub)
        if os.path.isdir(d):
            out.append(("record_folder", d))
    if hidden_dir and os.path.isdir(hidden_dir):
        out.append(("hidden_folder", hidden_dir))
        k = 0
        for dirpath, dirnames, filenames in os.walk(hidden_dir, followlinks=False):
            dirnames.sort()
            for n in sorted(filenames):
                out.append(("hidden_file", os.path.join(dirpath, n)))
                k += 1
                if k >= 20000:
                    break
    for p in packages:
        out.append(("package_root", p))
    for p in assets or ():
        if p not in packages:
            out.append(("asset_root", p))
    return out


def layout_problems(state_dir, hidden_dir, secret_path, packages, assets=()):
    """What makes the verifier's lock unsafe: a package root or an asset folder (the parser account keeps a read
    entry on each) that holds the record, the hidden folder or the key file, or lies inside one of them, or that is or
    lies in a system folder. [text]."""
    out = []

    def inside(p, root):
        return p is not None and (p == root or p.startswith(root.rstrip(os.sep) + os.sep))
    for kind, roots in (("package root", packages), ("asset folder", assets or ())):
        for r in roots:
            for what, p in (("the record", state_dir), ("the hidden folder", hidden_dir), ("the key file",
                                                                                         secret_path)):
                if p and inside(os.path.normpath(p), r):
                    out.append("the %s %s holds %s" % (kind, r, what))
                elif p and inside(r, os.path.normpath(p)):
                    out.append("the %s %s lies in %s" % (kind, r, what))
            parts = [x for x in r.split(os.sep) if x]
            if len(parts) < 2 or any(inside(r, t) for t in _SYSTEM_TREES):
                out.append("the %s %s is a system folder or lies in one" % (kind, r))
    return out


def lock_inputs(cfg, state_dir, hidden_dir, secret_path, packages, real, assets=None):
    """The verifier's first step: the restored record, the hidden folder, the key file, the installed packages and
    the configuration's asset folders made root's with no access for any other account (the packages and the asset
    folders keep one named read entry for the parser account: the code its children run and the works files they
    open by name). Returns {"entries": n}; raises lockdown.LockError when a path cannot be locked. The development
    regime changes nothing."""
    if not real:
        return {"entries": 0, "skipped": True}
    import pwd
    reader = pwd.getpwnam(cfg["accounts"]["child"]).pw_uid
    n = 0
    for p in (state_dir, hidden_dir):
        if p and os.path.lexists(p):
            n += lockdown.lock_private(p)
    if secret_path and os.path.lexists(secret_path):
        n += lockdown.lock_private(secret_path)
    for p in packages:
        n += lockdown.lock_code(p, reader)
    for p in (asset_roots(cfg) if assets is None else assets):
        if p not in packages:
            n += lockdown.lock_code(p, reader)
    return {"entries": n, "skipped": False}


def _sweep_account(uid, gid):
    """Every process of the parser account is killed (a child that left its process group included)."""
    from .supervisor import _write_as
    import signal

    def kill_all():
        os.kill(-1, signal.SIGKILL)                   # as that account: its own processes only

    _write_as(uid, gid, kill_all, timeout_s=30.0)


def score_stages(passed, qs, deployment_weight=0.5):
    """(reward, effective q list, first_not_passed index (1-based) or None) under the prefix rule. `passed` and `qs`
    are per stage in order; the last stage is the deployment, whose q counts when every earlier stage passed."""
    n = len(passed)
    eff = [0.0] * n
    first = None
    for i in range(n):
        if first is None and i < n - 1 and not passed[i]:
            first = i + 1
        if first is None:
            eff[i] = finite_number(qs[i], 0.0, 1.0) or 0.0     # a non-finite or out-of-range q scores nothing
    if first is None and not passed[n - 1]:
        first = n
    w = float(deployment_weight)
    head = eff[:-1]
    reward = (1.0 - w) * (sum(head) / len(head) if head else 0.0) + w * eff[-1]
    return max(0.0, min(1.0, reward)), eff, first


def check_recompute(r):
    """(passed, q, failed ids, metrics) of a re-computation's result, or None when it is not a valid result (metrics:
    an optional {name: finite number})."""
    if not isinstance(r, dict) or not is_bool(r.get("passed")):
        return None
    qn = as_number(r.get("q"))
    q = finite_number(qn, 0.0, 1.0) if qn is not None else None
    items = r.get("items") or []
    if q is None or not isinstance(items, list):
        return None
    failed = []
    for i in items:
        if not isinstance(i, dict) or not isinstance(i.get("id"), str) or not is_bool(i.get("ok")):
            return None
        if not bool(i["ok"]):
            failed.append(i["id"])
    metrics = _metrics(r.get("metrics"))
    if metrics is None:
        return None
    return bool(r["passed"]), q, sorted(failed), metrics


def _metrics(m):
    """{name: float} of a plugin's metrics (names of letters, digits and _, finite numbers), or None when invalid."""
    if m is None:
        return {}
    if not isinstance(m, dict):
        return None
    out = {}
    for k, v in m.items():
        f = as_number(v)
        if is_bool(v):
            f = 1.0 if bool(v) else 0.0
        f = finite_number(f) if f is not None else None
        if not isinstance(k, str) or not k or len(k) > 80 or f is None \
                or not all(c.isalnum() or c == "_" for c in k):
            return None
        out[k] = f
    return out


_is_bool = is_bool


def check_deployment(r):
    """{q, passed (or None), metrics, reason} of a deployment grader's result, or None when it is not valid: q a finite
    number in [0, 1], passed a bool when given, metrics finite numbers, reason a string or None."""
    if not isinstance(r, dict):
        return None
    qn = as_number(r.get("q"))
    q = finite_number(qn, 0.0, 1.0) if qn is not None else None
    if q is None:
        return None
    passed = r.get("passed")
    if passed is not None and not is_bool(passed):
        return None
    passed = None if passed is None else bool(passed)
    out = _metrics(r.get("metrics"))
    if out is None:
        return None
    reason = r.get("reason")
    if reason is not None and not isinstance(reason, str):
        return None
    return {"q": q, "passed": passed, "metrics": out, "reason": reason}


def _import(module):
    import importlib
    return importlib.import_module(module)


def _record_fault(rec, events):
    """None when the sealed record names the ledger's end (equal, or one line behind or ahead with matching MACs);
    else (code, detail)."""
    last = len(events)
    rs = rec.get("last_seq")
    if not isinstance(rs, int) or isinstance(rs, bool):
        return "ledger_cut", "the record names no line"
    if rs == last:
        if rec.get("last_mac") != (events[-1]["mac"] if events else None):
            return "ledger_replaced", "the record's last MAC differs from the ledger's"
        return None
    if rs + 1 == last:                                 # the record lags: written before the last line's record
        want = events[rs - 1]["mac"] if rs >= 1 else GENESIS
        if rec.get("last_mac") != want:
            return "ledger_replaced", "the record's MAC differs from the ledger's line %d" % rs
        return None
    if rs == last + 1 and last >= 1:                   # the record leads: the last line was not captured
        if rec.get("prev_mac") != events[-1]["mac"]:
            return "ledger_replaced", "the record's previous MAC differs from the ledger's last line"
        return None
    return "ledger_cut", "the record names line %r, the ledger ends at %d" % (rs, last)


def _early(cfg, code, detail):
    """The verdict of an error of the task met before any record was read (the verifier could not lock its inputs)."""
    table = cfg["table"]
    stages = [{"n": s["n"], "key": s["key"], "title": s["title"], "state": "error" if i == 0 else "not checked",
               "passed": False, "q": 0.0, "attempts": 0, "void_attempts": 0, "faults": 0, "opened_s": None,
               "passed_s": None, "reason": "error of the task" if i == 0 else "after an error"}
              for i, s in enumerate(table)]
    metrics = {"progress_reached": 0.0, "progress_total": float(len(table)), "task_error": 1.0,
               "task_error_stage": 0.0, "verifier_locked": 0.0, "episode_clean": 0.0}
    for s in table:
        for what in ("pass", "q", "attempts", "void"):
            metrics[metric_name(s["n"], s["key"], what)] = 0.0
    err = {"stage": 0, "code": code, "detail": str(detail)[:500], "all": [{"stage": 0, "code": code}]}
    progress = {"schema": PROGRESS_SCHEMA, "task": cfg["task"], "total": len(table), "reached": 0,
                "first_not_passed": 1, "mode": None, "stages": stages,
                "episode": {"bound": False, "ledger": None, "clean": False}}
    return {"reward": 0.0, "metrics": metrics, "progress": progress, "task_error": err, "episode_clean": False,
            "diagnostic": "error of the task before the record was read: %s" % code}


def _read_note(state_dir):
    """The supervisor's note (the service ended for good and no worker could write the closing lines), or None."""
    p = os.path.join(state_dir, NOTE_NAME)
    try:
        st = os.lstat(p)
        if not os.path.isfile(p) or os.path.islink(p) or st.st_size > 65536:
            return None
        import json
        with open(p, "rb") as fh:
            d = json.loads(fh.read(65536).decode("utf-8"))
        return d if isinstance(d, dict) else {"reason": "unreadable note"}
    except (OSError, ValueError):
        return {"reason": "unreadable note"} if os.path.lexists(p) else None


def evaluate(config_path, state_dir, secret_path, hidden_dir, require_regime="real", plugin_path=None,
             episode_id=None, work_dir=None):
    """Everything the verdict needs, as a dict (see the module's docstring). Never raises for a fault of the
    session's evidence: it is reported in task_error. `episode_id` (the verifier's ALE_EPISODE_ID): when both it and
    the ledger's last service start name an episode they must be equal. In the real regime the verifier is root and
    its first step locks its inputs (lock_inputs) before any agent byte is read; a verifier that cannot is an error of
    the task (`verifier_not_root`, `verifier_lock`). `work_dir`: where its own work folder is made (the system's
    temporary folder by default)."""
    import sys
    early = numeric.apply()                            # the numeric pins, before any plugin is imported
    cfg = load_config(config_path)
    real = require_regime == "real"
    secret_path = os.path.abspath(secret_path)
    state_dir = os.path.abspath(state_dir)
    hidden_dir = os.path.abspath(hidden_dir) if hidden_dir else hidden_dir
    packages = package_roots(cfg, plugin_path)
    assets = asset_roots(cfg)
    hard = address_space_hard_limit()
    ceiling = int(cfg["child_limits"]["max_mem_bytes"])
    if hard is not None and hard < ceiling:
        return _early(cfg, "verifier_address_space",
                      "an error of the grading environment: the verifier's hard address-space limit (%d bytes) is below "
                      "the configuration's child ceiling max_mem_bytes (%d bytes), so a re-computation could not give "
                      "a child the session's own limit; nothing was re-computed" % (hard, ceiling))
    if real and os.geteuid() != 0:
        return _early(cfg, "verifier_not_root", "a real-regime verifier runs as root: it locks the record, the hidden "
                                                "folder and the packages before it reads an agent byte")
    bad = layout_problems(state_dir, hidden_dir, secret_path, packages, assets)
    if bad:
        return _early(cfg, "verifier_layout", "; ".join(bad)[:500])
    try:
        locked_n = lock_inputs(cfg, state_dir, hidden_dir, secret_path, packages, real, assets)
    except (OSError, KeyError) as exc:
        return _early(cfg, "verifier_lock", "%s: %s" % (type(exc).__name__, exc))
    locked_n["numeric_pins_late"] = early
    for p in reversed(list(plugin_path or []) + list(cfg["plugin_path"])):   # the caller's folders come first
        while p in sys.path:
            sys.path.remove(p)
        sys.path.insert(0, p)
    work = _work_root(work_dir)
    try:
        return _evaluate(cfg, state_dir, secret_path, hidden_dir, require_regime, episode_id, work, packages,
                         locked_n)
    finally:
        shutil.rmtree(work["root"], ignore_errors=True)


def kit_records(st):
    """Every kit of a stage whose kits' runs are recorded, as replayed: [{n, passed, counted, end}] with end one of passed,
    failed, charged (a fault of the works charged it), abandoned (order_kit), replaced (a new release, after its run
    began), unused (a new release replaced it before its run began: not counted), void (a fault of the works, not
    counted), in_progress (its run began), on_bench (made, never begun)."""
    gates = {g["attempt"]: g for g in st.gates}
    out = []
    for c in st.charges:
        n = c["attempt"]
        g = gates.get(n)
        if n in st.void_attempts:
            end = "void"
        elif g is None:
            end = "in_progress" if n in st.kit_modes else "on_bench"
        elif g["items"] == ["kit_replaced"]:
            end = "unused" if n in st.unused else "replaced"
        elif g["items"] == ["kit_abandoned"]:
            end = "abandoned"
        elif g["items"] == [CHARGED_ITEM]:
            end = "charged"
        else:
            end = "passed" if g["passed"] else "failed"
        out.append({"n": n, "passed": bool(g and g["passed"]),
                    "counted": n not in st.void_attempts and n not in st.unused, "end": end})
    return out


def kit_runs_record(st, kits):
    """The progress object's fields of a stage whose kits' runs are recorded or that has practice: kits and
    practice."""
    out = {"kits": kits}
    p = st.practice
    if p is not None:
        cap = st.spec["practice"]
        out["practice"] = {"kits": p["kits"], "sim_time_s": round(p["sim_s"], 6), "frames": p["frames"],
                           "refunded_runs": p["refunded"], "open": p["open"] is not None,
                           "ends": dict(sorted(p["ends"].items())),
                           "allowance": {"kits": cap["kits"], "sim_s": cap["sim_s"], "frames": cap["frames"]}}
    return out


def kit_runs_metrics(st, kits):
    """Flat metrics of a stage whose kits' runs are recorded or that has practice (names below the stage's
    prefix)."""
    rec = kit_runs_record(st, kits)
    out = {"kits_begun": float(len(st.kit_modes))}
    out["kits_unused"] = float(sum(1 for k in kits if k["end"] == "unused"))
    pr = rec.get("practice")
    if pr is not None:
        out["practice_kits"] = float(pr["kits"])
        out["practice_sim_s"] = float(pr["sim_time_s"])
        out["practice_frames"] = float(pr["frames"])
        out["practice_refunded"] = float(pr["refunded_runs"])
    return out


def _evaluate(cfg, state_dir, secret_path, hidden_dir, require_regime, episode_id, work, packages, locked_n):
    table = cfg["table"]
    N = len(table)
    locked = locked_paths_of(state_dir, hidden_dir, secret_path, packages, asset_roots(cfg))
    secret = keys.load_secret(secret_path)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    outside = not any(here == p or here.startswith(p + os.sep) for p in packages)
    lkey, skey = keys.derive(secret, keys.LEDGER), keys.derive(secret, keys.SEAL)
    faults = []
    notes = []
    events, lfault = read_ledger(os.path.join(state_dir, "ledger.jsonl"), lkey)
    tail_dropped = False
    if lfault is not None and lfault.code == "cut" and lfault.seq == len(events) + 1:
        tail_dropped, lfault = True, None              # a last line never acknowledged (the writer drops it too)
        notes.append("an unterminated last ledger line was dropped")

    def stage_of_seq(seq):
        if seq is None or seq < 1 or seq > len(events):
            return (events[-1].get("stage") or 0) if events else 0
        return events[seq - 1].get("stage") or 0

    if lfault is not None:
        faults.append(_Fault(stage_of_seq(lfault.seq), "ledger_" + lfault.code, str(lfault)))
    # the sealed record names the last line
    try:
        rec = read_sealed(skey, os.path.join(state_dir, "record.json"), "record.json")
    except SealError as exc:
        rec = None
        faults.append(_Fault(0, "record_unreadable", str(exc)))
    if rec is not None and lfault is None:
        rf = _record_fault(rec, events)
        if rf is not None:
            faults.append(_Fault(stage_of_seq(len(events)) if rf[0] == "ledger_cut" else 0, rf[0], rf[1]))
    if events:
        d = events[0].get("detail") or {}
        if d.get("regime") != require_regime:
            faults.append(_Fault(0, "regime", "the ledger was written in the %r regime" % d.get("regime")))
        if d.get("task") != cfg["task"]:
            faults.append(_Fault(0, "task", "the ledger is of another task"))
    # the configuration: every service start of the session ran this very file (its sha256)
    for ev in events:
        if ev.get("event") == "service_start":
            got = (ev.get("detail") or {}).get("config_sha256")
            if got != cfg["config_sha256"]:
                faults.append(_Fault(0, "config_mismatch", "service start %s ran a configuration of sha256 %s, the "
                                     "verifier reads %s" % (ev.get("seq"), str(got)[:16], cfg["config_sha256"][:16])))
                break
    # replay, with the design digest and the machine before every gate
    m = Machine(table)
    gate_points = []                                   # (event, design digest before it)
    for ev in events:
        try:
            if ev["event"] == "gate":
                gate_points.append((ev, m.design_digest()))
            m.apply(ev)
        except ReplayError as exc:
            faults.append(_Fault(ev.get("stage") or 0, "illegal_order", str(exc)))
            break
    # the episode
    led_episode = m.episode_ids[-1] if m.episode_ids else None
    episode_bound = bool(episode_id and led_episode)
    if episode_bound and led_episode != episode_id:
        faults.append(_Fault(0, "episode", "the ledger was written in another episode"))
    if not led_episode:
        notes.append("the ledger names no episode (the setup got no episode id)")
    # a chain closed by faults of the works is an error of the task
    if m.works_fault is not None:
        codes = [f["code"] for f in m.stage(m.works_fault).fault_log]
        if "service_ended" in codes:
            faults.append(_Fault(m.works_fault, "service_ended", "the works service ended for good (its restart "
                                 "limit) with the chain at stage %d" % m.works_fault))
        else:
            faults.append(_Fault(m.works_fault, "works_fault", "faults of the works closed the chain at stage %d (%s)"
                                 % (m.works_fault, ", ".join(codes[-4:]))))
    # the supervisor's note: the service ended for good before the session's end and no worker wrote the closing
    # lines; without a note a ledger that stops is the session's end
    note = _read_note(state_dir)
    if note is not None and m.works_fault is None:
        t_note = note.get("t_session_s")
        early = not isinstance(t_note, (int, float)) or isinstance(t_note, bool) or t_note < float(cfg["session_s"])
        if early:
            at = min(N, m.reached() + 1)
            faults.append(_Fault(at, "service_ended", "the works service ended for good before the session's end "
                                 "(the supervisor's note: %s)" % str(note.get("reason"))[:80]))
        else:
            notes.append("the supervisor's note names an end after the session's time")
    # snapshots: every archive the record keeps restores to its digest
    store = SnapshotStore(state_dir, parent=work["snapshots"])
    for ev in events:
        if ev["event"] == "submit" and ev.get("snapshot_sha256"):
            st = m.stage(ev["stage"])
            if st is not None and ev["attempt"] in st.dropped:
                continue                               # an old failure the record no longer keeps
            try:
                ok = store.check(ev["snapshot_sha256"])
            except OSError as exc:
                faults.append(_Fault(ev["stage"], "snapshot_unreadable", type(exc).__name__))
                continue
            if not ok:
                faults.append(_Fault(ev["stage"], "snapshot_digest", "stage %s attempt %s" % (ev["stage_key"],
                                                                                            ev["attempt"])))
    # re-computation
    mods = {}
    for s in table:
        if s["module"]:
            try:
                mods[s["n"]] = _import(s["module"])
            except Exception as exc:  # noqa: BLE001
                faults.append(_Fault(s["n"], "plugin_import", "%s: %s" % (type(exc).__name__, exc)))
    decls = {}
    for n, mod in mods.items():
        try:
            decls[n] = child_declaration(mod, "GATE")
        except GateError as exc:
            faults.append(_Fault(n, "plugin_declaration", str(exc)[:300]))
    tol = float(cfg["score"].get("q_tolerance", 0.02))
    # only the pass the chain rests on is re-computed: each stage's last passing gate. Its failed lines and the passes
    # a later release replaced are authenticated, their snapshots digested and their lines replayed, never computed
    # again (they decide nothing of the score). Void attempts have no gate.
    keep = set()
    for s in table:
        # the deployment's score rests on its last gate line whether it passed or not (a live run's q counts)
        gl = [ev for ev, _ in gate_points if ev["stage"] == s["n"] and (ev["passed"] or s["deployment"])]
        if gl:
            keep.add(gl[-1]["seq"])
    replayed_only = sum(1 for ev, _ in gate_points if ev["seq"] not in keep and
                        callable(getattr(mods.get(ev["stage"]), "recompute", None)))
    recomputed = 0
    rc_metrics = {}
    vctxs = []
    skipped_limit = {}
    for ev, dd in gate_points:
        n = ev["stage"]
        if ev["seq"] not in keep:
            continue
        fn = getattr(mods.get(n), "recompute", None)
        if fn is None or set(ev.get("items") or []) & {"gate_interrupted", "kit_abandoned", "kit_replaced",
                                                       "facility_interrupted", "gate_internal_error",
                                                       CHARGED_ITEM}:
            continue
        if (ev.get("detail") or {}).get("child_limit"):
            skipped_limit[n] = skipped_limit.get(n, 0) + 1   # the session's limit finding stands
            continue
        spec = table[n - 1]
        vctx = VerifyContext(spec, ev["attempt"], state_dir, hidden_dir, secret, skey, dd, cfg,
                             mode=m.mode, events=[e for e in events if e.get("stage") == n], gate=ev,
                             store=store, machine=m, require_regime=require_regime, work=work,
                             secret_path=secret_path, locked=locked, decl=decls.get(n))
        vctxs.append(vctx)
        try:
            r = fn(vctx)
        except Exception as exc:  # noqa: BLE001
            faults.append(_Fault(n, "recompute_raised", "%s: %s" % (type(exc).__name__, str(exc)[:300])))
            continue
        finally:
            vctx.remove_results()
        got = check_recompute(r)
        if got is None:
            faults.append(_Fault(n, "recompute_invalid", "stage %d attempt %d: the re-computation returned no valid "
                                 "result" % (n, ev["attempt"])))
            continue
        recomputed += 1
        r_passed, r_q, failed, r_metrics = got
        for k, v in r_metrics.items():
            rc_metrics[metric_name(n, table[n - 1]["key"], k)] = v
        if not abs(r_q - float(ev["q"])) <= tol + 1e-9:  # within it the ledger's passed and q stand
            faults.append(_Fault(n, "recompute_mismatch", "stage %d attempt %d: q differs by %.4f (tolerance %g)"
                                 % (n, ev["attempt"], abs(r_q - float(ev["q"])), tol)))
    # per-stage verdicts as the ledger says: a stage counts by its passing gate, whatever faults came before it
    passed = [st.state == "passed" for st in m.stages]
    qs = [st.q if st.state == "passed" else 0.0 for st in m.stages]
    reasons = [None] * N
    for i, st in enumerate(m.stages):
        if st.state == "locked":
            reasons[i] = "not reached"
        elif st.state == "open":
            reasons[i] = "open at the session's end"
        elif st.state == "closed":
            reasons[i] = "closed: %s" % (st.reason or "")
    # the deployment
    dep = m.stages[-1]
    dep_metrics = {}
    q_dep, pass_dep = 0.0, False
    if table[-1]["deployment"]:
        hook = getattr(mods.get(N), "score_deployment", None)
        pa = table[-1]["pass_at"]
        if m.mode == "program" and dep.state == "submitted":
            if hook is None:
                faults.append(_Fault(N, "no_deployment_grader", "mode program needs score_deployment"))
            else:
                vctx = VerifyContext(table[-1], dep.pending or 1, state_dir, hidden_dir, secret, skey,
                                     m.design_digest(), cfg, mode="program",
                                     events=[e for e in events if e.get("stage") == N], store=store, machine=m,
                                     require_regime=require_regime, work=work, secret_path=secret_path,
                                     locked=locked, decl=decls.get(N))
                vctxs.append(vctx)
                try:
                    r = hook(vctx)
                except Exception as exc:  # noqa: BLE001
                    r = None
                    faults.append(_Fault(N, "deployment_grader_raised", "%s: %s" % (type(exc).__name__, exc)))
                else:
                    d = check_deployment(r)
                    if d is None:
                        faults.append(_Fault(N, "deployment_invalid_result", "the grader's result has no finite q in "
                                             "[0, 1] or a metric that is not a finite number"))
                    else:
                        q_dep = d["q"]
                        if pa is not None:
                            pass_dep = q_dep >= float(pa)
                        else:
                            pass_dep = d["passed"] if d["passed"] is not None else q_dep > 0
                        dep_metrics = d["metrics"]
                        reasons[N - 1] = d["reason"]
                finally:
                    vctx.remove_results()
        elif m.mode == "live":
            gates = [g for g in dep.gates]
            if gates:
                q_dep = gates[-1]["q"]
                pass_dep = q_dep >= float(pa) if pa is not None else gates[-1]["passed"]
                reasons[N - 1] = "live run %s" % ("passed" if pass_dep else "not passed")
            elif hook is not None and dep.charges and m.works_fault is None:
                # no gate line, but the run was charged: it is graded on its sealed shifts. Its attempt is the last one
                # charged: still in progress, or made void by a fault of the works and never charged again (the session
                # ended first, or the works charge nothing in its last minutes). The fault costs the shift it ended,
                # as the hook reads the records; it never costs the shifts already served
                vctx = VerifyContext(table[-1], dep.charges[-1]["attempt"], state_dir, hidden_dir, secret, skey,
                                     m.design_digest(),
                                     cfg, mode="live", events=[e for e in events if e.get("stage") == N],
                                     store=store, machine=m, require_regime=require_regime, work=work,
                                     secret_path=secret_path, locked=locked, decl=decls.get(N))
                vctxs.append(vctx)
                try:
                    r = hook(vctx)
                except Exception as exc:  # noqa: BLE001
                    r = None
                    faults.append(_Fault(N, "deployment_grader_raised", "%s: %s" % (type(exc).__name__, exc)))
                finally:
                    vctx.remove_results()
                if r is not None:
                    d = check_deployment(r)
                    if d is None:
                        faults.append(_Fault(N, "deployment_invalid_result", "the live grader's result has no finite q "
                                             "in [0, 1] or a metric that is not a finite number"))
                    else:
                        q_dep = d["q"]
                        pass_dep = q_dep >= float(pa) if pa is not None else \
                            (d["passed"] if d["passed"] is not None else q_dep > 0)
                        dep_metrics = d["metrics"]
                        reasons[N - 1] = d["reason"] or "live run unfinished"
            else:
                reasons[N - 1] = "live run not finished"
        passed[-1], qs[-1] = pass_dep, q_dep
    # faults of the evidence or of the works: an error of the task. The stages before the earliest one keep their
    # verdict (for the record); that stage and every later one count 0.
    err = None
    if faults:
        f0 = min(faults, key=lambda f: (f.stage if f.stage else 0))
        err_stage = f0.stage if f0.stage else 1
        err = {"stage": int(f0.stage or 0), "code": f0.code, "detail": f0.detail[:500],
               "all": [{"stage": int(f.stage or 0), "code": f.code} for f in faults][:32]}
        for i in range(err_stage - 1, N):
            passed[i], qs[i] = False, 0.0
            reasons[i] = "error of the task" if i == err_stage - 1 else (reasons[i] or "after an error")
    reward, eff, first = score_stages(passed, qs, cfg["score"]["deployment_weight"])
    if err is not None:
        reward = 0.0                                   # an error of the task is not a score
    reached = 0
    for p in passed:
        if not p:
            break
        reached += 1
    stages = []
    metrics = {"progress_reached": float(reached), "progress_total": float(N),
               "deployment_mode_live": 1.0 if m.mode == "live" else 0.0,
               "deployment_mode_program": 1.0 if m.mode == "program" else 0.0,
               "facing_score": float(eff[-1]) if table[-1]["deployment"] else 0.0,
               "ledger_ok": 0.0 if any(f.code.startswith("ledger_") or f.code in ("record_unreadable", "illegal_order")
                                       for f in faults) else 1.0,
               "ledger_tail_dropped": 1.0 if tail_dropped else 0.0,
               "task_error": 1.0 if err else 0.0, "task_error_stage": float(err["stage"]) if err else 0.0,
               "works_fault": 1.0 if m.works_fault is not None else 0.0,
               "works_faults_total": float(sum(st.faults for st in m.stages)),
               "void_attempts_total": float(sum(st.voids for st in m.stages)),
               "episode_bound": 1.0 if episode_bound else 0.0,
               "forbidden_calls": float((rec or {}).get("forbidden_calls", 0) or 0),
               "service_starts": float(m.service_starts), "ledger_lines": float(len(events)),
               "gates_recomputed": float(recomputed), "gates_replayed_not_recomputed": float(replayed_only),
               # the gate lines of the session (every attempt's) that record a child ended by a published limit: a
               # measurement that did not complete. A finding, not a fault of the works: episode_clean does not read it
               "gates_with_child_limit": float(sum(1 for ev in events if ev["event"] == "gate" and
                                                   (ev.get("detail") or {}).get("child_limit")))}
    # the works' faults as whoever reads the result sees them
    metrics["works_faults"] = float(sum(st.faults for st in m.stages))
    metrics["works_faults_charged"] = float(sum(st.charged for st in m.stages))
    metrics["works_fault_shifts"] = 0.0
    # the works' faults by their class (the fault line's code; void, charged and chain-closing ones alike)
    for code in FAULT_CLASSES:
        metrics["fault_class_" + code] = float(sum(1 for st in m.stages for f in st.fault_log if f["code"] == code))
    # free and charged setup faults (after the session began, with no attempt in progress), and whether the episode
    # was clean: no fault of the works was charged (works_faults_charged, which counts every charged gate line and
    # every charged fault line, the deployment's and the setup faults' included, is 0)
    metrics["works_setup_faults_free"] = float(sum(st.setup_free for st in m.stages))
    metrics["works_setup_faults_charged"] = float(sum(st.setup_charged for st in m.stages))
    metrics["session_begun"] = 1.0 if m.begun is not None else 0.0
    # give-ups of a graded facility while the kit on the bench never began: nothing is charged, but more than
    # FAULT_LIMIT of them at one stage is not clean (the works stood in the engineer's way without charging anything)
    metrics["works_facility_giveups"] = float(sum(st.giveups for st in m.stages))
    many_giveups = any(st.giveups > FAULT_LIMIT for st in m.stages)
    # the deployment's grading may mark itself not clean (its metric deployment_clean 0.0: a shift stands after a
    # write of the grader failed in a way the grader cannot tell from the program's own): read where the deployment's
    # result carries it (the graded program's result, else the live gate's re-computation); absent: clean as before
    dep_flag = dep_metrics.get("deployment_clean")
    if dep_flag is None and table[-1]["deployment"]:
        dep_flag = rc_metrics.get(metric_name(N, table[-1]["key"], "deployment_clean"))
    dep_unclean = dep_flag is not None and float(dep_flag) == 0.0
    clean = metrics["works_faults_charged"] == 0.0 and not many_giveups and not dep_unclean and not err
    metrics["episode_clean"] = 1.0 if clean else 0.0
    # the parser children's write confinement: in every service start of the session, and in this verifier
    starts = [e for e in events if e["event"] == "service_start"]
    metrics["child_writes_confined"] = 1.0 if starts and all(
        "child_write_confinement" not in ((e.get("detail") or {}).get("skipped") or []) for e in starts) else 0.0
    metrics["verify_child_writes_confined"] = 1.0 if (cfg.get("child_write_confinement") != "off" and
                                                      _landlock_abi() >= 1) else 0.0
    metrics["verifier_locked"] = 0.0 if locked_n.get("skipped") else 1.0
    metrics["child_second_runs"] = float(sum(1 for v in vctxs for runs in v.child_runs if len(runs) > 1))
    metrics["service_ended_note"] = 1.0 if note is not None else 0.0
    metrics["verify_numeric_pins"] = 0.0 if locked_n.get("numeric_pins_late") else 1.0
    metrics["recompute_skipped_limit"] = float(sum(skipped_limit.values()))
    metrics["recompute_q_tolerance"] = float(tol)
    # which address space the re-computations' children had: the factor, or the verifier's hard limit when smaller
    metrics["recompute_mem_hard_limit_bytes"] = float(address_space_hard_limit() or 0)
    metrics["recompute_children_mem_at_hard_limit"] = float(sum(v.mem_rules.count("hard_limit") for v in vctxs))
    metrics["recompute_children_mem_factor"] = float(sum(v.mem_rules.count("factor") for v in vctxs))
    # the works' health: every facility's process starts and deaths, every stage's children
    for f in cfg["facilities"]:
        fs = [e for e in events if e["event"] == "facility_start" and (e.get("detail") or {}).get("facility") ==
              f["name"] and "boot" in (e.get("detail") or {})]
        nm = f["name"].replace("-", "_")
        metrics["facility_%s_starts" % nm] = float(len(fs))
        metrics["facility_%s_deaths" % nm] = float(sum(1 for e in fs if e["detail"].get("after") == "death"))
    sess_children = {}
    for e in events:
        if e["event"] in ("gate", "fault"):          # the lines that end an attempt carry the children run before them
            c = (e.get("detail") or {}).get("children") or {}
            t = sess_children.setdefault(e["stage"], [0, 0, 0])
            for i, k in enumerate(("children", "second_runs", "works")):
                v = c.get(k)
                if isinstance(v, int) and not isinstance(v, bool):
                    t[i] += v
    metrics["session_child_second_runs"] = float(sum(t[1] for t in sess_children.values()))
    metrics["session_child_works_ends"] = float(sum(t[2] for t in sess_children.values()))
    for k, v in rc_metrics.items():                   # a re-computation's metrics, with its stage's prefix
        metrics.setdefault(k, v)
    for k, v in dep_metrics.items():
        if k in _DEPLOYMENT_PLAIN:
            metrics[k] = v
        if k not in metrics:
            metrics["deployment_" + k if not k.startswith("deployment_") and k != "facing_score" else k] = v
    if "works_fault_shifts" not in dep_metrics:
        key = metric_name(N, table[-1]["key"], "works_fault_shifts")
        if key in rc_metrics:
            metrics["works_fault_shifts"] = rc_metrics[key]
    for i, st in enumerate(m.stages):
        state = st.state
        if err is not None and i >= err["stage"] - 1 and err["stage"] >= 1:
            state = "error" if i == err["stage"] - 1 else state
        stages.append({"n": st.n, "key": st.key, "title": st.title, "state": state, "passed": bool(passed[i]),
                       "q": float(eff[i]), "attempts": st.attempts_counted, "void_attempts": st.voids,
                       "faults": st.faults, "charged_faults": st.charged, "opened_s": st.opened_s,
                       "passed_s": st.passed_s, "reason": reasons[i]})
        metrics[metric_name(st.n, st.key, "pass")] = 1.0 if passed[i] else 0.0
        metrics[metric_name(st.n, st.key, "q")] = float(eff[i])
        metrics[metric_name(st.n, st.key, "attempts")] = float(st.attempts_counted)
        metrics[metric_name(st.n, st.key, "void")] = float(st.voids)
        metrics[metric_name(st.n, st.key, "charged")] = float(st.charged)
        if st.giveups:
            metrics[metric_name(st.n, st.key, "facility_giveups")] = float(st.giveups)
        c = sess_children.get(st.n, [0, 0, 0])
        metrics[metric_name(st.n, st.key, "children")] = float(c[0])
        metrics[metric_name(st.n, st.key, "child_second_runs")] = float(c[1])
        metrics[metric_name(st.n, st.key, "recompute_skipped_limit")] = float(skipped_limit.get(st.n, 0))
        if st.has_modes or st.practice is not None:
            ks = kit_records(st)
            stages[-1].update(kit_runs_record(st, ks))
            for k, v in kit_runs_metrics(st, ks).items():
                metrics[metric_name(st.n, st.key, k)] = v
    if dep_flag is not None:
        metrics.setdefault("deployment_clean", float(dep_flag))
    progress = {"schema": PROGRESS_SCHEMA, "task": cfg["task"], "total": N, "reached": reached,
                "first_not_passed": first, "mode": m.mode, "stages": stages,
                "episode": {"bound": episode_bound, "ledger": led_episode}}
    diag = "reached %d of %d stages" % (reached, N)
    if first:
        diag += "; first not passed: %d (%s)" % (first, table[first - 1]["key"])
    if err:
        diag += "; error of the task at stage %d: %s" % (err["stage"], err["code"])
    if locked_n.get("numeric_pins_late"):
        notes.append("numeric modules were imported before the verifier set its pins (%s)"
                     % ", ".join(locked_n["numeric_pins_late"]))
    if outside and require_regime == "real":
        notes.append("the folder holding the works' own package is not among the plugin folders (not locked)")
    if notes:
        diag += "; " + "; ".join(notes)
    if metrics["works_faults_charged"]:
        diag += "; not a clean episode: %d fault(s) of the works charged (run it again before its reward is reported)" \
            % int(metrics["works_faults_charged"])
    elif many_giveups:
        diag += "; not a clean episode: a graded facility gave up more than %d times at one stage without charging " \
                "anything (run it again before its reward is reported)" % FAULT_LIMIT
    elif dep_unclean:
        diag += "; not a clean episode: the deployment's grading marked itself not clean (deployment_clean 0; run it " \
                "again before its reward is reported)"
    elif not clean:
        diag += "; not a clean episode: the verdict carries an error of the task (run it again before its reward is " \
                "reported)"
    if metrics["gates_with_child_limit"]:
        diag += "; %d gate line(s) record a measurement that did not complete (a child process ended by the session's " \
                "limits; no fault of the works, and not part of whether the episode is clean)" \
                % int(metrics["gates_with_child_limit"])
    progress["episode"]["clean"] = clean
    store.close()
    return {"reward": float(reward), "metrics": metrics, "progress": progress, "diagnostic": diag,
            "task_error": err, "episode_clean": clean}


_DEPLOYMENT_PLAIN = ("works_fault_shifts",)        # deployment metrics also written without the prefix


def _landlock_abi():
    from .harden import landlock_abi
    try:
        return landlock_abi()
    except Exception:  # noqa: BLE001
        return 0


def exit_code(result):
    """The verifier's exit status for a result: 0, or 3 when the result carries an error of the task (the engine then
    fails the verification after the verdict was written: an error of the task is not a score)."""
    return 3 if result.get("task_error") else 0


def write_result(result, writer=None):
    """Write the verdict: `writer(obj)` (tests capture it), by default ale_verify.write (reward.json and the complete
    verification.json). The caller exits with exit_code(result)."""
    obj = {"reward": result["reward"], "metrics": dict(result["metrics"], reward_exact=result["reward"]),
           "progress": result["progress"], "diagnostic": result["diagnostic"],
           "episode_clean": bool(result.get("episode_clean", False)) and not result.get("task_error")}
    if result.get("task_error"):
        obj["task_error"] = result["task_error"]
    if writer is None:
        from ale_verify import write as writer
    writer(obj)
    return obj


def main(argv=None):
    """python -m msworks.verify --config works.json --state <state folder> --secret <secret file> --hidden <folder>
    [--regime real] [--plugin-path P ...]: evaluate, write the verdict, exit 0 (scored) or 3 (an error of the task)."""
    import argparse
    ap = argparse.ArgumentParser(prog="msworks.verify")
    ap.add_argument("--config", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--secret", required=True)
    ap.add_argument("--hidden", required=True)
    ap.add_argument("--regime", default="real")
    ap.add_argument("--plugin-path", action="append", default=[])
    a = ap.parse_args(argv)
    res = evaluate(a.config, a.state, a.secret, a.hidden, require_regime=a.regime, plugin_path=a.plugin_path,
                   episode_id=os.environ.get("ALE_EPISODE_ID") or None)
    write_result(res)
    return exit_code(res)


if __name__ == "__main__":
    import sys as _sys
    _sys.exit(main())
