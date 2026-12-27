"""The works service: start it once, as root, from the task's setup, before the agent's session.

    env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME=/nonexistent \\
        <python> -I -B <package>/run_service.py

with the configuration's path in the environment variable MSWORKS_CONFIG and the engine's episode id in ALE_EPISODE_ID:
every account can read a process's command line, only root the environment of a root process (so the setup does not
write them as arguments of `env` either). `--config <works.json>` and `--episode-id <id>` name the two on the command
line instead (tests, a development start); with `--config` neither variable is read.

It returns once the service serves (exit 0) or failed to
start (exit 1); the service itself is a detached daemon (setsid, stdio on /dev/null) that runs through the session.

Processes and accounts (the real regime):
  supervisor  root, `msworks-sup`: PR_SET_NO_NEW_PRIVS and a seccomp filter under which only AF_UNIX sockets can be
              made, trimmed capabilities; binds the sockets in the root-owned run folder, forks and restarts the
              worker (bounded), freezes hand-ins, delivers files into the agent's home, runs parser children. It never
              reads the task secret or the hidden data and never accepts a connection (module supervisor).
  worker      forked as root, `msworks-wkr`: reads the task secret and copies the hidden data for the service's
              account, drops to that account irreversibly (not dumpable, no core files), checks that no inet socket
              can be made, imports the gate plugins, replays the ledger and serves works.sock (module worker).
  facilities  processes of the worker, the same account (module facility_host).
  children    parser processes run by the supervisor as the child account, no socket at all (module childrun).

Paths (configuration `paths`): run_dir (root, 0755: works.sock and the facilities' sockets, 0666), state_dir
(the service account's, 0700, in a root-owned parent: ledger.jsonl, record.json, state.json, snapshots/<digest>.tar,
acceptance/, state/, outbox/, logs; declared an artifact of the task), hidden_copy (the service account's, 0700; not an
artifact), snap_work (root, 0711; not an artifact): handin/ (root, 0711) with the gate-side copy of every frozen
hand-in (handin/<stage>/<attempt>/, the parser account's, 0700: the service account cannot read agent files) and
results/ (the service account's, 0700: the parser children's result files) and cache/ (the service account's, 0700:
trees the works unpack for their own use, `ctx.cache_dir`; removed when the service ends) and practice_cache/ (the
service account's, 0700: one kit cache per practice facility, a sibling of cache/; removed when the service ends),
child_root (root, 0711: the parser children's job folders), handin and works (the agent's).

The development regime (`--dev-root DIR`, any account): the same processes and files under DIR, the privilege steps
skipped and listed in the ledger's first event. `--foreground` keeps the supervisor in the calling process (tests).
"""

import argparse
import os
import pwd
import select
import stat
import sys
import time
import traceback

__all__ = ["start", "main"]


def _ids(cfg):
    from .supervisor import Ids
    if cfg["regime"] == "dev":
        me = (os.getuid(), os.getgid())
        return Ids(me, me, me)
    acc = cfg["accounts"]
    out = []
    for k in ("service", "agent", "child"):
        pw = pwd.getpwnam(acc[k])
        out.append((pw.pw_uid, pw.pw_gid))
    svc, agent, child = out
    if 0 in (svc[0], agent[0], child[0]):
        raise RuntimeError("no account of the service may be root")
    if len({svc[0], agent[0], child[0]}) != 3:
        raise RuntimeError("the service, the agent and the children need three different accounts")
    from .supervisor import Ids as _Ids
    return _Ids(svc, agent, child)


def _prepare(cfg, ids):
    from .store import atomic_write_json, secure_dir
    from .supervisor import cache_root, handin_root, practice_cache_root, results_root
    real = cfg["regime"] == "real"
    p = cfg["paths"]
    os.umask(0o077)
    if not real:
        for k in ("run_dir", "state_dir", "hidden_copy", "child_root", "snap_work"):
            os.makedirs(os.path.dirname(p[k]), exist_ok=True)
        os.makedirs(os.path.dirname(p["handin"]), exist_ok=True)
        os.makedirs(os.path.dirname(p["works"]), exist_ok=True)
        secure_dir(p["run_dir"], 0o755)
        secure_dir(p["state_dir"], 0o700)
        secure_dir(p["hidden_copy"], 0o700)
        secure_dir(p["child_root"], 0o711)
        secure_dir(p["snap_work"], 0o711)
        secure_dir(handin_root(p), 0o711)
        secure_dir(results_root(p), 0o700)
        secure_dir(cache_root(p), 0o700)
        secure_dir(practice_cache_root(p), 0o700)
    else:
        for k in ("run_dir", "state_dir", "hidden_copy", "child_root", "snap_work"):
            parent = os.path.dirname(p[k].rstrip("/"))
            os.makedirs(parent, exist_ok=True)
            pst = os.lstat(parent)
            if pst.st_uid != 0 or (pst.st_mode & 0o022) or not stat.S_ISDIR(pst.st_mode):
                raise RuntimeError("%s must be a root-owned folder nobody else can write" % parent)
        secure_dir(p["run_dir"], 0o755, 0, 0)
        secure_dir(p["state_dir"], 0o700, *ids.service)
        secure_dir(p["hidden_copy"], 0o700, *ids.service)
        secure_dir(p["child_root"], 0o711, 0, 0)
        secure_dir(p["snap_work"], 0o711, 0, 0)
        secure_dir(handin_root(p), 0o711, 0, 0)            # each attempt's copy below is the parser account's
        secure_dir(results_root(p), 0o700, *ids.service)
        secure_dir(cache_root(p), 0o700, *ids.service)           # the works' cache (outside the record)
        secure_dir(practice_cache_root(p), 0o700, *ids.service)  # its sibling: the practice facilities' caches
    sp = os.path.join(p["state_dir"], "state.json")
    if not os.path.lexists(sp):                        # the session clock's anchor, at the service's first start
        atomic_write_json(sp, {"anchor_monotonic": time.monotonic(), "anchor_utc": time.time(),
                               "task": cfg["task"]})
        if real:
            os.chown(sp, *ids.service)


