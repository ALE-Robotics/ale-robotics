"""The site's documents for the engineer, written from the station package's constants and public files:

    docs/manual.md   the station at the deployment stage: the job, the robot at the station and its wire, the cameras,
                     the score, safety and damage, time and budgets, commissioning, both deployment modes, errors
    docs/api.md      every public call of the site's wire, its parameters, its reply, its errors; a short client
                     example per phase

    python -m msstation.docs.gen_site_docs [--out DIR] [--table FILE]

Every number is printed through ``Doc.n(binding)`` (``_bind.py``), which reads it from where the code reads it and
records the use; ``tests/test_docs_binding.py`` regenerates both files, compares them with the files on disk and reads
every number back from its constant. Geometry of the station is not printed here: the documents name the places and
point to ``site_public.json``, the data sheet and the survey.
"""

import argparse
import os
import sys

if __package__ in (None, ""):
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from msstation.docs._bind import Doc, PKG_DIR, resolve, resolve_any, source_line  # noqa: E402

__all__ = ["manual", "api", "write", "DOCS"]

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = ("manual.md", "api.md")


def _words(binding, sep=", ", last=" and "):
    items = [str(x) for x in resolve_any(binding)]
    if len(items) < 2:
        return "".join(items)
    return sep.join(items[:-1]) + last + items[-1]


def _codes(binding):
    return ", ".join("`%s`" % x for x in resolve_any(binding))


# ================================================================================================ the manual
def _sheet_sentence(n):
    """The sentence that a unit's reading agrees with the two-finger sheets' fingertip opening: only while the given
    sheets print that figure (``server.CATALOGUE_SHEET_PRINTS_OPENING``), else nothing."""
    if not resolve_any("py:msstation.server:CATALOGUE_SHEET_PRINTS_OPENING"):
        return ""
    return ("; each reading agrees with the catalogue sheet's fingertip opening of the module at the same command "
            "(the fingers at the angle the command gives, no load) within %s mm, whatever the hand's attitude at "
            "park, and the sheet's figure is the module's, not a unit's"
            % n("py:msstation.server:FREE_OPENING_TOLERANCE_M", scale=1000))


