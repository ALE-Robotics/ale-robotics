"""Numbers of the site's documents, each read from where the station's code reads it.

A binding is a string ``<kind>:<where>``:

    cfg:<a.b.c>            the station's configuration as the cell, the site and the grader load it
                           (``config.load_config`` of the package's ``station_config.json``)
    site:<a.b.c>           the site's public facts (``install.load_site()``: ``site_public.json``)
    py:<module>:<NAME.k>   a constant of a module (attributes, dict keys and list indices after the name)
    src:<module>:<regex>   a literal in a module's code where the code has no name for it (the regex's group 1)
    calc:<name>(<arg>)     a figure derived from other bindings (``CALC``)

``Doc.n(binding, fmt, scale)`` prints ``fmt % (value * scale)`` and records the use; ``resolve(binding)`` gives the
value as the code holds it now. A binding that does not resolve to a finite number is an error of the generator.
"""

import importlib
import inspect
import json
import math
import os
import re
import textwrap

__all__ = ["resolve", "resolve_any", "Doc", "GenError", "CALC", "PKG_DIR", "source_line", "numbers", "code_numbers"]

PKG_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WIDTH = 118
_CACHE = {}


class GenError(RuntimeError):
    """A number the code does not define (the generator never prints a blank or a guess)."""


def _config():
    if "cfg" not in _CACHE:
        from msstation.config import load_config
        _CACHE["cfg"] = load_config(os.path.join(PKG_DIR, "station_config.json"))
    return _CACHE["cfg"]


def _site():
    if "site" not in _CACHE:
        from msstation import install
        _CACHE["site"] = install.load_site()
    return _CACHE["site"]


def clear_cache():
    _CACHE.clear()


def _walk(v, keys, where):
    for k in keys:
        if isinstance(v, dict):
            if k not in v:
                raise GenError("%s: no key %r" % (where, k))
            v = v[k]
        elif isinstance(v, (list, tuple)):
            try:
                v = v[int(k)]
            except (ValueError, IndexError):
                raise GenError("%s: no index %r" % (where, k))
        else:
            if not hasattr(v, k):
                raise GenError("%s: no attribute %r" % (where, k))
            v = getattr(v, k)
    return v


def _calc_parts(rest):
    m = re.fullmatch(r"([a-z_0-9]+)(?:\(([^)]*)\))?", rest)
    if not m:
        raise GenError("calc:%s is not name(arg)" % rest)
    return m.group(1), m.group(2) or ""


def resolve_any(binding):
    """The value a binding names (any JSON-like type)."""
    kind, _, rest = binding.partition(":")
    if kind == "cfg":
        return _walk(_config(), rest.split("."), binding)
    if kind == "site":
        return _walk(_site(), rest.split("."), binding)
    if kind == "py":
        mod, _, attr = rest.partition(":")
        try:
            m = importlib.import_module(mod)
        except ImportError as e:
            raise GenError("%s: %s" % (binding, e))
        parts = attr.split(".")
        return _walk(m, parts, binding)
    if kind == "src":
        mod, _, rx = rest.partition(":")
        try:
            text = inspect.getsource(importlib.import_module(mod))
        except (ImportError, OSError, TypeError) as e:
            raise GenError("%s: %s" % (binding, e))
        hit = re.search(rx, text)
        if not hit:
            raise GenError("%s: the code no longer holds this literal" % binding)
        return float(hit.group(1))
    if kind == "calc":
        name, arg = _calc_parts(rest)
        if name not in CALC:
            raise GenError("%s: no such derived figure" % binding)
        return CALC[name](arg)
    raise GenError("%s: unknown binding kind" % binding)


def resolve(binding):
    """The finite number a binding names."""
    v = resolve_any(binding)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
        raise GenError("%s is not a finite number (%r)" % (binding, v))
    return v


