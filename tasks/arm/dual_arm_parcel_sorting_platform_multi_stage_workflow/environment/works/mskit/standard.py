"""The works' build standard: `standard.json` (the numbers) and its reading text `standard.md` (generated from it).

    std = load_standard()
    text = render_markdown(std)          # the text of standard.md
    python -m mskit.standard --write     # regenerates standard.md beside standard.json
    python -m mskit.cellrules --b10 [--keep]
                                         # regenerates rule B10 in standard.json from the assembly cell's package
                                         # (its rule text for the standard and its tables; the works' side, where the
                                         # cell's package is at hand), then standard.md

Rule B10 (the cell's grasp, reach and posture rule) is generated from the cell's package: the text is the one block
the cell's package exports for the standard, and B10 prints every key of the cell's three tables (the grasp check's,
the bench plan's and the cell's own) that the text names, with its number read from the tables, so a changed number
or a key the text adds is a regeneration and no edit. The text says what each assembly note is; beside it the standard
prints (`assembly.notes`) where the review gives the notes, the form of a row and the meaning of a key whose meaning
the text does not give, only in a build whose cell gives the notes.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "standard.json")


def load_standard(path=None):
    """the build standard (`path`: another standard file, for the works' development regime only)"""
    with open(path or PATH) as f:
        return json.load(f)


def digest(path=None):
    with open(path or PATH, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# the standard's names of the cell's three tables: the grasp and reach check, the bench plan, the cell's mates and
# coupling (the tables themselves are the cell's; the works' review module reads them)
B10_TABLE_NAMES = ("grasp", "bench", "cell")


def b10_entry(t, rule_text):
    """standard.json's rule B10: the assembly cell's rule text, and of the cell's three tables every key the text names
    with its number, as they are in the cell's package"""
    text = " ".join(str(rule_text).split()).rstrip(".")
    return {"item": "cell.rest_reach", "rule": text, "tables": {k: t[k] for k in B10_TABLE_NAMES},
            "what": "every number of the cell's own check that the rule's text names"}


def _table_lines(prefix, v):
    out = []
    if isinstance(v, dict):
        for k in sorted(v):
            out += _table_lines("%s.%s" % (prefix, k) if prefix else k, v[k])
    else:
        out.append((prefix, v))
    return out


def _fmt(v):
    if isinstance(v, float):
        return ("%.6g" % v)
    if isinstance(v, list):
        return "[" + ", ".join(_fmt(x) for x in v) + "]"
    return str(v)


def render_markdown(std):
    L = []
    A = L.append
    A("# %s" % std["title"])
    A("")
    A("This text is generated from `standard.json` (format `%s`); the numbers there are the ones the works apply." % std["format"])
    A("Units: SI (m, kg, s, rad); a key ending in `_deg` is in degrees.")
    A("")
    t = std["topology"]
    A("## 1. Robot topology")
    A("")
    A("- Two arms, `left` and `right`; the left arm on the %s." % t["left_arm_side"])
    A("- %d to %d %s joints per arm, named `%s`." % (t["joints_per_arm"][0], t["joints_per_arm"][1], t["joint_kind"], t["joint_names"]))
    A("- Every joint is driven by %s; one end effector per arm, %s." % (t["every_joint_driven_by"], t["end_effector_mount"]))
    A("- The structural parts are your own solids. One fixed unit named `%s` (the base) is pre-assembled by the works." % t["base_unit"])
    if t.get("base_unit_rigid"):
        A("- %s (item `units.base_rigid`)." % (t["base_unit_rigid"][:1].upper() + t["base_unit_rigid"][1:]))
    if t.get("serial_chain"):
        A("- %s (item `topology.chain`)." % (t["serial_chain"][:1].upper() + t["serial_chain"][1:]))
    A("- A loose unit holds at most %d joint modules and, per arm, at most %d joint inside it (a module driving a hinge of the unit)."
      % (t["max_joint_modules_per_loose_unit"], t["max_internal_joints_per_unit_per_arm"]))
    A("")
    A("## 2. Frames")
    A("")
    for k, v in std["frames"].items():
        A("- **%s**: %s." % (k.replace("_", " "), v))
    A("")
    A("## 3. Materials, hardware, minimum wall")
    A("")
    A("| material | density (kg/m^3) | class | minimum wall (mm) | yield (MPa) | Young's modulus (GPa) | what |")
    A("|---|---|---|---|---|---|---|")
    for k, v in std["materials"].items():
        A("| `%s` | %s | %s | %s | %s | %s | %s |" % (k, _fmt(v["density_kg_m3"]), v["class"], _fmt(v["min_wall_m"] * 1000),
                                                   _fmt(v["yield_Pa"] / 1e6), _fmt(v["E_Pa"] / 1e9), v["what"]))
    hw = std["hardware"]
    A("")
    A("- Hardware: %s; material `%s`, at most %s kg per solid, exempt from the minimum wall; %s, at most %s (%s)."
      % (hw["what"], hw["material"], _fmt(hw["max_mass_kg_per_solid"]), hw["share_how"], _fmt(hw["max_share_of_link"]), hw["calibration"]))
    if hw.get("counts_where"):
        A("- Where hardware counts: %s." % hw["counts_where"])
    mw = std["solids"]["min_wall"]
    A("- Minimum wall: %s. A solid passes when at most %s of %d samples are thinner than its material's minimum less %s mm."
      % (mw["how"], _fmt(mw["max_thin_share"]), mw["samples_per_solid"], _fmt(mw["tolerance_m"] * 1000)))
    A("")
    s = std["solids"]
    c = s["closed"]
    A("## 4. Files")
    A("")
    A("- Solid formats: %s; %s." % (", ".join(s["formats"]), s["units_note"]))
    A("- Closed solids: open boundary at most %s mm per solid file, vector area at most %s of the area, shells enclosing "
      "no material at most %s of the volume (%s)." % (_fmt(c["max_open_boundary_m"] * 1000), _fmt(c["max_vector_area_rel"]),
                                                      _fmt(c["max_negative_volume_share"]), c["why"]))
    A("- Caps: %d bytes per file, %d triangles per file and per body, %d files and %d bytes per release; design.json at most %d bytes, "
      "JSON nested at most 32 levels, no NaN or infinity." % (s["max_file_bytes"], s["max_triangles_per_file"], s["max_files"],
                                                              s["max_release_bytes"], s["max_design_json_bytes"]))
    kf = std["kit_files"]
    A("- The compiled kit holds at most %d files and %d bytes (%s); a release whose kit would hold more is refused (rule "
      "`compile`)." % (kf["max_files"], kf["max_bytes"], kf["why"]))
    A("- Mesh files: %s." % s["mesh_files"])
    nm = std["names"]
    A("- Names: %s match `%s`; joints: %s." % (nm["applies_to"], nm["pattern"], nm["joints"]))
    A("")
    u = std["units_rules"]
    A("## 5. Units and assembly by the cell")
    A("")
    A("- A loose unit weighs at most %s kg (the works compute it)." % _fmt(u["loose_unit_max_mass_kg"]))
    A("- Its smallest width is at most %s m: %s." % (_fmt(u["loose_unit_max_min_width_m"]), u["min_width_how"]))
    A("- Every loose unit is moved by %s." % u["every_loose_unit_moved_by"])
    if "loose_units_cap" in u:
        A("- A compiled kit holds at most %d loose units: %s (item `units.loose_cap`)." % (u["loose_units_cap"], u["loose_units_cap_how"]))
    A("- Insertion: %s." % u["insertion"])
    A("- The base unit is held by %s." % u["base_unit_held_by"])
    if u.get("unit_is"):
        A("- What a unit can be (the design format's limits): %s." % u["unit_is"])
    if u.get("one_piece"):
        A("- %s." % (u["one_piece"][:1].upper() + u["one_piece"][1:]))
    A("")
    m = std["mates"]
    f = m["flange"]
    A("## 6. Mates")
    A("")
    A("- **flange**: %s. Frame: %s. Tolerances %s mm, %s deg, axial %s mm; weight %s; bolt pitch %s deg: it fastens only "
      "within the angular tolerance of a bolt position and counts as mounted only at the design's bolt position (the "
      "multiple of the pitch nearest to the mate's design clock, %s deg)." % (
          f["what"], f["frame"], _fmt(f["tol_pos_mm"]), _fmt(f["tol_ang_deg"]), _fmt(f["axial_tol_mm"]), _fmt(f["weight"]),
          _fmt(f["bolt_pitch_deg"]), _fmt(f["design_clock_deg"])))
    p = f["pad"]
    A("  - Pad: %s. At least %s of the disc in contact (band %s mm), penetration at most %s mm."
      % (p["how"], _fmt(p["min_contact_share"]), _fmt(p["contact_band_m"] * 1000), _fmt(p["max_penetration_m"] * 1000)))
    st = m["seat"]
    A("- **seat**: %s. Tolerances %s mm, %s deg; weight %s when the moved unit holds a joint module, else %s."
      % (st["what"], _fmt(st["tol_pos_mm"]), _fmt(st["tol_ang_deg"]), _fmt(st["weight_module"]), _fmt(st["weight_part"])))
    if st.get("contact"):
        sc = st["contact"]
        A("  - Contact (rule `mates.seat_contact`, item `mate.<id>.contact`): %s; minimum %s mm^2."
          % (sc["how"][:1].upper() + sc["how"][1:], _fmt(sc["min_area_m2"] * 1e6)))
    A("- Requires: %s." % m["requires"])
    A("- Order: %s." % m["order"])
    A("- Co-weld: %s." % m["co_weld"])
    A("")
    e = std["exclusions"]
    A("## 7. Contact exclusions")
    A("")
    A("- Automatic: %s." % "; ".join(e["automatic"]))
    A("- Declared: %s." % e["declared"])
    A("")
    ph = std["physics"]
    A("## 8. Physics the works derive (a release states none of it)")
    A("")
    for k, v in ph.items():
        A("- **%s**: %s." % (k.replace("_", " "), v))
    A("")
    co = std["collision"]
    dp, wp = co["designer_pieces"], co["works_pieces"]
    A("## 9. Collision pieces")
    A("")
    A("- Your pieces (optional, `collision/`): at most %d per body, %d vertices each. They are taken for a body only when they "
      "cover it: at most %s of the body's surface farther than %s mm from the pieces, no point of it farther than %s mm, and no "
      "piece reaching more than %s mm outside the body (%s; %d surface samples). %s." % (
          dp["max_pieces_per_body"], dp["max_vertices_per_piece"], _fmt(dp["max_far_share"]), _fmt(dp["near_m"] * 1000),
          _fmt(dp["max_cover_m"] * 1000), _fmt(dp["max_overhang_m"] * 1000), dp["how"], dp["samples"],
          dp["why"][:1].upper() + dp["why"][1:]))
    A("- Otherwise the works decompose the body: %s, threshold %s, at most %d pieces, seed %d (inside the design review's "
      "own limits, section 14)." % (wp["method"], _fmt(wp["threshold"]), wp["max_convex_hull"], wp["seed"]))
    A("- Modules: %s." % co["module_pieces"])
    A("- Split: %s (cell %s mm)." % (co["split"]["how"], _fmt(co["split"]["cell_m"] * 1000)))
    A("")
    it = std["interference"]
    A("## 10. Interference")
    A("")
    A("- At most %s mm of penetration between %s, at: %s. %s." % (_fmt(it["max_penetration_m"] * 1000), it["pairs"], "; ".join(it["postures"]), it["how"]))
    A("- Between the two links of one joint at most %s mm (rule interference.*)." % _fmt(it["max_penetration_adjacent_m"] * 1000))
    A("- At park, links that are not neighbours keep a gap of at least %s mm between their collision pieces (%s)."
      % (_fmt(it["park_gap_m"] * 1000), it["park_gap_why"]))
    jn = std["joints"]
    A("- Joint axis and module: at most %s deg between the joint axis and the module's output axis, the output face centre "
      "at most %s mm from the axis line." % (_fmt(jn["axis_to_module"]["max_angle_deg"]), _fmt(jn["axis_to_module"]["max_line_distance_m"] * 1000)))
    A("- Joint range: %s." % jn["range"])
    A("")
    ins = std["install"]
    A("## 11. Installation at the site (the bay, the plate, the riser, the keep-outs)")
    A("")
    A("- %s; the site's facts are in %s." % (ins["rule"][:1].upper() + ins["rule"][1:], ins["site_sheet"]))
    for k, v in ins["items"].items():
        A("  - `%s`: %s." % (k, v))
    A("")
    stc = std["structure"]
    A("## 12. Structure")
    A("")
    A("- At the stations, for each arm and each joint, the link it moves carries its load along the segment from that "
      "joint's pivot to the next joint's pivot (the last link: to the tool point). %s." % (stc["sections_rule"][:1].upper() + stc["sections_rule"][1:]))
    A("- At %d stations evenly spread over the middle 80 %% of the segment, the link's made structural solids (at the "
      "stations hardware and modules are excluded) are cut by the plane normal to the segment; the section is measured on "
      "the solids filled as voxels of %s mm (or 1/%d of the link's largest extent when coarser): the cells within half a "
      "cell of the plane." % (stc["stations_per_link"], _fmt(stc["section_pitch_m"] * 1000), stc["max_cells"]))
    A("- Loads at a station: the weight of everything outboard of it (the works' masses, the design zero) together "
      "with the rated payload at the tool point, and together with the rated push at the tool point, each in turn "
      "along +-x, +-y, +-z of R (any orientation of the arm).")
    A("- Bending stress at a station: the largest over the section's cells (biaxial bending about the section's centroid); "
      "it must stay below the material's yield / %s (the weakest made material of the link) (rule `structure.stress`, items "
      "`structure.<joint>.stress`)." % _fmt(stc["safety_factor"]))
    A("- Tool deflection: the static deflection of the tool point under the rated payload (unit-load method over the "
      "stations; spans without made structure rigid), the worst of the six directions: at most %s mm (rule "
      "`structure.deflection`, items `structure.<arm>.deflection`)." % _fmt(stc["tool_deflection_max_m"] * 1000))
    if stc.get("one_piece"):
        o = stc["one_piece"]
        A("- **One piece** (rule `solids.one_piece`, items `unit.<unit>.one_piece` and `link.<link>.one_piece`): %s; "
          "min_largest_share %s." % (o["how"][:1].upper() + o["how"][1:], _fmt(o["min_largest_share"])))
    if stc.get("module_mount"):
        o = stc["module_mount"]
        A("- **A joint module is mounted** (rule `structure.module_mount`, item `structure.<case body>.mount`): %s; points "
          "%d, points_per_mesh_min %d, seed %d, the band %s mm, min_area_m2 %s (%s mm^2), distance_reported_up_to_m %s." % (
              o["how"][:1].upper() + o["how"][1:], o["points"], o["points_per_mesh_min"], o["seed"],
              _fmt(std["mates"]["flange"]["pad"]["contact_band_m"] * 1000), _fmt(o["min_area_m2"]), _fmt(o["min_area_m2"] * 1e6),
              _fmt(o["distance_reported_up_to_m"])))
    if stc.get("neck"):
        o = stc["neck"]
        A("- **The narrowest section** (rule `structure.neck`, item `structure.<joint>.neck`): %s; max_material_cells %d, "
          "section_pitch_m %s, max_cells %d, safety_factor %s." % (o["how"][:1].upper() + o["how"][1:], o["max_material_cells"],
                                                                  _fmt(stc["section_pitch_m"]), stc["max_cells"], _fmt(stc["safety_factor"])))
    A("")
    A("## 13. The requirements review's BOM")
    A("")
    A("- %s." % (std["bom"]["rule"][:1].upper() + std["bom"]["rule"][1:]))
    A("")
    rv = std["review"]
    A("## 14. The reviews' own limits")
    A("")
    A("- Requirements review: at most %d CPU seconds and %d bytes of address space; the works' wall guard of it %d s. "
      "Design review: at most %d CPU seconds and %d bytes of address space; the works' wall guard of it %d s. These are "
      "the gates' own limits of their review process (the same numbers)."
      % (rv["review01"]["max_cpu_seconds"], rv["review01"]["memory_bytes"], rv["review01"]["guard_wall_s"],
         rv["review02"]["max_cpu_seconds"], rv["review02"]["memory_bytes"], rv["review02"]["guard_wall_s"]))
    A("- %s. The same hand-in always gives the same answer." % (rv["how"][:1].upper() + rv["how"][1:]))
    A("- Where the limits come from: %s." % rv["calibration"])
    A("")
    asm = std["assembly"]
    A("## 15. Assembly by the works' cell (checked at the design review)")
    A("")
    A("- %s." % (asm["what"][:1].upper() + asm["what"][1:]))
    for k, v in asm["cell"].items():
        A("- The cell's %s: %s." % (k.replace("_", " "), v))
    for k, v in asm["rules"].items():
        A("- **%s** (%s): %s." % (k, ", ".join("`%s`" % i for i in (v.get("items") or [v["item"]])), v["rule"][:1].upper() + v["rule"][1:]))
        if v.get("tables"):
            A("  The cell's numbers of rule %s (%s), key by key:" % (k, v.get("what", "")))
            for tn, tv in sorted(v["tables"].items()):
                for key, val in _table_lines("", tv):
                    A("  - `%s` `%s`: %s" % (tn, key, _fmt(val) if not isinstance(val, list) else "[" + ", ".join(_fmt(x) for x in val) + "]"))
    pr = asm["promises"]
    A("")
    A("What the assembly part of the design review shows, and what it does not:")
    A("")
    if pr.get("shows"):
        A("- %s:" % (pr["shows"][:1].upper() + pr["shows"][1:]))
    for k in ("a", "b", "c"):
        A("- (%s) %s." % (k, pr[k][:1].upper() + pr[k][1:]))
    A("- Not shown: %s." % pr["not"])
    A("")
    nt = asm.get("notes")
    if nt:
        A("The assembly notes (`assembly_notes` in the design review's report): %s." % nt["what"])
        if nt.get("keys"):
            A("The key%s of a row whose meaning rule B10's text does not give:" % ("" if len(nt["keys"]) == 1 else "s"))
            A("")
            for k, v in nt["keys"].items():
                A("- `%s`: %s." % (k, v))
        A("")
    A("- The checker: %s." % asm["checker"])
    A("- Where the numbers come from: %s." % asm["calibration"])
    A("")
    return "\n".join(L)


if __name__ == "__main__":
    if "--write" in sys.argv:
        with open(os.path.join(HERE, "standard.md"), "w") as fh:
            fh.write(render_markdown(load_standard()))
    else:
        sys.stdout.write(render_markdown(load_standard()))
