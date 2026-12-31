"""The kitchen simulator of the recovery task: a RoboCasa PandaOmron kitchen rebuilt from (task, seed, split),
an action-prefix replay that restores a failure state, the observation/action format of the wire, cameras on request,
the robot's sensor layer, and the success check. No learned model, no grading logic: the practice environment and the
grader use this same file.

Determinism: RoboCasa is run exactly as in the original rollouts (gym wrapper, seeded construction with the
order-preserving Counter.get_reset_regions shim), BLAS/numba/threads are pinned by the task's run scripts and cameras
are only rendered on request, off the physics path.

The sensor layer (class SensorLayer): `Kitchen(..., sensor_seed=N)` gives the wire the readings of one robot unit
(active-stereo depth, colour noise, cameras mounted a little off their drawings, the base's own pose estimate,
wrist force noise); with `sensor_seed=None` the wire carries the simulator's exact values. The layer changes nothing
that the restore, the physics or the success check read: its one edit of the model is each camera's mounting pose
(a rendering parameter), made right after the kitchen is built and before the prefix replay, so that every image is
taken from the installed camera. Its random streams are its own (keyed BLAKE2b, never numpy's global generator).
"""
import gc
import hashlib
import json
import math
import os
import random
import struct
import time

# Pinned numerics, set before numpy loads (they only take effect then; the image and the grader also set them): one thread,
# OpenBLAS kernel fixed, numpy's AVX-512 loops off, numba's target fixed. A different BLAS kernel changes the replayed
# rescues (measured), so every host must run the same kernels.
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("OPENBLAS_CORETYPE", "Haswell")
os.environ.setdefault("NUMBA_CPU_NAME", "haswell")
os.environ.setdefault("NUMBA_CPU_FEATURES", "+avx2,+fma,+sse4.2")
os.environ.setdefault("NPY_DISABLE_CPU_FEATURES", "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL AVX512_SPR AVX512FP16")

import numpy as np  # noqa: E402

CAMERA_KEYS = ("robot0_agentview_left", "robot0_agentview_right", "robot0_eye_in_hand")
# Jobs whose object must also stand upright to count: RoboCasa's own check_obj_upright (default threshold, 15 degrees)
# on top of the job's success check. A tipped mug under a dispenser is not a finished coffee setup.
UPRIGHT_JOBS = ("CoffeeSetupMug",)
CAM_BITS = {"robot0_agentview_left": 1, "robot0_agentview_right": 2, "robot0_eye_in_hand": 4}
DEPTH_BIT = 8
IMG_SIZE = 256

# ---------------------------------------------------------------------- the robot's sensors (one unit per sensor seed)
WRIST_CAMERA = "robot0_eye_in_hand"
# Camera mounts: the installed camera is the drawn one moved by a fixed offset in the camera's own frame, each
# translation component uniform in +-tol_m and each rotation-vector component uniform in +-tol_rad.
MOUNT_TOL = {"robot0_agentview_left": (0.010, math.radians(1.5)),
             "robot0_agentview_right": (0.010, math.radians(1.5)),
             WRIST_CAMERA: (0.003, math.radians(1.0))}
DEPTH_RANGE_M = {"robot0_agentview_left": (0.20, 4.0), "robot0_agentview_right": (0.20, 4.0), WRIST_CAMERA: (0.07, 0.60)}
DEPTH_NOISE_REL = 0.005        # one sigma, as a fraction of the distance, each pixel and frame on its own
DEPTH_DROPOUT_P = 0.01         # a pixel without a reading, each frame on its own
DEPTH_OUTLINE_DROPOUT_P = 0.5  # a pixel on an outline without a reading
RGB_NOISE_LEVELS = 2.0         # one sigma per channel, pixel and frame
BASE_OFFSET_XY_M = 0.05        # the base's pose estimate at takeover: each map axis uniform in +-0.05 m
BASE_OFFSET_YAW_RAD = math.radians(2.0)   # and the heading uniform in +-2 degrees
ODOMETRY_SCALE = 0.02          # each body-frame increment (forward, left, yaw) scaled by 1 + s, s uniform in +-0.02
WRIST_FT_SIGMA = (0.3, 0.3, 0.3, 0.03, 0.03, 0.03)   # N, N m
_STREAM_PERSON = b"longtail-sensors"     # BLAKE2b personalisation of every stream of the layer (16 bytes)
_KIND_UNIT, _KIND_DEPTH, _KIND_RGB, _KIND_FT = 0, 1, 2, 3
_CV_FROM_MJ = np.diag([1.0, -1.0, -1.0, 1.0])   # MuJoCo camera axes (x right, y up, z back) -> OpenCV (x right, y down, z forward)


