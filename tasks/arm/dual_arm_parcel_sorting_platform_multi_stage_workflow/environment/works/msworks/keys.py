"""The task secret and the keys derived from it.

The task secret K is 256 bits, stored as 64 hexadecimal characters (an optional trailing newline) in a root-only file
of the session's setup folder and of the verifier's hidden folder. Every key the service uses is derived from it:

    derive(K, purpose) = HMAC-SHA256(K, b"msworks-key/1\\0" + purpose)

Purposes in use: "ledger" (the ledger's MAC chain), "seal" (sealed files). Keyed draws use K itself as the BLAKE2b
key (module draw).
"""

import hashlib
import hmac
import os
import stat

__all__ = ["SecretError", "load_secret", "parse_secret", "derive", "fingerprint", "LEDGER", "SEAL"]

LEDGER = "ledger"
SEAL = "seal"
_PREFIX = b"msworks-key/1\0"
SECRET_BYTES = 32


class SecretError(Exception):
    """The task secret is missing or malformed."""


def parse_secret(text):
    """The secret's bytes from its file content (64 hex characters, optional trailing newline)."""
    if isinstance(text, (bytes, bytearray)):
        try:
            text = bytes(text).decode("ascii")
        except UnicodeDecodeError:
            raise SecretError("the task secret is not ASCII text")
    text = text.strip()
    if len(text) != 2 * SECRET_BYTES:
        raise SecretError("the task secret must be %d hexadecimal characters" % (2 * SECRET_BYTES))
    try:
        raw = bytes.fromhex(text)
    except ValueError:
        raise SecretError("the task secret is not hexadecimal")
    if raw == bytes(SECRET_BYTES):
        raise SecretError("the task secret is all zero")
    return raw


def load_secret(path):
    """Read the task secret from a regular file (no link is followed)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError as exc:
        raise SecretError("the task secret cannot be opened (%s)" % type(exc).__name__)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > 256:
            raise SecretError("the task secret is not a small regular file")
        data = os.read(fd, 257)
    finally:
        os.close(fd)
    return parse_secret(data)


def derive(secret, purpose):
    """A 32-byte key for one purpose."""
    if not isinstance(secret, (bytes, bytearray)) or len(secret) < 16:
        raise SecretError("a key needs the task secret's bytes")
    return hmac.new(bytes(secret), _PREFIX + purpose.encode("utf-8"), hashlib.sha256).digest()


def fingerprint(key):
    """A public tag of a key (first 16 hex characters of sha256 over a domain prefix): tells two keys apart in a log
    without revealing either."""
    return hashlib.sha256(b"msworks-fingerprint/1\0" + bytes(key)).hexdigest()[:16]
