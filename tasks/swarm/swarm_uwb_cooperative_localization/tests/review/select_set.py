"""Pre-registered hidden-set selector for `swarm_uwb_cooperative_localization`.

Usage (inside the task image under the numerics pin):
    python3 -I -B tests/review/select_set.py --rehearse /tmp/rehearsal
    python3 -I -B tests/review/select_set.py --draw tests/hidden
"""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = HERE.parent
TASK = TESTS.parent

NUMERICS_PIN = {
    "OPENBLAS_CORETYPE": "Haswell",
    "OPENBLAS_L2_SIZE": "256",
    "OPENBLAS_NUM_THREADS": "1",
    "OMP_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NPY_DISABLE_CPU_FEATURES": "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL",
}
for _k, _v in NUMERICS_PIN.items():
    os.environ[_k] = _v

sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TASK / "solution" / "oracle"))

import numpy as np  # noqa: E402

import flightio  # noqa: E402
import localize as L  # noqa: E402
import verify as V  # noqa: E402
import world as W  # noqa: E402

SEL_FORMAT = "swarm_uwb_selection/1"
POOL_SIZE = 6
TARGET_CELLS = 3
DURATION_S = 150.0


def keep_clauses(stats):
    failed = []
    if stats["min_max_z_m"] <= 1.5 or stats["min_path_len_m"] < 35.0:
        failed.append("all_takeoff")
    if stats["rack_violations"] != 0:
        failed.append("rack_free")
    if stats["uwb_count"] < 12000 or not (0.15 <= stats["blocked_fraction"] <= 0.65):
        failed.append("uwb_coverage")
    if stats["min_valid_flow"] < 2000:
        failed.append("flow_coverage")
    if (stats["ref_answered"] != 12000 or stats["ref_seconds"] >= 180.0
            or stats["ref_rmse_m"] > 0.050):
        failed.append("reference_solvable")
    return failed


def evaluate_seed(draw_idx, seed):
    g = np.random.default_rng(int(seed))
    truth = W.generate_flight(g, DURATION_S)
    sensors = W.simulate_sensors(g, truth)
    _, P = flightio.truth_samples(truth)

    max_z = [float(np.max(P[i, :, 2])) for i in range(W.N_DRONES)]
    plen = [float(np.sum(np.linalg.norm(np.diff(P[i], axis=0), axis=1))) for i in range(W.N_DRONES)]
    rack_viol = sum(1 for i in range(W.N_DRONES) for p in P[i] if W.inside_rack(p))

    uwb = sensors["uwb"]
    blocked = 0
    for row in uwb:
        t_s, a, b = float(row[0]), int(row[1]), int(row[2])
        k = min(int(round(t_s / truth["dt"])), len(truth["t"]) - 1)
        if W.blocked(W.node_pos(truth, a, k), W.node_pos(truth, b, k)):
            blocked += 1
    blocked_frac = blocked / float(max(len(uwb), 1))
    valid_flows = [int(np.sum(np.all(np.isfinite(sensors["flow"][i][:, 1:3]), axis=1)))
                   for i in range(W.N_DRONES)]

    work = tempfile.mkdtemp(prefix="swarm-sel-")
    try:
        fdir = os.path.join(work, "flight")
        odir = os.path.join(work, "out")
        os.makedirs(odir, exist_ok=True)
        flightio.write_flight(fdir, sensors, DURATION_S)
        fsha = V.flight_digest(fdir, truth)
        cal = W.oracle_calibration(truth=truth, sensors=sensors)
        with open(os.path.join(fdir, "_oracle_calib.json"), "w", encoding="utf-8") as pf:
            json.dump(cal, pf)
        t0 = time.monotonic()
        prob = L.Problem(fdir, cal)
        X = prob.solve()
        step = int(round(L.RATE / 10.0))
        with open(os.path.join(odir, "trajectories.csv"), "w", encoding="utf-8") as fh:
            fh.write("t_s,drone,x_m,y_m,z_m\n")
            for k in range(0, prob.M, step):
                t = k / L.RATE
                for i in range(prob.D):
                    fh.write("{:.2f},{:d},{:.4f},{:.4f},{:.4f}\n".format(t, i, *X[i, k]))
        elapsed = time.monotonic() - t0
        est, _ = V.read_estimates(odir, 1500, W.N_DRONES)
        err = np.linalg.norm(est - P, axis=2)
        ok = np.isfinite(err)
        answered = int(ok.sum())
        err_c = np.where(ok, np.minimum(err, V.CAP_M), V.CAP_M)
        rmse = float(np.sqrt(np.mean(err_c ** 2)))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    stats = {
        "min_max_z_m": round(min(max_z), 4),
        "min_path_len_m": round(min(plen), 3),
        "mean_path_len_m": round(float(np.mean(plen)), 3),
        "rack_violations": int(rack_viol),
        "uwb_count": int(len(uwb)),
        "blocked_fraction": round(blocked_frac, 4),
        "min_valid_flow": int(min(valid_flows)),
        "ref_answered": answered,
        "ref_seconds": round(elapsed, 2),
        "ref_rmse_m": round(rmse, 6),
    }
    clauses = keep_clauses(stats)
    return {
        "id": "cand-{:02d}".format(draw_idx),
        "draw": draw_idx,
        "seed": int(seed),
        "flight_sha256": fsha,
        "stats": stats,
        "failed_clauses": clauses,
    }


