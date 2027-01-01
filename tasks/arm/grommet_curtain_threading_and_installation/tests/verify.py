"""The mean of the offline curtain program item and the single live graded episode.

The protected call log allows replaying and settling an episode even if the
session ended without calling finish(). The program item runs independently on
the frozen submission copy through tests/offline_verify.py on the full hidden set.
"""

import hashlib
import json
import math
import os
import pwd
import shutil
import stat
import subprocess
import sys
import time

sys.dont_write_bytecode = True

STAGE_DIR = os.environ.get("ALE_STAGE_DIR", os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, STAGE_DIR)

from robotics_grader.account import clear_agent_account  # noqa: E402
from robotics_grader.stage import secure_exec_path  # noqa: E402
from robotics_grader import fail, measured_rewards, read_anchor  # noqa: E402
from robotics_grader import write_verdict as kit_write_verdict  # noqa: E402
from robotics_grader.scoring import SCORE_TOLERANCE  # noqa: E402

HOME = os.environ.get("ALE_HOME", "/home/user")
AGENT_USER = os.path.basename(HOME.rstrip("/")) or "user"
SUBMISSION = os.path.join(HOME, "submission")
ONLINE_DIR = os.environ.get("ARB_ONLINE_DIR", "/var/lib/arb-online")
SNAPSHOT = os.path.join(ONLINE_DIR, "submission_snapshot")
WORK = os.environ.get("ARB_DUAL_WORK") or ("/opt/arb-verify/dual" if os.getuid() == 0 else os.path.join(STAGE_DIR, "dual"))
RECORD_MAX_BYTES = 1_000_000
END_REASONS = ("done", "finish", "graded_window", "worker_restart", "call_limit")
METRIC = "curtain_installation"


def log(msg):
    print(msg, file=sys.stderr, flush=True)


# ---------------------------------------------------------------------------------------------- 1. the agent's processes
def stop_agent():
    secure_exec_path()
    if os.getuid() != 0:
        return 0, 0
    report = clear_agent_account()
    if report.get("left"):
        fail("the dedicated controller account is still busy")
    return int(report.get("killed", 0)), 0

def _reject_constant(name):
    raise ValueError("non-finite number %s" % name)


def _unique(fields):
    obj = {}
    for key, value in fields:
        if key in obj:
            raise ValueError("duplicate metadata field")
        obj[key] = value
    return obj


def _finite(text):
    number = float(text)
    if not math.isfinite(number):
        raise ValueError("invalid decimal")
    return number


def same_instance(obj, online):
    return isinstance(obj, dict) and all(type(obj.get(k)) is type(online[k]) and obj.get(k) == online[k]
                                         for k in ("format", "task", "episode", "seed_sha256"))


