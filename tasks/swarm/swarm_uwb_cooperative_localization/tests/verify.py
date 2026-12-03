"""The grader. Runs as ROOT in a fresh separate verifier sandbox, after the agent is gone.

Pattern: artifact_rollout on a frozen hidden set of three 150 s flights (`tests/hidden/flights.json`).
For each hidden flight the grader generates the flight from its frozen 62-bit seed, verifies the
exact staged flight bytes and 10 Hz truth digest against `flights.json`, optionally writes
`_oracle_calib.json` when and only when `/home/user/submission/.oracle_token` matches
`tests/hidden/oracle_token.sha256`, runs `bash /home/user/submission/run.sh <flight_dir> <out_dir>`
deprivileged under `nonet` (BPF seccomp filter allowing `AF_UNIX` sockets only) and a clean
environment whitelist, kills any remaining processes of the agent account and sweeps agent-owned
`/tmp` entries before the next flight, and computes the pooled 3-D RMS position error across all
8 drones, 1500 instants, and 3 flights (36,000 rows, each capped at 10.0 m).
"""

import csv
import errno
import hashlib
import hmac
import json
import math
import os
import pwd
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

NUMERICS_PIN = {
    "OPENBLAS_CORETYPE": "Haswell",
    "OPENBLAS_L2_SIZE": "256",
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NPY_DISABLE_CPU_FEATURES": "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL",
}
for _k, _v in NUMERICS_PIN.items():
    os.environ[_k] = _v

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np  # noqa: E402

import flightio  # noqa: E402
import nonet  # noqa: E402
import world as W  # noqa: E402
from robotics_grader import (  # noqa: E402
    deprivileged,
    fail,
    ratio_rewards,
    read_anchor,
    require,
    stage_config,
    stage_dir,
    write_verdict,
    zero_verdict,
)
from robotics_grader.account import clear_agent_account  # noqa: E402
from robotics_grader.stage import agent_home, agent_user  # noqa: E402

VENV_PY = "/opt/venv/bin/python3"
CAP_M = 10.0
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
MAX_FIELD_CHARS = 4096
SET_FORMAT = "swarm_uwb_hidden_flights/1"
PAYLOAD_SEEDS = frozenset({11, 22, 33})
REHEARSAL_SEED_RANGE = (1000, 1100)