def draw_os_seeds(n):
    seeds = []
    while len(seeds) < n:
        raw = int.from_bytes(secrets.token_bytes(8), "big") & ((1 << 62) - 1)
        if raw < (1 << 32) or raw in V.PAYLOAD_SEEDS:
            continue
        if V.REHEARSAL_SEED_RANGE[0] <= raw < V.REHEARSAL_SEED_RANGE[1]:
            continue
        if raw in seeds:
            continue
        seeds.append(raw)
    return seeds


def run_selection(seeds, out_dir, mode):
    prereg_sha = hashlib.sha256((HERE / "PREREG.md").read_bytes()).hexdigest()
    world_sha = hashlib.sha256((TESTS / "world.py").read_bytes()).hexdigest()
    candidates = []
    kept = []
    for idx, seed in enumerate(seeds):
        rec = evaluate_seed(idx, seed)
        if not rec["failed_clauses"] and len(kept) < TARGET_CELLS:
            rec["selection"] = "kept"
            rec["cell"] = len(kept)
            kept.append(rec)
        elif not rec["failed_clauses"]:
            rec["selection"] = "surplus_pass"
            rec["cell"] = None
        else:
            rec["selection"] = "dropped"
            rec["cell"] = None
        candidates.append(rec)
        print("[select_set] draw {} selection={} cell={} uwb={} blocked={:.3f} rmse={:.5f}".format(
            idx, rec["selection"], rec["cell"], rec["stats"]["uwb_count"],
            rec["stats"]["blocked_fraction"], rec["stats"]["ref_rmse_m"]), flush=True)

    if len(kept) < TARGET_CELLS:
        raise RuntimeError("pool yielded only {} admitted candidates (need {})".format(
            len(kept), TARGET_CELLS))

    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    flights_doc = {
        "format": V.SET_FORMAT,
        "world_sha256": world_sha,
        "prereg_sha256": prereg_sha,
        "flights": [
            {
                "id": "hidden-{:02d}".format(r["cell"]),
                "cand_id": r["id"],
                "cell": r["cell"],
                "seed": r["seed"],
                "flight_sha256": r["flight_sha256"],
            }
            for r in kept
        ],
    }
    flights_bytes = (json.dumps(flights_doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (out_path / "flights.json").write_bytes(flights_bytes)

    def _summary(rows):
        return {
            "count": len(rows),
            "mean_uwb_count": round(float(np.mean([r["stats"]["uwb_count"] for r in rows])), 1),
            "mean_blocked_fraction": round(float(np.mean([r["stats"]["blocked_fraction"] for r in rows])), 4),
            "mean_path_len_m": round(float(np.mean([r["stats"]["mean_path_len_m"] for r in rows])), 2),
            "mean_ref_rmse_m": round(float(np.mean([r["stats"]["ref_rmse_m"] for r in rows])), 6),
        }

    sel_doc = {
        "format": SEL_FORMAT,
        "mode": mode,
        "prereg_sha256": prereg_sha,
        "world_sha256": world_sha,
        "pool_size": len(seeds),
        "target_cells": TARGET_CELLS,
        "flights_sha256": hashlib.sha256(flights_bytes).hexdigest(),
        "hollowing": {
            "kept": _summary(kept),
            "all_pool": _summary(candidates),
        },
        "candidates": candidates,
    }
    (out_path / "selection.json").write_text(
        json.dumps(sel_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def main():
    ap = argparse.ArgumentParser()
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--rehearse", metavar="OUT_DIR", help="rehearse on deterministic seeds 1000..1005")
    grp.add_argument("--draw", metavar="OUT_DIR", help="draw 6 62-bit OS-entropy seeds and freeze hidden set")
    args = ap.parse_args()
    if args.rehearse:
        run_selection(list(range(1000, 1000 + POOL_SIZE)), args.rehearse, mode="rehearsal")
    else:
        run_selection(draw_os_seeds(POOL_SIZE), args.draw, mode="os_entropy")


if __name__ == "__main__":
    main()
