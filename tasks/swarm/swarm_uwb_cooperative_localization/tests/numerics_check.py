"""Numerics fingerprint of the Python scientific stack under the task's numerics pin.

    python3 -I -B tests/numerics_check.py                # prints JSON {part: sha256_16, ...}
    python3 -I -B tests/numerics_check.py --write <out>  # writes numerics.json

`verify.py` executes this script as the agent account under `CHILD_ENV` + `nonet` before grading
the first hidden flight, and ends as a task error if any part differs from `tests/numerics.json`.
"""

import hashlib
import json
import sys

sys.dont_write_bytecode = True


def math_parts():
    import numpy as np
    import scipy.linalg as sl
    import scipy.optimize as so
    from scipy.sparse import coo_matrix, diags

    out = {}

    def put(name, *xs):
        h = hashlib.sha256()
        for x in xs:
            a = np.ascontiguousarray(x)
            h.update(str(a.dtype).encode("ascii"))
            h.update(a.tobytes())
        out[name] = h.hexdigest()[:16]

    i = np.arange(1, 2049, dtype=np.int64)
    x = ((i * 2654435761) % 1000003).astype(np.float64) / 1000003.0
    y = ((i * 40503 + 977) % 999983).astype(np.float64) / 999983.0
    s = 6.0 * x - 3.0
    t = 6.0 * y - 3.0
    for dt in (np.float64, np.float32):
        a, b, u = s.astype(dt), t.astype(dt), x.astype(dt)
        tag = np.dtype(dt).name
        put("trig_" + tag, np.sin(a), np.cos(a), np.arctan2(a, b), np.hypot(a, b))
        put("exp_" + tag, np.exp(a), np.log(u + dt(1e-3)), np.log1p(u * u), np.sqrt(u))
        put("red_" + tag, a.sum(), a.mean(), np.dot(a, b), np.linalg.norm(a), np.median(a))

    M = np.outer(s[:160], t[:160]) + np.eye(160) * 12.0
    put("dense_linalg", M @ M, np.linalg.solve(M, s[:160]), np.linalg.lstsq(M[:, :40], t[:160], rcond=None)[0],
        np.linalg.svd(M[:48, :32], compute_uv=False))

    # Banded Cholesky + sparse normal product + Cauchy least_squares (the core localization primitives)
    n = 120
    ab = np.zeros((4, n), dtype=np.float64)
    ab[0] = 8.0 + x[:n]
    ab[1, :-1] = -1.5 * y[: n - 1]
    ab[2, :-2] = 0.25 * x[: n - 2]
    ab[3, :-3] = -0.05 * y[: n - 3]
    cb = sl.cholesky_banded(ab, lower=True)
    rhs = np.column_stack([s[:n], t[:n]])
    sol_b = sl.cho_solve_banded((cb, True), rhs)
    rows = np.concatenate([np.arange(n), np.arange(n - 1)])
    cols = np.concatenate([np.arange(n), np.arange(1, n)])
    vals = np.concatenate([2.0 + x[:n], -0.7 * y[: n - 1]])
    J = coo_matrix((vals, (rows, cols)), shape=(n, n)).tocsr()
    AtA = (J.T @ diags(1.0 + u[:n] if False else 1.0 + x[:n]) @ J).toarray()
    ls = so.least_squares(
        lambda q: np.hypot(s[:200] - q[0], t[:200] - q[1]) - q[2],
        np.array([0.2, -0.1, 2.0]),
        loss="cauchy",
        f_scale=1.5,
        method="trf",
        max_nfev=30,
    )
    put("scipy_loc", sol_b, AtA, ls.x)
    return out


def main():
    import numpy as np

    parts = math_parts()
    if len(sys.argv) == 3 and sys.argv[1] == "--write":
        with open(sys.argv[2], "w", encoding="utf-8") as fh:
            json.dump(
                {
                    "math": parts,
                    "numpy": np.__version__,
                    "what": "hashes of NumPy and SciPy results under the task numerics pin (tests/numerics_check.py)",
                },
                fh,
                indent=2,
                sort_keys=True,
            )
            fh.write("\n")
    print(json.dumps(parts, sort_keys=True))


if __name__ == "__main__":
    main()
