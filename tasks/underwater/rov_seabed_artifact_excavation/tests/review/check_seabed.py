"""Check the surface visible to the wrist camera on the four commissioning sites.

Run in the task image from a source checkout with python tests/review/check_seabed.py.
This diagnostic replaces only a vacant height-field patch in a disposable world.
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
import rov_env as E
import rov_sim as S


def check_floor(env):
    w = env.w
    silt = w.silt
    m, data = w.m, w.d
    centers = np.array([(x, y) for x in (-0.53, 0, 0.53) for y in (-0.53, 0, 0.53)])
    occupied = np.array([silt.to_frame(w.find_pose(fd)[0])[:2] for fd in w.finds])
    distance = np.linalg.norm(centers[:, None, :] - occupied[None, :, :], axis=-1)
    patch = centers[np.argmax(distance.min(axis=1))]
    square = np.maximum(np.abs(silt.X - patch[0]), np.abs(silt.Y - patch[1])) < 0.27
    camera = m.camera("wrist").id

    def depth(x, y):
        data.cam_xpos[camera] = silt.fp + silt.fR @ [x, y, 0.43]
        data.cam_xmat[camera] = np.eye(3).ravel()
        env.optics.render("wrist", np.random.default_rng(1), env.cache)
        renderer = env.cache["r"]
        renderer.enable_depth_rendering()
        try:
            renderer.update_scene(data, camera="wrist")
            return float(renderer.render()[S.IMG_H // 2, S.IMG_W // 2])
        finally:
            renderer.disable_depth_rendering()

    for height in (0.0, -0.09, -0.24):
        silt.S[square] = height
        m.hfield_data[:] = silt.hfield()
        silt.dirty = True
        measured = depth(*patch)
        assert abs(measured - (0.43 - height)) < 0.002, (height, measured)

    # Confirm that moving the background out of the grid did not leave a hole outside it.
    for x, y in [(1.8, 0), (0, 1.8), (-1.8, 0), (0, -1.8)]:
        measured = depth(x, y)
        assert abs(measured - (0.43 - S.SEABED_Z)) < 0.002, (x, y, measured)


def main():
    development = ROOT / "environment/commission_service/dev_sites.json"
    units = json.loads(development.read_text())["units"]
    for name, site in units.items():
        env = E.RovEnv(site, name, render=True)
        try:
            env.reset(1)
            check_floor(env)
        finally:
            env.close()
    print("Trench depths and all four margins passed on", len(units), "sites")


if __name__ == "__main__":
    main()
