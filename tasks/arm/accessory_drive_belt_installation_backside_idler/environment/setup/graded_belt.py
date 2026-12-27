
"""One live installation, using the same Cell methods as the program grader."""
import json
import os
from pathlib import Path
import socket
import sys

sys.path.insert(0, str(Path(os.environ.get("ALE_HOME", "/home/user")) / "given/lib"))
from beltcell.client import Cell, CellError, decode_frame  # noqa: E402, F401


class GradedBelt(Cell):
    def __init__(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(420.0)
        try:
            self.sock.connect("/run/belt-graded/graded.sock")
            self.reader = self.sock.makefile("rb")
        except OSError as exc:
            self.sock.close()
            raise CellError("connection unavailable") from exc
        except BaseException:
            self.sock.close()
            raise
        super().__init__(self.send, self.receive)

    def send(self, text):
        try:
            self.sock.sendall(text.encode("utf-8"))
        except (ConnectionResetError, BrokenPipeError):
            # A rejected second connection may already have a complete busy reply queued.
            self.receive()
            raise CellError("connection closed") from None
        except OSError as exc:
            raise CellError("connection unavailable") from exc

    def receive(self):
        try:
            line = self.reader.readline(16 << 20)
        except OSError as exc:
            raise CellError("connection closed") from exc
        if not line.endswith(b"\n"):
            raise CellError("connection closed")
        if len(line) <= 2048:
            notice = json.loads(line)
            if notice.get("id") is None and notice.get("error"):
                raise CellError(notice["error"])
        return line.decode("utf-8")

    def status(self):
        return self._call("status")

    def start(self):
        return self._call("start")

    def close(self):
        self.reader.close()
        self.sock.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def connect_graded():
    return GradedBelt()
