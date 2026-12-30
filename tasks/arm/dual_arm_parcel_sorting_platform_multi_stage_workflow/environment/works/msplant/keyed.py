"""Keyed deterministic draws.

Every hidden quantity of the plant comes from `Stream(key, purpose)`: BLAKE2b keyed with a 32-byte key over
`purpose || 0x00 || counter (8 bytes, big endian)`; each 64-byte digest gives eight 64-bit words, of each the top 53
bits scaled by 2^-53 give one uniform in [0, 1). Nothing else is random: the same key and purpose give the same
numbers on every machine.
"""
import hashlib
import struct

WORDS_PER_DIGEST = 8


def subkey(key, purpose):
    """A 32-byte key derived from `key` for one purpose (for handing a draw on to another module)."""
    return hashlib.blake2b(purpose.encode("utf-8"), key=bytes(key), digest_size=32).digest()


class Stream:
    """A stream of uniforms in [0, 1) for one (key, purpose)."""

    def __init__(self, key, purpose):
        key = bytes(key)
        if not 16 <= len(key) <= 64:
            raise ValueError("a key is 16 to 64 bytes")
        self._key = key
        self._purpose = purpose.encode("utf-8") + b"\x00"
        self._counter = 0
        self._buf = []

    def _refill(self):
        d = hashlib.blake2b(self._purpose + struct.pack(">Q", self._counter), key=self._key, digest_size=64).digest()
        self._counter += 1
        words = struct.unpack(">8Q", d)
        self._buf = [(w >> 11) * (1.0 / 9007199254740992.0) for w in words][::-1]

    def position(self):
        """The stream's position (how many uniforms it has given), for a restart."""
        return self._counter * WORDS_PER_DIGEST - len(self._buf)

    def seek(self, pos):
        """Go to a position given by `position()`: the next uniform is the one that would have followed."""
        pos = int(pos)
        if pos < 0:
            raise ValueError("a stream position is at least 0")
        self._counter = pos // WORDS_PER_DIGEST
        self._buf = []
        rest = pos % WORDS_PER_DIGEST
        if rest:
            self._refill()
            del self._buf[len(self._buf) - rest:]

    def uniform(self, lo=0.0, hi=1.0):
        if not self._buf:
            self._refill()
        return lo + (hi - lo) * self._buf.pop()

    def uniforms(self, n, lo=0.0, hi=1.0):
        return [self.uniform(lo, hi) for _ in range(int(n))]

    def symmetric(self, half):
        """Uniform in [-half, +half]."""
        return self.uniform(-half, half)

    def normal_like(self):
        """Sum of four uniforms, centred and scaled to unit variance (bounded: |x| < 3.47)."""
        s = self.uniform() + self.uniform() + self.uniform() + self.uniform() - 2.0
        return s * 1.7320508075688772

    def log_uniform(self, lo, hi):
        """exp(uniform(log lo, log hi)) computed without a transcendental call per draw: lo * (hi/lo)^u by the
        float power (deterministic for the same inputs)."""
        u = self.uniform()
        return lo * (hi / lo) ** u

    def choice_index(self, n):
        return min(int(self.uniform() * n), n - 1)

    def unit_vector(self):
        """A direction uniform on the sphere (rejection from the cube)."""
        while True:
            x, y, z = self.uniform(-1, 1), self.uniform(-1, 1), self.uniform(-1, 1)
            r2 = x * x + y * y + z * z
            if 1e-6 < r2 <= 1.0:
                r = r2 ** 0.5
                return [x / r, y / r, z / r]
