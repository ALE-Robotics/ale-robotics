"""The works' catalogue of bought modules: joint modules and end effectors (catalogue.json, meshes/)."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def load_catalogue(path=None):
    """the catalogue dict; `dir` = the folder its mesh paths are relative to"""
    p = path or os.path.join(HERE, "catalogue.json")
    with open(p) as f:
        cat = json.load(f)
    cat["dir"] = os.path.dirname(os.path.abspath(p))
    return cat


def mesh_path(cat, rel):
    return os.path.join(cat["dir"], rel)


def collision_files(cat, rel_dir):
    d = os.path.join(cat["dir"], rel_dir)
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".stl"))
