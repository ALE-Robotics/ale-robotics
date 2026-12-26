"""The works' kit store: stock kits kept by the digest of the release they were made for.

    python -m mskit.build_store <release dir> <stock kit dir> <bench plan json> <out dir>

writes, for the task's hidden folder,

    <out>/kit_store/<release sha256>/kit/            the stock kit: the stock kit's own files, its kit.json the kit of
                                                     record's own text with the keys of `ms-kit/1` it lacks appended
                                                     (from a fresh compile of the release: modules, tools, park, mount,
                                                     base_footprint, links, chains; `standard` names the standard of
                                                     the kit's registration, REGISTERED_STANDARD)
    <out>/kit_store/<release sha256>/bench_plan.json the bench plan registered with it (format ms-bench-plan/1)
    <out>/kit_store/<release sha256>/store.json      format ms-kit-store/1: the release digest, the kit's digest,
                                                     the comparison with the fresh compile
    <out>/cell/plans/<kit digest>.json               the same plan where the assembly cell looks for registered plans

Gate 02 delivers the stock kit when a release that passes has a digest in the store (the review itself is never
skipped). The key is the digest the works compute when they freeze the release as a hand-in (`frozen_digest`, the
form of msworks.freeze), so the gate compares it with the works' own digest of the frozen hand-in. The fresh compile of the release must be the stock kit as geometry and physics (`compare`): the same
bodies, units, joints, mates and design poses, collision pieces equal as geometry, every mass within 1 %; the other
differences are listed by name.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile

import numpy as np

from . import compile as cmp
from . import geometry as G

STORE_FORMAT = "ms-kit-store/1"
FILLED_KEYS = ("modules", "tools", "park", "mount", "base_footprint", "links", "standard", "chains")
# the stock kit was registered once, under the standard of its registration: its record names that one, so an edit of
# the standard's words makes no other stock kit
REGISTERED_STANDARD = {"format": "ms-standard/1", "sha256": "eb229f17e0e4ebd0a1e18ad3b03f35c3f8d79723fe15f0f937c55eced665424b"}
# the keep-out boxes of the registered plan (bench frame, x0 x1 y0 y1): the robot's footprint in the fixture and the
# two Panda bases; the per-run jitter of the layout keeps every footprint off them
PLAN_KEEPOUTS = [[-0.25, 0.32, -0.30, 0.30], [-0.405, -0.145, -0.606, -0.346], [-0.405, -0.145, 0.346, 0.606]]


def stock_kit(hidden_dir, design_sha256):
    """the works' stock kit for this release digest: (kit folder, store record) or (None, None); a digest that is not
    64 hex digits is never a path component"""
    import re
    if not hidden_dir or not isinstance(design_sha256, str) or not re.match(r"^[0-9a-f]{64}$", design_sha256):
        return None, None
    d = os.path.join(hidden_dir, "kit_store", design_sha256)
    rec_p = os.path.join(d, "store.json")
    if not os.path.isfile(rec_p):
        return None, None
    with open(rec_p, "rb") as fh:
        rec = _strict_loads(fh.read())
    kd = os.path.join(d, "kit")
    if rec.get("format") != "ms-kit-store/1" or rec.get("design_sha256") != design_sha256 or not os.path.isfile(os.path.join(kd, "kit.json")):
        raise ValueError("the kit store entry %s is damaged" % design_sha256[:12])
    return kd, rec


def _strict_loads(raw):
    from .gateutil import strict_loads
    return strict_loads(raw)


def _origin(bb):
    return np.asarray(bb["T_design_arm"], float)[:3, 3]


def _pieces_R(kit_dir, kit, b):
    """the body's collision pieces in R: [vertex arrays of their convex hulls]"""
    out = []
    o = _origin(kit["bodies"][b])
    for f in kit["bodies"][b].get("collision") or []:
        m = G.load_mesh(os.path.join(kit_dir, f))
        out.append(np.asarray(m.convex_hull.vertices, float) + o)
    return out


def _outside(P, V):
    """the largest distance of the points P outside the convex hull of the points V (0 when all lie inside)"""
    from scipy.spatial import ConvexHull
    eq = ConvexHull(V).equations                 # n . x + d <= 0 inside
    return max(0.0, float(np.max(P @ eq[:, :3].T + eq[:, 3])))


def _same_piece(a, b, tol):
    """two convex pieces equal as geometry: each one's vertices within tol of the other's hull"""
    return _outside(a, b) <= tol and _outside(b, a) <= tol


def compare(stock_dir, fresh_dir, mass_tol=0.01, piece_tol=2e-5, pos_tol=1e-6):
    """every difference between the stock kit and a fresh compile of its release: (equal_parts, differences) where
    differences are {"what", "where", "value"} entries, in a fixed order (each table walked by sorted names), so equal
    inputs give equal bytes of the store's record"""
    sk = json.load(open(os.path.join(stock_dir, "kit.json")))
    fk = json.load(open(os.path.join(fresh_dir, "kit.json")))
    diff = []
    eq = {}

    def d(what, where, value=None):
        diff.append({"what": what, "where": where, "value": value})

    sb, fb = set(sk["bodies"]), set(fk["bodies"])
    eq["bodies"] = sb == fb
    if sb != fb:
        d("bodies", "missing / extra", [sorted(sb - fb), sorted(fb - sb)])
    for u in sorted(set(sk["units"]) | set(fk["units"])):
        a, b = sk["units"].get(u), fk["units"].get(u)
        if a is None or b is None or set(a["bodies"]) != set(b["bodies"]) or bool(a["free"]) != bool(b["free"]):
            d("units", u)
    eq["units"] = not any(x["what"] == "units" for x in diff)
    for j in sorted(set(sk["joints"]) | set(fk["joints"])):
        a, b = sk["joints"].get(j), fk["joints"].get(j)
        if a is None or b is None:
            d("joints", j, "missing")
            continue
        if not (np.allclose(a["anchor_arm"], b["anchor_arm"], atol=pos_tol) and np.allclose(a["axis_arm"], b["axis_arm"], atol=1e-6)
                and np.allclose(a["range"], b["range"]) and a["motor"] == b["motor"]):
            d("joints", j, {"stock": a, "fresh": b})
    eq["joints"] = not any(x["what"] == "joints" for x in diff)
    sm = {m["id"]: m for m in sk["mates"]}
    fm = {m["id"]: m for m in fk["mates"]}
    for mid in sorted(set(sm) | set(fm)):
        a, b = sm.get(mid), fm.get(mid)
        if a is None or b is None:
            d("mates", mid, "missing")
            continue
        for k in ("kind", "carrier", "part", "unit"):
            if a[k] != b[k]:
                d("mates", "%s.%s" % (mid, k), [a[k], b[k]])
        if sorted(a.get("requires") or []) != sorted(b.get("requires") or []):
            d("mates", "%s.requires" % mid, [a.get("requires"), b.get("requires")])
        # the target: the part's design pose in R, through each kit's own frames
        Ta = np.asarray(a["T_part_in_carrier"], float)
        Tb = np.asarray(b["T_part_in_carrier"], float)
        pa = _origin(sk["bodies"][a["carrier"]]) + Ta[:3, 3] - _origin(sk["bodies"][a["part"]])
        pb = _origin(fk["bodies"][b["carrier"]]) + Tb[:3, 3] - _origin(fk["bodies"][b["part"]])
        if not (np.allclose(pa, 0, atol=1e-6) and np.allclose(pb, 0, atol=1e-6) and np.allclose(Ta[:3, :3], Tb[:3, :3], atol=1e-6)):
            d("targets", mid, {"stock_residual": pa.tolist(), "fresh_residual": pb.tolist()})
        if not np.allclose(a["insertion_arm"], b["insertion_arm"], atol=1e-6):
            d("mates", "%s.insertion" % mid, [a["insertion_arm"], b["insertion_arm"]])
        for k in ("frame_in_carrier", "frame_in_part"):
            # a mate frame in R through each kit's frames
            ca = _origin(sk["bodies"][a["carrier" if k == "frame_in_carrier" else "part"]])
            cb = _origin(fk["bodies"][b["carrier" if k == "frame_in_carrier" else "part"]])
            Fa, Fb = np.asarray(a[k], float), np.asarray(b[k], float)
            if not (np.allclose(Fa[:3, 3] + ca, Fb[:3, 3] + cb, atol=1e-5) and np.allclose(Fa[:3, :3], Fb[:3, :3], atol=1e-5)):
                d("mate_frames", "%s.%s" % (mid, k), {"stock_R": (Fa[:3, 3] + ca).round(5).tolist(), "fresh_R": (Fb[:3, 3] + cb).round(5).tolist()})
    eq["mates"] = not any(x["what"] in ("mates",) for x in diff)
    eq["targets"] = not any(x["what"] == "targets" for x in diff)
    worst_mass = 0.0
    for b in sorted(sb & fb):
        a, c = sk["bodies"][b], fk["bodies"][b]
        if not np.allclose(_origin(a), _origin(c), atol=1e-6):
            d("body_frames", b, {"stock": _origin(a).round(5).tolist(), "fresh": _origin(c).round(5).tolist()})
        ma, mc = float(a["mass_kg"]), float(c["mass_kg"])
        if max(ma, mc) > 0:
            rel = abs(ma - mc) / max(ma, mc)
            worst_mass = max(worst_mass, rel)
            if rel > mass_tol:
                d("masses", b, [ma, mc])
        ca = _origin(a) + np.asarray(a["com_m"], float)
        cc = _origin(c) + np.asarray(c["com_m"], float)
        if max(ma, mc) > 0 and np.linalg.norm(ca - cc) > 5e-4:
            d("centres", b, round(float(np.linalg.norm(ca - cc)) * 1000, 3))
        if max(ma, mc) > 0:
            ia, ic = np.asarray(a["inertia_diag"], float), np.asarray(c["inertia_diag"], float)
            if np.max(np.abs(ia - ic) / np.maximum(np.maximum(ia, ic), 1e-12)) > 0.05:
                d("inertias", b, round(float(np.max(np.abs(ia - ic) / np.maximum(np.maximum(ia, ic), 1e-12))), 4))
        if a.get("rotor_of"):
            for k in ("disc", "face_m"):
                va = a.get(k)
                vc = c.get(k)
                if k == "disc":
                    same = np.allclose(np.asarray(va["centre_m"]) + _origin(a), np.asarray(vc["centre_m"]) + _origin(c), atol=1e-5) and \
                        np.allclose(va["normal"], vc["normal"], atol=1e-5) and abs(va["radius_m"] - vc["radius_m"]) < 1e-4
                else:
                    same = np.allclose(np.asarray(va) + _origin(a), np.asarray(vc) + _origin(c), atol=1e-5)
                if not same:
                    d("rotor_" + k, b)
        pa, pc = _pieces_R(stock_dir, sk, b), _pieces_R(fresh_dir, fk, b)
        if len(pa) != len(pc):
            d("pieces", b, [len(pa), len(pc)])
        else:
            used = set()
            for va in pa:
                hit = None
                for i, vc in enumerate(pc):
                    if i not in used and _same_piece(va, vc, piece_tol):
                        hit = i
                        break
                if hit is None:
                    d("pieces", b, "a piece without its equal")
                    break
                used.add(hit)
    eq["masses_within_1pct"] = worst_mass <= mass_tol
    eq["pieces"] = not any(x["what"] == "pieces" for x in diff)
    se = set(frozenset(p) for p in sk.get("extra_excludes") or [])
    fe = set(frozenset(p) for p in fk.get("extra_excludes") or [])
    if se != fe:
        d("extra_excludes", "pairs", {"stock_only": sorted(sorted(p) for p in se - fe), "fresh_only": sorted(sorted(p) for p in fe - se)})
    if list(sk["bodies"]) != list(fk["bodies"]):
        d("body_order", "kit.json bodies", "the stock kit lists its bodies in its own order")
    return eq, diff, {"worst_mass_rel": worst_mass}


def stock_kit_text(stock_text, fresh_kit):
    """the stock kit's kit.json text: the source kit's own text (its objects in their order, json indent 1, no final
    newline) with the ms-kit/1 keys it lacks appended after its own keys, taken from the fresh compile, `standard` from
    REGISTERED_STANDARD. The assembly cell builds its model in the order of the kit's objects (another order is another
    simulation), so the text up to the record's last brace is the record's byte for byte; raises ValueError when the
    record is not in that form"""
    rec = json.loads(stock_text)
    if json.dumps(rec, indent=1) != stock_text:
        raise ValueError("the source kit's kit.json is not in the form json.dumps(indent=1) writes")
    out = dict(rec)
    added = [k for k in FILLED_KEYS if k not in rec]
    for k in added:
        out[k] = dict(REGISTERED_STANDARD) if k == "standard" else fresh_kit[k]
    text = json.dumps(out, indent=1)
    if added and not text.startswith(stock_text[:-2]):
        raise ValueError("the stock kit's text does not begin with the source kit's")
    return text, added


def order_proof(stock_text, text):
    """what the store proves about the order: the record's top-level keys first, in its order, then the added keys;
    every object of the record (bodies, mates, joints ...) in the record's order; the text up to the record's last
    brace equal"""
    rec, new = json.loads(stock_text), json.loads(text)
    keys_rec, keys_new = list(rec), list(new)
    same_prefix = text[:len(stock_text) - 2] == stock_text[:-2]
    nested = all(list(rec[k]) == list(new[k]) for k in rec if isinstance(rec[k], dict))
    return {"top_keys_in_record_order": keys_new[:len(keys_rec)] == keys_rec, "added_keys": keys_new[len(keys_rec):],
            "objects_in_record_order": nested, "text_prefix_equal": same_prefix,
            "ok": keys_new[:len(keys_rec)] == keys_rec and nested and same_prefix}


