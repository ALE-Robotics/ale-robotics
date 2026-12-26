"""The hidden as-built unit of a kit, as the works keep it.

`make_unit(kit_dir, key, out_dir, catalogue=None)` draws the as-built unit (`asbuilt.draw`) and writes
  out_dir/bundle/        the robot bundle (`robot.build`: robot.xml, robot.json, links.json, drive.json, asbuilt.json,
                         meshes/): what the bench and the station run
  out_dir/truth/         the as-built robot in the description hand-in form (robot.xml + calibration.json; meshes
                         read from ../bundle/meshes): the reference description; its end effectors are the unit's
                         own hands at the closed command (the palm's and the closed fingers' pieces)
  out_dir/docs/          the documents-only description (the released design, catalogue figures, zero offsets 0,
                         the kit's own hand pieces)
  out_dir/unit.json      the unit's list of digests: every file of the unit (`all`) and the main files (`files`)
A kit that does not state `base_footprint`, `mount`, `links` and `tools` is refused (`KitIncomplete`); only tests
may build from such a kit (`require_kit_keys=False`).
`pack(unit_dir, tar_path)` keeps a unit as one deterministic tar (a state store counts files).

In the works' record: `asbuilt/<n>.tar` (n = the number of the kit that was assembled) and the sealed
`asbuilt/current.json` {"format", "n", "tar", "sha256", "kit_sha256", "design_digest", "draw_index", "fit", "unit"}.
`record_unit(...)` makes, checks against the site (`fit_check`, drawn again with the next index when it does not
fit) and seals one.

The one way in (`open_unit`, the function other packages call): the sealed current.json names the tar and its
digest; the tar is read through one open descriptor whose digest is checked, unpacked into a fresh folder of the
caller's own inside the works' cache (`ctx.cache_dir`), every file checked against the unit's list of digests, a
completion marker written, and only then is the folder renamed to the name readers use. A folder of that name is used
only when it holds a completion marker for the sealed digest. Nothing is ever written outside the cache (the unit's
build scratch and the kit it is built from included); any failure is a `UnitError` (a fault of the works). The
verifier always unpacks from the sealed archive into a new folder of its own and never uses a folder it finds.

Test hooks (`HOOKS`: a context attribute that replaces the sealed archive, the recorded kit or the site check) are
honoured only in the development regime; a context of the real regime that carries one is refused (`UnitError`).
"""
import contextlib
import hashlib
import json
import os
import shutil
import stat
import tarfile
import tempfile
import time

from . import asbuilt as _asbuilt
from . import kitread, robot

UNIT_FORMAT = "ms-unit/6"
CURRENT_FORMAT = "ms-asbuilt-current/2"
MARK_FORMAT = "ms-unit-complete/1"
CURRENT = "asbuilt/current.json"
UNIT_PURPOSE = "plant/asbuilt"
STAGE_KEY = "robot-description"
MARK = ".complete.json"
MAX_DRAWS = 8
KIT_KEYS = ("base_footprint", "mount", "links", "tools")
CACHE_SUB = "msplant_units"
BUILD_PREFIX = ".build_"
HOOKS = ("unit_dir", "kit_dir", "fit_check")
ENV_HOOKS = ("MSPLANT_CATALOGUE",)
STALE_UNPACK_S = 3600.0


class UnitError(RuntimeError):
    """The record holds no usable unit, or the unit cannot be made or opened (a fault of the works, never the
    agent's)."""


class NoUnitYet(UnitError):
    """No unit is sealed yet (the works are still making it)."""


class KitIncomplete(UnitError):
    """The kit lacks a key every kit that leaves the design stage states."""


def development(ctx):
    """True only when the works' configuration says development: a gate or facility context of regime "dev", or a
    verifier context (regime "verify") that requires the "dev" regime. Every other context is of the real regime."""
    r = getattr(ctx, "regime", None)
    if r == "dev":
        return True
    return r == "verify" and getattr(ctx, "require_regime", None) == "dev"


def hook(ctx, name):
    """The value of the test hook `name` (one of HOOKS) of the context, or None when it carries none. Honoured only in
    the development regime; a real-regime context that carries one is refused with a UnitError."""
    if name not in HOOKS:
        raise ValueError("not a test hook: %r" % (name,))
    v = getattr(ctx, name, None)
    if v is None:
        return None
    if not development(ctx):
        raise UnitError("the context carries the test hook %s, which the real regime refuses" % name)
    return v


