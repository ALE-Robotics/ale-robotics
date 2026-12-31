"""Keyed draws: every hidden per-run quantity of the cell comes from a seed derived from the caller's key.

`seed_from_key(key, purpose, *parts)` = the first 8 bytes of BLAKE2b(key=key, data=purpose \\0 part \\0 ...) as an
unsigned integer with the top bit cleared (a 63-bit seed). The same key, purpose and parts give the same seed; the cell
itself never reads OS entropy.
"""
import hashlib

__all__ = ["seed_from_key", "seed_from_bytes"]


def seed_from_bytes(b):
    """a 63-bit seed from at least 8 bytes"""
    if len(b) < 8:
        raise ValueError("a seed needs 8 bytes")
    return int.from_bytes(bytes(b[:8]), "big") & ((1 << 63) - 1)


def seed_from_key(key, purpose, *parts):
    if not isinstance(key, (bytes, bytearray)) or not 16 <= len(key) <= 64:
        raise ValueError("the key is 16 to 64 bytes")
    h = hashlib.blake2b(key=bytes(key), digest_size=16)
    h.update(str(purpose).encode("utf-8"))
    for p in parts:
        h.update(b"\0")
        h.update(p if isinstance(p, (bytes, bytearray)) else str(p).encode("utf-8"))
    return seed_from_bytes(h.digest())
