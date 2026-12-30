"""Client of the commissioning service: development boards you may work on before you hand in.

    from commission.client import Bench
    b = Bench()                       # one connection = one board; at most two at a time
    info = b.status()                 # the window: steps_left, reset_steps, image_steps, boards
    r = b.reset(0)                    # stage development board 0 (of 0..2); r["obs"] is the first observation
    r = b.step(action)                # r["obs"], r["done"], r["ended"] (why the episode ended), r["steps_left"]
    r = b.look(3)                     # the cameras now (bitmask as in an action), without a step
    r = b.probe()                     # the other copy of the last observation (what a repeated request carries)
    b.close()

The observations are the ones your controller gets when it is graded. The service tells nothing else: no fixture
as mounted, no cable point, no tension, no credit and no word on whether a fixture holds the cable. After an
episode has ended (your hand-over or the step limit) the cell has opened the hand, lifted it and let the cable
settle; `look` then shows the settled board. `BenchError.code` is one of: busy, bad_params, no_episode,
malformed_action, commissioning_window_used, bench_fault, forbidden, closed, practice_closed (the graded episode has
started: commissioning has ended for the session).

The graded episode (the task's second scoring item; see the task instruction): `connect_graded()` connects to the
graded episode's service, a hidden board of the graded set that you route yourself, live. The episode lives in the
service, not in the connection: closing the connection (or a script ending) leaves it where it is, and the next
`connect_graded()` resumes it; one connection at a time (a second one raises GradedError("busy")).

    from commission.client import connect_graded
    g = connect_graded()                  # resumes the episode if it has started
    print(g.status())                     # started, ended, steps, images, the windows' time left
    obs = g.start()                       # ONCE per session: your controller is frozen, commissioning ends
    while not g.done:
        obs = g.step([0, 0, 0, 0, 0, 0, -1, 0])          # the public action format; obs is the next observation
    g.close()                             # or g.finish() to end the graded episode now
"""

import base64
import json
import socket

SOCK = "/run/harnessbench/commission.sock"
STATUS = "/run/harnessbench/commission_status.json"
GRADED_SOCKET = "/run/harnesscell-graded/graded.sock"


class BenchError(Exception):
    def __init__(self, code, detail=""):
        Exception.__init__(self, "{}: {}".format(code, detail))
        self.code, self.detail = code, detail


def decode_image(d):
    """A wire image {"w", "h", "png"} as PNG bytes; with OpenCV:
    cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR) is the picture as BGR, (h, w, 3)."""
    return base64.b64decode(d["png"])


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

    def reset(self, board=0):
        return self.call("reset", board=int(board))

    def step(self, action):
        return self.call("step", action=[float(x) for x in action[:7]] + [int(x) for x in action[7:]])

    def look(self, cams=3):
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


class GradedEpisode(object):
    """A connection to the graded episode's service (connect_graded()). `obs` is the latest observation it returned
    (wire form, with `job`), `done` whether the episode is over."""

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
        line = self.file.readline()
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
        "graded_window_left_s", "program_frozen"}: no credit."""
        return self._call("status")

    def start(self):
        """Start the graded episode: ONCE per session, within its start window. It freezes the submission folder (your
        controller) and ends commissioning first, then is charged at once and never refunded. Returns the first
        observation (both pictures, and the job sheet)."""
        res = self._call("start")
        self.obs, self.done = res["obs"], False
        return self.obs

    def step(self, action):
        """Apply one action (8 numbers, or 9 with `finish` last: the public format); returns the next observation. Sets
        `done` once the episode is over (a ninth number 1 hands the job over and ends it). A malformed action raises
        GradedError("bad_action") and simulates nothing."""
        res = self._call("step", {"action": [float(x) for x in action[:7]] + [int(x) for x in action[7:]]})
        self.obs = res["obs"]
        if res["done"]:
            self.done = True
        return self.obs

    def observe(self):
        """The latest observation again, as the last step (or the start) returned it, pictures included; nothing is
        simulated."""
        res = self._call("observe")
        self.obs, self.done = res["obs"], bool(res["done"])
        return self.obs

    def finish(self):
        """End the graded episode now: the cell opens the hand, lifts it, lets the cable settle and judges the settled
        cable, as at any other end; nothing else is simulated."""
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