def _quat_xyzw_to_axis_angle(q):
    q = np.asarray(q, float).reshape(-1)
    n = np.linalg.norm(q)
    if n < 1e-12:
        return np.zeros(3, np.float32)
    q = q / n
    if q[3] < 0:
        q = -q
    xyz = q[:3]
    s = np.linalg.norm(xyz)
    if s < 1e-12:
        return np.zeros(3, np.float32)
    return (xyz / s * (2.0 * np.arctan2(s, np.clip(q[3], -1.0, 1.0)))).astype(np.float32)


def _quat_xyzw_to_mat(q):
    x, y, z, w = (float(v) for v in np.asarray(q, float).reshape(-1) / np.linalg.norm(q))
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _rotvec_to_mat(r):
    r = np.asarray(r, float)
    th = float(np.linalg.norm(r))
    if th < 1e-15:
        return np.eye(3)
    k = r / th
    kx = np.array([[0.0, -k[2], k[1]], [k[2], 0.0, -k[0]], [-k[1], k[0], 0.0]])
    return np.eye(3) + math.sin(th) * kx + (1.0 - math.cos(th)) * (kx @ kx)


def _rot_z(angle):
    c, s = math.cos(angle), math.sin(angle)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _pose(rot, pos):
    out = np.eye(4)
    out[:3, :3] = rot
    out[:3, 3] = pos
    return out


def _planar_base(obs):
    """(x, y, yaw) of the base in the map from a RoboCasa observation dict."""
    rot = _quat_xyzw_to_mat(obs["robot0_base_quat"])
    pos = np.asarray(obs["robot0_base_pos"], float)
    return float(pos[0]), float(pos[1]), math.atan2(rot[1, 0], rot[0, 0])


