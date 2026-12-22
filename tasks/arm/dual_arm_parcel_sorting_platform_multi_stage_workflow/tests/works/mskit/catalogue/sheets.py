"""Plain data sheets of the catalogue's modules, rendered from catalogue.json (one markdown text per module).

    python -m mskit.catalogue.sheets <out dir>      writes <out dir>/<id>.md and <out dir>/index.md
"""
import os
import sys

from . import load_catalogue

LABELS = [
    ("rated_torque_Nm", "Rated torque", "N m"), ("peak_torque_Nm", "Peak torque", "N m"),
    ("rated_speed_rpm", "Rated speed", "rpm"), ("no_load_speed_rpm", "No-load speed", "rpm"),
    ("reduction", "Reduction ratio", ": 1"), ("mass_kg", "Mass", "kg"), ("outer_diameter_m", "Outer diameter", "m"),
    ("height_m", "Height", "m"), ("rated_voltage_V", "Rated voltage", "V"), ("rated_current_A", "Rated current", "A"),
    ("peak_current_A", "Peak current", "A"), ("pole_pairs", "Pole pairs", ""), ("phase_resistance_ohm", "Phase resistance", "ohm"),
    ("phase_inductance_H", "Phase inductance", "H"), ("rotor_inertia_kg_m2", "Rotor inertia", "kg m^2"),
    ("reflected_inertia_kg_m2", "Rotor inertia at the output (x reduction^2)", "kg m^2"),
    ("speed_torque_test", "Speed-torque test (24 V)", ""),
]


def _v(x):
    if isinstance(x, float):
        return "%.6g" % x
    return str(x)


def joint_module_sheet(cid, m):
    f = m["figures"]
    L = ["# %s" % m["designation"], "", "Joint module, maker %s, catalogue id `%s`." % (m["maker"], cid), "",
         "| figure | value | unit |", "|---|---|---|"]
    for k, lab, unit in LABELS:
        if k in f:
            L.append("| %s | %s | %s |" % (lab, _v(f[k]), unit))
    nb = m["nominal_backdrive"]
    L += ["", "## Nominal back-drive at the output", "",
          "| Coulomb friction | %s N m |" % _v(nb["coulomb_friction_Nm"]), "|---|---|",
          "| Viscous damping | %s N m s/rad |" % _v(nb["viscous_damping_Nm_s_per_rad"]),
          "| Armature (reflected rotor inertia of the model) | %s kg m^2 |" % _v(nb["armature_kg_m2"])]
    dr = m["drive"]
    mit = dr["mit_frame"]
    L += ["", "## Drive", "", "- Interface: %s; modes: %s." % (dr["interface"], ", ".join(dr["modes"])),
          "- MIT frame: position within +-%s rad, speed within +-%s rad/s, torque within +-%s N m, Kp %s to %s, Kd %s to %s."
          % (_v(mit["p_max_rad"]), _v(mit["v_max_rad_s"]), _v(mit["t_max_Nm"]), _v(mit["kp_range"][0]), _v(mit["kp_range"][1]),
             _v(mit["kd_range"][0]), _v(mit["kd_range"][1]))]
    if dr.get("command_note"):
        L.append("- Command range: %s." % dr["command_note"])
    env = dr.get("envelope_rad_s_Nm")
    if env:
        L.append("- Speed-torque envelope (the torque the module delivers at a speed; %s): %s (rad/s, N m), linear between "
                 "the points; above the last point nothing." % (dr.get("envelope_source", ""), "; ".join("(%s, %s)" % (_v(a), _v(b)) for a, b in env)))
    pr = dr.get("protection")
    if pr:
        L += ["", "## Protection settings of the works' drive", "",
              "- Thermal: the drive integrates dh/dt = ((torque / rated torque)^2 - h) / tau with tau = %s s and trips at h = %s: the "
              "joint goes limp and the run in progress ends with a protection event; a trip is cleared at homing once h is below %s."
              % (_v(pr["thermal_time_constant_s"]), _v(pr["thermal_trip"]), _v(pr["reset_below"])),
              "- Overspeed: the drive trips above %s x the no-load speed (%s rad/s)." % (_v(pr["overspeed_factor"]),
                                                                                    _v(pr["overspeed_factor"] * f["no_load_speed_rpm"] * 0.10471975511965977))]
    g = m["geometry"]
    L += ["", "## Geometry", "",
          "- Module frame: origin at the centre of the output face, z the face's outward normal (the case lies at z <= 0).",
          "- Case mesh: `%s` (m, module frame); collision pieces: `%s`." % (g["case_mesh"], g["case_collision"]),
          "- Output flange (the works' model): disc radius %s m, %s m thick, bolt pattern of %s deg pitch; flange body %s kg."
          % (_v(g["output_disc_radius_m"]), _v(g["output_disc_thickness_m"]), _v(g["bolt_pitch_deg"]), _v(g["output_flange_mass_kg"])),
          "- Bolt circle: %s." % (("%s m" % _v(g["bolt_circle"])) if g.get("bolt_circle") else g.get("bolt_circle_note", "not published")), ""]
    return "\n".join(L)


