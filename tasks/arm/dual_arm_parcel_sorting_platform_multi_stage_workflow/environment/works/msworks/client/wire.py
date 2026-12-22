"""The socket helper of the works' clients (standard library only).

Every works socket speaks JSON lines: a request {"id": n, "method": "...", "params": {...}} and its reply
{"id": n, "result": ...} or {"id": n, "error": "<code>", "detail": "<text>"}. One request at a time per connection.
"""

import json
import socket

__all__ = ["Connection", "WorksError", "connect"]


class WorksError(Exception):
    """A refused request: `code` (a short name) and `detail` (what it means)."""

    def __init__(self, code, detail=""):
        Exception.__init__(self, "%s: %s" % (code, detail))
        self.code, self.detail = code, detail


class Connection(object):
    """One connection to a works socket; call(method, **params) returns the result or raises WorksError."""

    def __init__(self, path, timeout_s=None):
        self.path = path
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout_s)
        self.sock.connect(path)
        self.buf = b""
        self.next_id = 1

    def call(self, method, **params):
        rid = self.next_id
        self.next_id += 1
        try:
            self.sock.sendall((json.dumps({"id": rid, "method": method, "params": params}) + "\n").encode("utf-8"))
        except (BrokenPipeError, ConnectionResetError):
            pass                                      # the peer answered and closed (busy, closed): read it
        while True:
            while b"\n" not in self.buf:
                chunk = self.sock.recv(1 << 16)
                if not chunk:
                    raise WorksError("closed", "the works closed the connection")
                self.buf += chunk
            line, self.buf = self.buf.split(b"\n", 1)
            msg = json.loads(line.decode("utf-8"))
            if msg.get("id") not in (rid, None):
                continue
            if "error" in msg:
                raise WorksError(msg["error"], msg.get("detail", ""))
            return msg.get("result")

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def connect(path, timeout_s=None):
    return Connection(path, timeout_s)