class SensorLayer:
    """The sensors of one robot unit, fixed by a 64-bit seed. What the wire carries when it is set:

    - depth: an active-stereo reading. No reading outside the camera's range (DEPTH_RANGE_M); none, with probability
      DEPTH_OUTLINE_DROPOUT_P, on an outline: with w = 1 / depth and f the camera's focal length in pixels, a pixel
      where |w[c-1] - 2 w[c] + w[c+1]| > w[c] / f along its row or along its column (a depth step larger than the
      pixel's own footprint; a plane is never an outline; image borders are not); then noise of DEPTH_NOISE_REL of
      the distance; then each pixel without a reading with probability DEPTH_DROPOUT_P. uint16 millimetres, 0 = no
      reading.
    - colour: Gaussian noise of RGB_NOISE_LEVELS per channel.
    - camera mounts: each camera is installed at its drawn pose moved by a fixed offset (MOUNT_TOL) in its own frame;
      images are rendered from the installed pose, `camera_pose_world` reports the drawn one.
    - base: at takeover (start) the estimate is the true planar pose plus a fixed offset (BASE_OFFSET_*); from then
      on it follows odometry: each step's true body-frame increment (forward, left, yaw), each component scaled by
      1 + s with a fixed s (ODOMETRY_SCALE), composed on the estimate. Height, roll and pitch stay true.
      `base_pos_world` / `base_rotvec_world` report the estimate; the `*_base` fields stay relative to the true base,
      and each camera pose is reported on the estimated base.
    - wrist force and torque: Gaussian noise of WRIST_FT_SIGMA.
    Arm and finger joints, the gripper pose in the base frame, intrinsics and the map are exact.

    Streams: every draw is a keyed BLAKE2b block (key: the seed) or, for whole images, a Philox generator keyed by
    one; the stream of a frame is fixed by (kind, step since takeover, camera), so a frame does not depend on what
    was asked for before."""

    def __init__(self, seed, focal_px):
        """seed: the unit (0 to 2**64 - 1); focal_px: {camera: focal length in pixels} (camera_intrinsics [0][0])."""
        seed = int(seed)
        if not 0 <= seed < 2 ** 64:
            raise ValueError("a sensor seed is a 64-bit unsigned integer")
        self._key = struct.pack("<Q", seed)
        draws = iter(self._unit_uniforms(3 * 6 + 6))
        self.mount = {}
        for name in CAMERA_KEYS:
            tol_m, tol_rad = MOUNT_TOL[name]
            shift = np.array([tol_m * (2.0 * next(draws) - 1.0) for _ in range(3)])
            turn = np.array([tol_rad * (2.0 * next(draws) - 1.0) for _ in range(3)])
            self.mount[name] = (shift, turn)
        self.base_offset = (BASE_OFFSET_XY_M * (2.0 * next(draws) - 1.0), BASE_OFFSET_XY_M * (2.0 * next(draws) - 1.0),
                            BASE_OFFSET_YAW_RAD * (2.0 * next(draws) - 1.0))
        self.odometry_scale = tuple(ODOMETRY_SCALE * (2.0 * next(draws) - 1.0) for _ in range(3))
        # the mount offset as a transform in the camera's MuJoCo frame, and its inverse
        self._mount_inv = {name: np.linalg.inv(_pose(_rotvec_to_mat(turn), shift))
                           for name, (shift, turn) in self.mount.items()}
        self.focal_px = {name: float(focal_px[name]) for name in CAMERA_KEYS}
        self.started = False
        self.estimate = None           # (x, y, yaw) of the base in the map, as the robot believes it
        self._true = None              # the true planar pose at the last update

    # -- streams
    def _unit_uniforms(self, count):
        out = []
        for i in range(count):
            block = hashlib.blake2b(struct.pack("<IqII", _KIND_UNIT, 0, 0, i), key=self._key, person=_STREAM_PERSON,
                                    digest_size=8).digest()
            out.append((struct.unpack("<Q", block)[0] >> 11) * (1.0 / (1 << 53)))
        return out

    def _stream(self, kind, step, camera):
        block = hashlib.blake2b(struct.pack("<IqI", kind, int(step), camera), key=self._key, person=_STREAM_PERSON,
                                digest_size=16).digest()
        return np.random.Generator(np.random.Philox(key=int.from_bytes(block, "little")))

    # -- the camera mounts (a rendering parameter of the model)
    def install(self, raw):
        import mujoco
        m = raw.sim.model._model
        for name in CAMERA_KEYS:
            cid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_CAMERA, name)
            if cid < 0 or int(m.cam_mode[cid]) != int(mujoco.mjtCamLight.mjCAMLIGHT_FIXED):
                raise RuntimeError("camera {} is not a fixed camera of the model".format(name))
            shift, turn = self.mount[name]
            quat = np.array(m.cam_quat[cid], float)
            rot = np.zeros(9)
            mujoco.mju_quat2Mat(rot, quat)
            m.cam_pos[cid] = np.asarray(m.cam_pos[cid], float) + rot.reshape(3, 3) @ shift
            angle = float(np.linalg.norm(turn))
            dq = np.array([1.0, 0.0, 0.0, 0.0])
            if angle > 0.0:
                mujoco.mju_axisAngle2Quat(dq, turn / angle, angle)
            out = np.zeros(4)
            mujoco.mju_mulQuat(out, quat, dq)
            m.cam_quat[cid] = out / np.linalg.norm(out)

    # -- the base's own estimate
    def start(self, obs):
        x, y, yaw = _planar_base(obs)
        dx, dy, dyaw = self.base_offset
        self._true = (x, y, yaw)
        self.estimate = (x + dx, y + dy, yaw + dyaw)
        self.started = True

    def advance(self, obs):
        x, y, yaw = _planar_base(obs)
        px, py, pyaw = self._true
        c, s = math.cos(pyaw), math.sin(pyaw)
        forward = (c * (x - px) + s * (y - py)) * (1.0 + self.odometry_scale[0])
        left = (-s * (x - px) + c * (y - py)) * (1.0 + self.odometry_scale[1])
        turn = math.atan2(math.sin(yaw - pyaw), math.cos(yaw - pyaw)) * (1.0 + self.odometry_scale[2])
        ex, ey, eyaw = self.estimate
        ce, se = math.cos(eyaw), math.sin(eyaw)
        self.estimate = (ex + ce * forward - se * left, ey + se * forward + ce * left, eyaw + turn)
        self._true = (x, y, yaw)

    def correction(self, obs):
        """The world transform that takes the true base pose to the estimated one."""
        _x, _y, yaw = _planar_base(obs)
        ex, ey, eyaw = self.estimate
        turn = _rot_z(eyaw - yaw)
        pos = np.asarray(obs["robot0_base_pos"], float)
        return _pose(turn, np.array([ex, ey, pos[2]]) - turn @ pos)

    def base_report(self, obs):
        _x, _y, yaw = _planar_base(obs)
        ex, ey, eyaw = self.estimate
        rot = _rot_z(eyaw - yaw) @ _quat_xyzw_to_mat(obs["robot0_base_quat"])
        pos = np.asarray(obs["robot0_base_pos"], float)
        quat = _mat_to_quat_xyzw(rot)
        return [float(ex), float(ey), float(pos[2])], [float(v) for v in _quat_xyzw_to_axis_angle(quat)]

    def camera_pose_report(self, raw, obs, name, correction=None):
        installed = np.asarray(camera_pose_world(raw, name), float)
        drawn = installed @ _CV_FROM_MJ @ self._mount_inv[name] @ _CV_FROM_MJ
        corr = self.correction(obs) if correction is None else correction
        return (corr @ drawn).tolist()

    # -- readings
    def depth(self, depth_m, name, step):
        d = np.asarray(depth_m, np.float64)
        near, far = DEPTH_RANGE_M[name]
        ok = np.isfinite(d) & (d >= near) & (d <= far)
        outline = depth_outline(d, self.focal_px[name])
        rng = self._stream(_KIND_DEPTH, step, CAMERA_KEYS.index(name))
        noise = rng.standard_normal(d.shape)
        u_outline = rng.random(d.shape)
        u_dropout = rng.random(d.shape)
        ok &= ~(outline & (u_outline < DEPTH_OUTLINE_DROPOUT_P))
        ok &= u_dropout >= DEPTH_DROPOUT_P
        mm = np.clip(np.rint(np.where(ok, d, 0.0) * (1.0 + DEPTH_NOISE_REL * noise) * 1000.0), 1, 65535)
        return np.where(ok, mm, 0).astype(np.uint16)

    def colour(self, rgb, name, step):
        rng = self._stream(_KIND_RGB, step, CAMERA_KEYS.index(name))
        noisy = np.asarray(rgb, np.float64) + RGB_NOISE_LEVELS * rng.standard_normal(np.shape(rgb))
        return np.clip(np.rint(noisy), 0, 255).astype(np.uint8)

    def wrench(self, values, step):
        noise = self._stream(_KIND_FT, step, 0).standard_normal(6)
        return [float(v) + sigma * float(n) for v, sigma, n in zip(values, WRIST_FT_SIGMA, noise)]


