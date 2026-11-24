"""Gate checks for the hidden cell: stability, baseline, targets, determinism,
cost."""

import argparse
import hashlib
import json
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from inhandcell import cell, catalog, config, model, quat, sampling, wire  # noqa: E402
from dev_run import GRASP, hold_still, GraspAndHold  # noqa: E402

SEEDS_PER_SHAPE = 20
SEED0 = 1000


def make(seed, cfg, shape=None):
    ep = sampling.episode_from_seed(seed, cfg, forced_shape=shape)
    return cell.Cell(ep, sampling.hand_nuisance(cfg["hand_seed"]), cfg,
                     model.leap_dir()), ep


def check_stability(cfg, shapes):
    failures = defaultdict(list)
    drift_rows = {}
    for shape in shapes:
        worst_mm, worst_rad = 0.0, 0.0
        for i in range(SEEDS_PER_SHAPE):
            c, ep = make(SEED0 + i, cfg, shape)
            obs = c.reset()
            p0 = np.array(c.data.qpos[c.object_qpos:c.object_qpos + 3])
            q0 = c.object_quat_palm()
            mm, rad = 0.0, 0.0
            on_palm = not c._dropped()
            for _ in range(50):
                if c.done:
                    break
                c.step({"q": np.zeros(16), "hold": False})
                mm = max(mm, 1000 * np.linalg.norm(
                    c.data.qpos[c.object_qpos:c.object_qpos + 3] - p0))
                rad = max(rad, quat.geodesic(c.object_quat_palm(), q0))
            worst_mm, worst_rad = max(worst_mm, mm), max(worst_rad, rad)
            ok = (not c._dropped()) and mm < 1.0 and rad < 0.01 and on_palm
            if not ok:
                failures[shape].append({
                    "seed": ep.seed, "mm": round(mm, 3), "rad": round(rad, 4),
                    "dropped": c._dropped()})
            c.close()
        drift_rows[shape] = (round(worst_mm, 3), round(worst_rad, 4))
    return drift_rows, failures


def check_baseline(cfg, shapes):
    scores = {}
    for shape in shapes:
        vals = []
        for i in range(SEEDS_PER_SHAPE):
            c, ep = make(SEED0 + i, cfg, shape)
            obs = c.reset()
            done = False
            while not done:
                obs, done, info = c.step(hold_still(obs))
            vals.append(c.episode_score())
            c.close()
        scores[shape] = (min(vals), max(vals))
    return scores


def check_targets(cfg):
    out = {}
    for shape in catalog.SHAPES:
        flips, first_err = 0, []
        entry = catalog.shape_entry(shape)
        for i in range(200):
            ep = sampling.episode_from_seed(SEED0 + i, cfg, forced_shape=shape)
            classes = ep.target_rest_classes
            if any(b != a for a, b in zip(classes, classes[1:])):
                flips += 1
            first_err.append(quat.sym_error(
                np.asarray(ep.targets[0]), np.asarray(ep.start_quat),
                entry["symmetry"]))
        out[shape] = {"rest_classes": len(entry["rest_classes"]),
                      "episodes_with_flip": flips,
                      "start_to_t1_rad": (round(min(first_err), 3),
                                          round(float(np.median(first_err)), 3),
                                          round(max(first_err), 3))}
    return out


def _det_stream(seed, shape):
    cfg = config.DEFAULT_CONFIG
    c, ep = make(seed, cfg, shape)
    obs = c.reset()
    h = hashlib.sha256()
    ctrl = GraspAndHold()
    done = False
    while not done:
        obs, done, _ = c.step(ctrl(obs))
        h.update(json.dumps(wire.obs_to_json(obs), sort_keys=True).encode())
    h.update(json.dumps(c.summary(), sort_keys=True).encode())
    c.close()
    return h.hexdigest()


def check_determinism(cfg):
    rows = {}
    for seed, shape in ((7, "cuboid"), (8, "mug"), (9, "capsule")):
        hashes = []
        for _ in range(2):
            got = subprocess.run(
                [sys.executable, __file__, "--det", str(seed), shape],
                capture_output=True, text=True)
            if got.returncode != 0:
                print(got.stderr, file=sys.stderr)
                sys.exit(2)
            hashes.append(got.stdout.strip())
        rows[f"{shape}:{seed}"] = hashes
    return rows


def _hold_at_deadline(obs):
    # Fill each 20 s target window, then hold: the full 84 s episode.
    left = obs["target_time_left_s"]
    return {"q": np.zeros(16), "hold": 1.0 < left <= 1.5 and not obs["hold_active"]}


def check_cost(cfg):
    c, ep = make(5, cfg, "cuboid")
    obs = c.reset()
    t0 = time.perf_counter()
    done = False
    while not done:
        obs, done, _ = c.step(_hold_at_deadline(obs))
    wall = time.perf_counter() - t0
    c.close()
    return {"wall_seconds": round(wall, 2), "ticks": c.tick,
            "seconds_simulated": round(c.tick / cfg["control_hz"], 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--det", nargs=2, metavar=("SEED", "SHAPE"))
    ap.add_argument("--part", choices=["a", "b", "c", "d", "e", "all"],
                    default="all")
    ap.add_argument("--shape", choices=catalog.SHAPES)
    args = ap.parse_args()
    if args.det:
        print(_det_stream(int(args.det[0]), args.det[1]))
        return
    cfg = config.DEFAULT_CONFIG
    if args.part in ("a", "all"):
        shapes = [args.shape] if args.shape else catalog.SHAPES
        drift, failures = check_stability(cfg, shapes)
        print(json.dumps({"a_drift_worst_per_shape_mm_rad": drift,
                          "a_failures": failures}, default=str))
    if args.part in ("b", "all"):
        shapes = [args.shape] if args.shape else catalog.SHAPES
        print(json.dumps({"b_hold_still_score_minmax": check_baseline(cfg, shapes)}))
    if args.part in ("c", "all"):
        print(json.dumps({"c_targets": check_targets(cfg)}))
    if args.part in ("d", "all"):
        print(json.dumps({"d_determinism": check_determinism(cfg)}))
    if args.part in ("e", "all"):
        print(json.dumps({"e_cost": check_cost(cfg)}))


if __name__ == "__main__":
    main()