def source_line(binding):
    """``file:line`` of the place a binding reads (for the sources table): the module's file and the first line
    that holds the name, the key or the literal."""
    kind, _, rest = binding.partition(":")
    if kind in ("cfg", "site"):
        path = os.path.join(PKG_DIR, "station_config.json" if kind == "cfg" else "site_public.json")
        parts = rest.split(".")
        while len(parts) > 1 and parts[-1].isdigit():
            parts.pop()
        key = parts[-1]
        found = _grep_line(path, '"%s"' % key)
        if found is None and kind == "cfg":
            path = os.path.join(PKG_DIR, "config.py")
            found = _grep_line(path, '"%s"' % key)
        return "%s:%s" % (os.path.relpath(path, os.path.dirname(PKG_DIR)), found or "?")
    if kind in ("py", "src"):
        mod, _, what = rest.partition(":")
        try:
            path = inspect.getsourcefile(importlib.import_module(mod))
        except (ImportError, TypeError):
            return "?"
        if kind == "py":
            parts = what.split(".")
            needle = parts[0]
            found = _grep_line(path, needle + " =") or _grep_line(path, needle)
            if len(parts) > 1 and not parts[1].isdigit() and found:
                found = _grep_line(path, parts[1] + ":") if hasattr(_walk(importlib.import_module(mod), parts[:1],
                                                                          binding), "__dataclass_fields__") else found
                found = found or _grep_line(path, needle)
        else:
            found = None
            with open(path, encoding="utf-8") as fh:
                for i, line in enumerate(fh, 1):
                    if re.search(what, line):
                        found = i
                        break
        return "%s:%s" % (os.path.relpath(path, os.path.dirname(PKG_DIR)), found or "?")
    if kind == "calc":
        return "derived (docs/gen_site_docs.py CALC)"
    return "?"


def _grep_line(path, needle):
    try:
        with open(path, encoding="utf-8") as fh:
            for i, line in enumerate(fh, 1):
                if needle in line:
                    return i
    except OSError:
        return None
    return None


# ---------------------------------------------------------------------------------------------- derived figures
def _cam(arg):
    return "cfg:cameras.list.%s" % arg


def _fx(arg):
    h = resolve(_cam(arg) + ".size.1")
    fovy = resolve(_cam(arg) + ".fovy_deg")
    return 0.5 * h / math.tan(0.5 * math.radians(fovy))


def _fovx(arg):
    w = resolve(_cam(arg) + ".size.0")
    return math.degrees(2.0 * math.atan(0.5 * w / _fx(arg)))


def _program_time(arg):
    dur = resolve("cfg:line.shifts.%s" % (arg or "duration_s"))
    return resolve("cfg:budgets.program_time_factor") * dur + resolve("cfg:budgets.program_time_extra_s")


def _frames(arg):
    dur = resolve("cfg:line.shifts.%s" % (arg or "duration_s"))
    return math.floor(resolve("cfg:budgets.frames_per_shift_s") * dur)


def _cpu(arg):
    return resolve("cfg:cpu_cap_factor") * _program_time(arg)


def _ticks_s(arg):
    """ticks of the configuration named by arg, in seconds"""
    return resolve("cfg:cameras.%s" % arg) * resolve("py:msstation.cell:CONTROL_DT")


def _frame_age_max(arg):
    tick = resolve("py:msstation.cell:CONTROL_DT")
    return _ticks_s("delay_ticks") + tick * (resolve("cfg:cameras.exposure_ticks") - 1)


def _frame_rate(arg):
    return 1.0 / _ticks_s("exposure_ticks")


def _steps_s(arg):
    return resolve("cfg:budgets.max_ticks_per_step") * resolve("py:msstation.cell:CONTROL_DT")


def _slew_tick(arg):
    return resolve("cfg:world.target_speed_limit_rad_s") * resolve("py:msstation.cell:CONTROL_DT")


def _stops_lock(arg):
    return resolve("cfg:safety.max_stops") + 1


def _press_s(arg):
    return resolve("cfg:safety.%s" % (arg or "press_ticks")) * resolve("py:msstation.cell:CONTROL_DT")


def _phys_per_tick(arg):
    return round(resolve("py:msstation.cell:CONTROL_DT") / resolve("py:msstation.cell:PHYSICS_DT"))


def _steps_of_bits(arg):
    return (1 << int(resolve("py:msplant.drive:BITS.%s" % arg))) - 1


def _hours(arg):
    return resolve(arg.replace("~", ":")) / 3600.0


def _minutes(arg):
    return resolve(arg.replace("~", ":")) / 60.0