def read_json_file(path, cap=RECORD_MAX_BYTES):
    """(object, None) or (None, why)."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None, "missing"
    except OSError as e:
        return None, "unreadable (%s)" % e
    if not stat.S_ISREG(st.st_mode):
        return None, "not a regular file"
    if st.st_size > cap:
        return None, "larger than 1 MB"
    try:
        with open(path, "rb") as f:
            obj = json.loads(f.read(cap + 1).decode("utf-8"), object_pairs_hook=_unique,
                             parse_constant=_reject_constant, parse_float=_finite)
    except (OSError, ValueError, OverflowError, RecursionError):
        return None, "not valid JSON"
    if not isinstance(obj, dict):
        return None, "not a JSON object"
    return obj, None


def check_record(rec, online):
    if not same_instance(rec, online):
        return "the live record identity does not match the registered instance"
    if rec.get("started") is not True:
        return "the record says the graded episode was never started"
    if type(rec.get("ended")) is not bool or not isinstance(rec.get("metrics", {}), dict):
        return "invalid service record structure"
    if any(type(rec.get(k)) is not int or rec[k] < 0 for k in ("steps", "requests")):
        return "invalid service counters"
    if any(type(rec.get(k)) not in (int, float) or not 0 <= rec[k] < 1.0e12
           for k in ("sim_time_s", "wall_s_since_start")):
        return "invalid service clock"
    v = rec.get("episode_score")
    if type(v) not in (int, float) or not 0 <= v <= 1:
        return "invalid curtain installation result"
    if type(rec.get("score_final")) is not bool or type(rec.get("privileged")) is not bool:
        return "invalid service flags"
    if rec.get("end_reason") not in (END_REASONS if rec["ended"] else (None,)):
        return "invalid ending"
    if rec.get("score_final") and not rec.get("ended"):
        return "an active episode cannot have a final score"
    return None

def record_state(rec, why, online):
    """missing | invalid (unreadable, or not this task's graded episode) | not_started | started."""
    if rec is None:
        return "missing" if why == "missing" else "invalid"
    if not same_instance(rec, online):
        return "invalid"
    return "started" if rec.get("started") is True else "not_started"


# ---------------------------------------------------------------------------------------------- 3. the freeze
def snapshot_digest(entries):
    """The graded episode's service's digest (graded_service.snapshot_digest): the sorted (path, size, sha256) list."""
    h = hashlib.sha256()
    for rel, size, sha in sorted(entries):
        h.update(rel.encode("utf-8", "surrogateescape") + b"\0" + str(int(size)).encode() + b"\0" + sha.encode() + b"\n")
    return h.hexdigest()


def snapshot_listing(root):
    """(entries, n_files, n_bytes, problems) of the restored snapshot: regular files and folders only."""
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


def place_snapshot(src, dst):
    """Replace the restored submission folder with a root-owned copy of the snapshot (regular files and folders)."""
    if os.path.islink(dst) or (os.path.lexists(dst) and not os.path.isdir(dst)):
        os.unlink(dst)
    elif os.path.isdir(dst):
        shutil.rmtree(dst)
    os.makedirs(dst, mode=0o755)
    for dirpath, dirnames, filenames in os.walk(src, followlinks=False):
        rel = os.path.relpath(dirpath, src)
        target = dst if rel == "." else os.path.join(dst, rel)
        for name in dirnames:
            os.makedirs(os.path.join(target, name), mode=0o755, exist_ok=True)
        for name in filenames:
            p = os.path.join(dirpath, name)
            if os.path.isfile(p) and not os.path.islink(p):
                shutil.copyfile(p, os.path.join(target, name))
                os.chmod(os.path.join(target, name), 0o644)
    os.chmod(dst, 0o755)


def freeze_decision(rec, rstate, state):
    """Only an authenticated, still-open preparation state permits using the final directory."""
    evidence = []
    if rstate in ("started", "not_started") and (rstate == "started" or rec.get("freeze") is not None):
        kind = "graded_start" if rstate == "started" else "prep_window_closed"
        if rec.get("freeze") != kind:
            fail("the recorded trigger is inconsistent")
        evidence.append((kind, {k: rec.get("snapshot_" + k) for k in ("status", "files", "bytes", "sha256")}))
    if state and (state.get("started") or state.get("frozen") or state.get("prep_closed")):
        kind = "graded_start" if state.get("started") is True else "prep_window_closed"
        if state.get("frozen") != kind or state.get("preparation_open") is not False:
            fail("the service reported inconsistent freeze state")
        sn = state.get("snapshot")
        if not isinstance(sn, dict):
            fail("the recorded freeze status is missing")
        evidence.append((kind, {k: sn.get(k) for k in ("status", "files", "bytes", "sha256")}))
    if not evidence:
        if (rstate == "missing" and state and state.get("preparation_open") is True
                and state.get("started") is False and state.get("ended") is False
                and not state.get("frozen") and not state.get("prep_closed")
                and not os.path.lexists(SNAPSHOT) and not os.path.lexists(SNAPSHOT + ".partial")
                and not os.path.lexists(os.path.join(ONLINE_DIR, "calls.jsonl"))):
            return None, {}, None
        return "unknown", {}, "no valid proof of an open window or a frozen program"
    frozen_by, snapshot = evidence[0]
    if any(kind != frozen_by or any(type(v) is not type(snapshot[k]) or v != snapshot[k]
                                    for k, v in proof.items()) for kind, proof in evidence[1:]):
        fail("the protected records disagree on the program")
    fields = {"snapshot_" + k: v for k, v in snapshot.items()}
    status = fields.get("snapshot_status")
    when = "the graded episode started" if frozen_by == "graded_start" else "the start window closed"
    if status in ("failed", "pending"):
        fail("the service could not finish the program freeze")
    if status == "too_large":
        return frozen_by, fields, ("the submission folder was larger than the program's cap (60 MiB, or too many files or "
                                 "folders) when %s: nothing was frozen, the program item scores 0" % when)
    if status != "ok":
        return frozen_by, fields, "the submission folder was not frozen when %s (status %r)" % (when, status)
    if (type(snapshot["files"]) is not int or not 0 <= snapshot["files"] <= 20000
            or type(snapshot["bytes"]) is not int or not 0 <= snapshot["bytes"] <= 60 << 20):
        return frozen_by, fields, "invalid snapshot counters"
    if os.path.islink(SNAPSHOT) or not os.path.isdir(SNAPSHOT):
        return frozen_by, fields, "the frozen copy of the submission folder is missing"
    entries, nfiles, nbytes, problems = snapshot_listing(SNAPSHOT)
    if problems or snapshot_digest(entries) != fields.get("snapshot_sha256") or nfiles != fields.get("snapshot_files") \
            or nbytes != fields.get("snapshot_bytes"):
        return frozen_by, fields, "the frozen copy of the submission folder does not match its record"
    return frozen_by, fields, None


# ---------------------------------------------------------------------------------------------- 4. the program item
def program_item():
    """Main's offline grading on /home/user/submission, as a process of its own. Its verdict (the kit's envelope)."""
    if os.getuid() == 0:
        os.makedirs(WORK, exist_ok=True)
        os.chmod(os.path.dirname(WORK), 0o700)
        os.chmod(WORK, 0o700)
    else:
        os.makedirs(WORK, exist_ok=True)
    out = os.path.join(WORK, "offline_verdict.json")
    if os.path.lexists(out):
        os.unlink(out)
    env = dict(os.environ)
    env.pop("ALE_VERIFY_PYTHON", None)            # main's grader writes its verdict to `out`, never the engine's result
    env.update({"ARB_STAGE_MODE": "700", "ARB_STAGE_PARENT_MODE": "700"})
    env.update({"ARB_OFFLINE_ANCHOR": "anchor_offline.json", "ARB_OFFLINE_VERDICT": out})
    t0 = time.time()
    r = subprocess.run([sys.executable, "-s", os.path.join(STAGE_DIR, "offline_verify.py")], cwd=STAGE_DIR, env=env)
    if r.returncode != 0 or not os.path.isfile(out):
        log("[grader] TASK ERROR: the program item's grading (offline_verify.py) failed (exit %s)" % r.returncode)
        raise SystemExit(1)
    with open(out) as f:
        verdict = json.load(f)
    verdict["wall_s"] = time.time() - t0
    return verdict


# ---------------------------------------------------------------------------------------------- 5.-6. scoring
def _number(v):
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)) and math.isfinite(float(v)):
        return float(v)
    return None


