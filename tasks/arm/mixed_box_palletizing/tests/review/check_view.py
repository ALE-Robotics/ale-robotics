"""Check visual support in all retained worlds. Run from tests/ with episodes on stdin."""

import json, numpy as np, mujoco
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pallet_cell as pc


def sample(c, name, rgb, depth, pt, extent):
    T = np.array(c.cam_pose[name]["T_world_cam"])
    K = np.array(c.cam_pose[name]["K"])
    xyz = T[:3, :3].T @ (np.array(pt) - T[:3, 3])
    u, v, _ = K @ xyz / xyz[2]
    r = int(K[0, 0] * extent / xyz[2] / 2)
    j, i = int(round(u)), int(round(v))
    if i - r < 0 or j - r < 0 or i + r >= len(rgb) or j + r >= rgb.shape[1]:
        return (0, 0, 0)
    region = rgb[i - r : i + r + 1, j - r : j + r + 1].astype(float).mean(axis=-1)
    dep = depth[i - r : i + r + 1, j - r : j + r + 1]
    return (
        2 * r + 1,
        round(float(np.ptp(np.percentile(region, [5, 95]))), 1),
        round(float((abs(dep - 1000 * xyz[2]) < 25).mean()), 3),
    )


def summary(arr):
    if not arr:
        return []
    return [
        len(arr),
        sum(z[0] > 0 for z in arr),
        sum(z[1] >= 10 and z[2] > 0.5 for z in arr),
        *np.min(arr, axis=0).tolist(),
    ]


catalog = json.load(open("hidden/catalog.json"))
eps = json.load(sys.stdin)
assert len(eps) == 8
for j, e in enumerate(eps):
    c = pc.PalletCell(catalog)
    try:
        o = c.reset(e["order"], e["seed"])
        assert "truth" not in o
        valid = []
        fid = []
        labels = []
        q = c.data.qpos.copy()
        for name, ps in pc.SURVEY_MARKS.items():
            rgb = pc.decode(o["images"][name]["rgb"])
            depth = pc.decode_depth(o["images"][name]["depth"])
            valid.append(round(float((depth > 0).mean()), 6))
            for pt in ps:
                fid.append(sample(c, name, rgb, depth, pt, 0.042))
        for i, layout in enumerate(c.layouts):
            c.data.qpos[:] = q
            c._deliver()
            mujoco.mj_forward(c.model, c.data)
            pos, R = c.box_pose(i)
            c.cams_next = 1
            v = c._observation()["images"]["infeed"]
            rgb = pc.decode(v["rgb"])
            dep = pc.decode_depth(v["depth"])
            for k, x, y, _, side in layout:
                pt = pos + R @ np.array([x, y, c.half[i][2]])
                labels.append(sample(c, "infeed", rgb, dep, pt, side * 0.8))
        print(json.dumps(dict(index=j, fid=summary(fid), labels=summary(labels), valid=valid)), flush=True)
        assert len(valid) == 3 and min(valid) > 0.9
        assert len(fid) == 12 and summary(fid)[2] == 12
        assert labels and summary(labels)[2] == len(labels)
    finally:
        c.close()
