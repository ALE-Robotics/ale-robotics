"""The numeric environment of the cell's processes.

The cell's numbers depend on it: the Pandas' Cartesian control solves a small linear system every tick through the
array library's LAPACK (OpenBLAS), and OpenBLAS picks its kernel for the CPU and its thread count from the environment
when it is loaded (and the array library its run-time dispatch). The same run gives other last bits with another kernel or thread count, and a run that depends on
its last bits (a long privileged assembly) can end otherwise. The cell's entry points therefore set `PINS` before the
array library is loaded: `python -m mscell.kitcheck`, and the facility's `start` (the facility's own process; the works
start it without the array library loaded). `state()` says what the process runs with; the facility keeps it in the
run's record.
"""
import os
import sys

__all__ = ["PINS", "pin", "state"]

# the works' list of numeric pins: OpenBLAS's Haswell kernel with a 256 KiB L2 size, the array library's run-time
# dispatch held below AVX-512, one thread per numeric pool (the image library's too), two arenas of the C allocator
NPY_AVX512 = ("AVX512F", "AVX512CD", "AVX512_KNL", "AVX512_KNM", "AVX512_SKX", "AVX512_CLX", "AVX512_CNL", "AVX512_ICL")
PINS = {"OPENBLAS_CORETYPE": "Haswell", "OPENBLAS_L2_SIZE": "256", "NPY_DISABLE_CPU_FEATURES": " ".join(NPY_AVX512),
        "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1",
        "VECLIB_MAXIMUM_THREADS": "1", "OPENCV_FOR_THREADS_NUM": "1", "MALLOC_ARENA_MAX": "2"}


def pin():
    """set PINS in this process's environment when the array library is not loaded yet (True); False when it is loaded
    already (the environment it was loaded with then decides: see `state`)"""
    if "numpy" in sys.modules:
        return False
    os.environ.update(PINS)
    return True


def state():
    """{"pinned": every pin in the environment now, "loaded": the array library loaded, "env": the pins' variables}"""
    env = {k: os.environ.get(k) for k in PINS}
    return {"pinned": all(env[k] == v for k, v in PINS.items()), "loaded": "numpy" in sys.modules, "env": env}
