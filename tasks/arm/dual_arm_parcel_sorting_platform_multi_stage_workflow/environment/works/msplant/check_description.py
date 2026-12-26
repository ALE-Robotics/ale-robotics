"""Check a robot-description hand-in against the published contract, without any knowledge of the robot.

    python check_description.py <hand-in folder> <description_contract.json>

Runs the same file checks, contract checks (the link-level contract of links.json, finite numbers, none negative
where the quantity cannot be) and drive-limit checks as the gate (the module's peak torque, the released design's
joint ranges, the catalogue's bands) and evaluates the model once at the zero reading, its probe answer included
(the distance of a point to a link's collision geoms, `answers.Description.probe`, here at each link's own origin).
The size caps are the gate's (caps.json beside the checker's msplant folder; without it, or with a table that is not
valid, the checker stops with exit status 2 and checks nothing). Prints every problem; exit status 0 when there is
none. Before any numeric library is imported the checker sets the numeric environment the gate's parser runs under
(PINS: one thread in every numeric pool, the same kernels), whatever the calling shell has set, so that its verdict
near a limit is the gate's.

How the collision part is measured (the bench manual has the numbers): the gate draws points around every link of
the robot in the link's own frame (the frame of the link's body) by their distance to the link's collision pieces
(inside, near, clear) and asks your model each point's distance, in the frame of your body of the same link, to the
collision geoms of that link, measured by the simulator's own geom distance to a small sphere at the point
(`Description.probe`; no reading and no calibration enters it); together with the self-contact map where it counts.
"""
import json
import os
import sys

# the gate's numeric environment, set before numpy and MuJoCo are imported (they read it at their import)
PINS = {
    "OPENBLAS_CORETYPE": "Haswell",
    "OPENBLAS_L2_SIZE": "256",
    "NPY_DISABLE_CPU_FEATURES": "AVX512F AVX512CD AVX512_KNL AVX512_KNM AVX512_SKX AVX512_CLX AVX512_CNL AVX512_ICL",
    "OMP_NUM_THREADS": "1",
    "OPENBLAS_NUM_THREADS": "1",
    "MKL_NUM_THREADS": "1",
    "NUMEXPR_NUM_THREADS": "1",
    "VECLIB_MAXIMUM_THREADS": "1",
    "OPENCV_FOR_THREADS_NUM": "1",
    "MALLOC_ARENA_MAX": "2",
}
os.environ.update(PINS)


def _caps(here):
    """The gate's caps table (msplant/caps.json beside this file), or None with the reason."""
    cp = os.path.join(here, "msplant", "caps.json")
    try:
        with open(cp, "r", encoding="utf-8") as f:
            caps = json.load(f)
    except (OSError, ValueError) as exc:
        return None, "the checker's caps table msplant/caps.json cannot be read (%s)" % type(exc).__name__
    return caps, None


def main(argv):
    if len(argv) != 3:
        print(__doc__)
        return 2
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (here, os.path.dirname(here)):
        if os.path.isfile(os.path.join(p, "msplant", "answers.py")) and p not in sys.path:
            sys.path.insert(0, p)
    from msplant import answers, mjcf_guard
    caps, why = _caps(here)
    if caps is not None and mjcf_guard.valid_caps(caps) is None:
        caps, why = None, "the checker's caps table msplant/caps.json is not a complete table of the gate's caps"
    if caps is None:
        print("CHECKER  " + why + ": nothing was checked")
        return 2
    hd, contract = argv[1], argv[2]
    with open(contract, "r", encoding="utf-8") as f:
        pub = answers.loads_strict(f.read())
    xml = os.path.join(hd, "robot.xml")
    cal = os.path.join(hd, "calibration.json")
    probs = []
    for p in (xml, cal):
        if not os.path.isfile(p) or os.path.islink(p):
            probs.append("%s is missing" % os.path.basename(p))
    if not probs:
        probs = mjcf_guard.check(xml, hd, caps=caps)
    viol = []
    if not probs:
        c = answers.load_calibration(cal)
        if "_error" in c:
            probs.append("calibration.json is not plain JSON (%s)" % c["_error"][:120])
        else:
            d = answers.Description(xml, c, pub, probes=True)
            probs = list(d.problems)
            viol = list(d.limit_violations)
            if d.ok:
                zero = [0.0] * len(pub["joints"])
                pts = [[i, 0.0, 0.0, 0.0] for i in range(len(pub["links"]))]
                ans = d.answers({"kin": [zero], "grav": [zero], "col": [zero], "probe": [{"points": pts}]})
                if not answers.answers_finite(ans):
                    probs.append("the model's answers hold numbers that are not finite")
                else:
                    print("PROBES   %d of %d links have collision geoms; distance of each link's origin (its body's "
                          "frame) to its own pieces (mm): %s" % (
                              len([k for k, v in d.link_geoms.items() if len(v)]), len(pub["links"]),
                              " ".join("%s %.1f" % (L["name"], v * 1000) for L, v in zip(pub["links"], ans["probe"][0]))))
    for p in probs:
        print("PROBLEM  " + p)
    for j, q, t in viol:
        print("LIMIT    %s %s: %s" % (j, q, t))
    if not probs and not viol:
        print("OK: the hand-in meets the contract and the drive limits")
    return 0 if not probs and not viol else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
