"""How a kit travels from the design release to the assembly cell: the release tree, its archive, the bench plan.

A design release that passes the design review is kept by the works as one archive `kit/release_<a>.tar` in the
record, with the sealed pointer `kit/release.json`:

    {"attempt": a, "release_sha256": "<the release's snapshot digest>", "tar": "kit/release_<a>.tar",
     "tar_sha256": "<the archive's sha256>", "from_store": false}

The archive holds the release tree (`write_release_tree` lays it out):

    kit/               the kit (ms-kit/1: kit.json, meshes/, parts/, ...), as the works compiled it or as stocked
    bench_plan.json    the works' bench plan of that kit (ms-bench-plan/1, or a registered plan of a stocked kit)

`read_release_tree(root)` finds the two in a restored archive. The plan never sits inside the kit's folder: an
archive whose kit files are at its root (the kit's own folder kept as it is) is refused, with or without a plan beside
`kit.json`, because the kit's folder is what the works deliver to the agent and the bench plan is the works' alone.
The assembly stage makes kit n of the release in force (`gate03.on_kit`): it writes the sealed `kit/kit_<n>.json`

    {"format": "ms-kit-record/1", "n": n, "release_attempt": a, "release_sha256": ..., "tar": ..., "tar_sha256": ...,
     "from_store": bool, "draws": {"run": "cell/run"}, "run_key_sha256": "<sha256 of the run key's bytes>"}

and the cell serves exactly that kit with that plan (`facility.py`). Everything here is the works' own code on
works-made files; the loaders are strict all the same (no NaN, no infinity, a depth cap, the plan checked against its
kit).
"""
import hashlib
import json
import math
import os
import shutil
import tarfile

__all__ = ["RELEASE_POINTER", "KIT_RECORD_FORMAT", "PLAN_FILE", "KIT_SUBDIR", "RUN_PURPOSE", "ReleaseError",
           "strict_loads", "strict_load_file", "write_release_tree", "keep_release", "read_release_tree", "tar_names", "extract_tar",
           "file_sha256", "validate_plan", "load_plan", "kit_record_path", "check_release_pointer"]

RELEASE_POINTER = "kit/release.json"
KIT_RECORD_FORMAT = "ms-kit-record/1"
PLAN_FILE = "bench_plan.json"
KIT_SUBDIR = "kit"
RUN_PURPOSE = "cell/run"
MAX_DEPTH = 64
MAX_JSON_BYTES = 64 << 20


class ReleaseError(ValueError):
    """A release, an archive or a bench plan that is not what the works made (a fault of the works, never the
    agent's)."""


def _finite_float(s):
    v = float(s)
    if not math.isfinite(v):
        raise ValueError("a number that is not finite: %s" % s[:40])
    return v


def _no_constant(s):
    raise ValueError("a non-finite number (%s)" % s)


def _depth(v, limit):
    stack = [(v, 1)]
    while stack:
        x, d = stack.pop()
        if d > limit:
            raise ValueError("nesting deeper than %d" % limit)
        if isinstance(x, dict):
            stack.extend((y, d + 1) for y in x.values())
        elif isinstance(x, list):
            stack.extend((y, d + 1) for y in x)


def strict_loads(data, max_depth=MAX_DEPTH):
    """JSON with finite numbers only (NaN, Infinity and overflowing literals refused), nesting capped"""
    if isinstance(data, (bytes, bytearray)):
        data = bytes(data).decode("utf-8")
    v = json.loads(data, parse_float=_finite_float, parse_constant=_no_constant)
    _depth(v, max_depth)
    return v


def strict_load_file(path, max_bytes=MAX_JSON_BYTES, max_depth=MAX_DEPTH):
    with open(path, "rb") as fh:
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("%s is larger than %d bytes" % (os.path.basename(path), max_bytes))
    return strict_loads(data, max_depth)


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def kit_record_path(n):
    return "kit/kit_%d.json" % int(n)


