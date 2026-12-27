
"""Physical record for a fitting. The verifier can finish an interrupted installation with the same motor test."""
import hashlib
import json
import math

from beltcell.server import BeltCellServer, PUBLIC_METHODS, STATE_METHODS

# Information requests leave the mechanics alone. A picture advances the sensor noise generator.
# An invalid two-arm command can apply to its first arm, so record even rejected motion calls.
RECORDED = frozenset(STATE_METHODS) | {"get_camera", "finish"}
CALL_BYTES = 16 * 1024
LOG_BYTES = 96 << 20


def fresh(cfg, seed, engine_id):
    station = BeltCellServer("/opt/task-assets/panda", config=cfg, render=True)
    station.reset(seed, engine_id=engine_id)
    return station


def close(station):
    if station.cameras is not None:
        station.cameras.close()
        station.cameras = None


def fingerprint(station):
    d = station.scene.data
    h = hashlib.sha256()
    for x in (d.qpos, d.qvel, d.act, d.ctrl, d.qacc_warmstart):
        h.update(x.tobytes())
    for side in ("L", "R"):
        h.update(station.ft_tare[side].tobytes())
        h.update(station.ft_noise[side].tobytes())
    h.update(encode([float(d.time), station.tick_count, station.step_calls, station.frames_used,
                     station.get_state(), station.rules.held, station.rules.damage, station.rules.stopped]))
    return h.hexdigest()


def encode(x):
    return json.dumps(x, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("ascii")


def accepted(row):
    if row.get("physics_fault") or row.get("frames_lost") or row.get("done_reason") == "physics_fault":
        raise RuntimeError("the fitting encountered a model or camera failure")
    value = row["episode_score"] if row["step_calls"] else 0.0
    if type(value) not in (int, float) or not 0 <= value <= 1 or not math.isfinite(value):
        raise RuntimeError("invalid acceptance value")
    return float(value)


def apply(station, method, params):
    """A logged event includes the after-state even when a call was rejected."""
    result = station.handle(method, params)
    entry = None
    if method in RECORDED:
        entry = {"method": method, "params": params, "state_sha256": fingerprint(station),
                 "error": "error" in result}
    if station.frames_lost or station.scene.physics_fault:
        raise RuntimeError("the station could not render or advance")
    return result, entry


def replay(station, entries):
    """Replay only protected calls on a fresh station. Never run the submitted program."""
    count = 0
    for e in entries:
        if station.done or not isinstance(e, dict):
            raise ValueError("invalid call order")
        method = e.get("method")
        if method not in RECORDED or not isinstance(e.get("params"), dict):
            raise ValueError("invalid recorded method")
        _, actual = apply(station, method, e["params"])
        if actual != e:
            raise RuntimeError("the replay differs at call %d" % (count + 1))
        count += 1
    row = station.finalize()
    return accepted(row), count, row
