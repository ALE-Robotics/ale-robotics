"""The reference program of the label-facing station for a dual-arm robot installed from a robot bundle
(``routine``: the duty and the method; ``robot``: the true robot's kinematics, drive frames, clearance model and the
clearance check of every move)."""

import os

from .routine import DEFAULTS, Sorter

DEV_OPTIONS_ENV = "MSORACLE_DEV_OPTIONS"


class OptionsRefused(RuntimeError):
    """Options that replace the reference's defaults outside a development run."""


def options_of(server, options=None):
    """The options of a run: the defaults, replaced by ``options`` and the cell's ``reference_options`` only in a
    development run (the environment variable ``MSORACLE_DEV_OPTIONS`` is 1); elsewhere any such option is refused."""
    opts = dict(options or {})
    opts.update(getattr(server, "reference_options", None) or {})
    if opts and os.environ.get(DEV_OPTIONS_ENV) != "1":
        raise OptionsRefused("the reference's options can be replaced in a development run only")
    return opts


def run(server, options=None):
    """Runs one shift on the cell ``server`` (the cell's privileged ``reference_run`` calls this through
    controller.py); returns the reference's own summary (it is recorded beside the shift's record)."""
    return Sorter(server, options_of(server, options)).run()


__all__ = ["run", "Sorter", "DEFAULTS", "OptionsRefused", "options_of", "DEV_OPTIONS_ENV"]
