"""A repeatability check for the installed Python, run with the controller's launcher."""
import hashlib
import json
import os
import sys

import cv2
import numpy as np
from scipy.linalg import solve_triangular


def readings():
    from numpy._core._multiarray_umath import __cpu_dispatch__, __cpu_features__
    groups = sorted(name for name in __cpu_dispatch__ if name.startswith("AVX512"))
    if len(groups) != 9 or any(__cpu_features__[name] for name in groups):
        raise RuntimeError("unexpected NumPy dispatch")
    settings = {
        "OPENBLAS_CORETYPE": "Haswell",
        "OPENBLAS_L2_SIZE": "256",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "NPY_DISABLE_CPU_FEATURES": " ".join(groups),
        "OPENCV_IPP": "avx2",
    }
    if any(os.environ.get(key) != value for key, value in settings.items()):
        raise RuntimeError("wrong controller arithmetic settings")

    def digest(a):
        return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()

    grid = np.arange(257 * 271).reshape(257, 271)
    x = ((grid * 29 + 13) % 991 - 473) / 503.0
    y = ((grid * 53 + 17) % 877 - 412) / 509.0
    lhs = np.tril(x[:128, :128]) + np.eye(128) * 32
    rgb = np.stack((grid % 251, (grid * 5) % 239, (grid * 7) % 241), axis=-1).astype(np.uint8)
    return {
        "product": digest(x @ y.T),
        "ufunc": digest(np.arctan2(x, y) + np.exp(x) + np.log(y + 2.0)),
        "triangular": digest(solve_triangular(lhs, y[:128, :15], lower=True)),
        "vision": digest(cv2.GaussianBlur(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY), (7, 7), 1.75)),
    }


if __name__ == "__main__":
    if os.geteuid() == 0:
        sys.exit("Run the check in the participant account.")
    print(json.dumps(readings(), sort_keys=True))
