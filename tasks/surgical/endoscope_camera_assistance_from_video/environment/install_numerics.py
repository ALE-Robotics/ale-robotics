"""Select NumPy's actual dispatch groups at image build time and verify them in a fresh interpreter."""
import os
from pathlib import Path
import sys
import sysconfig

import numpy
from numpy._core._multiarray_umath import __cpu_dispatch__, __cpu_features__


def defaults():
    assert numpy.__version__ == "2.3.1", numpy.__version__
    groups = sorted(name for name in __cpu_dispatch__ if name.startswith("AVX512"))
    expected = "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL AVX512_SPR"
    assert groups == sorted(expected.split()), groups
    return {
        "OPENBLAS_CORETYPE": "Haswell",
        "OPENBLAS_L2_SIZE": "256",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "NPY_DISABLE_CPU_FEATURES": " ".join(groups),
        "OPENCV_IPP": "avx2",
    }


def install():
    site = Path(sysconfig.get_path("purelib"))
    module = site / "endocam_numerics.py"
    hook = site / "endocam_numerics.pth"
    module.write_text(
        "import os\n"
        f"for key, value in {defaults()!r}.items():\n"
        "    os.environ.setdefault(key, value)\n"
        "try:\n"
        "    with open('/proc/cpuinfo') as f:\n"
        "        if 'avx512f' in f.read().split():\n"
        "            os.environ.setdefault('OPENCV_CPU_DISABLE', 'AVX512-SKX')\n"
        "except OSError:\n"
        "    pass\n"
    )
    hook.write_text("import endocam_numerics\n")
    module.chmod(0o644)
    hook.chmod(0o644)


def check():
    for key, value in defaults().items():
        assert os.environ.get(key) == value, key
    for name in defaults()["NPY_DISABLE_CPU_FEATURES"].split():
        assert not __cpu_features__[name], name
    print("[image] numeric defaults verified", numpy.__version__, defaults())


if __name__ == "__main__":
    if sys.argv[1:] == ["install"]:
        install()
    elif sys.argv[1:] == ["check"]:
        check()
    else:
        raise SystemExit("expected install or check")
