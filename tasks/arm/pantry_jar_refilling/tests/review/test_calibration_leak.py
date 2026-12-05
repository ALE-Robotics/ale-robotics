"""The calibration error is not in the numbers (a maintainer's check; the grader never runs it).

A unit's pose on file is the equipment sheets' nominal pose times an offset drawn from a key of its own
(tests/review/unit_cams.py), and the true camera is the pose on file with the unit's calibration error taken out.
This check builds every unit (the six scored ones and the three commissioning benches) as the grader and the
commissioning service do and asserts, per unit and camera:

  * what a controller can compute, inv(T_nominal) @ T_world_<cam> (the fixed cameras' nominal poses from the sheets'
    places and look-at points, the wrist cameras' from the robot model's eye-in-hand camera), is the offset (1e-9),
    which has no share in the error;
  * taken as an estimate of the error it is wrong by more than the error's own bound in most components (a camera
    class whose error bound is zero, the wrist cameras since 2026-11-25, has its pose on file equal to its true pose);
  * the camera the images are drawn from is the pose on file with the error taken out (1e-9);
  * the wrist sensors' zero offset is within its bounds, the same for the same episode and different between
    episodes.

    /opt/venv/bin/python3 -B tests/review/test_calibration_leak.py        (the task image's Python)
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.dirname(HERE)
TASK = os.path.dirname(TESTS)
sys.dont_write_bytecode = True
sys.path.insert(0, TESTS)
os.environ.setdefault("MUJOCO_GL", "osmesa")
os.environ.setdefault("PYOPENGL_PLATFORM", "osmesa")

import numpy as np  # noqa: E402

import jar_env as E  # noqa: E402
import jar_sim as S  # noqa: E402


def sheet(pos, tgt):
    """A fixed camera's nominal pose as the equipment sheets give it (OpenCV convention, image x horizontal)."""
    T = np.eye(4)
    T[:3, :3] = S.look_at(np.array(pos, float), np.array(tgt, float)) @ np.diag([1.0, -1.0, -1.0])
    T[:3, 3] = pos
    return T


SHEET = {cam: sheet(S.CAMERAS[cam][0], S.CAMERAS[cam][1]) for cam in ("overhead", "front", "tray")}


def six(T):
    R = T[:3, :3]
    th = float(np.arccos(np.clip((np.trace(R) - 1) / 2, -1, 1)))
    rv = np.zeros(3) if th < 1e-12 else th / (2 * np.sin(th)) * np.array(
        [R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]])
    return np.concatenate([np.degrees(rv), T[:3, 3] * 1e3])


def main():
    units = dict(json.load(open(os.path.join(TESTS, "units.json")))["units"])
    units.update(json.load(open(os.path.join(TASK, "environment", "commission_service", "bench.json")))["units"])
    worse, n = 0, 0
    for u, props in sorted(units.items()):
        env = E.JarEnv(props, u, render=False)
        obs = env.reset(1)
        nominal = E.JarEnv({"jars": props["jars"]}, u, render=False)
        nominal.reset(1)                                  # the same counter with the model's cameras
        for cam in S.CALIB_CAMS:
            T_sheet = SHEET[cam] if cam in SHEET else nominal.camera_pose(cam)
            T_file = np.asarray(obs["T_world_%s" % cam])
            est = np.linalg.inv(T_sheet) @ T_file
            off, err = S.calib_matrix(props["offset"][cam]), S.calib_matrix(props["calib"][cam])
            assert np.abs(est - off).max() < 1e-9, (u, cam, "the computable product is not the offset")
            R, pc = S.cam_pose(env.w.d, env.w.m.camera(S.MJ_CAMERA[cam]).id)
            T_true = np.eye(4)
            T_true[:3, :3], T_true[:3, 3] = R, pc
            assert np.abs(T_true @ err - T_file).max() < 1e-9, (u, cam, "the drawn camera is not file @ inv(error)")
            mm, deg = S.CALIB["wrist" if cam.startswith("wrist") else "fixed"]
            if mm == 0 and deg == 0:                      # a class without an error: the pose on file is exact
                assert np.abs(T_true - T_file).max() < 1e-9, (u, cam, "an exact pose on file is not the true pose")
                continue
            miss = np.abs(six(est) - np.asarray(props["calib"][cam], float)) / np.array([deg] * 3 + [mm] * 3)
            worse += int(np.sum(miss > 1.0))
            n += 6
        b1 = {s: env.wbias[s].copy() for s in ("l", "r")}
        env.reset(1)
        assert all(np.array_equal(b1[s], env.wbias[s]) for s in b1), (u, "the zero offset is not the episode's")
        env.reset(2)
        assert not any(np.array_equal(b1[s], env.wbias[s]) for s in b1), (u, "two episodes share a zero offset")
        for s in ("l", "r"):
            assert np.all(np.abs(b1[s][:3]) <= S.WRENCH_BIAS[0]) and np.all(np.abs(b1[s][3:]) <= S.WRENCH_BIAS[1])
    assert worse > n // 2, "the product estimates the error within its bound in %d of %d components" % (n - worse, n)
    print("ok: %d units; the computable product is the offset; as an estimate of the error it is off by more than "
          "the error's bound in %d of %d components; the drawn camera is the pose on file with the error taken out; "
          "the zero offsets are the episodes' and within their bounds" % (len(units), worse, n))


if __name__ == "__main__":
    main()
