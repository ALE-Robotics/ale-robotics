"""Draw a survey plan with MuJoCo's classic renderer (the survey scene: the render bundle's static set, the head
camera's bracket, the references). Photographs are JPEG (quality 92); the fixed cameras' frames are PNG with the
station cameras' sensor noise (sigma 2 grey levels, a generator seeded by the file name).

    render_plan(plan, truth, render_dir, out, depth_dir=None)

``depth_dir``: also keep each shot's planar depth (float16 .npy, metres) there (the information audit reads it; it
is never part of the pack).
"""

from __future__ import annotations

import hashlib
import os

import numpy as np

from .survey import carton_xy
from .survey_scene import SurveyScene

__all__ = ["render_plan", "shot_camera"]


def _write_jpg(path, rgb, q=92):
    import cv2
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cv2.imwrite(path, np.ascontiguousarray(rgb[..., ::-1]), [int(cv2.IMWRITE_JPEG_QUALITY), int(q)])


def _write_png(path, rgb):
    import cv2
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cv2.imwrite(path, np.ascontiguousarray(rgb[..., ::-1]), [int(cv2.IMWRITE_PNG_COMPRESSION), 6])


def _noise(rgb, name, sigma=2.0):
    seed = int.from_bytes(hashlib.sha256(name.encode("utf-8")).digest()[:8], "big")
    n = np.random.default_rng(seed).normal(0.0, sigma, rgb.shape)
    return np.clip(np.rint(rgb.astype(np.float64) + n), 0, 255).astype(np.uint8)


def shot_camera(tr, cam: str):
    """(pos, R_cv, fovy_deg, (W, H)) of a fixed station camera as installed."""
    T = np.asarray(tr.cameras[cam]["installed"]["T_S_cam"], float)
    return T[:3, 3], T[:3, :3], float(tr.cameras[cam]["installed"]["fovy_deg"]), tuple(tr.cameras[cam]["size"])


def render_plan(plan, tr, render_dir, out, look=None, depth_dir=None):
    sc = SurveyScene(render_dir, tr, look=look)
    shots = []

    def keep_depth(rel, dep):
        if depth_dir is not None and dep is not None:
            p = os.path.join(depth_dir, rel.rsplit(".", 1)[0] + ".npy")
            os.makedirs(os.path.dirname(p), exist_ok=True)
            np.save(p, dep.astype(np.float16))

    try:
        for p in plan["photos"]:
            sc.place_board(p["board"])
            sc.place_carton(None)
            rgb, dep = sc.shot(p["pos"], p["R_cv"], p["fovy_deg"], p["size"][0], p["size"][1],
                               depth=depth_dir is not None)
            _write_jpg(os.path.join(out, p["file"]), rgb)
            keep_depth(p["file"], dep)
            shots.append(p["file"])
        for f in plan["fixed"]:
            sc.place_board(f["board"])
            sc.place_carton(None)
            pos, R, fovy, (W, H) = shot_camera(tr, f["camera"])
            rgb, dep = sc.shot(pos, R, fovy, W, H, depth=depth_dir is not None)
            _write_png(os.path.join(out, f["file"]), _noise(rgb, f["file"]))
            keep_depth(f["file"], dep)
            shots.append(f["file"])
        sc.place_board(None)
        h = tr.belt_top
        for name, c in plan["clips"].items():
            for t in c["times"]:
                x, y = carton_xy(tr, c, name, t)
                sc.place_carton((x, y, h, c["yaw"]))
                for cam in ("infeed", "head"):
                    rel = "clips/%s/%s_%05d.png" % (name, cam, int(round(t * 1000)))
                    pos, R, fovy, (W, H) = shot_camera(tr, cam)
                    rgb, dep = sc.shot(pos, R, fovy, W, H, depth=depth_dir is not None)
                    _write_png(os.path.join(out, rel), _noise(rgb, rel))
                    keep_depth(rel, dep)
                    shots.append(rel)
    finally:
        sc.close()
    return shots
