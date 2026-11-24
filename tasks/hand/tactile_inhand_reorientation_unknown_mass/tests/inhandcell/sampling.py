"""Deterministic per-episode sampling from one 64-bit seed via keyed hashing."""

import hashlib
from dataclasses import dataclass, field

import numpy as np

from . import catalog, massprops, quat


def keyed(seed, field_name, draw=0):
    """uint64 in [0, 2**64) from blake2b(seed || field || draw)."""
    h = hashlib.blake2b(digest_size=8)
    h.update(int(seed).to_bytes(8, "little"))
    h.update(field_name.encode())
    h.update(draw.to_bytes(4, "little"))
    return int.from_bytes(h.digest(), "little")


def uniform(seed, field_name, draw=0, lo=0.0, hi=1.0):
    return lo + (hi - lo) * keyed(seed, field_name, draw) / 2**64


def uniforms(seed, field_name, n, lo=0.0, hi=1.0):
    return np.array([uniform(seed, field_name, i, lo, hi) for i in range(n)])


def unit_vector(seed, field_name, draw=0):
    z = uniform(seed, field_name, draw, -1.0, 1.0)
    t = uniform(seed, field_name, draw, 0.0, 2 * np.pi) + 2 * np.pi * draw
    r = np.sqrt(max(0.0, 1 - z * z))
    return np.array([r * np.cos(t), r * np.sin(t), z])


def noise_generator(seed):
    return np.random.default_rng(keyed(seed, "sensor-noise"))


@dataclass(frozen=True)
class Episode:
    seed: int
    shape: str
    scale: float
    mass_kg: float
    com: tuple
    fullinertia: tuple
    friction: tuple
    start_quat: tuple
    start_xy: tuple
    start_rest_class: int
    targets: tuple
    target_rest_classes: tuple
    weight_center: tuple
    com_offset_achieved: float

    def to_json(self):
        return self.__dict__.copy()


@dataclass(frozen=True)
class HandNuisance:
    encoder_offset: tuple
    gain_scale: tuple
    dead_taxels: tuple
    taxel_bias: tuple

    def to_json(self):
        return self.__dict__.copy()


def hand_nuisance(seed):
    return HandNuisance(
        encoder_offset=tuple(uniforms(seed, "enc", 16, -0.03, 0.03)),
        gain_scale=tuple(uniforms(seed, "gain", 16, 0.85, 1.15)),
        dead_taxels=tuple(sorted(_pick_dead(seed))),
        taxel_bias=tuple(uniforms(seed, "bias", 4, -0.05, 0.05)),
    )


def _pick_dead(seed):
    out, draw = set(), 0
    while len(out) < 3:
        out.add(keyed(seed, "dead", draw) % 64)
        draw += 1
    return out


def _draw_rest(seed, field_name, classes, draw=0):
    r = uniform(seed, field_name, draw)
    acc = 0.0
    for i, c in enumerate(classes):
        acc += c["frequency"]
        if r <= acc:
            return i
    return len(classes) - 1


