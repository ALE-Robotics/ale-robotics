"""Per-run draws of the assembly cell's cameras, lights and sensor noise.

Every draw is a pure function of (run seed, configuration); the run seed is derived by the caller from the task's key
(`draws.seed_from_key`). Per run: each fixed camera's mount jittered around its nominal mount, intrinsics (focal
length, principal point, radial / tangential distortion) drawn around the camera class; each wrist camera jittered
around its nominal mount on the hand; light intensities; the F/T sensor bias.
"""

import copy
import math

import numpy as np

__all__ = ["DEFAULT_INFO_LAYOUT", "PHOTO_CONFIG", "draw_episode", "draw_cameras", "rot_about", "look_at_T", "CAMERA_NAMES", "MissingMount",
           "merge_config"]

CAMERA_NAMES = ("overview", "top", "oblique", "wrist", "inspect")

DEFAULT_INFO_LAYOUT = {
    # the camera classes; the nominal mounts come from the cell's configuration (fixed cameras: eye / target / up in
    # the cell frame; wrist: offset_m / z_m / tilt_deg on the hand)
    "cameras": {
        "overview": {"size": [848, 480], "hfov_deg": 70.0, "depth": True},
        "top": {"size": [848, 480], "hfov_deg": 70.0, "depth": True},
        "oblique": {"size": [848, 480], "hfov_deg": 70.0, "depth": True},
        # a camera standing on the bench: its height varies by its base only
        "inspect": {"size": [640, 480], "hfov_deg": 60.0, "depth": True, "mount_dz_m": 0.002},
        "wrist": {"size": [640, 480], "hfov_deg": 80.0, "depth": True},
    },
    # per-run spreads (the cell's configuration narrows them)
    "camera_draw": {"mount_pos_m": 0.040, "mount_ang_deg": 4.0, "f_rel": 0.04, "c_rel": 0.025, "k1": [-0.10, 0.04], "k2": [-0.03, 0.03],
                    "p": 0.0015, "wrist_pos_m": 0.003, "wrist_ang_deg": 1.5},
    "lights": {"key": {"pos": [0.9, -0.8, 2.4], "target": [0.1, 0.0, 0.0], "diffuse": 0.62},
               "fill": {"pos": [-0.6, 1.4, 1.8], "target": [0.1, 0.0, 0.0], "diffuse": 0.30},
               "dome": 0.22, "jitter_rel": 0.20},
    "wrench_noise": {"sigma_f_N": 0.3, "sigma_t_Nm": 0.02, "bias_f_N": 1.0, "bias_t_Nm": 0.05},
    "hand_plate": {"jitter_mm": 1.0, "jitter_deg": 0.5},
}


class MissingMount(ValueError):
    """A camera without a nominal mount in the cell's configuration."""


def _rng(seed, label):
    return np.random.default_rng([int(seed) & 0xFFFFFFFF, (int(seed) >> 32) & 0xFFFFFFFF, sum(ord(c) * (i + 1) for i, c in enumerate(label)) & 0xFFFFFFFF])


def rot_about(axis, ang):
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * (K @ K)


def look_at_T(eye, target, up=(0.0, 0.0, 1.0)):
    """world_T_cam in the OpenCV convention (+z forward, +y down)."""
    eye = np.asarray(eye, float)
    z = np.asarray(target, float) - eye
    z /= np.linalg.norm(z)
    up = np.asarray(up, float)
    if abs(float(z @ (up / np.linalg.norm(up)))) > 0.999:
        up = np.array([0.0, 1.0, 0.0]) if abs(z[1]) < 0.9 else np.array([1.0, 0.0, 0.0])
    x = np.cross(z, up)
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    T = np.eye(4)
    T[:3, 0], T[:3, 1], T[:3, 2], T[:3, 3] = x, y, z, eye
    return T


def _small_rot(r, ang_deg):
    ax = r.normal(0.0, 1.0, 3)
    ax /= max(1e-12, np.linalg.norm(ax))
    return rot_about(ax, math.radians(float(r.uniform(-ang_deg, ang_deg))))


