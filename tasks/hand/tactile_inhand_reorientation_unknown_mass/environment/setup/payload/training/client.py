"""Client for the training ground's Unix socket (stdlib only).

    from client import Ground
    g = Ground()                      # or Ground("/run/inhand/ground.sock")
    print(g.status())                 # {"ok", "used", "budget", "objects", "next_shape"}

    trial = g.open_trial()            # spends one trial of the budget
    print(trial["shape"], trial["obs"]["t"])
    rep = g.act({"q": [0.0] * 16, "hold": False})     # step the cell
    ...
    # when rep["done"]: rep holds "ending", "sim_s" and
    # rep["inspection"]["quat_xyzw_palm"] (palm frame, ~3 deg RMS seeded noise)

One trial = one object (fixed round-robin-by-shape order, the agent cannot choose) stepped
by YOUR controller for at most 60 s simulated (3000 control ticks). Each observation is the
dict the grading wire carries: t, the current target quat and index, target_time_left_s, the
hold flags, q/dq/q_cmd/effort, the tactile pressure/shear arrays, a camera frame every 5th
tick. The budget is 24 trials; the ground refuses
{"ok": false, "error": "budget exhausted"} afterwards.
"""

import json
import os
import socket

SOCKET = os.environ.get("INHAND_GROUND_SOCK",
                        "/run/inhand/ground.sock")


class Ground(object):
    def __init__(self, path=SOCKET):
        self.path = path
        self._sock = None
        self._f = None

    def _connect(self):
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.connect(self.path)
        self._f = self._sock.makefile("rw")

    def _request(self, obj):
        self._f.write(json.dumps(obj) + "\n")
        self._f.flush()
        line = self._f.readline()
        if not line:
            raise RuntimeError("ground closed the connection")
        return json.loads(line)

    def status(self):
        self._connect()
        try:
            return self._request({"cmd": "status"})
        finally:
            self.close()

    def open_trial(self):
        """Spend one trial; returns the {"ok", "shape", "obs"} header."""
        self._connect()
        return self._request({"cmd": "trial"})

    def act(self, action):
        """Apply {"q": [16], "hold": bool}; returns the step reply."""
        return self._request({"cmd": "act", "action": action})

    def close(self):
        try:
            if self._sock is not None:
                self._sock.close()
        finally:
            self._sock = None
            self._f = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
