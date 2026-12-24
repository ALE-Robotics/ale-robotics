"""Joint-module figures per joint of a kit, from the works' catalogue only.

`module_specs(kit, S, catalogue=None)` -> {joint: spec}, spec = `catalogue.module_figures(cat, the joint's module)`:
{"designation", "peak_Nm", "rated_Nm", "no_load_rad_s", "knee_rad_s", "frame_ranges": {"p", "v", "t", "kp", "kd"},
"frame_bits", "nominal_hinge": {"frictionloss", "damping", "armature"}, "hinge_bands", "envelope_rad_s_Nm",
"protection": {"thermal_time_constant_s", "thermal_trip", "overspeed_factor", "reset_below"}, "sources"}.

`catalogue`: the catalogue dict or a path (None: `catalogue.load()`). A joint whose module the catalogue does not hold
is refused (ModuleError). Nothing here holds figures of its own.
"""
from .catalogue import ModuleError, load, module_figures

__all__ = ["ModuleError", "module_specs"]


def module_specs(kit, S, catalogue=None):
    cat = load(catalogue)
    out = {}
    for jn in S.joints:
        des = S.joint[jn]["motor"]
        if not des:
            raise ModuleError("joint %s names no module" % jn)
        try:
            out[jn] = module_figures(cat, des)
        except ModuleError as exc:
            raise ModuleError("joint %s: %s" % (jn, exc))
    return out
