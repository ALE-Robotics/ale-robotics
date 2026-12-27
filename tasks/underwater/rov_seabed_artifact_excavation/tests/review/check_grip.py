"""Test the first and subsequent grip commands against the same ceramic limits.

Run with python tests/review/check_grip.py from the task directory in the image.
"""
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rov_sim as S


def fixture(angle, offset=0.0):
    # All dimensions are in metres. The two pads touch along the Y axis.
    w = S.World.__new__(S.World)
    f = dict(id="pot", kind="jar", r=0.06, hl=0.1, grip_limit=60.0, friction=0.5, fatigue=0.1,
             flaw_factor=0.3, flaw_angle=math.radians(angle), standoff=0.04)
    fd = SimpleNamespace(f=f, grip_eq=0, body=1, broken=None, held=True, standoff_t=0.0,
                         lift=50.0, ws=5.0, suction=200.0, pulls=0, in_pull=False, pull_peak=0.0)
    w.finds = [fd]
    w.find_geoms = {}
    w.tool = lambda s: (np.array([offset, 0., 0.]), np.eye(3))
    w.find_pose = lambda obj: (np.zeros(3), np.eye(3))
    w.arm = {"g": {"last": 0}}
    w.fing = [0, 1]
    w.slip_n = w.over_n = 0
    w._grasp_force = lambda: None
    w.grasp = None
    w.event = lambda message: None
    w.silt = SimpleNamespace(height_w=lambda p: -0.25)
    w.d = SimpleNamespace(eq_active=np.zeros(1), ctrl=np.zeros(2), xpos=np.zeros((2, 3)),
                          xmat=np.array([np.eye(3), np.eye(3)]),
                          xquat=np.array([[1., 0., 0., 0.], [1., 0., 0., 0.]]))
    w.m = SimpleNamespace(eq_data=np.zeros((1, 11)), geom_rgba=np.empty((0, 4)))
    w.jaw = 0.13
    return w, fd


def squeeze(w, force):
    w.grip_cmd = force / S.GRIP_FMAX
    w._jaws()


def check_loads():
    for force, squeeze_force, result in [(53, 60, "fracture"), (51, 40, "slip")]:
        w, fd = fixture(0)
        squeeze(w, squeeze_force)
        for _ in range(2):
            w.grasp_F = np.array([0., 0., force])
            w._find_loads()
            assert w.grasp is not None and fd.broken is None
        squeeze(w, -1)
        assert fd.pulls == 1 and not fd.in_pull and fd.lift < 50
        assert w.over_n == w.slip_n == 0
        w.jaw = 0.13
        squeeze(w, squeeze_force)
        for _ in range(2):
            w.grasp_F = np.array([0., 0., force])
            w._find_loads()
            assert w.grasp is not None and fd.broken is None
        w._find_loads()
        assert w.grasp is None
        assert (fd.broken is not None) == (result == "fracture")
        if result == "slip":
            assert fd.pulls == 2

    w, fd = fixture(0)
    squeeze(w, 50)
    for force in [50, 50, 50, 51, 51, 50, 51, 51, 0]:
        w.grasp_F = np.array([0., 0., force])
        w._find_loads()
        assert w.grasp is not None and fd.broken is None
    assert fd.pulls == 1 and not fd.in_pull
    print("Interrupted lift, slip and fatigue passed")


def check():
    checks = 0
    for angle, limit in [(0, 60), (59, 60), (61, 18), (90, 18), (119, 18), (121, 60), (270, 18)]:
        for force in (limit - 0.01, limit, limit + 0.01, 150):
            for initial in (True, False):
                w, fd = fixture(angle)
                if not initial:
                    squeeze(w, 4)
                    assert w.grasp is not None and w.grasp[3] == limit
                squeeze(w, force)
                excessive = force > limit
                assert (fd.broken is not None) == excessive, (angle, initial, force)
                assert (w.grasp is None) == excessive
                assert bool(w.d.eq_active[0]) != excessive
                if excessive:
                    squeeze(w, 4)
                    assert fd.broken is not None and w.grasp is None
                else:
                    squeeze(w, -1)
                    assert fd.broken is None and w.grasp is None
                checks += 1

    for force in (23.99, 24, 24.01):
        w, fd = fixture(0, 0.026)
        squeeze(w, force)
        assert (fd.broken is not None) == (force > 24) and w.grasp is None
        checks += 1

    w, fd = fixture(0, 0.07)
    w.pump = 0.05
    for _ in range(4):
        w._standoff()
    assert fd.broken is None and fd.standoff_t == 0
    w.pump = 0.051
    for _ in range(2):
        w._standoff()
        assert fd.broken is None
    w._standoff()
    assert fd.broken is not None
    print("Grip comparisons", checks, "and nozzle threshold passed")


if __name__ == "__main__":
    check_loads()
    check()