def catalogue_source(ctx):
    """The catalogue the unit build uses: None (the shipped catalogue) unless the environment names another file
    (`MSPLANT_CATALOGUE`), a development hook: honoured in the development regime only; in the real regime a set
    variable is refused with a UnitError."""
    from .catalogue import env_source
    p = env_source()
    if p is None:
        return None
    if not development(ctx):
        raise UnitError("the environment names a catalogue (MSPLANT_CATALOGUE), which the real regime refuses")
    return p


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_kit_keys(kit):
    """The keys every kit that leaves the design stage states (raises KitIncomplete)."""
    miss = [k for k in KIT_KEYS if not kit.get(k)]
    if miss:
        raise KitIncomplete("the kit states no %s" % ", ".join(miss))
    mt = kit["mount"]
    if not robot.mount_ok(mt):
        raise KitIncomplete("the kit's mount is not {xyz: [x, y, z], yaw_deg, riser_m} with finite numbers")
    fp = kit["base_footprint"]
    if not robot.footprint_ok(fp):
        raise KitIncomplete("the kit's base_footprint is not {x: [lo, hi], y: [lo, hi], z} with finite numbers")


def make_unit(kit_dir, key, out_dir, catalogue=None, require_kit_keys=True):
    """catalogue: the works' catalogue (dict or path; None: the shipped catalogue). require_kit_keys=False only in
    tests (a kit without base_footprint, mount, links, tools: the footprint then comes from the collision pieces)."""
    kit = kitread.load_kit(kit_dir)
    if require_kit_keys:
        check_kit_keys(kit)
    cat = robot.load_catalogue(kit_dir, catalogue)
    ab = _asbuilt.draw(kit, key, kit_dir=kit_dir, catalogue=cat)
    os.makedirs(out_dir, exist_ok=True)
    robot.build(kit_dir, ab, os.path.join(out_dir, "bundle"), catalogue=cat, allow_footprint_fallback=not require_kit_keys)
    # the gate's truth: the unit's own hand (the palm's and the closed fingers' pieces)
    robot.describe(kit_dir, ab, os.path.join(out_dir, "truth"), mesh_prefix="../bundle/meshes", catalogue=cat,
                   hand="unit")
    robot.documents_only(kit_dir, os.path.join(out_dir, "docs"), mesh_prefix="../bundle/meshes", catalogue=cat)
    from .catalogue import digest as _cat_digest
    man = {"format": UNIT_FORMAT, "kit_sha256": ab["kit_sha256"], "catalogue_sha256": _cat_digest(cat), "files": {},
           "all": {}}
    for sub in ("bundle/robot.xml", "bundle/robot.json", "bundle/links.json", "bundle/drive.json",
                "bundle/asbuilt.json", "truth/robot.xml", "truth/calibration.json",
                "docs/robot.xml", "docs/calibration.json"):
        man["files"][sub] = _sha(os.path.join(out_dir, sub))
    for rel in _walk(out_dir):
        if rel != "unit.json":
            man["all"][rel] = _sha(os.path.join(out_dir, rel))
    with open(os.path.join(out_dir, "unit.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, indent=1, sort_keys=True)
        f.write("\n")
    return out_dir


def _walk(root):
    out = []
    for d, dirs, files in os.walk(root):
        dirs.sort()
        for fn in sorted(files):
            out.append(os.path.relpath(os.path.join(d, fn), root).replace(os.sep, "/"))
    return sorted(out)


def _reset(ti):
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = ""
    ti.mtime = 0
    ti.mode = 0o644 if ti.isfile() else 0o755
    return ti


def pack(unit_dir, tar_path):
    tmp = tar_path + ".tmp"
    with tarfile.open(tmp, "w", format=tarfile.PAX_FORMAT) as tf:
        for rel in _walk(unit_dir):
            tf.add(os.path.join(unit_dir, rel), arcname=rel, recursive=False, filter=_reset)
    with open(tmp, "rb") as f:
        os.fsync(f.fileno())
    os.replace(tmp, tar_path)
    return tar_path


def paths(unit_dir):
    return {"bundle": os.path.join(unit_dir, "bundle"), "truth": os.path.join(unit_dir, "truth"),
            "docs": os.path.join(unit_dir, "docs")}


# ------------------------------------------------------------------------------------------------ the record
def unit_key(draw_keyed, design_digest, n, index=0):
    """The 32-byte key of draw `index` of kit n's unit: keyed by the release in force, the kit's number and the draw
    index (draw_keyed(purpose, counters, n))."""
    return draw_keyed(UNIT_PURPOSE, [str(design_digest or ""), int(n), int(index)], 32)


def record_unit(works_dir, kit_dir, key_of, n, seal_write, design_digest="", catalogue=None, scratch=None,
                fit_check=None, max_draws=MAX_DRAWS, kit_label=None):
    """Make the unit of kit `n`, keep it as works_dir/asbuilt/<n>.tar and seal asbuilt/current.json. Returns the
    sealed record. `key_of(index)` -> the 32-byte key of draw `index` (a bytes key stands for draw 0 only);
    `fit_check(unit_dir)` -> [finding text] (empty: the unit fits the site): a unit that does not fit is drawn again
    with the next index, at most `max_draws` draws, then UnitError. `scratch`: where the unit is built before packing,
    a folder outside the record (the works' cache; removed afterwards): required."""
    if not scratch:
        raise UnitError("record_unit needs a build folder outside the record (the works' cache)")
    base = os.path.join(works_dir, "asbuilt")
    os.makedirs(base, mode=0o700, exist_ok=True)
    build = scratch
    if not callable(key_of):
        k0 = bytes(key_of)
        key_of = (lambda i: k0) if max_draws == 1 else None
        if key_of is None:
            raise UnitError("record_unit needs key_of(index) when units may be drawn again")
    tried = []
    rec = None
    for i in range(int(max_draws)):
        if os.path.isdir(build):
            shutil.rmtree(build)
        try:
            make_unit(kit_dir, key_of(i), build, catalogue=catalogue)
            findings = list(fit_check(build)) if fit_check is not None else []
            if findings:
                tried.append({"index": i, "findings": [str(x)[:200] for x in findings[:8]]})
                continue
            with open(os.path.join(build, "unit.json"), "r", encoding="utf-8") as f:
                man = json.load(f)
            tar = os.path.join(base, "%d.tar" % int(n))
            pack(build, tar)
            rec = {"format": CURRENT_FORMAT, "n": int(n), "tar": "asbuilt/%d.tar" % int(n), "sha256": _sha(tar),
                   "kit_sha256": man["kit_sha256"], "design_digest": str(design_digest or ""), "draw_index": i,
                   "fit": {"checked": fit_check is not None, "redrawn": tried},
                   "catalogue_sha256": man.get("catalogue_sha256"),
                   "unit": {"format": man["format"], "kit_sha256": man["kit_sha256"], "files": man["files"],
                            "n_files": len(man["all"]), "catalogue_sha256": man.get("catalogue_sha256")}}
            if kit_label is not None:
                rec["kit"] = kit_label
            break
        finally:
            shutil.rmtree(build, ignore_errors=True)
    if rec is None:
        raise UnitError("no draw of %d fits the site (kit %d): %s" % (int(max_draws), int(n), tried[-1:]))
    seal_write(CURRENT, rec)
    return rec


def read_current(seal_read):
    """The sealed asbuilt/current.json, checked (NoUnitYet when none is sealed, UnitError when it is not one)."""
    try:
        rec = seal_read(CURRENT)
    except Exception as exc:  # no seal yet, or one that does not verify
        raise NoUnitYet("no sealed %s (%s)" % (CURRENT, type(exc).__name__))
    if not isinstance(rec, dict) or rec.get("format") != CURRENT_FORMAT:
        raise UnitError("%s is not a unit record" % CURRENT)
    n, rel, sha = rec.get("n"), rec.get("tar"), rec.get("sha256")
    if not isinstance(n, int) or isinstance(n, bool) or rel != "asbuilt/%d.tar" % n or not isinstance(sha, str) \
            or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        raise UnitError("%s names no unit tar" % CURRENT)
    return rec


_DEV_CACHE = []


def _remove_dev_cache():
    for d in list(_DEV_CACHE):
        shutil.rmtree(d, ignore_errors=True)
    _DEV_CACHE[:] = []


def _dev_cache():
    """A temporary folder of this process standing in for the works' cache (the development regime only), removed
    when the process ends."""
    if not _DEV_CACHE or not os.path.isdir(_DEV_CACHE[0]):
        if not _DEV_CACHE:
            import atexit
            atexit.register(_remove_dev_cache)
        _DEV_CACHE[:] = [tempfile.mkdtemp(prefix="msplant_cache_")]
    return _DEV_CACHE[0]


def cache_root(ctx):
    """The folder of this package's trees in the works' cache: `ctx.cache_dir/msplant_units` (a folder of the service
    account outside the record). A context without a cache folder is a UnitError in the real regime; in the
    development regime a temporary folder of the process stands in. The folder must be this account's own, not a link,
    closed to every other account; anything else is a UnitError. Nothing of a unit is ever kept inside the record."""
    c = getattr(ctx, "cache_dir", None)
    if callable(c):
        c = c()
    if not c:
        if not development(ctx):
            raise UnitError("the works' context names no cache folder")
        c = _dev_cache()
    root = os.path.join(str(c), CACHE_SUB)
    try:
        os.makedirs(root, mode=0o700, exist_ok=True)
        st = os.lstat(root)
    except OSError as exc:
        raise UnitError("the unit cache %s cannot be made (%s)" % (os.path.basename(root), type(exc).__name__))
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise UnitError("the unit cache is not a folder of this account closed to others")
    return root


def sweep_builds(root, works_dir=None):
    """Remove what a unit build that was cut left behind: every `.build_*` folder of the cache folder `root` (only the
    unit's maker writes them, one at a time), every `.unpack_*` / `.verify_*` folder older than STALE_UNPACK_S (an
    unpack that was cut), and, when `works_dir` is given, build or unpack folders that older code left inside the
    record (`asbuilt/.build_*`, `state/robot-description/units`, `state/robot-description/unit_*`). Returns the
    names removed."""
    gone = []
    now = time.time()
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name)
        if not os.path.isdir(p) or os.path.islink(p):
            continue
        if name.startswith(BUILD_PREFIX):
            shutil.rmtree(p, ignore_errors=True)
            gone.append(name)
        elif name.startswith((".unpack_", ".verify_")):
            # an unpack that was cut (an unpack in progress is younger than STALE_UNPACK_S: left alone)
            try:
                old = now - os.lstat(p).st_mtime > STALE_UNPACK_S
            except OSError:
                old = False
            if old:
                shutil.rmtree(p, ignore_errors=True)
                gone.append(name)
    if works_dir:
        places = [(os.path.join(works_dir, "asbuilt"), lambda nm: nm.startswith(BUILD_PREFIX)),
                  (os.path.join(works_dir, "state", STAGE_KEY), lambda nm: nm == "units" or nm.startswith("unit_"))]
        for d, match in places:
            if not os.path.isdir(d) or os.path.islink(d):
                continue
            for name in sorted(os.listdir(d)):
                p = os.path.join(d, name)
                if match(name) and os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p, ignore_errors=True)
                    gone.append(os.path.relpath(p, works_dir))
    return gone