def write_release_tree(kit_dir, plan, out_dir, report=None):
    """the release tree in `out_dir` (a new folder): `kit/` (a copy of the kit's files) and `bench_plan.json`; the
    caller keeps it as one archive (the works' `keep_tree(out_dir, "kit/release_<a>.tar")`). Returns
    {"kit_sha256", "plan_sha256"}."""
    from .benchplan import kit_digest
    if os.path.exists(out_dir) and os.listdir(out_dir):
        raise ReleaseError("the release tree's folder is not empty")
    os.makedirs(out_dir, exist_ok=True)
    kd = os.path.join(out_dir, KIT_SUBDIR)
    shutil.copytree(kit_dir, kd)
    p = dict(plan)
    p.setdefault("kit_sha256", kit_digest(kd))
    data = json.dumps(p, sort_keys=True, allow_nan=False, indent=1) + "\n"
    with open(os.path.join(out_dir, PLAN_FILE), "w") as fh:
        fh.write(data)
    if report is not None:
        with open(os.path.join(out_dir, "bench_plan_report.json"), "w") as fh:
            fh.write(json.dumps(report, sort_keys=True, allow_nan=False, default=str) + "\n")
    return {"kit_sha256": p["kit_sha256"], "plan_sha256": hashlib.sha256(data.encode()).hexdigest()}


def _plan_named(kit_dir):
    """the files below a kit's folder whose names are the bench plan's or its report's"""
    out = []
    for root, _d, files in os.walk(kit_dir):
        for f in files:
            if f in (PLAN_FILE, "bench_plan_report.json"):
                out.append(os.path.relpath(os.path.join(root, f), kit_dir))
    return sorted(out)


def keep_release(ctx, kit_dir, plan, release_sha256, from_store=False, report=None):
    """the design review's pass path in one call: the release tree of `kit_dir` and `plan` (`write_release_tree`, in a
    private folder of the works' cache, else of the stage's state folder, removed afterwards) kept as
    `kit/release_<a>.tar` (`ctx.keep_tree`, a = ctx.attempt) and the sealed pointer `kit/release.json`
    (`ctx.seal_write`); returns the pointer. `release_sha256`: the release's digest (64 hex digits). Before anything is
    kept: a kit folder that holds a file named as the bench plan (or its report) is refused, the kit's tables must load
    (`kitdata.load_kit`: at least one mate) and the plan must fit its kit (`validate_plan`). The tree is read back as
    the cell reads it (`read_release_tree`) before it is kept, and the kept archive is restored (`ctx.restore_tree`,
    where the works give it) and read back again, its kit's digest and its plan's bytes equal to what was written,
    before the pointer is sealed. The kit's files the agent is given are delivered from `kit_dir` by the caller, never
    from the tree. Raises ReleaseError (nothing sealed) when any of these fails."""
    import tempfile
    from .benchplan import kit_digest
    from .kitdata import KitError
    from .kitdata import load_kit as load_table
    a = int(ctx.attempt)
    bad = _plan_named(kit_dir)
    if bad:
        raise ReleaseError("the kit's folder holds a bench plan (%s): the plan is the works' own and never sits among the "
                           "kit's files" % ", ".join(bad))
    try:
        kit = load_table(kit_dir)
    except KitError as e:
        raise ReleaseError("the kit does not load: %s" % e)
    probs = validate_plan(plan, kit)
    if probs:
        raise ReleaseError("the bench plan does not fit its kit: %s" % "; ".join(probs[:5]))
    base = getattr(ctx, "cache_dir", None)
    if not (isinstance(base, str) and os.path.isdir(base)):
        base = getattr(ctx, "state_dir", None)
    if not (isinstance(base, str) and os.path.isdir(base)):
        raise ReleaseError("the works gave no folder for the release tree")
    tmp = tempfile.mkdtemp(prefix="release-", dir=base)
    rel = "kit/release_%d.tar" % a
    try:
        tree = os.path.join(tmp, "tree")
        dg = write_release_tree(kit_dir, plan, tree, report=report)
        kd, pp = read_release_tree(tree)
        if kit_digest(kd) != dg["kit_sha256"] or file_sha256(pp) != dg["plan_sha256"]:
            raise ReleaseError("the release tree does not read back as written")
        sha = ctx.keep_tree(tree, rel)
        restore = getattr(ctx, "restore_tree", None)
        if callable(restore):
            back = os.path.join(tmp, "back")
            restore(rel, back)
            kd2, pp2 = read_release_tree(back)
            if kit_digest(kd2) != dg["kit_sha256"] or file_sha256(pp2) != dg["plan_sha256"]:
                raise ReleaseError("the kept release does not read back as written")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ptr = {"attempt": a, "release_sha256": str(release_sha256), "tar": rel, "tar_sha256": sha, "from_store": bool(from_store)}
    probs = check_release_pointer(ptr)
    if probs:
        raise ReleaseError("the release pointer is not well formed: %s" % ", ".join(probs))
    ctx.seal_write(RELEASE_POINTER, ptr)
    return ptr


