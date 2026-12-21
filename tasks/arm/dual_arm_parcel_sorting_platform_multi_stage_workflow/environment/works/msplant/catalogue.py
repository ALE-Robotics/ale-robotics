"""The works' catalogue of bought modules, as the plant reads it (the same file the engineer is given).

`load(source=None)` -> the catalogue dict. `source`: a dict, a path to catalogue.json, or None (the catalogue shipped
with the kit package `mskit.catalogue`). The environment variable MSPLANT_CATALOGUE (`env_source()`) names another
catalogue file for development only: the works' unit build takes it through `unit.catalogue_source(ctx)`, which
refuses it in the real regime. `digest(cat)` -> the sha256 of the catalogue's canonical JSON (the unit records it).

`module_figures(catalogue, cid)` -> the figures the true drive, the bench, the gates and the checker use for one
joint module, every one taken from the catalogue entry; where the entry states no figure of its own for the drive's
settings, the drive rules below apply (they are printed with the figures, see `drive_rules_text`):

  envelope     the speed-torque envelope as knots [[speed rad/s, torque N m], ...]: the entry's
               `drive.envelope_rad_s_Nm` when present; else the rule: the peak torque up to the rated speed (or
               KNEE_SHARE of the no-load speed where no rated speed is published), then falling linearly to zero at
               the no-load speed
  protection   `drive.protection` {thermal_time_constant_s, thermal_trip, overspeed_factor, reset_below} when
               present; else PROTECTION_DEFAULTS
  frame bits   `drive.mit_frame.bits` {p, v, t, kp, kd} when present; else FRAME_BITS
  bands        `nominal_backdrive.bands` {frictionloss, damping, armature: [lo, hi] factors of the nominal value}
               when present; else BAND_DEFAULTS

A designation the catalogue does not hold is an error (ModuleError).
"""
import json
import math
import os

RPM = 2.0 * math.pi / 60.0
KNEE_SHARE = 0.6
PROTECTION_DEFAULTS = {"thermal_time_constant_s": 120.0, "thermal_trip": 1.0, "overspeed_factor": 1.15,
                       "reset_below": 0.9}
FRAME_BITS = {"p": 16, "v": 12, "t": 12, "kp": 12, "kd": 12}
BAND_DEFAULTS = {"frictionloss": [0.6, 1.6], "damping": [0.6, 1.5], "armature": [0.95, 1.05]}


class ModuleError(ValueError):
    pass


ENV_HOOK = "MSPLANT_CATALOGUE"


def env_source():
    """The catalogue file the environment names (a development hook), or None."""
    return os.environ.get(ENV_HOOK) or None


def digest(cat):
    """The sha256 of the catalogue's canonical JSON (sorted keys; the folder its mesh paths are read from left out)."""
    import hashlib
    body = {k: v for k, v in (cat or {}).items() if k != "dir"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False)
                          .encode("utf-8")).hexdigest()


def load(source=None):
    if isinstance(source, dict):
        return source
    path = source or None
    if path:
        with open(path, "r", encoding="utf-8") as f:
            cat = json.load(f)
        cat.setdefault("dir", os.path.dirname(os.path.abspath(path)))
        return cat
    try:
        from mskit.catalogue import load_catalogue
    except ImportError as exc:
        raise ModuleError("no catalogue: give one (%s)" % exc)
    return load_catalogue()


def _num(x, what):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(float(x)):
        raise ModuleError("catalogue: %s is not a finite number" % what)
    return float(x)