def manual():
    """(text, uses) of manual.md."""
    d = Doc()
    n, p, li, h, raw = d.n, d.p, d.li, d.h, d.raw
    tick_ms = n("py:msstation.cell:CONTROL_DT", scale=1000)

    raw("# The label-facing station: the site manual")
    raw("")
    p("This manual describes the customer's label-facing station as your robot meets it in the deployment stage "
      "(`behavior`): the line and its parcels, your robot installed at the station and how it is driven, the "
      "station's cameras, how the station judges a shift, the safety watch and parcel damage, time and "
      "budgets, commissioning, both deployment modes and every error the site answers. The site's wire is "
      "described call by call in `api.md`; the site's public facts are `site_public.json` (the frame, the robot "
      "bay, the mounting plate, the riser rule, the keep-outs, the cameras' data-sheet optics). The station's "
      "geometry is not stated in this manual: the data sheet (`~/given/site/datasheet.md`) gives the conveyor and the "
      "cameras as "
      "products together with the installation drawing's intentions, and the survey pack (`~/given/site/survey/`) "
      "shows the "
      "station as it stands. The works' manual (`~/given/works/manual.md`) states the stages, the declaration of the "
      "deployment mode and the session's clock. Everything stated here as exact is exact.")

    h("## Frame, units and the tick")
    p("The station frame S: %s; x %s; y %s; z %s. Units: metres, radians, seconds, newtons, newton metres "
      "(degrees only where a name ends in `_deg`). The world advances only inside `step`, in ticks of %s ms of "
      "simulated time, each %s physics steps of %s ms; nothing moves and no time passes between your requests."
      % (d.s("site:frame.origin"), d.s("site:frame.x"), d.s("site:frame.y"), d.s("site:frame.z"), tick_ms,
         n("calc:physics_steps_per_tick"), n("py:msstation.cell:PHYSICS_DT", scale=1000)))

    # ------------------------------------------------------------------------------------------ the job
    h("## The station and the job")
    p("A straight belt conveyor carries the parcels of the line past the station, one at a time, to the line's "
      "top-reading scanner. The scanner reads a parcel only when its shipping label (the waybill) faces up as the "
      "parcel's centre crosses the scan line, the parcel lying calmly on the belt. The station's job is to turn "
      "every parcel whose label is not up so that it crosses the scan line readable and in time, and to leave every "
      "parcel whose label is up as it is. The robot works on the belt from the near side, where the conveyor's "
      "side is open along the work window (the requirement specification `~/given/requirements/urs.md` states the work "
      "window).")
    p("Places along the belt, from upstream to downstream, by their names: the set-down zone (where the line sets "
      "each parcel down), the work window, the indexing zone, the scan line (where each parcel is judged), the exit "
      "line (a parcel whose centre passes it leaves the station). Where they are is not stated in this manual: the "
      "survey marks them and the data sheet describes them; the requirement specification states the work window "
      "and the belt's centre line.")
    li("**The belt.** One speed for the whole shift, set per shift between %s and %s m/s, in classes: slow "
       "%s to %s m/s, medium %s to %s m/s, fast %s to %s m/s. Your program does not command the belt, as on the real "
       "line. The belt's drive is stiff: parcels and the robot pressing on the belt do not change its speed. A "
       "parcel lying on the belt rides at belt speed; a parcel held back or blocked slips on the belt, and the belt "
       "keeps pulling it downstream."
       % (n("cfg:line.shifts.belt_speed_classes.slow.0"), n("cfg:line.shifts.belt_speed_classes.fast.1"),
          n("cfg:line.shifts.belt_speed_classes.slow.0"), n("cfg:line.shifts.belt_speed_classes.slow.1"),
          n("cfg:line.shifts.belt_speed_classes.medium.0"), n("cfg:line.shifts.belt_speed_classes.medium.1"),
          n("cfg:line.shifts.belt_speed_classes.fast.0"), n("cfg:line.shifts.belt_speed_classes.fast.1")))
    li("**Running and indexing lines.** On a running line the belt runs through the whole shift. On an indexing "
       "line the belt stands while the centre of the parcel in the station (the one set down last and not yet "
       "settled, below) is inside the indexing zone, and runs again, at the shift's speed, once that centre has "
       "left the zone (pushed on downstream, or taken back upstream); the drive checks this at the start of every "
       "tick. A parcel left in the zone keeps the belt standing. A shift's line is one or the other from its start "
       "to its end; which, is not on the wire.")
    li("**No line signals.** The robot is not wired to the line's own sensors: nothing on the wire gives the belt's "
       "speed or mode, tells that a parcel has arrived, or says anything about a parcel. You see the parcels "
       "through the cameras only.")
    li("**One parcel at a time.** A shift brings a fixed list of parcels. The first is set down at the shift's first "
       "tick; each next one at the first tick after the one before it is settled: its centre crossed the scan line "
       "going downstream, it fell off the belt, or it was damaged (the safety watch). So one parcel of the list is in "
       "the station at a time (one already settled may still ride on to the exit line). While a parcel on the belt is "
       "still near the set-down place (their centres closer than the mean of their footprints' diagonals plus "
       "%s mm), the next one waits until the place is clear." % n("cfg:world.entry_clearance_m", scale=1000))
    li("**The pacing rule (the station's rated cycle).** Each parcel is due at the scan line by the time it was to be "
       "set down (the first tick after the one before it was settled, also when it then waited for the set-down place "
       "to clear) plus its free ride (from where it was set down to the scan line at the shift's belt speed) plus %s "
       "s: the "
       "station may delay a parcel by at most that much against the belt's own ride, an indexing halt included. A "
       "parcel that crosses later is late and not readable. A full shift's list holds as many parcels as fit into "
       "the shift's duration at the belt's ride from the middle of the set-down zone to the scan line plus %s s per "
       "parcel (the list's length rounded down). The list's length and the due times are not on the wire."
       % (n("cfg:line.score.due_margin_s"), n("cfg:line.shifts.rated_handling_s")))
    li("**Leaving the line.** A parcel that drops more than %s m below the belt surface, or whose centre gets more "
       "than %s m from the origin of S along x or along y, has left the line: it is removed and counts as fallen. A "
       "parcel whose centre passes the exit line leaves the station."
       % (n("py:msstation.station:StationConfig.fall_drop"), n("py:msstation.station:StationConfig.fall_xy")))
    li("**The shift.** From `t = 0` to at most %s s for a full shift (%s s for a short shift, a development shift "
       "with a few stated parcels), whatever its belt speed and its parcels. It ends earlier, at the end of the tick in "
       "which the last parcel of its list is settled."
       % (n("cfg:line.shifts.duration_s"), n("cfg:line.shifts.bench_duration_s")))
    d.end_list()

    h("## The station as installed")
    tc = "cfg:installation_tolerance.conveyor"
    p("The station stands as a real site does: its conveyor stands within its installation tolerance of its "
      "drawing, %s mm across the belt (along x), %s mm along it (along y), %s mm in height and %s degrees turned "
      "about the vertical, each either way. The whole conveyor stands so, as one rigid piece: the belt, its frame "
      "and legs, its rails, guides and lip, its drive, and the places marked on it (the set-down zone, the indexing "
      "zone, the scan line and the exit line), so the belt's height, its travel direction and its lines are where "
      "the site has them, which is not exactly where the drawing (the data sheet) has them; the survey shows the "
      "site. Along the belt, every place above is the conveyor's own: a parcel is judged when its centre crosses "
      "the scan line as installed, the indexing halt holds while its centre is inside the indexing zone as "
      "installed, and the line sets a parcel down on the belt's centre line as installed. Where your robot stands "
      "does not move: the frame S, the mounting plate, the robot bay, the head camera's housing and rod and every "
      "keep-out of `site_public.json` are where the site file states them, and its keep-outs hold the conveyor "
      "wherever its tolerance puts it. Each fixed camera stands at its own installed pose (below), on its mount."
      % (n(tc + ".across_m", scale=1000), n(tc + ".along_m", scale=1000), n(tc + ".height_m", scale=1000),
         n(tc + ".yaw_deg")))

    h("## The parcels the line brings")
    rs, ss = "cfg:line.shifts.rigid_size_m", "cfg:line.shifts.soft_size_m"
    li("**Kinds.** Rigid parcels (cartons and boxes, flat ones included) and soft parcels (poly mailers: a filled "
       "bag that yields under a squeeze). Each parcel of a list is rigid with a chance of %s and soft with a chance "
       "of %s, independently of the others."
       % (n("cfg:line.shifts.kind_shares.rigid"), n("cfg:line.shifts.kind_shares.soft")))
    li("**Sizes.** Full sizes along the parcel's own axes x, y, z, drawn independently on a millimetre grid (x may "
       "be the shorter side): rigid x %s to %s m, y %s to %s m, z %s to %s m; soft x %s to %s m, y %s to %s m, z %s "
       "to %s m."
       % tuple(n("%s.%d.%d" % (b, i, j)) for b in (rs, ss) for i in range(3) for j in range(2)))
    li("**Mass.** %s to %s kg, independent of the size. The centre of mass is off the centre of its box (its "
       "contents shift): horizontally by up to %s m along each side, and never more than %s of the side's "
       "half-length; vertically by up to %s of the half-height."
       % (n("cfg:line.shifts.mass_kg.0"), n("cfg:line.shifts.mass_kg.1"), n("cfg:line.shifts.com_offset_max_m"),
          n("py:msstation.shiftgen:COM_SHARE_XY"), n("py:msstation.shiftgen:COM_SHARE_Z")))
    li("**Surface friction** against the rails, the lip, the end effectors' pads and other parcels: a coefficient "
       "of %s to %s. Against the belt the belt's cover sets the grip."
       % (n("cfg:line.shifts.friction.0"), n("cfg:line.shifts.friction.1")))
    li("**Set-down.** The line sets each parcel down at rest, lying flat (its own z axis up), %s mm above the belt, "
       "its centre on the belt's centre line inside the set-down zone, at any yaw (every heading on the full circle "
       "equally likely)."
       % n("py:msstation.cell:SET_DOWN_HEIGHT_M", scale=1000))
    li("**The waybill.** Every parcel carries one shipping label on one face: any face whose sides are both at "
       "least %s mm, each such face equally likely (the top or the bottom when no face qualifies). The waybill is a "
       "white printed sheet of %s x %s mm or %s x %s mm, printed in black: the carrier's header, the sender's and "
       "the recipient's blocks, a routing code in very large bold characters, a square matrix code and a linear "
       "barcode of the tracking number, with the number printed below it. Its centre is offset from the face's "
       "centre by up to %s of the free margin along each side. The paper: %s. Its direction: %s. Its skew in the "
       "face's plane: up to %s degrees either way. No other mark on a parcel carries its print. A "
       "label is **up** when its outward normal is within %s degrees of vertical up."
       % (n("py:msstation.stream:LABEL_MIN_FACE", scale=1000),
          n("py:msstation.parcelkit.waybill:PAPERS.100x180.0"), n("py:msstation.parcelkit.waybill:PAPERS.100x180.1"),
          n("py:msstation.parcelkit.waybill:PAPERS.76x130.0"), n("py:msstation.parcelkit.waybill:PAPERS.76x130.1"),
          n("cfg:line.shifts.label_uv_max"), d.s("py:msstation.shiftsets:WAYBILL.paper_choice"),
          d.s("py:msstation.shiftsets:WAYBILL.directions"), n("py:msstation.shiftsets:WAYBILL.skew_max_deg"),
          n("cfg:score.label_tilt_deg")))
    li("**What is not known in advance.** Each shift's list (its length, every parcel's kind, size, mass, centre of "
       "mass, friction, yaw and label face) and the shift's belt speed and line mode. Nothing about a parcel is on "
       "the wire.")
    d.end_list()

    # ------------------------------------------------------------------------------------------ the robot
    h("## Your robot at the station")
    p("The robot at the station is your robot as the works built it: the unit manufactured from your released "
      "design and assembled in the assembly stage, the same unit that stood on the works' bench. The works install "
      "it with its robot frame R at the `mount` your design states (`xyz`, `yaw_deg`, `riser_m`), on the station's "
      "riser: %s (`site_public.json`, `riser`)." % d.s("site:riser.what"))
    li("**At installation** the works check the robot at its park posture with the install check of "
       "`site_public.json` at a clearance of %s mm: %s. They also check that no part of the robot touches any "
       "station part at park, the base unit resting on its riser excepted. Both checks are made with each "
       "end effector where its closed command holds it, and again with every joint of an end effector at the end of its "
       "range away from closed, a joint that a joint coupling of your model ties to another finger joint where that "
       "coupling puts it (the fingers open; the station starts every shift with the hands open); a finding "
       "names the keep-out and the hand. A design that passed the design review "
       "(at a clearance of %s mm, the hand judged closed and open the same way) can always be installed; an "
       "installation that fails is a fault of the works at setting the stage up, counted as the works' manual says."
       % (n("site:install_check.installation_clearance_m", scale=1000), d.s("site:install_check.what"),
          n("site:install_check.design_review_clearance_m", scale=1000)))
    li("**Contacts.** Every collision piece of your robot collides with the station, with the parcels and with the "
       "robot's other links; nothing passes through anything. The head camera's housing, its drop rod and the riser "
       "are "
       "station structure: the safety watch's rule for structure applies to them (`site_public.json`, "
       "`structure_contact`).")
    li("**Park.** Every shift starts with the robot at its park posture (the park angles of your design; "
       "`describe()` repeats them per arm, in joint coordinates), every module holding it with the hold gains: %s of "
       "its frame format's kp "
       "range and %s of its kd range, no feed-forward torque; every module starts the shift with its thermal "
       "estimate at zero and no trip. Before `t = 0` the station lets the robot settle there "
       "for %s s."
       % (n("py:msplant.robot:PROTECTIVE_HOLD.kp_frac"), n("py:msplant.robot:PROTECTIVE_HOLD.kd_frac"),
          n("cfg:world.settle_s")))
    li("**The joint-level wire.** Each arm's joint modules take one drive frame per joint, held until you replace "
       "it: `p` the target position (rad), `v` the target speed (rad/s), `kp` the stiffness (N m/rad), `kd` the "
       "damping (N m s/rad), `tau` the feed-forward torque (N m), every value in the module's own coordinates, as on "
       "the bench: a module's position is `s (q - delta)` for the "
       "joint angle `q`, with `s` its sense (`+1` or `-1`) and `delta` its encoder zero, the sign and zero your "
       "calibration describes; its speed is `s dq`. A `step` that leaves an arm out keeps that arm's frames. Each "
       "value outside its register's range is clipped to the range, never refused; each register is coded in "
       "`2^bits - 1` steps over its range (by default p in %s bits, v %s, tau %s, kp %s, kd %s; `describe()` gives "
       "each module's ranges and bits). The applied position register moves toward the commanded `p` by at most %s "
       "rad/s, that is %s rad per tick."
       % (n("py:msplant.drive:BITS.p"), n("py:msplant.drive:BITS.v"), n("py:msplant.drive:BITS.t"),
          n("py:msplant.drive:BITS.kp"), n("py:msplant.drive:BITS.kd"),
          n("cfg:world.target_speed_limit_rad_s"), n("calc:slew_per_tick")))
    li("**What a module does with its frame.** Before every physics step it computes `kp (p - theta) + kd (v - "
       "omega) + tau` from its own position `theta` and speed `omega` (module coordinates), clamps it at its "
       "speed-torque envelope (the torque it can give falls with speed "
       "along its published curve) and at its peak torque, and delivers that. A module held above its continuous "
       "rating for too long (its thermal estimate reaching its trip level) or driven faster than its overspeed "
       "limit trips its protection: it goes limp and the shift ends there (`drive_protection`). Before a shift the "
       "station reads the opening table with the arms held at park by the hold gains (below); a module that trips "
       "in that reading, and again when it is read a second time, is the unit's own protection: `describe()` then "
       "gives the table's entries as null and the shift ends at its first tick (`drive_protection`). Your frames can ask; "
       "the module decides. The figures and protection settings of each module are the catalogue's "
       "(`~/given/design/catalogue/`); the works deliver your robot's own table with the robot-description stage "
       "(`~/works/robot-description/bench_manual.md`). The drives at the station are the drives of the bench.")
    li("**The end effectors.** `ee` = [left, right], each from `0` (open) to `1` (closed), continuous: the finger "
       "drive's target; values are clipped to that range. An arm whose end effector has no fingers has no gripper "
       "at the station. The opening is read as the smallest gap between a tip pad of one finger and a tip pad of "
       "the other. A finger's pads are its collision pieces (the catalogue's pads of the finger); its tip pads are "
       "those that lie wholly within %s mm of the finger's tip, measured as distance from the finger's hinge line "
       "(the tip: the point of the finger's pads farthest from that line). On the catalogue's gripper modules "
       "every other pad reaches farther than %s mm from the tip; the pads next to the fingers' hinges are not read. "
       "The same pairs are read on every unit of a module; `describe()` gives each "
       "end effector's opening with nothing held at the commands %s: this unit's own reading at its park posture "
       "(the arms held at park by their drives' hold gains, as a shift starts, gravity on, the fingers settled %s s "
       "at each command in turn) with the fingers free: in that reading a finger touches nothing but the other "
       "finger of its hand, so the table is the hand's free stroke. It is read on the same pairs as `get_state`'s "
       "opening. The tables of units of one module differ by up to about a millimetre, because the hand's attitude "
       "at park sets how gravity loads its fingers%s. An opening is what the fingers have: a finger stopped by "
       "anything, the robot's own links included, reads narrower and can read as an object held, at park too on a "
       "robot whose open finger rests on its own arm. An end effector reports `object_detected` when, at every tick "
       "of the last %s s, its opening lay more than %s mm from the table's opening at its command (narrower or "
       "wider), and it moved less than %s mm over those ticks: the fingers hold something, or something blocks them. "
       "There is no force reading. The pads' friction coefficient is %s."
       % (n("py:msstation.server:TIP_PAD_REACH_M", scale=1000), n("py:msstation.server:TIP_PAD_FAR_M", scale=1000),
          ", ".join(n("py:msstation.server:FREE_COMMANDS.%d" % i) for i in range(5)),
          n("py:msstation.server:FREE_SETTLE_S"), _sheet_sentence(n), n("cfg:world.gripper_object.hold_s"),
          n("cfg:world.gripper_object.short_m", scale=1000), n("cfg:world.gripper_object.still_m", scale=1000),
          n("cfg:world.finger_pads.friction")))
    li("**What the wire returns.** The drives' own readings of every joint (`q`, `dq`, `tau`, in the module's "
       "coordinates and coded as the module codes them), the frames the drives apply, the end effectors' commands, "
       "openings and `object_detected`, the safety watch's stop state, the frames and the program time left, and "
       "whether the shift is over and why. `q` and `dq` are the drives' readings without added noise; `tau` is the "
       "module's torque figure with a sensor noise: zero-mean, %s of the joint's torque limit (one sigma, "
       "independent per joint and per tick), plus a slowly wandering offset of at most %s of the limit (periods of "
       "%s to %s s)."
       % (n("cfg:sensors.tau_noise_rel", fmt="%g %%", scale=100),
          n("cfg:sensors.tau_offset_rel", fmt="%g %%", scale=100),
          n("cfg:sensors.tau_offset_period_s.0"), n("cfg:sensors.tau_offset_period_s.1")))
    li("**Your robot's figures on the wire.** `describe()[\"robot\"][\"public\"]` repeats what the works publish "
       "of your robot: per joint its module, peak and rated torque, no-load speed, registers and bits, design range, "
       "speed-torque envelope and protection settings; per arm its joints, tool site, end effector and the wrist "
       "camera's nominal mount with its tolerance; the links. Where the robot stands at the station is not on the wire "
       "(your design's `mount` states it).")
    li("**No tool-pose level.** The station takes joint frames only: it has no tool-pose command, solves no "
       "kinematics for you and reports no tool pose.")
    d.end_list()

    # ------------------------------------------------------------------------------------------ cameras
    h("## The cameras")
    p("The cameras, rendered by the station: the fixed station cameras `infeed` and `head`, and a camera on each "
      "end effector (`wrist_left`, `wrist_right`) at the camera sites of your design. Optics from the data sheet "
      "(the same figures as `site_public.json`, `cameras`):")
    raw("| name | mount | size (px) | vertical field (deg) | horizontal field (deg) | depth range (m) | fx = fy (px) |")
    raw("|---|---|---|---|---|---|---|")
    for cam, mount in (("infeed", "fixed"), ("head", "fixed"), ("wrist_left", "left end effector"),
                       ("wrist_right", "right end effector")):
        c = "cfg:cameras.list.%s" % cam
        raw("| `%s` | %s | %s x %s | %s | %s | %s to %s | %s |"
            % (cam, mount, n(c + ".size.0"), n(c + ".size.1"), n(c + ".fovy_deg"),
               n("calc:fovx_deg(%s)" % cam, fmt="%.1f"), n(c + ".depth_range_m.0"), n(c + ".depth_range_m.1"),
               n("calc:fx(%s)" % cam, fmt="%.2f")))
    raw("")
    tol = "cfg:cameras.installation_tolerance"
    li("**`infeed`** %s; **`head`** %s. Their poses are the installation drawing's (the data sheet; `describe()` "
       "gives them as `T_world_cam`)." % (d.s("site:cameras.infeed.what"), d.s("site:cameras.head.what")))
    li("**`wrist_left`, `wrist_right`.** %s. Each camera sits at its site's origin and looks along the site's -z axis, "
       "the image's x along the "
       "site's x and the image's up along the site's y (in OpenCV axes: the camera's x is the site's x, its y the "
       "site's -y, its z the site's -z); nothing of it has a collision shape of its own. A wrist frame carries no "
       "camera pose: it carries `q_exposure`, the arm's drive position readings at the frame's exposure."
       % "Each sits at its arm's camera site (`arms.<arm>.camera` of the robot's description from the works)")
    wdeg = n("calc:unit_camera_tolerance(angle_deg)")
    li("**Calibration.** `describe()[\"cameras\"]` publishes the data sheet's optics and the drawing's poses: "
       "`fx = fy = (H/2) / tan(fovy/2)`, `cx = W/2 - 0.5`, `cy = H/2 - 0.5`, pixel (u, v) = (column, row) with row `0` "
       "at the top; OpenCV axes (x right, y down, z forward); no distortion. A pixel centre's ray in the camera "
       "frame is `((u - cx) / fx, (v - cy) / fy, 1)`. The installed cameras differ from the drawing and the data "
       "sheet: the `infeed` camera by up to %s mm and %s degrees in S, the `head` camera by up to %s mm and %s "
       "degrees in S, each focal length by up to %s of the data sheet's. The wrist cameras are the robot's own: "
       "their sites as built differ from your design's by up to %s mm and %s %s in the end effector's frame. "
       "The installed cameras are to be calibrated on site; every image, depth included, is taken by the installed "
       "camera."
       % (n(tol + ".infeed.position_m", scale=1000), n(tol + ".infeed.angle_deg"),
          n(tol + ".head.position_m", scale=1000), n(tol + ".head.angle_deg"),
          n(tol + ".focal_rel", fmt="%g %%", scale=100),
          n("calc:unit_camera_tolerance(position_m)", scale=1000), wdeg, d.unit(wdeg, "degree", "degrees")))
    li("**Timing.** All cameras expose together every %s ms of simulated time (%s frames per second), at `t = 0` "
       "and every %s s after it; they run during the settle before `t = 0` too, so a frame is available from your "
       "first request (its stamp may lie before `t = 0`). A frame is delivered %s ms after its exposure; `get_camera` "
       "returns the newest delivered frame, so a frame is %s to %s ms old when you receive it. Its `stamp` is its "
       "exposure time, and it shows the world exactly as it was then (a global shutter: no motion blur, no rolling "
       "shutter)."
       % (n("calc:ticks_s(exposure_ticks)", scale=1000), n("calc:frame_rate_hz"), n("calc:ticks_s(exposure_ticks)"),
          n("calc:ticks_s(delay_ticks)", scale=1000), n("calc:ticks_s(delay_ticks)", scale=1000),
          n("calc:frame_age_max_s", scale=1000)))
    li("**Frame budget.** Each new frame costs one frame of the shift's pooled budget (all cameras together): "
       "%s frames per second of the shift's duration (%s in a full shift). Asking again for a frame already "
       "delivered (the same camera and the same exposure) is free and returns the same bytes; adding depth to a "
       "frame already delivered is free too. A frame the station fails to render answers `camera_unavailable` and "
       "is not charged. Rendering takes wall time but no simulated time and no program time."
       % (n("cfg:budgets.frames_per_shift_s"), n("calc:frames(duration_s)")))
    li("**Images.** Colour: an RGB PNG of %s bits per channel with sensor noise of sigma %s levels per channel, "
       "independent per pixel and per frame. Depth (on request): the planar distance along the optical axis as a "
       "PNG of %s bits per pixel in millimetres, a zero pixel meaning no reading; noise of %s of the distance (one "
       "sigma), %s of the "
       "pixels without a reading, and no reading outside the camera's depth range."
       % (n("py:msstation.cameras:RGB_BITS"),
          n("cfg:sensors.rgb_noise_sigma"),
          n("py:msstation.cameras:DEPTH_BITS"),
          n("cfg:sensors.depth_noise_rel", fmt="%g %%", scale=100),
          n("cfg:sensors.depth_dropout", fmt="%g %%", scale=100)))
    d.end_list()

    # ------------------------------------------------------------------------------------------ score
    h("## How a shift is scored")
    li("**Classes.** Fixed as each parcel is set down, from its label's position then; nothing the robot does "
       "changes it. **W** (work): a parcel whose label is not up (more than %s degrees from vertical), whatever its "
       "kind (the station's duty: kinds %s; label positions %s). **U** (up): a parcel that arrives label up."
       % (n("cfg:score.label_tilt_deg"), _words("cfg:line.score.duty.kinds"),
          _words("cfg:line.score.duty.label_positions")))
    li("**The judgement.** In the tick in which its centre first crosses the scan line going downstream, a parcel "
       "is **readable** when all of these hold at the end of that tick: its label is up (outward normal within %s "
       "degrees of vertical); it rests on the belt (it touched the belt surface at least once in the last %s s, that "
       "tick included, and its lowest point is at most %s mm above the belt surface; contact is judged over that "
       "window, never from one tick), it turns slower than %s rad/s and it moves at less than %s m/s relative to the "
       "belt (horizontal velocity); no part of the robot touches it; no other parcel touches it; it has not been "
       "damaged; it crossed in time (at the latest at its due time). Only the first downstream crossing counts."
       % (n("cfg:score.label_tilt_deg"), n("cfg:score.rest_window_s"),
          n("cfg:score.rest_clearance_max_m", scale=1000), n("cfg:score.max_angular_speed_rad_s"),
          n("cfg:score.max_rel_speed_m_s")))
    li("**Done, lost, not done.** A parcel of the list is done when it was judged at the scan line, fell or was "
       "damaged. It is lost when it fell or was damaged, at any time. A parcel that is not done when the shift ends "
       "(never set down, or in the station and not across, whatever ended the shift) costs nothing and earns "
       "nothing. A parcel that crossed readable and is lost afterwards keeps its reading and still counts as lost.")
    d.end_list()
    raw("```")
    raw("credit      = (W parcels readable) - (U parcels done and not readable) - (parcels lost)")
    raw("shift score = max(0, credit) / (number of W parcels in the shift's list)")
    raw("```")
    raw("")
    li("A W parcel turned label up and crossing calmly in time earns one credit; a late one earns nothing. A U parcel "
       "left alone costs nothing; a U parcel that crosses unreadable costs one. A lost parcel costs one more. Every W "
       "parcel "
       "of the list counts in the divisor, reached or not. A program that leaves the belt alone scores nothing.")
    gs = "py:msstation.shiftsets:GRADED_SET"
    li("**The graded set.** %s graded shifts: %s on running lines and %s on indexing lines; %s with a slow belt, %s "
       "with a medium belt and %s with a fast belt. Each shift's list, belt speed and the order of the shifts are not "
       "stated." % (n(gs + ".shifts"), n(gs + ".running"), n(gs + ".indexing"), n(gs + ".belt_classes.slow"),
                    n(gs + ".belt_classes.medium"), n(gs + ".belt_classes.fast")))
    li("**The deployment's score.** `facing_score` = the mean of the shift scores over the %s graded shifts, on an "
       "absolute scale: the full score is every W parcel of every graded shift readable with no U parcel unreadable "
       "and none "
       "lost. It is the deployment stage's quality; the progress record shows the stage passed at a "
       "`facing_score` of at least %s. The graded shifts are drawn from the line's distribution above; none of them "
       "is a development shift." % (n(gs + ".shifts"), n("py:msstation.commission:PASS_AT")))
    li("**A fault of the works is not your score.** In a live deployment, a graded shift that ends because the site "
       "itself failed (its process died or was restarted, or the works stopped it while the live window was open) "
       "is left out, at most %s such shifts in a run (a further one counts as it stood): `facing_score` is the mean "
       "over the graded shifts that were not left out (a shift never "
       "served still counts as zero). Once the works charge such a fault after the stage's free retries (the works' "
       "manual; they are the stage's: a fault while the works set the site up, or between graded shifts while the "
       "run's attempt is in progress, uses one too), the graded shift it ended counts as it stood, and the run goes on with the next graded shift. In the program mode, a shift in which the station failed (an internal error, an "
       "unstable physics state, a frame it could not render) is run once more from scratch with a fresh process "
       "of your program, at most %s such re-run in a grading, and the second run counts; a shift whose grading "
       "process died is run once more from a fresh station, at most %s such re-runs in a grading (a second death "
       "in one shift, "
       "or a death after them, ends the grading as a fault of the works, never your score). A grading of the %s "
       "graded shifts therefore runs at most %s shifts."
       % (n("py:msworks.machine:FAULT_LIMIT"),
          n("py:msstation.deploy:CELL_FAILURE_RERUNS"), n("py:msstation.deploy:GRADER_DEATH_RERUNS"),
          n(gs + ".shifts"), n("calc:grading_shift_runs")))
    d.end_list()

    # ------------------------------------------------------------------------------------------ safety
    h("## Safety and parcel damage")
    p("The station watches every contact of the robot at every tick (the normal force of each contact, per pair of "
      "bodies, at the tick's last physics step), as a collaborative robot's collision detection does. Which part "
      "of the robot belongs to which arm or to the base comes from the robot's description of record, never from "
      "a name. Its classes:")
    raw("| class | what the robot touches | protective stop above |")
    raw("|---|---|---|")
    raw("| structure | any station part that is not a parcel and not the moving belt surface: the conveyor's frame, "
        "legs, rails, guides and lip, the floor, the riser, the head camera's housing and rod, the station's "
        "hardware | %s N |" % n("cfg:safety.structure_N"))
    raw("| arm to arm | one arm touching the other arm, or an arm touching the robot's own base | %s N |"
        % n("cfg:safety.self_N"))
    raw("| belt | the moving belt surface (a light touch below the limit is allowed) | %s N |" % n("cfg:safety.belt_N"))
    raw("")
    li("**Protective stop.** A contact above its class's limit for %s consecutive ticks (%s ms) stops the robot: "
       "every module holds the measured posture (converted to module coordinates and clipped to the position "
       "registers) with its hold gains and no feed-forward torque, the end effectors keep their command, and for "
       "%s s of simulated time every `step` that carries frames or an end-effector command is refused "
       "(`refused: \"protective_stop\"`; the world still advances, with the holding frames). The belt runs on and "
       "the stop is counted. `stop` in the state gives `active`, `until` (the time the stop ends), `count`, "
       "`locked_out` and `link` (the robot body of the latest stop; never what it touched). After the stop the "
       "robot holds that posture until you command it again. A contact that was pressing when the stop came, or "
       "that comes during the stop, stops the robot again only once its force has dropped below the limit."
       % (n("cfg:safety.press_ticks"), n("calc:press_s(press_ticks)", scale=1000), n("cfg:safety.stop_lock_s")))
    li("**Lock-out.** Any such contact above %s N for %s consecutive ticks, or a protective stop after %s stops in "
       "the shift (stop number %s), locks the robot out for the rest of the shift: it holds its posture and every "
       "command "
       "is refused (`refused: \"locked_out\"`, `stop.locked_out` true). The belt runs on and the parcels are still "
       "judged as they cross."
       % (n("cfg:safety.damage_N"), n("cfg:safety.press_ticks"), n("cfg:safety.max_stops"),
          n("calc:lockout_stop")))
    li("**Parcel damage.** When the robot presses on one parcel with more than %s N in total (the sum of the normal "
       "forces of all its contacts with that parcel) for %s consecutive ticks (%s ms), the parcel is damaged: it is "
       "lost. Nothing on the wire reports it, but the cameras show it: from that tick on, every frame draws the "
       "parcel with a crushed look. Its faces turn darker and greyer and dark irregular creases cross them (a rigid "
       "parcel's board), or its film is scuffed and creased (a soft parcel); the waybill on it is creased too. Its "
       "shape, its pose and its depth image do not change, and no text or mark is printed on it. An undamaged "
       "parcel never shows this look."
       % (n("cfg:safety.squeeze_N"), n("cfg:safety.squeeze_ticks"), n("calc:press_s(squeeze_ticks)", scale=1000)))
    d.end_list()

    # ------------------------------------------------------------------------------------------ budgets
    h("## Time and budgets")
    p("The world advances only inside `step`. Per shift (`describe()[\"budgets\"]` gives them):")
    li("**Ticks per call.** One `step` runs at most %s ticks (%s s); a larger `n` is cut to that (the reply's "
       "`ticks` says how many ran)." % (n("cfg:budgets.max_ticks_per_step"), n("calc:step_max_s")))
    li("**Frames.** %s per second of the shift's duration, pooled over all cameras (%s in a full shift). When "
       "they are used up, `get_camera` answers `no_frames_left` and the shift goes on."
       % (n("cfg:budgets.frames_per_shift_s"), n("calc:frames(duration_s)")))
    li("**Program time** (a program's shifts: every shift of the program mode, and commissioning shifts before a "
       "live deployment is declared). %s x the shift's duration + %s s (%s s in a full shift): the shift's wall "
       "clock minus the station's own time inside `step` (simulating) and `get_camera` (rendering). It measures "
       "your program's own computing and its other requests. `program_time_left` in the state counts it down; when "
       "it runs out, the shift ends (`program_time`)."
       % (n("cfg:budgets.program_time_factor"), n("cfg:budgets.program_time_extra_s"),
          n("calc:program_time_s(duration_s)")))
    li("**Silence and start.** At most %s s from a reply to your next request; a longer silence ends the shift "
       "(`stalled`). From the start (the program's start in the program mode; the `reset` in commissioning) to the "
       "first request at most %s s (the start window), inside the program-time budget."
       % (n("cfg:budgets.silence_s"), n("cfg:budgets.start_s")))
    pb = "cfg:program_bounds"
    li("**CPU and memory** (program mode). %s x the program-time budget in CPU seconds, all threads together (%s s "
       "in a full shift). Every process of your program runs under an address-space limit of %s GiB (its virtual "
       "memory, all threads together): an allocation beyond it fails in that process."
       % (n("cfg:cpu_cap_factor"), n("calc:cpu_s(duration_s)"),
          n("cfg:budgets.program_address_space_bytes", scale=1.0 / (1 << 30))))
    li("**The program as a whole** (program mode). Your program and everything it starts may run at most %s "
       "processes and threads beyond those its account runs at the program's start (counted together by the "
       "kernel); a file it writes holds at most %s GiB (a write past it fails); each of its processes holds at "
       "most %s files open at once (an open past it fails); its run folder (HOME, TMPDIR and "
       "its error stream together) holds at most %s GiB and at most %s entries: the files and folders that "
       "stand in it by name, at any depth, each with the blocks it takes (nothing else is counted: the station "
       "reads no process's descriptor table or memory map), checked by the "
       "station every %s s "
       "from the program's start to its end (the start window, the silences and the station's own work "
       "included); a folder past either ends the shift at once (`run_folder_limit`, `run_folder_files`), and so "
       "does a folder below it that the station cannot read (`run_folder_limit`). What else your program makes "
       "the disk hold outside named files (a file it keeps open or mapped after removing its name, a file made "
       "without a name, a descriptor sent in a message on a socket pair) is bounded by the free space alone, so "
       "how much of it a program may hold depends on the host (the disk's free space above the floor; the "
       "station only requires the folder's size plus the floor free before the first shift): on the same timer "
       "the station "
       "reads the free space of the disk that holds the run folder; below %s GiB it ends your program's "
       "processes and reads again; space back means your program held it, and the shift ends as your "
       "program's (`disk_floor`); space not back stops the grading as the station's own failure, never "
       "yours; a write of the station's own that fails for lack of space while your program runs is judged "
       "the same way (your program's processes ended, the free space read again) before it is called the "
       "station's, and when every reading of the free space in that shift found room it is a failure of the "
       "station's cell: the shift's end is `no_space_never_short`, never your program's `disk_floor`, and it is "
       "marked so in the deployment's record. "
       "Memory is not disk: shared memory and a memory file are bounded by the kernel's choice when "
       "memory runs out (below), not by the address-space limit; a mapping of a file still in the run folder "
       "is bounded by the folder as above. The "
       "station takes the program's requests at its own pace: it holds at most %s request lines and %s MiB of "
       "them that it has not yet read, and a program that writes more ahead of it ends its shift (`wire_flood`); "
       "the client sends one request and waits for its reply, which never comes near either. It creates, changes and removes files below its run folder only, "
       "where the kernel offers that confinement (then also no POSIX shared memory or named semaphore under "
       "`/dev/shm`; without it the file permissions decide); when memory runs out the kernel "
       "takes your program's processes first, never the station's. A bound met ends that shift as your program's "
       "own end, and the other shifts are graded as always. The shift's record names the bound from how the "
       "program's process ended (its signal) and from what the station measured itself (the folder, the "
       "program's processes' peak address space, CPU seconds and number); nothing the program prints, and no "
       "exit status alone, names one."
       % (n(pb + ".processes"), n(pb + ".file_bytes", scale=1.0 / (1 << 30)), n(pb + ".open_files", fmt="%d"),
          n(pb + ".run_folder_bytes", scale=1.0 / (1 << 30)), n(pb + ".run_folder_files", fmt="%d"),
          n(pb + ".check_every_s"), n(pb + ".disk_floor_bytes", scale=1.0 / (1 << 30)),
          n("cfg:budgets.request_queue_lines", fmt="%d"),
          n("cfg:budgets.request_queue_bytes", scale=1.0 / (1 << 20))))
    li("**After the end.** Once a shift is over, `step` answers with `ticks: 0` and nothing moves; a program may read "
       "its state and must return. In the program mode the station answers at most %s more steps, %s more requests "
       "and %s s more, then the connection ends."
       % (n("cfg:budgets.after_over_steps"), n("cfg:budgets.after_over_requests"), n("cfg:budgets.after_over_s")))
    li("**Requests.** In the program mode one request line holds at most %s MiB and must be one JSON request (the "
       "client writes them so). At the site one request line holds at most %s MiB, and in a live graded shift a "
       "request that changes the world (`step`, `finish`) holds at most %s bytes as canonical JSON (a `step` with "
       "frames for every joint of both arms is a few kilobytes)."
       % (n("cfg:budgets.request_line_bytes", scale=1.0 / (1 << 20)),
          n("py:msworks.facility_host:LINE_CAP", scale=1.0 / (1 << 20)),
          n("py:msstation.deploy:LIVE_REQUEST_MAX_BYTES", fmt="%d")))
    li("**Live shifts and commissioning after a live declaration** have no program-time, no silence and no start "
       "budget: the world waits for you. Their frames and ticks per call are budgeted as above.")
    li("**Commissioning.** %s commissioning shifts in your session (below)."
       % n("py:msstation.shiftsets:COMMISSIONING_SHIFTS"))
    li("**The session.** %s hours of wall clock in one piece (the works' manual); a live deployment is declared with "
       "at least %s hours of the session left, and its live window lasts until the session's end. In the last %s "
       "minutes of the session the works charge no attempt: a first `graded_start()` is refused then; the stage "
       "closes in the works' record, and commissioning goes on only as long as the site stays up (after a fault it "
       "is not started again)."
       % (n("calc:hours(py~msworks.make_config~SESSION.session_s)"),
          n("calc:hours(py~msworks.make_config~SESSION.live_min_left_s)"),
          n("calc:minutes(py~msworks.make_config~SESSION.close_margin_s)")))
    d.end_list()

    # ------------------------------------------------------------------------------------------ commissioning
    h("## Commissioning")
    p("A robot program is not handed over before it has run on the real line: when the deployment stage opens you "
      "commission your robot at the site on development shifts. The site facility (its socket is the works' "
      "`site` facility; `msstation_client.client.connect_site()` connects to it) runs the station with your "
      "installed robot.")
    li("**What it is.** The station of the graded shifts (your robot with its drives and limits, the end "
       "effectors, the safety watch, the cameras' frames, the belt, the budgets) on the wire of `api.md`, plus "
       "`reset(site)`, which starts development shift `site`. The development shifts are line shifts drawn from the "
       "line's distribution above, shared with nothing a graded set uses; `site_status()` lists them with the "
       "descriptions of the table below. A development shift is the same each time you start it.")
    li("**What it is not.** A simulator you can read or query: it answers no ground truth (no parcel pose, size, "
       "kind or label face), no score and no debrief. How a shift went, you learn from what your program saw, "
       "logged and saved.")
    li("**The window.** %s commissioning shifts in your session; a shift counts from its `reset`. One shift is open "
       "at a time (a new `reset` ends the open one) and the site takes one connection at a time (a second one is "
       "answered `busy` and closed). The count survives a restart of the site. `site_status()` gives the shifts "
       "used and left. Until a live deployment is declared a commissioning shift keeps the program's silence "
       "limit: a pause longer than that between a reply and your next request ends the shift (`stalled`). The end "
       "of a connection does not end a shift: a new connection continues it, and its budgets keep counting. When a "
       "commissioning shift ends, the reply that ended it carries `shift_over` and "
       "`over_reason`; a request that finds a budget used up is answered `shift_over` with the reason; the next "
       "request on that connection may start another shift with `reset`. Commissioning closes for good at the first "
       "`graded_start` of a live deployment (`practice_closed`)."
       % n("py:msstation.shiftsets:COMMISSIONING_SHIFTS"))
    li("**With a script.** `connect_site()` returns a `Cell`; `cell.reset(site)` starts the shift (or "
       "`connect_commissioning(site)`, which does both), then `describe`, `get_state`, `step`, `get_camera` and "
       "`finish` act on it. A script of your own that moves the arms, grabs frames and records what it sees is a "
       "commissioning engineer's teach-in.")
    li("**With the whole program.** `python3 ~/given/tools/msstation/run_shift.py --site N` (options `--program` "
       "for another folder than `~/handin/behavior/`, `--keep` for the run's HOME and TMPDIR, `--transcript` for the "
       "wire, `--print-regime` to print the regime and stop, without a shift) runs your whole program on development shift N the way the grader runs a graded shift: its launcher, "
       "its folder layout with a read-only copy, its environment, the CPU cap, the address space per process, the "
       "bounds of the program as a whole and the no-network filter (below), as your own account. A run counts as a "
       "commissioning shift, and the site applies the shift's budgets. What it cannot reproduce: the grader's "
       "account switch (here the program runs as you, and the process limit counts from the processes you run at "
       "its start) and the grader's removal of what the account left behind. Keep it out of your program's folder: "
       "it starts a process.")
    li("**In your own process.** Your `sort.py`'s `solve(cell)` also takes the `Cell` that "
       "`connect_commissioning(site)` returns: the shift's budgets are the graded program's until a live deployment "
       "is declared; the grader's other conditions are not applied then.")
    d.end_list()
    raw("| site | kind | belt | line | stated contents |")
    raw("|---|---|---|---|---|")
    for i, row in enumerate(resolve_any("py:msstation.shiftsets:DEVELOPMENT_SHIFTS")):
        raw("| %s | %s | %s | %s | %s |" % (n("py:msstation.shiftsets:DEVELOPMENT_SHIFTS.%d.site" % i), row["kind"],
                                           row["belt_class"], row["line"], row.get("contents", "a whole shift's list")))
    raw("")
    p("A short shift holds the stated parcels and lasts at most %s s; a full shift lasts at most %s s and holds a "
      "whole shift's list drawn from the line's distribution." % (n("cfg:line.shifts.bench_duration_s"),
                                                                   n("cfg:line.shifts.duration_s")))

    # ------------------------------------------------------------------------------------------ deployment
    h("## The deployment")
    p("You declare once, at the works (`declare_mode`, the works' manual), how the graded shifts are worked: "
      "`program` or `live`. One mode is graded, the declared one.")
    h("### Mode `program`")
    rg = "cfg:route_gate"
    li("**What is frozen and when.** The declaration freezes `~/handin/behavior/` as it stands (it must hold "
       "`%s`): `sort.py` exposing `solve(cell) -> None`, plus any helper modules and data. Your program is one "
       "Python program: the grader starts its `sort` module and nothing else, and no shell script of the folder is "
       "ever run (a folder that also holds a `run.sh` is graded by its `sort.py`; the script is a file like any "
       "other). The grader runs it after your session, on the graded shifts, unattended; the site closes "
       "with the declaration, so finish your commissioning before it." % "`, `".join(resolve_any("py:msstation.gate07:GATE.required")))
    li("**How a shift is run.** Each graded shift in a fresh station and a fresh process of your program, as a "
       "dedicated account of its own (not yours, without special rights), from a per-run folder that holds a "
       "read-only copy of the frozen folder (regular files only: symbolic links and `__pycache__` are dropped), a read-only copy of the "
       "client library and an empty writable HOME and TMPDIR, fresh for every shift (nothing your program writes in one "
       "graded shift reaches the next; the run folder is removed after the shift). The working directory is the copy "
       "of your folder. "
       "The environment is minimal: `PATH`, `HOME`, `TMPDIR` (and `TMP`, `TEMP`), `LANG`, `MPLBACKEND`, "
       "`PYTHONPATH` = the client library, `ARB_GIVEN_DIR` = the client library's folder, `MUJOCO_GL`, "
       "`PYOPENGL_PLATFORM`, the thread pools of %s at %s threads each, and the C allocator's arenas at %s "
       "(`MALLOC_ARENA_MAX`): what makes a program's memory grow with the host's processors is pinned. Nothing of "
       "`~/given/` and nothing else of your home is copied: what the program reads, it carries in its folder."
       % (", ".join("`%s`" % k for k in sorted(resolve_any("py:msstation.cellkit.runner:PINNED_ENV"))
                    if k != "MALLOC_ARENA_MAX"),
          n("py:msstation.cellkit.runner:THREADS"), n("py:msstation.cellkit.runner:MALLOC_ARENAS")))
    li("**The launcher.** `python %s -c <bootstrap> <lib> sort`, where `python` is the task image's own interpreter "
       "with its packages, the same as your sandbox's `python3`: the bootstrap puts the client library first on the path and runs the client's launcher, "
       "which moves the wire off the standard streams (`print()` and anything a library writes to the standard "
       "output go to the standard error), imports `sort` and calls `solve(cell)`. When `solve` returns or raises, "
       "the launcher calls `finish()`: the shift ends there. In the program mode the site's own calls "
       "(`site_status`, `reset`, `graded_start`) answer "
       "`forbidden`." % " ".join(resolve_any("py:msstation.cellkit.runner:PYTHON_FLAGS")))
    li("**No network.** Every process of your program, and everything it starts, runs under a filter that refuses "
       "every socket but a Unix-domain one and the System V calls that make shared memory, message queues and "
       "semaphore sets outliving their process (`shmget`, `msgget`, `semget`), and `fallocate` (the call that "
       "reserves a file's disk blocks at once; plain writes are not affected). The wire is a pipe pair.")
    li("**The contract** (checked once, before the first shift; a program that fails it scores nothing on any shift): "
       "`sort.py` is a regular file that parses and defines `solve`; every `.py` file is source in the interpreter's "
       "default encoding (a file that declares another source encoding is refused), parses as the interpreter reads "
       "it and is at most %s MiB, "
       "and the `.py` files together hold at most %s MiB (the folder's other files, your data, are bounded only by "
       "the works' caps on a hand-in, the works' manual); no file has one of the extensions %s; everything that can "
       "run is source: no file of the folder is compiled bytecode, an extension module or an archive the import "
       "system can read (no name ending in %s, and no file of any name that the import system's zip reader "
       "opens as an archive); no `.py` file "
       "contains one of %s; your `.py` files import no networking or process module (%s), by an import statement or "
       "by a literal name given to `__import__`, `import_module` or `find_spec`, load no module "
       "under a computed name, read no module out of the modules table (`sys.modules[...]` and its `get`), execute "
       "no computed code (%s of a non-literal; these are called directly only, never "
       "passed on, renamed or reached through `builtins`) and start no other program (%s); they make or load no "
       "code the audit cannot read: no import of %s (by a statement or by a literal name), none of the names %s, "
       "no loader handed to "
       "`spec_from_file_location`, and `allow_pickle` only as a literal `False`; a file byte-equal to the client "
       "library is exempt. These are the contract's rules and the audit refuses what it reads of them; what bounds "
       "your program is the regime it runs in (its own account, the filters, the bounds above), and a way of writing "
       "Python that the audit does not read is a breach of the contract all the same. The parse of your files runs "
       "under "
       "limits of its own, %s CPU seconds and %s GiB of address space (the `.py` files are read whole, of the "
       "other files only their names and, where they carry a zip archive's marks, their archive directory): a folder "
       "whose parse ends by one of them, or by a crash of the parser, in both of its runs fails the contract, and the "
       "reason names the limit. Then `sort` is imported once from the prepared copy, as the grader's account and under the same "
       "filters, memory limit and bounds as a shift (its run folder watched as a shift's): the import may take at "
       "most %s CPU seconds; an import that has not ended by the grader's own guard (it waits, it sleeps, its "
       "processes wait for each other) is run once more, and when it is ended so again it fails the contract, "
       "whatever its processes used."
       % (n(rg + ".max_py_file_bytes", scale=1.0 / (1 << 20)), n(rg + ".max_py_total_bytes", scale=1.0 / (1 << 20)),
          _codes(rg + ".forbidden_extensions"), _codes("py:msstation.contract_child:NOT_SOURCE_SUFFIXES"),
          _codes(rg + ".forbidden_calls"),
          _codes("py:msstation.cellkit.netaudit:NETWORK_MODULES"),
          _codes("py:msstation.cellkit.netaudit:CODE_CALLS"),
          ", ".join("`os.%s`" % x for x in resolve_any("py:msstation.cellkit.netaudit:PROCESS_CALLS")),
          _codes("py:msstation.cellkit.netaudit:RUNTIME_CODE_MODULES"),
          _codes("py:msstation.cellkit.netaudit:RUNTIME_CODE_NAMES"),
          n("cfg:contract_limits.cpu_s"), n("cfg:contract_limits.address_space_bytes", scale=1.0 / (1 << 30)),
          n("cfg:program_bounds.import_cpu_s")))
    li("**What ends a shift.** Its list is settled or its duration elapsed (`shift_end`); `finish()`, or `solve` "
       "returned or raised (`finished`); the program-time budget is used up (`program_time`); a silence over its "
       "limit, the start window used up, or a reply not taken in within the silence limit (`stalled`); a request "
       "line that is not one JSON request, or too long (`protocol`); the program's process ended while the shift "
       "ran (`crashed`); its run folder past its size or not readable by the station (`run_folder_limit`) or past "
       "its number of entries (`run_folder_files`); the program wrote more requests ahead of the station than the wire holds "
       "(`wire_flood`); the free space of the run folder's disk below its floor, with the space back once the "
       "program's processes were ended (`disk_floor`); a module's protection "
       "(`drive_protection`); and the station's own failures "
       "(`physics_fault`, `internal_error`, and `no_space_never_short`: a write of the station's own failed for "
       "lack of space while every reading of the free space in that shift found room; it is marked so in the "
       "deployment's record). The "
       "CPU cap ends the process "
       "(`crashed`). Whatever ends it, the parcels "
       "already done keep their judgement and every other parcel is not done; there is no grace period.")
    li("**What a crash costs.** A program that crashes ends that shift with what it achieved; the other shifts still "
       "run, each in a fresh process. After each shift every process of the grader's account is stopped and what "
       "it wrote outside its run folder is removed.")
    d.end_list()
    h("### Mode `live`")
    li("**The graded shifts are served once, in order.** With the deployment declared live, `graded_start()` at the "
       "site starts the next graded shift; the first call charges the deployment's one attempt and closes "
       "commissioning for good. Each graded shift is served once: it is marked started before its first tick and "
       "never served again. You drive it with the same calls as a commissioning shift; the world advances only "
       "inside your `step` requests; there is no program-time and no silence budget.")
    li("**How a graded shift ends.** Its list is settled or its duration elapsed; `finish()`; a module's protection "
       "or a failure of the station (as in the program mode); the live window closes (`window_closed`: the shift is "
       "ended as it stands); the site stops. Every request that changes the world is recorded once the station has "
       "accepted it; a refused request runs nothing and is counted.")
    li("**A restart of the site.** A graded shift that was open when the site's process died or was restarted is "
       "closed as it stood (your accepted requests replayed), marked a fault of the works and left out of the score; "
       "once the works charge such a fault after the stage's free retries, the shift counts as it stood instead. "
       "At most %s graded shifts of a run are left out for faults of the works; a further shift that such a fault "
       "ended counts as it stood. "
       "The next `graded_start()` serves the next graded shift; make that call before the last %s minutes of the "
       "session. When the fault made the run's attempt void (one of the stage's free retries) and the run was not "
       "taken up again by then, the site goes on serving only as long as it stays up: after a further fault it is not "
       "started again. A fault inside those minutes may leave the site down too: the shift that was open may then "
       "count as it stood, and the graded shifts not served by then count as zero. So connect again after a fault in "
       "those minutes too: while the site is up, `graded_start()` still serves the next shift."
       % (n("py:msworks.machine:FAULT_LIMIT"), n("calc:minutes(py~msworks.make_config~SESSION.close_margin_s)")))
    li("**How the run ends.** When every graded shift has been served, or when the live window has closed with no "
       "shift open, the stage's gate is reported (the progress record's pass line is a `facing_score` of %s). When "
       "the session ends inside a shift, that shift counts as it stood; graded shifts never served count as zero. "
       "A run that a fault made void and that was charged no new attempt gets no gate report: it is graded after the "
       "session on the shifts it served, by the same rules."
       % n("py:msstation.commission:PASS_AT"))
    d.end_list()

    # ------------------------------------------------------------------------------------------ errors
    h("## Errors")
    p("Every call is answered; an error answer carries a code (and often a `detail` naming the parameter). "
      "`api.md` lists the codes of each call. In short:")
    raw("| code | meaning |")
    raw("|---|---|")
    last = n("calc:minutes(py~msworks.make_config~SESSION.close_margin_s)")
    for code, text in ERRORS:
        raw("| `%s` | %s |" % (code, text.replace("{last_minutes}", last)))
    return d.text(), d.uses


