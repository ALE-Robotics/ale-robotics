"""The agent's cameras of the kit assembly cell: MuJoCo's Filament renderer in the baked factory hall
(`filament_session.py`), or MuJoCo's classic renderer when Filament or the hall is not available.

One session per run. The render twin is built from the run's physics spec without its collision geoms and the floor
plane (rebuilt from the kit's visual meshes, the Pandas and the risers: copying the physics spec and deleting thousands
of collision geoms is slow), plus a steel workbench frame under the 1.6 x 1.4 m bench top and the datum boards (a
checkerboard on the bench, one beside it behind the fixture, a plate on each Panda's hand: the cell manual documents
them), the factory room bundle and the look (`agent_look.json` + the material classes below). RGB from Filament as an
exact pinhole, depth from the MuJoCo backend on the same geometry; optical distortion, noise, blur, vignetting, colour
jitter and the depth-sensor model in render/postprocess.py. `filament=False`: the same twin through MuJoCo's classic
renderer, lit by two lamps.
"""
import json
import math
import os

import numpy as np

from . import filament_session as FS
from .boards import BENCH_BOARD, FIXTURE_BOARD, HAND_PLATE, attach_ref, board_ref

__all__ = ["open_session", "available", "render_spec", "board_poses"]

LOOK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "agent_look.json")
TOP_HALF = (0.8, 0.7)
_SPECS = {}


def available():
    return FS.available()


def make_look(exposure_factor=1.0):
    from .render_filament.backend import Look
    look = Look(name="factory-agent-cell", version="1")
    look.materials = [
        (None, "mat_alu", dict(roughness=0.38, metallic=1.0)),          # machined / anodised aluminium
        (None, "mat_steel", dict(roughness=0.32, metallic=1.0)),        # steel
        (None, "mat_dark", dict(roughness=0.5, metallic=0.0)),          # black cases, printed parts
        (None, "mat_rotor", dict(roughness=0.3, metallic=1.0)),         # the modules' output flanges
        (None, "mat_mark", dict(roughness=0.5, metallic=0.0)),          # the flanges' index ticks
        (None, "mat_riser", dict(roughness=0.4, metallic=1.0)),         # the aluminium riser blocks
        (None, "pl/*", dict(roughness=0.38, metallic=0.0)),             # the Pandas' painted shells
        (None, "pr/*", dict(roughness=0.38, metallic=0.0)),
        (None, "mat_bench", dict(roughness=1.0, metallic=0.0)),         # x the oak's roughness map
        (None, "bench_steel", dict(roughness=0.4, metallic=1.0)),
        (None, "bench_shelf", dict(roughness=0.55, metallic=1.0)),
        (None, "*_board__*", dict(roughness=0.8, metallic=0.0)),
        (None, "hand_plate*", dict(roughness=0.8, metallic=0.0)),
        (None, None, dict(roughness=0.6, metallic=0.0)),
    ]
    look.surface_material, look.surface_geom, look.surface_map_m = "mat_bench", "table_top", 1.83
    look.surface_albedo_gain = 1.0
    look.override({k: v for k, v in json.load(open(LOOK_FILE)).items() if not k.startswith("_")})
    oak = os.path.join(FS.render_dir(), "oak")
    look.surface_dir = oak if os.path.isdir(oak) else None
    ibl = os.path.join(FS.room_dir(), "ibl", "ibl.ktx")
    look.room_ibl_ktx = ibl if os.path.isfile(ibl) else None
    look.exposure_scale = float(look.exposure_scale) * float(exposure_factor)
    return look


def _frame(z, x):
    z = np.asarray(z, float) / np.linalg.norm(z)
    x = np.asarray(x, float) - z * float(np.dot(x, z))
    x /= np.linalg.norm(x)
    T = np.eye(4)
    T[:3, 0], T[:3, 1], T[:3, 2] = x, np.cross(z, x), z
    return T


def fixture_board_pos(server):
    """the fixture's datum board: on the bench behind the robot's footprint in the fixture, on the cell's +x side (away
    from the Pandas), `side_m` towards +y from the fixture's y (clear of the bench board): the centre of the plate's lower
    face, which lies on the bench"""
    from ..benchplan import robot_footprint_box
    fx = server.layout["fixture"]
    box = robot_footprint_box(server.kit, {"xy": [0.0, 0.0], "yaw_deg": fx["yaw_deg"]})
    f = FIXTURE_BOARD
    half = 0.5 * (f["cols"] * f["square_mm"] + 2 * f["margin_mm"]) * 1e-3
    return [box[1] + half + f["gap_m"] + fx["xy"][0], fx["xy"][1] + f["side_m"], 0.0]


