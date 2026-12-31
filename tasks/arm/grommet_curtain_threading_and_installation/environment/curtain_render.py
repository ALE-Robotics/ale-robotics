"""Agent-camera renderer for arm/grommet_curtain_threading_and_installation.

Draws all four agent RGB cameras (`head_zed_left_rgb`, `left_wrist_d405_rgb`,
`right_wrist_d405_rgb`, `agent_global`) with MuJoCo 4.0.1's Filament renderer (`mujoco.mjrf`)
on Vulkan (Mesa lavapipe CPU driver inside the task image; no GPU or display required).
Depth remains MuJoCo's classic renderer on the exact untouched physics model.

Nothing here modifies the physics model or simulation state: the renderer builds a shallow
copy of the episode's compiled MjModel for Filament, hides the plain placeholder floor/wall/
window geoms (`HIDDEN_GROUP = 4`) so the render bundle's sunlit architectural room shell and
perimeter furniture stand in their exact place, and preserves the Mobile FR3 Duo robot,
curtain rod, six steel grommets, two window brackets, and deformable `<skin>` curtain fabric.
"""
from __future__ import annotations

import atexit
import copy
import ctypes
import gc
import json
import os
import queue
import sys
import threading
import time
import weakref

import numpy as np


def _cap_malloc_arenas():
    """Keep glibc arena count bounded across Filament/lavapipe worker threads."""
    try:
        ctypes.CDLL("libc.so.6").mallopt(-8, 2)
    except (OSError, AttributeError):
        pass


class _StdoutToStderr:
    """Redirect Filament's C++ startup banner from stdout (fd 1) to stderr (fd 2)."""

    def __enter__(self):
        try:
            sys.stdout.flush()
        except (AttributeError, OSError, ValueError):
            pass
        self.libc = ctypes.CDLL(None)
        self.libc.fflush(None)
        try:
            self.saved = os.dup(1)
            os.dup2(2, 1)
        except OSError:
            self.saved = None
        return self

    def __exit__(self, *exc):
        self.libc.fflush(None)
        if self.saved is not None:
            os.dup2(self.saved, 1)
            os.close(self.saved)
        return False


def _trim_heap():
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


_cap_malloc_arenas()
import mujoco  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
RENDER_DIR = os.environ.get("CURTAIN_RENDER_DIR", "/opt/curtain/render")
LOOK_FILE = os.environ.get("CURTAIN_LOOK_FILE", os.path.join(HERE, "curtain_look.json"))
BUNDLE_FILES = ("room.npz", "room.json", "ibl.ktx")
CALL_TIMEOUT = float(os.environ.get("CURTAIN_RENDER_TIMEOUT", "300"))
CAM_FAR = 40.0
HIDDEN_GROUP = 4
DROP_EXACT = frozenset(("floor",))
DROP_PREFIX = ("wall_", "room_", "window_")


class RenderError(RuntimeError):
    """Environment-level failure of the Filament renderer (never a controller error)."""


def load_look(path=None):
    p = path or os.environ.get("CURTAIN_LOOK_FILE", LOOK_FILE)
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def srgb_from_linear(c):
    c = np.clip(np.asarray(c, float), 0.0, 1.0)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * np.power(c, 1.0 / 2.4) - 0.055)


