"""Check the vehicle's drawn structure: supported everywhere, clear over its travel, and without effect on the physics.

Run with python tests/review/check_mechanism.py from the task directory in the image (a few seconds).

1. The drawn parts carry no contact, no mass and do not move the compiler's scene extent (depth calibration).
2. Support: at every jaw opening from 0 to its limit, every clamp stroke and at random arm poses, all visible parts of
   the vehicle and its arms form one chain of touching parts. Nothing floats.
3. Travel: over the jaws' stroke no moving part of the grab enters a fixed one; over the whole wrist range the grab
   head and its camera clear the calibration plate and its foot; from 0.6 rad inboard to the outboard limit of the slew,
   with the shoulder from its upper limit to 1.4 rad (1.0 rad beyond a slew of 1.6), the upper arms clear the vehicle's
   body, lamps and pedestals. Outside that range the arms' joint limits let them reach the vehicle, as before.
4. The clamp: for rails anywhere in the mouth the shut pads meet the rail without entering it.
"""
import itertools
import json
import math
import sys
from pathlib import Path

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import rov_sim as S

TOUCH = 0.0006                 # parts closer than this count as touching (the plate's squares lie 0.5 mm off its base)
ENTER = 0.0005                 # parts deeper than this count as overlapping


def main():
    site = next(iter(json.loads((Path(__file__).resolve().parents[1] / "sites.json").read_text())["units"].values()))
    w = S.World(site, {"seed": 1})
    m, d = w.m, w.d
    name = [m.geom(g).name for g in range(m.ngeom)]
    gid = {n: g for g, n in enumerate(name)}
    veh = m.body("veh").id
    in_veh = [g for g in range(m.ngeom) if m.body_rootid[m.geom_bodyid[g]] == veh]
    shown = [g for g in in_veh if m.geom_group[g] < 3]
    ft = np.zeros(6)
    rng = np.random.default_rng(3)

    def dist(a, b, far=0.05):
        return mujoco.mj_geomDistance(m, d, a, b, far, ft)

    def pose(jaw=0.1, clamp=0.0, d_q=None, g_q=None):
        for k in "ab":
            d.qpos[m.jnt_qposadr[m.joint("g_fj_" + k).id]] = jaw / 2
        d.qpos[w.clampq] = clamp
        for s, q in (("d", d_q), ("g", g_q)):
            if q is not None:
                d.qpos[w.arm[s]["jq"]] = q
        mujoco.mj_kinematics(m, d)
        w._draw_clamp()

    # 1. no effect on the physics
    drawn = [g for g in range(m.ngeom) if m.geom_group[g] == S.G_DRAWN]
    assert not m.geom_contype[drawn].any() and not m.geom_conaffinity[drawn].any()
    full = S.build_model(site)
    keep = S._vehicle_shell, S._arm_shell, S._grab_head
    S._vehicle_shell = S._arm_shell = S._grab_head = lambda *a: None
    try:
        bare = S.build_model(site)
    finally:
        S._vehicle_shell, S._arm_shell, S._grab_head = keep
    assert full.ngeom > bare.ngeom + 50
    for a in ("body_mass", "body_inertia", "body_ipos", "body_iquat"):
        assert np.array_equal(getattr(full, a), getattr(bare, a)), a
    assert full.stat.extent == bare.stat.extent and np.array_equal(full.stat.center, bare.stat.center)
    print("drawn parts: %d, no contact, no mass, scene extent unchanged" % (full.ngeom - bare.ngeom))

    lo, hi = np.array(S.ARM_LIMITS).T

    # 2. one supported assembly
    def loose():
        left, seen, todo = set(shown), set(), [gid["v_frame"]]
        left.discard(todo[0])
        while todo:
            a = todo.pop()
            near = {b for b in left if dist(a, b) <= TOUCH}
            left -= near
            todo += near
        return sorted(name[g] for g in left)
    n = 0
    for k in range(65):
        pose(S.JAW_MAX * k / 64, 0.5 * (k % 9) / 8, rng.uniform(lo, hi), rng.uniform(lo, hi))
        bad = loose()
        assert not bad, (k, bad)
        n += 1
    print("support: %d poses over the full jaw and clamp strokes, every visible part connected to the frame" % n)

    # 3. travel
    def clear(As, Bs, poses, what):
        worst = (9.0, "", "")
        for p in poses:
            pose(**p)
            for a in As:
                for b in Bs:
                    x = dist(a, b)
                    if x < worst[0]:
                        worst = (x, name[a], name[b])
        print("%-46s smallest gap %+6.1f mm (%s, %s)" % (what, 1000 * worst[0], worst[1], worst[2]))
        return worst[0]

    def of(*bodies, but=()):
        ids = [m.body(b).id for b in bodies]
        return [g for g in shown if m.geom_bodyid[g] in ids and not any(name[g].startswith(x) for x in but)]
    res = []
    stroke = [dict(jaw=S.JAW_MAX * k / 64) for k in range(65)]
    head = of("g_l6")
    res.append(clear(of("g_finger_a"), of("g_finger_b"), stroke, "finger a / finger b, jaw stroke"))
    res.append(clear(of("g_finger_a", "g_finger_b"), head, stroke, "fingers / grab head, jaw stroke"))
    roll = [dict(jaw=j, g_q=[0, 0, 1, 0, q5, q6]) for j in (0.0, S.JAW_MAX) for q5 in np.linspace(lo[4], hi[4], 7)
            for q6 in np.linspace(lo[5], hi[5], 25)]
    res.append(clear(of("g_l6", "g_finger_a", "g_finger_b", ), [g for g in of("g_l5") if "toolplate" in name[g] or "foot" in name[g]],
                     roll, "grab head / calibration plate, wrist roll"))
    body = [g for g in of("veh") if not name[g].startswith(("basket", "v_jaw", "v_outrigger", "v_stringer"))]
    for s, sgn in (("d", 1), ("g", -1)):
        sweep = [{s + "_q": [sgn * a, b, 1.0, 0, 0, 0]} for a in np.linspace(-0.6, hi[0], 27)
                 for b in np.linspace(lo[1], 1.4 if a <= 1.6 else 1.0, 37)]
        res.append(clear(of(s + "_l2"), body, sweep, "upper arm %s / vehicle and pedestals, slew x shoulder" % s))
    assert min(res) > -ENTER, res

    # 4. the clamp on a rail anywhere in its mouth
    rail, axis = gid["rail0"], d.geom_xmat[gid["rail0"]].reshape(3, 3)[:, 2].copy()
    centre = d.geom_xpos[rail].copy()
    free = m.jnt_qposadr[m.joint("veh_free").id]
    jaws = {k: [g for g in shown if name[g].startswith("v_jaw_" + k)] for k in "ab"}
    rest = [g for g in of("veh") if not name[g].startswith(("saddle", "v_jaw"))]      # the rods run in the saddle
    gaps = []
    for dx, dz, yaw in itertools.product(np.linspace(-0.04, 0.04, 9), (-0.028, -0.014, 0.0), np.radians((-12, -5, 0, 5, 12))):
        if math.hypot(dx, dz) > 0.04:
            continue
        R = S.rotz(math.atan2(axis[1], axis[0]) - math.pi / 2 - yaw)          # the vehicle's y axis along the rail, less yaw
        d.qpos[free:free + 3] = centre - R @ (S.CLAMP_PT + np.array([dx, 0, dz]))
        d.qpos[free + 3:free + 7] = S.mat_quat(R)
        for c in np.linspace(0, 0.5, 11):
            pose(clamp=c)
            x = [min(dist(g, rail, 0.2) for g in jaws[k]) for k in "ab"]
            assert min(x) > -ENTER, (dx, dz, yaw, c, x)
            assert min(dist(p, q) for p in jaws["a"] for q in jaws["b"]) > -ENTER, (dx, dz, yaw, c)
            assert min(dist(p, q) for k in "ab" for p in jaws[k] for q in rest) > -ENTER, (dx, dz, yaw, c)
        gaps += x
    print("clamp: %d rail positions, shut pads %.1f to %.1f mm from the rail" % (len(gaps) // 2, 1000 * min(gaps), 1000 * max(gaps)))
    assert max(gaps) < 0.008
    print("OK")


if __name__ == "__main__":
    main()