def board_poses(server):
    """{name: (parent body name, T_in_parent, ref)} of the run's datum boards"""
    from ..episode import ROBOTS
    out = {}
    b = BENCH_BOARD
    T = _frame([0, 0, 1], [math.cos(math.radians(b["yaw_deg"])), math.sin(math.radians(b["yaw_deg"])), 0])
    T[:3, 3] = b["pos"]
    out["bench_board"] = ("world", T, board_ref("bench_board", b["cols"], b["rows"], b["square_mm"], thickness_mm=b["thickness_mm"]))
    f = FIXTURE_BOARD
    Tw = _frame([0, 0, 1], [0, 1, 0])
    Tw[:3, 3] = fixture_board_pos(server)
    out["fixture_board"] = ("world", Tw, board_ref("fixture_board", f["cols"], f["rows"], f["square_mm"], f["margin_mm"], f["thickness_mm"]))
    h = HAND_PLATE
    J = np.asarray(server.episode["hand_plate_jitter"], float)
    for api, pn in ROBOTS.items():
        ref = board_ref("hand_plate_" + api, h["cols"], h["rows"], h["square_mm"], h["margin_mm"], h["thickness_mm"])
        T = _frame(h["normal_in_hand"], h["cols_along_in_hand"])
        T[:3, 3] = np.asarray(h["pos_in_hand_m"], float)
        out["hand_plate_" + api] = (pn + "/hand", T @ J, ref)
    return out


def render_spec(server):
    """the render twin (no room): the physics spec's visual geoms (rebuilt without collision geoms), the workbench,
    the datum boards"""
    from ..cell import build_spec
    fa = server.fa
    kit = dict(fa.kit)
    kit["bodies"] = {bn: dict(bb, collision=[]) for bn, bb in fa.kit["bodies"].items()}
    spec, _pads = build_spec(kit, fa.panda_dir, fa.layout, fa.cfg)
    for g in list(spec.geoms):
        nm = g.name or ""
        if nm == "floor" or int(g.group) > 2:
            spec.delete(g)
    FS.TOP_HALF = TOP_HALF
    FS.workbench(spec)
    for name, (parent, T, ref) in board_poses(server).items():
        body = spec.worldbody if parent == "world" else [b for b in spec.bodies if b.name == parent][0]
        attach_ref(spec, body, ref, T)
    return spec


def depth_scene(key):
    return _SPECS[key].copy()


def open_session(server, filament=True):
    from .render.spec import SceneSpec
    key = "cell-run-%d-%d" % (id(server), int(server.ep_seed) & 0xFFFFFFFF)
    spec = render_spec(server)
    ph = server.cfg["photo"]
    content = [os.path.join(server.kit_dir, "meshes", "visual")]
    if filament:
        FS.room_geometry(spec, FS.room_dir())
        content.append(os.path.join(FS.room_dir(), "room.json"))
    _SPECS.clear()
    _SPECS[key] = spec
    if not filament:
        from .render.backends import get_backend
        from .render.spec import BackgroundSpec, HeadlightSpec, LightSpec
        be = get_backend("mujoco")
        L = server.episode["lights"]
        lc = server.episode["config"]["lights"]
        lights = []
        for k in ("key", "fill"):
            pos = np.asarray(lc[k]["pos"], float)
            d = np.asarray(lc[k]["target"], float) - pos
            d /= np.linalg.norm(d)
            lights.append(LightSpec(name="light_" + k, pos=pos.tolist(), dir=d.tolist(), diffuse=[L[k]] * 3, specular=[0.2 * L[k]] * 3,
                                    castshadow=(k == "key"), cutoff_deg=70.0, exponent=2.0))
        sc = SceneSpec(builder="mscell.view.agent_render:depth_scene", builder_args={"key": key}, content_files=content,
                       lights=lights, replace_lights=True, headlight=HeadlightSpec(ambient=[L["dome"]] * 3, diffuse=[0.08] * 3, specular=[0.02] * 3),
                       background=BackgroundSpec(rgb1=[0.78, 0.78, 0.79], rgb2=[0.42, 0.42, 0.43]), shadows=True,
                       shadowsize=int(ph.get("shadowsize", 2048)), lod=str(ph.get("lod", "full")), near_m=0.01)
        return be.open(sc)
    sc = SceneSpec(builder="mscell.view.agent_render:depth_scene", builder_args={"key": key}, content_files=content,
                   shadows=False, lod=str(ph.get("lod", "full")), near_m=0.01)
    be = FS.FilamentAgentBackend()
    f = float(server.episode["lights"]["key"]) / FS.NOMINAL_KEY
    return be.open_agent(server, sc, f, lambda _s: render_spec(server), make_look)