def linear_from_srgb(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _gain_srgb(rgb, gain):
    return srgb_from_linear(linear_from_srgb(np.asarray(rgb, float)[:3]) * np.asarray(gain, float))


def _gain_srgb8(img, gain):
    x = linear_from_srgb(np.arange(256) / 255.0)
    g = np.broadcast_to(np.asarray(gain, float), (3,))
    out = np.empty_like(img)
    for c in range(3):
        lut = np.round(srgb_from_linear(np.clip(x * float(g[c]), 0.0, 1.0)) * 255.0).astype(np.uint8)
        out[..., c] = lut[img[..., c]]
    return out


_LIN_OF_8 = linear_from_srgb(np.arange(256) / 255.0).astype(np.float32)


def _box_down(img, k):
    h, w = img.shape[0] // k, img.shape[1] // k
    lin = _LIN_OF_8[img].reshape(h, k, w, k, 3).mean(axis=(1, 3))
    return np.round(srgb_from_linear(lin) * 255.0).astype(np.uint8)


def _drawn_model(m, look):
    """Shallow render-only copy of compiled MjModel; physics model is never mutated."""
    d = copy.copy(m)
    for t in range(d.ntex):
        d.tex_colorspace[t] = int(mujoco.mjtColorSpace.mjCOLORSPACE_SRGB)

    for g in range(d.ngeom):
        nm = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) or ""
        if nm in DROP_EXACT or nm.startswith(DROP_PREFIX) or int(m.geom_group[g]) == 3:
            d.geom_group[g] = HIDDEN_GROUP

    mm = look.get("model_materials", {})
    curtain_gain = float(mm.get("curtain_skin_gain", 1.0))
    if d.nskin > 0 and not np.isclose(curtain_gain, 1.0):
        for s in range(d.nskin):
            d.skin_rgba[s, :3] = _gain_srgb(d.skin_rgba[s, :3], curtain_gain)

    robot_gain = float(mm.get("robot_gain", 1.0))
    for i in range(d.nmat):
        if (d.mat_texid[i] >= 0).any():
            continue
        nm = mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_MATERIAL, i) or ""
        if nm == "floor_mat":
            continue
        if not np.isclose(robot_gain, 1.0):
            d.mat_rgba[i, :3] = _gain_srgb(d.mat_rgba[i, :3], robot_gain)

    d.light_intensity[:] = 0.0
    d.light_castshadow[:] = 0
    return d


class Episode:
    def __init__(self, m, look):
        t0 = time.perf_counter()
        self.model = _drawn_model(m, look)
        self.gain = float(look["exposure_scale"])
        self.ibl_intensity = float(look["ibl"]["intensity"]) * self.gain
        self.lamps = [dict(l, intensity=float(l["candela"]) * self.gain) for l in look["lamps"]]
        self.head_lux = float(look["headlight"]["lux"]) * self.gain
        self.supersample = max(1, int(look["render"].get("supersample", 1)))
        self.supersample_of = {
            str(k): max(1, int(v)) for k, v in look["render"].get("supersample_by_camera", {}).items()
        }
        self.cams = {m.camera(i).name: i for i in range(m.ncam)}
        self.seconds = time.perf_counter() - t0


def gl_camera(m, d, camid, scn, cam, aspect):
    cam.type = mujoco.mjtCamera.mjCAMERA_FIXED
    cam.fixedcamid = int(camid)
    mujoco.mjv_updateCamera(m, d, cam, scn)
    a, b = scn.camera[0], scn.camera[1]
    pos = (np.asarray(a.pos, float) + np.asarray(b.pos, float)) / 2.0
    width = float(a.frustum_width)
    if width <= 0.0:
        width = (float(a.frustum_top) - float(a.frustum_bottom)) / 2.0 * float(aspect)
    return (
        pos,
        np.asarray(a.forward, float).copy(),
        np.asarray(a.up, float).copy(),
        [float(a.frustum_center), width, float(a.frustum_bottom), float(a.frustum_top), float(a.frustum_near)],
    )


class View:
    def __init__(self, model, renderer=None):
        self._fil = renderer or _Filament.instance()
        self.model = model
        try:
            self.episode = Episode(model, self._fil.look)
            self._scn = mujoco.MjvScene(model, 1)
            self._cam = mujoco.MjvCamera()
        except RenderError:
            raise
        except Exception as exc:
            raise RenderError(f"renderer: building drawn model: {type(exc).__name__}: {exc}") from exc
        self.build_s = self.episode.seconds
        self._sid = self._fil.call(self._fil.new_session, self.episode)
        self._finalizer = weakref.finalize(self, self._fil.post, self._fil.free_session, self._sid)

    def render(self, cam, data, width, height):
        try:
            ep = self.episode
            W, H = int(width), int(height)
            k = ep.supersample_of.get(cam, ep.supersample)
            pos, fwd, up, fr = gl_camera(self.model, data, ep.cams[cam], self._scn, self._cam, W / float(H))
            args = (self._sid, data, pos, fwd, up, fr, W * k, H * k)
        except Exception as exc:
            raise RenderError(f"renderer: camera {cam!r}: {type(exc).__name__}: {exc}") from exc
        img = self._fil.call(self._fil.draw, *args)
        return img if k == 1 else _box_down(img, k)

    def close(self):
        if self._finalizer.detach() is not None and not self._fil.broken:
            self._fil.call(self._fil.free_session, self._sid)