def depth_outline(depth_m, focal_px):
    """The outline pixels of a true depth image: with w = 1 / depth, |w[c-1] - 2 w[c] + w[c+1]| > w[c] / focal_px along
    the pixel's row or along its column (a depth step larger than the pixel's footprint; inverse depth is linear in the
    image on a plane, so a plane never has one). Image borders are not outlines."""
    d = np.asarray(depth_m, np.float64)
    w = 1.0 / np.maximum(np.nan_to_num(d, nan=1e9, posinf=1e9), 1e-6)
    lim = w / float(focal_px)
    outline = np.zeros(d.shape, bool)
    outline[:, 1:-1] = np.abs(w[:, :-2] - 2.0 * w[:, 1:-1] + w[:, 2:]) > lim[:, 1:-1]
    outline[1:-1, :] |= np.abs(w[:-2, :] - 2.0 * w[1:-1, :] + w[2:, :]) > lim[1:-1, :]
    return outline


def _mat_to_quat_xyzw(rot):
    """Rotation matrix to a unit quaternion (x, y, z, w) (Shepperd's method: stable for every rotation)."""
    m = np.asarray(rot, float)
    tr = m[0, 0] + m[1, 1] + m[2, 2]
    if tr >= max(m[0, 0], m[1, 1], m[2, 2]):
        w = math.sqrt(1.0 + tr) / 2.0
        return np.array([(m[2, 1] - m[1, 2]) / (4 * w), (m[0, 2] - m[2, 0]) / (4 * w), (m[1, 0] - m[0, 1]) / (4 * w), w])
    i = int(np.argmax([m[0, 0], m[1, 1], m[2, 2]]))
    j, k = (i + 1) % 3, (i + 2) % 3
    r = math.sqrt(1.0 + m[i, i] - m[j, j] - m[k, k])
    q = np.zeros(4)
    q[i] = r / 2.0
    q[j] = (m[j, i] + m[i, j]) / (2.0 * r)
    q[k] = (m[k, i] + m[i, k]) / (2.0 * r)
    q[3] = (m[k, j] - m[j, k]) / (2.0 * r)
    return q