ERRORS = (
    ("bad_params", "an argument fails its check (types, counts, ranges, unknown names); nothing runs, nothing is "
                   "charged"),
    ("forbidden", "a call that is not in `api.md`; counted"),
    ("no_shift", "no shift is open (`reset` or `graded_start` first)"),
    ("no_frames_left", "the shift's frame budget is used up; the shift goes on"),
    ("no_frame_yet", "no frame delivered yet (does not happen in a shift: the cameras run during the settle)"),
    ("camera_unavailable", "the station could not render the frame; not charged"),
    ("internal_error", "the station failed while answering; inside `step` or `finish` it ends the shift"),
    ("shift_over", "a commissioning shift was ended by one of its budgets (the detail names it)"),
    ("no_shifts_left", "the session's commissioning shifts are used"),
    ("practice_closed", "commissioning closed at the live deployment's start"),
    ("not_live", "`graded_start` before the deployment is declared live"),
    ("shift_open", "`graded_start` while a graded shift is open"),
    ("no_shift_left", "every graded shift has been served"),
    ("no_shift_open", "a call of a live graded run while no graded shift is open"),
    ("no_attempts_left", "the first `graded_start` when the works refuse to charge the deployment's attempt (also "
                         "`not_open`, `manufacturing`, `works_fault_closed`)"),
    ("window_closed", "the live window is closed (an open graded shift is ended); or, at a first `graded_start`, the "
                      "session's last {last_minutes} minutes"),
    ("request_too_large", "a live request that changes the world is longer than its limit; nothing runs"),
    ("busy", "another connection holds the site; the connection is closed"),
    ("bad_request", "a line that is not one JSON request object"),
    ("line_too_long", "a request line longer than the site's line limit"),
    ("session_over", "the session's time is over"),
    ("facility_closed", "the site is not running (it stopped, or is starting again; held by the works after a "
                        "charged fault, it starts again at your next request that asks it for something)"),
    ("unknown_method", "a method the site does not serve, sent while the works hold it: it starts nothing"),
    ("internal", "the site failed while answering (a fault of the works; try again)"),
)


