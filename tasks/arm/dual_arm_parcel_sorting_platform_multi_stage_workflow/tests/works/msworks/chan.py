"""Framed messages between the service's own processes (supervisor, worker, facilities) over a socketpair.

A frame is a 4-byte big-endian length, a JSON header of that length, and, when the header has "payload": n, n raw
bytes. Headers are capped at 1 MiB, payloads at 512 MiB.
"""

import json
import struct

__all__ = ["send", "recv", "ChannelClosed"]

MAX_HEADER = 1 << 20
MAX_PAYLOAD = 512 << 20


class ChannelClosed(Exception):
    pass


def _recv_exact(sock, n):
    chunks, got = [], 0
    while got < n:
        b = sock.recv(min(n - got, 1 << 20))
        if not b:
            raise ChannelClosed("the channel closed")
        chunks.append(b)
        got += len(b)
    return b"".join(chunks)


def send(sock, header, payload=None):
    h = dict(header)
    if payload is not None:
        h["payload"] = len(payload)
    data = json.dumps(h, separators=(",", ":"), allow_nan=False).encode("utf-8")
    if len(data) > MAX_HEADER:
        raise ValueError("a channel header is larger than 1 MiB")
    sock.sendall(struct.pack(">I", len(data)) + data)
    if payload is not None:
        sock.sendall(payload)


def recv(sock):
    """(header, payload or None)."""
    n = struct.unpack(">I", _recv_exact(sock, 4))[0]
    if n > MAX_HEADER:
        raise ValueError("a channel header is larger than 1 MiB")
    header = json.loads(_recv_exact(sock, n).decode("utf-8"))
    if not isinstance(header, dict):
        raise ValueError("a channel header is an object")
    payload = None
    if "payload" in header:
        m = int(header.pop("payload"))
        if not 0 <= m <= MAX_PAYLOAD:
            raise ValueError("a channel payload out of range")
        payload = _recv_exact(sock, m)
    return header, payload
