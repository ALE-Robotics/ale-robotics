"""Gate 03 (assembly) as a plugin of the works service.

The stage is charged by kits: the works charge an attempt when a kit of the released design is made (on the release,
or by `order_kit`, or as the replacement of a void kit). `on_kit(ctx)` makes kit n (n = ctx.attempt) of the release
in force: it reads the sealed release pointer `kit/release.json` (written by the design review on its pass), checks
that the release's archive is the one it names and that it restores to a kit the cell loads with a bench plan that
fits it (`servable`), draws kit n's run key and writes the sealed kit record `kit/kit_<n>.json` (`release.py`). It
computes nothing the design review computed (the bench plan comes with the release). A missing or inconsistent release is a fault of the works (the hook raises).
The cell facility (`facility.py`, socket `cell.sock`) serves the kit that record names and reports the gate at the
run's end. Items (`inspection.ITEMS`): `mate.NN` per mate in the kit's build order, `safety`, `run`. q = 1.0 on a
pass. The agent learns pass or fail and the failed items' ids.
"""
import hashlib
import os
import time

from .inspection import ITEMS
from .release import (KIT_RECORD_FORMAT, PLAN_FILE, RELEASE_POINTER, RUN_PURPOSE, ReleaseError, check_release_pointer,
                      extract_tar, file_sha256, kit_record_path, load_plan, read_release_tree, tar_names)

__all__ = ["GATE", "FACILITY", "on_kit", "start", "make_kit_record", "servable"]

# the gate runs no parser child (child_entries: an empty list): it reads no file of the agent. `on_kit` runs in the
# works' own process because it reads only what the works made (the sealed release pointer and the archive the
# design review kept) and writes only the works' record; the facility serves the kit from those files.
GATE = {"stage": 3, "key": "assembly", "items": list(ITEMS), "child_entries": []}
from .facility import FACILITY, start  # noqa: E402,F401  (the facility plugin is the same module pair)

NOTE = """Kit %d of your released design is on the assembly bench.

The base unit stands in the fixture; every loose unit rests on the bench. Connect to the cell (cell.sock), call
start, and build the robot with the two Pandas. Nothing reports a fastening while you work. When the run ends (your
finish, the end of its simulated time or the end of the session) the works inspect it as it stands: every mate
fastened at its design position and no safety event is a pass. A kit that does not pass is scrapped; order_kit on the
works' socket makes another one (a new bench layout) while kits are left. The practice cell (practice.sock) runs
practice kits of the same release without costing a kit. The cell's manual and its calls: given/assembly/manual.md
and given/assembly/api.md.
"""
# the run's ends that the kit's note names (inspection.RUN_ENDS, in its order), in the note's words
NOTE_ENDS = {"finish": "your\nfinish", "sim_cap": "the end of its simulated time", "session_end": "the end of the session"}


def make_kit_record(rel, n, works_dir, run_key, base=None):
    """kit n's record from the release pointer `rel` (checked) and kit n's run key bytes; the check tree is unpacked
    in a private folder in `base` (the works' cache)"""
    probs = check_release_pointer(rel)
    if probs:
        raise ReleaseError("the release pointer is not well formed: %s" % ", ".join(probs))
    tar = os.path.join(works_dir, *rel["tar"].split("/"))
    if not os.path.isfile(tar):
        raise ReleaseError("the release's archive %s is missing" % rel["tar"])
    if file_sha256(tar) != rel["tar_sha256"]:
        raise ReleaseError("the release's archive %s does not match the pointer's digest" % rel["tar"])
    names = set(tar_names(tar))
    has_kit = "kit/kit.json" in names or "kit.json" in names
    has_plan = PLAN_FILE in names
    if not (has_kit and has_plan):
        raise ReleaseError("the release's archive holds %s%s" % ("no kit" if not has_kit else "", " no bench plan" if not has_plan else ""))
    kit_sha = servable(tar, rel["tar_sha256"], base=base)
    return {"format": KIT_RECORD_FORMAT, "n": int(n), "release_attempt": int(rel["attempt"]),
            "release_sha256": rel["release_sha256"], "tar": rel["tar"], "tar_sha256": rel["tar_sha256"], "kit_sha256": kit_sha,
            "from_store": bool(rel.get("from_store", False)), "draws": {"run": RUN_PURPOSE},
            "run_key_sha256": hashlib.sha256(bytes(run_key)).hexdigest(),
            "made_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


def servable(tar, tar_sha256, base=None):
    """the kit's digest when the archive restores to a kit the cell loads and a plan that fits it (else ReleaseError);
    unpacked in a private folder (0700, a random name) in `base`, removed afterwards"""
    import shutil
    import tempfile
    from .benchplan import kit_digest
    from .kitdata import KitError, base_unit, load_kit
    if not (isinstance(base, str) and os.path.isdir(base)):
        raise ReleaseError("the works gave the cell no folder of its own")
    tmp = tempfile.mkdtemp(prefix="mscell-check-", dir=base)
    try:
        root = extract_tar(tar, os.path.join(tmp, "tree"), expect_sha256=tar_sha256)
        kd, pp = read_release_tree(root)
        try:
            kit = load_kit(kd)
            base_unit(kit)
        except KitError as e:
            raise ReleaseError("the release's kit does not load: %s" % e)
        dg = kit_digest(kd)
        load_plan(pp, kit, kit_sha256=dg)
        return dg
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def on_kit(ctx):
    n = int(ctx.attempt)
    rel = ctx.seal_read(RELEASE_POINTER)
    from .facility import work_base
    rec = make_kit_record(rel, n, ctx.works_dir, ctx.draw(RUN_PURPOSE, 8), base=work_base(ctx))
    ctx.seal_write(kit_record_path(n), rec)
    return {"deliver": {"kit-%d/README.txt" % n: NOTE % n},
            "private": {"kit": n, "release_attempt": rec["release_attempt"], "release_sha256": rec["release_sha256"],
                        "tar_sha256": rec["tar_sha256"], "from_store": rec["from_store"]}}
