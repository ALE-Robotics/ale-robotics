"""The ledger: one JSON object per line, chained with HMAC-SHA256 under a key derived from the task secret.

Every line has exactly the fields of FIELDS (null where a field does not apply) and is written in canonical JSON
(module canon) followed by a newline:

  seq              1, 2, ... in order
  t_utc            the wall clock at the event, "YYYY-MM-DDTHH:MM:SS.mmmZ"
  t_session_s      the service's own clock: seconds since the service started (monotonic, never decreasing)
  stage            1..N, or null for service events
  stage_key        the stage's key, or null
  event            one of EVENTS
  attempt          the stage's attempt the event belongs to, or null
  snapshot_sha256  the digest of the frozen hand-in (module freeze), or null
  passed           gate events: true or false
  q                gate events: the stage quality in [0, 1] (kept from the agent)
  items            gate events: the names of the failed acceptance items
  detail           a small object (no hidden values beyond q)
  prev             the previous line's mac ("0" * 64 for the first line)
  mac              HMAC-SHA256(ledger key, canonical JSON of the line without "mac"), hex

A line is appended with one write and an fsync before the event's reply is sent. The reader authenticates a ledger
line by line and returns the authenticated prefix and the first fault: a changed, dropped, reordered or inserted line
breaks the chain or the sequence; a ledger under a foreign key fails its first MAC; a cut last line has no newline
(the fault `cut` at the line after the authenticated ones: the writer cuts such a line off as never acknowledged, and
the verifier drops it the same way). A ledger cut at a line boundary is found against the sealed record (modules
worker, verify): it names the last sequence number and MAC and the MAC of the line before it.
"""

import hashlib
import hmac
import math
import os
import re
import stat
import threading

from .canon import canonical, loads_strict

__all__ = ["FIELDS", "EVENTS", "GENESIS", "LedgerError", "LedgerWriter", "authenticate", "read_ledger", "line_mac",
           "make_line", "strip_clock"]

FIELDS = ("seq", "t_utc", "t_session_s", "stage", "stage_key", "event", "attempt", "snapshot_sha256", "passed", "q",
          "items", "detail", "prev", "mac")
EVENTS = ("service_start", "stage_open", "submit", "gate", "kit", "facility_start", "facility_end", "mode", "closed",
          "fault", "session_begun", "practice")
CLOCK_FIELDS = ("t_utc", "t_session_s")
GENESIS = "0" * 64
MAX_LINE = 64 << 10
MAX_LEDGER = 32 << 20
MAX_ITEMS = 64
_HEX64 = re.compile(r"\A[0-9a-f]{64}\Z")
_UTC = re.compile(r"\A\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z\Z")
_KEY = re.compile(r"\A[a-z][a-z0-9-]{0,39}\Z")
_ITEM = re.compile(r"\A[a-z0-9][a-z0-9_.:-]{0,79}\Z")


class LedgerError(Exception):
    """A fault of the ledger: `code` (cut, not_json, not_canonical, fields, sequence, chain, mac, clock, types, size,
    first_event, unreadable) and `seq` (the 1-based line number where it was found)."""

    def __init__(self, code, seq, detail=""):
        Exception.__init__(self, "%s at line %s: %s" % (code, seq, detail))
        self.code, self.seq, self.detail = code, seq, detail


def line_mac(key, obj):
    """The MAC of a line object (its "mac" field, if any, is left out)."""
    body = {k: v for k, v in obj.items() if k != "mac"}
    return hmac.new(key, canonical(body), hashlib.sha256).hexdigest()


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def check_fields(obj, seq_hint=None):
    """Raise LedgerError("types") unless every field of a line object has its type."""
    s = seq_hint if seq_hint is not None else obj.get("seq")

    def bad(why):
        raise LedgerError("types", s, why)

    if not isinstance(obj.get("seq"), int) or isinstance(obj.get("seq"), bool) or obj["seq"] < 1:
        bad("seq")
    if not isinstance(obj.get("t_utc"), str) or not _UTC.match(obj["t_utc"]):
        bad("t_utc")
    if not _number(obj.get("t_session_s")) or obj["t_session_s"] < 0:
        bad("t_session_s")
    st = obj.get("stage")
    if st is not None and (not isinstance(st, int) or isinstance(st, bool) or not 1 <= st <= 99):
        bad("stage")
    sk = obj.get("stage_key")
    if sk is not None and (not isinstance(sk, str) or not _KEY.match(sk)):
        bad("stage_key")
    if (st is None) != (sk is None):
        bad("stage and stage_key go together")
    if obj.get("event") not in EVENTS:
        bad("event")
    a = obj.get("attempt")
    if a is not None and (not isinstance(a, int) or isinstance(a, bool) or not 1 <= a <= 100000):
        bad("attempt")
    d = obj.get("snapshot_sha256")
    if d is not None and (not isinstance(d, str) or not _HEX64.match(d)):
        bad("snapshot_sha256")
    p = obj.get("passed")
    if p is not None and not isinstance(p, bool):
        bad("passed")
    q = obj.get("q")
    if q is not None and (not _number(q) or not 0.0 <= float(q) <= 1.0):
        bad("q")
    it = obj.get("items")
    if it is not None:
        if not isinstance(it, list) or len(it) > MAX_ITEMS or not all(isinstance(x, str) and _ITEM.match(x)
                                                                       for x in it):
            bad("items")
    de = obj.get("detail")
    if de is not None and not isinstance(de, dict):
        bad("detail")
    for k in ("prev", "mac"):
        if k in obj and (not isinstance(obj[k], str) or not _HEX64.match(obj[k])):
            bad(k)