def episode_from_seed(seed, config, forced_shape=None):
    shapes = catalog.SHAPES
    shape = forced_shape or shapes[keyed(seed, "shape") % len(shapes)]
    entry = catalog.shape_entry(shape)
    classes = entry["rest_classes"]
    scale = uniform(seed, "scale", 0, *config["scale"])
    mass = uniform(seed, "mass", 0, *config["mass"]["total_kg"])
    direction = unit_vector(seed, "com-dir")
    offset_frac = uniform(seed, "com-frac", 0, *config["mass"]["com_offset_fraction"])
    mc = config["mass"]
    props = massprops.distribute(
        shape, mass, mc["shell_fraction"], mc["fill_fraction"], mc["weight_fraction"],
        direction, offset_frac, mc["voxel_m"], mc["shell_depth_m"], mc["weight_radius_m"])
    fr = config["friction"]
    friction = (uniform(seed, "fr-s", 0, *fr["sliding"]),
                uniform(seed, "fr-t", 0, *fr["torsional_m"]),
                uniform(seed, "fr-r", 0, *fr["rolling_m"]))

    sym = entry["symmetry"]
    # Rare classes (< 5%) are drop-test noise: never start from them.
    start_classes = [c if c["frequency"] >= 0.05 else dict(c, frequency=0.0)
                     for c in classes]
    if not any(c["frequency"] for c in start_classes):
        start_classes = classes
    radius = config["spawn"]["offset_radius_m"]
    com = np.asarray(props["com"])
    start_class = _draw_rest(seed, "start-class", start_classes)
    start_quat = start_xy = None
    for draw in range(300):
        yaw = uniform(seed, "start-yaw", draw, 0, 2 * np.pi)
        cand_q = quat.mul(quat.from_axis_angle([0, 0, 1], yaw),
                          np.asarray(classes[start_class]["quat"], float))
        if sym["type"] == "axis":
            cand_q = _hang_com(cand_q, sym["axis"], com)
        elif shape == "mug" and abs(quat.rotate(cand_q, [0, 0, 1.0])[2]) < 0.5:
            # The cup axis is horizontal: roll the mug about it so the hidden
            # weight hangs at the bottom (same equilibrium trick; the handle
            # makes it finite-symmetry but the roll is still free).
            cand_q = _hang_com(cand_q, [0, 0, 1.0], com)
        rho = radius * np.sqrt(uniform(seed, "start-off", 2 * draw))
        theta = uniform(seed, "start-off", 2 * draw + 1, 0, 2 * np.pi)
        cand_xy = np.array([config["spawn"]["xy"][0] + rho * np.cos(theta),
                            config["spawn"]["xy"][1] + rho * np.sin(theta)])
        if _fits_palm(shape, scale, cand_q, com, cand_xy, config):
            start_quat, start_xy = cand_q, cand_xy
            break
    if start_quat is None:
        start_class = _draw_rest(seed, "start-class", start_classes)
        start_quat = quat.mul(
            quat.from_axis_angle([0, 0, 1], uniform(seed, "start-yaw", 0, 0, 2 * np.pi)),
            np.asarray(classes[start_class]["quat"], float))
        start_xy = np.array(config["spawn"]["xy"])

    targets, target_classes = [], []
    n_targets = config["targets"]
    min_start = config["min_target_from_start_rad"]
    min_first = np.radians(config["min_target1_from_start_deg"])
    min_prev = np.radians(config["min_target_from_prev_deg"])
    need_flip = len(classes) > 1
    draw = 0
    while len(targets) < n_targets:
        k = len(targets)
        cls = _draw_rest(seed, f"target{k}-class", classes, draw)
        yaw = uniform(seed, f"target{k}-yaw", draw, 0, 2 * np.pi)
        draw += 1
        cand = quat.mul(quat.from_axis_angle([0, 0, 1], yaw),
                        np.asarray(classes[cls]["quat"], float))
        if quat.sym_error(cand, start_quat, sym) < min_start:
            continue
        if k == 0 and quat.sym_error(cand, start_quat, sym) < np.radians(60.0):
            continue
        if k > 0 and quat.sym_error(cand, targets[-1], sym) < min_prev:
            continue
        targets.append(tuple(cand.tolist()))
        target_classes.append(cls)
    # Guarantee a rest-class flip somewhere if the shape has >1 class.
    if need_flip and all(c == target_classes[0] for c in target_classes):
        others = [i for i in range(len(classes)) if i != target_classes[-1]]
        flip_cls = others[keyed(seed, "flip-class") % len(others)]
        yaw = uniform(seed, "flip-yaw", 0, 0, 2 * np.pi)
        cand = quat.mul(quat.from_axis_angle([0, 0, 1], yaw),
                        np.asarray(classes[flip_cls]["quat"], float))
        if (quat.sym_error(cand, targets[-1], sym) >= min_prev
                and quat.sym_error(cand, start_quat, sym) >= min_start):
            targets[-1] = tuple(cand.tolist())
            target_classes[-1] = flip_cls

    return Episode(
        seed=seed, shape=shape, scale=scale, mass_kg=mass,
        com=tuple(props["com"]), fullinertia=tuple(props["fullinertia"]),
        friction=friction, start_quat=tuple(start_quat.tolist()),
        start_xy=tuple(start_xy), start_rest_class=start_class,
        targets=tuple(targets), target_rest_classes=tuple(target_classes),
        weight_center=tuple(props["weight_center"]),
        com_offset_achieved=props["com_offset_achieved_fraction"],
    )


def _fits_palm(shape, scale, orientation, com, xy, config):
    """The object's contact patch and its COM projection must sit inside the
    flat palm region (world-xy rect), with a margin."""
    rect = config["spawn"]["palm_flat_rect"]
    margin = config["spawn"]["palm_margin_m"]
    rot = quat.to_matrix(np.asarray(orientation, dtype=float))
    pts = scale * catalog.surface_points(shape) @ rot.T
    lowest = pts[:, 2].min()
    support = pts[pts[:, 2] < lowest + 0.002, :2] + np.asarray(xy)
    if not (np.all(support[:, 0] > rect["x"][0] + margin)
            and np.all(support[:, 0] < rect["x"][1] - margin)
            and np.all(support[:, 1] > rect["y"][0] + margin)
            and np.all(support[:, 1] < rect["y"][1] - margin)):
        return False
    com_xy = (rot @ (scale * com))[:2] + np.asarray(xy)
    return (rect["x"][0] + margin < com_xy[0] < rect["x"][1] - margin
            and rect["y"][0] + margin < com_xy[1] < rect["y"][1] - margin)


def _hang_com(orientation, axis_obj, com):
    """Roll an axisymmetric object about its own symmetry axis (invisible to
    sym_error) so the COM's off-axis component points straight down: the start
    pose is then a rolling equilibrium."""
    q0 = np.asarray(orientation, dtype=float)
    a_w = quat.rotate(q0, np.asarray(axis_obj, dtype=float))
    c_w = quat.rotate(q0, np.asarray(com, dtype=float))
    p = c_w - (c_w @ a_w) * a_w
    if np.linalg.norm(p) < 1e-9:
        return q0
    down = -np.array([0.0, 0.0, 1.0])
    d = down - (down @ a_w) * a_w
    if np.linalg.norm(d) < 1e-9:
        return q0
    d /= np.linalg.norm(d)
    p /= np.linalg.norm(p)
    phi = np.arctan2(np.cross(p, d) @ a_w, p @ d)
    roll_world = quat.to_matrix(quat.from_axis_angle(a_w, phi))
    return quat.from_matrix(roll_world @ quat.to_matrix(q0))