def child_env(home, user, tmpdir):
    env = {
        "PATH": "/opt/venv/bin:/usr/local/bin:/usr/bin:/bin",
        "HOME": home,
        "USER": user,
        "LOGNAME": user,
        "TMPDIR": tmpdir,
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "MPLBACKEND": "Agg",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    env.update(NUMERICS_PIN)
    return env


def _proc_state(pid):
    try:
        with open("/proc/{}/status".format(pid)) as fh:
            for line in fh:
                if line.startswith("State:"):
                    return line.split()[1]
    except OSError:
        return ""
    return ""


def _live_uid_pids(uid):
    out = []
    my_pid = os.getpid()
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        pid = int(name)
        if pid == my_pid:
            continue
        try:
            st = os.stat("/proc/{}".format(pid))
        except OSError:
            continue
        if st.st_uid != uid:
            continue
        state = _proc_state(pid)
        if state and state not in ("Z", "X"):
            out.append(pid)
    return out


def stop_account(uid):
    """Kill stray agent processes at verify start; freeze stubborn desktop survivors with SIGSTOP."""
    pids = _live_uid_pids(uid)
    if not pids:
        return set()
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    deadline = time.time() + 1.0
    while time.time() < deadline and _live_uid_pids(uid):
        time.sleep(0.05)
    survivors = _live_uid_pids(uid)
    if not survivors:
        return set()
    frozen = set()
    for pid in survivors:
        try:
            os.kill(pid, signal.SIGSTOP)
            frozen.add(pid)
        except OSError:
            pass
    deadline = time.time() + 1.0
    while time.time() < deadline:
        running = [p for p in _live_uid_pids(uid) if _proc_state(p) not in ("T", "t")]
        if not running:
            break
        for p in running:
            try:
                os.kill(p, signal.SIGSTOP)
                frozen.add(p)
            except OSError:
                pass
        time.sleep(0.05)
    still = [p for p in _live_uid_pids(uid) if _proc_state(p) not in ("T", "t")]
    require(not still, "agent account has unstoppable running process(es) before grading")
    if frozen:
        print("[grader] froze {} pre-existing survivor process(es) of agent account".format(len(frozen)),
              file=sys.stderr, flush=True)
    return frozen


def kill_flight_procs(uid, frozen_pids):
    """Terminate every non-frozen process of the agent account after a flight."""
    for sig in (signal.SIGKILL, signal.SIGKILL):
        targets = [p for p in _live_uid_pids(uid) if p not in frozen_pids]
        if not targets:
            return
        for pid in targets:
            try:
                os.kill(pid, sig)
            except OSError:
                pass
        time.sleep(0.05)


def sweep_agent_tmp(uid):
    """Remove agent-owned entries in world-writable temporary directories between flights."""
    for base in ("/tmp", "/var/tmp", "/dev/shm", "/run/lock"):
        if not os.path.isdir(base):
            continue
        for name in os.listdir(base):
            full = os.path.join(base, name)
            try:
                st = os.lstat(full)
            except OSError:
                continue
            if st.st_uid != uid:
                continue
            try:
                if stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode):
                    shutil.rmtree(full, ignore_errors=True)
                else:
                    os.unlink(full)
            except OSError:
                pass


def flight_digest(flight_dir, truth):
    """Canonical sha256 over staged flight files and 10 Hz truth positions."""
    h = hashlib.sha256()
    names = ["site.json", "flight.json", "uwb.csv"] + [
        "drone_{}.csv".format(i) for i in range(W.N_DRONES)
    ]
    for name in names:
        p = os.path.join(flight_dir, name)
        with open(p, "rb") as fh:
            data = fh.read()
        h.update(name.encode("ascii") + b"\0" + str(len(data)).encode("ascii") + b"\0")
        h.update(data)
    _, P = flightio.truth_samples(truth)
    arr = np.ascontiguousarray(np.round(P, 6), dtype="<f8")
    h.update(b"truth_P\0" + str(arr.shape).encode("ascii") + b"\0")
    h.update(arr.tobytes())
    return h.hexdigest()


def oracle_token_ok(submission_dir):
    tok_hash_path = os.path.join(stage_dir(), "hidden", "oracle_token.sha256")
    require(os.path.isfile(tok_hash_path), "missing hidden/oracle_token.sha256")
    with open(tok_hash_path, encoding="utf-8") as fh:
        expected = fh.read().strip()
    require(len(expected) == 64, "malformed hidden/oracle_token.sha256")
    cand_path = os.path.join(submission_dir, ".oracle_token")
    if os.path.islink(submission_dir) or not os.path.isdir(submission_dir):
        return False
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(cand_path, flags)
    except OSError:
        return False
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size == 0 or st.st_size > 256:
            return False
        raw = os.read(fd, 257)
    finally:
        os.close(fd)
    try:
        text = raw.decode("ascii").strip()
    except UnicodeDecodeError:
        return False
    if not text:
        return False
    got = hashlib.sha256(text.encode("ascii")).hexdigest()
    return hmac.compare_digest(got, expected)