def module_figures(cat, cid):
    """The figures of joint module `cid` (see the module text)."""
    mods = (cat or {}).get("joint_modules") or {}
    if cid not in mods:
        raise ModuleError("module %r is not in the catalogue" % (cid,))
    e = mods[cid]
    fig = e.get("figures") or {}
    drv = e.get("drive") or {}
    mf = drv.get("mit_frame") or {}
    nb = e.get("nominal_backdrive") or {}
    try:
        peak = _num(fig["peak_torque_Nm"], cid + " peak torque")
        rated = _num(fig["rated_torque_Nm"], cid + " rated torque")
        w_nl = _num(fig["no_load_speed_rpm"], cid + " no-load speed") * RPM
        fr = {"p": _num(mf["p_max_rad"], cid + " p_max"), "v": _num(mf["v_max_rad_s"], cid + " v_max"),
              "t": _num(mf["t_max_Nm"], cid + " t_max"), "kp": _num(mf["kp_range"][1], cid + " kp max"),
              "kd": _num(mf["kd_range"][1], cid + " kd max")}
        nh = {"frictionloss": _num(nb["coulomb_friction_Nm"], cid + " friction"),
              "damping": _num(nb["viscous_damping_Nm_s_per_rad"], cid + " damping"),
              "armature": _num(nb["armature_kg_m2"], cid + " armature")}
    except (KeyError, IndexError, TypeError) as exc:
        raise ModuleError("module %r lacks a figure the drive needs (%s)" % (cid, exc))
    if not (peak > 0 and rated > 0 and w_nl > 0 and rated <= peak):
        raise ModuleError("module %r: torques and speeds must be positive, rated at most peak" % cid)
    src = {}
    w_r = fig.get("rated_speed_rpm")
    w_knee = _num(w_r, cid + " rated speed") * RPM if w_r is not None else KNEE_SHARE * w_nl
    env = drv.get("envelope_rad_s_Nm")
    if env:
        env = [[_num(a, cid + " envelope"), _num(b, cid + " envelope")] for a, b in env]
        src["envelope"] = "catalogue"
    else:
        env = [[0.0, peak], [min(w_knee, w_nl), peak], [w_nl, 0.0]]
        src["envelope"] = "rule"
    prot = dict(PROTECTION_DEFAULTS)
    if isinstance(drv.get("protection"), dict):
        for k in PROTECTION_DEFAULTS:
            if k in drv["protection"]:
                prot[k] = _num(drv["protection"][k], cid + " protection " + k)
        src["protection"] = "catalogue"
    else:
        src["protection"] = "default"
    bits = dict(FRAME_BITS)
    if isinstance(mf.get("bits"), dict):
        bits.update({k: int(v) for k, v in mf["bits"].items() if k in FRAME_BITS})
        src["bits"] = "catalogue"
    else:
        src["bits"] = "default"
    bands = {k: list(v) for k, v in BAND_DEFAULTS.items()}
    if isinstance(nb.get("bands"), dict):
        for k in BAND_DEFAULTS:
            if k in nb["bands"]:
                bands[k] = [_num(nb["bands"][k][0], cid + " band"), _num(nb["bands"][k][1], cid + " band")]
        src["bands"] = "catalogue"
    else:
        src["bands"] = "default"
    return {"designation": cid, "peak_Nm": peak, "rated_Nm": rated, "no_load_rad_s": w_nl,
            "knee_rad_s": min(w_knee, w_nl), "frame_ranges": fr, "frame_bits": bits, "nominal_hinge": nh,
            "hinge_bands": bands, "envelope_rad_s_Nm": env, "protection": prot, "sources": src}


def drive_rules_text():
    """The drive rules as printed for the engineer (bench manual, description contract)."""
    p = PROTECTION_DEFAULTS
    return ("Where a module's catalogue entry states no figure of its own: its speed-torque envelope is the peak "
            "torque up to the rated speed (%.0f %% of the no-load speed where no rated speed is published), then "
            "falling linearly to zero at the no-load speed; its thermal protection integrates "
            "dh/dt = ((u / rated torque)^2 - h) / tau with tau = %.0f s and trips at h = %.2f (a trip is cleared at "
            "homing once h is below %.2f); its overspeed protection trips above %.2f times the no-load speed; the "
            "bands of its back-drive figures are %s times the nominal value."
            % (100 * KNEE_SHARE, p["thermal_time_constant_s"], p["thermal_trip"], p["reset_below"],
               p["overspeed_factor"], ", ".join("%s %s-%s" % (k, v[0], v[1]) for k, v in BAND_DEFAULTS.items())))