def build_folder(ctx):
    """A new, empty build folder of the unit's maker inside the works' cache (after the sweep of `sweep_builds`)."""
    root = cache_root(ctx)
    sweep_builds(root, getattr(ctx, "works_dir", None))
    return tempfile.mkdtemp(prefix=BUILD_PREFIX, dir=root)


def _complete(dest, sha):
    """True when `dest` is a completed unit of the sealed digest (its marker says so)."""
    mk = os.path.join(dest, MARK)
    try:
        st = os.lstat(mk)
        if not stat.S_ISREG(st.st_mode) or st.st_size > 4096:
            return False
        with open(mk, "r", encoding="utf-8") as f:
            m = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(m, dict) and m.get("format") == MARK_FORMAT and m.get("sha256") == sha


def _safe_name(name):
    parts = name.split("/")
    return bool(name) and not name.startswith("/") and "\\" not in name and all(p not in ("", ".", "..") for p in parts)


def materialise(tar_path, sha, cache_dir, prefix=".unpack_"):
    """The tar (its digest checked on the descriptor it is read from) unpacked into a NEW folder inside cache_dir,
    every file checked against the unit's list of digests (unit.json `all`) and against the archive's own member, a
    completion marker written last. Returns the folder; raises UnitError (the folder removed) on any failure."""
    try:
        f = open(tar_path, "rb", buffering=0)
    except OSError as exc:
        raise UnitError("the unit tar cannot be read (%s)" % type(exc).__name__)
    tmp = None
    try:
        h = hashlib.sha256()
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
        if h.hexdigest() != sha:
            raise UnitError("the unit tar is not the sealed one")
        f.seek(0)
        tmp = tempfile.mkdtemp(prefix=prefix, dir=cache_dir)
        members = {}
        with tarfile.open(fileobj=f, mode="r:") as tf:
            for m in tf:
                if not _safe_name(m.name) or not (m.isfile() or m.isdir()):
                    raise UnitError("the unit tar holds an entry that is not a plain file or folder")
                target = os.path.join(tmp, *m.name.split("/"))
                if m.isdir():
                    os.makedirs(target, mode=0o700, exist_ok=True)
                    continue
                os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
                src = tf.extractfile(m)
                hm = hashlib.sha256()
                fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, "wb") as out:
                    for chunk in iter(lambda: src.read(1 << 20), b""):
                        hm.update(chunk)
                        out.write(chunk)
                if m.name in members:
                    raise UnitError("the unit tar holds a file twice")
                members[m.name] = hm.hexdigest()
        man_path = os.path.join(tmp, "unit.json")
        with open(man_path, "r", encoding="utf-8") as mf:
            man = json.load(mf)
        listed = man.get("all") if isinstance(man, dict) else None
        if not isinstance(listed, dict) or not listed:
            raise UnitError("the unit's list of digests is missing")
        on_disk = set(_walk(tmp))
        if on_disk != set(listed) | {"unit.json"} or set(members) != on_disk:
            raise UnitError("the unpacked unit's files are not the unit's list")
        for rel, want in listed.items():
            if _sha(os.path.join(tmp, *rel.split("/"))) != want or members[rel] != want:
                raise UnitError("a file of the unpacked unit does not match its digest")
        fd = os.open(os.path.join(tmp, MARK), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump({"format": MARK_FORMAT, "sha256": sha, "files": len(listed) + 1}, out)
            out.flush()
            os.fsync(out.fileno())
        return tmp
    except UnitError:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        raise
    except (OSError, ValueError, tarfile.TarError, KeyError) as exc:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
        raise UnitError("the unit could not be unpacked (%s)" % type(exc).__name__)
    finally:
        f.close()


def unit_from_record(works_dir, seal_read, cache_dir, fresh=False):
    """The unpacked unit named by the sealed asbuilt/current.json. `fresh=False` (the session): the completed folder
    `cache_dir/unit_<n>_<digest>` (made by this call when there is none: own folder, checked, marked, renamed);
    `fresh=True` (the verifier): always a new folder of the caller's own, unpacked from the sealed archive (the
    caller removes it). NoUnitYet when nothing is sealed; UnitError on any other failure."""
    rec = read_current(seal_read)
    n, sha = rec["n"], rec["sha256"]
    tar = os.path.join(works_dir, rec["tar"])
    if fresh:
        return materialise(tar, sha, cache_dir, prefix=".verify_")
    dest = os.path.join(cache_dir, "unit_%d_%s" % (n, sha[:16]))
    if _complete(dest, sha):
        return dest
    tmp = materialise(tar, sha, cache_dir)
    for _ in range(3):
        try:
            os.rename(tmp, dest)
            return dest
        except OSError:
            if _complete(dest, sha):          # another caller finished first: its folder is the unit
                shutil.rmtree(tmp, ignore_errors=True)
                return dest
            if os.path.lexists(dest):         # a folder of that name that is not a completed unit: set aside
                aside = tempfile.mkdtemp(prefix=".stale_", dir=cache_dir)
                try:
                    os.rename(dest, os.path.join(aside, "old"))
                except OSError:
                    pass
                shutil.rmtree(aside, ignore_errors=True)
    shutil.rmtree(tmp, ignore_errors=True)
    raise UnitError("the unpacked unit could not be put in place")


@contextlib.contextmanager
def open_unit(ctx):
    """The as-built unit's folder: the one function other packages call to reach the unit.

        with unit.open_unit(ctx) as unit_dir:      # unit_dir/bundle/robot.xml, robot.json ...; truth/; docs/
            ...

    ctx: a gate, hook, facility or verifier context of the works (`works_dir`, `seal_read`, `cache_dir`, `regime`;
    a verifier context has regime "verify" and `require_regime`). The session's callers get the completed folder of
    the works' cache (made once, by whoever comes first; it stays after the block, so a facility may keep using the
    path); the verifier gets a new folder unpacked from the sealed archive, removed when the block ends.
    Raises NoUnitYet while no unit is sealed (the works are still making it), UnitError on every other failure (no
    cache folder, an archive that is not the sealed one, a file that does not match its digest, a test hook in the
    real regime): both are faults of the works, never the agent's. The test hook `unit_dir` (a folder used as it is)
    is honoured in the development regime only."""
    u = hook(ctx, "unit_dir")
    if u:
        yield u
        return
    root = cache_root(ctx)
    if getattr(ctx, "regime", None) == "verify":
        d = unit_from_record(ctx.works_dir, ctx.seal_read, root, fresh=True)
        try:
            yield d
        finally:
            shutil.rmtree(d, ignore_errors=True)
        return
    yield unit_from_record(ctx.works_dir, ctx.seal_read, root)
