"""The differential check of the survey pack: nothing the agent reads as text depends on the station's installation,
and every picture shows it.

    python -m mstwin.differential compare <record pack> <variant pack> [<record pack> <variant pack> ...]
        each pair: the same files; every text file (anything that is not a picture) equal byte for byte; every
        picture (``.png``, ``.jpg``, ``.jpeg``) different; at least one picture and one text in the pair. Exit 0
        when every pair holds; 1 on any difference (one line per difference on stderr); 2 on a usage error or a
        pack folder that is not there. A JSON report on stdout.

    python -m mstwin.differential run --secret-file F --record <hidden dir of record> --render-dir <render set>
                                      --work <new folder> [--variants 1,2] [--jobs K]
                                      [--station-config F] [--site-public F] [--datasheet F]
        the whole check in one command: for each variant N (default ``build_hidden.DIFFERENTIAL_VARIANTS``) the
        variant's hidden folder <work>/hidden_vN made by the variant command (``build_hidden.write_hidden`` with
        ``record``: a copy of the record's folder with another installation; the three files given as to the
        record's build, default the packages' own); the hidden folders compared (the
        drawing table and the gate's file byte-equal, the station configuration equal outside the installation, the
        installation different); the survey pack of the record (<work>/pack_record, always made here from
        --record: a pack made elsewhere is not taken, since nothing in a pack names the folder it was made from) and
        of each variant (<work>/pack_vN) written by ``python -m mstwin.survey`` (K at a time, default 1); then
        ``compare`` on every (record, variant) pair. <work> must be absent or empty. Exit 0 / 1 as ``compare``; 2 on
        a usage error (``--record-pack`` included) or a refused variant; 3 when a pack could not be made. The report
        is also written to <work>/differential.json.

The task's build runs ``run`` (or makes the packs itself and runs ``compare`` on them): a picture equal under two
installations, or a text that differs, stops the build."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys

PICTURES = (".png", ".jpg", ".jpeg")
HERE = os.path.dirname(os.path.abspath(__file__))
THREAD_VARS = ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _files(root):
    out = []
    for r, ds, fs in os.walk(root):
        ds.sort()
        for f in sorted(fs):
            out.append(os.path.relpath(os.path.join(r, f), root))
    return sorted(out)


def is_picture(rel: str) -> bool:
    return rel.lower().endswith(PICTURES)


def compare_packs(record: str, variant: str) -> dict:
    """One (record, variant) pair -> {"files", "texts", "texts_equal", "pictures", "pictures_differ",
    "differences": [{"file", "what"}]}."""
    for p in (record, variant):
        if not os.path.isdir(p):
            raise FileNotFoundError("no pack folder: %s" % p)
    fa, fb = set(_files(record)), set(_files(variant))
    diffs = []
    for rel in sorted(fa ^ fb):
        diffs.append({"file": rel, "what": "in the %s pack only" % ("record's" if rel in fa else "variant's")})
    both = sorted(fa & fb)
    texts = [r for r in both if not is_picture(r)]
    pics = [r for r in both if is_picture(r)]
    t_eq = p_df = 0
    for rel in texts:
        if _sha(os.path.join(record, rel)) == _sha(os.path.join(variant, rel)):
            t_eq += 1
        else:
            diffs.append({"file": rel, "what": "a text that differs under the two installations"})
    for rel in pics:
        if _sha(os.path.join(record, rel)) != _sha(os.path.join(variant, rel)):
            p_df += 1
        else:
            diffs.append({"file": rel, "what": "a picture equal under the two installations"})
    if not pics:
        diffs.append({"file": "", "what": "no picture to compare"})
    if not texts:
        diffs.append({"file": "", "what": "no text to compare"})
    return {"files": len(both), "texts": len(texts), "texts_equal": t_eq, "pictures": len(pics),
            "pictures_differ": p_df, "differences": diffs}


def compare_pairs(pairs) -> dict:
    out = {"format": "mstwin-differential/1", "pairs": []}
    for a, b in pairs:
        r = compare_packs(a, b)
        r.update(record=os.path.basename(os.path.normpath(a)), variant=os.path.basename(os.path.normpath(b)))
        out["pairs"].append(r)
    out["differences"] = sum(len(p["differences"]) for p in out["pairs"])
    return out


def compare_hidden(record: str, variant: str) -> list:
    """The variant's hidden folder against the record's: the drawing table and the gate's file byte-equal, the
    station configuration equal outside its installation block, the installation block different."""
    from .build_hidden import GATE_CONFIG_REL
    from .truth import STATION_CONFIG_REL, TABLE_REL
    diffs = []
    for rel in (TABLE_REL, GATE_CONFIG_REL):
        if _sha(os.path.join(record, rel)) != _sha(os.path.join(variant, rel)):
            diffs.append({"file": rel, "what": "the variant's hidden file differs from the record's"})
    with open(os.path.join(record, STATION_CONFIG_REL)) as fh:
        a = json.load(fh)
    with open(os.path.join(variant, STATION_CONFIG_REL)) as fh:
        b = json.load(fh)
    ia, ib = a.pop("installation", None), b.pop("installation", None)
    if a != b:
        diffs.append({"file": STATION_CONFIG_REL, "what": "the variant's configuration differs outside its installation"})
    if ia == ib:
        diffs.append({"file": STATION_CONFIG_REL, "what": "the variant's installation is the record's"})
    return diffs


def _pkg_env():
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    parent = os.path.dirname(HERE)
    env["PYTHONPATH"] = parent + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    for k in THREAD_VARS:
        env.setdefault(k, "1")
    return env


def _make_packs(jobs, secret_file, render_dir, logs):
    """jobs: [(hidden dir, out dir)] -> {out dir: exit status}, ``logs`` the folder of each run's output."""
    env = _pkg_env()
    todo, running, done = list(jobs), [], {}
    while todo or running:
        while todo and len(running) < max(1, logs[1]):
            h, out = todo.pop(0)
            log = open(os.path.join(logs[0], os.path.basename(out) + ".log"), "w")
            p = subprocess.Popen([sys.executable, "-B", "-m", "mstwin.survey", "--secret-file", secret_file, "--hidden",
                                  h, "--render-dir", render_dir, "--out", out], env=env, stdout=log,
                                 stderr=subprocess.STDOUT, cwd=logs[0])
            running.append((p, out, log))
        p, out, log = running.pop(0)
        done[out] = p.wait()
        log.close()
    return done