def build_env(task, seed, split):
    """Seeded construction exactly as the recording collector's make_env, EGL-only tweaks left out."""
    import gymnasium as gym
    import robocasa  # noqa: F401  (registers the environments)
    import robocasa.models.fixtures.counter as counter
    if "set" not in vars(counter):
        counter.set = lambda iterable=(): dict.fromkeys(iterable)
    gc.collect()
    gc.disable()
    random.seed(seed)
    np.random.seed(seed)
    try:
        import torch  # not in the image; keep parity if ever present
        torch.manual_seed(seed)
    except Exception:
        pass
    env = gym.make("robocasa/" + task, split=split, seed=seed)
    obs, _info = env.reset(seed=seed)
    return env, obs


class Kitchen:
    """One restored kitchen run. `step` applies an action in the XR-1 12-D layout through the same conversion as the
    gym wrapper's step, with no image rendering in between; `wire_observation` builds the wire dict with images on
    request. With `sensor_seed` the wire carries that robot unit's sensor readings (SensorLayer; call `start_sensors`
    once the failure state is restored: it fixes the base's estimate at takeover); without it, the simulator's exact
    values. `render` always returns the simulator's images."""

    def __init__(self, task, seed, split="target", prefix=None, sensor_seed=None):
        self.task, self.seed, self.split = task, int(seed), split
        t0 = time.monotonic()
        self.env, gym_obs = build_env(task, self.seed, split)
        self.raw = self.env.unwrapped.env
        self.build_s = time.monotonic() - t0
        self.instruction = gym_obs["annotation.human.task_description"]
        for name in CAMERA_KEYS:                     # cameras off the physics path: rendered only on request
            key = name + "_image"
            if key in self.raw._observables:
                self.raw._observables[key].set_enabled(False)
                self.raw._observables[key].set_active(False)
        self.t_since_start = 0
        self.prefix_len = 0
        self.frames_rendered = 0
        self.sim_s = 0.0
        self.render_s = 0.0
        ctx = self.raw.sim._render_context_offscreen
        try:
            ctx.gl_ctx.make_current()
            self.raw.sim.model.vis.quality.offsamples = 0
            ctx.con.free()
            ctx._set_mujoco_context_and_buffers()
        except Exception:
            pass
        self.arm_qadr = [self.raw.sim.model.get_joint_qpos_addr(j) for j in self.raw.robots[0].robot_joints]
        self.sensors = None
        if sensor_seed is not None:                  # the installed cameras render every image, the first included
            self.sensors = SensorLayer(sensor_seed, {c: camera_intrinsics(self.raw, c)[0][0] for c in CAMERA_KEYS})
            self.sensors.install(self.raw)
        self.obs = None
        if prefix is not None:
            self.replay(prefix)
        self.obs = self.raw._get_observations(force_update=True)

    # ------------------------------------------------------------------ stepping
    def _env_action(self, action):
        """The 12-D XR-1 action as the gym wrapper turns it into the controller action vector."""
        a = np.asarray(action, np.float32).copy()
        action_dict = {"action.end_effector_position": a[0:3], "action.end_effector_rotation": a[3:6],
                       "action.gripper_close": a[6:7], "action.base_motion": a[7:11], "action.control_mode": a[11:12]}
        action_dict = self.env.unwrapped.key_converter.unmap_action(action_dict)
        out = []
        for robot in self.raw.robots:
            cc = robot.composite_controller
            pf = robot.robot_model.naming_prefix
            act = np.zeros(cc.action_limits[0].shape)
            for part_name in cc.part_controllers:
                start, end = cc._action_split_indexes[part_name]
                act[start:end] = action_dict.pop(f"{pf}{part_name}")
            from robosuite.controllers.composite.composite_controller import HybridMobileBase
            if isinstance(cc, HybridMobileBase):
                act[-1] = action_dict.pop(f"{pf}base_mode")
            out.append(act)
        return np.concatenate(out)

    def step(self, action):
        t0 = time.monotonic()
        raw_obs, _reward, _done, _info = self.raw.step(self._env_action(action))
        self.obs = raw_obs
        if self.sensors is not None and self.sensors.started:
            self.sensors.advance(raw_obs)            # odometry
        self.sim_s += time.monotonic() - t0
        self.t_since_start += 1
        return raw_obs

    def integration_state(self):
        """The MuJoCo integration state (mjSTATE_INTEGRATION) of the current simulation."""
        import mujoco
        m, d = self.raw.sim.model._model, self.raw.sim.data._data
        spec = mujoco.mjtState.mjSTATE_INTEGRATION
        out = np.zeros(mujoco.mj_stateSize(m, spec), np.float64)
        mujoco.mj_getState(m, d, out, spec)
        return out

    def set_integration_state(self, state):
        """Overwrite the physical state with a recorded one, so a restored state does not depend on the host's
        round-off over the prefix replay (the prefix still leaves the controllers and fixtures in their recorded mode)."""
        import mujoco
        m, d = self.raw.sim.model._model, self.raw.sim.data._data
        mujoco.mj_setState(m, d, np.asarray(state, np.float64), mujoco.mjtState.mjSTATE_INTEGRATION)
        self.obs = self.raw._get_observations(force_update=True)   # no mj_forward: an extra one changes the next steps

    def start_sensors(self):
        """Takeover: the base's pose estimate starts here (a no-op without a sensor seed)."""
        if self.sensors is not None:
            self.sensors.start(self.obs)

    def replay(self, prefix):
        """Restore the failure state: replay the recorded action prefix (float32, Nx12), bit-exact against the recording."""
        for a in np.asarray(prefix, np.float32):
            self.step(a)
        self.prefix_len = len(prefix)
        self.t_since_start = 0

    # ------------------------------------------------------------------ cameras
    def render(self, cam_mask):
        """{camera: rgb uint8 HxWx3}, plus {camera: depth float32 metres} when DEPTH_BIT is set in cam_mask."""
        t0 = time.monotonic()
        out, sim = {}, self.raw.sim
        for name in CAMERA_KEYS:
            if not (cam_mask & CAM_BITS[name]):
                continue
            if cam_mask & DEPTH_BIT:
                rgb, depth = sim.render(camera_name=name, width=IMG_SIZE, height=IMG_SIZE, depth=True)
                out[name] = rgb[::-1].copy()
                near, far = self.depth_range()
                d = depth[::-1].copy()
                out[name + "_depth_m"] = (near / (1.0 - d * (1.0 - near / far))).astype(np.float32)
            else:
                out[name] = sim.render(camera_name=name, width=IMG_SIZE, height=IMG_SIZE, depth=False)[::-1].copy()
            self.frames_rendered += 1
        self.render_s += time.monotonic() - t0
        return out

    def depth_range(self):
        m = self.raw.sim.model
        extent = m.stat.extent
        return float(m.vis.map.znear * extent), float(m.vis.map.zfar * extent)

    # ------------------------------------------------------------------ observation
    def proprio(self):
        o = self.obs
        state = {
            "ee_pos_base": [float(x) for x in o["robot0_base_to_eef_pos"]],
            "ee_rotvec_base": [float(x) for x in _quat_xyzw_to_axis_angle(o["robot0_base_to_eef_quat"])],
            "gripper_qpos": [float(x) for x in o["robot0_gripper_qpos"]],
            "base_pos_world": [float(x) for x in o["robot0_base_pos"]],
            "base_rotvec_world": [float(x) for x in _quat_xyzw_to_axis_angle(o["robot0_base_quat"])],
            "arm_q": [float(self.raw.sim.data.qpos[adr]) for adr in self.arm_qadr[:7]],
        }
        if self.sensors is not None and self.sensors.started:
            state["base_pos_world"], state["base_rotvec_world"] = self.sensors.base_report(o)
        return state

    def wrist_ft(self):
        raw = self.raw
        model = raw.sim.model._model
        data = raw.sim.data._data
        values = {}
        for i in range(model.nsensor):
            name = model.sensor(i).name
            if name in ("gripper0_right_force_ee", "gripper0_right_torque_ee"):
                adr, dim = int(model.sensor_adr[i]), int(model.sensor_dim[i])
                values[name] = data.sensordata[adr:adr + dim].tolist()
        out = [*values["gripper0_right_force_ee"], *values["gripper0_right_torque_ee"]]
        if self.sensors is not None and self.sensors.started:
            out = self.sensors.wrench(out, self.t_since_start)
        return out

    def success(self):
        """The job's own RoboCasa success check; for the jobs in UPRIGHT_JOBS the object must also be upright
        (robocasa.utils.object_utils.check_obj_upright: the x and y Euler angles of its body below 15 degrees)."""
        if not self.raw._check_success():
            return False
        if self.task in UPRIGHT_JOBS:
            from robocasa.utils import object_utils
            return bool(object_utils.check_obj_upright(self.raw, "obj"))
        return True

    def physical_digest(self):
        import hashlib
        qpos = np.asarray(self.raw.sim.data.qpos, np.float64)
        qvel = np.asarray(self.raw.sim.data.qvel, np.float64)
        return hashlib.sha256(qpos.tobytes()).hexdigest(), hashlib.sha256(qvel.tobytes()).hexdigest()

    def close(self):
        try:
            self.env.close()
        finally:
            self.obs = None


