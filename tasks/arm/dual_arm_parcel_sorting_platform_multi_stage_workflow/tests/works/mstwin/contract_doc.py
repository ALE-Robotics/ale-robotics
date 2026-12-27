"""The twin contract as the agent reads it (``contract.md``), written from the constants the works enforce: the rules
of ``contract.json``, the gate's own constants (``gate06``) and the measured numbers of the error-budget study
(``study.json``). Every number in the text is taken from the constant it states (the record of numbers keeps each
one with its source), so the document and the code cannot drift apart.

    python -m mstwin.contract_doc [--check]       writes contract.md beside this file (--check: compares only)
"""

from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DOC = os.path.join(HERE, "contract.md")
STUDY_RECORD = os.path.join(HERE, "study.json")
# where the agent finds each file (under given/)
WHERE = {"contract_md": "twin/contract.md", "contract_json": "twin/contract.json", "checker": "tools/check_twin.py",
         "child": "tools/handin_child.py", "standard": "tools/standard.py", "survey": "site/survey/survey.json",
         "datasheet": "site/datasheet.md", "site_public": "site/site_public.json"}

# the error-budget study's noise classes (the study's script reads them from here; the contract prints them from the
# study's record): the photographs' localisation in pixels, the frame's realisation (origin in mm, heading in deg),
# the target board's corners in pixels
STUDY = {"draws": 40, "careful": {"photo_px": 0.7, "origin_mm": 0.5, "frame_deg": 0.04, "corner_px": 0.25},
         "typical": {"photo_px": 1.5, "origin_mm": 1.0, "frame_deg": 0.10, "corner_px": 0.6},
         "rough": {"photo_px": 4.0, "origin_mm": 3.0, "frame_deg": 0.30, "corner_px": 1.5},
         "careful_pass_at_least": 38, "rough_pass_at_most": 2}


class _Numbers(object):
    """Each number printed, with the constant it comes from."""

    def __init__(self):
        self.used = []

    def __call__(self, value, source, fmt="%g", scale=1.0):
        v = value * scale
        text = "%d" % int(round(v)) if float(v).is_integer() else fmt % v
        self.used.append({"text": text, "value": v, "source": source})
        return text


def _mm(n, v, src):
    return n(v, src, "%g", 1000.0)


def study_record():
    """The error-budget study's measured numbers (study.json)."""
    with open(STUDY_RECORD) as fh:
        return json.load(fh)