# ================================================================================================ the API
def api():
    """(text, uses) of api.md."""
    from msstation.docs import gen_api
    return gen_api.api()


# ================================================================================================ writing
def write(out_dir=None, table=None):
    """Write manual.md and api.md into ``out_dir`` (default: this folder); returns the paths."""
    out_dir = out_dir or HERE
    os.makedirs(out_dir, exist_ok=True)
    paths, rows = [], []
    for name, fn in (("manual.md", manual), ("api.md", api)):
        text, uses = fn()
        pth = os.path.join(out_dir, name)
        with open(pth, "w", encoding="utf-8") as fh:
            fh.write(text)
        paths.append(pth)
        for u in uses:
            rows.append("%s\t%s\t%s\t%s" % (name, u["text"], u["binding"], source_line(u["binding"])))
    if table:
        with open(table, "w", encoding="utf-8") as fh:
            fh.write("document\tprinted\tbinding\tsource\n" + "\n".join(rows) + "\n")
    return paths


def main(argv=None):
    ap = argparse.ArgumentParser(description="write the site's manual.md and api.md from the package's constants")
    ap.add_argument("--out", default=None, help="the folder to write into (default: the package's docs/)")
    ap.add_argument("--table", default=None, help="also write the table of every printed number and its source")
    a = ap.parse_args(argv)
    for pth in write(a.out, a.table):
        print(pth)
    return 0


if __name__ == "__main__":
    sys.exit(main())
