"""The Filament session of the agent cameras: MuJoCo's Filament renderer (physically based, Vulkan) in a baked factory
hall, depth from MuJoCo's renderer on the same geometry.

One session per run. The render model is the run's render twin (the caller's `base_spec_fn(server)`: the physics
MjSpec with the same bodies and joint names, without collision geoms, plus the workbench and the datum boards), plus the
factory room bundle (`room.add_room`: baked lightmaps on the hall, its lamps lighting the live objects, the room's HDR
image light) and the look (the caller's `look_fn(exposure_factor)`: PBR terms per material class, the oak bench top,
light units, AgX). It is compiled once; every frame copies the physics state by joint name, updates the Filament
scene and renders RGB as an exact off-axis pinhole, then the AgX display transform through an 8-bit lookup table.
Depth comes from the MuJoCo backend on the same geometry (room meshes without textures): metric and registered with
the RGB. Optical distortion, noise, blur, vignetting, colour jitter and the depth-sensor model are in
render/postprocess.py. The run's drawn key-light factor scales the exposure.

Assets: $MSCELL_RENDER_DIR holds `room/` (a room bundle: room.json, meshes, baked textures, ibl/ibl.ktx) and `oak/`
(the bench top's scanned maps). Vulkan: set the loader to a CPU driver (Mesa's lavapipe ICD) where the renderer must
not use a GPU.
"""

import atexit
import gc
import json
import math
import os
import time

import numpy as np

from .render.backends.base import BackendCapabilities, RawView, RenderSession, raw_outputs
from .render.backends.mujoco_backend import MujocoBackend

__all__ = ["available", "FilamentAgentBackend", "FilamentAgentSession", "workbench", "room_geometry", "render_dir", "room_dir"]

NOMINAL_KEY = 0.62          # the cell config's key-light diffuse: the run's draw over it scales the exposure
MAX_LIVE_LAMPS = 6          # room lamps nearest the bench that light the live objects (the hall itself is baked)
# the steel workbench under the bench top (1.6 x 1.4 m, top at z = 0, 30 mm thick, floor at z = -0.994)
TOP_HALF, TOP_T, FLOOR_Z, LEG, RAIL_Z = (0.8, 0.7), 0.03, -0.994, 0.04, (-0.10, -0.80)
_DROP = ("backdrop_", "bench_leg_", "bench_apron_", "bench_shelf")
_LUTS = {}
_SPECS = {}
_OPEN = set()


def _shutdown():
    """At exit: close the open sessions, then drop the Filament context (destroying it with live objects panics and
    crashes the interpreter's teardown)."""
    for s in list(_OPEN):
        s.close()
    gc.collect()
    try:
        from .render_filament import backend as FB
        FB._CTX.clear()
    except Exception:  # noqa: BLE001
        pass
    gc.collect()


atexit.register(_shutdown)


def _render_dir():
    return os.environ.get("MSCELL_RENDER_DIR", "/opt/mscell/render")


def _room_dir():
    return os.path.join(_render_dir(), "room")


def _headless():
    """Filament (its GLFW-backed resource providers) connects to $DISPLAY when one is set, and blocks when that display
    does not answer. The renderer is offscreen: drop the display variables."""
    for k in ("DISPLAY", "WAYLAND_DISPLAY"):
        os.environ.pop(k, None)


def available():
    """(ok, reason): the Filament module imports and the room bundle is present."""
    _headless()
    try:
        import mujoco._render_filament  # noqa: F401
    except Exception as e:  # noqa: BLE001
        return False, "no Filament module: %s" % type(e).__name__
    if not os.path.isfile(os.path.join(_room_dir(), "room.json")):
        return False, "no room bundle under %s" % _render_dir()
    return True, ""