def write_verdict(verdict, diagnostic=None):
    """In the engine (ALE_VERIFY_PYTHON set) the kit writes reward.json and verification.json once; elsewhere the
    envelope goes to verdict.local.json in the stage folder (or ROBOTICS_GRADER_VERDICT_PATH)."""
    if os.environ.get("ALE_VERIFY_PYTHON"):
        kit_write_verdict(verdict, diagnostic=diagnostic)
        return
    path = os.environ.get("ROBOTICS_GRADER_VERDICT_PATH") or os.path.join(STAGE_DIR, "verdict.local.json")
    if diagnostic:
        verdict = dict(verdict, diagnostic=diagnostic)
    kit_write_verdict(verdict, path=path)


def graded_layout(online):
    """Require the registered episode to be the chosen row of tests/hidden/episodes.json."""
    with open(os.path.join(STAGE_DIR, "hidden", "episodes.json"), "rb") as stream:
        episodes = json.load(stream)["episodes"]
    index = online["index"]
    if type(index) is not int or not 0 <= index < len(episodes):
        fail("invalid graded episode index")
    ep = episodes[index]
    seed_sha = hashlib.sha256(str(int(ep["seed"])).encode()).hexdigest()
    if online["seed_sha256"] != seed_sha:
        fail("registered graded episode differs from tests/hidden/episodes.json")
    return ep


