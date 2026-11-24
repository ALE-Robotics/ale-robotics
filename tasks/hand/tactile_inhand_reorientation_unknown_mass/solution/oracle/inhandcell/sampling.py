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
    # Sliver supports (a narrow strip or edge) are excluded too unless the
    # shape rolls on a continuous symmetry axis: for a finite-symmetry body
    # a strong COM offset on a strip is a slow tip waiting to happen.
    def _start_ok(c):
        if c["frequency"] < 0.05:
            return False
        rot = quat.to_matrix(np.asarray(c["quat"], dtype=float))
        pts = catalog.surface_points(shape) @ rot.T
        lowest = pts[:, 2].min()
        supp = pts[pts[:, 2] < lowest + 0.002, :2]
        if len(supp) < 3:
            return sym["type"] == "axis"
        min_width = np.ptp(supp, axis=0).min()
        return min_width >= config["spawn"]["min_support_width_m"] or \
            sym["type"] == "axis"
    start_classes = [c if _start_ok(c) else dict(c, frequency=0.0)
                     for c in classes]
    if not any(c["frequency"] for c in start_classes):
        start_classes = [c if c["frequency"] >= 0.05 else dict(c, frequency=0.0)
                         for c in classes]
        if not any(c["frequency"] for c in start_classes):
            start_classes = classes
    com = np.asarray(props["com"])
    start_quat = start_xy = None
    best_score, best, start_class = -np.inf, None, None
    margin = config["spawn"]["support_margin_m"]
    # Cycle every start class (first draw weighted) until a strictly-safe
    # pose appears; keep the best seen in any class.
    valid = [i for i, c in enumerate(start_classes) if c["frequency"] > 0.0]
    first = _draw_rest(seed, "start-class", start_classes)
    if first not in valid:
        first = valid[0]
    for attempt in range(len(valid)):
        cls_draw = valid[(valid.index(first) + attempt) % len(valid)]
        for draw in range(60):
            yaw = uniform(seed, "start-yaw", attempt * 60 + draw, 0, 2 * np.pi)
            cand_q = quat.mul(quat.from_axis_angle([0, 0, 1], yaw),
                              np.asarray(classes[cls_draw]["quat"], float))
            if sym["type"] == "axis":
                cand_q = _hang_com(cand_q, sym["axis"], com)
            elif shape == "mug" and abs(
                    quat.rotate(cand_q, [0, 0, 1.0])[2]) < 0.5:
                # The cup axis is horizontal and the barrel is not circular:
                # roll about the cup axis so the COM sits over the actual
                # contact strip, never higher than the hang-down pose.
                cand_q = _hang_to_support(
                    shape, scale, cand_q, [0, 0, 1.0], com)
            cand_xy = _draw_xy(seed, 2 * (attempt * 60 + draw), config)
            score = _fit_score(shape, scale, cand_q, com, cand_xy, config,
                           allow_sliver=sym["type"] == "axis")
            if score is not None and score > best_score:
                best_score, best, start_class = \
                    score, (cand_q, cand_xy), cls_draw
            if score is not None and score >= margin * 2:
                # Good enough to stop early: deep inside the support polygon.
                best_score, best, start_class = \
                    score, (cand_q, cand_xy), cls_draw
                start_quat, start_xy = best
                break
        if start_quat is not None:
            break
    if start_quat is None:
        # Take the most stable candidate seen across all attempts.
        if best is None:
            # No candidate fit at all: take the class with the broadest
            # nominal support patch rather than a random one.
            def _width(c):
                r0 = quat.to_matrix(np.asarray(c["quat"], dtype=float))
                sp = catalog.surface_points(shape) @ r0.T
                sup = sp[sp[:, 2] < sp[:, 2].min() + 0.002, :2]
                return np.ptp(sup, axis=0).min() if len(sup) >= 3 else 0.0
            cls_draw = max(range(len(classes)), key=lambda i: _width(classes[i]))
            cand_q = quat.mul(
                quat.from_axis_angle(
                    [0, 0, 1], uniform(seed, "start-yaw", 0, 0, 2 * np.pi)),
                np.asarray(classes[cls_draw]["quat"], float))
            if sym["type"] == "axis":
                cand_q = _hang_com(cand_q, sym["axis"], com)
            elif shape == "mug" and abs(
                    quat.rotate(cand_q, [0, 0, 1.0])[2]) < 0.5:
                cand_q = _hang_to_support(
                    shape, scale, cand_q, [0, 0, 1.0], com)
            best = (cand_q, np.array(config["spawn"]["xy"]))
            start_class = cls_draw
        start_quat, start_xy = best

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


