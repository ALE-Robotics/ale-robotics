"""The design review (gate 02): a design release against the build standard; on a pass the compiled kit (`ms-kit/1`).

    review(release_dir, kit_out_dir, bom=None) -> {"passed", "q", "items", "notes", "kit_dir", "design_sha256", ...}

The works run this function in their confined child under the standard's review limits (the worker reads only the
child's answer and the files it wrote, and checks both before anything is kept or delivered); the engineer's checker
runs the same function. The works' review gives it the assembly cell's rules (`cell_rules`, a callable of the works'
own that judges the bench plan, rule B10 and the jig check with the cell's simulator); then the answer holds the cell's
bench plan of the kit (`bench_plan`), which the works keep for the cell and never deliver. Without it (the checker)
the three cell rules are stated as rules this run does not judge.
"""
import hashlib
import json
import os
import time

from . import catalogue as catmod
from . import checks02
from . import compile as cmp
from . import design as dmod
from . import gateutil
from . import sizing
from . import standard as stdmod



def _release_items(problems):
    raw = []
    for p in problems:
        head = p.split(":", 1)[0]
        iid = head if head.startswith("release.") else "release"
        raw.append({"id": iid, "ok": False, "public": p})
    return raw


def review(release_dir, kit_out_dir, bom=None, catalogue=None, standard=None, urs=None, coacd_cache=None, cell_rules=None):
    cat = catalogue or catmod.load_catalogue()
    std = standard or stdmod.load_standard()
    urs = urs or sizing.load_urs()
    t0 = time.time()
    try:
        rep = cmp.compile_release(release_dir, kit_out_dir, cat, std, coacd_cache=coacd_cache)
    except dmod.ReleaseError as e:
        items = gateutil.aggregate(_release_items(e.problems), gateutil.rule02, gateutil.RULES02)
        return {"passed": False, "q": 0.0, "items": items, "notes": [], "kit_dir": None, "seconds": time.time() - t0,
                "stopped": True}
    rep["kit"]["dir"] = kit_out_dir
    design = gateutil.load_json_file(os.path.join(release_dir, "design.json"), max_bytes=std["solids"]["max_design_json_bytes"])
    raw, notes, data = checks02.check_compiled(rep, std, cat, urs, design, bom=bom, cell_rules=cell_rules)
    raw.insert(0, {"id": "release", "ok": True, "public": "design.json and its files are well formed (%d bodies, %d modules)"
                   % (len(design["bodies"]), len(design["modules"]))})
    raw.insert(1, {"id": "release.names", "ok": True, "public": "names from the standard's character set, unique"})
    raw.insert(2, {"id": "release.excludes", "ok": True, "public": "%d declared exclusions, each inside one rigid link"
                   % len(design.get("excludes") or [])})
    items = gateutil.aggregate(raw, gateutil.rule02, gateutil.RULES02)
    passed = all(i["ok"] for i in items)
    with open(os.path.join(kit_out_dir, "kit.json"), "rb") as fh:
        kit_sha = hashlib.sha256(fh.read()).hexdigest()
    cell_data = dict(data.get("cell") or {})
    plan = cell_data.pop("plan", None)
    out = {"passed": passed, "q": 1.0 if passed else 0.0, "items": items, "notes": notes, "kit_dir": kit_out_dir,
           "design_sha256": rep["design_sha256"], "kit_sha256": kit_sha, "seconds": time.time() - t0,
           "cell_checked": cell_rules is not None, "cell": cell_data,
           "kit_files": rep.get("kit_files"), "raw_failed": [r for r in raw if not r["ok"]][:200]}
    if plan is not None:
        out["bench_plan"] = json.loads(json.dumps(plan))
    return out