def make_line(key, seq, prev, fields):
    """(object, bytes) of a new line: `fields` gives the event's fields (missing ones are null)."""
    obj = {k: None for k in FIELDS if k not in ("mac",)}
    for k, v in fields.items():
        if k not in obj or k in ("seq", "prev"):
            raise ValueError("not a field a caller sets: %s" % k)
        obj[k] = v
    obj["seq"], obj["prev"] = seq, prev
    if obj["q"] is not None:
        obj["q"] = float(obj["q"])
    if obj["t_session_s"] is not None:
        obj["t_session_s"] = float(obj["t_session_s"])
    check_fields(obj)
    obj["mac"] = line_mac(key, obj)
    data = canonical(obj) + b"\n"
    if len(data) > MAX_LINE:
        raise ValueError("a ledger line is longer than %d bytes" % MAX_LINE)
    return obj, data


def authenticate(data, key):
    """(events, fault): the authenticated prefix of a ledger's bytes and the first fault (a LedgerError) or None."""
    events = []
    if len(data) > MAX_LEDGER:
        return events, LedgerError("size", 0, "the ledger is larger than %d bytes" % MAX_LEDGER)
    if not data:
        return events, LedgerError("first_event", 1, "the ledger is empty")
    lines = data.split(b"\n")
    tail = lines.pop()                                   # the bytes after the last newline
    prev, t_prev = GENESIS, 0.0
    for i, raw in enumerate(lines):
        seq = i + 1
        if len(raw) + 1 > MAX_LINE:
            return events, LedgerError("size", seq, "line too long")
        try:
            obj = loads_strict(raw)
        except (ValueError, UnicodeDecodeError):
            return events, LedgerError("not_json", seq)
        if not isinstance(obj, dict) or tuple(sorted(obj)) != tuple(sorted(FIELDS)):
            return events, LedgerError("fields", seq)
        try:
            if canonical(obj) != raw:
                return events, LedgerError("not_canonical", seq)
            check_fields(obj, seq)
        except LedgerError as exc:
            return events, exc
        except ValueError:
            return events, LedgerError("not_canonical", seq)
        if obj["seq"] != seq:
            return events, LedgerError("sequence", seq, "seq %r" % obj["seq"])
        if obj["prev"] != prev:
            return events, LedgerError("chain", seq)
        if not hmac.compare_digest(obj["mac"], line_mac(key, obj)):
            return events, LedgerError("mac", seq)
        if float(obj["t_session_s"]) < t_prev:
            return events, LedgerError("clock", seq, "the session clock went back")
        if seq == 1 and obj["event"] != "service_start":
            return events, LedgerError("first_event", seq)
        events.append(obj)
        prev, t_prev = obj["mac"], float(obj["t_session_s"])
    if tail:
        return events, LedgerError("cut", len(lines) + 1, "the last line has no newline")
    return events, None


def read_ledger(path, key, cap=MAX_LEDGER):
    """(events, fault) of the ledger file at `path` (a regular file; no link followed)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except OSError as exc:
        return [], LedgerError("unreadable", 0, type(exc).__name__)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            return [], LedgerError("unreadable", 0, "not a regular file")
        if st.st_size > cap:
            return [], LedgerError("size", 0, "larger than %d bytes" % cap)
        chunks = []
        while True:
            b = os.read(fd, 1 << 20)
            if not b:
                break
            chunks.append(b)
    finally:
        os.close(fd)
    return authenticate(b"".join(chunks), key)


def strip_clock(obj):
    """A line without its clock fields and its chain (for comparing two runs' ledgers)."""
    return {k: v for k, v in obj.items() if k not in CLOCK_FIELDS + ("prev", "mac")}


class LedgerWriter(object):
    """Appends lines to the ledger file. Opening it authenticates what is there; a last line without its newline (an
    event whose write never completed, so never acknowledged) is cut off. Any other fault refuses to open."""

    def __init__(self, path, key, log=None):
        self.path, self.key, self.lock = path, key, threading.Lock()
        self.fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        st = os.fstat(self.fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            os.close(self.fd)
            raise RuntimeError("the ledger is not a plain file")
        os.lseek(self.fd, 0, os.SEEK_SET)
        chunks = []
        while True:
            b = os.read(self.fd, 1 << 20)
            if not b:
                break
            chunks.append(b)
        data = b"".join(chunks)
        events, fault = authenticate(data, key) if data else ([], None)
        if fault is not None and fault.code == "cut":
            keep = data.rfind(b"\n") + 1
            os.ftruncate(self.fd, keep)
            os.fsync(self.fd)
            if log is not None:
                log.write(kind="ledger_tail_cut", bytes=len(data) - keep)
            fault = None
        if fault is not None:
            os.close(self.fd)
            raise LedgerError(fault.code, fault.seq, "the ledger does not authenticate: " + fault.detail)
        self.events = events
        self.prev = events[-1]["mac"] if events else GENESIS
        self.t_last = float(events[-1]["t_session_s"]) if events else 0.0

    @property
    def seq(self):
        return len(self.events)

    def append(self, **fields):
        """Append one event (fields as in FIELDS but seq, prev, mac) durably; returns the line object."""
        with self.lock:
            if float(fields.get("t_session_s", 0.0)) < self.t_last:
                fields["t_session_s"] = self.t_last          # the session clock never goes back in the ledger
            obj, data = make_line(self.key, self.seq + 1, self.prev, fields)
            n = os.write(self.fd, data)
            if n != len(data):
                raise OSError("a short write to the ledger")
            os.fsync(self.fd)
            self.events.append(obj)
            self.prev, self.t_last = obj["mac"], float(obj["t_session_s"])
            return obj

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass
