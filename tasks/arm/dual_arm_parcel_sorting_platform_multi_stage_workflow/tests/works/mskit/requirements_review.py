"""The requirements review (gate 01): `requirements.json`, `bom.json` and `sketch.json` against the station's
requirement specification, by the published procedure (sizing.py). Every finding with its numbers.

    review(handin_dir) -> {"passed", "q", "items", "bom", "poses"}

The works run this function in their confined child; the engineer's checker runs the same function.
"""
import os

from . import catalogue as catmod
from . import gateutil
from . import handin01
from . import sizing
from . import standard as stdmod


def review(handin_dir, catalogue=None, standard=None, urs=None):
    cat = catalogue or catmod.load_catalogue()
    std = standard or stdmod.load_standard()
    urs = urs or sizing.load_urs()
    raw, data = handin01.review_handin(handin_dir, cat, std, urs)
    items = gateutil.aggregate(raw, gateutil.rule01, gateutil.RULES01)
    passed = bool(items) and all(i["ok"] for i in items)
    bom = None
    if passed:
        b = gateutil.load_json_file(os.path.join(handin_dir, "bom.json"))
        bom = {"joints": dict(b["joints"]), "end_effectors": dict(b["end_effectors"])}
    return {"passed": passed, "q": 1.0 if passed else 0.0, "items": items, "bom": bom, "poses": data.get("poses", [])}
