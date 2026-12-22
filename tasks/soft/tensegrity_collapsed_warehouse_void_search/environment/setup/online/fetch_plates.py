#!/usr/bin/env python3
"""The graded site's plate bundle for the graded episode's service (run as root by environment/setup/setup.sh, before
the agent phase, while the engine's setup still has network).

The hidden sites' plate bundles are not in the repository and not in the image: the offline grader downloads them at
verify start (tests/verify.py fetch_hidden_plates: one tarball of the benchmark's asset dataset, pinned in
grader_config.json "hidden_plates" by its URL at a dataset commit, its sha256 and its file count). The graded episode's
cell needs the graded site's bundle in the agent's sandbox, so this script does the same here with the same pin
(cell_config.json is a byte copy of tests/grader_config.json) and the same code (voidcell/_lib/plate_install.py of the
service's copy of the cell, checked against cell_manifest.json before it is imported): download (ARB_HIDDEN_PLATES_TARBALL,
a maintainer's local copy of the same tarball, replaces it), check the sha256, unpack (regular files under the bundle
folders only), check the file count, then install only the graded site's bundle (episode.json: its neutral folder name
and its site package's sha256, which the bundle's own record must name) under its sha256 in --dest; the other bundles
are deleted with the temporary folder. The bundle lands owned by root with group --group (the service's account) and
no access for anyone else: the service's worker reads it as that account, the agent cannot. --receipt records the
tarball's sha256 and file count (root-only; the service's record carries them). Any failure exits non-zero, and setup
fails with it.
"""

import argparse
import grp
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import time


def log(msg):
    print("[fetch_plates] " + msg, file=sys.stderr, flush=True)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--cell-config", required=True, help="cell_config.json (its hidden_plates block)")
    ap.add_argument("--episode", required=True, help="episode.json (the graded site's folder name and package sha256)")
    ap.add_argument("--manifest", required=True, help="cell_manifest.json (the installer's sha256)")
    ap.add_argument("--cell-root", required=True, help="the service's copy of the cell (holds voidcell/)")
    ap.add_argument("--dest", required=True, help="the plate bundles' folder (new; its parent must be root-owned)")
    ap.add_argument("--receipt", required=True, help="the receipt (JSON) to write")
    ap.add_argument("--group", required=True, help="the group that may read the bundle (the service's account's)")
    args = ap.parse_args(argv)
    if os.geteuid() != 0:
        raise SystemExit("fetch_plates: must run as root")
    with open(args.cell_config) as fh:
        spec = json.load(fh)["hidden_plates"]
    with open(args.episode) as fh:
        ep = json.load(fh)
    with open(args.manifest) as fh:
        manifest = json.load(fh)
    name, want_pkg = str(ep["episode"]), str(ep["package_sha256"]).lower()
    installer = os.path.join(args.cell_root, "voidcell", "_lib", "plate_install.py")
    if sha256_file(installer) != manifest["voidcell"]["_lib/plate_install.py"]:
        raise SystemExit("fetch_plates: %s is not the grader's plate installer" % installer)
    mspec = importlib.util.spec_from_file_location("graded_plate_install", installer)
    PI = importlib.util.module_from_spec(mspec)
    mspec.loader.exec_module(PI)
    gid = grp.getgrnam(args.group).gr_gid
    dest = os.path.abspath(args.dest)
    parent = os.path.dirname(dest)
    st = os.lstat(parent)
    if st.st_uid != 0 or (st.st_mode & 0o022):
        raise SystemExit("fetch_plates: %s must be root-owned and not group/world-writable" % parent)
    t0 = time.time()
    work = tempfile.mkdtemp(prefix=".plates-", dir=parent)       # 0700, root's
    try:
        tarball = os.path.join(work, "plates.tar.xz")
        local = os.environ.get("ARB_HIDDEN_PLATES_TARBALL") or None
        PI.fetch_tarball(spec, tarball, local=local, log=log)
        got = sha256_file(tarball)
        if got != str(spec["sha256"]).lower():
            raise SystemExit("fetch_plates: the tarball has sha256 %s; cell_config.json pins %s" % (got, spec["sha256"]))
        folders, n = PI.unpack_tarball(tarball, os.path.join(work, "part"))
        if n != int(spec["files"]):
            raise SystemExit("fetch_plates: the tarball holds %d files; cell_config.json expects %d" % (n, int(spec["files"])))
        if name not in folders:
            raise SystemExit("fetch_plates: the tarball holds no bundle of the graded site %s" % name)
        if os.path.lexists(dest):
            shutil.rmtree(dest)
        installed = PI.install({name: folders[name]}, dest, {name: want_pkg})
        for dirpath, dirnames, filenames in os.walk(dest):
            os.chown(dirpath, 0, gid)
            os.chmod(dirpath, 0o750)
            for fn in filenames:
                p = os.path.join(dirpath, fn)
                os.chown(p, 0, gid, follow_symlinks=False)
                os.chmod(p, 0o640)
        n_bundle = sum(len(fns) for _dp, _dn, fns in os.walk(dest))
        receipt = {"sha256": got, "files": n, "bundle": name, "bundle_sha256": installed[name], "bundle_files": n_bundle,
                   "source": "local copy" if local else "download", "seconds": round(time.time() - t0, 1)}
        tmp = args.receipt + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(receipt, fh, sort_keys=True)
        os.chmod(tmp, 0o600)
        os.replace(tmp, args.receipt)
        log("the graded site's plate bundle (%s): %s, %d files, from a tarball of %d files (sha256 %s...), in %.1f s"
            % (receipt["source"], name, n_bundle, n, got[:12], receipt["seconds"]))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