def _close_fds(keep):
    for fd in range(3, 1024):
        if fd not in keep:
            try:
                os.close(fd)
            except OSError:
                pass


def start(config_path, dev_root=None, foreground=False, episode_id=None):
    from .config import check_episode_id, load_config
    from .supervisor import run_supervisor
    from .worker import worker_main
    try:
        cfg = load_config(config_path, dev_root=dev_root)
        cfg["episode_id"] = check_episode_id(episode_id)
        if cfg["regime"] == "real" and os.geteuid() != 0:
            print("works service: the real regime starts as root (or use --dev-root)", file=sys.stderr)
            return 2
        ids = _ids(cfg)
        _prepare(cfg, ids)
    except Exception as exc:  # noqa: BLE001
        print("works service: configuration error: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        return 1
    r, w = os.pipe()
    if foreground:
        pid = os.fork()
        if pid == 0:
            os.close(r)
            try:
                run_supervisor(cfg, ids, w, worker_main)
            finally:
                os._exit(1)
        os.close(w)
        import signal

        def forward(signum, frame):                   # the supervisor ends first: this process waits for it
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        signal.signal(signal.SIGTERM, forward)
        signal.signal(signal.SIGINT, forward)
        status, why = _wait_ready(r, cfg)
        if status != b"R":
            print("works service: failed to start%s" % (": " + why if why else ""), file=sys.stderr, flush=True)
            _wait_child(pid)
            return 1
        print("works service: ready", flush=True)
        return 0 if _wait_child(pid) == 0 else 1
    pid = os.fork()
    if pid == 0:
        os.close(r)
        os.setsid()
        if os.fork() > 0:
            os._exit(0)
        devnull = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(devnull, fd)
        if devnull > 2:
            os.close(devnull)
        _close_fds({w})
        os.chdir("/")
        for k in list(os.environ):
            if k not in ("PATH", "LANG", "HOME"):
                del os.environ[k]
        try:
            run_supervisor(cfg, ids, w, worker_main)
        except Exception:  # noqa: BLE001
            try:
                from .store import Log
                Log(os.path.join(cfg["paths"]["state_dir"], "supervisor.log")).write(
                    kind="supervisor_crashed", tb=traceback.format_exc(limit=20))
            except Exception:  # noqa: BLE001
                pass
        finally:
            os._exit(1)
    os.close(w)
    os.waitpid(pid, 0)
    status, why = _wait_ready(r, cfg)
    if status == b"R":
        print("works service: ready", file=sys.stderr)
        return 0
    print("works service: failed to start%s (the service's own log has the details)" % (": " + why if why else ""),
          file=sys.stderr)
    return 1


def _wait_child(pid):
    while True:
        try:
            _, code = os.waitpid(pid, 0)
            return code
        except InterruptedError:
            continue
        except KeyboardInterrupt:
            continue
        except ChildProcessError:
            return -1


def _wait_ready(r, cfg):
    """(the supervisor's first byte: b"R" ready, b"F" failed, b"" nothing in time; the reason of a failed start)."""
    deadline = time.monotonic() + float(cfg["start_timeout_s"])
    status, why = b"", ""
    while time.monotonic() < deadline:
        ready, _, _ = select.select([r], [], [], max(0.0, deadline - time.monotonic()))
        if ready:
            status = os.read(r, 1)
            break
    if status == b"F":
        data = b""
        t_end = time.monotonic() + 5.0
        while len(data) < 1000 and time.monotonic() < t_end:
            ready, _, _ = select.select([r], [], [], 0.5)
            if not ready:
                continue
            b = os.read(r, 1000)
            if not b:
                break
            data += b
        why = data.decode("utf-8", "replace").strip()[:500]
    os.close(r)
    return status, why


def main(argv=None):
    ap = argparse.ArgumentParser(description="the works service (the real regime starts as root from the setup)")
    ap.add_argument("--config", default=None, help="the configuration file (default: the file the environment "
                    "variable MSWORKS_CONFIG names, and then the episode id is ALE_EPISODE_ID's)")
    ap.add_argument("--dev-root", default=None, help="the development regime: every path under this folder")
    ap.add_argument("--foreground", action="store_true", help="keep the supervisor in this process")
    ap.add_argument("--episode-id", default=None, help="the engine's episode id (setup's ALE_EPISODE_ID): the ledger "
                    "is bound to it")
    args = ap.parse_args(argv)
    config, episode_id = args.config, args.episode_id
    if config is None:                                 # the task's setup: nothing of it on the command line
        config = os.environ.get("MSWORKS_CONFIG") or None
        if episode_id is None:
            episode_id = os.environ.get("ALE_EPISODE_ID")
    if config is None:
        ap.error("no configuration: --config, or the environment variable MSWORKS_CONFIG")
    return start(config, dev_root=args.dev_root, foreground=args.foreground, episode_id=episode_id)


if __name__ == "__main__":
    sys.exit(main())
