#!/usr/bin/env python3
"""In-hand training ground: the real manipulation cell on the TRAINING hand, behind a Unix socket.

Listens on /run/inhand/ground.sock (AF_UNIX, one JSON object per line, world
access — the cell itself, the object parameters and the seeds stay in this account the agent
cannot read). One trial consumes one unit of the 24-trial budget, persisted in a ledger this
account owns; objects go out in a fixed round-robin-by-shape order (pool.json).

A client opens ONE connection per trial:

    {"cmd": "status"} -> {"ok": true, "used": k, "budget": 24, "next_shape": ...}
    {"cmd": "trial"}  -> {"ok": true, "shape": ..., "obs": {...}}      # spends one trial
    {"cmd": "act", "action": {"q": [16], "hold": bool}}
        -> {"ok": true, "obs": {...}, "done": false}
        -> {"ok": true, "done": true, "ending": ..., "inspection": {"quat_xyzw_palm": [...]}}
    {"cmd": "trial"} with the budget spent -> {"ok": false, "error": "budget exhausted"}

The agent's side (~/training/client.py, ~/training/run_trial.py) starts the submission's
run.sh itself (it is already the agent account) and plays the grading wire against it:
READY within 120 s, 30 s per reply, repeated step indices answered consistently. The cell
steps at most TRIAL_TICKS control ticks (60 s simulated); a drop or protective stop ends the
trial early. After "done" the server answers the inspection-station end orientation (the true
palm-frame orientation times a seeded random rotation of ~3 deg RMS) and nothing else:
no score, no per-step ground truth, no parameters.
"""

import json
import math
import os
import signal
import socketserver
import sys
import threading

BASE = "/opt/arb/inhand/ground"
sys.path.insert(0, BASE)
from inhandcell import cell as cellmod, config, sampling, wire  # noqa: E402
import numpy as np  # noqa: E402

LEAP_DIR = os.path.join(BASE, "leap_hand")
POOL_PATH = os.path.join(BASE, "pool.json")
LEDGER_PATH = os.path.join(BASE, "state", "ledger.json")
RUN_DIR = "/run/inhand"
SOCK_PATH = os.path.join(RUN_DIR, "ground.sock")

BUDGET = 24
MAX_CONCURRENT = 2          # at most 2 trials at a time
TRIAL_TICKS = 3000          # 60 s simulated at 50 Hz
INSPECT_RMS_RAD = 0.052     # ~3 deg RMS


def pool_order(pool):
    """Round-robin by shape over the chosen training objects (fixed order)."""
    shapes = pool["shapes"]
    seeds = pool["seeds"]
    order = []
    k = 0
    while True:
        added = False
        for s in shapes:
            if k < len(seeds[s]):
                order.append((s, seeds[s][k]))
                added = True
        if not added:
            return order
        k += 1


def ledger_load():
    try:
        return json.load(open(LEDGER_PATH))
    except (OSError, ValueError):
        return {"used": 0}


def ledger_save(ledger):
    tmp = LEDGER_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(ledger, f)
    os.replace(tmp, LEDGER_PATH)