def open_view(model):
    return View(model)


class _Filament:
    _inst = None
    _failed = None
    _guard = threading.Lock()

    @classmethod
    def instance(cls):
        with cls._guard:
            pid = os.getpid()
            if cls._failed is not None and cls._failed[0] == pid:
                raise RenderError(cls._failed[1])
            if cls._inst is None or cls._inst.pid != pid:
                cls._inst = None
                try:
                    cls._inst = cls()
                except RenderError as exc:
                    cls._failed = (pid, str(exc))
                    raise
            return cls._inst

    def __init__(self):
        self.pid = os.getpid()
        self.broken = None
        self.render_dir = os.environ.get("CURTAIN_RENDER_DIR", RENDER_DIR)
        try:
            self.look = load_look()
        except (OSError, ValueError) as exc:
            raise RenderError(f"renderer: cannot read look file: {exc}") from exc
        missing = [f for f in BUNDLE_FILES if not os.path.isfile(os.path.join(self.render_dir, f))]
        if missing:
            raise RenderError(
                f"renderer: render bundle in {self.render_dir} lacks {', '.join(missing)} (CURTAIN_RENDER_DIR)"
            )
        self.jobs = queue.Queue()
        self.sessions = {}
        self.active = None
        self.live = {}
        self.targets = {}
        self.next_sid = 0
        self.stats = {"activations": 0, "frames": 0, "targets_created": 0}
        self.thread = threading.Thread(target=self._loop, name="curtain-filament", daemon=True)
        self.thread.start()
        try:
            self.call(self._start)
        except RenderError:
            self.post(None)
            raise

    def call(self, fn, *args):
        if self.broken:
            raise RenderError(self.broken)
        done = threading.Event()
        out = []
        self.jobs.put((fn, args, done, out))
        if not done.wait(CALL_TIMEOUT):
            self.broken = f"renderer: call timed out after {CALL_TIMEOUT:.0f} s"
            raise RenderError(self.broken)
        ok, val = out[0]
        if not ok:
            raise val
        return val

    def post(self, fn, *args):
        if self.pid == os.getpid() and self.thread.is_alive():
            self.jobs.put((fn, args, None, None))

    def stop(self, timeout=30.0):
        if self.pid == os.getpid() and self.thread.is_alive() and not self.broken:
            self.jobs.put((None, (), None, None))
            self.thread.join(timeout)

    def _loop(self):
        while True:
            fn, args, done, out = self.jobs.get()
            if fn is None:
                try:
                    self._shutdown()
                except BaseException:
                    pass
                return
            try:
                res = (True, fn(*args))
            except BaseException as exc:
                res = (False, RenderError(f"renderer: {type(exc).__name__}: {exc}"))
            if done is not None:
                out.append(res)
                done.set()

    def _start(self):
        with _StdoutToStderr():
            self._start_quiet()

    def _start_quiet(self):
        t0 = time.perf_counter()
        self.room, self.lamps = [], {}
        for k in ("DISPLAY", "WAYLAND_DISPLAY"):
            os.environ.pop(k, None)
        if not os.environ.get("VK_ICD_FILENAMES"):
            for cand in (
                "/usr/share/vulkan/icd.d/lvp_icd.x86_64.json",
                "/usr/share/vulkan/icd.d/lvp_icd.aarch64.json",
            ):
                if os.path.isfile(cand):
                    os.environ["VK_ICD_FILENAMES"] = cand
                    break
        if self.look["render"].get("lavapipe_threads"):
            os.environ["LP_NUM_THREADS"] = str(int(self.look["render"]["lavapipe_threads"]))
        import mujoco.mjrf as F
        import mujoco.studio  # noqa: F401
        self.F = F
        look = self.look
        self.ctx = F.Context(F.ContextConfig(graphics_api=F.GraphicsApi.GRAPHICS_API_VULKAN))
        self.ctx.set_clear_color([float(x) for x in look["render"].get("clear_color", [0.85, 0.90, 0.96])])
        self.ibl_tex = self._ktx(look["ibl"]["file"], F.SamplerType.TEXTURE_CUBE)
        self.scn = self.ctx.create_scene(F.SceneParams())
        self._configure()
        lp = F.LightParams()
        lp.type, lp.texture, lp.color, lp.intensity = F.LightType.LIGHT_IMAGE, self.ibl_tex, [1.0, 1.0, 1.0], 1.0
        self.ibl = self.ctx.create_light(lp)
        self.scn.add_light(self.ibl)
        lp = F.LightParams()
        lp.type, lp.color, lp.intensity, lp.cast_shadow = F.LightType.LIGHT_DIRECTIONAL, [1.0, 1.0, 1.0], 0.0, False
        self.head = self.ctx.create_light(lp)
        self.scn.add_light(self.head)
        self._load_room()
        self.start_s = time.perf_counter() - t0

    def _configure(self):
        look = self.look
        spec = mujoco.MjSpec()
        for k, v in sorted(look.get("filament_numeric", {}).items()):
            spec.add_numeric(name=k, data=[float(x) for x in (v if isinstance(v, (list, tuple)) else [v])])
        for k, v in sorted(look.get("filament_text", {}).items()):
            spec.add_text(name=k, data=str(v))
        spec.worldbody.add_geom(type=mujoco.mjtGeom.mjGEOM_SPHERE, size=[0.01, 0, 0], pos=[0, 0, -50])
        self.look_model = spec.compile()
        for _ in range(2):
            self.scn.configure_from_model(self.look_model)

    def _ktx(self, name, sampler):
        F = self.F
        path = os.path.join(self.render_dir, name)
        with open(path, "rb") as fh:
            raw = fh.read()
        tc = F.TextureConfig()
        tc.width, tc.height, tc.format = len(raw), 0, F.PixelFormat.PIXEL_FORMAT_KTX
        tc.sampler_type, tc.color_space = sampler, F.ColorSpace.COLORSPACE_LINEAR
        t = self.ctx.create_texture(tc)
        td = F.TextureData()
        td.set_image(raw)
        t.upload(td)
        return t

    def _mesh(self, V, N, U, I):
        F = self.F
        A, Us, Ty = F.VertexAttribute, F.VertexAttributeUsage, F.VertexAttributeType
        attrs = [
            A(usage=Us.VERTEX_ATTRIBUTE_USAGE_POSITION, type=Ty.VERTEX_ATTRIBUTE_TYPE_FLOAT3),
            A(usage=Us.VERTEX_ATTRIBUTE_USAGE_NORMAL, type=Ty.VERTEX_ATTRIBUTE_TYPE_FLOAT3),
            A(usage=Us.VERTEX_ATTRIBUTE_USAGE_UV, type=Ty.VERTEX_ATTRIBUTE_TYPE_FLOAT2),
        ]
        cfg = F.MeshConfig(
            max_vertices=len(V),
            max_indices=len(I),
            attributes=attrs,
            interleaved=False,
            index_type=F.IndexType.INDEX_TYPE_U32,
            primitive_type=F.MeshPrimitiveType.MESH_PRIMITIVE_TYPE_TRIANGLES,
        )
        mesh = self.ctx.create_mesh(cfg)
        md = F.MeshData(compute_bounds=True)
        md.set_vertices(
            cfg,
            np.concatenate([
                np.asarray(V, np.float32).ravel(),
                np.asarray(N, np.float32).ravel(),
                np.asarray(U, np.float32).ravel(),
            ]).tobytes(),
        )
        md.set_indices(cfg, np.ascontiguousarray(I, np.uint32).tobytes())
        mesh.upload(md)
        return mesh

    def _texture(self, img):
        F = self.F
        h, w = img.shape[:2]
        tc = F.TextureConfig()
        tc.width, tc.height, tc.format = w, h, F.PixelFormat.PIXEL_FORMAT_RGB8
        tc.sampler_type, tc.color_space = F.SamplerType.TEXTURE_2D, F.ColorSpace.COLORSPACE_SRGB
        t = self.ctx.create_texture(tc)
        td = F.TextureData()
        td.set_image(np.ascontiguousarray(img, np.uint8).tobytes())
        t.upload(td)
        return t

    def _load_room(self):
        F = self.F
        with open(os.path.join(self.render_dir, "room.json"), encoding="utf-8") as fh:
            meta = json.load(fh)
        z = np.load(os.path.join(self.render_dir, "room.npz"))
        V, N, U, I, tex = z["V"], z["N"], z["UV"], z["I"], z["tex"]
        tex_ofs, tw, th = z["tex_ofs"], z["tex_w"], z["tex_h"]
        rl = self.look["room"]
        classes = rl["classes"]
        texs = {}
        self.room = []
        for mm in meta["materials"]:
            if mm["icnt"] == 0:
                continue
            c = classes.get(mm["cls"], classes["default"])
            if c.get("hide"):
                continue
            gain = np.broadcast_to(np.asarray(c.get("gain", 1.0), float), (3,)) * float(rl["albedo_gain"])
            rgba = np.array(mm["rgba"], np.float32)
            color_tex = None
            if mm["tex"] >= 0:
                key = (mm["tex"], tuple(np.round(gain, 4)))
                if key not in texs:
                    k = mm["tex"]
                    o, w, h = int(tex_ofs[k]), int(tw[k]), int(th[k])
                    img = tex[o:o + w * h * 3].reshape(h, w, 3)
                    texs[key] = self._texture(img if np.allclose(gain, 1.0) else _gain_srgb8(img, gain))
                color_tex = texs[key]
            else:
                rgba[:3] = _gain_srgb(rgba[:3], gain)
            v0, vc, i0, ic = mm["vofs"], mm["vcnt"], mm["iofs"], mm["icnt"]
            mesh = self._mesh(V[v0:v0 + vc], N[v0:v0 + vc], U[v0:v0 + vc], I[i0:i0 + ic])
            if c.get("unlit") is not None:
                e = np.asarray(c["unlit"], np.float32)
                mat = F.Material(color=np.array([e[0], e[1], e[2], 1.0], np.float32), decor=True)
            else:
                mat = F.Material(
                    color=rgba,
                    roughness=float(np.clip(c.get("roughness", mm["roughness"]) * rl["roughness_scale"], 0.05, 1.0)),
                    metallic=float(c.get("metallic", mm["metallic"])) * rl["metallic_scale"],
                    specular=float(c.get("specular", rl.get("specular", 0.5))),
                    emissive=float(mm["emissive"]) * float(c.get("emissive", rl["emissive"])),
                    color_texture=color_tex,
                )
            r = self.ctx.create_renderable(
                F.RenderableParams(cast_shadow=bool(mm.get("shadow") and rl["cast_shadow"]), receive_shadow=True)
            )
            r.set_mesh(mesh, 0, ic)
            r.set_material(mat)
            self.scn.add_renderable(r)
            self.room.append((mesh, mat, r))
        self.room_textures = list(texs.values())
        self.room_stats = meta["stats"]

    def new_session(self, ep):
        sid = self.next_sid
        self.next_sid += 1
        self.sessions[sid] = ep
        return sid

    def free_session(self, sid):
        self.sessions.pop(sid, None)
        if self.active == sid:
            self._evict()

    def _evict(self):
        L = self.live
        for k in ("rends", "res"):
            L.pop(k, None)
        L.clear()
        gc.collect()
        _trim_heap()
        self.active = None

    def _activate(self, sid):
        if self.active == sid:
            return
        F = self.F
        t0 = time.perf_counter()
        ep = self.sessions[sid]
        self._evict()
        res = F.ModelResources(self.ctx, ep.model)
        rends = F.ModelRenderables(self.scn, res)
        opt = mujoco.MjvOption()
        opt.geomgroup[:] = 1
        opt.geomgroup[3] = 0
        opt.geomgroup[HIDDEN_GROUP] = 0
        opt.sitegroup[:] = 0
        rends.set_options(opt)
        self._lamps(ep)
        self.ibl.set_intensity(float(ep.ibl_intensity))
        self.live = {"res": res, "rends": rends, "opt": opt}
        self.active = sid
        self.stats["activations"] += 1
        self.last_activation_s = time.perf_counter() - t0

    def _lamps(self, ep):
        F = self.F
        want = {l["name"]: l for l in ep.lamps}
        for name in list(self.lamps):
            if name not in want:
                self.scn.remove_light(self.lamps.pop(name)[0])
        for name, l in want.items():
            sig = (l["type"], bool(l.get("shadow")), int(l.get("shadow_map", 0)))
            if name in self.lamps and self.lamps[name][1] != sig:
                self.scn.remove_light(self.lamps.pop(name)[0])
            if name not in self.lamps:
                lp = F.LightParams()
                lp.type = F.LightType.LIGHT_SPOT if l["type"] == "spot" else F.LightType.LIGHT_POINT
                lp.color, lp.intensity = [1.0, 1.0, 1.0], 0.0
                lp.cast_shadow = bool(l.get("shadow"))
                if l.get("shadow"):
                    lp.shadow_map_size = int(l.get("shadow_map", 512))
                lp.bulb_radius = float(l.get("bulb", 0.05))
                lp.cutoff = float(l.get("cutoff", 180.0))
                lp.softness = float(l.get("softness", 0.0))
                lp.range = float(l.get("range", 12.0))
                light = self.ctx.create_light(lp)
                self.scn.add_light(light)
                self.lamps[name] = (light, sig)
            light = self.lamps[name][0]
            d = np.asarray(l.get("dir", [0.0, 0.0, -1.0]), float)
            light.set_pose(np.asarray(l["pos"], np.float32), (d / np.linalg.norm(d)).astype(np.float32))
            light.set_color(np.asarray(l.get("color", [1.0, 1.0, 1.0]), np.float32))
            light.set_intensity(float(l["intensity"]))
            light.set_cutoff(float(l.get("cutoff", 180.0)))
            light.set_bulb_radius(float(l.get("bulb", 0.05)))

    def _target(self, width, height):
        F = self.F
        key = (width, height)
        if key not in self.targets:
            buf = np.zeros((height, width, 3), np.uint8)
            tgt = self.ctx.create_render_target(F.RenderTargetConfig(color_format=F.PixelFormat.PIXEL_FORMAT_RGB8))
            tgt.resize(width, height)
            read = F.ReadRequest()
            read.target = tgt
            read.set_buffer(buf)
            self.targets[key] = (tgt, read, buf)
            self.stats["targets_created"] += 1
        return self.targets[key]

    def draw(self, sid, data, pos, forward, up, frustum, width, height):
        F = self.F
        self._activate(sid)
        ep = self.sessions[sid]
        self.live["rends"].update(data)
        self.head.set_pose(np.asarray(pos, np.float32), np.asarray(forward, np.float32))
        self.head.set_intensity(float(ep.head_lux))
        tgt, read, buf = self._target(width, height)
        cam = F.Camera(
            pos=np.asarray(pos, np.float32),
            forward=np.asarray(forward, np.float32),
            up=np.asarray(up, np.float32),
            frustum_center=frustum[0],
            frustum_width=frustum[1],
            frustum_bottom=frustum[2],
            frustum_top=frustum[3],
            frustum_near=frustum[4],
            frustum_far=CAM_FAR,
        )
        rv = self.look["render"]
        req = F.RenderRequest(
            camera=cam,
            draw_mode=F.DrawMode.DRAW_MODE_DEFAULT,
            post_processing=bool(rv["post_processing"]),
            shadows=bool(rv["shadows"]),
            reflections=bool(rv.get("reflections", False)),
        )
        req.scene, req.target = self.scn, tgt
        req.viewport.left, req.viewport.bottom, req.viewport.width, req.viewport.height = 0, 0, width, height
        self.ctx.wait_for_frame(self.ctx.render([req], [read]))
        self.stats["frames"] += 1
        return buf.copy()

    def info(self):
        return {
            "stats": dict(self.stats),
            "start_s": self.start_s,
            "room": self.room_stats,
            "last_activation_s": getattr(self, "last_activation_s", None),
            "targets": len(self.targets),
            "lamps": len(self.lamps),
        }

    def _shutdown(self):
        self.sessions.clear()
        if getattr(self, "scn", None) is not None:
            try:
                self._evict()
            except Exception:
                self.live = {}
            for name in list(getattr(self, "lamps", {})):
                try:
                    self.scn.remove_light(self.lamps.pop(name)[0])
                except Exception:
                    pass
        self.live = {}
        self.targets.clear()
        self.lamps = {}
        self.room = []
        self.room_textures = []
        self.head = self.ibl = None
        self.scn = None
        self.look_model = None
        self.ibl_tex = None
        gc.collect()
        self.ctx = None
        gc.collect()


def renderer_info():
    f = _Filament.instance()
    return f.call(f.info)


@atexit.register
def _stop_renderer():
    if _Filament._inst is not None:
        _Filament._inst.stop()