def lens_invertible(w, h, fx, fy, cx, cy, k1, k2, p1, p2, max_margin_frac=0.25):
    """True when the optics' model is invertible over the image: the fixed-point undistortion of every border pixel converges
    and the undistorted canvas stays within `max_margin_frac` of the image size on each side (optics whose undistortion
    diverges would ask the renderer for an unbounded canvas)."""
    n = 64
    us = np.concatenate([np.linspace(-0.5, w - 0.5, n), np.full(n, w - 0.5), np.linspace(-0.5, w - 0.5, n), np.full(n, -0.5)])
    vs = np.concatenate([np.full(n, -0.5), np.linspace(-0.5, h - 0.5, n), np.full(n, h - 0.5), np.linspace(-0.5, h - 0.5, n)])
    xd, yd = (us - cx) / fx, (vs - cy) / fy
    x, y = xd.copy(), yd.copy()
    for _ in range(60):
        r2 = x * x + y * y
        radial = 1 + k1 * r2 + k2 * r2 * r2
        if np.any(radial <= 0.2):
            return False
        xn = (xd - (2 * p1 * x * y + p2 * (r2 + 2 * x * x))) / radial
        yn = (yd - (p1 * (r2 + 2 * y * y) + 2 * p2 * x * y)) / radial
        step = max(float(np.max(np.abs(xn - x))), float(np.max(np.abs(yn - y))))
        x, y = xn, yn
    if not (np.all(np.isfinite(x)) and np.all(np.isfinite(y))) or step > 1e-6:
        return False
    uu, vv = fx * x + cx, fy * y + cy
    return (-uu.min() < max_margin_frac * w and uu.max() - w < max_margin_frac * w and -vv.min() < max_margin_frac * h
            and vv.max() - h < max_margin_frac * h)


def _intrinsics(r, size, hfov_deg, d):
    w, h = int(size[0]), int(size[1])
    f0 = 0.5 * w / math.tan(math.radians(hfov_deg) / 2.0)
    fx = f0 * (1.0 + r.uniform(-d["f_rel"], d["f_rel"]))
    fy = f0 * (1.0 + r.uniform(-d["f_rel"], d["f_rel"]))
    cx = (w - 1) / 2.0 + r.uniform(-d["c_rel"], d["c_rel"]) * w
    cy = (h - 1) / 2.0 + r.uniform(-d["c_rel"], d["c_rel"]) * h
    k1 = r.uniform(*d["k1"])
    k2 = r.uniform(*d["k2"])
    p1 = r.uniform(-d["p"], d["p"])
    p2 = r.uniform(-d["p"], d["p"])
    for _ in range(200):                    # optics that are not invertible over the image are redrawn (same stream)
        if lens_invertible(w, h, fx, fy, cx, cy, k1, k2, p1, p2):
            break
        k1 = r.uniform(*d["k1"])
        k2 = r.uniform(*d["k2"])
    return {"width": w, "height": h, "fx": float(fx), "fy": float(fy), "cx": float(cx), "cy": float(cy), "k1": float(k1), "k2": float(k2),
            "p1": float(p1), "p2": float(p2)}


def draw_cameras(seed, cfg, strict=True):
    """{name: {"intrinsics": {...}, "world_T_cam": 4x4 (fixed cameras) | "hand_T_cam": 4x4 (wrist), "depth": bool}}. A camera
    without a nominal mount raises MissingMount (strict) or is None."""
    d = cfg["camera_draw"]
    out = {}
    for name in CAMERA_NAMES:
        c = cfg["cameras"][name]
        need = ("offset_m", "z_m", "tilt_deg") if name == "wrist" else ("eye", "target")
        if any(k not in c for k in need):
            if strict:
                raise MissingMount("camera %s has no nominal mount in the cell's configuration" % name)
            out[name] = None
            continue
        r = _rng(seed, "camera/" + name)
        intr = _intrinsics(r, c["size"], c["hfov_deg"], d)
        if name == "wrist":
            off, zc, tilt = float(c["offset_m"]), float(c["z_m"]), math.radians(float(c["tilt_deg"]))
            # optical axis in the hand frame: from the mount towards the flange axis, tilted by `tilt` from the approach (+z)
            zdir = np.array([-math.sin(tilt), 0.0, math.cos(tilt)])
            xdir = np.array([0.0, 1.0, 0.0])                 # image x along the closing direction
            ydir = np.cross(zdir, xdir)
            T = np.eye(4)
            T[:3, 0], T[:3, 1], T[:3, 2] = xdir, ydir, zdir
            T[:3, 3] = [off, 0.0, zc]
            J = np.eye(4)
            J[:3, :3] = _small_rot(r, d["wrist_ang_deg"])
            J[:3, 3] = r.uniform(-d["wrist_pos_m"], d["wrist_pos_m"], 3)
            out[name] = {"intrinsics": intr, "hand_T_cam": (J @ T).tolist(), "depth": bool(c.get("depth", True))}
        else:
            T = look_at_T(c["eye"], c["target"], c.get("up", (0.0, 0.0, 1.0)))
            J = np.eye(4)
            J[:3, :3] = _small_rot(r, d["mount_ang_deg"])
            T2 = T.copy()
            T2[:3, :3] = J[:3, :3] @ T[:3, :3]
            T2[:3, 3] = T[:3, 3] + r.uniform(-d["mount_pos_m"], d["mount_pos_m"], 3)
            if c.get("mount_dz_m") is not None:            # a camera standing on the bench: the z jitter is its own
                dz = float(c["mount_dz_m"])
                T2[2, 3] = T[2, 3] + (r.uniform(-dz, dz) if dz > 0 else 0.0)
            out[name] = {"intrinsics": intr, "world_T_cam": T2.tolist(), "depth": bool(c.get("depth", True))}
    return out