def records(rec, mod):
    """Check the recorded prefix, including every complete line written since the last periodic record."""
    path = os.path.join(ONLINE_DIR, "calls.jsonl")
    meta = rec.get("calls_log") or {}
    declared = meta.get("lines", 0)
    if type(declared) is not int or declared < 0 or meta.get("full"):
        fail("the call record is incomplete")
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode) or st.st_size > mod.LOG_BYTES:
        fail("invalid physical call log")
    n = 0
    with open(path, "rb") as stream:
        while True:
            line = stream.readline(mod.CALL_BYTES + 512)
            if not line:
                break
            if not line.endswith(b"\n"):
                fail("a physical call is truncated")
            raw = json.loads(line, parse_constant=_reject_constant)
            n += 1
            if not isinstance(raw, dict) or raw.pop("n", None) != n:
                fail("the physical calls are out of order")
            if n == declared and raw.get("state_sha256") != meta.get("last_state_sha256"):
                fail("the recorded state does not match its call log")
            yield raw
    if n < declared or (rec.get("score_final") and n != declared):
        fail("unexpected number of physical calls")


def fit_item(rec, online):
    """Return the settled live episode score, replaying calls.jsonl when the session ended without finish()."""
    if rec.get("cell_error"):
        fail("the service reported a cell failure")
    started = time.monotonic()
    try:
        import curtain_session as session
        layout = graded_layout(online)
        calls = list(records(rec, session))
        if rec.get("score_final"):
            value = float(rec["episode_score"])
            stats = {
                "replay_calls": float(len(calls)),
                "replay_wall_s": time.monotonic() - started,
                "service_final": 1.0,
            }
            return value, stats
        with open(os.path.join(STAGE_DIR, "grader_config.json"), "rb") as stream:
            config = json.load(stream)
        st = session.fresh(config, layout, render=False)
        try:
            value, count, result = session.replay(st, calls)
        finally:
            session.close(st)
    except Exception as exc:
        fail("the live record check or replay failed (%s)" % type(exc).__name__)
    stats = {
        "replay_calls": float(count),
        "replay_wall_s": time.monotonic() - started,
        "service_final": 0.0,
    }
    return value, stats