def _workbench(spec):
    import mujoco
    steel = spec.add_material(name="bench_steel", rgba=[0.32, 0.34, 0.36, 1.0])
    shelf = spec.add_material(name="bench_shelf", rgba=[0.18, 0.19, 0.2, 1.0])
    wb = spec.worldbody
    x0, y0, zt, zf = TOP_HALF[0] - 0.06, TOP_HALF[1] - 0.06, -TOP_T, FLOOR_Z

    def box(name, c, h, mat):
        wb.add_geom(name=name, type=mujoco.mjtGeom.mjGEOM_BOX, size=list(h), pos=list(c), material=mat.name, contype=0,
                    conaffinity=0, group=2)
    k = 0
    for sx in (-1, 1):
        for sy in (-1, 1):
            box("wb_leg_%d" % k, (sx * x0, sy * y0, 0.5 * (zt + zf)), (LEG / 2, LEG / 2, 0.5 * (zt - zf)), steel)
            box("wb_foot_%d" % k, (sx * x0, sy * y0, zf + 0.012), (0.04, 0.04, 0.012), shelf)
            k += 1
    for i, z in enumerate(RAIL_Z):
        for sy in (-1, 1):
            box("wb_rail_x%d_%d" % (i, sy), (0.0, sy * y0, z), (x0, LEG / 2, LEG / 2), steel)
        for sx in (-1, 1):
            box("wb_rail_y%d_%d" % (i, sx), (sx * x0, 0.0, z), (LEG / 2, y0, LEG / 2), steel)
    box("wb_shelf", (0.0, 0.0, RAIL_Z[1] + LEG / 2 + 0.009), (x0, y0, 0.009), shelf)
    box("wb_apron", (TOP_HALF[0] - 0.001, 0.0, -TOP_T - 0.03), (0.002, TOP_HALF[1] - 0.02, 0.03), steel)


def _room_geometry(spec, bundle):
    """The room's meshes only (no textures, no lamps): the depth twin of the room."""
    import mujoco
    room = json.load(open(os.path.join(bundle, "room.json")))
    mat = spec.add_material(name="room_depth", rgba=[0.5, 0.5, 0.5, 1.0])
    for me in room["meshes"]:
        z = np.load(os.path.join(bundle, me["file"]))
        mesh = spec.add_mesh(name="room_mesh_" + me["name"])
        mesh.uservert = np.asarray(z["v"], np.float64).ravel()
        mesh.userface = np.asarray(z["f"], np.int32).ravel()
        mesh.inertia = mujoco.mjtMeshInertia.mjMESH_INERTIA_SHELL
        spec.worldbody.add_geom(name="room_" + me["name"], type=mujoco.mjtGeom.mjGEOM_MESH, meshname=mesh.name,
                                material=mat.name, contype=0, conaffinity=0, group=2)


def depth_scene(key):
    """SceneSpec builder of the depth twin: a fresh copy of the registered MjSpec."""
    return _SPECS[key].copy()


def _lut(look):
    """The AgX display transform of every 8-bit RGB triple (256^3 x 3 bytes, built once per process and gain)."""
    from .render_filament.agx import regrade
    g = round(float(look.post_tonemap_gain) / float(look.exposure_scale), 9)
    mode = "punchy" if look.post_tonemap == "agx_punchy" else "none"
    key = (g, mode)
    if key not in _LUTS:
        v = np.arange(256, dtype=np.uint8)
        out = np.empty((256 ** 3, 3), np.uint8)
        for r in range(256):
            tile = np.stack(np.broadcast_arrays(np.uint8(r), v[:, None], v[None, :]), -1).reshape(-1, 3)
            out[r * 65536:(r + 1) * 65536] = regrade(tile, g, mode).reshape(-1, 3)
        _LUTS.clear()
        _LUTS[key] = out
    return _LUTS[key]


