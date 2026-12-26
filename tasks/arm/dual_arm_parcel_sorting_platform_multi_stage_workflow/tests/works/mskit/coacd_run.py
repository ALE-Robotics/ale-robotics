"""Convex decomposition of one mesh (the works' collision pieces of a body that brings none of its own).

    decompose_file(<mesh.stl>, <out_dir>, threshold, max_convex_hull, seed)
    python -m mskit.coacd_run <mesh.stl> <out_dir> <threshold> <max_convex_hull> <seed>

Writes <out_dir>/<nnn>.stl (the convex hulls of CoACD's parts, in the mesh's frame) and <out_dir>/done. The review runs
it in its own process (under the review's limits); the command line is the same work for runs by hand.
"""
import os
import sys

import numpy as np
import trimesh


def decompose(mesh, threshold, max_hull, seed):
    import coacd
    coacd.set_log_level("error")
    m = coacd.Mesh(np.asarray(mesh.vertices, float), np.asarray(mesh.faces, np.int64))
    parts = coacd.run_coacd(m, threshold=float(threshold), max_convex_hull=int(max_hull), seed=int(seed),
                            preprocess_mode="auto", preprocess_resolution=50, resolution=2000, mcts_nodes=20,
                            mcts_iterations=150, mcts_max_depth=3)
    return [trimesh.Trimesh(np.asarray(v), np.asarray(f), process=True).convex_hull for v, f in parts]


def decompose_file(src, out, threshold, max_hull, seed):
    """the pieces of the mesh file `src` as <out>/<nnn>.stl, and <out>/done; -> the number of pieces"""
    os.makedirs(out, exist_ok=True)
    mesh = trimesh.load(src, force="mesh", process=True)
    hulls = decompose(mesh, float(threshold), int(max_hull), int(seed))
    for i, h in enumerate(hulls):
        h.export(os.path.join(out, "%03d.stl" % i))
    with open(os.path.join(out, "done"), "w") as f:
        f.write("%d\n" % len(hulls))
    return len(hulls)


def main(argv):
    decompose_file(argv[1], argv[2], float(argv[3]), int(argv[4]), int(argv[5]))


if __name__ == "__main__":
    main(sys.argv)
