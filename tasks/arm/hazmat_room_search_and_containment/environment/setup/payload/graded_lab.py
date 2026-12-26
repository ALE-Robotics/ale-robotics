"""Connection to the graded lab. Closing a connection leaves the run available for another script."""
import json
import socket

_SOCKET = "/run/lab-graded/graded.sock"


class GradedError(RuntimeError):
    """The service refused the request or the transport ended."""


class Lab:
    def __init__(self):
        self._n = 0
        self._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._socket.settimeout(330.0)
        try:
            self._socket.connect(_SOCKET)
            self._recv = self._socket.makefile("rb")
        except OSError as exc:
            self._socket.close()
            raise GradedError("connection unavailable") from exc

    def _call(self, method, **params):
        self._n += 1
        request = {"id": self._n, "method": method, "params": params}
        line = (json.dumps(request, allow_nan=False) + "\n").encode()
        try:
            try:
                self._socket.sendall(line)
            except BrokenPipeError:
                pass  # A busy server may have replied and closed already.
            result = self._recv.readline(16 << 20)
        except OSError as exc:
            raise GradedError("connection closed") from exc
        if not result.endswith(b"\n"):
            raise GradedError("connection closed")
        reply = json.loads(result)
        if "error" in reply:
            raise GradedError(reply["error"])
        if reply.get("id") != self._n:
            raise GradedError("unexpected response number")
        return reply["result"]

    def start(self):
        return self._call("start")

    def status(self):
        return self._call("status")

    def observe(self):
        return self._call("observe")

    def step(self, action):
        return self._call("step", action=action)

    def finish(self):
        return self._call("finish")

    def close(self):
        self._recv.close()
        self._socket.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def connect_graded():
    return Lab()
