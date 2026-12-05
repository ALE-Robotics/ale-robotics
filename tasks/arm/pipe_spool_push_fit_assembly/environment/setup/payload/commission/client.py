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
bad_params, no_episode, malformed_action, commissioning_window_used, bench_fault, forbidden, closed,
commissioning_closed (the graded episode has started: from then on every request but `close` is answered so, and an
open bench ends).

The graded episode (the task's second scoring item; see the task instruction): `connect_graded()` connects to the
graded episode's service, one of the scored episodes, which you build yourself, live. The episode lives in the
service, not in the connection: closing the connection (or a script ending) leaves it where it is, and the next
`connect_graded()` resumes it; one connection at a time (a second one raises GradedError("busy")).

    from commission.client import connect_graded
    g = connect_graded()              # resumes the episode if it has started
    print(g.status())                 # started, ended, steps, images, the windows' time left
    obs = g.start()                   # ONCE per session: your controller is frozen, commissioning ends
    hold = {"l": [0, 0, 0, 0, 0, 0, -1], "r": [0, 0, 0, 0, 0, 0, -1], "cams": 0}
    while not g.done:
        obs = g.step(hold)            # an action as above ("done": true declares the end); obs is the next one
    g.close()                         # or g.finish() to end the graded episode now
"""

import base64
import json
import socket

SOCK = "/run/spoolbench/commission.sock"
STATUS = "/run/spoolbench/commission_status.json"
GRADED_SOCKET = "/run/spoolbench-graded/graded.sock"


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


class GradedError(Exception):
    """The graded episode's service refused a request: `code` is its error word (busy, not_started, already_started,
    prep_window_closed, episode_over, bad_action, bad_params, forbidden, internal, closed), `detail` its sentence."""

    def __init__(self, code, detail=""):
        Exception.__init__(self, "%s: %s" % (code, detail) if detail else str(code))
        self.code = code
        self.detail = detail


def _plain(action):
    """An action as plain JSON values (lists of floats, an integer mask, a boolean `done`); other keys as given (the
    service refuses them)."""
    if not isinstance(action, dict):
        return action
    out = {}
    for k, v in action.items():
        if k in ("l", "r") and isinstance(v, (list, tuple)):
            out[k] = [float(x) for x in v]
        elif k == "cams":
            out[k] = int(v)
        elif k == "done":
            out[k] = bool(v)
        else:
            out[k] = v
    return out


class GradedEpisode(object):
    """A connection to the graded episode's service (connect_graded()). `obs` is the latest observation it returned
    (wire form, as a controller gets it when it is graded), `done` whether the episode is over."""

    def __init__(self, socket_path=GRADED_SOCKET, timeout=600.0):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        try:
            self.sock.connect(socket_path)
        except OSError as e:
            self.sock.close()
            raise GradedError("closed", "the graded episode's service is not reachable at %s (%s)" % (socket_path, e))
        self.file = self.sock.makefile("rwb")
        self.n = 0
        self.obs = None
        self.done = False
        try:
            st = self.status()                 # the episode is ours, or another connection holds it (busy)
        except GradedError:
            self.close()
            raise
        self.done = bool(st.get("ended"))

    def _call(self, method, params=None):
        self.n += 1
        try:
            self.file.write((json.dumps({"id": self.n, "method": method, "params": params or {}}) + "\n").encode("utf-8"))
            self.file.flush()
        except OSError:
            pass                               # the service closed the connection: its last word, if any, follows
        try:
            line = self.file.readline()
        except OSError:
            line = b""
        if not line:
            raise GradedError("closed", "the graded episode's service closed the connection")
        reply = json.loads(line.decode("utf-8"))
        if "error" in reply:
            if reply["error"] == "episode_over":
                self.done = True
            raise GradedError(reply["error"], reply.get("detail", ""))
        return reply["result"]

    def status(self):
        """{"started", "ended", "end", "steps", "max_steps", "images_requested", "prep_window_left_s",
        "graded_window_left_s", "program_frozen"}: no score."""
        return self._call("status")

    def start(self):
        """Start the graded episode: ONCE per session, within its start window. It freezes the submission folder (your
        controller) and ends commissioning first, then is charged at once and never refunded. Returns the first
        observation (all five images)."""
        res = self._call("start")
        self.obs, self.done = res["obs"], False
        return self.obs

    def step(self, action):
        """Apply one action ({"l": [...], "r": [...], "cams": mask}, with "done": true to declare the end, as when your
        controller is graded); returns the next observation (after a "done": true, the one after the 20 still steps;
        None if the simulation failed: the episode is then over). Sets `done` once the episode is over. A malformed
        action raises GradedError("bad_action") and simulates nothing."""
        res = self._call("step", {"action": _plain(action)})
        self.obs = res["obs"]
        if res["done"]:
            self.done = True
        return self.obs

    def observe(self):
        """The latest observation again, as the last step (or the start) returned it, images included; nothing is
        simulated."""
        res = self._call("observe")
        self.obs, self.done = res["obs"], bool(res["done"])
        return self.obs

    def finish(self):
        """End the graded episode now: the cell is read as it stands, nothing is simulated afterwards (no still steps:
        those follow only an action that says done)."""
        res = self._call("finish")
        self.done = True
        return res

    def close(self):
        """Close this connection; the episode stays where it is."""
        try:
            self.file.close()
            self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def connect_graded(socket_path=GRADED_SOCKET):
    """A connection to the graded episode's service (GradedEpisode); raises GradedError("busy") while another
    connection holds the episode."""
    return GradedEpisode(socket_path)
