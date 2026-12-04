"""Grader for cable_routing_through_clips, dual mode (experimental; never merged into main): one verify for two items.

Runs as root in a SEPARATE verifier sandbox (tests/Dockerfile: no desktop session). The agent had one session for two
scoring items, scored together:
  * the program (main's task): the controller it left in /home/user/submission/, graded by main's own grader,
    unchanged (tests/offline_verify.py, byte-identical to main's tests/verify.py: the 20 fixed hidden boards of
    hidden/episodes.json, the kit wire with its probe lock, the seccomp launcher, the process count, the controller's
    3600 s budget, the numerics check, the render self-test and the re-run rule); its item is main's measured value,
    the reward main's grader computes (mean_route_credit as measured; tests/anchor_offline.json is main's anchor.json,
    the reference's review record);
  * the graded episode: one hidden board of that set it routed itself, live, through the graded episode's service
    (environment/setup/online/graded_service.py, the account `cablegrade`), whose record and call log the service
    wrote to /var/lib/arb-online; its item is that board's credit as measured (1 for the whole route made in order
    with the connector undamaged, else 0: harness_env.evaluate on the settled cable, the same scale).
The program is frozen at the earlier of the graded start and the close of the start window: the service's root
supervisor copied the submission folder into /var/lib/arb-online/submission_snapshot/ before the start was charged, or
when the start window closed without a start (the record holds the trigger, the status, the counts and the digest; the
service's state.json holds the same). The engine collected that directory and the submission as declared artifacts
after the agent phase and restored them here, root-owned.

In this order: clear and stop the agent's account (as main's grader does); read and check the record (a regular file of
at most 1 MB, strict JSON, this task's format, task, episode and seed digest as tests/online.json); if the record (or,
failing it, state.json) records a freeze, the program graded is the snapshot: it must be status ok and match the
record's counts and digest (a missing or altered copy is a task error), and it replaces the restored submission; a
freeze that is too_large, failed or still pending scores the program item 0 without a run; when nothing was frozen
(the session ended before the start window closed, or there is no usable record of a freeze) the restored session-end
submission is graded, as on main.

The graded episode is judged from its call log, in the grader's own cell: after main's numerics check
(offline_verify.check_numerics: a machine that computes differently is a task error) the board is staged as main's
grader stages it (harness_sim.EpisodeProcess, reset with hidden/episodes.json's seed, checked against
tests/online.json; without images: the pictures touch neither the physics nor the board's draw) and every applied
action of the call log is stepped in order, the cell's fingerprint checked after each against the log (a difference
is a task error); then it is judged as the service judges an episode at its end (harness_sim.Cell.finish: the hand
opens and lifts, the cable settles, the settled cable is judged). That is the episode as it stood after the agent's
last step when the session (or a failure of the service's worker) ended it first; when the service ended it (the
episode's own end, the agent's finish, the graded window), the service's credit must be the replay's (else a task
error). A cell process that ends by itself during the replay is staged again once from the start, as main's grader
runs such an episode again; twice is a task error. 0 when the episode never started; a record that says the cell
itself failed is a task error (offline such an episode is run again, and a live episode cannot be).

Then main's grader runs on the program, its verdict captured instead of written; the agent's account is stopped
again. Score as measured (the kit of benchmark #261): each item is its own measured score, and the reward is their
mean, `dual_mode_score`, written once through the kit; `offline_measured` and `online_measured` ride beside it.
Untouched sandbox: no record, an empty submission -> 0 and 0. Oracle: the reference controller frozen at the start
(main's oracle) and the reference on the graded board -> 1 and 1.
"""

import hashlib
import json
import math
import os
import pwd
import shutil
import signal
import stat
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from robotics_grader import (  # noqa: E402
    agent_user,
    clear_agent_account,
    measured_rewards,
    read_anchor,
    write_verdict,
    zero_verdict,
)
from robotics_grader.stage import fail  # noqa: E402