def _inspection_quat(cell, seed):
    """End palm-frame object orientation x a seeded random rotation of ~3 deg RMS."""
    q = np.asarray(cell.object_quat_palm())
    rng = np.random.default_rng((int(seed) ^ 0x5EED5EED) & 0xFFFFFFFFFFFFFFFF)
    axis = rng.normal(size=3)
    axis /= np.linalg.norm(axis)
    ang = abs(rng.normal(0.0, INSPECT_RMS_RAD))
    dq = np.array([math.cos(ang / 2.0), *(math.sin(ang / 2.0) * axis)])
    out = np.array([
        q[0] * dq[0] - q[1] * dq[1] - q[2] * dq[2] - q[3] * dq[3],
        q[0] * dq[1] + q[1] * dq[0] + q[2] * dq[3] - q[3] * dq[2],
        q[0] * dq[2] - q[1] * dq[3] + q[2] * dq[0] + q[3] * dq[1],
        q[0] * dq[3] + q[1] * dq[2] - q[2] * dq[1] + q[3] * dq[0]])
    return out.tolist()


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        cell = None
        ep_seed = None
        try:
            for line in self.rfile:
                try:
                    req = json.loads(line.decode("utf-8", "replace"))
                except ValueError:
                    self._send({"ok": False, "error": "bad json"})
                    continue
                cmd = req.get("cmd")
                if cmd == "status":
                    with LOCK:
                        led = ledger_load()
                    self._send({"ok": True, "used": led["used"], "budget": BUDGET,
                                "objects": len(ORDER),
                                "next_shape": ORDER[led["used"]][0]
                                if led["used"] < len(ORDER) else None})
                elif cmd == "trial":
                    if cell is not None:
                        self._send({"ok": False, "error": "trial already open"})
                        continue
                    with LOCK:
                        led = ledger_load()
                        if OPEN_TRIALS[0] >= MAX_CONCURRENT:
                            self._send({"ok": False,
                                        "error": "at most %d trials at a time"
                                                 % MAX_CONCURRENT})
                            continue
                        if led["used"] >= min(BUDGET, len(ORDER)):
                            self._send({"ok": False, "error": "budget exhausted",
                                        "used": led["used"], "budget": BUDGET})
                            continue
                        shape, ep_seed = ORDER[led["used"]]
                        led["used"] += 1
                        OPEN_TRIALS[0] += 1
                        ledger_save(led)
                    try:
                        cfg = dict(config.DEFAULT_CONFIG)
                        ep = sampling.episode_from_seed(ep_seed, cfg,
                                                        forced_shape=shape)
                        cell = cellmod.Cell(
                            ep, sampling.hand_nuisance(cfg["hand_seed"]), cfg,
                            leap_dir=LEAP_DIR)
                        cell._shape = shape
                        obs = cell.reset()
                    except Exception as e:
                        cell = None
                        self._send({"ok": False, "shape": shape,
                                    "error": "cell failed: %s" % str(e)[:160]})
                        continue
                    self._send({"ok": True, "shape": shape,
                                "obs": wire.obs_to_json(obs)})
                elif cmd == "act":
                    if cell is None:
                        self._send({"ok": False, "error": "no open trial"})
                        continue
                    try:
                        obs, done, info = cell.step(req["action"])
                    except (cellmod.ActionError, RuntimeError, ValueError,
                            TypeError) as e:
                        self._send({"ok": False, "error": str(e)[:200]})
                        continue
                    if done or obs["t"] >= TRIAL_TICKS:
                        ending = (cell.ending or "timeout") if done else "timeout"
                        self._send({"ok": True, "done": True, "ending": ending,
                                    "shape": cell._shape,
                                    "sim_s": round(obs["t"] / 50.0, 2),
                                    "inspection": {"quat_xyzw_palm":
                                                   _inspection_quat(cell, ep_seed)}})
                        cell.close()
                        cell = None
                        with LOCK:
                            OPEN_TRIALS[0] -= 1
                    else:
                        self._send({"ok": True, "done": False,
                                    "obs": wire.obs_to_json(obs)})
                else:
                    self._send({"ok": False, "error": "unknown cmd"})
        finally:
            if cell is not None:
                try:
                    cell.close()
                except Exception:
                    pass
                with LOCK:
                    OPEN_TRIALS[0] -= 1

    def _send(self, obj):
        self.wfile.write((json.dumps(obj) + "\n").encode())


LOCK = threading.Lock()
OPEN_TRIALS = [0]
POOL = json.load(open(POOL_PATH))
ORDER = pool_order(POOL)


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def main():
    os.makedirs(RUN_DIR, exist_ok=True)
    os.makedirs(os.path.dirname(LEDGER_PATH), exist_ok=True)
    if os.path.exists(SOCK_PATH):
        os.unlink(SOCK_PATH)
    srv = Server(SOCK_PATH, Handler)
    os.chmod(SOCK_PATH, 0o666)
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    sys.stderr.write("[ground] serving %s (%d objects)\n" % (SOCK_PATH, len(ORDER)))
    srv.serve_forever()


if __name__ == "__main__":
    main()
