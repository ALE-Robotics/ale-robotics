"""Gate 02 (hardware-design), the works' plugin: the design review (design_review.review) in the works' confined child
under the standard's review limits; on a pass the works keep the release for the assembly cell and deliver the kit.

On a pass:
  1. the kit the child wrote (`{out}/kit`) is checked (`check_kit_files`); the bench plan the child's cell rules made
     (`{out}/bench_plan.json`) is checked against the kit;
  2. when the works keep a stock kit for this release (their store, by the works' own digest of the frozen hand-in,
     `gateside.frozen_digest`: never a digest the child reports; a context without it is a fault of the works), the
     stock kit and its registered plan are taken instead;
  3. the release tree (the kit and its bench plan, `mscell.release.keep_release`) is kept as `kit/release_<a>.tar`
     and the sealed pointer `kit/release.json` is written (`attempt`, `release_sha256`, `tar`, `tar_sha256`,
     `from_store`): what the cell reads when it makes a kit;
  4. the kit's files (and only they: never the plan) are delivered under `kit/`.
Pass or fail, the review's public report `review_report.json` is delivered: the CPU and wall seconds of the review's
process as the works measured them, its CPU limit and wall guard, the findings listed whole, and the assembly notes
(one row a loose unit; `cellrules.NOTE_KEYS`) or the words that they are not available.

The child's end is the works' word (ChildResult.outcome): `limit` is the finding `review.limits` naming the limit,
`works` a fault of the works (WorksFault). A failure of another package's code inside the review, an unreadable model
folder of the works, a damaged store entry or a seal that cannot be read are faults of the works too.
"""
import hashlib
import os
import tarfile

from . import gateside
from . import gateutil
from . import standard as stdmod
from .design_review import review  # noqa: F401  (the review itself, as the checker runs it)
from .gateside import WorksFault  # noqa: F401  (the fault the gate raises)

_STD = stdmod.load_standard()
_LIM = _STD["review"]["review02"]
GATE = {"stage": 2, "key": "hardware-design", "items": list(gateutil.RULES02), "required": ["design.json"],
        "timeout_s": int(_LIM["gate_timeout_s"]), "child_wall_s": int(_LIM["guard_wall_s"]),
        "child_entries": gateside.child_entries(), "child_imports": list(gateside.CHILD_IMPORTS),
        "child_data": list(gateside.CHILD_DATA_02), "child_limits": gateside.child_limits(_LIM)}
PLAN_FILE = "bench_plan.json"


def _via_child(ctx):
    """the review in the works' confined child -> (checked answer, the child's result folder or None, ChildResult)"""
    bom = gateside.read_bom(ctx)
    hdr = gateside.header(ctx, bom=bom)
    out, res = gateside.review_child(ctx, "review02", ["{in}", "{out}"], _LIM, hdr, gateutil.RULES02, gateutil.rule02,
                                     "the release")
    if not out.get("stopped") and not out.get("cell_checked"):
        raise WorksFault("the design review ran without the assembly cell's rules (the works' asset %s, the cell arm's "
                         "model, is not configured for the review's child)" % gateside.ARM_MODEL_ASSET)
    od = None
    if out["passed"]:
        od = getattr(res, "out_dir", None)
        if not od or not os.path.isfile(os.path.join(od, "kit", "kit.json")):
            raise WorksFault("the design review passed but its child left no kit")
        if not os.path.isfile(os.path.join(od, PLAN_FILE)):
            raise WorksFault("the design review passed but its child left no bench plan")
        gateside.hex64(out.get("design_sha256"), "the release digest the review reported")
    return out, od, res