def frozen_digest(release_dir):
    """the digest the works compute when they freeze this folder as a hand-in (msworks.freeze: the sha256 over
    `<path>\\0<size>\\0<sha256>\\n` of every regular file): the store's key, compared at gate 02 with the works'
    digest of the frozen hand-in"""
    from msworks import freeze
    return freeze.tree_digest(release_dir)[2]


def build(release_dir, stock_dir, plan_path, out_dir, fresh_dir=None):
    from mscell.benchplan import kit_digest
    rel_sha = frozen_digest(release_dir)
    tmp = None
    if fresh_dir is None:
        tmp = tempfile.mkdtemp(prefix="kitstore_")
        fresh_dir = os.path.join(tmp, "kit")
        cmp.compile_release(release_dir, fresh_dir)
    try:
        eq, diff, meas = compare(stock_dir, fresh_dir)
        if not all(eq.values()):
            raise SystemExit("the stock kit is not the kit of this release: %s" % {k: v for k, v in eq.items() if not v})
        fresh = json.load(open(os.path.join(fresh_dir, "kit.json")))
        with open(os.path.join(stock_dir, "kit.json")) as fh:
            stock_text = fh.read()
        text, added = stock_kit_text(stock_text, fresh)
        proof = order_proof(stock_text, text)
        if not proof["ok"]:
            raise SystemExit("the stock kit does not keep the source kit's order: %s" % proof)
        dest = os.path.join(out_dir, "kit_store", rel_sha)
        if os.path.isdir(dest):
            shutil.rmtree(dest)
        kd = os.path.join(dest, "kit")
        shutil.copytree(stock_dir, kd)
        with open(os.path.join(kd, "kit.json"), "w") as f:
            f.write(text)
        if not os.path.isfile(os.path.join(kd, "links.json")):
            with open(os.path.join(kd, "links.json"), "w") as f:
                json.dump({"format": "ms-links/1", "links": fresh["links"]}, f, indent=1)
        dg = kit_digest(kd)
        plan = json.load(open(plan_path))
        plan.setdefault("format", "ms-bench-plan/1")
        plan["kit_sha256"] = dg
        plan.setdefault("keepouts", PLAN_KEEPOUTS)
        with open(os.path.join(dest, "bench_plan.json"), "w") as f:
            json.dump(plan, f, indent=1)
        os.makedirs(os.path.join(out_dir, "cell", "plans"), exist_ok=True)
        with open(os.path.join(out_dir, "cell", "plans", dg + ".json"), "w") as f:
            json.dump(plan, f, indent=1)
        with open(os.path.join(kd, "kit.json"), "rb") as fh:
            kj = hashlib.sha256(fh.read()).hexdigest()
        rec = {"format": STORE_FORMAT, "design_sha256": rel_sha, "kit_digest": dg, "kit_json_sha256": kj,
               "equal": eq, "measures": meas, "differences": diff, "order": proof, "added_keys": added}
        with open(os.path.join(dest, "store.json"), "w") as f:
            json.dump(rec, f, indent=1)
        return rec
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def main(argv):
    fresh = None
    if "--fresh" in argv:
        i = argv.index("--fresh")
        fresh = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    rec = build(argv[1], argv[2], argv[3], argv[4], fresh_dir=fresh)
    kinds = {}
    for x in rec["differences"]:
        kinds[x["what"]] = kinds.get(x["what"], 0) + 1
    print("store entry %s: kit digest %s; equal %s; differences %s" % (rec["design_sha256"][:16], rec["kit_digest"][:16], rec["equal"], kinds))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