def _draw_xy(seed, draw, config):
    """Uniform point over the union of the palm's flat rectangles."""
    rects = config["spawn"]["palm_flat_rects"]
    areas = [(r["x"][1] - r["x"][0]) * (r["y"][1] - r["y"][0]) for r in rects]
    r = uniform(seed, "start-rect", draw, 0, sum(areas))
    acc, rect = 0.0, rects[-1]
    for a, cand in zip(areas, rects):
        acc += a
        if r <= acc:
            rect = cand
            break
    return np.array([
        uniform(seed, "start-off", 2 * draw, *rect["x"]),
        uniform(seed, "start-off", 2 * draw + 1, *rect["y"])])


def _union_clearance(points, rects):
    """Distance of the most exposed point to the union of rectangles: a point
    counts as inside when it lies inside any one rect."""
    best = np.full(len(points), -np.inf)
    for r in rects:
        d = np.minimum(np.minimum(points[:, 0] - r["x"][0], r["x"][1] - points[:, 0]),
                       np.minimum(points[:, 1] - r["y"][0], r["y"][1] - points[:, 1]))
        best = np.maximum(best, d)
    return float(best.min())


def _fit_score(shape, scale, orientation, com, xy, config, allow_sliver=False):
    """Stability margin (metres) of a candidate start pose, or None if the
    support patch leaves the palm's flat region (a union of rectangles).
    Positive margin = the COM projects that far inside the support polygon
    (or onto the supporting segment for a line contact)."""
    from scipy.spatial import ConvexHull
    margin = config["spawn"]["palm_margin_m"]
    rot = quat.to_matrix(np.asarray(orientation, dtype=float))
    pts = scale * catalog.surface_points(shape) @ rot.T
    lowest = pts[:, 2].min()
    support = pts[pts[:, 2] < lowest + 0.002, :2] + np.asarray(xy)
    if len(support) < 3:
        return None
    if not allow_sliver and np.ptp(support, axis=0).min() < \
            config["spawn"]["min_support_width_m"]:
        return None
    clearance = _union_clearance(support, config["spawn"]["palm_flat_rects"])
    if clearance < margin:
        return None
    com_xy = (rot @ (scale * com))[:2] + np.asarray(xy)
    edge = config["spawn"].get("support_margin_m", 0.002)
    try:
        hull = ConvexHull(support)
    except Exception:
        # Degenerate support (a line, e.g. a cylinder on its side): the COM
        # must project near the supporting segment and within its extent.
        d2 = ((support[:, None, :] - support[None, :, :]) ** 2).sum(-1)
        i, j = np.unravel_index(np.argmax(d2), d2.shape)
        a, b = support[i], support[j]
        ab = b - a
        tt = (com_xy - a) @ ab / (ab @ ab)
        perp = float(np.linalg.norm(
            com_xy - (a + np.clip(tt, 0.0, 1.0) * ab)))
        beyond = -min(tt, 1.0 - tt) * float(np.sqrt(ab @ ab))
        return min(edge - perp, edge + beyond)
    depth = min(-(n @ com_xy + o)
                for n, o in zip(hull.equations[:, :2], hull.equations[:, 2]))
    return float(depth)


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


def _hang_to_support(shape, scale, orientation, axis_obj, com):
    """_hang_com, then refine: roll about `axis_obj` within +-90 deg of the
    hang-down pose until the COM's horizontal projection is as close as
    possible to the centroid of the support patch (the mug's barrel contact
    is a strip that need not sit under the geometric axis)."""
    q = _hang_com(orientation, axis_obj, com)
    a_obj = np.asarray(axis_obj, dtype=float)
    com = np.asarray(com, dtype=float)
    for _ in range(2):
        rot = quat.to_matrix(q)
        a_w = rot @ a_obj
        if abs(a_w[2]) > 0.7:
            return q
        pts = scale * catalog.surface_points(shape) @ rot.T
        lowest = pts[:, 2].min()
        supp_xy = pts[pts[:, 2] < lowest + 0.002, :2].mean(0)
        c_w = rot @ com
        if np.linalg.norm(c_w[:2] - supp_xy) < 5e-4:
            return q
        best_phi, best_cost, z0 = 0.0, np.inf, c_w[2]
        for phi in np.linspace(-np.pi / 2, np.pi / 2, 181):
            cw2 = quat.rotate(quat.mul(quat.from_axis_angle(a_w, phi), q), com)
            if cw2[2] > z0 + 0.001:
                continue
            cost = float(np.linalg.norm(cw2[:2] - supp_xy))
            if cost < best_cost:
                best_cost, best_phi = cost, phi
        if best_phi == 0.0:
            return q
        q = quat.mul(quat.from_axis_angle(a_w, best_phi), q)
    return q
