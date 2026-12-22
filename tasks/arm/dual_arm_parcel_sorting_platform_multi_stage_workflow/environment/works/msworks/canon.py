"""Canonical JSON: one byte string per value, so that a MAC over it is well defined.

Keys sorted, no whitespace, ASCII only (non-ASCII escaped), no NaN or infinity. Floats are written by Python's
shortest round-trip repr, so a value read back and written again gives the same bytes.
"""

import json
import math

__all__ = ["canonical", "loads_strict", "check_json_value", "finite_dumps", "finite_number", "MAX_DEPTH", "INT_LIMIT"]


INT_LIMIT = 1 << 63                     # the strict loader refuses integers of this magnitude and above


def _reject_constant(name):
    raise ValueError("non-finite number %s" % name)


def _parse_float(text):
    """A JSON number with a fraction or an exponent: finite only (a literal that overflows, 1e400, is refused)."""
    v = float(text)
    if not math.isfinite(v):
        raise ValueError("non-finite number %s" % text[:40])
    return v


def _parse_int(text):
    """A JSON integer: below INT_LIMIT in magnitude (so that it converts to a finite float)."""
    if len(text) > 21:
        raise ValueError("integer too large")
    v = int(text)
    if not -INT_LIMIT < v < INT_LIMIT:
        raise ValueError("integer too large")
    return v


def check_json_value(value, depth=0, max_depth=32):
    """Raise ValueError unless `value` is plain JSON (dict with str keys, list, str, int, finite float, bool, None)."""
    if depth > max_depth:
        raise ValueError("JSON value nested too deeply")
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise ValueError("JSON object keys must be strings")
            check_json_value(v, depth + 1, max_depth)
    elif isinstance(value, (list, tuple)):
        for v in value:
            check_json_value(v, depth + 1, max_depth)
    elif isinstance(value, bool) or value is None or isinstance(value, str):
        return
    elif isinstance(value, int):
        return
    elif isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("non-finite number")
    else:
        raise ValueError("not a JSON value: %s" % type(value).__name__)


def canonical(value):
    """The canonical bytes of a JSON value."""
    check_json_value(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


MAX_DEPTH = 32


def _depth_ok(text, max_depth):
    """False when brackets nest deeper than max_depth anywhere (strings skipped); linear, no recursion."""
    depth, in_str, esc = 0, False, False
    for ch in text:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "[{":
            depth += 1
            if depth > max_depth:
                return False
        elif ch in "]}":
            depth -= 1
    return True


def loads_strict(data, max_bytes=None, max_depth=MAX_DEPTH):
    """Parse JSON bytes; every non-finite number is refused however it is written (NaN, Infinity, a literal that
    overflows such as 1e400), as are integers of magnitude 2**63 or more, input above `max_bytes` and nesting deeper
    than `max_depth` (checked before parsing, so a deep line never reaches the recursive parser). Every refusal is a
    ValueError."""
    if max_bytes is not None and len(data) > max_bytes:
        raise ValueError("JSON input larger than %d bytes" % max_bytes)
    if isinstance(data, (bytes, bytearray)):
        try:
            data = bytes(data).decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("JSON input is not UTF-8 (%s)" % exc.reason)
    if max_depth is not None and data.count("[") + data.count("{") > max_depth and not _depth_ok(data, max_depth):
        raise ValueError("JSON nested deeper than %d" % max_depth)
    try:
        return json.loads(data, parse_constant=_reject_constant, parse_float=_parse_float, parse_int=_parse_int)
    except RecursionError:
        raise ValueError("JSON nested too deeply")


def finite_dumps(value):
    """JSON text of a reply: plain JSON with finite numbers only (ValueError otherwise)."""
    check_json_value(value, max_depth=64)
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


def finite_number(v, lo=None, hi=None):
    """v as a float when it is a finite real number (int, float or a numeric scalar such as numpy's; not a bool)
    inside [lo, hi]; None otherwise. A check written so that a non-finite value always fails it."""
    import numbers
    if isinstance(v, bool) or type(v).__name__ in ("bool_", "bool") or not isinstance(v, numbers.Real):
        return None
    try:
        f = float(v)
    except (OverflowError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    if (lo is not None and not f >= lo) or (hi is not None and not f <= hi):
        return None
    return f
