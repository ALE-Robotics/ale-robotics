"""Client for the single live graded curtain installation episode."""

import json
import socket


class GradedCurtainError(RuntimeError):
    """Error returned by the graded episode service."""


class GradedCurtain:
    """Line-delimited JSON-RPC client over the root-owned AF_UNIX socket."""

    def __init__(self, socket_path="/run/curtain-graded/graded.sock", timeout=420.0):
        self._req_id = 0
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(float(timeout))
        try:
            self.sock.connect(socket_path)
            self.reader = self.sock.makefile("rb")
        except OSError as exc:
            self.sock.close()
            raise GradedCurtainError("connection unavailable") from exc
        except BaseException:
            self.sock.close()
            raise

    def _call(self, method, **params):
        self._req_id += 1
        payload = json.dumps(
            {"id": self._req_id, "method": method, "params": params},
            separators=(",", ":"),
            allow_nan=False,
        ) + "\n"
        try:
            self.sock.sendall(payload.encode("utf-8"))
        except (ConnectionResetError, BrokenPipeError):
            self._receive()
            raise GradedCurtainError("connection closed") from None
        except OSError as exc:
            raise GradedCurtainError("connection unavailable") from exc
        msg = self._receive()
        if msg.get("error"):
            detail = msg.get("detail")
            raise GradedCurtainError(f"{msg['error']}: {detail}" if detail else str(msg["error"]))
        return msg["result"]

    def _receive(self):
        try:
            line = self.reader.readline(32 << 20)
        except OSError as exc:
            raise GradedCurtainError("connection closed") from exc
        if not line.endswith(b"\n"):
            raise GradedCurtainError("connection closed")
        msg = json.loads(line.decode("utf-8"))
        if msg.get("id") is None and msg.get("error"):
            detail = msg.get("detail")
            raise GradedCurtainError(f"{msg['error']}: {detail}" if detail else str(msg["error"]))
        return msg

    def status(self):
        return self._call("status")

    def start(self):
        return self._call("start")

    def observe(self):
        return self._call("observe")

    def act(self, action):
        return self._call("act", action=list(action))

    def finish(self):
        return self._call("finish")

    def close(self):
        try:
            self.reader.close()
        finally:
            self.sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def connect_graded():
    return GradedCurtain()
