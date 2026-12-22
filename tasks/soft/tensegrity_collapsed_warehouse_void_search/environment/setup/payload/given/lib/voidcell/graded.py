"""The graded episode's connection: this session's one graded episode, which you drive yourself, live, through the same
station calls a program makes (station_api.md, section 12).

    import sys
    sys.path.insert(0, "/home/user/given/lib")
    from voidcell.graded import connect_graded

    station = connect_graded()          # a GradedStation: the voidcell.client.Station proxy on the graded episode
    print(station.status())             # started / ended, steps, sim_time, frames_used, the time left in each window
    station.start()                     # ONCE per session: freezes /home/user/submission, then the episode begins
    m = station.mission()
    f = station.get_frame()
    station.run_primitive("roll_120_120", [0, 3, 5])
    while station.status()["busy"]:     # the station's own status() of the cable controller (section 5.4)
        station.step(0.5)
    station.close()                     # disconnects: the episode stays exactly where it is

A later script connects again with connect_graded() and goes on from there; station.finish() ends the graded episode.
A program's solve(station) runs on it unchanged: solve(connect_graded()) (after start()). Mind that a program which
calls finish() at its end ends the graded episode there.

`status()` is the station's own call of section 5.4 (the cable controller: t, busy, kind, ...) once the episode has
started, as for a program; the graded episode's own state (started, ended, the windows, the freeze) is
`graded_status()`, at any time.

The service holds the episode, not the connection: a closed connection, or a script that ends or crashes, leaves it
where it is, and simulated time passes only inside step(). One client at a time: a second connection gets
StationError `busy`. A connection that sends nothing for 15 minutes is closed by the service; the next call on this
proxy then connects again by itself.

This module only reaches the graded episode's service (it opens a Unix socket): a scored episode hands solve(station)
its own station over its standard streams and has no such service, so do not call connect_graded() from solve().
"""

import json
import socket

from voidcell.client import Station, StationError

__all__ = ["GradedStation", "connect_graded", "GRADED_SOCKET", "StationError"]

# the graded episode's service (its directory and the socket belong to the service; you can connect, nothing more)
GRADED_SOCKET = "/run/voidgrade/graded.sock"


class GradedStation(Station):
    """This session's graded episode, through its service (connect_graded()). The calls of Station (mission,
    get_frame, telemetry, status, run_primitive, set_targets, stop, report_point, step, finish, pose) go to the graded
    episode; besides them:

      start()           starts the graded episode: once per session, never undone (a second call answers
                        `already_started`); the program in /home/user/submission is frozen first (the instruction says
                        what that means);
      graded_status()   {started, ended, end_reason, steps, sim_time, frames_used, start_window_left_s,
                         graded_window_left_s, program_frozen, ...}: never the episode's score;
      close()           disconnects; the episode stays where it is (connect_graded() again to go on).

    Before start() the station's calls answer `not_started`, after the episode's end `episode_over` (finish() then
    just answers {"done": true})."""

    def __init__(self, path=GRADED_SOCKET):
        self._path = str(path)
        self._sock = None
        self._rfile = None
        self._reconnect_error = None
        self.service = None
        Station.__init__(self, self._send_line, self._recv_line)
        self._close = self._disconnect
        self._connect()

    def _call(self, method, **params):
        if self._sock is None:
            self._connect()                 # raises `busy` / `unreachable` as they are
        self._reconnect_error = None
        try:
            return Station._call(self, method, **params)
        except StationError as e:
            err, self._reconnect_error = self._reconnect_error, None
            if err is not None and e.code == "closed":
                raise err                   # the connection was gone and could not be made again (`busy`, ...)
            raise

    def _connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.connect(self._path)
        except OSError as e:
            s.close()
            raise StationError("unreachable", "the graded episode's service is not reachable at %s (%s)" % (
                self._path, e.__class__.__name__))
        self._sock = s
        self._rfile = s.makefile("r", encoding="utf-8", newline="\n")
        line = self._rfile.readline()
        try:
            hello = json.loads(line) if line else None
        except ValueError:
            hello = None
        if not isinstance(hello, dict) or "error" in hello or "service" not in hello:
            self._disconnect()
            if isinstance(hello, dict) and "error" in hello:
                raise StationError(str(hello["error"]), str(hello.get("detail") or ""))
            raise StationError("protocol", "the graded episode's service did not greet")
        self.service = hello["service"]

    def _send_line(self, text):
        data = text.encode("utf-8")
        if self._sock is None:
            self._connect()
        try:
            self._sock.sendall(data)
        except (BrokenPipeError, ConnectionResetError):
            # the service had closed this connection (idle): the request never reached it; connect again and send it
            self._disconnect()
            try:
                self._connect()
            except StationError as e:
                self._reconnect_error = e
                raise
            self._sock.sendall(data)

    def _recv_line(self):
        return self._rfile.readline() if self._rfile is not None else ""

    def _disconnect(self):
        for f in (self._rfile, self._sock):
            if f is not None:
                try:
                    f.close()
                except OSError:
                    pass
        self._rfile = self._sock = None

    def start(self):
        """Start the graded episode (once per session). Before the start is charged the program in
        /home/user/submission is frozen: that copy is the program graded on the hidden sites."""
        return self._call("start")

    def graded_status(self):
        """started / ended (and why), steps, sim_time, frames_used, the time left in each window (seconds), and what
        was frozen (`program_frozen`)."""
        return self._call("graded_status")

    def close(self):
        """Disconnect; the graded episode stays where it is."""
        self._disconnect()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def connect_graded(path=GRADED_SOCKET):
    """The graded episode's station (a GradedStation), connected to its service. Raises StationError `busy` while
    another client is connected, `unreachable` when the service cannot be reached."""
    return GradedStation(path)