# ---------------------------------------------------------------------- wire observation helpers
import base64 as _b64


def _encode_array(a, dtype):
    a = np.asarray(a)
    return {"dtype": dtype, "shape": list(a.shape), "b64": _b64.b64encode(a.tobytes()).decode("ascii")}


def camera_intrinsics(raw, name, size=IMG_SIZE):
    from robosuite.utils.camera_utils import get_camera_intrinsic_matrix
    return np.asarray(get_camera_intrinsic_matrix(raw.sim, name, size, size)).tolist()


def camera_pose_world(raw, name):
    from robosuite.utils.camera_utils import get_camera_extrinsic_matrix
    return np.asarray(get_camera_extrinsic_matrix(raw.sim, name)).tolist()


def wire_observation(kitchen, t, cam_mask):
    """The JSON observation for step t: proprioception, wrist wrench, robot-mounted camera poses and the images asked
    for by the previous reply (camera bit mask, bit 8 adds depth). With a sensor seed: that unit's readings."""
    if kitchen.sensors is not None:
        return _sensor_wire_observation(kitchen, t, cam_mask)
    obs = {"t": int(t), "proprio": kitchen.proprio(), "wrist_ft": [float(x) for x in kitchen.wrist_ft()],
           "camera_pose_world": {c: camera_pose_world(kitchen.raw, c) for c in CAMERA_KEYS}, "images": {}}
    if cam_mask & 7:
        imgs = kitchen.render(cam_mask)
        for name in CAMERA_KEYS:
            if name in imgs:
                entry = {"rgb": _encode_array(imgs[name], "uint8")}
                d = imgs.get(name + "_depth_m")
                if d is not None:
                    mm = np.clip(np.nan_to_num(d, nan=0.0, posinf=0.0, neginf=0.0) * 1000.0, 0, 65000).astype(np.uint16)
                    entry["depth_mm"] = _encode_array(mm, "uint16")
                obs["images"][name] = entry
    return obs