def _hold_ticks(arg):
    return round(resolve("cfg:world.gripper_object.hold_s") / resolve("py:msstation.cell:CONTROL_DT"))


def _unit_cam_tol(arg):
    """the as-built wrist camera sites' published tolerance (the works' unit build): position_m or angle_deg"""
    from msplant import robot
    return float(robot._camera_tolerance()[arg])


def _grading_runs(arg):
    """the shift runs of one grading at most: every graded shift once and the re-runs after failures of the cell and
    after deaths of a grader worker (deploy.grading_bounds)"""
    from msstation.deploy import grading_bounds
    return grading_bounds({}, resolve("py:msstation.shiftsets:GRADED_SET.shifts"))["shift_runs_at_most"]


CALC = {
    "grading_shift_runs": _grading_runs,
    "fx": _fx, "fovx_deg": _fovx, "program_time_s": _program_time, "frames": _frames, "cpu_s": _cpu,
    "ticks_s": _ticks_s, "frame_age_max_s": _frame_age_max, "frame_rate_hz": _frame_rate, "step_max_s": _steps_s,
    "slew_per_tick": _slew_tick, "lockout_stop": _stops_lock, "press_s": _press_s,
    "physics_steps_per_tick": _phys_per_tick, "code_steps": _steps_of_bits, "hours": _hours, "minutes": _minutes,
    "hold_ticks": _hold_ticks, "unit_camera_tolerance": _unit_cam_tol,
}


# ---------------------------------------------------------------------------------------------- the text
class Doc(object):
    """A document's lines and the record of every number printed in it."""

    def __init__(self):
        self.lines = []
        self.uses = []

    def n(self, binding, fmt="%g", scale=1.0, tag=None):
        v = resolve(binding)
        text = fmt % (float(v) * scale)
        toks = numbers(text)
        if len(toks) != 1:
            raise GenError("%s printed as %r: one number expected" % (binding, text))
        self.uses.append({"binding": binding, "value": v, "scale": scale, "fmt": fmt, "text": toks[0], "tag": tag})
        return text

    def s(self, binding):
        """A word or name the code holds (a string constant), printed as it is."""
        v = resolve_any(binding)
        if not isinstance(v, str):
            raise GenError("%s is not a string" % binding)
        for tok in numbers(v):                     # numbers inside a quoted text: recorded against that text
            self.uses.append({"binding": binding, "value": float(tok), "scale": 1.0, "fmt": "text", "text": tok,
                              "tag": "text"})
        return v

    def unit(self, text, singular, plural):
        """``singular`` after a printed one, else ``plural``."""
        return singular if float(text) == 1.0 else plural

    def raw(self, text=""):
        self.lines.extend(text.split("\n"))

    def h(self, text):
        if self.lines and self.lines[-1] != "":
            self.lines.append("")
        self.lines.append(text)
        self.lines.append("")

    def p(self, text):
        self.lines.extend(textwrap.wrap(text, WIDTH, break_on_hyphens=False, break_long_words=False))
        self.lines.append("")

    def li(self, text):
        self.lines.extend(textwrap.wrap(text, WIDTH, initial_indent="* ", subsequent_indent="  ",
                                        break_on_hyphens=False, break_long_words=False))

    def end_list(self):
        self.lines.append("")

    def text(self):
        out = list(self.lines)
        while out and out[-1] == "":
            out.pop()
        return "\n".join(out) + "\n"


_NUM = re.compile(r"(?<![A-Za-z_0-9.])[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?(?![A-Za-z_0-9])")


def numbers(text):
    """Every number of a text outside code blocks and code spans: integers, decimals and exponents, with their sign."""
    t = re.sub(r"```.*?```", " ", text, flags=re.S)
    t = re.sub(r"`[^`]*`", " ", t)
    return _NUM.findall(t)


def code_numbers(text):
    """Every number inside the code blocks and the code spans of a text."""
    out = []
    for blk in re.findall(r"```.*?```", text, flags=re.S):
        out += _NUM.findall(blk)
    t = re.sub(r"```.*?```", " ", text, flags=re.S)
    for span in re.findall(r"`[^`]*`", t):
        out += _NUM.findall(span)
    return out


def dump_uses(uses):
    return json.dumps(uses, indent=1, sort_keys=True)
