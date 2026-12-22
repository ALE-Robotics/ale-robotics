"""The reference program (privileged): ``run(server)`` is called by the cell's ``reference_run``. It runs the
parcelroll package beside this file on the cell's own command path: rigid cartons whose label is on the downstream
face or underneath are rolled back label up; every other parcel passes untouched. The package is loaded under a name
of its own (``msoracle_reference_parcelroll``) from this folder, without changing the process's import path."""

import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_NAME = "msoracle_reference_parcelroll"


def _package():
    pkg_dir = os.path.join(_HERE, "parcelroll")
    mod = sys.modules.get(_NAME)
    if mod is not None and os.path.dirname(os.path.abspath(getattr(mod, "__file__", ""))) == pkg_dir:
        return mod
    for k in [k for k in sys.modules if k == _NAME or k.startswith(_NAME + ".")]:
        del sys.modules[k]
    spec = importlib.util.spec_from_file_location(_NAME, os.path.join(pkg_dir, "__init__.py"),
                                                  submodule_search_locations=[pkg_dir])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_NAME] = mod
    spec.loader.exec_module(mod)
    return mod


def run(server):
    return _package().run(server)