def _sensor_wire_observation(kitchen, t, cam_mask):
    """wire_observation through the robot unit's sensors (SensorLayer); noise streams are fixed by the step since
    takeover and the camera."""
    s = kitchen.sensors
    if not s.started:
        kitchen.start_sensors()
    step = kitchen.t_since_start
    corr = s.correction(kitchen.obs)
    obs = {"t": int(t), "proprio": kitchen.proprio(), "wrist_ft": [float(x) for x in kitchen.wrist_ft()],
           "camera_pose_world": {c: s.camera_pose_report(kitchen.raw, kitchen.obs, c, corr) for c in CAMERA_KEYS},
           "images": {}}
    if cam_mask & 7:
        imgs = kitchen.render(cam_mask)
        for name in CAMERA_KEYS:
            if name in imgs:
                entry = {"rgb": _encode_array(s.colour(imgs[name], name, step), "uint8")}
                d = imgs.get(name + "_depth_m")
                if d is not None:
                    entry["depth_mm"] = _encode_array(s.depth(d, name, step), "uint16")
                obs["images"][name] = entry
    return obs


def kitchen_map(raw, roles=None):
    """Coarse fixture map in the world frame, one row per fixture: type; `center`, the fixture body's origin (RoboCasa's
    `pos`); `box_center`, the centre of its bounding box (the origin plus RoboCasa's `origin_offset` turned by the
    yaw; equal to `center` for a fixture without one); `size_xyz`, the box's full extents along the fixture's own x, y
    and z (RoboCasa's `size`: width, depth, height); `yaw_rad`. No parts (handles, knobs, buttons, racks), no object
    positions, no model names. `roles` marks the fixture a job names."""
    out = []
    names = roles or {}
    for fx_name, fx in sorted(raw.fixtures.items()):
        try:
            pos = [float(x) for x in np.asarray(fx.pos)]
            size = [float(x) for x in np.asarray(fx.size)]
            yaw = float(getattr(fx, "rot", 0.0))
            off = np.asarray(getattr(fx, "origin_offset", (0.0, 0.0, 0.0)), dtype=float).reshape(3)
        except Exception:
            continue
        c, s_ = math.cos(yaw), math.sin(yaw)
        box = [pos[0] + c * off[0] - s_ * off[1], pos[1] + s_ * off[0] + c * off[1], pos[2] + off[2]]
        row = {"type": type(fx).__name__, "center": pos, "box_center": [float(x) for x in box], "size_xyz": size,
               "yaw_rad": yaw}
        if fx_name in names:
            row["role"] = names[fx_name]
        out.append(row)
    return out