def read_release_tree(root):
    """(kit_dir, plan_path) of a restored release tree (`kit/` and `bench_plan.json` beside it); raises ReleaseError
    when it holds no kit or no plan, when the kit's files sit at the archive's root (the kit's own folder: the form in
    which a plan would sit among the files the agent is given), or when the kit's folder holds a bench plan"""
    kd = os.path.join(root, KIT_SUBDIR)
    if os.path.isfile(os.path.join(kd, "kit.json")):
        pp = os.path.join(root, PLAN_FILE)
        if not os.path.isfile(pp):
            raise ReleaseError("the release holds no bench plan (%s)" % PLAN_FILE)
        if os.path.exists(os.path.join(kd, PLAN_FILE)) or os.path.exists(os.path.join(kd, "bench_plan_report.json")):
            raise ReleaseError("the release's kit folder holds a bench plan (the plan is the works' own: it sits beside kit/)")
        return kd, pp
    if os.path.isfile(os.path.join(root, "kit.json")):
        raise ReleaseError("the release's kit files sit at the archive's root; the works keep a release as kit/ with "
                           "%s beside it (write_release_tree)" % PLAN_FILE)
    raise ReleaseError("the release holds no kit (kit/kit.json)")


def tar_names(tar_path):
    """the member names of an archive (regular files only)"""
    with tarfile.open(tar_path) as tf:
        return [m.name for m in tf.getmembers() if m.isfile()]


def _safe_member(m):
    parts = m.name.split("/")
    return ((m.isfile() or m.isdir()) and not m.name.startswith("/") and ".." not in parts and "" not in parts[:-1]
            and not any(p.startswith("\\") for p in parts))