def _fingers_line(fi):
    if "bodies" in fi:
        parts = ["%s finger: hinge at %s m, axis %s, range %s rad, %s kg (centre %s m), meshes %s, pads `%s`"
                 % (b["name"], b["hinge_point_m"], b["axis"], b["range_rad"], _v(b["mass_kg"]), b["com_m"],
                    ", ".join("`%s`" % v for _k, v in sorted(b["visual"].items())), b["collision"]) for b in fi["bodies"]]
        L = ["- Fingers (positions in the hand frame at the closed posture; %s): %s; fingertips %s m from the hand frame's origin."
             % ("the second finger's angle equals the first's" if (fi.get("coupling") or {}).get("second_equals_first") else fi.get("coupled"),
                "; ".join(parts), fi.get("fingertip_distance_m"))]
        p = fi.get("palm")
        if p:
            L.append("- The hand without its fingers: %s kg, centre %s m (%s)." % (_v(p["mass_kg"]), p["com_m"], fi.get("mass_rule", "")))
            if p.get("collision"):
                L.append("- The hand without its fingers, collision pieces `%s`: %s." % (p["collision"], p.get("collision_rule", "")))
            if p.get("visual"):
                L.append("- The hand without its fingers, meshes %s." % ", ".join("`%s`" % v for _k, v in sorted(p["visual"].items())))
        for b in fi["bodies"]:
            if b.get("collision_rule"):
                L.append("- The %s finger's collision pieces: %s." % (b["name"], b["collision_rule"]))
        op = fi.get("opening")
        if op:
            L.append("- Opening (measured on the fingers' collision pieces): the fingers touch when closed (gap %s m); at the "
                     "open end of their range the smallest gap between them is %s m and the open fingers span %s m across; the "
                     "fingertips reach hand z %s m." % (_v(op["closed_gap_m"]), _v(op["open_gap_m"]), _v(op["open_span_m"]),
                                                         _v(op["fingertip_z_m"])))
        fc = (op or {}).get("fingertip_by_command")
        if fc:
            cs, ws = [_v(c) for c in fc["commands"]], ["%.1f" % (w * 1000.0) for w in fc["opening_m"]]
            L.append("- Fingertip opening by command (the fingers at the angle the command gives, no load; %s): at the "
                     "commands %s and %s the fingertip opening is %s and %s mm." % (
                         fc["what"].split(": ", 1)[-1], ", ".join(cs[:-1]), cs[-1], ", ".join(ws[:-1]), ws[-1]))
        oh = fi.get("open_hand")
        if oh:
            L.append("- The open hand, collision pieces `%s`: %s." % (oh["collision"], oh["what"]))
        dv = fi.get("drive")
        if dv:
            L.append("- Finger drive: %s on the first finger's hinge, kp %s N m/rad, kv %s N m s/rad, torque within %s N m, command "
                     "range %s rad; hinge damping %s N m s/rad, friction %s N m; module %s." % (dv["kind"], _v(dv["kp"]), _v(dv["kv"]),
                                                                                               dv["torque_range_Nm"], dv["ctrl_range_rad"],
                                                                                               _v(dv["hinge_damping_Nm_s_per_rad"]),
                                                                                               _v(dv["hinge_frictionloss_Nm"]), dv.get("module")))
        cm = fi.get("command")
        if cm:
            L.append("- Command 0 to 1: 0 = %s; 1 = %s (%s)." % (cm["0"], cm["1"], cm["map"]))
        pc = fi.get("pad_contact")
        if pc:
            L.append("- Pads: %s (contact dimension %s, torsional friction %s)." % (pc["what"], pc["condim"], _v(pc["torsional_friction"])))
        return "\n".join(L)
    return "- Fingers: hinges at %s m, axes %s, range %s rad, %s; fingertips %s m from the hand frame's origin." % (
        fi["hinge_points_m"], fi["hinge_axes"], fi["range_rad"], fi["coupled"], fi["fingertip_distance_m"])