def _list(words):
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def contract_markdown():
    """(the contract's text, the record of its numbers)."""
    from . import gate06 as G
    with open(os.path.join(HERE, "contract.json")) as fh:
        C = json.load(fh)
    n = _Numbers()
    F, E, Nm, K, L, R, SJ = (C[k] for k in ("files", "elements", "numbers", "caps", "limits", "ranges", "site_json"))
    cams = C["names"]["cameras"]
    B = G.BANDS
    out = []
    w = out.append
    w("# The twin contract: a simulation twin of the label-facing station\n")
    w("Before your robot goes to the site you rebuild the station as a simulation twin of your own. Nobody gives you a "
      "model of the station or its as-installed dimensions: you have the site survey pack (`given/%s` with its "
      "photographs, camera frames and clips), the product data sheet (`given/%s`, also in the pack as "
      "`station_datasheet.md`) and the site description (`given/%s`). The works accept the twin by how well it "
      "stands in for the station where your robot's job depends on it. This file (`given/%s`) says what to hand in "
      "and how it is judged; `given/%s` holds the same rules as data and `given/%s` checks a hand-in against "
      "them.\n" % (WHERE["survey"], WHERE["datasheet"], WHERE["site_public"], WHERE["contract_md"],
                   WHERE["contract_json"], WHERE["checker"]))
    w("## 1. What you hand in\n")
    w("Put these files in `handin/environment/` and submit the stage `environment`:\n")
    w("* `station.xml`: one MJCF file for %s, in the station frame S of `survey.json` (metres; the angles of "
      "`euler` and `axisangle` in degrees unless the file's `compiler` element says `angle=\"radian\"`; a camera's "
      "`fovy` always in degrees)." % C["simulator"])
    w("* `site.json`: the installed cameras' models and the belt's travel direction (section 3).")
    w("* optionally mesh files and textures (%s) in sub-folders, referenced by plain relative paths (no absolute "
      "path, no `..`).\n" % ", ".join("`%s`" % e for e in F["asset_extensions"]))
    w("At most %s files and %s bytes in all; `station.xml` at most %s bytes, `site.json` at most %s bytes. No other "
      "kind of file.\n" % (n(F["max_files"], "files.max_files"), n(F["max_total_bytes"], "files.max_total_bytes"),
                           n(F["max_xml_bytes"], "files.max_xml_bytes"),
                           n(F["max_site_json_bytes"], "files.max_site_json_bytes")))
    w("## 2. What `station.xml` must contain\n")
    w("| element | name | what it is |")
    w("|---|---|---|")
    w("| geom (plane or box), a collision geom | `%s` | the hall floor: its top at the floor's level |"
      % C["names"]["floor_geom"])
    w("| body, child of the world body | `%s` | the belt: it carries one collision geom and one joint |"
      % C["names"]["belt_body"])
    w("| slide joint of `%s` | `%s` | its axis is the belt's travel direction (downstream), in S |"
      % (C["names"]["belt_body"], C["names"]["belt_joint"]))
    w("| box geom of `%s`, a collision geom | `%s` | its top face is the belt's top surface along the whole top run, "
      "as wide as the belt |" % (C["names"]["belt_body"], C["names"]["belt_geom"]))
    w("| actuator (optional) | `%s` | a `velocity` or `general` actuator on `%s`, for your own simulations |"
      % (C["names"]["belt_actuator"], C["names"]["belt_joint"]))
    w("| box site | `setdown_zone` | spans the set-down zone along the belt. What is read of it: the place of "
      "the site's centre along your belt's travel (the horizontal axis of your `%s` box that is nearest to the station "
      "frame's y, downstream positive), and the site's half size on its own axis that runs most nearly "
      "along the travel; its ends are that place less and plus that half size, on your belt's centre line. Where "
      "the site lies across the belt, its height, its extent across and how it is turned or tilted are not read |"
      % C["names"]["belt_geom"])
    w("| box site | `indexing_zone` | spans the indexing zone along the belt, read as `setdown_zone` |")
    w("| site | `scan_line` | on the scan line. What is read of it: the place along your belt's travel of the "
      "site's centre, on your belt's centre line; where the site lies across the belt, its height and how it is "
      "turned are not read |")
    w("| camera | %s | the two fixed station cameras as installed: `mode=\"fixed\"`, `fovy` from the installed "
      "focal length, %s |\n" % (", ".join("`%s`" % c for c in cams),
                                 ", ".join("`resolution=\"%s %s\"` (%s)" % (n(W, "names.cameras.%s" % c),
                                                                             n(H, "names.cameras.%s" % c), c)
                                           for c, (W, H) in cams.items())))
    w("A collision geom is one whose `contype` or `conaffinity` is not zero. Sites and cameras are fixed to the "
      "station (not on the belt body). Every other collision geom is the station's **structure**: the conveyor's "
      "frame, legs, rails, guides and lip, the fixed cameras' housings, mounting plates and rods, and the structure "
      "volumes the site description publishes (`site_public.json`, `keep_outs` of kind `structure`: model each as "
      "a solid). The belt's surface box is only the belt: it is never read as structure, so the frame under it must "
      "be modelled as geoms of its own. Model the structure where it stands, as %s. The works read every collision "
      "mesh as the convex hull of its vertices (rays, sweeps and the belt simulation alike): at most %s vertices "
      "each, %s in all. Anything else you want to see may be drawn with `contype=\"0\" conaffinity=\"0\"`.\n"
      % (", ".join(C["collision_geom_types"]), n(K["collision_mesh_vertices"], "caps.collision_mesh_vertices"),
         n(K["collision_mesh_vertices_total"], "caps.collision_mesh_vertices_total")))
    w("Not taken: any joint but `%s` (no robot, no parcels, no free bodies), more than %s actuator, tendons, equality "
      "constraints, sensors, plugins, flexes, skins, mocap bodies, cameras with %s, and any element not on the list "
      "of `contract.json`. Caps: %s bodies, %s geoms, %s collision geoms, %s meshes; nothing farther than %s m from "
      "the origin (geoms, sites, cameras, mesh vertices); elements nested at most %s deep, at most %s elements; the "
      "model's memory (`<size memory>`) at most %s bytes, its buffer of model data at most %s bytes, every other "
      "count of `<size>` at most %s.\n"
      % (C["names"]["belt_joint"], n(K["actuators"], "caps.actuators"),
         ", ".join("`%s`" % a for a in E["forbidden_attributes"]["camera"]), n(K["bodies"], "caps.bodies"),
         n(K["geoms"], "caps.geoms"), n(K["collision_geoms"], "caps.collision_geoms"), n(K["meshes"], "caps.meshes"),
         n(K["extent_m"], "caps.extent_m"), n(E["max_depth"], "elements.max_depth"),
         n(E["max_elements"], "elements.max_elements"), n(K["model_arena_bytes"], "caps.model_arena_bytes"),
         n(K["model_buffer_bytes"], "caps.model_buffer_bytes"), n(K["size_counts"], "caps.size_counts")))
    w("Numbers: every number in an attribute is a plain decimal of at most %s characters and finite; the words %s "
      "and hexadecimal numbers are refused in every attribute; every number of the compiled model must be finite. "
      "A camera's `fovy` lies strictly between %s and %s degrees; its resolution between %s and %s pixels.\n"
      % (n(Nm["max_chars"], "numbers.max_chars"), ", ".join("`%s`" % x for x in Nm["refused_words"]),
         n(R["fovy_deg_open"][0], "ranges.fovy_deg_open"), n(R["fovy_deg_open"][1], "ranges.fovy_deg_open"),
         n(R["camera_resolution_px"][0], "ranges.camera_resolution_px"),
         n(R["camera_resolution_px"][1], "ranges.camera_resolution_px")))
    w("## 3. `site.json`\n")
    w("```json")
    w('{"format": "%s",' % SJ["format"])
    w(' "travel_direction": [x, y, z],')
    w(' "cameras": {"infeed": {"width": ..., "height": ..., "fx": ..., "fy": ..., "cx": ..., "cy": ...,')
    w('                        "T_S_cam": [[...], [...], [...], [0, 0, 0, 1]]},')
    w('             "head":   {"width": ..., "height": ..., "fx": ..., "fy": ..., "cx": ..., "cy": ...,')
    w('                        "T_S_cam": [[...], [...], [...], [0, 0, 0, 1]]}}}')
    w("```\n")
    rg = SJ["ranges"]
    w("`T_S_cam` is the installed camera's pose in S with OpenCV axes (x right, y down, z forward); a pixel (u, v) of "
      "a point at (X, Y, Z) in the camera frame is (fx X / Z + cx, fy Y / Z + cy). Ranges: `width` and `height` "
      "integers from %s to %s; `fx`, `fy` from %s to %s; `cx`, `cy` from %s to %s; every entry of `T_S_cam` and of "
      "`travel_direction` from %s to %s. The file is read strictly: nesting at most %s deep, integers of at most %s "
      "digits, numbers of at most %s characters, every number finite, no key twice. The MJCF cameras must agree with "
      "`site.json` (a camera whose two forms project the same points more than %s px apart in the median is judged as wrong). "
      "`travel_direction` is a unit vector in S (downstream), within %s deg of `%s`'s axis.\n"
      % (n(rg["width"][0], "site_json.ranges.width"), n(rg["width"][1], "site_json.ranges.width"),
         n(rg["fx"][0], "site_json.ranges.fx"), n(rg["fx"][1], "site_json.ranges.fx"),
         n(rg["cx"][0], "site_json.ranges.cx"), n(rg["cx"][1], "site_json.ranges.cx"),
         n(rg["T_S_cam"][0], "site_json.ranges.T_S_cam"), n(rg["T_S_cam"][1], "site_json.ranges.T_S_cam"),
         n(SJ["max_depth"], "site_json.max_depth"), n(SJ["max_int_digits"], "site_json.max_int_digits"),
         n(Nm["max_chars"], "numbers.max_chars"), n(SJ["camera_vs_mjcf_px"], "site_json.camera_vs_mjcf_px"),
         n(SJ["travel_vs_joint_axis_deg"], "site_json.travel_vs_joint_axis_deg"), C["names"]["belt_joint"]))
    w("## 4. How the twin is judged\n")
    w("Each attempt draws its own probe points, rays, sweeps, lines, boxes and times. Only the works' own instruments "
      "run, the same on your twin and on the station as installed; nothing in your file acts except the geometry it "
      "describes. The station as installed is not its drawing: the data sheet's installation drawing places the "
      "conveyor (with everything on it, the zones and lines included) within an installation tolerance, and the "
      "fixed cameras within theirs; the twin is judged against the station as it stands.\n")
    rx, ry, rz = G.REACH["x"], G.REACH["y"], G.REACH["z"]
    w("* **Geometry.** %s. The leg frame in the robot's reach is the one whose posts stand within |y| <= %s m (the "
      "middle one): only its y face is read; its x is given by the mounting plate's front edge and is not graded, "
      "and the leg frames at the belt's ends are not graded as places. Each is read by rays cast against your "
      "collision geoms or from the named elements (the zones and the line from their sites); every ray is checked on "
      "the station to meet the part it reads before anything else, and no ray passes through a published structure "
      "volume." % (_list(G.ITEM_WORDS[k] for k in G.WEIGHTS)[0].upper() + _list(G.ITEM_WORDS[k] for k in G.WEIGHTS)[1:],
                   n(G.REACH["y"][1], "gate06.REACH.y")))
    w("* **Not graded:** %s.\n  These parts stand in your twin all the same where the structure item asks for them."
      % "; ".join(sorted("%s" % v for v in G.NOT_GRADED.values())))
    w("* **Cameras.** Points on and above the belt in each fixed camera's view, projected through your `site.json` "
      "model and through the installed camera: the median pixel error.")
    w("* **Belt motion.** In a standard simulation of the works (fixed contact values whatever your file says), "
      "reference boxes from the parcel population are set on your belt and the works drive your `%s` at drawn speeds "
      "for drawn times, on a running belt or on an indexing belt (the belt halts while a box's centre is inside your "
      "`indexing_zone`); some boxes are pushed across toward a side. Where each box ends up is compared with the "
      "station." % C["names"]["belt_joint"])
    w("* **Structure.** Straight sweeps of a %s mm sphere near the station's structure, judged hit or clear in your "
      "twin and in the station, within the robot's reach: x from %s to %s m, |y| at most %s m, z from %s to %s m. "
      "Every part of the station's structure that stands in that reach (%s; the head camera's housing and rod stand "
      "where the site description publishes them) and every published structure volume in it must be in your twin: "
      "short segments inside each must meet your structure. And your structure must leave free what the station leaves free: the robot's "
      "bay, the space over the belt and the parcels' corridor along the top run, down to %s mm from the station's "
      "parts and volumes. A twin without one of the parts, or with a solid in that free space, scores nothing on the "
      "structure.\n"
      % (_mm(n, G.SWEEP_RADIUS, "gate06.SWEEP_RADIUS"), n(rx[0], "gate06.REACH.x"), n(rx[1], "gate06.REACH.x"),
         n(ry[1], "gate06.REACH.y"), n(rz[0], "gate06.REACH.z"), n(rz[1], "gate06.REACH.z"),
         _list(sorted({w_ for _p, w_ in G.PART_WORDS}, key=[w_ for _p, w_ in G.PART_WORDS].index)),
         _mm(n, G.FREE["margin_m"], "gate06.FREE.margin_m")))
    w("Acceptance limits (an item loses credit linearly from a tighter band up to its limit and scores nothing at or "
      "beyond it):\n")
    w("| item | full credit within | limit |")
    w("|---|---|---|")
    rows = [("belt top plane", "belt_plane"), ("belt edges", "belt_near_edge"),
            ("inner faces of the far rail, the near guides and the lip", "far_rail_face"),
            ("y face of the leg frame in the robot's reach", "legs"),
            ("infeed camera's housing (the largest error of its face across the belt, its upstream face and its "
             "bottom)", "infeed_mount"),
            ("set-down zone's ends, indexing zone's ends, scan line", "set_down_zone")]
    for text, key in rows:
        w("| %s | %s mm | %s mm |" % (text, _mm(n, B[key][0], "gate06.BANDS.%s" % key),
                                       _mm(n, B[key][1], "gate06.BANDS.%s" % key)))
    w("| camera model (median over the points) | %s px | %s px |" % (n(B["camera_px"][0], "gate06.BANDS.camera_px"),
                                                                     n(B["camera_px"][1], "gate06.BANDS.camera_px")))
    w("| a box carried by the belt | %s mm | %s mm |\n" % (_mm(n, B["box_m"][0], "gate06.BANDS.box_m"),
                                                           _mm(n, B["box_m"][1], "gate06.BANDS.box_m")))
    gw = G.GROUP_WEIGHTS
    w("Geometry is the weighted mean of its items (%s). The twin's quality is %s geometry + %s cameras + %s belt "
      "motion + %s structure (each from 0 to 1; cameras: the mean of the two). It passes when the quality is at "
      "least %s AND each critical item scores at least %s of its own full credit: %s; each camera; the belt motion "
      "(the mean over the boxes); and the structure (which is zero when a part in reach is missing or a solid stands "
      "in the free space). An item merely above zero does not pass. A twin whose belt is not where the station's "
      "belt is (its top more than %s mm off, an edge more than %s mm off, or its travel turned by more than %s deg) "
      "scores nothing (the identity rule).\n"
      % ("; ".join("%s %s" % (G.ITEM_WORDS[k], n(G.WEIGHTS[k], "gate06.WEIGHTS.%s" % k)) for k in G.WEIGHTS),
         n(gw["a"], "gate06.GROUP_WEIGHTS.a"), n(gw["b"], "gate06.GROUP_WEIGHTS.b"),
         n(gw["c"], "gate06.GROUP_WEIGHTS.c"), n(gw["d"], "gate06.GROUP_WEIGHTS.d"), n(G.PASS_AT, "gate06.PASS_AT"),
         n(G.CRITICAL_FLOOR, "gate06.CRITICAL_FLOOR"),
         _list(G.ITEM_WORDS[k] for k in G.CRITICAL),
         _mm(n, G.IDENTITY["plane_m"], "gate06.IDENTITY.plane_m"), _mm(n, G.IDENTITY["edge_m"], "gate06.IDENTITY.edge_m"),
         n(G.IDENTITY["travel_deg"], "gate06.IDENTITY.travel_deg")))
    w("## 5. The program that reads your twin, and its limits\n")
    w("The works parse, compile and measure your twin in a separate program that holds nothing of the station "
      "(`given/%s`, with `given/%s`). It runs under these limits, the same for every hand-in:\n"
      % (WHERE["child"], WHERE["standard"]))
    w("| limit | value |")
    w("|---|---|")
    w("| CPU time of one run (`child_cpu_s`) | %s s |" % n(L["child_cpu_s"], "limits.child_cpu_s"))
    w("| address space (`child_address_space_bytes`) | %s bytes |"
      % n(L["child_address_space_bytes"], "limits.child_address_space_bytes"))
    w("| CPU time of the MJCF compile (`compile_cpu_s`) | %s s |" % n(L["compile_cpu_s"], "limits.compile_cpu_s"))
    w("| size of its result (`output_bytes`) | %s bytes |\n" % n(L["output_bytes"], "limits.output_bytes"))
    w("A run that ends by one of these limits, or by the program's own crash on your twin, is run once more on the "
      "same hand-in (%s runs in all); when it ends so again, the twin is refused as one the works cannot process: "
      "the `limits` item fails, its text names the limit, and the attempt counts. A run that "
      "could not be started, that the works' own clock guard ended, or whose result the works cannot read is a fault "
      "of the works: the attempt is void and not counted (you are told `works_fault` and submit again).\n"
      % n(L["runs_on_a_limit"], "limits.runs_on_a_limit"))
    w("`python given/%s <folder>` runs the same program on your folder under the same limits, once more on a limit "
      "or a crash as the works do (it reads no "
      "probes: it exercises the instruments on probes made from your own geometry) and prints its verdict, the "
      "program's CPU seconds and peak address space and whether they lie inside half of every limit. Exit status 0: "
      "the twin meets the contract, but for the agreement of the cameras' two forms (section 3), which only the gate "
      "checks; 1: it does not (the code and the reason are printed); 2: the checker could not "
      "run.\n" % WHERE["checker"])
    w("## 6. What you learn\n")
    w("`submit(\"environment\")` answers passed or failed and the names of the failed item groups: %s. A failed "
      "group's text names what that group grades:\n" % ", ".join("`%s`" % i for i in G.PUBLIC_ITEMS))
    w("| group | what it grades |")
    w("|---|---|")
    for gname in G.PUBLIC_ITEMS:
        w("| `%s` | %s |" % (gname, G.GROUP_TEXT[gname]))
    w("\nWhen the `contract` or the `limits` item fails its text says which rule (the code and the reason, as the "
      "checker prints them). No measured value comes back.\n")
    w("## 7. How the limits were set\n")
    rec = study_record()
    runs = rec["runs"]
    cl = rec["classes"]

    def counts(c):
        return _list(n(r["passed"][c], "study.runs.%d.passed.%s" % (i, c)) for i, r in enumerate(runs))

    def noise(c):
        k = cl[c]
        return ("features located to %s pixel in at least %s views, the frame's origin realised to %s mm, the target "
                "board's corners to %s pixel: %s mm on each part, %s mm on the conveyor's place and %s deg on its "
                "heading"
                % tuple(n(k[f], "study.classes.%s.%s" % (c, f)) for f in ("photo_px", "views", "origin_mm",
                                                                          "corner_px", "part_mm", "conveyor_mm",
                                                                          "conveyor_deg")))

    w("The works checked these limits with a study on the station as installed: twins of what the pictures show, "
      "exact only where a document states a quantity (%s) and with a survey error of their own on everything else "
      "(%s), %s draws of each kind under %s task secrets (each its own installation of the conveyor and of the fixed "
      "cameras, and its own errors), judged by the pass rule above. A careful survey (%s) passed in %s of %s draws; a "
      "typical one (%s) in %s; a rough one (%s) in %s. A twin of the documents alone (the station exactly as the "
      "data sheet's drawing places it, the fixed cameras calibrated carefully) passed in %s; a careful survey with "
      "every length it writes rounded to %s mm passed in %s.\n"
      % (_list(rec["model"]["exact"]), _list(rec["model"]["surveyed"]), n(rec["draws"], "study.draws"),
         n(len(runs), "study.runs"), noise("careful"), counts("careful"), n(rec["draws"], "study.draws"),
         noise("typical"), counts("typical"), noise("rough"), counts("rough"), counts("documents"),
         n(rec["rounding_mm"], "study.rounding_mm"), counts("rounds5")))
    return "\n".join(out), n.used


def write(check=False):
    text, _used = contract_markdown()
    if check:
        with open(DOC) as fh:
            return fh.read() == text
    tmp = DOC + ".tmp"
    with open(tmp, "w") as fh:
        fh.write(text)
    os.replace(tmp, DOC)
    return True


if __name__ == "__main__":
    ok = write(check="--check" in sys.argv[1:])
    sys.exit(0 if ok else 1)