def run_preflight_checks(home, user):
    py = VENV_PY if os.path.isfile(VENV_PY) else sys.executable
    tmp = tempfile.mkdtemp(prefix="swarm-pre-", dir="/tmp")
    pw = pwd.getpwnam(user)
    os.chown(tmp, pw.pw_uid, pw.pw_gid)
    os.chmod(tmp, 0o700)
    env = child_env(home, user, tmp)

    def _run_depriv(argv, timeout=30.0):
        out_path = os.path.join(tmp, "pre.out")
        with open(out_path, "wb") as out_fh, open(os.devnull, "rb") as devnull:
            proc = deprivileged(
                argv, cwd="/", env=env, stdin=devnull, stdout=out_fh, stderr=subprocess.STDOUT,
                start_new_session=True, clear_account=False,
            )
            try:
                proc.wait(timeout=timeout)
            except Exception:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass
                proc.wait()
                raise
        with open(out_path, "rb") as ofh:
            data = ofh.read(65536).decode("utf-8", errors="replace")
        return proc.returncode, data

    try:
        ok, detail = nonet.selftest(_run_depriv, py, timeout=30.0)
        require(ok, detail)
        num_json = os.path.join(stage_dir(), "numerics.json")
        require(os.path.isfile(num_json), "missing tests/numerics.json")
        with open(num_json, encoding="utf-8") as nfh:
            expected = json.load(nfh)["math"]
        chk_src = os.path.join(stage_dir(), "numerics_check.py")
        chk = os.path.join(tmp, "numerics_check.py")
        shutil.copyfile(chk_src, chk)
        os.chmod(chk, 0o644)
        rc, out_text = _run_depriv(nonet.nonet_argv([py, "-I", "-B", chk], py), timeout=30.0)
        require(rc == 0, "numerics_check failed (exit {}): {}".format(rc, out_text[-200:]))
        lines = [ln.strip() for ln in out_text.splitlines() if ln.strip().startswith("{")]
        require(bool(lines), "numerics_check produced no JSON line")
        got = json.loads(lines[-1])
        diff = [k for k in sorted(set(expected) | set(got)) if expected.get(k) != got.get(k)]
        require(not diff, "numerics fingerprint mismatch on part(s): {}".format(", ".join(diff)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def load_hidden_set(config):
    set_path = os.path.join(stage_dir(), "hidden", "flights.json")
    require(os.path.isfile(set_path), "missing tests/hidden/flights.json")
    try:
        with open(set_path, encoding="utf-8") as sfh:
            data = json.load(sfh)
    except (OSError, ValueError) as exc:
        fail("unreadable tests/hidden/flights.json ({})".format(type(exc).__name__))
    require(data.get("format") == SET_FORMAT, "unexpected hidden set format")
    world_path = os.path.join(stage_dir(), "world.py")
    with open(world_path, "rb") as wfh:
        world_sha = hashlib.sha256(wfh.read()).hexdigest()
    require(data.get("world_sha256") == world_sha, "world.py differs from frozen hidden set")
    flights = data.get("flights")
    expected_n = int(config.get("flights", 3))
    require(isinstance(flights, list) and len(flights) == expected_n, "hidden set flight count mismatch")
    seeds = set()
    for idx, entry in enumerate(flights):
        require(isinstance(entry, dict) and entry.get("cell") == idx, "hidden set cell order mismatch")
        seed = entry.get("seed")
        require(type(seed) is int and (1 << 32) <= seed < (1 << 62), "invalid hidden flight seed range")
        require(seed not in PAYLOAD_SEEDS, "hidden seed collides with payload seed")
        require(not (REHEARSAL_SEED_RANGE[0] <= seed < REHEARSAL_SEED_RANGE[1]),
                "hidden seed collides with rehearsal range")
        fsha = entry.get("flight_sha256", "")
        require(isinstance(fsha, str) and len(fsha) == 64, "missing hidden flight digest")
        seeds.add(seed)
    require(len(seeds) == expected_n, "duplicate seeds in hidden set")
    return flights


def read_estimates(out_dir, n_steps, n_drones):
    """(D, n_steps, 3) estimates; NaN where missing or unusable. Never raises on hostile CSV."""
    est = np.full((n_drones, n_steps, 3), np.nan)
    if os.path.islink(out_dir) or not os.path.isdir(out_dir):
        return est, "no usable trajectories.csv"
    path = os.path.join(out_dir, "trajectories.csv")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.ENOENT, errno.ENOTDIR, errno.EACCES):
            return est, "no usable trajectories.csv"
        return est, "trajectories.csv open error"
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size <= 0 or st.st_size > MAX_OUTPUT_BYTES:
            os.close(fd)
            return est, "no usable trajectories.csv"
        csv.field_size_limit(MAX_FIELD_CHARS)
        with os.fdopen(fd, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    t = float(row["t_s"])
                    d_f = float(row["drone"])
                    x = float(row["x_m"])
                    y = float(row["y_m"])
                    z = float(row["z_m"])
                except (KeyError, TypeError, ValueError, OverflowError):
                    continue
                if not (math.isfinite(t) and math.isfinite(d_f)
                        and math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
                    continue
                if not (-1e6 <= t <= 1e6 and -16.0 <= d_f <= 32.0):
                    continue
                i = int(d_f)
                if d_f != i or not (0 <= i < n_drones):
                    continue
                k = int(round(t * 10.0))
                if 0 <= k < n_steps and abs(t * 10.0 - k) < 0.05:
                    est[i, k] = (x, y, z)
    except (OSError, csv.Error, UnicodeDecodeError, MemoryError, RecursionError) as exc:
        return est, "trajectories.csv unreadable ({})".format(type(exc).__name__)
    return est, "ok"


def run_flight(idx, truth, sensors, expected_sha, duration, config, privileged, frozen_pids):
    home = agent_home()
    user = agent_user()
    submission = os.path.join(home, "submission")
    entry = os.path.join(submission, "run.sh")
    pw = pwd.getpwnam(user)
    py = VENV_PY if os.path.isfile(VENV_PY) else sys.executable

    work = tempfile.mkdtemp(prefix="swarm-grade-f{}-".format(idx), dir="/tmp")
    os.chmod(work, 0o755)
    flight = os.path.join(work, "flight")
    out = os.path.join(work, "out")
    sub_tmp = os.path.join(work, "tmp")
    log_file = os.path.join(work, "run.log")
    try:
        flightio.write_flight(flight, sensors, duration)
        actual_sha = flight_digest(flight, truth)
        require(actual_sha == expected_sha, "hidden flight {} digest mismatch on this host".format(idx))
        if privileged:
            priv_path = os.path.join(flight, "_oracle_calib.json")
            with open(priv_path, "w", encoding="utf-8") as pf:
                json.dump(W.oracle_calibration(truth=truth, sensors=sensors), pf)
            os.chmod(priv_path, 0o644)
        for root, dirs, files in os.walk(flight):
            os.chown(root, 0, 0)
            os.chmod(root, 0o755)
            for name in files:
                fp = os.path.join(root, name)
                os.chown(fp, 0, 0)
                os.chmod(fp, 0o644)
        os.makedirs(out)
        os.chown(out, pw.pw_uid, pw.pw_gid)
        os.chmod(out, 0o700)
        os.makedirs(sub_tmp)
        os.chown(sub_tmp, pw.pw_uid, pw.pw_gid)
        os.chmod(sub_tmp, 0o700)

        env = child_env(home, user, sub_tmp)
        budget = float(config.get("program_timeout_s", 600))
        argv = nonet.nonet_argv(["/bin/bash", entry, flight, out], py)
        started = time.time()
        with open(os.devnull, "rb") as devnull, open(log_file, "wb") as log_fh:
            proc = deprivileged(
                argv, cwd=submission, env=env, stdin=devnull,
                stdout=log_fh, stderr=subprocess.STDOUT,
                start_new_session=True, clear_account=False,
            )
            try:
                proc.wait(timeout=budget)
                note = "exit {} after {:.0f} s".format(proc.returncode, time.time() - started)
            except Exception:
                note = "exceeded its {:.0f} s budget".format(budget)
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                pass
            proc.wait()

        kill_flight_procs(pw.pw_uid, frozen_pids)
        n_steps = int(round(duration * 10.0))
        est, status = read_estimates(out, n_steps, W.N_DRONES)
    finally:
        shutil.rmtree(work, ignore_errors=True)
        sweep_agent_tmp(pw.pw_uid)
    return est, "{}; {}".format(note, status)


def main():
    config = stage_config()
    anchor, anchor_meta = read_anchor()
    home = agent_home()
    user = agent_user()
    pw = pwd.getpwnam(user)

    clear_agent_account()
    frozen_pids = stop_account(pw.pw_uid)
    sweep_agent_tmp(pw.pw_uid)
    run_preflight_checks(home, user)
    hidden_flights = load_hidden_set(config)

    submission = os.path.join(home, "submission")
    entry = os.path.join(submission, "run.sh")
    if (os.path.islink(submission) or not os.path.isdir(submission)
            or os.path.islink(entry) or not os.path.isfile(entry)):
        write_verdict(zero_verdict(reason="no regular file /home/user/submission/run.sh",
                                   anchored=anchor is not None))
        return

    privileged = oracle_token_ok(submission)
    duration = float(config.get("flight_seconds", 150.0))
    errors, notes, answered = [], [], 0
    per_flight = []
    for f, item in enumerate(hidden_flights):
        g = np.random.default_rng(int(item["seed"]))
        truth = W.generate_flight(g, duration)
        sensors = W.simulate_sensors(g, truth)
        est, note = run_flight(f, truth, sensors, item["flight_sha256"], duration, config,
                               privileged, frozen_pids)
        _, P = flightio.truth_samples(truth)
        err = np.linalg.norm(est - P, axis=2)
        ok = np.isfinite(err)
        answered += int(ok.sum())
        err = np.where(ok, np.minimum(err, CAP_M), CAP_M)
        errors.append(err.ravel())
        rmse_f = float(np.sqrt(np.mean(err ** 2)))
        require(math.isfinite(rmse_f), "non-finite per-flight RMSE")
        per_flight.append(rmse_f)
        notes.append("flight {}: {}; {:.1%} answered".format(f, note, ok.mean()))
        print("[grader] " + notes[-1], file=sys.stderr, flush=True)

    diagnostic = " | ".join(notes)
    total = sum(len(e) for e in errors)
    ans_frac = answered / float(total)
    if answered == 0:
        write_verdict(zero_verdict(reason="no usable estimate in any flight",
                                   anchored=anchor is not None,
                                   extra={"answered_fraction": 0.0}),
                      diagnostic=diagnostic)
        return
    measured = float(np.sqrt(np.mean(np.concatenate(errors) ** 2)))
    worst = float(max(per_flight))
    require(math.isfinite(measured) and math.isfinite(worst) and math.isfinite(ans_frac),
            "non-finite aggregate metric")
    if anchor is not None and measured >= CAP_M - 1e-12:
        write_verdict(zero_verdict(reason="pooled capped RMSE reached 10.0 m cap",
                                   anchored=True,
                                   extra={"answered_fraction": ans_frac,
                                          "position_rmse_m": measured,
                                          "worst_flight_rmse_m": worst}),
                      diagnostic=diagnostic)
        return
    verdict = ratio_rewards(
        measured, anchor,
        cap=config.get("scoring_cap", 1.5),
        higher_is_better=anchor_meta.get("direction", "lower") == "higher",
        metric_name="position_rmse_m",
        extra=dict(answered_fraction=ans_frac,
                   worst_flight_rmse_m=worst),
        full_at=anchor_meta.get("full_at", 1.0),
    )
    write_verdict(verdict, diagnostic=diagnostic)
    print("[grader] measured={:.4f} ratio={:.4f} reward={:.4f}".format(
        measured, verdict["metrics"]["ratio"], verdict["rewards"]["reward"]),
        file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
