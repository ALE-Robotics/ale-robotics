#!/usr/bin/env python3
"""Private warehouse selection. Importing this file never draws a candidate."""
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path

STAGE = Path(__file__).resolve().parents[1]
AXES = ("first_distance_m", "turn_magnitude_deg", "last_distance_m")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def encode(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def geometry(layout):
    x = json.loads(encode(layout))
    x.pop("phases")
    for name in ("fork", "tail"):
        if x[name]:
            x[name].pop("rgb")
    return digest(encode(x))


def store(v, job):
    course, robot, obstacle, phase, service, tail, rack, left, right = job
    layout = v.make_layout(obstacle, course.first_m, service=service, tail=tail,
                           phase_seed=phase, rack_seed=rack, left_rack=left, right_rack=right)
    data = asdict(layout)
    return dict(course=asdict(course), seeds=[robot, obstacle, phase, rack], service=service,
                tail=tail, left=left, right=right, layout=data, geometry=geometry(data))


def job_from(record):
    from navigation_io import Course
    robot, obstacle, phase, rack = record["seeds"]
    return (Course(**record["course"]), robot, obstacle, phase, record["service"],
            record["tail"], rack, record["left"], record["right"])


def world(record):
    from sonic_loco.obstacles import Fork, Gate, Layout
    from sonic_loco.racks import Rack, RackPair
    x = json.loads(encode(record["layout"]))
    check(geometry(x) == record["geometry"], "geometry hash")
    for name, cls in (("fork", Fork), ("tail", Gate)):
        if x[name]:
            x[name]["rgb"] = tuple(x[name]["rgb"])
            x[name] = cls(**x[name])
    x["phases"] = tuple(x["phases"])
    pair = x["racks"]
    for key in ("left", "right"):
        pair[key] = Rack(**pair[key])
    x["racks"] = RackPair(**pair)
    return Layout(**x)


def cell(course, cfg):
    values = (course.first_m, abs(course.turn_deg), course.last_m)
    indices = []
    for value, key in zip(values, AXES):
        lo, hi = cfg[key]
        i = math.floor(8 * (value - lo) / (hi - lo))
        check(0 <= i < 8, "value outside strata")
        indices.append(i)
    return indices


def generate(v, entropy, exclusions):
    cfg = load(STAGE / "grader_config.json")
    rng = v.seed_rng(entropy=int(entropy, 16))
    first = v.schedule(rng, cfg)
    second = []
    for course, _, _, _, service, tail, _, left, right in first:
        values = []
        for i, key in zip(cell(course, cfg), AXES):
            lo, hi = cfg[key]
            values.append(lo + (hi - lo) * (i + rng.random()) / 8)
        values[1] = math.copysign(values[1], course.turn_deg)
        other = v.Course(*values)
        check(cell(course, cfg) == cell(other, cfg), "reserve octile")
        second.append((other, *rng.seeds(3, bits=64), service, tail, rng.seed(bits=64), left, right))
    seen = set(exclusions["seeds"])
    shapes = set(exclusions["geometry"])
    rows = []
    for job in first + second:
        row = store(v, job)
        for seed in row["seeds"]:
            check(seed >= 2**32 and seed not in seen, "excluded or repeated seed")
            seen.add(seed)
        check(row["geometry"] not in shapes, "excluded or repeated geometry")
        shapes.add(row["geometry"])
        check(encode(asdict(world(row))) == encode(row["layout"]), "layout round trip")
        fork = world(row).fork
        values = [fork.forward_m, *fork.corridor(-1), *fork.corridor(1)]
        check(all(math.isfinite(x) for x in values), "invalid fork")
        signatures = exclusions["partial_fork_micrometres_by_sha256"]
        check(digest(encode(values)) not in signatures, "prior fork")
        rounded = [round(x * 1_000_000) for x in values]
        for previous in signatures.values():
            near = all(abs(a - b) <= 1 for a, b in zip(rounded, previous, strict=True))
            check(not near, "possible prior fork geometry")
        rows.append(row)
    check(len(rows) == 32, "expected two full panels")
    return rows