def extract_tar(tar_path, dest, expect_sha256=None):
    """the archive's regular files and folders (no links, no absolute or upward paths) into the new folder `dest`;
    the archive's sha256 checked first when `expect_sha256` is given"""
    if expect_sha256 is not None and file_sha256(tar_path) != expect_sha256:
        raise ReleaseError("the archive %s does not match its recorded digest" % os.path.basename(tar_path))
    os.makedirs(dest, mode=0o700, exist_ok=True)
    with tarfile.open(tar_path) as tf:
        members = [m for m in tf.getmembers() if _safe_member(m)]
        for m in members:
            target = os.path.join(dest, *m.name.split("/"))
            if m.isdir():
                os.makedirs(target, mode=0o700, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
            src = tf.extractfile(m)
            with open(target, "wb") as fh:
                shutil.copyfileobj(src, fh)
    return dest


def check_release_pointer(rel):
    """the problems of a release pointer (kit/release.json)"""
    probs = []
    if not isinstance(rel, dict):
        return ["the release pointer is not an object"]
    a = rel.get("attempt")
    if not isinstance(a, int) or isinstance(a, bool) or a < 1:
        probs.append("attempt")
    for k in ("release_sha256", "tar_sha256"):
        v = rel.get(k)
        if not isinstance(v, str) or len(v) != 64 or any(c not in "0123456789abcdef" for c in v):
            probs.append(k)
    t = rel.get("tar")
    if not isinstance(t, str) or not t.startswith("kit/") or not t.endswith(".tar") or ".." in t.split("/") or "\\" in t:
        probs.append("tar")
    if not isinstance(rel.get("from_store", False), bool):
        probs.append("from_store")
    return probs


# ---------------------------------------------------------------------------------------------- the bench plan
def _com_at(rest, com):
    """the centre of mass `com` (the body's frame) at the rest [position, quaternion w x y z]; None without one"""
    if not _vec(com, 3):
        return None
    w, x, y, z = (float(a) for a in rest[1])
    n = math.sqrt(w * w + x * x + y * y + z * z) or 1.0
    w, x, y, z = w / n, x / n, y / n, z / n
    cx, cy, cz = (float(a) for a in com)
    px = (1 - 2 * (y * y + z * z)) * cx + 2 * (x * y - w * z) * cy + 2 * (x * z + w * y) * cz
    py = 2 * (x * y + w * z) * cx + (1 - 2 * (x * x + z * z)) * cy + 2 * (y * z - w * x) * cz
    return [float(rest[0][0]) + px, float(rest[0][1]) + py]


def _vec(v, n):
    return isinstance(v, list) and len(v) == n and all(isinstance(x, (int, float)) and not isinstance(x, bool)
                                                         and math.isfinite(float(x)) for x in v)


def validate_plan(plan, kit, bench_xy=(1.6, 1.4)):
    """the problems of a bench plan for this kit: every loose unit has a rest (position on the bench, a unit
    quaternion), every riser a pose and a span, every keep-out a finite box; other keys pass as they are"""
    probs = []
    if not isinstance(plan, dict):
        return ["the plan is not an object"]
    rest = plan.get("rest")
    if not isinstance(rest, dict):
        return ["the plan has no rest table"]
    loose = list(kit.get("loose") or [])
    missing = [u for u in loose if u not in rest]
    extra = [u for u in rest if u not in loose]
    if missing:
        probs.append("no rest for %s" % ", ".join(missing[:5]))
    if extra:
        probs.append("rests of units the kit does not hold: %s" % ", ".join(sorted(extra)[:5]))
    hx, hy = bench_xy[0] / 2 + 0.05, bench_xy[1] / 2 + 0.05
    for u, v in rest.items():
        if not (isinstance(v, list) and len(v) >= 2 and _vec(v[0], 3) and _vec(v[1], 4)):
            probs.append("rest of %s: [position, quaternion]" % u)
            continue
        # the unit's origin may lie off its pieces (a long link's origin at one end): the rest is on the bench when its
        # origin or its centre of mass is (the bench planner keeps the unit's footprint inside the bench)
        c = _com_at(v, ((kit.get("bodies") or {}).get(u) or {}).get("com_m"))
        if (abs(v[0][0]) > hx or abs(v[0][1]) > hy) and (c is None or abs(c[0]) > hx or abs(c[1]) > hy) \
                or not -0.2 < v[0][2] < 0.6:
            probs.append("rest of %s off the bench" % u)
        if abs(math.sqrt(sum(x * x for x in v[1])) - 1.0) > 1e-3:
            probs.append("rest of %s: not a unit quaternion" % u)
    risers = plan.get("risers", {})
    if not isinstance(risers, dict):
        probs.append("risers is not a table")
        risers = {}
    for n, v in risers.items():
        if not (isinstance(n, str) and n.startswith("riser_") and isinstance(v, list) and len(v) >= 2 and _vec(v[0], 3) and _vec(v[1], 4)):
            probs.append("riser %s: [position, quaternion, span]" % n)
            continue
        if len(v) > 2 and not (_vec([v[2]], 1) and 0.0 < float(v[2]) < 1.0):
            probs.append("riser %s: span" % n)
        if abs(v[0][0]) > hx or abs(v[0][1]) > hy:
            probs.append("riser %s off the bench" % n)
    keep = plan.get("keepouts")
    if keep is not None:
        if not isinstance(keep, list) or not all(_vec(k, 4) and k[0] < k[1] and k[2] < k[3] for k in keep):
            probs.append("keepouts: boxes [x0, x1, y0, y1]")
    return probs


def load_plan(path, kit, kit_sha256=None):
    """the bench plan at `path` (strict JSON, checked against the kit; a plan that names a kit digest must name this
    kit's); raises ReleaseError"""
    try:
        plan = strict_load_file(path)
    except (OSError, ValueError) as e:
        raise ReleaseError("the bench plan does not load: %s" % str(e)[:200])
    probs = validate_plan(plan, kit)
    if kit_sha256 is not None and isinstance(plan, dict) and plan.get("kit_sha256") not in (None, kit_sha256):
        probs.append("the plan is of another kit")
    if probs:
        raise ReleaseError("the bench plan does not fit its kit: %s" % "; ".join(probs[:6]))
    return plan
