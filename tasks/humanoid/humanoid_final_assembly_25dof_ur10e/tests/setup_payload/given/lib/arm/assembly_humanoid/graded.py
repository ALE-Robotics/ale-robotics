"""The graded episode you play yourself in this session: `connect_graded()` connects to the graded episode's service
over its Unix socket and returns a `GradedCell`, the cell's proxy (`HumanoidCell`: describe, get_state, set_control,
command, step, get_camera, finish, exactly as ~/given/cell/cell_api.md documents them) with status(), start() and
close() besides. A program's solve(cell) runs on it unchanged: solve(connect_graded()) after start().

    import sys; sys.path.insert(0, "/home/user/given/lib")
    from arm.assembly_humanoid.graded import CellError, connect_graded
    from arm.assembly_humanoid.client import decode_frame

    cell = connect_graded()           # starts nothing
    print(cell.status())              # where the graded episode stands
    cell.start()                      # freezes the submission folder, then starts THE graded episode (once)
    info = cell.describe()            # from here on, the calls of the program's cell
    rgb, depth = decode_frame(cell.get_camera("top"))
    cell.step(50)
    cell.close()                      # this connection only: the episode stays exactly where it is
    ...                               # a later script: cell = connect_graded() and go on
    cell.finish()                     # ends the graded episode for good

One connection at a time: while another one is open, connect_graded() raises CellError("busy: ..."). The episode
lives in the service, not in the connection. Before start() the cell's calls raise CellError("not_started: ..."), after
the episode's end CellError("episode_over: ..."). An error reply raises CellError("<code>") as the program's cell
does, with ": <detail>" appended when the service explains it.

This module only reaches the graded episode's service (it opens a Unix socket): the grader's runs of your program on
the hidden episodes hand solve(cell) its own cell over its standard streams and have no such service, so do not call
connect_graded() from solve().
"""

import json
import os

from .client import CellError, HumanoidCell, decode_frame

__all__ = ["GradedCell", "connect_graded", "CellError", "decode_frame", "GRADED_SOCKET"]

# the graded episode's service (its directory and the socket belong to the service; you can connect, nothing more);
# $ARB_GRADED_SOCKET overrides it
GRADED_SOCKET = "/run/arb-graded/graded.sock"


class GradedCell(HumanoidCell):
    """The graded episode's cell (connect_graded()): the calls of the program's cell, plus status(), start() and
    close(). close() (or the end of this process) leaves the episode exactly where it is and the next connect_graded()
    resumes it; finish() ends it for good."""

    def __init__(self, send, recv, close):
        HumanoidCell.__init__(self, send, recv)
        self._close = close

    def _call(self, method, **params):
        self._id += 1
        self._send(json.dumps({"id": self._id, "method": method, "params": params}) + "\n")
        line = self._recv()
        if not line:
            raise CellError("closed: the graded episode's service closed the connection")
        reply = json.loads(line)
        if reply.get("id") != self._id:
            raise CellError("reply id mismatch")
        if "error" in reply:
            detail = reply.get("detail")
            raise CellError("%s: %s" % (reply["error"], detail) if detail else reply["error"])
        return reply.get("result")

    def status(self):
        """Where the graded episode stands, at any time: started, ended, end (how it ended), steps (step calls),
        sim_time, sim_time_max, camera_frames_used, camera_frames_max, prep_window_left_s, graded_window_left_s
        (seconds; None where a window does not apply) and submission_frozen ("ok" | "too_large" | None)."""
        return self._call("status")

    def start(self):
        """Freeze the submission folder, then start the graded episode: once per session, never undone (a second start
        raises "already_started"; after the preparation window, "prep_window_closed"). Returns status()."""
        return self._call("start")

    def close(self):
        """Close this connection only; the episode stays exactly where it is."""
        self._close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def connect_graded(path=None, timeout=None):
    """The graded episode's cell over its Unix stream socket: `path` (default $ARB_GRADED_SOCKET or GRADED_SOCKET).
    Connecting starts nothing (see GradedCell.start). `timeout` (s, optional) bounds every socket operation; the cell's
    first camera frame takes about a minute. One connection at a time: while another one is open this raises
    CellError("busy: ..."). Returns a GradedCell; close() it when the script is done with it."""
    import socket
    if path is None:
        path = os.environ.get("ARB_GRADED_SOCKET", GRADED_SOCKET)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        if timeout is not None:
            s.settimeout(float(timeout))
        s.connect(path)
    except OSError as e:
        s.close()
        raise CellError("unreachable: cannot reach the graded episode's service at %s (%s)" % (path, e))
    rf = s.makefile("r", encoding="utf-8", newline="\n")
    wf = s.makefile("w", encoding="utf-8", newline="\n")

    def send(text):
        wf.write(text)
        wf.flush()

    def recv():
        return rf.readline()

    def close():
        for f in (wf, rf):
            try:
                f.close()
            except Exception:  # noqa: BLE001
                pass
        s.close()

    # the service answers a connection it refuses (busy, forbidden) with one error line: a status request first
    try:
        send(json.dumps({"id": 0, "method": "status", "params": {}}) + "\n")
        line = recv()
    except OSError as e:
        close()
        raise CellError("closed: the connection to the graded episode's service broke (%s)" % type(e).__name__)
    try:
        reply = json.loads(line) if line else None
    except ValueError:
        reply = None
    if not isinstance(reply, dict) or "error" in reply or reply.get("id") != 0:
        close()
        if isinstance(reply, dict) and "error" in reply:
            detail = reply.get("detail")
            raise CellError("%s: %s" % (reply["error"], detail) if detail else reply["error"])
        raise CellError("closed: the graded episode's service did not answer")
    return GradedCell(send, recv, close)