def merge_config(cfg=None, rig=None):
    """DEFAULT_INFO_LAYOUT updated by `cfg` (the cell's camera configuration) and then by `rig` ({"cameras": {name: mount},
    "camera_draw"?}): camera entries are merged per camera (a mount adds to the camera's class)."""
    c = copy.deepcopy(DEFAULT_INFO_LAYOUT)
    for src in (cfg or {}, rig or {}):
        for k, v in src.items():
            if k == "cameras" and isinstance(v, dict):
                for name, cam in v.items():
                    c["cameras"].setdefault(name, {}).update(copy.deepcopy(cam))
            elif isinstance(v, dict) and isinstance(c.get(k), dict):
                c[k].update(copy.deepcopy(v))
            else:
                c[k] = copy.deepcopy(v)
    return c


def draw_episode(seed, cfg=None, rig=None, strict=True):
    """The non-layout draws of one run: cameras, lights, the F/T bias, the hand plate's mount. The stream keeps six
    leading draws and a permutation this cell does not use, so that a seed gives the same cameras and lights as the
    single-kit cell it extends. strict=False lets cameras without a mount be None."""
    c = merge_config(cfg, rig)
    r = _rng(seed, "episode")
    r.uniform(size=3)
    r.permutation(3)
    r.uniform()
    lj = float(c["lights"]["jitter_rel"])
    lights = {k: float(c["lights"][k]["diffuse"] if isinstance(c["lights"][k], dict) else c["lights"][k]) * float(r.uniform(1 - lj, 1 + lj))
              for k in ("key", "fill", "dome")}
    wn = c["wrench_noise"]
    bias = list(r.uniform(-wn["bias_f_N"], wn["bias_f_N"], 3)) + list(r.uniform(-wn["bias_t_Nm"], wn["bias_t_Nm"], 3))
    hp = c["hand_plate"]
    J = np.eye(4)
    J[:3, :3] = _small_rot(r, hp["jitter_deg"])
    J[:3, 3] = r.uniform(-hp["jitter_mm"], hp["jitter_mm"], 3) * 1e-3
    return {"seed": int(seed), "config": c, "lights": lights, "wrench_bias": [float(v) for v in bias], "hand_plate_jitter": J.tolist(),
            "cameras": draw_cameras(seed, c, strict=strict)}

# the photo pipeline of the agent cameras: sensor noise, defocus, vignetting, colour jitter, the depth sensors' errors
PHOTO_CONFIG = {
    "noise": {"shot": 0.002, "read": 0.004}, "defocus_px": 0.4, "vignetting": 0.1, "jitter": {"brightness": 0.05, "tint": 0.03},
    "depth_fixed": {"sigma_a_m": 0.0005, "sigma_b_per_m": 0.004, "wiggle_amp_m": 0.001, "fixed_pattern_a_m": 0.0005, "fixed_pattern_b_per_m": 0.0015,
                    "pixel_offset_sigma_m": 0.0004},
    "depth_near": {"sigma_a_m": 0.0002, "sigma_b_per_m": 0.003, "wiggle_amp_m": 0.0002, "fixed_pattern_a_m": 0.0001, "fixed_pattern_b_per_m": 0.0015,
                   "pixel_offset_sigma_m": 0.0001},
    "depth_common": {"min_range_m": 0.1, "max_range_m": 4.0, "quantisation_m": 0.001, "edge_threshold_rel": 0.03, "edge_invalid_px": 1,
                     "edge_ragged_px": 1, "dropout_rate": 0.03, "dropout_blob_px": 0},
    "lod": "full", "shadowsize": 2048, "png_compress_level": 1,
}