class FilamentAgentSession(RenderSession):
    """RGB from Filament (factory hall), depth / labels from a MuJoCo session on the same geometry."""

    def __init__(self, backend, server, depth_scene_spec, exposure_factor, base_spec_fn, look_fn):
        _headless()
        import mujoco
        import mujoco._render_filament as mjrf
        from .render_filament.backend import FilamentBackend, _context, apply_look
        from .room import add_room
        t0 = time.perf_counter()
        self.backend, self._mj, self._mjrf = backend, mujoco, mjrf
        self.depth = MujocoBackend.open(backend, depth_scene_spec)   # depth, labels, scene digest of the twin
        self.scene, self.labels, self.scene_content = self.depth.scene, self.depth.labels, self.depth.scene_content
        self.look = look_fn(exposure_factor)
        base_gain = self.look.post_tonemap_gain
        # the exposure factor brightens / darkens the linear render; the display transform keeps its nominal gain
        self.look.post_tonemap_gain = float(base_gain) * float(exposure_factor)
        spec = base_spec_fn(server)
        rec = add_room(spec, _room_dir(), bench_xy=(0.0, 0.0))
        lamps = sorted([l for l in spec.lights if (l.name or "").startswith("room_light_")], key=lambda l: math.hypot(l.pos[0], l.pos[1]))
        for l in lamps[MAX_LIVE_LAMPS:]:
            spec.delete(l)
        for l in lamps[:MAX_LIVE_LAMPS]:
            l.range = 40.0           # the lamps hang ~5.8 m above the bench top (MuJoCo's default range is 10 m)
        for l in list(spec.lights):  # the episode's MuJoCo bench lights: the room lights the bench
            if not (l.name or "").startswith("room_light_"):
                spec.delete(l)
        self.look_record = apply_look(spec, self.look)
        self.model = spec.compile()
        self.data = mujoco.MjData(self.model)
        ext = float(self.model.stat.extent)
        self.near, self.far = 0.01, 80.0
        del ext
        # joint map (physics qpos address -> render qpos address, width) is built at the first sync
        self._jmap = None
        self.ctx = _context(os.environ.get("MSCELL_FILAMENT_API", "vulkan"))
        self.objs = (mjrf.ModelObjects if hasattr(mjrf, "ModelObjects") else mjrf.ModelResources)(self.ctx, self.model)
        self.scn = self.ctx.create_scene(mjrf.SceneParams())
        self.scn.configure_from_model(self.model)
        self.lights = mjrf.ModelLights(self.scn, self.objs)
        self.rends = mjrf.ModelRenderables(self.scn, self.objs)
        self.ibl = None
        if self.look.room_ibl_ktx:
            self.ibl = FilamentBackend(look=self.look)._ktx_ibl(self.ctx, self.scn, self.look.room_ibl_ktx,
                                                                 self.look.room_ibl_ktx_intensity * self.look.exposure_scale)
        self._targets = {}
        self.lut = _lut(self.look) if self.look.post_tonemap else None
        self.room_record = rec
        self.t_open_s = time.perf_counter() - t0
        self._digest = None
        _OPEN.add(self)

    def set_state(self, state=None, qpos=None, joints=None):
        self.depth.set_state(state, qpos, joints)
        self.sync_from(self.depth.model, self.depth.data)

    def sync_from(self, model, data):
        mj = self._mj
        if self._jmap is None or self._jmap[0] is not model:
            pairs = []
            for j in range(model.njnt):
                nm = mj.mj_id2name(model, mj.mjtObj.mjOBJ_JOINT, j)
                k = mj.mj_name2id(self.model, mj.mjtObj.mjOBJ_JOINT, nm) if nm else -1
                if k >= 0:
                    n = {0: 7, 1: 4, 2: 1, 3: 1}[int(model.jnt_type[j])]
                    pairs.append((int(model.jnt_qposadr[j]), int(self.model.jnt_qposadr[k]), n))
            self._jmap = (model, pairs)
        for a, b, n in self._jmap[1]:
            self.data.qpos[b:b + n] = data.qpos[a:a + n]
        mj.mj_kinematics(self.model, self.data)
        mj.mj_camlight(self.model, self.data)             # light_xpos / light_xdir (not set by mj_kinematics)
        self.lights.update(self.data)
        self.rends.update(self.data)
        self.depth.sync_from(model, data)

    def _target(self, w, h):
        """one render target and ONE readback request per size (a new request per frame leaks until the process dies);
        MuJoCo 3.17's ReadRequest with a caller's buffer, older builds' ReadPixelsRequest"""
        mjrf = self._mjrf
        if (w, h) not in self._targets:
            t = self.ctx.create_render_target(mjrf.RenderTargetConfig(color_format=mjrf.PixelFormat.PIXEL_FORMAT_RGB8))
            t.resize(w, h)
            if hasattr(mjrf, "ReadPixelsRequest"):
                rd = mjrf.ReadPixelsRequest()
                rd.target = t
                rd.alloc(w * h * 3)
                self._targets[(w, h)] = (t, rd, None)
            else:
                rd = mjrf.ReadRequest()
                rd.target = t
                buf = np.zeros(w * h * 3, np.uint8)
                rd.set_buffer(buf)
                self._targets[(w, h)] = (t, rd, buf)
        return self._targets[(w, h)]

    def _rgb(self, cam):
        from .render_filament.backend import gl_camera
        mjrf = self._mjrf
        target, rd, buf = self._target(cam.width, cam.height)
        rq = mjrf.RenderRequest(camera=gl_camera(cam, self.near, self.far), draw_mode=mjrf.DrawMode.DRAW_MODE_DEFAULT)
        rq.scene, rq.target = self.scn, target
        rq.viewport.left, rq.viewport.bottom, rq.viewport.width, rq.viewport.height = 0, 0, cam.width, cam.height
        self.ctx.wait_for_frame(self.ctx.render([rq], [rd]))
        if buf is None:
            rgb = np.frombuffer(rd.buffer(), np.uint8).reshape(cam.height, cam.width, 3)
        else:
            rgb = buf.reshape(cam.height, cam.width, 3)
        if self.lut is None:
            return rgb.copy()
        idx = (rgb[..., 0].astype(np.int32) << 16) | (rgb[..., 1].astype(np.int32) << 8) | rgb[..., 2]
        return self.lut[idx]

    def render_raw_views(self, cameras, outputs=("rgb",)):
        outputs = raw_outputs(outputs)
        extra = [o for o in outputs if o in ("depth", "segmentation")]
        mv = self.depth.render_raw_views(cameras, extra) if extra else [None] * len(cameras)
        out = []
        for cam, m in zip(cameras, mv):
            out.append(RawView(rgb=self._rgb(cam), depth=None if m is None else m.depth, seg=None if m is None else m.seg))
        return out

    def resolved_digest(self):
        if self._digest is None:
            from .render.backends import mujoco_scene
            self._digest = mujoco_scene.resolved_digest(self.model)
        return self._digest

    def facts(self):
        return {"session": True, "renderer": "filament", "t_open_s": round(self.t_open_s, 2), "room": self.room_record.get("room")}

    def close(self):
        """Free the Filament objects in dependency order (the context outlives every session: _shutdown)."""
        if self.scn is None:
            return
        _OPEN.discard(self)
        if self.ibl is not None:
            try:
                self.scn.remove_light(self.ibl[0])
            except Exception:  # noqa: BLE001
                pass
        self.ibl = None
        self._targets.clear()
        self.rends = None
        self.lights = None
        self.scn = None
        self.objs = None
        gc.collect()
        self.depth.close()


