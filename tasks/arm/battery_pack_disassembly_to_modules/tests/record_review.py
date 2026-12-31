"""Verifier components for a protected service directory restored into an isolated sandbox."""
import hashlib
import json
import math
import os
from pathlib import Path
import stat

MAX_RECORD = 1_000_000
MAX_FILES = 5000
MAX_BYTES = 200 << 20
IDENTITY = ("format", "task", "episode", "seed_sha256")


class ServiceFailure(RuntimeError):
    """No episode verdict can be issued when the service reports an infrastructure error."""


def _unique(items):
    result = {}
    for k, v in items:
        if k in result:
            raise ValueError("duplicate field")
        result[k] = v
    return result


def _finite(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("nonfinite field")
    return result


def read_metadata(path):
    """Return a status and a private object. Never log raw record values."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_RECORD:
                return "invalid", {}
            with os.fdopen(fd, "rb", closefd=False) as stream:
                data = stream.read(MAX_RECORD + 1)
            if len(data) > MAX_RECORD:
                return "invalid", {}
        finally:
            os.close(fd)
        obj = json.loads(data.decode(), object_pairs_hook=_unique,
                         parse_float=_finite, parse_constant=_finite)
        return ("ok", obj) if isinstance(obj, dict) else ("invalid", {})
    except FileNotFoundError:
        return "missing", {}
    except (ValueError, OSError, OverflowError, RecursionError):
        return "invalid", {}


def matched(obj, online):
    return all(key in obj and type(obj[key]) is type(online[key])
               and obj[key] == online[key] for key in IDENTITY)


def online_item(obj, online, replay):
    """The replay callback must recover final settlement from the protected call log."""
    if not matched(obj, online):
        return 0.0
    if obj.get("task_error") is True or (isinstance(obj.get("metrics"),dict) and obj["metrics"].get("cell_internal_errors")):
        raise ServiceFailure("graded cell failed")
    if obj.get("started") is not True:
        return 0.0
    if (type(obj.get("ended")) is not bool or type(obj.get("settled")) is not bool
            or type(obj.get("steps")) is not int or not 0<=obj["steps"]<=20000
            or type(obj.get("requests")) is not int or obj["requests"]<obj["steps"]
            or type(obj.get("sim_time_s")) not in (float,int) or obj["sim_time_s"]<0
            or type(obj.get("privileged")) is not bool or obj.get("freeze")!="graded_start"
            or type(obj.get("wall_s_since_start")) not in (float,int) or obj["wall_s_since_start"]<0):
        return 0.0
    score = obj.get("episode_score")
    if type(score) not in (int, float) or not 0 <= score <= 1:
        return 0.0
    if obj.get("ended") is not True or obj.get("settled") is not True:
        score = replay()
        if type(score) not in (int, float) or not 0 <= score <= 1:
            raise ServiceFailure("settlement failed")
    return float(score)


def snapshot_summary(root):
    """For read-only, restored regular files, with the digest format of the pump-skid service."""
    root = Path(root)
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise ValueError("no snapshot")
    parts = []
    size = 0
    queue = [(root, 0)]
    while queue:
        folder, depth = queue.pop()
        for path in folder.iterdir():
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode) and depth < 64:
                queue.append((path, depth + 1))
                continue
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("nonregular entry")
            size += info.st_size
            if len(parts) >= MAX_FILES or size > MAX_BYTES:
                raise ValueError("oversized snapshot")
            with path.open("rb") as f:
                sha = hashlib.file_digest(f, "sha256").hexdigest()
            parts.append((path.relative_to(root).as_posix(), info.st_size, sha))
    digest = hashlib.sha256()
    for path, length, sha in sorted(parts):
        digest.update(os.fsencode(path) + b"\0" + str(length).encode() + b"\0" + sha.encode() + b"\n")
    return {"status": "ok", "files": len(parts), "bytes": size, "sha256": digest.hexdigest()}


def program_source(record, state, online, snapshot):
    """The supervisor additionally seals a receipt if the preparation deadline wins."""
    directory = Path(snapshot).parent
    if os.path.lexists(directory/"unavailable.json"):
        raise ServiceFailure("service unavailable")
    status, cutoff = read_metadata(directory/"cutoff.json")
    if status=="ok" and cutoff.get("status") not in ("ok","too_large","failed"):
        raise ServiceFailure("incomplete preparation cutoff")
    if status=="invalid":
        raise ServiceFailure("invalid preparation receipt")
    r_ok, r = record
    s_ok, s = state
    valid_record = r_ok == "ok" and matched(r, online)
    valid_state = s_ok == "ok" and matched(s, online)
    if valid_state and s.get("task_error") is True:
        raise ServiceFailure("graded service failed")
    proofs = []
    if valid_record and (r.get("started") is True or r.get("freeze") in ("graded_start", "prep_window_closed")):
        proofs.append({key: r.get("snapshot_" + key) for key in ("status", "files", "bytes", "sha256")})
    if valid_state and (s.get("started") is True or s.get("frozen") in ("graded_start", "prep_window_closed")):
        proofs.append(s.get("snapshot"))
    if status=="ok":
        if any(not isinstance(p,dict) or p.get("status")!=cutoff["status"] for p in proofs):
            raise ServiceFailure("inconsistent preparation receipts")
        proofs.append(cutoff)
    if not proofs:
        # Only the trusted supervisor can certify open preparation with neither trigger.
        if (r_ok == "missing" and valid_state and not s.get("prep_closed") and not s.get("state_lost") and s.get("preparation_open") is True and s.get("started") is False
                and s.get("frozen") is None and s.get("ended") is False and not os.path.lexists(snapshot)):
            return "session"
        return "zero"
    if not any(isinstance(p,dict) and p.get("status")=="ok" for p in proofs):
        return "zero"
    try:
        summary = snapshot_summary(snapshot)
    except (ValueError, OSError, RecursionError):
        raise ServiceFailure("frozen submission unavailable")
    for proof in proofs:
        if not isinstance(proof, dict) or any(
            type(proof.get(k)) is not type(v) or proof.get(k) != v for k, v in summary.items()
        ):
            raise ServiceFailure("snapshot proof mismatch")
    return "snapshot"
