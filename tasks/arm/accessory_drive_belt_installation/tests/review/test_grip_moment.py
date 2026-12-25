"""Check the belt release unit and timing with an independent MuJoCo wrench."""
from pathlib import Path
import sys
from types import SimpleNamespace

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from beltcell.rules import Rules


def weld(scale, angle):
    m = mujoco.MjModel.from_xml_string(f"""
        <mujoco>
          <option gravity="0 0 0"/>
          <worldbody>
            <body name="hand"><geom size=".01" contype="0" conaffinity="0"/></body>
            <body name="link"><freejoint/><geom size=".01" contype="0" conaffinity="0"/></body>
          </worldbody>
          <equality><weld body1="hand" body2="link" torquescale="{scale}"/></equality>
        </mujoco>""")
    d = mujoco.MjData(m)
    axis = np.array([2., -1., 3.]) / np.sqrt(14.)
    d.qpos[3] = np.cos(angle / 2)
    d.qpos[4:] = axis * np.sin(angle / 2)
    mujoco.mj_forward(m, d)
    assert d.nefc == 6
    rule = Rules.__new__(Rules)
    rule.sc = SimpleNamespace(model=m, data=d)
    rule.held = {"R": ("belt", 0)}
    rule.grip_eq = {"R": 0}
    rule.slip = {"R": 0}
    rule.peak = {"grip_N": {"R": 0.}}
    return rule


def check_wrench():
    for scale in (0.25, 1., 2.):
        for angle in (0., .2, 1.2, 2.5):
            rule = weld(scale, angle)
            m, d = rule.sc.model, rule.sc.data
            for multipliers in ([1., -2., 3., 0., 0., 0.], [0., 0., 0., 2., 0., 0.],
                                [1., 2., -1., -1., 2., -3.]):
                d.efc_force[:] = multipliers
                effort = np.zeros(m.nv)
                mujoco.mj_mulJacTVec(m, d, effort, d.efc_force)
                # The isolated free joint's origin coincides with the link anchor.
                expected = np.linalg.norm(effort[:3]), np.linalg.norm(effort[3:])
                np.testing.assert_allclose(rule.grip_load("R"), expected, atol=1e-12, rtol=1e-12)


def check_release(force_trip):
    rule = weld(1., 0.)
    released = []
    rule.release = lambda side, why: released.append((side, why))
    for force, multiplier, count in ((0., 1.02, 5), (30., 2., 6), (0., 2.02, 4),
                                      (0., 0., 1), (30.1, 0., 4), (0., 0., 1), (0., 2.02, 4)):
        rule.sc.data.efc_force[:] = [force, 0., 0., multiplier, 0., 0.]
        for _ in range(count):
            rule._grip_tick("R")
            assert not released
    if force_trip:
        rule.sc.data.efc_force[:] = [0., 0., 0., 0., 0., 0.]
        rule._grip_tick("R")
        rule.sc.data.efc_force[:] = [30.1, 0., 0., 0., 0., 0.]
        for _ in range(4):
            rule._grip_tick("R")
            assert not released
    rule._grip_tick("R")
    assert released == [("R", "slip")]


if __name__ == "__main__":
    check_wrench()
    check_release(False)
    check_release(True)
    print("36 independent weld loads and both five-tick release checks passed.")