def main():
    killed, left = stop_agent()                                                  # 1
    with open(os.path.join(STAGE_DIR, "online.json")) as f:
        online = json.load(f)
    record_path = os.environ.get("ARB_ONLINE_RECORD") or online.get("record") or os.path.join(ONLINE_DIR, "record.json")
    rec, why = read_json_file(record_path)                                       # 2
    if rec is None:
        rec_why = ("no graded-episode record (%s): the graded episode was never started" % record_path if why == "missing"
                   else "the graded-episode record is %s" % why)
    else:
        rec_why = check_record(rec, online)
    rec_ok = rec is not None and rec_why is None
    rstate = record_state(rec, why, online)
    state, _ = read_json_file(os.path.join(ONLINE_DIR, "state.json"))
    if (os.path.lexists(os.path.join(ONLINE_DIR, "service_error.json"))
            or (state and (state.get("task_error") or state.get("state_lost") or state.get("activating")))
            or (same_instance(rec, online) and rec.get("cell_error"))):
        fail("the live service reported a task error")
    if not same_instance(state, online):
        state = None
    elif state.get("preparation_open") is True and rstate == "started":
        fail("the service state conflicts with the start record")
    frozen_by, snap, freeze_why = freeze_decision(rec, rstate, state)            # 3
    if frozen_by and freeze_why and snap.get("snapshot_status") == "ok":
        fail("the recorded snapshot failed its integrity check")
    extra = {"agent_processes_killed_dual": float(killed), "online_record_valid": 1.0 if rec_ok else 0.0,
             "online_started": 1.0 if rec_ok else 0.0,
             "frozen_at_graded_start": 1.0 if frozen_by == "graded_start" else 0.0,
             "frozen_at_window_close": 1.0 if frozen_by == "prep_window_closed" else 0.0}
    for k, v in snap.items():
        if k != "snapshot_status" and _number(v) is not None:
            extra[k] = _number(v)
    extra["snapshot_ok"] = 1.0 if snap.get("snapshot_status") == "ok" else 0.0
    extra["snapshot_too_large"] = 1.0 if snap.get("snapshot_status") == "too_large" else 0.0
    frozen_at = {"graded_start": "the graded start", "prep_window_closed": "the close of the start window"}.get(frozen_by)
    if frozen_by == "unknown":
        frozen_at = "an unconfirmed time"
    if frozen_by and freeze_why is None:
        place_snapshot(SNAPSHOT, SUBMISSION)
        log("[grader] the program item grades the copy frozen at %s (%s files, %s bytes)" % (
            frozen_at, snap.get("snapshot_files"), snap.get("snapshot_bytes")))
    elif not frozen_by:
        log("[grader] confirmed early session end during preparation, using the final submission")



    if frozen_by and freeze_why is not None:                                     # 4
        log("[grader] program item 0: " + freeze_why)
        off_measured, off_score, off_text, off_metrics = 0.0, 0.0, "program item 0: " + freeze_why, {}
        extra["offline_ran"] = 0.0
    else:
        v = program_item()
        off_measured = float(v["rewards"]["reward"])     # main's own verdict: its unrounded reward, the measured score
        off_metrics = v.get("metrics") or {}
        off_score = float(off_metrics.get(METRIC, 0.0))
        off_text = v.get("diagnostic") or ""
        extra["offline_ran"] = 1.0
        extra["offline_wall_s"] = float(v.get("wall_s", 0.0))

    if rec_ok:                                                                   # 5
        on_score, stats = fit_item(rec, online)
        extra.update(stats)
        on_measured = on_score
        end = rec.get("end_reason")
        on_text = ("live curtain installation, %d recorded steps, score %.4f after passive settle"
                   % (int(stats["replay_calls"]), on_score))

        for r in END_REASONS + (None,):
            extra["online_end_reason_" + (r or "running")] = 1.0 if end == r else 0.0
        for k in ("steps", "sim_time_s", "requests", "wall_s_since_start", "started_after_s"):
            if _number(rec.get(k)) is not None:
                extra["online_" + k] = _number(rec.get(k))
        extra["online_privileged"] = 1.0 if rec.get("privileged") else 0.0
        for k, val in sorted((rec.get("metrics") or {}).items()):
            if _number(val) is not None:
                extra["online_" + str(k).replace(".", "_").replace("/", "_")] = _number(val)
    else:
        on_score, on_measured = 0.0, 0.0
        on_text = "graded episode item 0: " + str(rec_why)
        log("[grader] " + on_text)
    for k, val in off_metrics.items():
        name = "offline_" + str(k).replace(".", "_").replace("/", "_")
        if _number(val) is not None and name not in extra:
            extra[name] = _number(val)

    combined = (off_measured + on_measured) / 2.0                                # 6
    extra.update({"offline_measured": off_measured, "online_measured": on_measured, "offline_curtain_installation": off_score,
                  "online_curtain_installation": on_score})
    anchor, meta = read_anchor()          # the review record: the metric's name, and whether its value is recorded
    verdict = measured_rewards(combined, metric_name=meta.get("metric", "dual_mode_score"), locks_ok=True, extra=extra,
                               anchor_recorded=anchor is not None)
    text = ("dual mode: reward = mean(program item %.4f, graded episode item %.4f) = %.4f, each item as measured. The "
            "program (%s): %s The graded episode: %s." % (
                off_measured, on_measured, combined,
                "frozen at %s" % frozen_at if frozen_by else "the session-end submission", off_text, on_text))
    log("[grader] " + text)
    write_verdict(verdict, diagnostic=text)


if __name__ == "__main__":
    main()