def _write_report(work, rep):
    tmp = os.path.join(work, "differential.json.tmp")
    with open(tmp, "w") as fh:
        json.dump(rep, fh, indent=1, sort_keys=True)
    os.replace(tmp, os.path.join(work, "differential.json"))


def run(secret_file, record, render_dir, work, variants=None, jobs=1, inputs=None) -> tuple:
    """The whole check -> (exit status, report); the report is written to <work>/differential.json once the work
    folder is taken (a work folder that is not empty is left as it is). The record's pack is made from ``record``
    in the work folder, never taken from elsewhere."""
    status, report = _run(secret_file, record, render_dir, work, variants, jobs, inputs or {})
    if report.get("work_taken"):
        _write_report(work, report)
    return status, report


def _run(secret_file, record, render_dir, work, variants, jobs, inputs) -> tuple:
    from .build_hidden import DIFFERENTIAL_VARIANTS, NotACopy, write_hidden
    variants = tuple(DIFFERENTIAL_VARIANTS if variants is None else variants)
    if not variants or any(n not in DIFFERENTIAL_VARIANTS for n in variants):
        return 2, {"error": "the variants are among %s" % ", ".join(str(v) for v in DIFFERENTIAL_VARIANTS)}
    if os.path.exists(work) and (not os.path.isdir(work) or os.listdir(work)):
        return 2, {"error": "the work folder is not empty"}
    os.makedirs(work, exist_ok=True)
    report = {"format": "mstwin-differential-run/1", "variants": list(variants), "hidden": {}, "packs": {},
              "work_taken": True}
    with open(secret_file) as fh:
        secret = bytes.fromhex(fh.read().strip())
    hidden = {}
    for n in variants:
        h = os.path.join(work, "hidden_v%d" % n)
        try:
            write_hidden(secret, h, station_config=inputs.get("station_config"), site_public=inputs.get("site_public"),
                         datasheet=inputs.get("datasheet"), installation_variant=n, record=record)
        except NotACopy as exc:
            report["error"] = "variant %d refused: %s" % (n, exc)
            return 2, report
        hidden[n] = h
        report["hidden"]["v%d" % n] = compare_hidden(record, h)
    rp = os.path.join(work, "pack_record")
    todo = [(record, rp)] + [(hidden[n], os.path.join(work, "pack_v%d" % n)) for n in variants]
    st = _make_packs(todo, secret_file, render_dir, (work, jobs))
    report["packs"] = {os.path.basename(k): v for k, v in st.items()}
    if any(v != 0 for v in st.values()):
        report["error"] = "a survey pack could not be made"
        return 3, report
    cmp = compare_pairs([(rp, os.path.join(work, "pack_v%d" % n)) for n in variants])
    report["compare"] = cmp
    report["differences"] = cmp["differences"] + sum(len(v) for v in report["hidden"].values())
    return (1 if report["differences"] else 0), report