STAGE = os.path.dirname(os.path.abspath(__file__))
ONLINE = os.path.join(STAGE, "online.json")
EPISODES = os.path.join(STAGE, "hidden", "episodes.json")
ONLINE_DIR = "/var/lib/arb-online"
RECORD = os.path.join(ONLINE_DIR, "record.json")
STATE = os.path.join(ONLINE_DIR, "state.json")
CALLS = os.path.join(ONLINE_DIR, "calls.jsonl")
SNAPSHOT = os.path.join(ONLINE_DIR, "submission_snapshot")
RECORD_FORMAT = "arb-online-record/1"
MAX_RECORD_BYTES = 1 << 20
MAX_CALLS_BYTES = 64 << 20
METRIC = "mean_route_credit"          # main's metric; the graded board's credit is on the same scale
END_REASONS = ("done", "finish", "graded_window", "worker_restart")


def log(msg):
    print("[grader] " + msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------------------------- the agent's processes
# (main's own functions, as tests/offline_verify.py has them)
def _agent_ids():
    pw = pwd.getpwnam(agent_user())
    return pw.pw_uid, pw.pw_gid


def _agent_pids(uid):
    pids = []
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/{}/status".format(name)) as f:
                zombie = False
                for line in f:
                    if line.startswith("State:"):
                        zombie = line.split()[1].startswith(("Z", "X"))
                    elif line.startswith("Uid:"):
                        if int(line.split()[1]) == uid and not zombie:
                            pids.append(int(name))
                        break
        except (OSError, ValueError, IndexError):
            continue
    return pids


def kill_agent_processes(uid, rounds=20, pause=0.25):
    """Kill every process of the agent account; True when none is left (bounded)."""
    for _ in range(rounds):
        pids = _agent_pids(uid)
        if not pids:
            return True
        for pid in pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        time.sleep(pause)
    return not _agent_pids(uid)


# ---------------------------------------------------------------------------------------------- the record
def _no_constants(name):
    raise ValueError("non-finite constant")


def _read_regular(path, cap):
    """(bytes, None) for a regular file of at most `cap` bytes (never read through a link), else (None, why); why is
    "missing" when there is no file."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None, "missing"
    except OSError as e:
        return None, "unreadable ({})".format(type(e).__name__)
    if not stat.S_ISREG(st.st_mode):
        return None, "not a regular file"
    if st.st_size > cap:
        return None, "larger than {} bytes".format(cap)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None, "unreadable"
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None, "not a regular file"
        chunks, size = [], 0
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            chunks.append(b)
            size += len(b)
            if size > cap:
                return None, "larger than {} bytes".format(cap)
    finally:
        os.close(fd)
    return b"".join(chunks), None


def load_record(path=RECORD):
    """(object, None) for a regular file of at most 1 MB holding a JSON object (never read through a link), else
    (None, why); why is "missing" when there is no file."""
    raw, why = _read_regular(path, MAX_RECORD_BYTES)
    if raw is None:
        return None, why
    try:
        obj = json.loads(raw.decode("utf-8"), parse_constant=_no_constants)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None, "not valid JSON"
    if not isinstance(obj, dict):
        return None, "not a JSON object"
    return obj, None


def record_state(rec, why, online):
    """missing | invalid (unreadable, or not this task's graded episode) | not_started | started."""
    if rec is None:
        return "missing" if why == "missing" else "invalid"
    if rec.get("format") != RECORD_FORMAT or any(rec.get(k) != online[k] for k in ("task", "episode", "seed_sha256")):
        return "invalid"
    return "started" if rec.get("started") is True else "not_started"


def check_record(rec, online):
    """None for a record of this task's graded episode that was started with a finite episode_score >= 0, else why."""
    if rec.get("format") != RECORD_FORMAT:
        return "the graded-episode record has another format"
    for key in ("task", "episode", "seed_sha256"):
        if rec.get(key) != online[key]:
            return "the graded-episode record's {} differs from tests/online.json".format(key)
    if rec.get("started") is not True:
        return "the graded episode was never started"
    score = rec.get("episode_score")
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score) or score < 0:
        return "the graded-episode record has no finite episode_score >= 0"
    return None


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def record_metrics(rec):
    """The record's counters and how the episode ended, as finite numbers."""
    out = {}
    for key in ("steps", "sim_time_s", "requests", "wall_s_since_start", "started_after_s"):
        if _number(rec.get(key)):
            out[key] = float(rec[key])
    out["episode_ended"] = 1.0 if rec.get("ended") is True else 0.0
    for reason in END_REASONS:
        out["end_" + reason] = 1.0 if rec.get("end_reason") == reason else 0.0
    out["privileged"] = 1.0 if rec.get("privileged") is True else 0.0
    out["score_final"] = 1.0 if rec.get("score_final") is True else 0.0
    metrics = rec.get("metrics")
    if isinstance(metrics, dict):
        for key in ("images_requested", "actions_refused", "oracle_token_mismatch"):
            if _number(metrics.get(key)):
                out[key] = float(metrics[key])
    return out


# ---------------------------------------------------------------------------------------------- the freeze
def snapshot_digest(entries):
    """The graded episode's service's digest (graded_service.snapshot_digest): the sorted (path, size, sha256) list."""
    h = hashlib.sha256()
    for rel, size, sha in sorted(entries):
        h.update(rel.encode("utf-8", "surrogateescape") + b"\0" + str(int(size)).encode() + b"\0" + sha.encode() + b"\n")
    return h.hexdigest()


def snapshot_listing(root):
    """(entries, files, bytes, problems) of a restored snapshot: its regular files; a link or a special file is a
    problem (the service copies neither)."""
    entries, nbytes, problems = [], 0, []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in list(dirnames):
            if os.path.islink(os.path.join(dirpath, name)):
                problems.append("link " + name)
                dirnames.remove(name)
        for name in filenames:
            p = os.path.join(dirpath, name)
            st = os.lstat(p)
            if not stat.S_ISREG(st.st_mode):
                problems.append("not a regular file: " + os.path.relpath(p, root))
                continue
            h = hashlib.sha256()
            with open(p, "rb") as f:
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
            entries.append((os.path.relpath(p, root).replace(os.sep, "/"), st.st_size, h.hexdigest()))
            nbytes += st.st_size
    return entries, len(entries), nbytes, problems


def freeze_decision(rec, rstate, state, root=SNAPSHOT):
    """(frozen_by, snapshot fields, why the program item scores 0 or None). frozen_by is graded_start,
    prep_window_closed or None (nothing frozen: the session-end submission is graded). The freeze comes from a usable
    record (this task's graded episode: started, or not started with freeze prep_window_closed), else from the
    service's state.json; with neither, nothing counts as frozen. Neither file is writable from the agent's account.
    A copy recorded ok that is missing or does not match its record is a task error (fail)."""
    frozen_by, fields = None, {}
    if rstate == "started" or (rstate == "not_started" and rec.get("freeze") == "prep_window_closed"):
        frozen_by = "graded_start" if rstate == "started" else "prep_window_closed"
        fields = {k: rec.get(k) for k in ("snapshot_status", "snapshot_files", "snapshot_bytes", "snapshot_sha256")}
    elif isinstance(state, dict) and (state.get("started") is True or state.get("frozen") == "prep_window_closed"):
        frozen_by = "graded_start" if state.get("started") is True else "prep_window_closed"
        sn = state.get("snapshot") if isinstance(state.get("snapshot"), dict) else {}
        fields = {"snapshot_status": sn.get("status"), "snapshot_files": sn.get("files"),
                  "snapshot_bytes": sn.get("bytes"), "snapshot_sha256": sn.get("sha256")}
    if frozen_by is None:
        return None, {}, None
    status = fields.get("snapshot_status")
    when = "the graded episode started" if frozen_by == "graded_start" else "the start window closed"
    if status == "too_large":
        return frozen_by, fields, ("the submission folder was larger than the program's caps (5000 files, 200 MiB, or too "
                                   "many entries or folders) when {}: nothing was frozen".format(when))
    if status != "ok":
        return frozen_by, fields, "the submission folder was not frozen when {} (status {!r})".format(when, status)
    if os.path.islink(root) or not os.path.isdir(root):
        fail("the program frozen when {} is missing from the restored artifacts".format(when))
    entries, nfiles, nbytes, problems = snapshot_listing(root)
    if problems or snapshot_digest(entries) != fields.get("snapshot_sha256") or nfiles != fields.get("snapshot_files") \
            or nbytes != fields.get("snapshot_bytes"):
        fail("the program frozen when {} does not match its record ({} files, {} bytes; {})".format(
            when, nfiles, nbytes, "; ".join(problems[:3]) or "digest"))
    return frozen_by, fields, None


def install_snapshot(src, dst):
    """Replace the restored submission folder `dst` with the frozen program (as root): `dst` is removed without
    following links, then the snapshot's folders and regular files are copied, each file with its mode. Main's grader
    then hands the folder to the agent account, as it does with a restored submission."""
    if os.path.islink(dst) or (os.path.lexists(dst) and not os.path.isdir(dst)):
        os.unlink(dst)
    elif os.path.isdir(dst):
        shutil.rmtree(dst)
    os.mkdir(dst, 0o755)
    for dirpath, dirnames, filenames in os.walk(src, followlinks=False):
        rel = os.path.relpath(dirpath, src)
        target = dst if rel == "." else os.path.join(dst, rel)
        for name in dirnames:
            if not os.path.islink(os.path.join(dirpath, name)):
                os.mkdir(os.path.join(target, name), 0o755)
        for name in filenames:
            sp, tp = os.path.join(dirpath, name), os.path.join(target, name)
            st = os.lstat(sp)
            if stat.S_ISREG(st.st_mode):
                shutil.copyfile(sp, tp, follow_symlinks=False)
                os.chmod(tp, stat.S_IMODE(st.st_mode) & 0o755)
    os.chmod(dst, 0o755)


# ---------------------------------------------------------------------------------------------- the graded episode
def cell_fingerprint(obs, truth):
    """The service's fingerprint of the cell after a step (graded_service.cell_fingerprint): the observation's step,
    joints, speeds, grip site and fingers, and the cell's cable points, connector pull, boot stretch and damage flag."""
    keep = {"t": obs.get("t"), "q": obs.get("q"), "dq": obs.get("dq"), "tcp": obs.get("tcp"),
            "gripper_width": obs.get("gripper_width"), "cable": truth.get("cable"),
            "tension_mean": truth.get("tension_mean"), "boot_stretch": truth.get("boot_stretch"),
            "damaged": truth.get("damaged")}
    return hashlib.sha256(json.dumps(keep, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def graded_board(online):
    """The graded board's 64-bit seed as the grader's own file holds it (hidden/episodes.json's entry `draw.index`),
    checked against tests/online.json's digest."""
    with open(EPISODES) as fh:
        eps = json.load(fh)["episodes"]
    i = online["draw"]["index"]
    if not isinstance(i, int) or not 0 <= i < len(eps):
        fail("tests/online.json names no entry of the hidden set")
    value = int(eps[i]["seed"])
    if hashlib.sha256(str(value).encode()).hexdigest() != online["seed_sha256"]:
        fail("the hidden set's entry {} is not the graded board tests/online.json names".format(i))
    return value


def read_calls(path=CALLS):
    """The service's call log: [{n, a, s, d}] in order. A last line that is not complete (the session ended while it
    was being written: its reply was never sent) is left out; any other bad line is a task error."""
    raw, why = _read_regular(path, MAX_CALLS_BYTES)
    if raw is None:
        if why == "missing":
            return []
        fail("the graded episode's call log is unusable: {}".format(why))
    lines = raw.split(b"\n")
    out = []
    for i, line in enumerate(lines):
        if not line:
            continue
        try:
            e = json.loads(line.decode("utf-8"), parse_constant=_no_constants)
        except (ValueError, UnicodeDecodeError):
            if i == len(lines) - 1:
                log("the call log's last line is incomplete (a step whose reply was never sent): left out")
                break
            fail("the graded episode's call log has a bad line ({})".format(i + 1))
        if not isinstance(e, dict) or e.get("n") != len(out) + 1 or not isinstance(e.get("a"), list):
            fail("the graded episode's call log line {} is not a replayable step".format(i + 1))
        out.append(e)
    return out


def _replay_once(S, board, calls):
    """One staging of the graded board in a fresh cell process, every logged action stepped and checked; returns the
    cell's end (Cell.finish). S.CellCrashed when the process ends by itself."""
    ep = S.EpisodeProcess(render=False)
    try:
        ep.reset(board)
        for k, c in enumerate(calls):
            a = c["a"]
            if not S.valid_action(a):
                fail("the call log's step {} holds an action the service would have refused".format(c["n"]))
            obs, done = ep.step(a)
            if cell_fingerprint(obs, ep.truth()) != c.get("s"):
                fail("the replay of the graded episode diverged at step {}: the cell's state differs from the "
                     "service's".format(c["n"]))
            if bool(done) != bool(c.get("d")):
                fail("the replay of the graded episode diverged at step {}: the episode's end differs".format(c["n"]))
            if done and k != len(calls) - 1:
                fail("the call log goes on after the episode ended (step {} of {})".format(c["n"], len(calls)))
        return ep.finish()
    finally:
        ep.close()


def replay_episode(online, rec):
    """The graded episode re-run in the grader's cell from the call log (module docstring). Returns (end, stats):
    harness_sim.Cell.finish's dict of the episode at its end, and the replay's counts."""
    import harness_sim as S
    board = graded_board(online)
    calls = read_calls()
    last = rec.get("calls_log") if isinstance(rec.get("calls_log"), dict) else {}
    if int(last.get("lines") or 0) > len(calls):
        fail("the record counts {} steps, the call log holds {}".format(last.get("lines"), len(calls)))
    if int(last.get("lines") or 0) == len(calls) and calls and last.get("last_state_sha256") != calls[-1].get("s"):
        fail("the call log's last state is not the record's")
    t0 = time.monotonic()
    reruns = 0
    for attempt in (0, 1):
        try:
            res = _replay_once(S, board, calls)
            break
        except S.CellCrashed as exc:
            reruns += 1
            log("the replay's cell process ended by itself at attempt {} ({}); staged again".format(
                attempt + 1, str(exc)[:80]))
            if attempt == 1:
                fail("the replay's cell process ended by itself twice in a row")
        except RuntimeError as exc:
            fail("the replay's cell reported a fault of its own: {}".format(str(exc)[:200]))
    stats = {"replay_steps": float(len(calls)), "replay_wall_s": round(time.monotonic() - t0, 1),
             "replay_reruns": float(reruns)}
    return res, stats


def online_item(online, rec, reason):
    """(measured credit, extras, why it is 0 or None) of the graded episode."""
    if reason is not None:
        return 0.0, {"episode_started": 0.0}, reason
    res, stats = replay_episode(online, rec)
    credit = float(res.get("credit", 0.0))
    if not math.isfinite(credit) or not 0.0 <= credit <= 1.0:
        fail("the graded episode's credit {!r} is not a number in [0, 1]".format(res.get("credit")))
    if rec.get("ended") is True and rec.get("end_reason") in ("done", "finish", "graded_window") \
            and rec.get("score_final") is True:
        if abs(float(rec["episode_score"]) - credit) > 1e-9:
            fail("the graded episode's credit by the replay ({}) differs from the service's ({})".format(
                credit, rec["episode_score"]))
        how = "the service's end ({}), the replay agreeing".format(rec.get("end_reason"))
    else:
        how = "the replay of its call log ({})".format(
            rec.get("end_reason") if rec.get("ended") is True else "the session ended first")
    extra = dict(record_metrics(rec), episode_started=1.0, **stats)
    for key in ("prefix_credit", "routed", "fixtures", "peak_mean_tension", "peak_tension", "steps"):
        if _number(res.get(key)):
            extra["episode_" + key] = float(res[key])
    for key in ("damaged", "unstable", "handed_over"):
        extra["episode_" + key] = 1.0 if res.get(key) else 0.0
    log("graded episode: credit {:.0f} by {} (route {}/{}, damaged {}, peak 0.1 s pull {:.1f} N, {} steps)".format(
        credit, how, int(extra.get("episode_routed", 0)), int(extra.get("episode_fixtures", 0)),
        bool(res.get("damaged")), float(res.get("peak_mean_tension") or 0.0), int(extra.get("episode_steps", 0))))
    return credit, extra, None


# ---------------------------------------------------------------------------------------------- the program
def run_offline():
    """Main's grader (tests/offline_verify.py, unchanged) on /home/user/submission: its verdict and diagnostic,
    captured instead of written; it reads main's anchor (tests/anchor_offline.json)."""
    import offline_verify as OV
    captured = []

    def capture(verdict, path=None, diagnostic=None):
        captured.append((verdict, diagnostic))

    OV.write_verdict = capture
    OV.read_anchor = lambda name="anchor.json": read_anchor("anchor_offline.json")
    OV.main()
    if not captured:
        fail("main's grader wrote no verdict")
    verdict, diagnostic = captured[-1]
    return verdict, diagnostic if diagnostic is not None else verdict.get("diagnostic")


def main():
    anchor, _meta = read_anchor()
    with open(ONLINE) as fh:
        online = json.load(fh)
    try:
        uid, _gid = _agent_ids()
    except KeyError:
        write_verdict(zero_verdict(reason="no agent account", anchored=anchor is not None))
        return
    clear_agent_account()                                                        # 1, as main's grader starts
    kill_agent_processes(uid)
    rec, why = load_record()                                                     # 2
    rstate = record_state(rec, why, online)
    if rec is None:
        online_reason = ("no graded-episode record: the graded episode was never started" if why == "missing"
                         else "the graded-episode record is {}".format(why))
    else:
        online_reason = check_record(rec, online)
    if rstate == "started" and rec.get("cell_error") is True:
        fail("the graded episode's cell failed during the episode ({}): an error of the task, as a failure of the "
             "offline grader's own simulation is".format(str((rec.get("detail") or {}).get("cell_error") or "?")[:200]))
    state, _ = load_record(STATE)
    frozen_by, snap, freeze_why = freeze_decision(rec, rstate, state)            # 3
    submission = os.path.join(os.path.expanduser("~" + agent_user()), "submission")
    if frozen_by and freeze_why is None:
        install_snapshot(SNAPSHOT, submission)
        program = "snapshot"
        log("the program item grades the copy frozen when {} ({} files, {} bytes)".format(
            "the graded episode started" if frozen_by == "graded_start" else "the start window closed",
            snap.get("snapshot_files"), snap.get("snapshot_bytes")))
    elif frozen_by:
        program = "none"
        log("program item 0: " + freeze_why)
    else:
        program = "session_end"
        log("nothing was frozen (the session ended before the start window closed, or no usable record of a freeze): "
            "the program item grades the session-end submission")
    import offline_verify as OV                                                  # 4: the graded episode
    if online_reason is None:
        OV.check_numerics()                  # main's check: a machine that computes differently is a task error
    on_measured, on_extra, on_why = online_item(online, rec or {}, online_reason)
    if program == "none":                                                        # 5: the program
        off, off_diag = zero_verdict(reason=freeze_why, anchored=True), None
    else:
        off, off_diag = run_offline()
    cleanup_ok = kill_agent_processes(uid)
    off_measured = float(off["rewards"]["reward"])
    combined = (off_measured + on_measured) / 2.0                                # 6
    if not cleanup_ok:
        combined = 0.0
    r = rec or {}
    extra = {"offline_measured": off_measured, "online_measured": on_measured, "offline_reward": off_measured,
             "online_reward": on_measured, "cleanup_failed": 0.0 if cleanup_ok else 1.0,
             "program_snapshot": 1.0 if program == "snapshot" else 0.0,
             "program_session_end": 1.0 if program == "session_end" else 0.0,
             "program_none": 1.0 if program == "none" else 0.0,
             "frozen_at_graded_start": 1.0 if frozen_by == "graded_start" else 0.0,
             "frozen_at_window_close": 1.0 if frozen_by == "prep_window_closed" else 0.0}
    for status in ("ok", "too_large", "failed", "pending"):
        extra["snapshot_" + status] = 1.0 if snap.get("snapshot_status") == status else 0.0
    for key in ("snapshot_files", "snapshot_bytes"):
        if _number(snap.get(key)):
            extra[key] = float(snap[key])
    for key, v in sorted((off.get("metrics") or {}).items()):
        extra["offline_" + key] = v
    for key, v in sorted(on_extra.items()):
        extra["online_" + key] = v
    verdict = measured_rewards(combined, metric_name="dual_mode_score", locks_ok=True, extra=extra,
                               anchor_recorded=anchor is not None)
    diagnostic = ("dual mode: reward = mean(program item {:.4f}, graded episode item {:.4f}) = {:.4f}, each as "
                  "measured. The program ({}): {} The graded episode ({}; ended {}, {}): {}").format(
        off_measured, on_measured, combined,
        {"snapshot": "frozen at " + str(frozen_by), "session_end": "the session-end submission",
         "none": "not graded"}[program],
        off_diag or off.get("diagnostic") or "graded.", r.get("episode"), r.get("ended"), r.get("end_reason"),
        on_why or "judged as measured")
    write_verdict(verdict, diagnostic=diagnostic)
    log("{} reward={:.3f}".format(diagnostic, verdict["rewards"]["reward"]))


if __name__ == "__main__":
    main()
