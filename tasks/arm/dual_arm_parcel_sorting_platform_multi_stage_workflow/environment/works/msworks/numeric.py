"""The numeric environment of the works' processes: the same numbers on every host, as far as the libraries allow.

The works set these variables for every one of their processes before a numeric library is imported (the worker
before it imports a plugin, `verify.evaluate` before it imports a plugin, every facility process and every parser
child through its environment), in both regimes:

  OPENBLAS_CORETYPE=Haswell          the BLAS library's kernel: one code path whatever the host's CPU
  OPENBLAS_L2_SIZE=256               the cache size that kernel's blocking assumes (the kernel's companion)
  NPY_DISABLE_CPU_FEATURES=...       the array library's run-time dispatch held below AVX-512 (the names valid for its
                                     pinned version; a name it does not dispatch is a warning at its import)
  OMP_NUM_THREADS=1                  one thread in every numeric pool: the OpenMP pool,
  OPENBLAS_NUM_THREADS=1             the BLAS library's own pool,
  MKL_NUM_THREADS=1                  an MKL build's pool,
  NUMEXPR_NUM_THREADS=1              numexpr's pool,
  VECLIB_MAXIMUM_THREADS=1           Accelerate's pool (other platforms)
  OPENCV_FOR_THREADS_NUM=1           OpenCV's parallel-for pool (read when the library is imported)
  MALLOC_ARENA_MAX=2                 the C allocator's arenas (a process's address space does not grow with the
                                     host's core count); read at a process's start, so the works also set it in their
                                     own running processes with mallopt

The simulator's model compiler has a thread pool of its own that no environment variable reaches: a plugin that
compiles a model sets the compiler's `usethread` off (`single_thread_compile(spec)` does it for an MjSpec).

The task's image sets none of these for the agent's own shell: they are the works' business.
"""

import os
import sys

__all__ = ["PINS", "NPY_AVX512", "apply", "child_env", "check_child_env", "report", "set_arena_max",
           "single_thread_compile", "NUMERIC_MODULES"]

# the array library's dispatched AVX-512 targets (numpy 2.2.6: its __cpu_dispatch__ list above AVX2)
NPY_AVX512 = ("AVX512F", "AVX512CD", "AVX512_KNL", "AVX512_KNM", "AVX512_SKX", "AVX512_CLX", "AVX512_CNL",
              "AVX512_ICL")

PINS = {
    "OPENBLAS_CORETYPE": "Haswell",
    "OPENBLAS_L2_SIZE": "256",
    "NPY_DISABLE_CPU_FEATURES": " ".join(NPY_AVX512),
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "VECLIB_MAXIMUM_THREADS": "1",
    "OPENCV_FOR_THREADS_NUM": "1",
    "MALLOC_ARENA_MAX": "2",
}

# modules whose import reads the pins (imported before the pins were set, they run with what was there)
NUMERIC_MODULES = ("numpy", "scipy", "mujoco", "cv2", "trimesh", "pinocchio", "cadquery", "torch")

_M_ARENA_MAX = -8                                     # glibc's mallopt parameter


def set_arena_max(n=2):
    """The C allocator's arena limit in this running process (glibc's mallopt); True when it was set."""
    try:
        import ctypes
        lib = ctypes.CDLL(None)
        return bool(lib.mallopt(_M_ARENA_MAX, int(n)))
    except (OSError, AttributeError):
        return False


def apply(environ=None):
    """The pins into `environ` (this process's environment by default) and the arena limit into this process.
    Returns the numeric modules that were imported before (they keep what they read at their import)."""
    env = os.environ if environ is None else environ
    for k, v in PINS.items():
        env[k] = v
    if environ is None:
        set_arena_max(int(PINS["MALLOC_ARENA_MAX"]))
    return sorted(m for m in NUMERIC_MODULES if m in sys.modules)


def check_child_env(child_env):
    """The configuration's child_env against the pins: [(name, configured, pinned)] for every pin it changes."""
    out = []
    for k, v in (child_env or {}).items():
        if k in PINS and str(v) != PINS[k]:
            out.append((k, str(v), PINS[k]))
    return out


def child_env(base, configured):
    """A child's or facility's environment: `base` (PATH, HOME ...), the configuration's child_env, then the pins."""
    env = dict(base)
    env.update({str(k): str(v) for k, v in (configured or {}).items()})
    env.update(PINS)
    return env


def report():
    """What the array library reports about itself at run time: its version, the CPU features its dispatch uses
    and the threads of its BLAS (a dict of plain values; imports numpy)."""
    import numpy
    try:
        from numpy._core import _multiarray_umath as mu
    except ImportError:                                # an older layout
        from numpy.core import _multiarray_umath as mu
    feats = getattr(mu, "__cpu_features__", {}) or {}
    out = {"numpy": numpy.__version__, "dispatch": list(getattr(mu, "__cpu_dispatch__", []) or []),
           "baseline": list(getattr(mu, "__cpu_baseline__", []) or []),
           "avx512_dispatch_on": sorted(k for k in NPY_AVX512 if feats.get(k)),
           "env": {k: os.environ.get(k) for k in PINS}}
    try:
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            numpy.show_runtime()
        out["show_runtime"] = buf.getvalue()[:8000]
    except Exception:  # noqa: BLE001 - the report is informative only
        out["show_runtime"] = None
    return out


def single_thread_compile(spec):
    """The simulator's model compiler without its own thread pool (an MjSpec); returns the spec."""
    comp = getattr(spec, "compiler", None)
    if comp is not None and hasattr(comp, "usethread"):
        comp.usethread = False
    return spec
