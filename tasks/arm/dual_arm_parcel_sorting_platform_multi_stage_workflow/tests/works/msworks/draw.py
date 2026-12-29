"""Keyed draws: every hidden quantity of the task comes from the task secret, a purpose and counters.

    draw(purpose, counters, n_bytes) = first n_bytes of
        BLAKE2b-512(key=K, msg=canonical(["msworks-draw/1", purpose, counters]) + block index (8 bytes, big endian))
        for block 0, 1, 2, ...

`counters` is a list of integers and strings (a stage key, an attempt, the released design's digest, a kit number,
...). Nothing else is random: the same hand-ins give the same draws, on the service and on the verifier.

Helpers turn draws into numbers without modulo bias: `uniform` (a float in [lo, hi)), `integer` (an int in
[lo, hi]), `choice`, `shuffled`, `normal` (Box-Muller from two uniforms).
"""

import hashlib
import math

from .canon import canonical

__all__ = ["Drawer", "draw"]

_TAG = "msworks-draw/1"


def _check_counters(counters):
    out = []
    for c in counters:
        if isinstance(c, bool) or not isinstance(c, (int, str)):
            raise TypeError("draw counters are integers and strings")
        out.append(c)
    return out


def draw(secret, purpose, counters, n_bytes):
    """n_bytes keyed bytes for (purpose, counters) under the task secret."""
    if not isinstance(purpose, str) or not purpose:
        raise ValueError("a draw needs a purpose")
    n = int(n_bytes)
    if not 0 <= n <= 1 << 24:
        raise ValueError("n_bytes out of range")
    msg = canonical([_TAG, purpose, _check_counters(counters)])
    key = bytes(secret)
    blocks = (n + 63) // 64                            # linear in n: one BLAKE2b block per 64 bytes
    out = [hashlib.blake2b(msg + b.to_bytes(8, "big"), key=key, digest_size=64).digest() for b in range(blocks)]
    return b"".join(out)[:n]


class Drawer(object):
    """Draws under one secret; `bind(*counters)` gives a drawer whose counters start with those."""

    def __init__(self, secret, prefix=()):
        self._secret = bytes(secret)
        self.prefix = tuple(_check_counters(prefix))

    def bind(self, *counters):
        return Drawer(self._secret, self.prefix + tuple(counters))

    def bytes(self, purpose, n_bytes, *counters):
        return draw(self._secret, purpose, list(self.prefix) + list(counters), n_bytes)

    def _u64(self, purpose, counters, k):
        raw = draw(self._secret, purpose, list(self.prefix) + list(counters) + ["u64", k], 8)
        return int.from_bytes(raw, "big")

    def uniform(self, purpose, lo=0.0, hi=1.0, *counters):
        """A float in [lo, hi): 53 random bits."""
        u = (self._u64(purpose, counters, 0) >> 11) * (1.0 / (1 << 53))
        return lo + (hi - lo) * u

    def integer(self, purpose, lo, hi, *counters):
        """An int in [lo, hi] (inclusive), by rejection: no modulo bias."""
        lo, hi = int(lo), int(hi)
        if hi < lo:
            raise ValueError("empty range")
        span = hi - lo + 1
        limit = (1 << 64) - ((1 << 64) % span)
        k = 0
        while True:
            v = self._u64(purpose, counters, k)
            if v < limit:
                return lo + v % span
            k += 1

    def choice(self, purpose, seq, *counters):
        seq = list(seq)
        if not seq:
            raise ValueError("choice from an empty sequence")
        return seq[self.integer(purpose, 0, len(seq) - 1, *counters)]

    def shuffled(self, purpose, seq, *counters):
        """A keyed Fisher-Yates permutation of `seq` (a new list)."""
        out = list(seq)
        for i in range(len(out) - 1, 0, -1):
            j = self.integer(purpose, 0, i, *(list(counters) + ["fy", i]))
            out[i], out[j] = out[j], out[i]
        return out

    def normal(self, purpose, mean=0.0, sigma=1.0, *counters):
        u1 = self.uniform(purpose, 0.0, 1.0, *(list(counters) + ["n1"]))
        u2 = self.uniform(purpose, 0.0, 1.0, *(list(counters) + ["n2"]))
        u1 = max(u1, 1e-300)
        return mean + sigma * math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)