class FilamentAgentBackend(MujocoBackend):
    """The MuJoCo backend's planning / finishing with Filament RGB (sessions only)."""
    name = "filament"

    def version(self):
        import mujoco
        return "filament-agent/1 mujoco-%s room-%s" % (mujoco.__version__, os.path.basename(os.path.realpath(_room_dir())))

    def capabilities(self):
        c = MujocoBackend.capabilities(self)
        return BackendCapabilities(name=self.name, implemented=True, outputs=c.outputs, native_lens_distortion=False, sessions=True,
                                   max_image_px=c.max_image_px, deterministic="same mujoco build, Vulkan driver and device",
                                   notes="Filament RGB in the baked factory hall; depth / segmentation from the MuJoCo backend",
                                   one_pass_rgbd=False, lod_levels=c.lod_levels)

    def environment(self, session=None):
        env = MujocoBackend.environment(self, getattr(session, "depth", None))
        env["renderer"] = "filament"
        env["filament_api"] = os.environ.get("MSCELL_FILAMENT_API", "vulkan")
        return env

    def open_agent(self, server, depth_scene_spec, exposure_factor, base_spec_fn, look_fn):
        return FilamentAgentSession(self, server, depth_scene_spec, exposure_factor, base_spec_fn, look_fn)


render_dir, room_dir, workbench, room_geometry = _render_dir, _room_dir, _workbench, _room_geometry
