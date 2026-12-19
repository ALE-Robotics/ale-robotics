"""Direct timing, identity and contact fixtures for the server service cell.

Run with python tests/review/check_incidents.py from a source checkout in the image.
"""
from pathlib import Path
from types import SimpleNamespace
import sys

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import srv_sim as S
import episode as EP


def fixture():
    w = S.World.__new__(S.World)
    w.unit = {"overheat_s": 20.0, "lever_break": 0.15}
    w.lost, w.t, w.events = None, 0, []
    w.fans = ["f%d" % i for i in range(len(S.FAN_YS))] + ["fs"]
    w.fan_seated = {name: name != "f0" for name in w.fans}
    w.fan_where = {name: i for i, name in enumerate(w.fans)}
    w.fan_where.update(f0=None, fs=0)
    w.fan_empty_s = [0.0] * len(S.FAN_YS)
    w.fan_empty_ticks = [0] * len(S.FAN_YS)
    w.fb = dict(zip(w.fans, range(len(w.fans))))
    w.nslot = 2
    w.caddies = ["c0", "c1", "s0"]
    w.where = {"c0": None, "c1": 1, "s0": 0}
    w.seated = {"c0": False, "c1": True, "s0": True}
    w.latched = dict(w.seated)
    w.broken = dict.fromkeys(w.caddies, False)
    w.break_count = dict.fromkeys(w.caddies, 0)
    w.cb = dict(zip(w.caddies, range(5, 8)))
    w.episode = {"failed_slots": [0], "failed_fan": 0}
    w.m = SimpleNamespace()
    p = np.array([*S.BIN_C, S.TABLE_TOP + 0.05])
    w.d = SimpleNamespace(xipos=np.tile(p, (8, 1)), ncon=0, nefc=0)
    return w


def cooling():
    for limit in (20.0, 25.3, 30.0, 39.9, 40.0):
        w = fixture()
        w.unit["overheat_s"] = limit
        w.fan_seated["fs"] = False
        for _ in range(round(limit / S.DT_CTRL)):
            w._slow_checks()
        assert w.lost is None and w.fan_empty_s[0] == limit, (limit, w.fan_empty_s[0], w.lost)
        w._slow_checks()
        assert w.lost.startswith("overheat")
        w.fan_seated["fs"] = True
        w._slow_checks()
        assert w.fan_empty_s[0] == 0 and w.lost.startswith("overheat")
    w = fixture()
    for i in range(400):
        w.fan_seated["fs"] = i == 199
        w._slow_checks()
    assert w.lost is None and w.fan_empty_s[0] == 20.0
    print("Cooling boundary and timer reset passed")


def lever():
    w = fixture()
    w.d.efc_type = np.array([mujoco.mjtConstraint.mjCNSTR_LIMIT_JOINT])
    w.d.efc_id = np.array([0])
    w.d.efc_force = np.array([0.15])
    w.d.qpos = np.array([S.LEV_STOP])
    w.lever_of_joint = {0: "c0"}
    w.lev_q, w.lever_body = {"c0": 0}, {"c0": 9}
    w.stop_torque = dict.fromkeys(w.caddies, 0.0)
    w.break_count = dict.fromkeys(w.caddies, 0)
    w._touched = lambda body: body == 9
    w._resting = lambda body: False
    w.strike = 0
    w.d.nefc = 1
    for _ in range(30):
        w._checks()
    assert w.lost is None and w.break_count["c0"] == 0
    w.d.efc_force[0] = 0.16
    for _ in range(24):
        w._checks()
    assert w.lost is None and w.break_count["c0"] == 24
    w.d.nefc = 0
    w._checks()
    assert w.break_count["c0"] == 0, w.break_count
    w.d.nefc = 1
    for _ in range(24):
        w._checks()
    assert w.lost is None
    w._checks()
    assert w.lost and w.broken["c0"]
    print("Lever threshold and interrupted load passed")


def strikes():
    for reverse in (False, True):
        w = fixture()
        w.strike, w.d.ncon = 0, 1
        w.is_chassis = np.array([True, False])
        w.is_robot = ~w.is_chassis
        w.d.contact = SimpleNamespace(geom1=np.array([int(reverse)]), geom2=np.array([int(not reverse)]),
                                      efc_address=np.array([0]))
        for force in [60.0] * 12 + [60.01] * 9 + [20.0] + [60.01] * 9:
            w.d.efc_force = np.array([force])
            w._checks()
            assert w.lost is None
        w._checks()
        assert w.lost
    print("Strike threshold in both contact orders passed")


def credit():
    w = fixture()
    env = SimpleNamespace(w=w, unstable=lambda: False, t=EP.EPISODE_STEPS, step=lambda action: {},
                          done_flag=False)
    ep = EP.Episode(env, 1)
    assert ep.step({})[1] and ep.end == "time" and ep.score()["credit"] == 1
    for table, key, bad in [(w.latched, "s0", False), (w.latched, "c1", False), (w.seated, "s0", False),
                            (w.broken, "c1", True), (w.where, "s0", 1), (w.fan_seated, "fs", False)]:
        old, table[key] = table[key], bad
        assert ep.score()["credit"] == 0
        table[key] = old
    w.fan_where.update(f1=2, f2=1)
    assert ep.score()["credit"] == 0
    w.fan_where.update(f1=1, f2=2)
    for body in [w.fb["f0"], w.cb["c0"]]:
        for axis, side, limit in [(0, -1, S.BIN_C[0] - S.BIN_HALF[0]), (0, 1, S.BIN_C[0] + S.BIN_HALF[0]),
                                  (1, -1, S.BIN_C[1] - S.BIN_HALF[1]), (1, 1, S.BIN_C[1] + S.BIN_HALF[1]),
                                  (2, -1, S.TABLE_TOP), (2, 1, S.TABLE_TOP + S.BIN_H + .03)]:
            old = w.d.xipos[body, axis]
            for shift, expected in [(-1e-6, 1), (1e-6, 0)]:
                w.d.xipos[body, axis] = limit + shift * side
                assert ep.score()["credit"] == expected
            w.d.xipos[body, axis] = old
    for body in [w.fb["f0"], w.cb["c0"]]:
        v = fixture()
        v.d.xipos[body, 2] = S.DROP_Z
        v._slow_checks()
        assert v.lost is None
        v.d.xipos[body, 2] -= 1e-6
        v._slow_checks()
        assert v.lost
    env.done_flag = True
    w.lose("test incident")
    assert ep.step({})[1] and ep.end == "incident" and ep.score()["credit"] == 0
    print("Part identities, bin faces, drops and terminal priority passed")


if __name__ == "__main__":
    credit()
    strikes()
    cooling()
    lever()