def _print_differences(report):
    for p in report.get("pairs") or (report.get("compare") or {}).get("pairs") or []:
        for d in p["differences"]:
            print("DIFFERENCE %s against %s: %s %s" % (p["variant"], p["record"], d["what"], d["file"]), file=sys.stderr)
    for v, ds in (report.get("hidden") or {}).items():
        for d in ds:
            print("DIFFERENCE hidden %s: %s %s" % (v, d["what"], d["file"]), file=sys.stderr)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["compare"]:
        rest = argv[1:]
        if not rest or len(rest) % 2:
            print("usage: python -m mstwin.differential compare <record pack> <variant pack> [...]", file=sys.stderr)
            return 2
        try:
            rep = compare_pairs(list(zip(rest[0::2], rest[1::2])))
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        _print_differences(rep)
        print(json.dumps(rep, sort_keys=True))
        return 1 if rep["differences"] else 0
    if argv[:1] == ["run"]:
        ap = argparse.ArgumentParser(prog="mstwin.differential run")
        ap.add_argument("--secret-file", required=True)
        ap.add_argument("--record", required=True)
        ap.add_argument("--render-dir", required=True)
        ap.add_argument("--work", required=True)
        ap.add_argument("--variants", default=None)
        # withdrawn: a pack made elsewhere cannot be shown to be the record's (nothing in a pack names its folder)
        ap.add_argument("--record-pack", default=None, help=argparse.SUPPRESS)
        ap.add_argument("--jobs", type=int, default=1)
        ap.add_argument("--station-config", default=None)
        ap.add_argument("--site-public", default=None)
        ap.add_argument("--datasheet", default=None)
        try:
            a = ap.parse_args(argv[1:])
            variants = None if a.variants is None else tuple(int(v) for v in a.variants.split(","))
        except (SystemExit, ValueError):
            return 2
        if a.record_pack is not None:
            print("--record-pack is not taken: run makes the record's pack itself from --record", file=sys.stderr)
            return 2
        status, rep = run(a.secret_file, a.record, a.render_dir, a.work, variants, a.jobs,
                          {"station_config": a.station_config, "site_public": a.site_public, "datasheet": a.datasheet})
        _print_differences(rep)
        if rep.get("error"):
            print(rep["error"], file=sys.stderr)
        print(json.dumps({k: v for k, v in rep.items() if k != "compare"}, sort_keys=True))
        return status
    print("usage: python -m mstwin.differential compare ... | run ...", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