def no_links(root, what):
    """WorksFault when `root` or anything below it (a folder or a file, kit.json and links.json included) is a link:
    the worker reads and delivers only regular files the child wrote"""
    if os.path.islink(root) or not os.path.isdir(root):
        raise WorksFault("%s is not a folder of its own" % what)
    for dp, dn, fn in os.walk(root, followlinks=False):
        for n in list(dn) + list(fn):
            p = os.path.join(dp, n)
            if os.path.islink(p):
                raise WorksFault("%s holds a link: %s" % (what, os.path.relpath(p, root)))
            if n in fn and not os.path.isfile(p):
                raise WorksFault("%s holds a file that is not regular: %s" % (what, os.path.relpath(p, root)))


def _read_regular(path, max_bytes):
    """a regular file's bytes, opened without following a link"""
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as fh:
        data = fh.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("larger than %d bytes" % max_bytes)
    return data


def check_kit_files(kit_dir, canonical=True):
    """the worker's check of a kit a child wrote: no link anywhere in it (kit.json and links.json included, as its
    meshes), kit.json strict JSON that validates, links.json strict JSON, every mesh file in the works' canonical form
    (no mesh parser runs in the worker); -> the kit dict, or raises WorksFault. A stock kit of the works' store (made
    when the task was built) is checked without the canonical form."""
    from . import geometry as G
    from . import kitschema
    no_links(kit_dir, "the compiled kit")
    cap_bytes = int(_STD["kit_files"]["max_bytes"])
    try:
        kit = gateutil.strict_loads(_read_regular(os.path.join(kit_dir, "kit.json"), cap_bytes), max_depth=48)
        gateutil.strict_loads(_read_regular(os.path.join(kit_dir, "links.json"), cap_bytes), max_depth=48)
    except (ValueError, OSError, RecursionError) as e:
        raise WorksFault("the compiled kit.json or links.json is not strict JSON: %s" % e)
    kit["dir"] = kit_dir
    probs = kitschema.validate_kit(kit)
    if probs:
        raise WorksFault("the compiled kit does not validate: %s" % "; ".join(probs[:5]))
    files = kit_files(kit_dir)
    cap = _STD["kit_files"]["max_files"]
    if len(files) > cap:
        raise WorksFault("the kit holds %d files (the standard's cap %d)" % (len(files), cap))
    for rel in files if canonical else []:
        if rel.endswith(".stl"):
            why = G.check_canonical_stl(os.path.join(kit_dir, rel))
            if why:
                raise WorksFault("the compiled kit's %s is not in canonical form: %s" % (rel, why))
        elif rel not in ("kit.json", "links.json"):
            raise WorksFault("the compiled kit holds an unexpected file %s" % rel)
    return kit


def kit_files(kit_dir):
    """the kit's files the agent receives (every file of the kit: kit.json, links.json, looks, collision pieces, parts)"""
    out = []
    for root, _d, files in os.walk(kit_dir):
        for f in sorted(files):
            p = os.path.join(root, f)
            out.append(os.path.relpath(p, kit_dir).replace(os.sep, "/"))
    return sorted(out)


