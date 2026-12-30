"""Combine program performance over the fixed panel and a single reorientation.

The controller is taken from the copy frozen at start or at preparation expiry.
The protected hand record holds four target credits including zeros for unresolved
targets at termination. Neither score is rescaled.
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
END_REASONS = ("done", "finish", "graded_window", "worker_restart")
METRIC = "reorientation_score"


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


def unique_fields(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate fields")
    return obj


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
            obj = json.loads(f.read(cap + 1).decode("utf-8"), parse_constant=_reject_constant,
                             object_pairs_hook=unique_fields)
    except (OSError, ValueError, RecursionError):
        return None, "not valid JSON"
    if not isinstance(obj, dict):
        return None, "not a JSON object"
    return obj, None


def check_record(rec, online):
    for k in ("format", "task", "episode", "seed_sha256", "shape"):
        if rec.get(k) != online[k]:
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
        return "invalid live reorientation score"
    if rec["steps"] > 6000 or abs(rec["steps"] / 50.0 - rec["sim_time_s"]) > 1.0e-8:
        return "inconsistent step and clock counts"
    summary = rec.get("summary")
    if not isinstance(summary, dict):
        return "missing target credits"
    credits, count = summary.get("credits"), summary.get("resolved")
    if not isinstance(credits, list) or len(credits) != 4 or type(count) is not int or not 0 <= count <= 4:
        return "invalid target count"
    if any(type(x) not in (int, float) or not 0 <= x <= 1 for x in credits):
        return "invalid target credit"
    if any(credits[count:]) or abs(sum(credits) / 4 - v) > 1.0e-12 or summary.get("score") != v:
        return "the four target credits disagree with the recorded score"
    if count and rec["steps"] == 0:
        return "no step for the recorded target"

    if (type(rec.get("started_after_s")) not in (int, float) or not 0 <= rec["started_after_s"] < 28800
            or rec.get("prep_window_closed") is not False or not isinstance(rec.get("service_version"), str)
            or rec.get("snapshot_status") not in ("ok", "too_large") or rec.get("freeze") != "graded_start"):
        return "invalid live start evidence"
    end, reason = rec.get("end_reason"), rec.get("cell_done_reason")
    if rec["ended"]:
        if end not in END_REASONS:
            return "invalid terminal record"
        if end == "done":
            if (count != 4 or not isinstance(reason, str) or
                    (reason not in ("dropped", "completed") and not reason.startswith("protective_stop:"))):
                return "inconsistent target completion"
        elif reason != (None if end == "worker_restart" else end):
            return "inconsistent live ending"
    elif end is not None or reason is not None or count == 4:
        return "terminal result on an open episode"
    metrics = rec.get("metrics")
    if (type(rec.get("privileged")) is not bool or rec["requests"] < rec["steps"]
            or not isinstance(metrics, dict) or len(metrics) != 5
            or any(type(metrics.get(k)) is not int for k in
                   ("pictures", "privileged", "episodes", "targets_resolved", "cell_internal_errors"))):
        return "malformed service counters"
    if (metrics["episodes"] != 1 or metrics["targets_resolved"] != count
            or metrics["privileged"] != int(rec["privileged"]) or metrics["cell_internal_errors"] != 0
            or not 0 <= metrics["pictures"] <= 1 + rec["steps"] // 5
            or (rec["steps"] and metrics["pictures"] != 1 + rec["steps"] // 5)):
        return "contradictory service counters"
    return None


def check_panel(online):
    with open(os.path.join(STAGE_DIR, "hidden", "seeds.json"), "rb") as stream:
        panel = json.load(stream)["hidden"]
    index = online.get("index")
    if len(panel) != 12 or type(index) is not int or not 0 <= index < len(panel):
        fail("invalid reorientation panel index")
    entry = panel[index]
    digest = hashlib.sha256(str(entry["seed"]).encode("ascii")).hexdigest()
    if entry["shape"] != online["shape"] or digest != online["seed_sha256"]:
        fail("the protected episode does not match the reorientation panel")

def record_state(rec, why, online):
    """missing | invalid (unreadable, or not this task's graded episode) | not_started | started."""
    if rec is None:
        return "missing" if why == "missing" else "invalid"
    if any(rec.get(k) != online[k] for k in ("format", "task", "episode", "seed_sha256", "shape")):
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
    """Only positive evidence of an open preparation permits session-end grading."""
    keys = ("status", "files", "bytes", "sha256")
    def proof(snap):
        if not isinstance(snap, dict):
            return {}
        return {"snapshot_" + k: snap.get(k) for k in keys}

    cutoff, why = read_json_file(os.path.join(ONLINE_DIR, "cutoff.json"))
    if cutoff is None and why != "missing":
        fail("unreadable preparation cutoff receipt")
    if cutoff is not None and cutoff.get("status") not in ("ok", "too_large"):
        fail("the service could not complete the preparation cutoff snapshot")
    claims = []
    if rstate == "started" or (rstate == "not_started" and rec.get("freeze") == "prep_window_closed"):
        claims.append(("graded_start" if rstate == "started" else "prep_window_closed",
                       {"snapshot_" + k: rec.get("snapshot_" + k) for k in keys}))
    if isinstance(state, dict) and (state.get("started") is True or state.get("frozen")):
        claims.append(("graded_start" if state.get("started") else "prep_window_closed", proof(state.get("snapshot"))))
    if cutoff is not None:
        if not claims:
            claims.append(("prep_window_closed", proof(cutoff)))
        elif cutoff.get("status") in ("ok", "too_large") and claims[0][1] != proof(cutoff):
            fail("inconsistent preparation cutoff receipt")
    if not claims:
        if (rstate == "missing" and isinstance(state, dict) and state.get("preparation_open") is True
                and state.get("started") is False and state.get("ended") is False
                and not any(state.get(k) for k in ("state_lost", "task_error", "prep_closed", "snapshot", "frozen"))
                and not os.path.lexists(SNAPSHOT)):
            return None, {}, None
        return "unknown", {}, "no reliable record of an open preparation or a frozen copy"
    frozen_by, fields = claims[0]
    if any(p != claims[0] for p in claims[1:]):
        fail("contradictory freeze receipts")
    status = fields.get("snapshot_status")
    when = "the graded episode started" if frozen_by == "graded_start" else "the start window closed"
    if status == "too_large":
        return frozen_by, fields, ("the submission folder was larger than the program's cap (200 MiB, or too many files or "
                                 "folders) when %s: nothing was frozen, the program item scores 0" % when)
    if status != "ok":
        return frozen_by, fields, "the submission folder was not frozen when %s" % when
    if (type(fields["snapshot_files"]) is not int or not 0 <= fields["snapshot_files"] <= 10000
            or type(fields["snapshot_bytes"]) is not int or not 0 <= fields["snapshot_bytes"] <= 200 << 20):
        fail("invalid copy counters")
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
    env.update({"ARB_OFFLINE_ANCHOR": "anchor_offline.json", "ROBOTICS_GRADER_VERDICT_PATH": out,
                "ARB_STAGE_MODE": "700", "ARB_STAGE_PARENT_MODE": "700"})
    t0 = time.time()
    r = subprocess.run([sys.executable, "-s", os.path.join(STAGE_DIR, "offline_verify.py")], cwd=STAGE_DIR, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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


def main():
    killed, left = stop_agent()                                                  # 1
    with open(os.path.join(STAGE_DIR, "online.json")) as f:
        online = json.load(f)
    check_panel(online)
    if os.path.lexists(ONLINE_DIR):
        if not stat.S_ISDIR(os.lstat(ONLINE_DIR).st_mode):
            fail("invalid live artifact directory")
        if os.getuid() == 0:
            os.chmod(ONLINE_DIR, 0o700)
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
    if os.path.lexists(os.path.join(ONLINE_DIR, "unavailable.json")):
        fail("the live service could not recover")
    if state and state.get("task_error"):
        fail("the live service reported an internal fault")
    if state and any(state.get(k) != online[k] for k in ("format", "task", "episode", "seed_sha256", "shape")):
        state = None
    if rstate == "started" and (rec.get("end_reason") == "cell_error" or (
            isinstance(rec.get("metrics"), dict) and rec["metrics"].get("cell_internal_errors"))):
        fail("the live hand reported an internal simulation fault")
    if rec_ok and state and state.get("started") and state.get("privileged") is not rec["privileged"]:
        fail("conflicting live privilege flags")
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
    frozen_at = {"graded_start": "the graded start", "prep_window_closed": "the close of the start window"}.get(frozen_by, "an unverified boundary")
    if frozen_by and freeze_why is None:
        place_snapshot(SNAPSHOT, SUBMISSION)
        log("[grader] the program item grades the copy frozen at %s (%s files, %s bytes)" % (
            frozen_at, snap.get("snapshot_files"), snap.get("snapshot_bytes")))
    elif not frozen_by:
        log("[grader] nothing was frozen (no record of a start or of a closed start window): the program item grades "
            "the session-end submission")

    if (rstate == "started" and isinstance(rec.get("metrics"), dict)
            and rec["metrics"].get("cell_internal_errors")):
        fail("the live hand reported an internal simulation fault")

    if frozen_by and freeze_why is not None:                                     # 4
        log("[grader] program item 0: " + freeze_why)
        off_measured, off_score, off_text, off_metrics = 0.0, 0.0, "program item 0: " + freeze_why, {}
        extra["offline_ran"] = 0.0
    else:
        v = program_item()
        off_measured = float(v["rewards"]["reward"])     # main's own verdict: its unrounded reward, the measured score
        off_metrics = v.get("metrics") or {}
        off_score = float(off_metrics.get(METRIC, 0.0))
        off_text = "program reorientation score %.4f" % off_score
        extra["offline_ran"] = 1.0
        extra["offline_wall_s"] = float(v.get("wall_s", 0.0))

    if rec_ok:                                                                   # 5
        on_score = float(rec["episode_score"])
        if on_score > 1.0 + SCORE_TOLERANCE:
            fail("the graded episode's reorientation_score %r is above 1: the service's score is not on the task's scale"
                 % on_score)
        on_measured = on_score
        end = rec.get("end_reason")
        on_text = ("graded episode %s, ended %s (%s, the hand stopped %s) at sim %.1f s after %s requests and %s step calls, "
                   "reorientation_score %.4f" % ("recorded", rec.get("ended"), end, rec.get("cell_done_reason"),
                                          float(rec.get("sim_time_s") or 0.0), rec.get("requests"), rec.get("steps"),
                                          on_score))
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
    extra.update({"offline_measured": off_measured, "online_measured": on_measured, "offline_reorientation_score": off_score,
                  "online_reorientation_score": on_score})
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
