"""Client of the commissioning service: development benches you may work on before you hand in.

    from commission.client import Bench
    b = Bench()                       # one connection = one bench; at most two at a time
    info = b.status()                 # the window: steps_left, reset_steps, units, cycle_steps, ...
    r = b.reset("d0", 0)              # stage episode 0 (of 0..4999) on unit d0; r["obs"] is the first observation
    r = b.step(action)                # r["obs"], r["done"], r["ended"] (why the bench ended), r["steps_left"],
                                      # r["cycle_time_passed"] (true from step 2400 on)
    r = b.look(31)                    # the cameras now (bitmask as in an action), without a step
    r = b.probe()                     # a perturbed copy of the last observation (what a repeated request carries)
    b.close()

An action is the one your controller sends when it is graded: {"l": [...], "r": [...], "cams": mask}, with
"done": true on the step that declares the job finished. The observations are the ones your controller gets when it
is graded (`unit` names the development unit). `look` answers with the cameras drawn now and the arms' readings of
the last observation, also on a bench that has ended, until the next reset. The service tells nothing else: no pose
of any part, no state of a socket, no word on whether a pipe has passed an O-ring, whether a joint is home or whether
it was made on a support, no unit property, no credit and no word on how a spool came out. A bench is not stopped by
the cycle time: it runs on past it, and from then on every `step`, `look` and `probe` reply carries
"cycle_time_passed": true. A `reset` is refused (commissioning_window_used) once fewer than 301 steps of the window
are left (the 300 of the staging and one step), a `step` once none is left. `BenchError.code` is one of: busy,
bad_params, no_episode, malformed_action, commissioning_window_used, bench_fault, forbidden, closed.
"""

import base64
import json
import socket

SOCK = "/run/spoolbench/commission.sock"
STATUS = "/run/spoolbench/commission_status.json"


class BenchError(Exception):
    def __init__(self, code, detail=""):
        Exception.__init__(self, "{}: {}".format(code, detail))
        self.code, self.detail = code, detail


def decode_image(d):
    """A wire image {"dtype", "shape", "b64"} as bytes and its shape (H, W, 3); with NumPy:
    np.frombuffer(raw, np.uint8).reshape(shape). An image not asked for has the shape [0, 0, 3]."""
    return base64.b64decode(d["b64"]), tuple(d["shape"])


class Bench(object):
    def __init__(self, path=SOCK, timeout=600.0):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(path)
        self.f = self.sock.makefile("rwb")
        self.n = 0

    def call(self, method, **params):
        self.n += 1
        try:
            self.f.write((json.dumps({"id": self.n, "method": method, "params": params}) + "\n").encode("utf-8"))
            self.f.flush()
        except (BrokenPipeError, ConnectionError):
            pass            # the service may have answered and closed already (busy): its answer is read below
        try:
            line = self.f.readline()
        except (BrokenPipeError, ConnectionError):
            line = b""
        if not line:
            raise BenchError("closed", "the service closed the connection (120 s of silence end a bench)")
        msg = json.loads(line.decode("utf-8"))
        if "error" in msg:
            raise BenchError(msg["error"], msg.get("detail") or "")
        return msg["result"]

    def status(self):
        return self.call("status")

    def reset(self, unit, episode=0):
        return self.call("reset", unit=unit, episode=int(episode))

    def step(self, action):
        return self.call("step", action=action)

    def look(self, cams=31):
        return self.call("look", cams=int(cams))

    def probe(self):
        return self.call("probe")

    def close(self):
        try:
            self.call("close")
        except (BenchError, OSError, ValueError):
            pass
        try:
            self.sock.close()
        except OSError:
            pass