def tar_kit(kit_dir, dest):
    """a folder as one tar (fixed order, no owners or times), for contexts without the works' keep_tree (tests)"""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".tmp"
    with tarfile.open(tmp, "w") as tf:
        for rel in kit_files(kit_dir):
            p = os.path.join(kit_dir, rel)
            ti = tarfile.TarInfo(rel)
            ti.size = os.path.getsize(p)
            ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname, ti.mode = 0, 0, 0, "", "", 0o644
            with open(p, "rb") as fh:
                tf.addfile(ti, fh)
    with open(tmp, "rb") as fh:
        os.fsync(fh.fileno())
    os.replace(tmp, dest)
    h = hashlib.sha256()
    with open(dest, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_plan(path, kit_dir):
    """a bench plan the works made or registered, checked against its kit (strict JSON; mscell.release.load_plan)"""
    from mscell import release as crel
    if os.path.islink(path) or not os.path.isfile(path):
        raise WorksFault("the bench plan of the release is not a regular file")
    try:
        kit = gateutil.strict_loads(open(os.path.join(kit_dir, "kit.json"), "rb").read(), max_depth=48)
        return crel.load_plan(path, kit)
    except Exception as e:  # noqa: BLE001 - a plan of the works that does not fit its kit is the works' fault
        raise WorksFault("the bench plan of the release cannot be used: %s: %s" % (type(e).__name__, str(e)[:300]))


def _report_extra(out):
    """the design review's part of its public report: the failed findings, each whole, and the assembly notes"""
    from .cellrules import NOTES_ABSENT, public_notes
    failed = [{"id": str(r.get("id")), "public": str(r.get("public"))} for r in (out.get("raw_failed") or [])
              if isinstance(r, dict)][:200]
    cell = out.get("cell") if isinstance(out.get("cell"), dict) else {}
    notes = public_notes(cell.get("notes"))
    return {"findings": failed, "assembly_notes": notes if notes is not None else NOTES_ABSENT}


def run_gate(ctx):
    # the works' digest of the frozen hand-in is needed for the store's choice: without it the review is not run
    frozen = gateside.frozen_digest(ctx)
    out, od, res = _via_child(ctx)
    result = {"passed": bool(out["passed"]), "q": float(out["q"]), "items": out["items"], "deliver": {}, "private": {}}
    notes = [n for n in (out.get("notes") or []) if isinstance(n, str)][:200]
    if notes:
        result["deliver"]["review_notes.txt"] = "\n".join(notes) + "\n"
    result["deliver"][gateside.REPORT_FILE] = gateside.review_report(res, _LIM, _report_extra(out))
    if not result["passed"]:
        result["private"] = {"cpu_s": out.get("cpu_s"), "vm_peak_bytes": out.get("vm_peak_bytes"), "numeric": out.get("numeric")}
        return result
    from mscell import release as crel
    kit_dir = os.path.join(od, "kit")
    check_kit_files(kit_dir)
    plan = _load_plan(os.path.join(od, PLAN_FILE), kit_dir)
    # whether the store holds this release is decided by the works' own digest of the frozen hand-in (computed from the
    # bytes the works froze); the digest the child reports is kept as information only
    design_sha = frozen
    source = "compiled"
    from .build_store import stock_kit
    try:
        store_kd, store_rec = stock_kit(getattr(ctx, "hidden_dir", None), frozen)
    except ValueError as e:
        raise WorksFault(str(e))
    if store_kd is not None:
        check_kit_files(store_kd, canonical=False)
        plan = _load_plan(os.path.join(os.path.dirname(store_kd), PLAN_FILE), store_kd)
        kit_dir, source = store_kd, "stock"
    try:
        ptr = crel.keep_release(ctx, kit_dir, plan, design_sha, from_store=(source == "stock"))
    except crel.ReleaseError as e:
        raise WorksFault("the release could not be kept: %s" % e)
    for f in kit_files(kit_dir):
        result["deliver"]["kit/" + f] = {"file": os.path.join(kit_dir, f)}
    with open(os.path.join(kit_dir, "kit.json"), "rb") as fh:
        kit_json_sha = hashlib.sha256(fh.read()).hexdigest()
    result["private"] = {"kit_tar": ptr["tar"], "kit_tar_sha256": ptr["tar_sha256"], "release_pointer": ptr,
                         "kit_json_sha256": kit_json_sha, "kit_source": source,
                         "compiled_kit_json_sha256": out.get("kit_sha256"), "design_sha256": design_sha,
                         "frozen_sha256": frozen, "child_design_sha256": out.get("design_sha256"),
                         "plan_units": len(plan.get("rest") or {}), "seconds": out.get("seconds"), "cpu_s": out.get("cpu_s"),
                         "vm_peak_bytes": out.get("vm_peak_bytes"), "numeric": out.get("numeric")}
    return result


def recompute(vctx):
    out, _od, _res = _via_child(vctx)
    return {"passed": bool(out["passed"]), "q": float(out["q"]), "items": out["items"]}