def end_effector_sheet(eid, e):
    f = e["figures"]
    t = e["tool_frame"]
    fi = e["fingers"]
    L = ["# %s" % e["designation"], "", "End effector, catalogue id `%s`; drive: joint module `%s`." % (eid, e["drive_module"]), "",
         "| figure | value |", "|---|---|", "| Mass (hand and drive) | %s kg |" % _v(f["mass_kg"]), "| Fingers | %s |" % f["fingers"],
         "| Camera | %s |" % f["camera"], "", "## Frames", "",
         "- %s." % e["frame"].capitalize(),
         "- Tool frame (%s): position %s m, z %s, x %s (in the hand frame)." % (t.get("what", "tool"), t["pos_m"], t["z_axis"], t["x_axis"]),
         "- Grasp point: %s m." % e.get("grasp_point_m"),
         _fingers_line(fi),
         "- Mounting: %s; mount face at %s m with the module's output normal %s (%s)." % (e["mount"], e["mount_face"]["point_m"],
                                                                                  e["mount_face"]["module_output_normal"], e["mount_face"]["what"]),
         "", "## Meshes", ""]
    for bn, b in e["bodies"].items():
        L.append("- %s: %s; collision pieces `%s`; mass %s kg, centre %s m." % (bn, ", ".join("`%s`" % v for v in b["meshes"].values()),
                                                                              b["collision"], _v(b["mass_kg"]), b["com_m"]))
    L.append("")
    return "\n".join(L)


def render_all(cat=None):
    cat = cat or load_catalogue()
    out = {}
    for cid, m in cat["joint_modules"].items():
        out[cid] = joint_module_sheet(cid, m)
    for eid, e in cat["end_effectors"].items():
        out[eid] = end_effector_sheet(eid, e)
    idx = ["# Catalogue", "", "| id | kind | rated / peak torque (N m) | mass (kg) |", "|---|---|---|---|"]
    for cid, m in cat["joint_modules"].items():
        idx.append("| `%s` | joint module | %s / %s | %s |" % (cid, _v(m["figures"]["rated_torque_Nm"]), _v(m["figures"]["peak_torque_Nm"]), _v(m["figures"]["mass_kg"])))
    for eid, e in cat["end_effectors"].items():
        idx.append("| `%s` | end effector | - | %s |" % (eid, _v(e["figures"]["mass_kg"])))
    out["index"] = "\n".join(idx) + "\n"
    return out


def main(argv):
    d = argv[1]
    os.makedirs(d, exist_ok=True)
    for k, v in render_all().items():
        with open(os.path.join(d, "%s.md" % k.replace(" ", "_")), "w") as f:
            f.write(v)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
