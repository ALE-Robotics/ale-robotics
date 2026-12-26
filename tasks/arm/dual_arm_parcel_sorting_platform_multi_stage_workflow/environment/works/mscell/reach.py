"""Rule B10 of the cell's standard: from a loose unit's rest on the bench there is a grasp of the cell's hand that
holds the unit, that the hand can make, and whose hand pose at the unit's place (and at a stand-off back along the
unit's insertion) the Panda of the unit's side reaches with the cell's own kinematics, its links clear of the robot
built so far, the fixture and the bench.

The check uses the cell's kinematics and geometry (no contact is solved, no path from the rest to the place):
  * the grasps of a unit (`unit_grasps`, in the unit's frame, computed once per unit): the fingers closing along an
    axis of the unit's box, or that axis turned by `turns_deg` about the approach, the hand approaching along another
    axis of the box, the fingertips `depths_m` in from the box's face, at `offsets` across the box (a share of its
    width along the third axis); two antipodal pads: at least 3 of 5 parallel ray pairs (5 mm apart) meet the unit's
    collision pieces, their widths within `width_spread_m` of each other and within the gripper's grasp range
    (`benchplan.LIMITS` grip_width_min_m, grip_width_max_m), each side's contact points flat and facing the closing
    axis (within `antipodal_axis_deg`, for a turned closing axis `antipodal_deg`); each grasp also with the hand
    turned by a half turn about its approach;
  * from the rest: a grasp counts for a rest when, with the unit in that rest, its approach axis is within
    `rest_tilt_max_deg` of straight down and its tool point at least `grip_floor_m` above the bench (on a riser:
    above the riser's foot, the riser `riser_m` high);
  * (c) the hold of the unit kept still: the moment of the unit's weight about the pads' closing line stays at most
    `moment_limit(width)` at the rest, at the place and on the turn between (the direction of gravity in the unit's
    frame carried along the great circle from the rest's to the place's, `turn_samples` steps); the limit is the
    moment the cell's pads were measured to hold when it is there from the lift on (`moment_hold_m` per newton of one
    finger's force, the force the gripper's law gives at the grasp's width with the target width 0), times
    `moment_margin`;
  * reported, never judged: the hold under the turn. A moment that the turn from the rest to the place brings on (along
    the same great circle, the largest growth of the weight's moment about the closing line beyond its value at the
    rest in the same sense, or the largest moment of the other sense: `turn_moment`) is held only up to `turn_hold(width)` (`turn_hold_m` per newton of one finger's force); a
    unit's report gives that figure at the grasp B10 chose and at the best grasp of the same rest that passes (c) and
    (a) (`turn_best`), and a plan's report lists the units above the turn hold;
  * (a) the hand: the cell's hand at the grasp with its fingers at the grasp's width (each finger half of it), every
    part of the hand but the pads (the palm, the finger links) at least `hand_clear_mm` off the unit;
  * the hand pose at the place: the grasp carried rigidly with the unit to the unit's design pose, the base unit in
    the fixture at its nominal pose (the rest's turn about the vertical and its place on the bench do not change it);
  * the arm: the Panda that builds the unit's side of the robot (a unit without a side: either Panda); the cell's own
    differential inverse kinematics (`controller.PandaController` in its Cartesian mode, with its joint ranges and
    rate limits), run on the commanded posture from each of `IK_STARTS` in turn for at most `ik_ticks` ticks; the
    hand pose is reached when the tool point ends within `tol_pos_mm` and `tol_ang_deg` of it (the mates' fastening
    tolerances). At most `ik_grasps_max` grasps that pass (c) and (a) go to the kinematics per rest, in the grasps'
    order, each from at most `ik_starts` starts; the first candidate that passes every check ends the rest's search,
    and the bench planner tries at most `benchplan.rests_max()` rests of a unit, the first that passes ending the
    unit's search (`search_bound` gives the most kinematics ticks one unit's search can take);
  * (b) the posture: with the unit where the hand hands it over to the capture (`handover_m` short of home), and at
    the stand-off `standoff_m` back along the insertion of the unit's mate (the kinematics run again from the posture
    at the place), the hand and fingers (the fingers at the grasp's width) at least `hand_robot_clear_mm` (a negative
    value: at most that deep) and every other link of that Panda but its base at least `arm_clear_mm` off the robot
    built so far (the base unit and every unit of the same arm, or of no arm, whose mate comes earlier in the build
    order, all at their design poses) and off the bench, and its links other than the pads at least `hand_clear_mm`
    off the unit it holds.
A unit passes when one of its rests has one such grasp. This is the `record` level (`LEVELS`). The `construct` level
(`construct_rest`, `construct_draws`, `benchplan.plan_for_kit(..., level="construct")`) asks instead: a firm grasp
(`seat_flatness`, `firm_figures`: flat parallel seats and the weight times the distance from the centre of mass to the
closing line at most `firm_hold(width)`), (a), the reach and (b) at the place and the stand-off as above, and the
pick-up (`rest_pickup`: the hand pose at the rest reached, the posture clear as in (b)) in every drawn layout of
`jitter_draws` around the rest; its refusal (`construct_finding`, `finding_text`) gives the failed condition's numbers
first and no rest, grasp pose or approach direction. The direction from which the hand meets the unit at its place
is reported (`approach_deg`: the angle between the horizontal part of the hand's approach axis and the direction from
the Panda's base axis to the place) and is not a condition. A refusal names the check that stopped the candidates
that came furthest: `c` (the smallest moment found, against the limit), `a` (the largest clearance of the hand),
`reach` (the smallest miss of the kinematics), `b` (the largest clearance of the posture, at the place or at the
stand-off, with the Panda's link and what it meets). `RestReach(kit, panda_dir)` holds the models of one kit;
`.check_rest(unit, R, riser)` judges one rest; `check_plan(kit_dir, panda_dir, plan)` judges the rests of a bench plan
as they are.
"""
import math

import numpy as np

__all__ = ["REACH_LIMITS", "SEARCH_LIMITS", "LIMITS_ALL", "LEVELS", "IK_STARTS", "POSTURE_STARTS", "HAND_BODIES", "PAD_RIG", "ARENA_BYTES", "RestReach", "unit_grasps", "grasps_in_rest",
           "check_plan", "finding", "weight_moment", "turn_moment", "moment_limit", "turn_hold", "finger_force_N", "search_bound", "turn_figures",
           "turn_summary", "STAGES", "firm_hold", "com_line_m", "seat_flatness", "firm_figures", "com_line_grasps", "jitter_draws", "drawn_rest",
           "footprint_centre", "construct_finding", "finding_text", "construct_projection", "FINDING_TEXT_MAX", "construct_search_bound",
           "refusal_line", "report", "REPORT_OBJECTS", "n_layouts", "FIXTURE_CORNERS", "CONSTRUCT_STAGES", "construct_rays_bound",
           "firm_weight_limit_N", "firm_shares", "seat_matches", "FIRM_RULE_KEYS", "SEAT_TEST_KEYS", "face_seat_grasps", "unit_faces", "condition_limit",
           "work_bound", "PROJECTION_KEYS", "HOLD_SEEN", "UNITS_SEEN", "ARM_MET_SEEN", "centre_on_seat"]

REACH_LIMITS = {
    "tol_pos_mm": 1.5,
    "tol_ang_deg": 3.0,
    "ik_ticks": 900,
    "ik_grasps_max": 24,
    "depths_m": [0.003, 0.004, 0.006, 0.010, 0.014, 0.020, 0.028, 0.036, 0.048],
    "offsets": [-0.4, -0.3, -0.2, -0.1, 0.0, 0.1, 0.2, 0.3, 0.4],
    "turns_deg": [0.0, 15.0, -15.0, 30.0, -30.0, 45.0, -45.0],
    "width_spread_m": 0.006,
    # the pads' contact rays: a pair at the grasp's centre and four pairs this far off it, at least `ray_pairs_min` of
    # the five meeting the unit
    "ray_spacing_m": 0.005,
    "ray_pairs_min": 3,
    "width_preferred_m": [0.015, 0.065],
    "antipodal_deg": 15.0,
    "antipodal_axis_deg": 35.0,
    "rest_tilt_max_deg": 60.0,
    "grip_floor_m": 0.015,
    "riser_m": 0.035,
    "approach_vertical_deg": 30.0,
    # (c) the hold of a unit kept still: the moment about the pads' closing line a grasp may carry, per newton of one
    # finger's force, below what the cell's pads held with the moment there from the lift on (the pad rig, `PAD_RIG`,
    # the moves that ended at their goal, flat seats 30, 50 and 70 mm wide: 0.0108, at least 0.0146, at least 0.0104),
    # and the share of it a grasp may use
    "moment_hold_m": 0.0099,
    "moment_margin": 1.0,
    "turn_samples": 24,
    # (a) the hand's parts other than the pads off the unit it holds (a negative value: at most that deep into it);
    # (b) the hand and fingers, and the cell arm's other links, off the robot built so far and the bench
    "hand_clear_mm": -0.5,
    "hand_robot_clear_mm": -0.5,
    "arm_clear_mm": 3.0,
    "standoff_m": 0.02,
    "handover_margin_m": 0.001,
    # the start postures of the kinematics per grasp (IK_STARTS and POSTURE_STARTS), and the solves per reached start
    # (the place, the hand-over, the stand-off)
    "ik_starts": 8,
    "ik_solves_per_start": 3,
    # the seat test (`seat_flatness`, a note's seat_flat): a 3 x 3 grid of ray pairs along the closing axis,
    # `seat_ray_across_m` apart across the closing line and `seat_ray_along_m` apart along the approach; every pair
    # meets the unit, each side's hits within `seat_flat_mm` of their plane, that plane within `seat_face_deg` of square
    # to the closing axis, the pairs' widths within `seat_width_spread_mm` of each other
    "seat_ray_along_m": 0.0085,
    "seat_ray_across_m": 0.010,
    # the patch those rays span on each face (twice each spacing: across the closing line, along the approach); a pair
    # of faces is a seat candidate when their overlap holds it (`face_seat_grasps`)
    "seat_patch_across_m": 0.020,
    "seat_patch_along_m": 0.017,
    "seat_flat_mm": 0.5,
    "seat_face_deg": 5.0,
    "seat_width_spread_mm": 1.0,
    # the fixture's own play: the base unit's place on the bench is drawn within this much of nominal along x and y
    # (`kitdata.CELL_STANDARD` fixture jitter_m); a note's place clearance is figured again with the fixture (the base
    # unit and the robot with it) at the four corners of that square, the kinematics started from the nominal posture
    "fixture_play_m": 0.01,
    # the hand open (a note's open room and retreat): its fingers at the seat's width plus `hand_open_side_m` a side (at
    # most the gripper's opening); the retreat at the hand-over and `retreat_back_m` back along its approach
    "hand_open_side_m": 0.005,
    "retreat_back_m": 0.02,
    # the work, counted (`RestReach.spend`): the cap of loose units of a kit; a work is one kinematics tick, a clearance
    # judged counts `clearance_work`
    "kit_loose_units_cap": 24,
    "clearance_work": 10,
    # and one distance between two pieces judged counts this much work (measured: a tick 77 to 124 us, a distance 2 to
    # 9 us, the rest of a clearance under 1 us beside them)
    "pair_work": 1,
    # the assembly notes (`notes.py`): the cell's pad friction coefficient (`cell.CELL_CONFIG` pad_friction) for the
    # weight's share of the pads' static friction; the distances of a note are reported up to this much; each unit's
    # notes have this share of work (kinematics ticks plus `clearance_work` per clearance and `pair_work` per distance)
    "pad_mu": 1.0,
    "notes_room_cap_mm": 50.0,
    "notes_unit_work": 60000,
    # a note's hold under a turn (never judged): the moment about the pads' closing line the pads hold while the hand
    # turns a quarter turn about that line at the controller's full rate, per newton of one finger's force (measured
    # in the cell with the pad rig, the move ending at its goal: flat blocks 30 to 70 mm wide, 0.0054 to 0.0069)
    "turn_hold_m": 0.0054,
}
# the limits of the seat-and-layout search behind the old entry points' second level (`LEVELS[1]`): not part of
# the cell's printed rule, read by no step of `assembly_part.review`
SEARCH_LIMITS = {
    # the grasps of a rest checked by (a) to find its best grasp for the turn report, at most
    "turn_best_hand_checks": 24,
    # the firm grasp's terms, read from the pad rig's map (`tests/firm_rig.py`, 1,629 cases: seats 20 to 70 mm, 2 to
    # 20 N, the centre of mass up to 60 mm across and 25 mm along the closing line, the pads' patch inside the faces
    # or reaching past an edge; a block moved when it left the hand or turned more than 8 deg or shifted more than
    # 25 mm in it): the moment about the closing line the pads hold per newton of one finger's force (the turn hold
    # of the earlier rig); the pads' friction coefficient (the cell's pad friction) and the carry's acceleration (the
    # controller's peak tool acceleration on the rig's moves, 8.66 m/s2) for the weight; one margin for both (every
    # case that moved with its patch covered used at least 1.21 of these limits)
    "firm_moment_hold_m": 0.0054,
    "firm_pad_mu": 1.0,
    "firm_carry_accel_m_s2": 8.7,
    "firm_margin": 1.0,
    # the layouts the cell can draw around a rest (the episode's jitter of every unit: a turn about the vertical through
    # its footprint's centre and a shift on the bench): the turn's two ends and its middle (no shift), the corners
    # below and `jitter_keyed_draws` keyed draws of the same law; a rest passes when every draw has a grasp that passes
    "jitter_yaw_deg": 30.0,
    "jitter_xy_m": 0.03,
    "jitter_keyed_draws": 2,
    # the jitter's corners among the layouts tried: each end of the turn with the shift at the edge of its disc along
    # +x, +y, -x and -y of the bench (`jitter_corner_dirs` of those four directions)
    "jitter_corner_dirs": 4,
    # the firm grasps of a rest that pass (a), the reach and (b) at the place and the stand-off, kept to serve the draws,
    # at most
    "construct_grasps_max": 6,
    # the seats tested for a refusal's firm-grasp numbers (in the order of the share of the hold they would use), at most
    "firm_summary_seats": 600,
    # the seat tests of one unit (`seat_flatness`, 9 ray pairs each) at the construct level, at most
    "firm_seats_max": 1200,
    "hand_back_m": [0.02, 0.04],
    # the seat candidates from the unit's own faces (`face_seat_grasps`): the pairs of faces judged, at most (the
    # largest overlap first), and the grasp places per pair and approach
    "face_pairs_max": 48,
    # the faces of a unit's pieces that the seat candidates are drawn from, at most (the largest first)
    "face_faces_max": 400,
    "face_places_per_pair": 3,
    "unit_search_work": 600000,
    "plan_check_work": 100000,
    # the placements of one rest on the bench judged, at most
    "construct_placements_max": 3,
    # the moves the hold is shown for (the pad rig's joint-mode, streamed and contact batches): no joint's commanded
    # position, and in the Cartesian mode not the tool's commanded orientation, turns more than `hold_step_rad` in one
    # tick (`hold_rate_rad_s` at the cell's tick), besides the Cartesian moves of the map's kinds at the controller's
    # speed and acceleration
    "hold_step_rad": 0.005,
    "hold_rate_rad_s": 0.5,
}
# every limit the module reads (the printed table first)
LIMITS_ALL = __import__("collections").ChainMap(REACH_LIMITS, SEARCH_LIMITS)
# the keys the seat test reads (`seat_flatness`): the manual and the rule text print each of them with its table's value
SEAT_TEST_KEYS = ("seat_ray_across_m", "seat_ray_along_m", "seat_flat_mm", "seat_face_deg", "seat_width_spread_mm")
# the keys the old entry points' second level reads for its firm grasp (`firm_figures`), besides the seat test
FIRM_RULE_KEYS = SEAT_TEST_KEYS + ("firm_moment_hold_m", "firm_pad_mu", "firm_carry_accel_m_s2", "firm_margin")
# the carries for which the firm hold is shown, and what was seen beyond them: the pad rig's map is of Cartesian carries
# at the controller's speed and acceleration; a seat that passes the firm rule (a unit of 4.95 N on a 55.2 mm seat, its
# centre of mass on the closing line and 17 mm along it) turned and slid in joint-mode carries at the rate below and at
# the joints' full rate, with contacts near the place
HOLD_SEEN = {"joint_rate_rad_s": 0.35, "turned_deg": [9.3, 15.4], "slid_mm": [8.0, 10.0],
             # the pad rig: a quarter turn of the hand about its approach faster than the bound turns a held unit about
             # that axis (deg per quarter turn, blocks and the upper forearm), a Cartesian turn or the joint mode at
             # its full rate, postures streamed every second tick at 0.35 to 0.5 rad/s; a contact of the held unit
             # with a fixed post at up to `contact_m_s`, the hand driven `contact_mm` past the touch, moved none,
             # `contact_lost_mm` past pulled every one out
             "az_lo_deg": 5.7, "az_hi_deg": 14.6, "az_cart_deg": 6.0, "az_step_lo_deg": 8.8, "az_step_hi_deg": 14.6, "az_half_hi_deg": 17.6,
             "contact_m_s": 0.45, "contact_mm": 20.0, "contact_lost_mm": 40.0, "contact_force_N": 96.0}
# the two levels of the cell's check of a kit: `record` (rule B10 as built: the hold of a unit kept still, the place
# and the stand-off at the nominal layout; for a release the works hold on record) and `construct` (the firm grasp and
# every draw of the layout)
LEVELS = ("record", "construct")
# what the cell's pads were measured to hold (the pad rig, `tests/pad_rig.py`: a 1 kg block 40 mm across and 60 mm high
# held at its centre by the left Panda 0.45 m in front of its base, the hand pointing down, its centre of mass moved
# off the closing line; one Cartesian target a move at the controller's speed limits), read from the moves that ended
# at their goal with no joint at its range limit (`tests/inplace.py`): the lift (0.15 m), the carry (0.20 m) and the
# quarter turn about the closing line and back. "held_from_the_lift_Nm": the largest moment held with the moment there
# from the lift on (the centre of mass off the line square to the approach; a figure marked in
# "lower_bound_from_the_lift" is the highest level the rig tried: the pads held it); "held_when_turned_on_Nm": the
# largest held when the quarter turn about the closing line at the controller's full rate brought the moment on (the
# centre of mass off the line along the approach), "held_when_turned_on_in_steps_Nm" the same turned in 8 deg steps
# (30 and 50 mm); with the centre of mass on the line, the block's turn and slide in the hand after the lift and carry,
# after the quarter turn and after the turn back; the moves that did not end at their goal in that posture: the
# quarter turn across the closing line (its end this far from the goal) and the one about the approach (this far, a
# joint at its range limit)
PAD_RIG = {"mass_kg": 1.0, "block_across_mm": 40, "block_height_mm": 60, "in_front_m": 0.45, "lift_m": 0.15, "carry_m": 0.20, "step_deg": 8.0,
           "widths_mm": [30, 50, 70], "finger_force_N": [18.5, 30.9, 43.2],
           "held_from_the_lift_Nm": [0.20, 0.45, 0.45], "lower_bound_from_the_lift": [False, True, True],
           "held_when_turned_on_Nm": [0.10, 0.20, 0.30], "held_when_turned_on_in_steps_Nm": [0.15, 0.30],
           "carry_turn_deg": 2.0, "carry_shift_mm": 4.1,
           "turn_at_zero_moment_deg": 4.6, "shift_at_zero_moment_mm": 15.0, "back_turn_deg": 1.6, "back_shift_mm": 7.7,
           "narrow_seat_mm": 10, "pad_patch_mm": 17, "turn_across_off_goal_mm": 119.0, "turn_approach_off_goal_mm": 37.0}
# the same rig with units of released designs in place of the block (the unit's own collision pieces, mass and centre
# of mass, turned so that a seat the cell found is the rig's closing axis and approach; the hand at that seat, moved
# a few mm, or turned a half turn about its approach; held by the rig's jig until the fingers closed, or free on the
# bench), one run a placement, the same posture and moves (the ends of the moves not recorded in these runs): the
# largest turn and move of the unit in the hand over the lift, the carry and the quarter turn about the closing line
# and back; the placements turned by 10 deg or more there and the force of the hand's link that bore on the unit in
# each; the placements whose contacts were recorded and those in which a part of the hand other than the pads
# touched the unit, with the forces; the largest turn at the end of the quarter turn across the closing line and at
# the end of the move back from it
UNITS_SEEN = {"units": 6, "designs": 2, "placements": 29, "mass_kg": [0.49, 1.19], "seat_mm": [46, 70],
              "turned_deg": [3.9, 39.1], "moved_mm_max": 19.1, "turned_10": 4, "turned_10_deg": [11.3, 39.1], "turned_10_link_N": [84, 266],
              "contacts_recorded": 15, "contacts_seen": 12, "contact_N": [7, 380], "across_deg_max": 28.3,
              "back_across_deg_max": 55.2}
# the cell's rig (the same posture) in the quarter turn across the closing line and the move back, which were not done
# in place: a forearm unit held half turned, its far plate this far along the closing line from the pads' centre, met
# the carrying Panda's link 5 at every placement (runs, of them turned in the hand; the force held there and its peak
# in the run read tick by tick); in that run on the way back, two joints at their range limits, the hand sank this far
# and the unit met the bench (its force) and left one pad; two wrist brackets turned across and back from other lifts
# and senses: probes, those that met link 5 and the largest force there
ARM_MET_SEEN = {"far_mm": 126, "runs": 12, "moved": 3, "link5_N": 42, "link5_peak_N": 59, "sink_mm": 155, "bench_N": 208,
                "bracket_probes": 10, "bracket_met": 5, "bracket_link5_N_max": 78}
# the checks in the order a candidate meets them (a refusal names the one that stopped the candidates that came
# furthest)
STAGES = ("c", "a", "reach", "b_place", "reach_standoff", "b_standoff")
G_M_S2 = 9.81
# the starts of the inverse kinematics: the cell's park posture, the Panda's ready posture, the ready posture with the
# base joint turned by 0.8 rad either way
IK_STARTS = ([0.0, -1.76, 0.0, -3.0, 0.0, 1.5, 0.785], [0.0, -0.785, 0.0, -2.356, 0.0, 1.571, 0.785],
             [0.8, -0.785, 0.0, -2.356, 0.0, 1.571, 0.785], [-0.8, -0.785, 0.0, -2.356, 0.0, 1.571, 0.785])
# further starts for a posture clear of the robot (check (b)): the elbow swung by the third joint either way, the
# ready posture drawn in, the wrist turned
POSTURE_STARTS = ([0.0, -0.785, 0.9, -2.356, 0.0, 1.571, 0.785], [0.0, -0.785, -0.9, -2.356, 0.0, 1.571, 0.785],
                  [0.0, -0.3, 0.0, -2.6, 0.0, 2.3, 0.785], [0.0, -0.785, 0.0, -2.356, 1.2, 1.571, 0.785])
PARK_SPACING_M = 1.0
HAND_BODIES = ("hand", "left_finger", "right_finger")
# the simulation arena of the reach check's own model (kinematics and rays only: no contact is ever solved in it)
ARENA_BYTES = 64 << 20


def unit_grasps(m, d, ray_groups, unit_geoms, T_unit, lo, hi, com):
    """[{"G" (the tool pose in the unit's frame, 4 x 4), "width_m", "desc"}] of the grasps the cell's hand can make on
    the unit (its collision pieces in the model `m` with data `d`, the unit at the world pose T_unit): per closing axis
    and approach axis of the unit's box (lo, hi in its frame) and the closing axis turned by the listed angles about
    the approach, at the listed depths from the box's face and offsets across it: two antipodal pads (at least 3 of 5
    ray pairs meet the unit, widths within `width_spread_m` of each other, each side's hits flat and facing the
    closing axis), a width in [grip_width_min_m, grip_width_max_m]; each also with the hand turned by a half turn
    about its approach. Ordered: widths in `width_preferred_m` first, then by the distance from the centre of mass."""
    import mujoco
    from .benchplan import LIMITS
    L = LIMITS_ALL
    R, t0 = T_unit[:3, :3], T_unit[:3, 3]
    geomid = np.zeros(1, np.int32)
    sp, n_min = float(L["ray_spacing_m"]), int(L["ray_pairs_min"])
    offs = ((0, 0), (-sp, 0), (sp, 0), (0, -sp), (0, sp))

    def ray(o, v):
        for _ in range(40):
            dist = mujoco.mj_ray(m, d, o, v, ray_groups, 1, -1, geomid)
            if dist < 0:
                return None
            if int(geomid[0]) in unit_geoms:
                return o + v * dist
            o = o + v * (dist + 1e-4)
        return None

    out = []
    for ci in range(3):
        for ai in range(3):
            if ai == ci:
                continue
            bi = 3 - ci - ai
            for sgn in (1.0, -1.0):
                a_loc = np.zeros(3)
                a_loc[ai] = sgn
                ext_a = hi[ai] - lo[ai]
                for depth in L["depths_m"]:
                    if depth > ext_a - 0.003:
                        continue
                    for fb in L["offsets"]:
                        for rot_deg in L["turns_deg"]:
                            rot = math.radians(rot_deg)
                            g = 0.5 * (lo + hi)
                            g[bi] += fb * (hi[bi] - lo[bi])
                            g[ai] = (lo[ai] + depth) if sgn > 0 else (hi[ai] - depth)
                            c0, b0 = np.zeros(3), np.zeros(3)
                            c0[ci], b0[bi] = 1.0, 1.0
                            c_loc = math.cos(rot) * c0 + math.sin(rot) * b0
                            b_loc = np.cross(a_loc, c_loc)
                            cw = R @ c_loc
                            hits = []
                            for k, (oa, ob) in enumerate(offs):
                                gw = R @ (g + a_loc * oa + b_loc * ob) + t0
                                p1 = ray(gw - cw * 0.15, cw)
                                p2 = ray(gw + cw * 0.15, -cw) if p1 is not None else None
                                if p1 is not None and p2 is not None:
                                    hits.append((p1, p2))
                                if len(hits) + (len(offs) - 1 - k) < n_min:
                                    break
                            if len(hits) < n_min:
                                continue
                            ws = sorted(float((p2 - p1) @ cw) for p1, p2 in hits)
                            w = ws[len(ws) // 2]
                            if not (LIMITS["grip_width_min_m"] <= w <= LIMITS["grip_width_max_m"]) or ws[-1] - ws[0] > L["width_spread_m"]:
                                continue
                            flat = True
                            for side in (0, 1):
                                pts = np.array([h_[side] for h_ in hits])
                                _u, _s, vt = np.linalg.svd(pts - pts.mean(axis=0))
                                lim = L["antipodal_deg"] if rot_deg != 0 else L["antipodal_axis_deg"]
                                if _s[1] > 1e-4 and abs(float(vt[2] @ cw)) < math.cos(math.radians(lim)):
                                    flat = False
                            if not flat:
                                continue
                            centre = R.T @ (np.mean([0.5 * (p1 + p2) for p1, p2 in hits], axis=0) - t0)
                            z, y = a_loc, c_loc
                            G = np.eye(4)
                            G[:3, :3] = np.column_stack([np.cross(y, z), y, z])
                            G[:3, 3] = centre
                            desc = "close %s%s approach %s%s depth %.0f off %+.2f" % ("xyz"[ci], "" if rot_deg == 0 else " %+.0f" % rot_deg,
                                                                                     "+-"[sgn < 0], "xyz"[ai], depth * 1000, fb)
                            Gf = G.copy()
                            Gf[:3, 0], Gf[:3, 1] = -G[:3, 0], -G[:3, 1]
                            out.append({"G": G, "width_m": round(w, 4), "desc": desc})
                            out.append({"G": Gf, "width_m": round(w, 4), "desc": desc + " flipped"})
    wp = L["width_preferred_m"]
    out.sort(key=lambda o: (0.0 if wp[0] <= o["width_m"] <= wp[1] else 0.03) + float(np.linalg.norm(o["G"][:3, 3] - com)))
    for i, o in enumerate(out):
        o["i"] = i
    return out


def weight_moment(G, mass_kg, com, up_from, up_to, samples=None):
    """the largest moment (N m) of the unit's weight about the pads' closing line of grasp G (the tool pose in the
    unit's frame: closing axis its y, the pads' centre its origin) while the upward direction in the unit's frame goes
    from `up_from` (at the rest) to `up_to` (at the place) along the great circle between them; antipodal ends (no
    one circle): the largest moment over every direction"""
    c = np.asarray(G[:3, 1], float)
    r = np.asarray(com, float) - np.asarray(G[:3, 3], float)
    r_perp = r - float(r @ c) * c
    n = np.cross(c, r_perp)                  # the moment's direction: |n . up| x m g
    a, b = np.asarray(up_from, float), np.asarray(up_to, float)
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    w = float(mass_kg) * G_M_S2
    k = int(samples or LIMITS_ALL["turn_samples"])
    cth = max(-1.0, min(1.0, float(a @ b)))
    th = math.acos(cth)
    if math.pi - th < 1e-6:
        return w * float(np.linalg.norm(n))
    if th < 1e-9:
        return w * abs(float(n @ a))
    best = 0.0
    for j in range(k + 1):
        t = th * j / k
        v = (math.sin(th - t) * a + math.sin(t) * b) / math.sin(th)
        best = max(best, abs(float(n @ v)))
    # the largest on the arc: where n's projection on the circle's plane points
    e = b - cth * a
    e /= np.linalg.norm(e)
    phi = math.atan2(float(n @ e), float(n @ a))
    for ph in (phi, phi + math.pi):
        ph = ph % (2 * math.pi)
        if ph <= th:
            best = max(best, abs(float(n @ (math.cos(ph) * a + math.sin(ph) * e))))
    return w * best


def turn_moment(G, mass_kg, com, up_from, up_to, samples=None):
    """(the moment at the rest, the largest moment on the turn, the largest moment the turn brings on), in N m, of the
    unit's weight about the pads' closing line of grasp G while the upward direction in the unit's frame goes from
    `up_from` (at the rest) to `up_to` (at the place) along the great circle between them. The moment the turn brings
    on: the largest growth of the moment beyond its value at the rest in the same sense, or the largest moment of the
    other sense (a moment the pads did not hold from the lift on); a moment that only falls brings none on. Antipodal
    ends (no one circle): over every direction"""
    c = np.asarray(G[:3, 1], float)
    r = np.asarray(com, float) - np.asarray(G[:3, 3], float)
    r_perp = r - float(r @ c) * c
    n = np.cross(c, r_perp)
    a, b = np.asarray(up_from, float), np.asarray(up_to, float)
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    w = float(mass_kg) * G_M_S2
    s0 = float(n @ a)
    m_rest = w * abs(s0)
    m_max = weight_moment(G, mass_kg, com, up_from, up_to, samples=samples)
    sg = 1.0 if s0 >= 0.0 else -1.0
    k = int(samples or LIMITS_ALL["turn_samples"])
    cth = max(-1.0, min(1.0, float(a @ b)))
    th = math.acos(cth)
    if th < 1e-9:
        return m_rest, m_max, 0.0
    if math.pi - th < 1e-6:
        nn = float(np.linalg.norm(n))
        return m_rest, m_max, w * max(0.0, nn - abs(s0), nn)
    e = b - cth * a
    e /= np.linalg.norm(e)
    na, ne = s0, float(n @ e)
    ts = [th * j / k for j in range(k + 1)]
    phi = math.atan2(ne, na)
    for t in (phi, phi + math.pi):
        t = t % (2 * math.pi)
        if t <= th:
            ts.append(t)
    vals = [na * math.cos(t) + ne * math.sin(t) for t in ts]
    grow = max(sg * v for v in vals) - abs(s0)
    other = max(-sg * v for v in vals)
    return m_rest, m_max, w * max(0.0, grow, other)


def finger_force_N(width_m):
    """one finger's force on a part `width_m` wide with the target width 0: the gripper's law (the actuator's gain on
    the half width, half of it per finger), capped at half the actuator's force limit"""
    from .cell import CELL_CONFIG
    gr = CELL_CONFIG["gripper"]
    return min(float(gr["max_force_N"]) / 2.0, float(gr["kp"]) * float(width_m) / 4.0)


def moment_limit(width_m):
    """rule B10 (c): the largest moment (N m) of a unit's weight about the closing line of a grasp `width_m` wide (the
    hold of a unit kept still)"""
    return float(LIMITS_ALL["moment_margin"]) * float(LIMITS_ALL["moment_hold_m"]) * finger_force_N(width_m)


def turn_hold(width_m):
    """the turn hold (N m, reported, never judged): the largest moment a turn may bring on about the closing line of a
    grasp `width_m` wide that the pads were measured to hold"""
    return float(LIMITS_ALL["turn_hold_m"]) * finger_force_N(width_m)


def turn_figures(G, width_m, mass_kg, com, up_from, up_to):
    """the turn report of one grasp: {"moment_rest_Nm", "moment_max_Nm", "turn_moment_Nm", "turn_hold_Nm",
    "above_turn_hold"}"""
    m0, m1, mt = turn_moment(G, mass_kg, com, up_from, up_to)
    th = turn_hold(width_m)
    return {"moment_rest_Nm": round(m0, 4), "moment_max_Nm": round(m1, 4), "turn_moment_Nm": round(mt, 4),
            "turn_hold_Nm": round(th, 4), "above_turn_hold": bool(round(mt, 4) > round(th, 4))}


def firm_hold(width_m):
    """the firm grasp's moment limit (N m): the largest product of a unit's weight and the distance from its centre of
    mass to the pads' closing line of a seat `width_m` wide (`firm_moment_hold_m` x the finger force at that width x
    `firm_margin`)"""
    return float(LIMITS_ALL["firm_margin"]) * float(LIMITS_ALL["firm_moment_hold_m"]) * finger_force_N(width_m)


def firm_weight_limit_N(width_m, along_m=0.0):
    """the firm grasp's weight limit (N): the heaviest unit a seat `width_m` wide carries through the carry by the
    pads' friction when its centre of mass lies `along_m` along the closing line from the middle between the faces
    (the nearer pad carries the larger share, 1/2 + along/width of the weight, with the carry's acceleration on top):
    `firm_pad_mu` x the finger force / ((1 + `firm_carry_accel_m_s2` / g) x (1/2 + along / width)) x `firm_margin`"""
    L = LIMITS_ALL
    share = 0.5 + abs(float(along_m)) / max(1e-9, float(width_m))
    return (float(L["firm_margin"]) * float(L["firm_pad_mu"]) * finger_force_N(width_m)
            / ((1.0 + float(L["firm_carry_accel_m_s2"]) / G_M_S2) * share))


def firm_shares(G, width_m, mass_kg, com, mid_m=0.0):
    """the shares of the firm grasp's limits that a unit uses on grasp G (1.0 = the limit at the margin): {"moment"
    (its weight times the distance of its centre of mass from the closing line, against `firm_hold`), "weight" (its
    weight against `firm_weight_limit_N` at its offset along the line)}, and the distance and the offset along (m);
    `mid_m` = where the middle between the faces lies along the closing axis from G's origin"""
    dist, s = com_line_m(G, com)
    w = float(mass_kg) * G_M_S2
    along = s - float(mid_m or 0.0)
    return ({"moment": w * dist / max(1e-12, firm_hold(width_m)), "weight": w / max(1e-12, firm_weight_limit_N(width_m, along))},
            dist, along)


def com_line_m(G, com):
    """the distance (m) from the centre of mass to the closing line of grasp G (the line through G's origin along its
    y axis, in the unit's frame), and the offset of the centre of mass along that line from the pads' centre"""
    c = np.asarray(G[:3, 1], float)
    r = np.asarray(com, float) - np.asarray(G[:3, 3], float)
    s = float(r @ c)
    return float(np.linalg.norm(r - s * c)), s


def _unit_ray(m, d, ray_groups, unit_geoms, o, v):
    """the first point where the ray from o along v meets one of the unit's geoms (passing through other geoms), or None"""
    import mujoco
    geomid = np.zeros(1, np.int32)
    o = np.asarray(o, float)
    for _ in range(40):
        dist = mujoco.mj_ray(m, d, o, v, ray_groups, 1, -1, geomid)
        if dist < 0:
            return None
        if int(geomid[0]) in unit_geoms:
            return o + v * dist
        o = o + v * (dist + 1e-4)
    return None


def seat_flatness(m, d, ray_groups, unit_geoms, T_unit, G):
    """the cell's flatness test of a grasp's two seats: a 3 x 3 grid of ray pairs over and past the pads' patch,
    `seat_ray_across_m` apart across the closing line (square to the approach) and `seat_ray_along_m` apart along the
    approach, cast along the closing axis of grasp G (tool pose in the unit's frame) on the unit at the world pose
    T_unit. {"pairs" (meeting the unit, of 9), "width_mm" (the middle pair's), "width_spread_mm", "flat_mm" (the larger
    side's largest distance of a hit from its plane), "face_deg" (the larger side's angle of its plane from square to
    the closing axis), "mid_mm" (where the middle between the two faces lies along the closing axis from G's origin),
    "flat" (every pair meets and each figure within its limit)}"""
    L = LIMITS_ALL
    R, t0 = T_unit[:3, :3], T_unit[:3, 3]
    cw, xw, zw = R @ G[:3, 1], R @ G[:3, 0], R @ G[:3, 2]
    gw = R @ G[:3, 3] + t0
    sp, sx = float(L["seat_ray_along_m"]), float(L["seat_ray_across_m"])
    hits, widths, mids = [], [], []
    for ox in (-sx, 0.0, sx):
        for oz in (-sp, 0.0, sp):
            o = gw + xw * ox + zw * oz
            p1 = _unit_ray(m, d, ray_groups, unit_geoms, o - cw * 0.15, cw)
            p2 = _unit_ray(m, d, ray_groups, unit_geoms, o + cw * 0.15, -cw) if p1 is not None else None
            if p1 is not None and p2 is not None:
                hits.append((p1, p2))
                widths.append(float((p2 - p1) @ cw))
                mids.append(float((0.5 * (p1 + p2) - gw) @ cw))
    out = {"pairs": len(hits), "width_mm": None, "width_spread_mm": None, "flat_mm": None, "face_deg": None, "flat": False, "mid_mm": None}
    if len(hits) < 3:
        return out
    out["width_mm"] = round(1e3 * float(np.median(widths)), 2)
    out["mid_mm"] = round(1e3 * float(np.median(mids)), 2)
    out["width_spread_mm"] = round(1e3 * (max(widths) - min(widths)), 3)
    fl, fa = 0.0, 0.0
    for side in (0, 1):
        pts = np.array([h[side] for h in hits])
        c0 = pts.mean(axis=0)
        _u, _s, vt = np.linalg.svd(pts - c0)
        nrm = vt[2]
        fl = max(fl, float(np.max(np.abs((pts - c0) @ nrm))))
        fa = max(fa, math.degrees(math.acos(min(1.0, abs(float(nrm @ cw))))))
    out["flat_mm"] = round(fl * 1e3, 3)
    out["face_deg"] = round(fa, 2)
    out["flat"] = bool(len(hits) == 9 and fl * 1e3 <= L["seat_flat_mm"] and fa <= L["seat_face_deg"]
                       and out["width_spread_mm"] <= L["seat_width_spread_mm"])
    return out


def seat_matches(width_m, seat):
    """the seat test found the grasp's own pair of faces: its middle pair's width within `seat_width_spread_mm` of the
    grasp's width and within the gripper's range (rays from outside that meet other faces of the unit first measure
    another width: that is not this grasp's seat)"""
    from .benchplan import LIMITS
    w = seat.get("width_mm")
    if w is None:
        return False
    return (abs(float(w) - 1e3 * float(width_m)) <= float(LIMITS_ALL["seat_width_spread_mm"])
            and LIMITS["grip_width_min_m"] <= float(w) / 1e3 <= LIMITS["grip_width_max_m"])


def firm_figures(G, width_m, mass_kg, com, seat):
    """the firm grasp's figures of one grasp: {"weight_N", "com_line_mm" (distance of the centre of mass from the
    closing line), "along_mm" (its offset along the line from the middle between the faces), "moment_Nm" (weight x
    the distance: the largest moment of the weight about the closing line in any orientation), "finger_force_N",
    "hold_Nm" (`firm_hold`), "allowed_mm" (the distance the seat's width allows this weight), "weight_limit_N"
    (`firm_weight_limit_N` at that offset), "shares" ({term: share}), "term" (the term with the largest share), "flat"
    (the seat test: a flat pair of faces that covers the pads' patch), "firm" (flat and every share at most 1)}"""
    mid = (seat.get("mid_mm") or 0.0) * 1e-3
    sh, dist, along = firm_shares(G, width_m, mass_kg, com, mid)
    w = float(mass_kg) * G_M_S2
    hold = firm_hold(width_m)
    term = max(sh, key=lambda k: (sh[k], k))
    flat = bool(seat.get("flat")) and (seat.get("width_mm") is None or seat_matches(width_m, seat))
    return {"weight_N": round(w, 3), "com_line_mm": round(dist * 1e3, 2), "along_mm": round(along * 1e3, 2), "moment_Nm": round(w * dist, 4),
            "finger_force_N": round(finger_force_N(width_m), 2), "hold_Nm": round(hold, 4),
            "allowed_mm": round(1e3 * hold / w, 2) if w > 0 else None, "weight_limit_N": round(firm_weight_limit_N(width_m, along), 3),
            "shares": {k: round(v, 4) for k, v in sh.items()}, "term": term, "flat": flat,
            "firm": flat and max(sh.values()) <= 1.0}


def centre_on_seat(G, seat):
    """grasp G with the pads' centre moved along its closing axis to the middle between the two faces its seat test
    met (`seat_flatness` mid_mm); G itself when it is there already or the test met no faces"""
    mid = seat.get("mid_mm")
    if mid is None or abs(float(mid)) < 1e-3:
        return G
    out = np.array(G, float, copy=True)
    out[:3, 3] = out[:3, 3] + out[:3, 1] * float(mid) * 1e-3
    return out


def com_line_grasps(lo, hi, com):
    """grasps whose closing line passes through the centre of mass where the unit's box allows it: per closing axis
    and approach axis of the box (lo, hi in the unit's frame) the pads' centre at the centre of mass's coordinates
    across and along the approach (the depth from the box's face clipped to the listed depths), each with the hand
    turned by a half turn about its approach; widths and seats are judged as for every grasp"""
    L = LIMITS_ALL
    com = np.asarray(com, float)
    dmin, dmax = min(L["depths_m"]), max(L["depths_m"])
    out = []
    for ci in range(3):
        for ai in range(3):
            if ai == ci:
                continue
            bi = 3 - ci - ai
            for sgn in (1.0, -1.0):
                a_loc = np.zeros(3)
                a_loc[ai] = sgn
                face = lo[ai] if sgn > 0 else hi[ai]
                depth = min(dmax, max(dmin, abs(float(com[ai]) - float(face))))
                if depth > (hi[ai] - lo[ai]) - 0.003:
                    continue
                g = 0.5 * (np.asarray(lo, float) + np.asarray(hi, float))
                g[bi] = min(hi[bi], max(lo[bi], float(com[bi])))
                g[ai] = (lo[ai] + depth) if sgn > 0 else (hi[ai] - depth)
                c_loc = np.zeros(3)
                c_loc[ci] = 1.0
                z, y = a_loc, c_loc
                G = np.eye(4)
                G[:3, :3] = np.column_stack([np.cross(y, z), y, z])
                G[:3, 3] = g
                desc = "close %s approach %s%s depth %.0f com-line" % ("xyz"[ci], "+-"[sgn < 0], "xyz"[ai], depth * 1000)
                Gf = G.copy()
                Gf[:3, 0], Gf[:3, 1] = -G[:3, 0], -G[:3, 1]
                out.append({"G": G, "desc": desc})
                out.append({"G": Gf, "desc": desc + " flipped"})
    return out


def _clip(P, n, h):
    """the convex polygon P (k x 2, in order) cut by the half-plane n . x <= h"""
    out = []
    k = len(P)
    for i in range(k):
        a, b = P[i], P[(i + 1) % k]
        fa, fb = float(n @ a) - h, float(n @ b) - h
        if fa <= 0.0:
            out.append(a)
        if (fa < 0.0 < fb) or (fb < 0.0 < fa):
            t = fa / (fa - fb)
            out.append(a + t * (b - a))
    return np.array(out) if out else np.zeros((0, 2))


def _halfplanes(P):
    """the half-planes (n, h) of a convex polygon P (counter-clockwise): n . x <= h inside"""
    out = []
    k = len(P)
    for i in range(k):
        a, b = P[i], P[(i + 1) % k]
        e = b - a
        ne = float(np.linalg.norm(e))
        if ne < 1e-9:
            continue
        n = np.array([e[1], -e[0]]) / ne
        out.append((n, float(n @ a)))
    return out


def _area(P):
    if len(P) < 3:
        return 0.0
    x, y = P[:, 0], P[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def _ccw(P):
    from scipy.spatial import ConvexHull
    try:
        h = ConvexHull(P)
    except Exception:  # noqa: BLE001 - a degenerate face
        return None
    return P[h.vertices]


def unit_faces(pieces):
    """[{"n" (outward normal), "d" (n . x + d = 0 on the face), "o", "e1", "e2" (the plane's frame), "poly" (its convex
    outline in that frame, counter-clockwise), "area"}] of the flat faces of a unit's convex collision pieces (each
    piece's hull facets merged by plane: normals within 1 deg, planes within 0.2 mm)"""
    from scipy.spatial import ConvexHull
    out = []
    for V in pieces:
        V = np.asarray(V, float)
        try:
            h = ConvexHull(V)
        except Exception:  # noqa: BLE001 - a flat piece: no faces of its own
            continue
        groups = []
        eqs = np.asarray(h.equations, float)
        left = np.ones(len(eqs), bool)
        c1 = math.cos(math.radians(1.0))
        for k in range(len(eqs)):
            if not left[k]:
                continue
            n, dd = eqs[k, :3], float(eqs[k, 3])
            same = left & (eqs[:, :3] @ n > c1) & (np.abs(eqs[:, 3] - dd) < 2e-4)
            left &= ~same
            groups.append((n / np.linalg.norm(n), dd))
        for n, dd in groups:
            pts = V[np.abs(V @ n + dd) < 5e-4]
            if len(pts) < 3:
                continue
            e1 = np.cross(n, [1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.cross(n, [0.0, 1.0, 0.0])
            e1 /= np.linalg.norm(e1)
            e2 = np.cross(n, e1)
            o = -dd * n
            P = _ccw(np.column_stack([(pts - o) @ e1, (pts - o) @ e2]))
            if P is None:
                continue
            out.append({"n": n, "d": dd, "o": o, "e1": e1, "e2": e2, "poly": P, "area": _area(P)})
    return out


def face_seat_grasps(pieces, com, lo, hi):
    """grasp candidates at the unit's own seats: every pair of flat faces of its collision pieces facing away from each
    other (within `seat_face_deg` of parallel), `grip_width_min_m` to `grip_width_max_m` apart, whose overlap holds the
    seat test's patch (`seat_patch_across_m` across the closing line, `seat_patch_along_m` along the approach); per pair
    (the largest overlap first, at most `face_pairs_max`) and approach (the unit's box axes in the faces' plane, both
    senses) at most `face_places_per_pair` places of the patch's centre: the nearest to the centre of mass, the nearest
    to the hand's side along the approach, the middle; each also with the hand turned a half turn about the approach.
    [{"G", "width_m", "desc"}]; the same pieces give the same list in any process"""
    from .benchplan import LIMITS
    L = LIMITS_ALL
    com = np.asarray(com, float)
    pa, pz = float(L["seat_patch_across_m"]), float(L["seat_patch_along_m"])
    amin = pa * pz
    faces = [f for f in unit_faces(pieces) if f["area"] >= amin]
    faces.sort(key=lambda f: -round(f["area"], 9))
    faces = faces[:int(L["face_faces_max"])]
    cosf = math.cos(math.radians(float(L["seat_face_deg"])))
    wlo, whi = float(LIMITS["grip_width_min_m"]), float(LIMITS["grip_width_max_m"])
    pairs = []
    if not faces:
        return []
    # the pairs facing away from each other within the width range, found for all faces at once
    N = np.array([f["n"] for f in faces])
    Dd = np.array([f["d"] for f in faces])
    C = np.array([f["o"] + f["poly"].mean(0) @ np.vstack([f["e1"], f["e2"]]) for f in faces])
    Wm = -(C @ N.T + Dd[None, :]).T             # Wm[i, j]: face j's centre behind face i's plane
    Rr = np.array([float(np.max(np.linalg.norm(f["poly"] - f["poly"].mean(0), axis=1))) for f in faces])
    dC = C[None, :, :] - C[:, None, :]
    lat = np.linalg.norm(dC - (dC * N[:, None, :]).sum(-1)[:, :, None] * N[:, None, :], axis=-1)
    # the faces' outlines can overlap only when their centres lie closer across the closing axis than their radii
    ok = (N @ N.T <= -cosf) & (Wm >= wlo) & (Wm <= whi) & (lat <= Rr[:, None] + Rr[None, :])
    ok = np.triu(ok, 1)
    # in the order of the most a pair's overlap can be (the smaller face's area): once that is below the overlap the
    # last kept pair has, no later pair can enter the kept ones (the same pairs as clipping every one)
    A = np.array([f["area"] for f in faces])
    cand = [(-round(float(min(A[i], A[j])), 9), int(i), int(j)) for i, j in zip(*np.nonzero(ok))]
    cand.sort()
    keep = int(L["face_pairs_max"])
    for negmin, i, j in cand:
        if len(pairs) >= keep:
            pairs.sort(key=lambda t: (t[0], t[1], t[2]))
            del pairs[keep:]
            if -negmin < -pairs[-1][0]:
                break
        fi, fj = faces[i], faces[j]
        w = float(Wm[i, j])
        # face j seen along face i's normal, in face i's frame; their overlap
        Pj3 = fj["o"] + fj["poly"] @ np.vstack([fj["e1"], fj["e2"]])
        Pj = np.column_stack([(Pj3 - fi["o"]) @ fi["e1"], (Pj3 - fi["o"]) @ fi["e2"]])
        # the outline of a convex face stays convex seen along another plane's normal; counter-clockwise it is cut
        x, y = Pj[:, 0], Pj[:, 1]
        sa = float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
        if abs(sa) < 1e-12:
            continue
        if sa < 0:
            Pj = Pj[::-1]
        P = fi["poly"]
        for n2, h2 in _halfplanes(Pj):
            P = _clip(P, n2, h2)
            if len(P) < 3:
                break
        if len(P) < 3 or _area(P) < amin:
            continue
        pairs.append((-round(_area(P), 9), i, j, w, P))
    pairs.sort(key=lambda t: (t[0], t[1], t[2]))
    out = []
    axes = np.eye(3)
    for _neg, i, j, w, P in pairs[:int(L["face_pairs_max"])]:
        fi = faces[i]
        E = np.vstack([fi["e1"], fi["e2"]])
        c2 = (com - fi["o"]) @ E.T
        dirs = []
        for ax in axes:
            a2 = E @ ax
            if float(np.linalg.norm(a2)) < 0.3:
                continue
            a2 = a2 / np.linalg.norm(a2)
            for s in (1.0, -1.0):
                if not any(float(a2 * s @ x) > math.cos(math.radians(5.0)) for x in dirs):
                    dirs.append(a2 * s)
        hps = _halfplanes(P)
        for k_a, a2 in enumerate(dirs):
            b2 = np.array([-a2[1], a2[0]])
            S = np.array([[-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], [-1.0, 1.0]]) * 2.0
            S = c2 + S
            for n2, h2 in hps:
                S = _clip(S, n2, h2 - (abs(float(n2 @ b2)) * pa / 2 + abs(float(n2 @ a2)) * pz / 2) - 2e-4)
                if len(S) < 3:
                    break
            if len(S) < 3:
                continue
            places = []
            inside = all(float(n2 @ c2) <= h2 - (abs(float(n2 @ b2)) * pa / 2 + abs(float(n2 @ a2)) * pz / 2) - 2e-4 for n2, h2 in hps)
            if inside:
                places.append(c2.copy())
            else:
                best = None
                for q in range(len(S)):
                    p0, p1 = S[q], S[(q + 1) % len(S)]
                    e = p1 - p0
                    t = 0.0 if float(e @ e) < 1e-18 else max(0.0, min(1.0, float((c2 - p0) @ e) / float(e @ e)))
                    x = p0 + t * e
                    dd = float(np.linalg.norm(x - c2))
                    if best is None or dd < best[0] - 1e-12:
                        best = (dd, x)
                places.append(best[1])
            places.append(S[int(np.argmin(np.round(S @ a2, 9)))])
            places.append(S.mean(0))
            kept = []
            for x in places:
                if all(float(np.linalg.norm(x - y)) > 0.002 for y in kept):
                    kept.append(x)
            for k_p, x in enumerate(kept[:int(L["face_places_per_pair"])]):
                p3 = fi["o"] + x @ E - fi["n"] * (w / 2.0)
                y = fi["n"]
                z = a2 @ E
                z = z - float(z @ y) * y
                z /= np.linalg.norm(z)
                G = np.eye(4)
                G[:3, :3] = np.column_stack([np.cross(y, z), y, z])
                G[:3, 3] = p3
                desc = "faces %d-%d approach %d place %d" % (i, j, k_a, k_p)
                Gf = G.copy()
                Gf[:3, 0], Gf[:3, 1] = -G[:3, 0], -G[:3, 1]
                out.append({"G": G, "width_m": round(float(w), 4), "desc": desc})
                out.append({"G": Gf, "width_m": round(float(w), 4), "desc": desc + " flipped"})
    return out


def search_bound(n_pandas=1):
    """the most kinematics ticks one unit's search can take, by construction: rests x grasps per rest x starts x the
    Pandas that may build it x solves per reached start x ticks per solve"""
    from .benchplan import rests_max
    L = LIMITS_ALL
    return int(rests_max() * int(L["ik_grasps_max"]) * int(L["ik_starts"]) * int(n_pandas) * int(L["ik_solves_per_start"])
               * int(L["ik_ticks"]))


def construct_search_bound(n_pandas=1):
    """the most kinematics ticks one unit's search can take at the construct level, by construction: per rest (at most
    `benchplan.rests_max()`) the place, the hand-over and the stand-off as at the record level, the same three of every
    serving grasp (at most `construct_grasps_max`) at the fixture's four corners, then per placement (at most
    `construct_placements_max`) and per layout tried (`n_layouts`) the pick-up of every serving grasp from every
    start"""
    from .benchplan import LIMITS, rests_max
    L = LIMITS_ALL
    per_rest = int(L["ik_grasps_max"]) * int(L["ik_starts"]) * int(n_pandas) * int(L["ik_solves_per_start"]) * int(L["ik_ticks"])
    draws = n_layouts()
    pick = int(L["construct_placements_max"]) * draws * int(L["construct_grasps_max"]) * int(L["ik_starts"]) * int(L["ik_ticks"])
    play = int(L["construct_grasps_max"]) * len(FIXTURE_CORNERS) * int(L["ik_solves_per_start"]) * int(L["ik_ticks"])
    return int(rests_max() * (per_rest + play + pick))


def n_layouts():
    """the number of layouts the construct level tries per placement of a rest (`jitter_draws`)"""
    L = LIMITS_ALL
    return 3 + 2 * int(L["jitter_corner_dirs"]) + int(L["jitter_keyed_draws"])


# the fixture's play: the corners of the square its place is drawn in (signs of x and y)
FIXTURE_CORNERS = ((1.0, 1.0), (1.0, -1.0), (-1.0, 1.0), (-1.0, -1.0))


def grasps_in_rest(grasps, R, V, riser=False):
    """the unit's grasps the hand can make from above in the rest of rotation R: the approach axis within
    `rest_tilt_max_deg` of straight down, the tool point at least `grip_floor_m` above the bench (on a riser: above
    the riser's foot, the riser being `riser_m` high)"""
    W = np.asarray(V, float) @ R.T
    z0 = -float(W[:, 2].min())
    floor = float(LIMITS_ALL["grip_floor_m"]) - (float(LIMITS_ALL["riser_m"]) if riser else 0.0)
    cmax = math.cos(math.radians(LIMITS_ALL["rest_tilt_max_deg"]))
    out = []
    for g in grasps:
        z = R @ g["G"][:3, 2]
        if -float(z[2]) < cmax:
            continue
        if float((R @ g["G"][:3, 3])[2]) + z0 < floor:
            continue
        out.append(g)
    return out


class RestReach(object):
    """the reach check of one kit: its units' grasps, the places at the nominal fixture, and a cell model of its own
    (the loose units parked off the bench `PARK_SPACING_M` apart, and a free copy of the cell's hand far below the
    bench for check (a)) on which the rays, the clearances and the Pandas' kinematics run"""

    def __init__(self, kit, panda_dir, outlines=None, mass=None, log=None):
        import os
        import warnings
        import mujoco
        from .benchplan import unit_mass_props
        from .cell import CELL_CONFIG, KitCell, design_world
        from .episode import BENCH_XY, PANDAS, PARK_Q
        from .kitdata import CELL_STANDARD, base_unit, mate_order
        from .layout import unit_outlines
        self.mj = mujoco
        self.kit = kit
        self.log = log or (lambda s: None)
        self.outlines = outlines if outlines is not None else unit_outlines(kit)
        self.mass = mass if mass is not None else unit_mass_props(kit)
        fixture = {"xy": [0.0, 0.0], "yaw_deg": float(CELL_STANDARD["fixture"]["yaw_deg"])}
        self.places = design_world(kit, fixture)
        self.far = {u: ([4.0 + PARK_SPACING_M * i, 4.0, 1.0], [1.0, 0.0, 0.0, 0.0]) for i, u in enumerate(kit["loose"])}

        def probe_hand(spec):
            # a copy of the cell's hand on a mocap body, far below the bench: check (a) places it on a parked unit
            hp = mujoco.MjSpec.from_file(os.path.join(panda_dir, "panda.xml"))
            for k in list(hp.keys):
                hp.delete(k)
            mb = spec.worldbody.add_body(name="b10_hand", mocap=True, pos=[0.0, 0.0, -20.0])
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                mb.add_frame().attach_body(hp.body("hand"), "b10/", "")
            # the two blocks a low unit lies on (the cell's riser, `cell.CELL_CONFIG` riser block_m), far below the
            # bench until the pick-up places them; outside the collision pieces' ray group, in no contact
            for k in range(2):
                bb = spec.worldbody.add_body(name="b10_block_%d" % k, mocap=True, pos=[0.0, 0.0, -30.0 - k])
                bb.add_geom(name="b10_block_geom_%d" % k, type=mujoco.mjtGeom.mjGEOM_BOX, size=[x / 2 for x in CELL_CONFIG["riser"]["block_m"]],
                            group=5, contype=0, conaffinity=0)
        cell = KitCell(kit["dir"], panda_dir, {"fixture": fixture, "parts": self.far}, settle_s=0.0,
                       config={"pandas": PANDAS, "bench": {"size_xy": list(BENCH_XY)}, "arena_memory_bytes": ARENA_BYTES},
                       panda_q=PARK_Q, log=lambda s: None, spec_hook=probe_hand)
        self.cell = cell
        m = cell.m
        self.pandas = {p["arm"]: p for p in cell.pandas}
        self.ray_groups = np.zeros(6, np.uint8)
        self.ray_groups[3] = 1                        # the collision pieces' group
        self.base = base_unit(kit)
        self.unit_geoms = {}
        self.all_unit_geoms = {}
        for g in range(m.ngeom):
            if not (m.geom_contype[g] or m.geom_conaffinity[g]):
                continue
            bn = m.body(int(m.geom_bodyid[g])).name
            bb = kit["bodies"].get(bn)
            if bb is None:
                continue
            self.all_unit_geoms.setdefault(bb["unit"], []).append(g)
            if bb["unit"] in kit["loose"]:
                self.unit_geoms.setdefault(bb["unit"], set()).add(g)
        self.bench_geoms = [m.geom("table_top").id]
        pads = set(cell.meta["pad_geoms"])
        self.arm_geoms = {}
        for pc in cell.pandas:
            pre = pc["name"] + "/"
            gs = []
            for g in range(m.ngeom):
                bn = m.body(int(m.geom_bodyid[g])).name
                if bn.startswith(pre) and bn != pre + "link0" and (m.geom_contype[g] or m.geom_conaffinity[g]):
                    gs.append((g, m.geom(g).name in pads))
            self.arm_geoms[pc["name"]] = gs
            self.arm_fingers = getattr(self, "arm_fingers", {})
            self.arm_fingers[pc["name"]] = [m.jnt_qposadr[m.joint(pre + f).id] for f in ("finger_joint1", "finger_joint2")]
        self.block_mocap = [int(m.body_mocapid[m.body("b10_block_%d" % k).id]) for k in range(2)]
        self.block_geoms = [m.geom("b10_block_geom_%d" % k).id for k in range(2)]
        hb = m.body("b10/hand").id
        self.probe_mocap = int(m.body_mocapid[m.body("b10_hand").id])
        self.probe_nonpad = [g for g in range(m.ngeom) if m.body(int(m.geom_bodyid[g])).name.startswith("b10/")
                             and (m.geom_contype[g] or m.geom_conaffinity[g]) and m.geom_type[g] == mujoco.mjtGeom.mjGEOM_MESH]
        self.probe_fingers = [m.jnt_qposadr[m.joint("b10/" + f).id] for f in ("finger_joint1", "finger_joint2")]
        self.probe_body = hb
        T_tcp = np.eye(4)
        T_tcp[2, 3] = float(CELL_CONFIG["tcp_offset_m"])
        # the hand keeps its pose in its parent's frame when attached: the mocap body carries it at that offset
        T_loc = np.eye(4)
        T_loc[:3, :3] = _quat_mat(m.body_quat[hb])
        T_loc[:3, 3] = m.body_pos[hb]
        self.T_tcp_inv = np.linalg.inv(T_tcp) @ np.linalg.inv(T_loc)
        # the build order: the mate that puts each unit on the robot, and the units on the robot before it
        by = {mm["id"]: mm for mm in kit["mates"]}
        # (the other arm's units are left out: their unpowered joints do not hold the design posture while the robot
        # is built, so their design poses do not say where they are)
        from .benchplan import _side_of
        self.mate_of, self.before = {}, {}
        placed = []
        for mid in mate_order(kit):
            u = by[mid]["unit"]
            if u not in self.mate_of:
                self.mate_of[u] = by[mid]
                su = _side_of(kit, u)
                self.before[u] = [v for v in placed if su is None or _side_of(kit, v) in (None, su)]
                placed.append(u)
        # the construct level's robot built so far: the base unit and every unit of both arms whose mate comes earlier
        self.before_all = {}
        seen = []
        for mid in mate_order(kit):
            u = by[mid]["unit"]
            if u not in self.before_all:
                self.before_all[u] = list(seen)
                seen.append(u)
        self.mate_units = list(seen)
        self.qadr = {u: m.jnt_qposadr[m.joint("free_" + u).id] for u in kit["loose"]}
        self.scratch = mujoco.MjData(m)
        # the other cell arm, parked (the construct level's world): every collision piece of each Panda
        self.panda_geoms = {}
        for pc in cell.pandas:
            pre = pc["name"] + "/"
            self.panda_geoms[pc["name"]] = [g for g in range(m.ngeom) if m.body(int(m.geom_bodyid[g])).name.startswith(pre)
                                            and (m.geom_contype[g] or m.geom_conaffinity[g])]
        self.base_body = m.body(kit["units"][self.base].get("root", self.base)).id
        self.base_pos0 = m.body_pos[self.base_body].copy()
        self.probe_all = [g for g in range(m.ngeom) if m.body(int(m.geom_bodyid[g])).name.startswith("b10/")
                          and (m.geom_contype[g] or m.geom_conaffinity[g])]
        self.world = None
        self.wpl = {}
        # the work of the construct level per unit (`begin`): kinematics ticks plus `clearance_work` per clearance
        self.work = {}
        self.check_work = {}
        self.notes_work = {}
        self.exhausted = set()
        self._unit, self._mode = None, None
        self._place = {}
        self.clearances = 0
        self.pairs = 0
        self.face_s = {}
        self._grasps = {}
        self._iks = {}
        self._hand = {}
        self.ik_calls = 0
        self.ik_ticks = 0
        self.rays_s = 0.0
        self.seat_tests = {}
        self._seats = {}
        self._seat_seen = {}
        self.seat_untested = {}
        self.clear_s = 0.0
        if len(IK_STARTS) + len(POSTURE_STARTS) != int(LIMITS_ALL["ik_starts"]):
            raise ValueError("the start postures and LIMITS_ALL['ik_starts'] differ")

    def grasps(self, u):
        if u not in self._grasps:
            import time
            t = time.process_time()
            m, d = self.cell.m, self.cell.d
            b = m.body(u).id
            T = np.eye(4)
            T[:3, :3], T[:3, 3] = d.xmat[b].reshape(3, 3), d.xpos[b]
            V = np.vstack(self.outlines[u])
            self._grasps[u] = unit_grasps(m, d, self.ray_groups, self.unit_geoms.get(u, set()), T, V.min(0), V.max(0), self.mass[u][1])
            self.rays_s += time.process_time() - t
        return self._grasps[u]

    def unit_T(self, u):
        """the world pose of unit u in the check's own model (parked off the bench)"""
        m, d = self.cell.m, self.cell.d
        b = m.body(u).id
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = d.xmat[b].reshape(3, 3), d.xpos[b]
        return T

    def seat(self, u, G, book="search"):
        """`seat_flatness` of grasp G (tool pose in unit u's frame); a grasp and its twin turned a half turn about the
        approach share one test (the same rays). Each book counts the seats it asks for (cached or not): the search at
        most `firm_seats_max` a unit, the refusal's summary at most `firm_summary_seats`; past its cap a seat is "not
        tested" (`untested`), never "not flat", so neither book's answer depends on what the other spent"""
        G = np.asarray(G, float)
        y = G[:3, 1]
        k = int(np.argmax(np.abs(y) > 1e-9))
        sg = 1.0 if y[k] >= 0 else -1.0
        key = (u, tuple(np.round(G[:3, 3] * 1e4).astype(int)), tuple(np.round(G[:3, 2] * 1e4).astype(int)),
               tuple(np.round(sg * y * 1e4).astype(int)))
        seen = self._seat_seen.setdefault((u, book), set())
        if key not in seen:
            cap = int(LIMITS_ALL["firm_summary_seats"] if book == "summary" else LIMITS_ALL["firm_seats_max"])
            if len(seen) >= cap:
                self.seat_untested[(u, book)] = self.seat_untested.get((u, book), 0) + 1
                return {"pairs": 0, "width_mm": None, "width_spread_mm": None, "flat_mm": None, "face_deg": None, "flat": False, "mid_mm": None,
                        "untested": True}
            seen.add(key)
        hit = self._seats.get(key)
        if hit is not None:
            out = dict(hit[0])
            if hit[1] != sg and out.get("mid_mm") is not None:
                out["mid_mm"] = -out["mid_mm"]
            return out
        self.seat_tests[u] = self.seat_tests.get(u, 0) + 1
        out = seat_flatness(self.cell.m, self.cell.d, self.ray_groups, self.unit_geoms.get(u, set()), self.unit_T(u), G)
        self._seats[key] = (dict(out), sg)
        return out

    def _ik(self, pc):
        if pc["name"] not in self._iks:
            from .controller import PandaController
            d = self.mj.MjData(self.cell.m)
            d.qpos[:] = self.cell.d.qpos
            self.mj.mj_kinematics(self.cell.m, d)
            self._iks[pc["name"]] = PandaController(self.cell.m, d, tick_s=self.cell.tick_s, prefix=pc["name"] + "/", tcp_site=pc["tcp"])
        return self._iks[pc["name"]]

    def ik_solve(self, pc, T_goal, starts=IK_STARTS):
        """(mm, deg, q) of the Panda `pc`'s tool point off T_goal after the cell's own inverse kinematics from the
        best of `starts` (tried in turn until one reaches), q its commanded posture there"""
        ct = self._ik(pc)
        best = None
        for q0 in starts:
            if self.out_of_work():
                # the unit's share of the work is spent: nothing more is solved for it
                if best is None:
                    best = (float("inf"), float("inf"), np.asarray(q0, float).copy())
                break
            ct.q_cmd = np.asarray(q0, float).copy()
            ct.q_goal = ct.q_cmd.copy()
            ct.mode = "joint"
            ct.set_mode("cartesian")
            ct.command_cartesian(T_goal[:3, 3], _quat(T_goal[:3, :3]))
            self.ik_calls += 1
            k = 0
            for k in range(int(LIMITS_ALL["ik_ticks"])):
                ct.tick()
                if k % 25 == 24:
                    e = _err(ct.fk_cmd(), T_goal)
                    if e[0] < 0.05 and e[1] < 0.05:
                        break
            self.ik_ticks += k + 1
            self.spend(k + 1)
            e = _err(ct.fk_cmd(), T_goal)
            if best is None or _score(e) < _score(best[:2]):
                best = (e[0], e[1], ct.q_cmd.copy())
            if best[0] <= LIMITS_ALL["tol_pos_mm"] and best[1] <= LIMITS_ALL["tol_ang_deg"]:
                break
        return best

    # ------------------------------------------------------------------ the construct level's work
    def begin(self, u, mode="search"):
        """count the work that follows for unit u (`mode` "search": its share `unit_search_work`; "check": the plan's
        own check, `plan_check_work`; "notes": the unit's assembly notes, `notes_unit_work`); None: count nothing"""
        self._unit, self._mode = u, (mode if u is not None else None)

    _SHARES = {"check": "plan_check_work", "notes": "notes_unit_work"}

    def _book(self, mode):
        return {"check": self.check_work, "notes": self.notes_work}.get(mode, self.work)

    def share(self, mode=None):
        return int(LIMITS_ALL[self._SHARES.get(mode or self._mode, "unit_search_work")])

    def spent(self, u, mode="search"):
        return int(self._book(mode).get(u, 0))

    def spend(self, n):
        if self._unit is None:
            return
        book = self._book(self._mode)
        book[self._unit] = book.get(self._unit, 0) + int(n)

    def out_of_work(self):
        """the counted unit has spent its share (it is marked so)"""
        if self._unit is None:
            return False
        if self.spent(self._unit, self._mode) >= self.share():
            self.exhausted.add((self._unit, self._mode))
            return True
        return False

    # ------------------------------------------------------------------ the robot as the jig left it
    def set_world(self, world):
        """the construct level's world of the place side (`jigcheck.jig_check(..., world=True)`'s "world"): per unit,
        the robot as the jig left it before the unit's mate (the joints of the base unit and of every unit fastened
        before, by name), the mate's target pose of the unit's root and its insertion; None: the design poses"""
        m = self.cell.m
        self.world, self.wpl = world, {}
        self._place = {}
        if not world:
            return
        for u, mm in self.mate_of.items():
            w = (world.get("mates") or {}).get(mm["id"])
            if w is None:
                continue
            qs = []
            for jn, vals in sorted((w.get("qpos") or {}).items()):
                try:
                    j = m.joint(jn).id
                except KeyError:
                    continue
                qs.append((int(m.jnt_qposadr[j]), np.asarray(vals, float)))
            T = np.asarray(w["target"], float)
            dn = np.asarray(w["insertion"], float)
            self.wpl[u] = {"robot": [v for v in w.get("robot") or [] if v in self.qadr], "qpos": qs, "T": T, "dn": dn / np.linalg.norm(dn)}

    def place_T(self, u):
        """the unit's place: the mate's target on the robot as the jig left it (the construct level's world), else its
        design pose with the base unit in the fixture at its nominal place"""
        w = self.wpl.get(u)
        return w["T"].copy() if w is not None else self.places[u].copy()

    def insertion(self, u):
        w = self.wpl.get(u)
        if w is not None:
            return w["dn"]
        mm = self.mate_of.get(u)
        dn = self.places[mm["carrier"]][:3, :3] @ np.asarray(mm.get("insertion_in_carrier") or [0.0, 0.0, -1.0], float)
        return dn / np.linalg.norm(dn)

    def robot_units(self, u):
        """the units of the robot built before unit u (the base unit apart): in the jig's world every unit fastened
        before its mate, of both arms; else the units of its side (or of no side) before it, at their design poses"""
        w = self.wpl.get(u)
        return list(w["robot"]) if w is not None else list(self.before[u])

    def _scene(self, d, u, T_u, shift=None, bench=None):
        """the scratch data `d` set for unit u at T_u: the robot built before it (the jig's joints, or the design poses),
        the fixture moved by `shift` (the base unit and the robot with it), the loose units and blocks of `bench`; returns
        (the geoms of the robot and the bench, the geoms of the other cell arm or [], the geoms of the near units, the
        geoms of the blocks)"""
        m = self.cell.m
        d.qpos[:] = self.cell.d.qpos
        sh = np.zeros(3) if shift is None else np.asarray(shift, float)
        near = dict((bench or {}).get("units") or {})
        w = self.wpl.get(u)
        robot = self.robot_units(u)
        if w is not None:
            for a, vals in w["qpos"]:
                d.qpos[a:a + len(vals)] = vals
            for v in robot:
                a = self.qadr[v]
                d.qpos[a:a + 3] = d.qpos[a:a + 3] + sh
        else:
            for v in robot:
                a = self.qadr[v]
                d.qpos[a:a + 3] = self.places[v][:3, 3] + sh
                d.qpos[a + 3:a + 7] = _quat(self.places[v][:3, :3])
        for v, Tv in list(near.items()) + [(u, T_u)]:
            if v not in self.qadr:
                continue
            a = self.qadr[v]
            d.qpos[a:a + 3] = Tv[:3, 3]
            d.qpos[a + 3:a + 7] = _quat(Tv[:3, :3])
        blocks = list((bench or {}).get("blocks") or [])
        for k, mb in enumerate(self.block_mocap):
            Tb = blocks[k] if k < len(blocks) else None
            d.mocap_pos[mb] = Tb[:3, 3] if Tb is not None else [0.0, 0.0, -30.0 - k]
            d.mocap_quat[mb] = _quat(Tb[:3, :3]) if Tb is not None else [1.0, 0.0, 0.0, 0.0]
        m.body_pos[self.base_body] = self.base_pos0 + sh
        geoms = list(self.all_unit_geoms.get(self.base, []))
        for v in robot:
            geoms += list(self.all_unit_geoms.get(v, []))
        geoms += self.bench_geoms
        other = []
        if w is not None:
            other = [g for name, gs in sorted(self.panda_geoms.items()) for g in gs]
        ng = [g for v in sorted(near) for g in self.all_unit_geoms.get(v, [])]
        return geoms, other, ng, list(self.block_geoms[:len(blocks)])

    def _unscene(self):
        self.cell.m.body_pos[self.base_body] = self.base_pos0

    def _kind(self, g, near_geoms, block_geoms):
        """what a geom is, by kind: the bench, what the unit lies on, another unit on the bench, the other cell
        arm, or the unit of the robot by its name"""
        m = self.cell.m
        if g in self.bench_geoms:
            return "the bench"
        if g in block_geoms:
            return "what the unit lies on"
        if g in near_geoms:
            return "another unit on the bench"
        bn = m.body(int(m.geom_bodyid[g])).name
        for name, gs in self.panda_geoms.items():
            if g in gs:
                return "the other cell arm"
        return (self.kit["bodies"].get(bn) or {}).get("unit", bn)

    def open_width(self, width_m):
        """the hand's opening to arrive and leave: the seat's width plus `hand_open_side_m` a side, at most the opening"""
        from .benchplan import LIMITS
        return min(float(LIMITS["grip_open_m"]), float(width_m) + 2.0 * float(LIMITS_ALL["hand_open_side_m"]))

    def probe_clearance(self, d, T_tool, width_m, against):
        """the cell's hand alone (the probe copy) at the tool pose T_tool with its fingers `width_m` apart, on the data `d`
        as it is set: per group of `against` ({name: (geoms, limit mm)}) the smallest distance (mm) of any part of the hand
        (pads included) and the part; {name: (mm, part, geom met)}"""
        m = self.cell.m
        T_h = T_tool @ self.T_tcp_inv
        d.mocap_pos[self.probe_mocap] = T_h[:3, 3]
        d.mocap_quat[self.probe_mocap] = _quat(T_h[:3, :3])
        for a in self.probe_fingers:
            d.qpos[a] = min(0.04, float(width_m) / 2.0)
        self.mj.mj_kinematics(m, d)
        out = {}
        self.clearances += 1
        self.spend(LIMITS_ALL["clearance_work"])
        for name, (gs, lim) in against.items():
            cap = float(lim) * 1e-3 + 0.02
            best, part, who = cap, None, None
            for ga in self.probe_all:
                dist, wg = self._dist(d, ga, sorted(gs), cap)
                if dist < best:
                    best, part, who = dist, m.body(int(m.geom_bodyid[ga])).name.split("/", 1)[1], wg
            out[name] = (round(best * 1e3, 2), part, who)
        d.mocap_pos[self.probe_mocap] = [0.0, 0.0, -20.0]
        return out

    def hand_open_unit(self, u, g):
        """the hand arriving at grasp g of unit u: open (`open_width`) at the grasp and `hand_back_m` back along its
        approach, against the unit (parts but none of the hand deeper than `hand_clear_mm`); None when it passes, else
        {"clear_mm", "part", "at"} where it came deepest"""
        key = ("open", u, g["i"])
        if key in self._hand:
            return self._hand[key]
        m, d = self.cell.m, self.scratch
        d.qpos[:] = self.cell.d.qpos
        T_u = np.eye(4)
        T_u[:3, :3] = _quat_mat(self.far[u][1])
        T_u[:3, 3] = self.far[u][0]
        Tt = T_u @ g["G"]
        wo = self.open_width(g["width_m"])
        lim = LIMITS_ALL["hand_clear_mm"]
        worst = None
        for back in [0.0] + list(LIMITS_ALL["hand_back_m"]):
            T = Tt.copy()
            T[:3, 3] = Tt[:3, 3] - Tt[:3, 2] * back
            r = self.probe_clearance(d, T, wo, {"unit": (self.unit_geoms.get(u, ()), lim)})["unit"]
            if r[0] < lim and (worst is None or r[0] < worst["clear_mm"]):
                worst = {"clear_mm": r[0], "part": r[1], "at": "the grasp, open" if back == 0 else "%g mm back from the grasp, open" % (back * 1e3)}
        self._hand[key] = worst
        return worst

    def ik_miss(self, pc, T_goal):
        """(mm, deg) by which the Panda `pc`'s tool point stays off T_goal after the cell's own inverse kinematics (the
        best start; the starts are tried in turn until one reaches)"""
        mm, dd, _q = self.ik_solve(pc, T_goal)
        return mm, dd

    def side_pandas(self, u):
        from .benchplan import _side_of
        s = _side_of(self.kit, u)
        return [self.pandas[s]] if s in self.pandas else list(self.pandas.values())

    def approach_deg(self, pc, T_place):
        """the angle between the hand's approach axis (its horizontal part) and the direction from the Panda's base axis
        to the place; None when the axis is within `approach_vertical_deg` of the vertical"""
        z = T_place[:3, 2]
        zh = np.array([z[0], z[1]])
        if float(np.linalg.norm(zh)) <= math.sin(math.radians(LIMITS_ALL["approach_vertical_deg"])):
            return None
        u = T_place[:2, 3] - np.asarray(pc["pos"][:2], float)
        nu = float(np.linalg.norm(u))
        if not nu > 1e-9:
            return None
        c = float(zh @ u) / (float(np.linalg.norm(zh)) * nu)
        return math.degrees(math.acos(max(-1.0, min(1.0, c))))

    # ------------------------------------------------------------------ the clearances
    def _dist(self, d, ga, others, cap):
        """(the smallest signed distance (m) of geom ga to the geoms `others`, capped at `cap`, the geom it is to)"""
        m = self.cell.m
        pa, ra = d.geom_xpos[ga], float(m.geom_rbound[ga])
        best, who = cap, None
        if not others:
            return best, who
        oth = np.asarray(others, int)
        near = np.linalg.norm(d.geom_xpos[oth] - pa, axis=1) - m.geom_rbound[oth] - ra < cap
        k = int(np.count_nonzero(near))
        self.pairs += k
        self.spend(k * int(LIMITS_ALL["pair_work"]))
        for gb in oth[near]:
            dist = self.mj.mj_geomDistance(m, d, int(ga), int(gb), cap, None)
            if dist < best:
                best, who = float(dist), int(gb)
        return best, who

    def hand_clearance(self, u, g):
        """check (a): the smallest distance (mm) of the hand's parts other than the pads to unit u, the hand at grasp g
        with its fingers at the grasp's width, and the part that comes closest"""
        key = (u, g["i"])
        if key in self._hand:
            return self._hand[key]
        import time
        t = time.process_time()
        m, d = self.cell.m, self.scratch
        d.qpos[:] = self.cell.d.qpos
        T_u = np.eye(4)
        T_u[:3, :3] = _quat_mat(self.far[u][1])
        T_u[:3, 3] = self.far[u][0]
        T_h = T_u @ g["G"] @ self.T_tcp_inv
        d.mocap_pos[self.probe_mocap] = T_h[:3, 3]
        d.mocap_quat[self.probe_mocap] = _quat(T_h[:3, :3])
        for a in self.probe_fingers:
            d.qpos[a] = min(0.04, float(g["width_m"]) / 2.0)
        self.mj.mj_kinematics(m, d)
        cap = LIMITS_ALL["hand_clear_mm"] * 1e-3 + 0.02
        best, part = cap, None
        for ga in self.probe_nonpad:
            dist, who = self._dist(d, ga, sorted(self.unit_geoms.get(u, ())), cap)
            if dist < best:
                best, part = dist, m.body(int(m.geom_bodyid[ga])).name.split("/", 1)[1]
        self.clear_s += time.process_time() - t
        self._hand[key] = (round(best * 1e3, 2), part)
        return self._hand[key]

    def posture_clearance(self, pc, q, width_m, u, T_u, shift=None, bench=None):
        """check (b): (the distance (mm) to the robot built before unit u or the bench of the Panda pc's link that comes
        closest relative to its margin (`arm_margin`), at posture q with the fingers at width_m, that link, what it
        meets; the smallest distance (mm) of its links other than the pads to unit u at the world pose T_u, the link).
        `shift`: the fixture moved by that world vector (the robot built so far with it); `bench`: {"units": {unit:
        world pose} of the loose units lying beside it, "blocks": [world pose of each block under it]} (the pick-up)"""
        import time
        t = time.process_time()
        m, d = self.cell.m, self.scratch
        geoms, other, near_g, block_g = self._scene(d, u, T_u, shift=shift, bench=bench)
        ct = self._ik(pc)
        d.qpos[ct.qadr] = q
        for a in self.arm_fingers[pc["name"]]:
            d.qpos[a] = min(0.04, float(width_m) / 2.0)
        self.mj.mj_kinematics(m, d)
        self._unscene()
        self.clearances += 1
        self.spend(LIMITS_ALL["clearance_work"])
        robot = geoms + [g for g in other if g not in set(self.panda_geoms.get(pc["name"], ()))] + near_g + block_g
        held = sorted(self.unit_geoms.get(u, ()))
        L = LIMITS_ALL
        cap = max(L["arm_clear_mm"], L["hand_robot_clear_mm"]) * 1e-3 + 0.02
        cap_h = max(L["hand_clear_mm"] * 1e-3, 0.0) + 0.02
        best, link, what, slack = cap, None, None, float("inf")
        best_h, link_h = cap_h, None
        for ga, is_pad in self.arm_geoms[pc["name"]]:
            bn = m.body(int(m.geom_bodyid[ga])).name.split("/", 1)[1]
            dist, who = self._dist(d, ga, robot, cap)
            sl = dist - self.arm_margin(bn) * 1e-3
            if who is not None and sl < slack:
                best, link, what, slack = dist, bn, who, sl
            if not is_pad:
                dh, _w = self._dist(d, ga, held, cap_h)
                if dh < best_h:
                    best_h, link_h = dh, bn
        self.clear_s += time.process_time() - t
        if what is not None:
            what = self._kind(what, set(near_g), set(block_g))
        return round(best * 1e3, 2), link, what, round(best_h * 1e3, 2), link_h

    @staticmethod
    def arm_margin(link):
        """the clearance (mm) check (b) asks of a link of the cell arm: the hand and its fingers `hand_robot_clear_mm`,
        the other links `arm_clear_mm`"""
        return LIMITS_ALL["hand_robot_clear_mm"] if link in HAND_BODIES else LIMITS_ALL["arm_clear_mm"]

    def standoff_pose(self, u, back_m=None):
        """the unit's world pose `back_m` (default `standoff_m`) back along the insertion of its mate from its design
        pose"""
        mm = self.mate_of.get(u)
        T = self.place_T(u)
        if mm is None:
            return T
        dn = self.insertion(u)
        T[:3, 3] = T[:3, 3] - dn * float(LIMITS_ALL["standoff_m"] if back_m is None else back_m)
        return T

    def handover_m(self, u):
        """how far short of home along its insertion the hand hands the unit over to the cell's capture: the capture's
        reach (a flange's axial reach, a seat's depth) less `handover_margin_m`"""
        from .kitdata import CELL_STANDARD
        cp = CELL_STANDARD["coupling"]
        mm = self.mate_of.get(u) or {}
        reach_m = cp["capture_seat_depth_m"] if mm.get("kind") == "seat" else cp["capture_axial_m"]
        return max(0.0, float(reach_m) - float(LIMITS_ALL["handover_margin_m"]))

    def turn_best(self, u, gs, mk, com, up_rest, up_place, chosen):
        """the turn report of the best grasp of a rest (reported, never judged): of the grasps `gs` that pass (c) and
        (a), the one whose turn brings on the smallest moment; the grasps that pass (c) are taken by that figure and
        checked by (a) in turn, at most `turn_best_hand_checks` of them, and none past the chosen grasp's figure (then
        the chosen grasp is the best). Its kinematics are not judged here."""
        L = LIMITS_ALL
        fig_c = turn_moment(chosen["G"], mk, com, up_rest, up_place)[2]
        cands = []
        for g in gs:
            if weight_moment(g["G"], mk, com, up_rest, up_place) > moment_limit(g["width_m"]):
                continue
            cands.append((turn_moment(g["G"], mk, com, up_rest, up_place)[2], g["i"], g))
        cands.sort(key=lambda t: (t[0], t[1]))
        checks = 0
        for fig, _i, g in cands:
            if g["i"] == chosen["i"] or fig >= fig_c:
                g = chosen
                break
            if checks >= int(L["turn_best_hand_checks"]):
                return None
            checks += 1
            if self.hand_clearance(u, g)[0] >= L["hand_clear_mm"]:
                break
        else:
            g = chosen
        out = dict(turn_figures(g["G"], g["width_m"], mk, com, up_rest, up_place), grasp=g["desc"], is_chosen=g is chosen,
                   hand_checks=checks)
        return out

    def check_rest(self, u, R, riser=False):
        """{"ok", "best": {...} | None, "grasps": n (the unit's grasps from above in this rest), "tried" (calls of the
        kinematics), "stage" (the check that stopped the candidates that came furthest), "closest" {stage: numbers},
        "counts" {stage: candidates that passed it}, "rank"} for unit u in the rest of rotation R"""
        L = LIMITS_ALL
        V = np.vstack(self.outlines[u])
        gs = grasps_in_rest(self.grasps(u), R, V, riser=riser)
        T_place_u = self.places[u]
        T_std_u = self.standoff_pose(u)
        mk, com = self.mass[u]
        up_rest = R.T @ np.array([0.0, 0.0, 1.0])
        up_place = T_place_u[:3, :3].T @ np.array([0.0, 0.0, 1.0])
        counts = dict((k, 0) for k in STAGES)
        closest = {}
        best, tried, ik_grasps, deepest = None, 0, 0, -1

        def note(stage, cand, key, better):
            nonlocal deepest
            k = STAGES.index(stage)
            if k > deepest:
                deepest = k
            old = closest.get(stage)
            if old is None or better(cand[key], old[key]):
                closest[stage] = cand
        for g in gs:
            if ik_grasps >= int(L["ik_grasps_max"]):
                # the rest's grasps for the kinematics are used up: the grasps after them are not candidates
                break
            mom = weight_moment(g["G"], mk, com, up_rest, up_place)
            lim = moment_limit(g["width_m"])
            tf = turn_figures(g["G"], g["width_m"], mk, com, up_rest, up_place)
            base = {"grasp": g["desc"], "width_m": g["width_m"], "moment_Nm": round(mom, 3), "moment_limit_Nm": round(lim, 3),
                    "turn_moment_Nm": tf["turn_moment_Nm"], "turn_hold_Nm": tf["turn_hold_Nm"]}
            if mom > lim:
                base["moment_over_Nm"] = round(mom - lim, 3)
                note("c", base, "moment_over_Nm", lambda a, b: a < b)
                continue
            counts["c"] += 1
            hc, part = self.hand_clearance(u, g)
            base["hand_clear_mm"] = hc
            if hc < L["hand_clear_mm"]:
                note("a", dict(base, part=part), "hand_clear_mm", lambda a, b: a > b)
                continue
            counts["a"] += 1
            ik_grasps += 1
            T_place = T_place_u @ g["G"]
            for pc in self.side_pandas(u):
                ap = self.approach_deg(pc, T_place)
                for q0 in IK_STARTS + POSTURE_STARTS:
                    tried += 1
                    mm, dd, q = self.ik_solve(pc, T_place, starts=(q0,))
                    ok = mm <= L["tol_pos_mm"] and dd <= L["tol_ang_deg"]
                    cand = dict(base, ok=False, panda=pc["arm"], miss_mm=round(mm, 2), miss_deg=round(dd, 2),
                                approach_deg=None if ap is None else round(ap, 1))
                    if not ok:
                        cand["score"] = round(_score((mm, dd)), 3)
                        note("reach", cand, "score", lambda a, b: a < b)
                        if best is None or _rank(cand) < _rank(best):
                            best = cand
                        continue
                    counts["reach"] += 1
                    # the posture at the place: the unit where the hand hands it over to the capture (short of home)
                    hm = self.handover_m(u)
                    T_hand_u = self.standoff_pose(u, back_m=hm)
                    mh, dh, qh = self.ik_solve(pc, T_hand_u @ g["G"], starts=(q,))
                    if mh <= L["tol_pos_mm"] and dh <= L["tol_ang_deg"]:
                        q = qh
                    else:
                        T_hand_u = T_place_u
                    cl, link, what, clh, linkh = self.posture_clearance(pc, q, g["width_m"], u, T_hand_u)
                    cand["handover_mm"] = round(hm * 1e3, 2) if T_hand_u is not T_place_u else 0.0
                    cand.update(place_clear_mm=cl, place_link=link, place_meets=what, place_held_clear_mm=clh,
                                place_margin_mm=None if link is None else self.arm_margin(link), q_place=[round(float(v), 6) for v in q])
                    worst = min(cl - (self.arm_margin(link) if link else 0.0), clh - L["hand_clear_mm"])
                    if worst < 0:
                        cand["margin_mm"] = round(worst, 2)
                        note("b_place", cand, "margin_mm", lambda a, b: a > b)
                        continue
                    counts["b_place"] += 1
                    mm2, dd2, q2 = self.ik_solve(pc, T_std_u @ g["G"], starts=(q,))
                    cand.update(standoff_m=L["standoff_m"], standoff_miss_mm=round(mm2, 2), standoff_miss_deg=round(dd2, 2))
                    if not (mm2 <= L["tol_pos_mm"] and dd2 <= L["tol_ang_deg"]):
                        cand["score"] = round(_score((mm2, dd2)), 3)
                        note("reach_standoff", cand, "score", lambda a, b: a < b)
                        continue
                    counts["reach_standoff"] += 1
                    cl2, link2, what2, clh2, _l2 = self.posture_clearance(pc, q2, g["width_m"], u, T_std_u)
                    cand.update(standoff_clear_mm=cl2, standoff_link=link2, standoff_meets=what2, standoff_held_clear_mm=clh2,
                                standoff_margin_mm=None if link2 is None else self.arm_margin(link2),
                                q_standoff=[round(float(v), 6) for v in q2])
                    worst2 = min(cl2 - (self.arm_margin(link2) if link2 else 0.0), clh2 - L["hand_clear_mm"])
                    if worst2 < 0:
                        cand["margin_mm"] = round(worst2, 2)
                        note("b_standoff", cand, "margin_mm", lambda a, b: a > b)
                        continue
                    counts["b_standoff"] += 1
                    cand["ok"] = True
                    cand["grasp_T"] = [[float(x) for x in row] for row in g["G"]]
                    turn = {"chosen": dict(turn_figures(g["G"], g["width_m"], mk, com, up_rest, up_place), grasp=g["desc"]),
                            "best": self.turn_best(u, gs, mk, com, up_rest, up_place, g)}
                    return {"ok": True, "best": cand, "grasps": len(gs), "tried": tried, "stage": None, "closest": closest, "counts": counts,
                            "rank": (0, 0.0), "turn": turn}
        stage = STAGES[deepest] if deepest >= 0 else None
        top = closest.get(stage) if stage else None
        if top is not None:
            best = top
        rank = (1, len(STAGES) - deepest, _stage_value(stage, top))
        return {"ok": False, "best": best, "grasps": len(gs), "tried": tried, "stage": stage, "closest": closest, "counts": counts,
                "rank": rank}


    # ------------------------------------------------------------------ the construct level
    def construct_grasps(self, u):
        """the unit's grasps for the construct level, from three sources: its own seats (`face_seat_grasps`: pairs of
        flat faces of its collision pieces whose overlap holds the seat test's patch), the grid of `unit_grasps` over its
        box, and the closing lines of the box's axes through the centre of mass (`com_line_grasps`, their width the seat
        test's); ordered by the share of the firm hold they would use, then as found. Computed once per unit; the seat
        test (the judge) only for grasps whose shares are within the limits."""
        if ("construct", u) in self._grasps:
            return self._grasps[("construct", u)]
        import time
        from .benchplan import LIMITS
        t = time.process_time()
        mk, com = self.mass[u]
        V = np.vstack(self.outlines[u])
        out = []
        tf = time.process_time()
        for k, g in enumerate(face_seat_grasps(self.outlines[u], com, V.min(0), V.max(0))):
            out.append(dict(g, i=2000000 + k, source="seat"))
        self.face_s[u] = round(time.process_time() - tf, 3)
        for g in self.grasps(u):
            out.append(dict(g, source="grid"))
        n0 = 1000000
        for k, g in enumerate(com_line_grasps(V.min(0), V.max(0), com)):
            seat = self.seat(u, g["G"])
            if seat["width_mm"] is None:
                continue
            # the pads centred on the seat's middle along the closing axis (not on the unit's box), the seat tested there
            G = centre_on_seat(g["G"], seat)
            if G is not g["G"]:
                seat = self.seat(u, G)
                if seat["width_mm"] is None:
                    continue
            w = seat["width_mm"] / 1000.0
            if not (LIMITS["grip_width_min_m"] <= w <= LIMITS["grip_width_max_m"]):
                continue
            out.append({"G": G, "width_m": round(w, 4), "desc": g["desc"], "i": n0 + k, "_seat": seat, "source": "com-line"})
        for g in out:
            mid = ((g.get("_seat") or {}).get("mid_mm") or 0.0) * 1e-3
            g["_share"] = max(firm_shares(g["G"], g["width_m"], mk, com, mid)[0].values())
        out.sort(key=lambda g: (round(g["_share"], 3), g["i"]))
        self._grasps[("construct", u)] = out
        self.rays_s += time.process_time() - t
        return out

    def firm(self, u, g):
        """the firm figures of grasp g of unit u (`firm_figures`, the seat tested once); a seat past the search's cap
        of seat tests is not tested (`untested`: not a candidate, never "not flat")"""
        if "_firm" not in g:
            mk, com = self.mass[u]
            if g["_share"] > 1.0:
                g["_firm"] = dict(firm_figures(g["G"], g["width_m"], mk, com, {"flat": False}), flat=None)
            else:
                if "_seat" not in g:
                    import time
                    t = time.process_time()
                    g["_seat"] = self.seat(u, g["G"])
                    self.rays_s += time.process_time() - t
                if g["_seat"].get("untested"):
                    # not kept on the grasp: a later book may still test it
                    s = g.pop("_seat")
                    return dict(firm_figures(g["G"], g["width_m"], mk, com, s), flat=None, untested=True, firm=False)
                g["_firm"] = firm_figures(g["G"], g["width_m"], mk, com, g["_seat"])
        return g["_firm"]

    def hold_way(self, u, g, R_rest=None):
        """the way grasp g holds unit u: "firm" (`firm`) or None"""
        if self.firm(u, g).get("firm"):
            return "firm"
        return None

    def unit_seats(self, u):
        """the construct level's first step for unit u (its seats and the hand, before any rest or layout): {"firm"
        (firm grasps found), "hand_clear" (firm grasps the hand makes: closed on the seat and open at the grasp and
        `hand_back_m` back, its parts but the pads within `hand_clear_mm` of the unit), "stage" ("firm" or "a" when none
        passes), "closest" ({stage: numbers}), "best" (the hand-clear firm grasp of the smallest share)}; the grasps are
        taken in share order until the first passes both"""
        key = ("seats", u)
        if key in self._grasps:
            return self._grasps[key]
        L = LIMITS_ALL
        out = {"firm": 0, "hand_clear": 0, "stage": None, "closest": {}, "best": None}
        for g in self.construct_grasps(u):
            ff = self.firm(u, g)
            if not ff.get("firm"):
                continue
            out["firm"] += 1
            hc, part = self.hand_clearance(u, g)
            if hc < L["hand_clear_mm"]:
                c = out["closest"].get("a")
                if c is None or hc > c["hand_clear_mm"]:
                    out["closest"]["a"] = {"hand_clear_mm": hc, "part": part, "at": "the grasp, closed"}
                continue
            ho = self.hand_open_unit(u, g)
            if ho is not None:
                c = out["closest"].get("a")
                if c is None or ho["clear_mm"] > c["hand_clear_mm"]:
                    out["closest"]["a"] = {"hand_clear_mm": ho["clear_mm"], "part": ho["part"], "at": ho["at"]}
                continue
            out["hand_clear"] += 1
            out["best"] = {"share": round(g["_share"], 4), "firm": ff, "width_m": g["width_m"]}
            break
        if out["hand_clear"] == 0:
            out["stage"] = "a" if out["firm"] else "firm"
        self._grasps[key] = out
        return out

    def retreat(self, u, g, T_hand_u, shift=None):
        """the hand leaving at the hand-over: open (`open_width`) at the hand-over and `retreat_back_m` back along its
        approach, against the unit just placed (`hand_clear_mm`) and the robot built so far, the bench and the other cell
        arm (`hand_robot_clear_mm`); None when it passes, else the numbers where it came deepest"""
        L = LIMITS_ALL
        m, d = self.cell.m, self.scratch
        geoms, other, _ng, _bg = self._scene(d, u, T_hand_u, shift=shift)
        try:
            Tt = T_hand_u @ g["G"]
            wo = self.open_width(g["width_m"])
            worst = None
            for back in (0.0, float(L["retreat_back_m"])):
                T = Tt.copy()
                T[:3, 3] = Tt[:3, 3] - Tt[:3, 2] * back
                r = self.probe_clearance(d, T, wo, {"unit": (self.unit_geoms.get(u, ()), L["hand_clear_mm"]),
                                                     "robot": (geoms + other, L["hand_robot_clear_mm"])})
                for name, lim in (("unit", L["hand_clear_mm"]), ("robot", L["hand_robot_clear_mm"])):
                    mm, part, who = r[name]
                    if mm < lim and (worst is None or mm - lim < worst[0]):
                        meets = "the unit it placed" if name == "unit" else self._kind(who, set(), set())
                        worst = (mm - lim, {"clear_mm": mm, "part": part, "meets": meets, "margin_mm": lim,
                                            "at": "hand-over, open" if back == 0 else "%g mm back from the hand-over, open" % (back * 1e3)})
        finally:
            self._unscene()
        return None if worst is None else worst[1]

    def pickup_hand(self, u, g, T_rest, blocks):
        """the hand arriving at the pick-up: open at the grasp and `hand_back_m` back along its approach, against what
        the unit lies on and the bench (`hand_robot_clear_mm`); None when it passes, else the numbers where it came
        deepest (the same at every drawn layout: a layout turns and moves the unit with what it lies on)"""
        L = LIMITS_ALL
        m, d = self.cell.m, self.scratch
        _geoms, _other, _ng, bg = self._scene(d, u, T_rest, bench={"blocks": blocks})
        try:
            Tt = T_rest @ g["G"]
            wo = self.open_width(g["width_m"])
            worst = None
            for back in [0.0] + list(L["hand_back_m"]):
                T = Tt.copy()
                T[:3, 3] = Tt[:3, 3] - Tt[:3, 2] * back
                mm, part, who = self.probe_clearance(d, T, wo, {"bench": (self.bench_geoms + bg, L["hand_robot_clear_mm"])})["bench"]
                if mm < L["hand_robot_clear_mm"] and (worst is None or mm < worst["clear_mm"]):
                    worst = {"clear_mm": mm, "part": part, "meets": self._kind(who, set(), set(bg)), "margin_mm": L["hand_robot_clear_mm"],
                             "at": "pick-up, open" if back == 0 else "%g mm back from the pick-up, open" % (back * 1e3)}
        finally:
            self._unscene()
        return worst

    def place_side(self, u, g):
        """the place side of grasp g of unit u (computed once per grasp, whatever the rest): per Panda that may build
        it and per start, the reach at the place, (b) at the hand-over, the reach at the stand-off, (b) there, the retreat
        and the fixture's play; {"ok", "pc", "q_place", "q_standoff", "notes": [(stage, numbers, figure)], "counts"}"""
        key = (u, g["i"])
        if key in self._place:
            return self._place[key]
        L = LIMITS_ALL
        T_place_u = self.place_T(u)
        T_std_u = self.standoff_pose(u)
        T_place = T_place_u @ g["G"]
        res = {"ok": False, "pc": None, "q_place": None, "q_standoff": None, "notes": [], "counts": {}}
        notes, counts = res["notes"], res["counts"]

        def cnt(k):
            counts[k] = counts.get(k, 0) + 1
        for pc in self.side_pandas(u):
            for q0 in IK_STARTS + POSTURE_STARTS:
                if self.out_of_work():
                    break
                mm, dd, q = self.ik_solve(pc, T_place, starts=(q0,))
                if not (mm <= L["tol_pos_mm"] and dd <= L["tol_ang_deg"]):
                    notes.append(("reach", {"miss_mm": round(mm, 2), "miss_deg": round(dd, 2), "at": "place"}, _score((mm, dd))))
                    continue
                cnt("reach")
                hm = self.handover_m(u)
                T_hand_u = self.standoff_pose(u, back_m=hm)
                mh, dh, qh = self.ik_solve(pc, T_hand_u @ g["G"], starts=(q,))
                if mh <= L["tol_pos_mm"] and dh <= L["tol_ang_deg"]:
                    q = qh
                else:
                    T_hand_u = T_place_u
                cl, link, what, clh, linkh = self.posture_clearance(pc, q, g["width_m"], u, T_hand_u)
                worst = min(cl - (self.arm_margin(link) if link else 0.0), clh - L["hand_clear_mm"])
                if worst < 0:
                    held = clh - L["hand_clear_mm"] < cl - (self.arm_margin(link) if link else 0.0)
                    notes.append(("b_place", {"clear_mm": clh if held else cl, "link": linkh if held else link, "meets": "the unit it holds" if held else what,
                                              "margin_mm": L["hand_clear_mm"] if held else (self.arm_margin(link) if link else None),
                                              "at": "place" if T_hand_u is T_place_u else "hand-over"}, -worst))
                    continue
                cnt("b_place")
                mm2, dd2, q2 = self.ik_solve(pc, T_std_u @ g["G"], starts=(q,))
                if not (mm2 <= L["tol_pos_mm"] and dd2 <= L["tol_ang_deg"]):
                    notes.append(("reach_standoff", {"miss_mm": round(mm2, 2), "miss_deg": round(dd2, 2), "at": "stand-off"}, _score((mm2, dd2))))
                    continue
                cnt("reach_standoff")
                cl2, link2, what2, clh2, linkh2 = self.posture_clearance(pc, q2, g["width_m"], u, T_std_u)
                worst2 = min(cl2 - (self.arm_margin(link2) if link2 else 0.0), clh2 - L["hand_clear_mm"])
                if worst2 < 0:
                    held = clh2 - L["hand_clear_mm"] < cl2 - (self.arm_margin(link2) if link2 else 0.0)
                    notes.append(("b_standoff", {"clear_mm": clh2 if held else cl2, "link": linkh2 if held else link2,
                                                 "meets": "the unit it holds" if held else what2,
                                                 "margin_mm": L["hand_clear_mm"] if held else (self.arm_margin(link2) if link2 else None),
                                                 "at": "stand-off"}, -worst2))
                    continue
                cnt("b_standoff")
                rt = self.retreat(u, g, T_hand_u)
                if rt is not None:
                    notes.append(("retreat", rt, -(rt["clear_mm"] - rt["margin_mm"])))
                    continue
                cnt("retreat")
                play = self.fixture_play(u, pc, g, q, q2)
                if play is not None:
                    notes.append(("fixture_play", dict(play[1], kind=play[0]), play[2]))
                    continue
                cnt("fixture_play")
                res.update(ok=True, pc=pc, q_place=q, q_standoff=q2)
                break
            if res["ok"]:
                break
        self._place[key] = res
        return res

    def forget_place(self):
        """forget the place sides judged so far (they are kept per grasp for the rests that follow)"""
        self._place = {}

    def construct_rest(self, u, R, riser=False):
        """the construct level's checks of unit u in the rest of rotation R that do not depend on the layout drawn: the
        firm grasps from above in the rest that the hand makes (closed on the seat, open at the grasp and back along its
        approach) and whose place side passes (`place_side`), at most `construct_grasps_max` of them (each with its
        Panda and its posture at the place); {"ok", "serving": [...], "stage", "closest", "counts", "firm_seen",
        "grasps", "tried", "budget"}"""
        L = LIMITS_ALL
        V = np.vstack(self.outlines[u])
        allg = self.construct_grasps(u)
        gs = grasps_in_rest(allg, R, V, riser=riser)
        counts = dict((k, 0) for k in CONSTRUCT_STAGES)
        closest, deepest = {}, -1
        order = CONSTRUCT_STAGES
        serving, tried, ik_grasps = [], 0, 0

        def note(stage, cand, val):
            nonlocal deepest
            k = order.index(stage)
            deepest = max(deepest, k)
            if stage not in closest or val < closest[stage][0]:
                closest[stage] = (val, cand)
        for g in gs:
            if ik_grasps >= int(L["ik_grasps_max"]) or len(serving) >= int(L["construct_grasps_max"]) or self.out_of_work():
                break
            ff = self.firm(u, g)
            way = "firm"
            if not ff["firm"]:
                note("firm", ff, ff["moment_Nm"] - ff["hold_Nm"] if ff["flat"] else 1e3 + ff["moment_Nm"])
                continue
            counts["firm"] += 1
            hc, part = self.hand_clearance(u, g)
            if hc < L["hand_clear_mm"]:
                note("a", {"hand_clear_mm": hc, "part": part, "at": "the grasp, closed"}, -hc)
                continue
            ho = self.hand_open_unit(u, g)
            if ho is not None:
                note("a", {"hand_clear_mm": ho["clear_mm"], "part": ho["part"], "at": ho["at"]}, -ho["clear_mm"])
                continue
            counts["a"] += 1
            ik_grasps += 1
            ps = self.place_side(u, g)
            tried += 1
            for st, cand, val in ps["notes"]:
                note(st, cand, val)
            for k, v in ps["counts"].items():
                counts[k] = counts.get(k, 0) + v
            if ps["ok"]:
                serving.append({"g": g, "pc": ps["pc"], "q_place": ps["q_place"], "firm": ff, "way": way})
        stage = order[deepest] if deepest >= 0 else None
        return {"ok": bool(serving), "serving": serving, "stage": None if serving else stage,
                "closest": {k: v[1] for k, v in closest.items()}, "counts": counts, "grasps": len(gs), "tried": tried,
                "firm_seen": self.firm_summary(u), "budget": (u, "search") in self.exhausted}

    def fixture_play(self, u, pc, g, q_place, q_standoff):
        """the place side of grasp g of unit u with the fixture at each corner of its play (`fixture_play_m`; the base
        unit and the robot built so far with it): the hand pose at the place reached (the kinematics from the nominal
        posture), the posture at the hand-over and at the stand-off clear as in (b), the retreat; None when every corner
        passes, else (the stage that failed first, its numbers, the figure by which it failed) at the corner that failed
        by most"""
        L = LIMITS_ALL
        p = float(L["fixture_play_m"])
        if p <= 0.0:
            return None
        worst = None
        hm = self.handover_m(u)
        for sx, sy in FIXTURE_CORNERS:
            sh = np.array([sx * p, sy * p, 0.0])
            T_pl = self.place_T(u)
            T_pl[:3, 3] += sh
            mm, dd, q = self.ik_solve(pc, T_pl @ g["G"], starts=(q_place,))
            if not (mm <= L["tol_pos_mm"] and dd <= L["tol_ang_deg"]):
                c = ("reach", {"miss_mm": round(mm, 2), "miss_deg": round(dd, 2), "at": "place with the fixture %g mm off" % (p * 1e3)}, _score((mm, dd)))
                worst = c if worst is None or c[2] > worst[2] else worst
                continue
            T_h = self.standoff_pose(u, back_m=hm)
            T_h[:3, 3] += sh
            mh, dh, qh = self.ik_solve(pc, T_h @ g["G"], starts=(q,))
            if mh <= L["tol_pos_mm"] and dh <= L["tol_ang_deg"]:
                q, at = qh, "hand-over"
            else:
                T_h, at = T_pl, "place"
            failed = False
            for qq, Tq, where in ((q, T_h, at), (None, None, "stand-off")):
                if qq is None:
                    T_s = self.standoff_pose(u)
                    T_s[:3, 3] += sh
                    m2, d2, qq = self.ik_solve(pc, T_s @ g["G"], starts=(q_standoff,))
                    if not (m2 <= L["tol_pos_mm"] and d2 <= L["tol_ang_deg"]):
                        c = ("reach_standoff", {"miss_mm": round(m2, 2), "miss_deg": round(d2, 2),
                                                "at": "stand-off with the fixture %g mm off" % (p * 1e3)}, _score((m2, d2)))
                        worst = c if worst is None or c[2] > worst[2] else worst
                        failed = True
                        break
                    Tq = T_s
                cl, link, what, clh, linkh = self.posture_clearance(pc, qq, g["width_m"], u, Tq, shift=sh)
                slack_arm = cl - (self.arm_margin(link) if link else 0.0)
                slack_held = clh - L["hand_clear_mm"]
                if min(slack_arm, slack_held) < 0:
                    held = slack_held < slack_arm
                    c = ("b_standoff" if where == "stand-off" else "b_place",
                         {"clear_mm": clh if held else cl, "link": linkh if held else link, "meets": "the unit it holds" if held else what,
                          "margin_mm": L["hand_clear_mm"] if held else (self.arm_margin(link) if link else None),
                          "at": "%s with the fixture %g mm off" % (where, p * 1e3)}, -min(slack_arm, slack_held))
                    worst = c if worst is None or c[2] > worst[2] else worst
                    failed = True
                    break
            if failed:
                continue
            rt = self.retreat(u, g, T_h, shift=sh)
            if rt is not None:
                rt = dict(rt, at="%s with the fixture %g mm off" % (rt["at"], p * 1e3))
                c = ("retreat", rt, -(rt["clear_mm"] - rt["margin_mm"]))
                worst = c if worst is None or c[2] > worst[2] else worst
        return worst

    def firm_summary(self, u):
        """the firm grasp's numbers of unit u for a finding: its weight; over its flat seats the one that uses the
        smallest share of the rule's limits, with the term that binds there ("moment" or "weight"), that seat's width,
        the distance of the centre of mass from its closing line and what the width allows, the offset along the line
        and the weight the seat carries; what the widest flat seat allows. The summary asks for the seats of the
        construct level's grasps in their order with a budget of its own (`firm_summary_seats`, the book "summary"): a
        seat past it is counted as not tested (`untested`), never as not flat; the search's own seats not tested are
        counted too (`search_untested`)"""
        key = ("summary", u)
        if key in self._grasps:
            return self._grasps[key]
        import time
        mk, com = self.mass[u]
        w = float(mk) * G_M_S2
        flat = []
        t = time.process_time()
        n_un0 = self.seat_untested.get((u, "summary"), 0)
        for g in self.construct_grasps(u):
            s = self.seat(u, g["G"], book="summary")
            if s.get("untested"):
                continue
            if s.get("flat") and seat_matches(g["width_m"], s):
                ff = firm_figures(g["G"], g["width_m"], mk, com, s)
                flat.append((max(ff["shares"].values()), g["width_m"], ff, g))
        self.rays_s += time.process_time() - t
        # a seat named in a refusal is one the hand can make (closed on it and open at it, clear of the unit)
        lim = float(LIMITS_ALL["hand_clear_mm"])
        made = [x for x in flat if self.hand_clearance(u, x[3])[0] >= lim and self.hand_open_unit(u, x[3]) is None]
        n_un = self.seat_untested.get((u, "summary"), 0) - n_un0
        out = {"weight_N": round(w, 3), "flat_seats": len(flat), "firm_seats": sum(1 for x in made if x[2]["firm"]),
               "hand_seats": len(made), "untested": n_un, "cut": bool(n_un > 0)}
        if made:
            _sh, w0, ff, _g = min(made, key=lambda x: (x[0], -x[1]))
            wmax = max(x[1] for x in made)
            out.update(term=ff["term"], com_line_mm=round(ff["com_line_mm"], 1), at_width_mm=round(w0 * 1e3, 1),
                       allowed_mm=round(ff["allowed_mm"], 1) if ff["allowed_mm"] is not None else None,
                       along_mm=round(ff["along_mm"], 1), weight_limit_N=round(ff["weight_limit_N"], 2),
                       widest_mm=round(wmax * 1e3, 1), widest_allows_mm=round(1e3 * firm_hold(wmax) / w, 1) if w > 0 else None)
        self._grasps[key] = out
        return out

    def rest_pickup(self, u, cand, T_rest, bench=None):
        """the pick-up of a serving grasp in one drawn layout: the hand pose at the drawn rest T_rest reached by the
        grasp's Panda (the cell's own kinematics, from each start in turn) with its links clear of the robot built so
        far, of the bench, of what the unit lies on, of the other loose units and (in the jig's world) of the other cell
        arm (b), and its parts other than the pads clear of the unit (a); (ok, numbers of the closest failure)"""
        L = LIMITS_ALL
        pc, g = cand["pc"], cand["g"]
        T_goal = T_rest @ g["G"]
        best = None
        for q0 in IK_STARTS + POSTURE_STARTS:
            if self.out_of_work():
                break
            mm, dd, q = self.ik_solve(pc, T_goal, starts=(q0,))
            if not (mm <= L["tol_pos_mm"] and dd <= L["tol_ang_deg"]):
                c = ("reach", {"miss_mm": round(mm, 2), "miss_deg": round(dd, 2), "at": "pick-up"}, 1e3 + _score((mm, dd)))
            else:
                cl, link, what, clh, linkh = self.posture_clearance(pc, q, g["width_m"], u, T_rest, bench=bench)
                worst = min(cl - (self.arm_margin(link) if link else 0.0), clh - L["hand_clear_mm"])
                if worst >= 0:
                    return True, None
                held = clh - L["hand_clear_mm"] < cl - (self.arm_margin(link) if link else 0.0)
                c = ("posture", {"clear_mm": clh if held else cl, "link": linkh if held else link,
                                 "meets": "the unit it holds" if held else what,
                                 "margin_mm": L["hand_clear_mm"] if held else (self.arm_margin(link) if link else None),
                                 "at": "pick-up"}, -worst)
            if best is None or c[2] < best[2]:
                best = c
        if best is None:
            best = ("reach", {"miss_mm": None, "miss_deg": None, "at": "pick-up"}, 1e9)
        return False, best

    def construct_draws(self, u, rc, T_rest, draws, T_riser=None, span=None, near=None):
        """every drawn layout of unit u around its planned rest T_rest (`draws`: [(yaw_deg, dx_m, dy_m)], `drawn_rest`):
        first the hand arriving open at each serving grasp of `rc` (`construct_rest`) against what the unit lies on and
        the bench (`pickup_hand`: the same in every layout), then per draw the first of those grasps whose pick-up
        passes, the posture also clear of the blocks under the unit (its riser at T_riser, the blocks `span` apart, moved
        with the unit) and of the loose units `near` ({unit: world pose} at their planned rests); {"passed": n, "draws":
        n, "serves": [{"grasp", "panda", "draws": [k], "yaw_deg": [lo, hi]}], "failed": {k: closest failure}}"""
        centre = footprint_centre(self.outlines[u], T_rest)
        serves, failed = {}, {}
        near = {v: T for v, T in (near or {}).items() if v != u and v not in self.before.get(u, [])}

        def blocks_at(Tr):
            out = []
            if Tr is not None:
                for sx in (-0.5, 0.5):
                    Tb = Tr.copy()
                    Tb[:3, 3] = Tr[:3, 3] + Tr[:3, :3] @ np.array([sx * float(span or 0.07), 0.0, 0.0])
                    out.append(Tb)
            return out
        serving, hand_worst = [], None
        for cand in rc["serving"]:
            hw = self.pickup_hand(u, cand["g"], T_rest, blocks_at(T_riser))
            if hw is None:
                serving.append(cand)
            elif hand_worst is None or hw["clear_mm"] - hw["margin_mm"] > hand_worst[1]["clear_mm"] - hand_worst[1]["margin_mm"]:
                hand_worst = ("hand", hw, -(hw["clear_mm"] - hw["margin_mm"]))
        if not serving:
            fail = hand_worst or ("reach", {"miss_mm": None, "miss_deg": None, "at": "pick-up"}, 1e9)
            return {"passed": 0, "draws": len(draws), "serves": [], "failed": {k: fail for k in range(len(draws))}}
        for k, dr in enumerate(draws):
            Tk = drawn_rest(T_rest, centre, dr)
            blocks = blocks_at(drawn_rest(T_riser, centre, dr)) if T_riser is not None else []
            bench = {"units": near, "blocks": blocks}
            ok_k, worst = False, None
            for cand in serving:
                ok, why = self.rest_pickup(u, cand, Tk, bench=bench)
                if ok:
                    key = (cand["g"]["i"], cand["pc"]["name"])
                    s = serves.setdefault(key, {"grasp": cand["g"]["desc"], "panda": cand["pc"]["arm"], "draws": [], "yaw_deg": [dr[0], dr[0]],
                                                "i": cand["g"]["i"]})
                    s["draws"].append(k)
                    s["yaw_deg"] = [min(s["yaw_deg"][0], dr[0]), max(s["yaw_deg"][1], dr[0])]
                    ok_k = True
                    break
                if worst is None or why[2] < worst[2]:
                    worst = why
            if not ok_k:
                failed[k] = worst
        return {"passed": len(draws) - len(failed), "draws": len(draws), "serves": list(serves.values()), "failed": failed}

    def hand_footprint(self, u, g, T_rest):
        """the xy outline (convex pieces) of the hand open at grasp g of unit u lying at T_rest, and `hand_back_m` back
        along its approach (the plan's keep-out of the unit at the construct level includes it)"""
        m, d = self.cell.m, self.scratch
        d.qpos[:] = self.cell.d.qpos
        Tt = T_rest @ g["G"]
        polys = []
        for back in [0.0] + list(LIMITS_ALL["hand_back_m"]):
            T = Tt.copy()
            T[:3, 3] = Tt[:3, 3] - Tt[:3, 2] * back
            T_h = T @ self.T_tcp_inv
            d.mocap_pos[self.probe_mocap] = T_h[:3, 3]
            d.mocap_quat[self.probe_mocap] = _quat(T_h[:3, :3])
            for a in self.probe_fingers:
                d.qpos[a] = min(0.04, self.open_width(g["width_m"]) / 2.0)
            self.mj.mj_kinematics(m, d)
            for ga in self.probe_all:
                R = d.geom_xmat[ga].reshape(3, 3)
                if m.geom_type[ga] == self.mj.mjtGeom.mjGEOM_MESH:
                    k = int(m.geom_dataid[ga])
                    v = m.mesh_vert[m.mesh_vertadr[k]:m.mesh_vertadr[k] + m.mesh_vertnum[k]]
                else:
                    s = m.geom_size[ga]
                    v = np.array([[sx * s[0], sy * s[1], sz * s[2]] for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])
                polys.append((np.asarray(v, float) @ R.T + d.geom_xpos[ga])[:, :2])
        d.mocap_pos[self.probe_mocap] = [0.0, 0.0, -20.0]
        return polys

def footprint_centre(outlines, T):
    """the centre (world xy) of the box of a unit's footprint at pose T, about which the layout's draw turns it"""
    pts = np.vstack([(np.asarray(v, float) @ T[:3, :3].T + T[:3, 3])[:, :2] for v in outlines])
    return 0.5 * (pts.min(0) + pts.max(0))


def drawn_rest(T_rest, centre, draw):
    """the rest T_rest as one layout draw moves it: turned by draw[0] degrees about the vertical through `centre`, then
    shifted by (draw[1], draw[2]) metres (the episode's jitter, `layout._planar`)"""
    from .layout import _planar
    return _planar(np.asarray(T_rest, float), np.asarray(centre, float), np.array([float(draw[1]), float(draw[2])]), math.radians(float(draw[0])))


def jitter_draws(seed, n_keyed=None):
    """[(yaw_deg, dx_m, dy_m)] the layouts the construct level tries: the turn's two ends and its middle without a
    shift, the jitter's corners (each end of the turn with the shift at the edge of its disc in `jitter_corner_dirs`
    directions), then `jitter_keyed_draws` draws of the episode's law (a turn uniform over the range, a shift uniform
    over the disc of `jitter_xy_m`) from `seed`"""
    L = LIMITS_ALL
    y, r = float(L["jitter_yaw_deg"]), float(L["jitter_xy_m"])
    out = [(-y, 0.0, 0.0), (0.0, 0.0, 0.0), (y, 0.0, 0.0)]
    dirs = ((r, 0.0), (0.0, r), (-r, 0.0), (0.0, -r))[:int(L["jitter_corner_dirs"])]
    for yy in (-y, y):
        for dx, dy in dirs:
            out.append((yy, dx, dy))
    rng = np.random.default_rng([int(seed) & 0xFFFFFFFF, (int(seed) >> 32) & 0xFFFFFFFF, 0xC057])
    for _ in range(int(L["jitter_keyed_draws"] if n_keyed is None else n_keyed)):
        th = float(rng.uniform(-1.0, 1.0)) * y
        ang = float(rng.uniform(0.0, 2 * math.pi))
        rad = float(np.sqrt(rng.uniform(0.0, 1.0))) * r
        out.append((round(th, 3), round(rad * math.cos(ang), 5), round(rad * math.sin(ang), 5)))
    return out


FINDING_CONDITIONS = {"firm": "firm grasp", "a": "hand", "reach": "reach", "b_place": "posture", "reach_standoff": "reach",
                      "b_standoff": "posture", "pickup": "pick-up", "retreat": "retreat"}
# the construct level's checks of a rest in the order a grasp meets them
CONSTRUCT_STAGES = ("firm", "a", "reach", "b_place", "reach_standoff", "b_standoff", "retreat", "fixture_play")


FINDING_TEXT_MAX = 200
# the terms of the firm grasp (`firm_figures`) a refusal may name, and the figures of `RestReach.firm_summary` it prints
FIRM_TERMS = ("moment", "weight")
FIRM_SUMMARY_KEYS = ("weight_N", "com_line_mm", "at_width_mm", "allowed_mm", "widest_mm", "widest_allows_mm", "flat_seats", "term",
                     "along_mm", "weight_limit_N", "firm_seats", "untested", "hand_seats", "cut")


def firm_term_text(v):
    """the numbers of a firm-grasp refusal by the weight term: the weight against what its best flat seat carries"""
    return ("%s N where its best flat seat (%s mm, centre of mass %s mm along the closing line from the middle between the faces) "
            "carries %s N" % (v.get("weight_N"), v.get("at_width_mm"), v.get("along_mm"), v.get("weight_limit_N")))


def condition_limit(cond):
    """the constants of the rule that a refusal by condition `cond` broke (a refusal's `limit`): only constants that
    rule reads"""
    L = LIMITS_ALL
    from .benchplan import LIMITS as BL
    if cond == "firm grasp":
        out = {k: L[k] for k in FIRM_RULE_KEYS}
        out.update(grip_width_min_m=BL["grip_width_min_m"], grip_width_max_m=BL["grip_width_max_m"])
        return out
    if cond == "hand":
        return {"hand_clear_mm": L["hand_clear_mm"], "hand_robot_clear_mm": L["hand_robot_clear_mm"], "hand_open_side_m": L["hand_open_side_m"],
                "hand_back_m": list(L["hand_back_m"])}
    if cond == "posture":
        return {"arm_clear_mm": L["arm_clear_mm"], "hand_robot_clear_mm": L["hand_robot_clear_mm"], "hand_clear_mm": L["hand_clear_mm"]}
    if cond == "retreat":
        return {"hand_clear_mm": L["hand_clear_mm"], "hand_robot_clear_mm": L["hand_robot_clear_mm"], "hand_open_side_m": L["hand_open_side_m"],
                "retreat_back_m": L["retreat_back_m"]}
    return {"tol_pos_mm": L["tol_pos_mm"], "tol_ang_deg": L["tol_ang_deg"]}


def construct_finding(u, res, draws_failed=None, n_draws=None, work=None):
    """the refusal of unit u at the construct level: {"unit", "rule", "level", "value" (`finding_text`: one line of at
    most FINDING_TEXT_MAX characters whose failed condition's numbers come first), "numbers" (the same as a table:
    "condition" (firm grasp | hand | reach | posture | retreat), the condition's numbers, "draws_failed", "draws",
    "motion", "search" when the unit's share of the work ended its search), "limit" (`condition_limit`)}; nothing of a
    rest, a grasp pose, an approach direction or a waiting unit. `res` is `construct_rest`'s result (no serving grasp),
    `RestReach.unit_seats`'s, {"stage": "pickup", "pickup": the closest pick-up failure} with draws_failed, or
    {"stage": "one_arm", "grasps": n, "rests": n}; `work` = (spent, share, rests tried, rests) when the share ended it"""
    st = res.get("stage")
    v = {}
    if st == "pickup":
        kind, num = res["pickup"][0], res["pickup"][1]
        v["condition"] = {"reach": "reach", "hand": "hand"}.get(kind, "posture")
        v.update(num)
    elif st == "one_arm":
        v.update(condition="reach", one_arm=True, grasps=res.get("grasps"), places_tried=res.get("rests"))
    else:
        c = (res.get("closest") or {}).get(st) or {}
        cond = FINDING_CONDITIONS.get(st if st != "fixture_play" else c.get("kind"), "firm grasp")
        v["condition"] = cond
        if cond == "firm grasp":
            fs = res.get("firm_seen") or {}
            v.update({k: fs.get(k) for k in FIRM_SUMMARY_KEYS if k in fs})
        elif cond == "hand":
            v.update(hand_clear_mm=c.get("hand_clear_mm", c.get("clear_mm")), part=c.get("part"), at=c.get("at"), meets=c.get("meets"))
        elif cond in ("posture", "retreat"):
            v.update(clear_mm=c.get("clear_mm"), link=c.get("link", c.get("part")), meets=c.get("meets"), margin_mm=c.get("margin_mm"), at=c.get("at"))
        else:
            v.update(miss_mm=c.get("miss_mm"), miss_deg=c.get("miss_deg"), at=c.get("at"))
    # only the pick-up is judged in the drawn layouts: a condition that no layout decides prints no count of layouts
    if st == "pickup" and n_draws is not None:
        v["draws"] = int(n_draws)
        v["draws_failed"] = int(n_draws) if draws_failed is None else int(draws_failed)
    else:
        v["draws"] = v["draws_failed"] = None
    if work is not None:
        v["search"] = {"work": int(work[0]), "share": int(work[1]), "tried": work[2], "of": work[3]}
    v["motion"] = "not judged yet"
    return {"unit": u, "rule": "rest_reach", "level": "construct", "value": finding_text(u, v), "numbers": v, "limit": condition_limit(v["condition"])}


def finding_text(u, v):
    """one line of a refusal of the cell's grasp rule for the engineer (at most FINDING_TEXT_MAX characters): the unit,
    the condition and its numbers first, then, for a condition judged in the drawn layouts (the pick-up), in how many
    of them it failed; nothing of the bench plan"""
    c = v.get("condition")
    if c == "firm grasp":
        if v.get("firm_seats"):
            s = ("%s firm seats of %s flat (best %s mm wide, %s mm off its closing line, allows %s mm), none open from above where it lies "
                 "(within %g deg)" % (v.get("firm_seats"), v.get("flat_seats"), v.get("at_width_mm"), v.get("com_line_mm"), v.get("allowed_mm"),
                                     LIMITS_ALL["rest_tilt_max_deg"]))
        elif v.get("term") in FIRM_TERMS and v.get("term") != "moment":
            s = firm_term_text(v)
        elif not v.get("flat_seats"):
            from .benchplan import LIMITS as BL
            if v.get("untested"):
                s = ("0 flat seats %g to %g mm apart in the %s tested, nearest the centre of mass first (%s more not tested); weight %s N"
                     % (_mm(BL["grip_width_min_m"]), _mm(BL["grip_width_max_m"]), LIMITS_ALL["firm_summary_seats"], v.get("untested"),
                        v.get("weight_N")))
            else:
                s = "0 pairs of flat parallel seats %g to %g mm apart; weight %s N" % (_mm(BL["grip_width_min_m"]), _mm(BL["grip_width_max_m"]),
                                                                                       v.get("weight_N"))
        elif not v.get("hand_seats"):
            s = "%s flat seats, none that the hand can make clear of the unit; weight %s N" % (v.get("flat_seats"), v.get("weight_N"))
        else:
            s = ("%s N with its centre of mass %s mm off the closing line of its nearest flat seat the hand can make (%s mm: allows %s mm); "
                 "widest such seat %s mm allows %s mm" % (v.get("weight_N"), v.get("com_line_mm"), v.get("at_width_mm"), v.get("allowed_mm"),
                                                         v.get("widest_mm"), v.get("widest_allows_mm")))
        if v.get("cut") and v.get("flat_seats"):
            s += "; counts of the %s seats tested (%s more not tested)" % (LIMITS_ALL["firm_summary_seats"], v.get("untested"))
    elif c == "hold":
        s = "%s N m weight moment about the closing line where a %s mm seat holds %s N m (a unit kept still)" % (
            v.get("moment_Nm"), v.get("width_mm"), v.get("hold_Nm"))
    elif c == "hand":
        lim = LIMITS_ALL["hand_clear_mm"] if not v.get("meets") else LIMITS_ALL["hand_robot_clear_mm"]
        s = "%s mm into %s at the hand's %s%s (at most %s mm)" % (_neg(v.get("hand_clear_mm")), v.get("meets") or "the unit", v.get("part"),
                                                                ", %s" % v["at"] if v.get("at") else "", _neg(lim))
    elif c in ("posture", "retreat"):
        cl, mg = v.get("clear_mm"), v.get("margin_mm")
        try:
            gap = ("%s mm into" % round(-float(cl), 2)) if float(cl) < 0 else ("%s mm from" % round(float(cl), 2))
            ask = ("at most %s mm into" % round(-float(mg), 2)) if float(mg) <= 0 else ("at least %s mm off" % round(float(mg), 2))
        except (TypeError, ValueError):
            gap, ask = "%s mm from" % cl, "asked %s mm" % mg
        who = "the Panda's" if c == "posture" else "the open hand's"
        s = "%s %s at the %s, %s %s (%s)" % (gap, v.get("meets"), v.get("at"), who, v.get("link"), ask)
    elif v.get("one_arm"):
        s = ("no rest found from which one arm reaches its place: %s grasps reach it, none from above in its %s rests that settle "
             "(no hand-over in the review's build)" % (v.get("grasps"), v.get("places_tried")))
    else:
        s = "%s mm / %s deg off the hand pose at the %s (at most %s mm / %s deg)" % (v.get("miss_mm"), v.get("miss_deg"), v.get("at"),
                                                                                LIMITS_ALL["tol_pos_mm"], LIMITS_ALL["tol_ang_deg"])
    if v.get("search"):
        sv = v["search"]
        s = "search ended at its share (%s of %s work, %s of %s rests); closest: %s" % (sv["work"], sv["share"], sv["tried"], sv["of"], s)
    tail = "" if v.get("draws") is None else "; in %s of %s layouts" % (v.get("draws_failed"), v.get("draws"))
    return refusal_line(u, c, s + tail)


def _mm(x):
    return round(float(x) * 1e3, 1)


def _neg(x):
    try:
        return round(-float(x), 2)
    except (TypeError, ValueError):
        return x


# the figures a passing unit's row may print (which way its seat holds and its share of the hold, the weight
# term's figures; never where the seat is)
PROJECTION_KEYS = ("unit", "judged", "passed", "hold", "hold_share", "shares", "weight_N", "weight_limit_N", "com_line_mm", "along_mm",
                   "width_mm", "finger_force_N", "allowed_mm", "draws", "draws_passed", "motion")


def construct_projection(u, rc, dr):
    """the row of a unit that passes the construct level, for the engineer (no grasp text, no rest, no place): the way
    its seat holds ("firm") and its share of the hold (the larger of the
    firm grasp's two shares), the firm figures (weight and what the seat carries, distance from the closing line and
    the offset along it, seat width and finger force, what that width allows), the draws tried and passed, the motion
    not judged yet"""
    sv = list(rc.get("serving") or [])
    first = (dr.get("serves") or [{}])[0].get("i")
    pick = [c for c in sv if c["g"]["i"] == first] or sv[:1]
    ff = pick[0]["firm"] if pick else {}
    sh = ff.get("shares") or {}
    way = pick[0].get("way", "firm" if ff.get("firm") else None) if pick else None
    return {"unit": u, "judged": True, "passed": True, "hold": way,
            "hold_share": round(max(sh.values()), 3) if sh else None, "shares": {k: round(float(x), 3) for k, x in sorted(sh.items())},
            "weight_N": ff.get("weight_N"), "weight_limit_N": ff.get("weight_limit_N"), "com_line_mm": ff.get("com_line_mm"),
            "along_mm": ff.get("along_mm"),
            "width_mm": None if not pick else round(pick[0]["g"]["width_m"] * 1e3, 1),
            "finger_force_N": ff.get("finger_force_N"), "allowed_mm": ff.get("allowed_mm"), "draws": dr.get("draws"),
            "draws_passed": dr.get("passed"), "motion": "not judged yet"}


def _stage_value(stage, c):
    """the number by which the closest candidate of a stage failed (smaller is closer)"""
    if c is None:
        return 1e9
    if stage == "c":
        return float(c["moment_Nm"]) - float(c["moment_limit_Nm"])
    if stage == "a":
        return -float(c["hand_clear_mm"])
    if stage in ("reach", "reach_standoff"):
        return float(c["score"])
    return -float(c.get("margin_mm", 0.0))


def _quat(R):
    from .controller import quat_from_rotmat
    return quat_from_rotmat(R)


def _err(pR, T):
    p, R = pR
    c = (np.trace(R.T @ T[:3, :3]) - 1.0) / 2.0
    return float(np.linalg.norm(p - T[:3, 3])) * 1e3, math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _score(e):
    return max(e[0] / LIMITS_ALL["tol_pos_mm"], e[1] / LIMITS_ALL["tol_ang_deg"])


def _rank(c):
    return (0, 0.0) if c["ok"] else (1, _score((c["miss_mm"], c["miss_deg"])))


def finding(u, res):
    """the refusal of unit u at the record level (rule B10), in the same compact form as the construct level's
    (`refusal_line`): {"unit", "rule", "level", "value" (one line of at most FINDING_TEXT_MAX characters: the unit, the
    failed condition (hold | hand | reach | posture) and that condition's numbers first), "numbers" (the same as a
    table), "limit" (the condition's own limits)}. The check that stopped the candidates that came furthest names the
    condition; nothing of a rest, a grasp pose, an approach direction or the Panda the plan chose is in it (the
    candidate itself stays in the plan's hidden report)."""
    b = res.get("best") or {}
    L = LIMITS_ALL
    st = res.get("stage") or "reach"
    v = {}
    if st == "c":
        v.update(condition="hold", moment_Nm=b.get("moment_Nm"), hold_Nm=b.get("moment_limit_Nm"),
                 width_mm=None if b.get("width_m") is None else round(float(b["width_m"]) * 1e3, 1))
        lim = {"moment_hold_m": L["moment_hold_m"], "moment_margin": L["moment_margin"]}
    elif st == "a":
        v.update(condition="hand", hand_clear_mm=b.get("hand_clear_mm"), part=b.get("part"))
        lim = {"hand_clear_mm": L["hand_clear_mm"]}
    elif st in ("b_place", "b_standoff"):
        pre = "place" if st == "b_place" else "standoff"
        cl, link, meets = b.get(pre + "_clear_mm"), b.get(pre + "_link"), b.get(pre + "_meets")
        clh, mg = b.get(pre + "_held_clear_mm"), b.get(pre + "_margin_mm")
        arm_slack = (float(cl) - float(mg or 0.0)) if cl is not None else float("inf")
        held_slack = (float(clh) - float(L["hand_clear_mm"])) if clh is not None else float("inf")
        if held_slack < arm_slack:
            cl, meets, mg = clh, "the unit it holds", L["hand_clear_mm"]
        at = "stand-off" if st == "b_standoff" else ("hand-over" if float(b.get("handover_mm") or 0.0) > 0.0 else "place")
        v.update(condition="posture", clear_mm=cl, link=link, meets=meets, margin_mm=mg, at=at)
        lim = {"arm_clear_mm": L["arm_clear_mm"], "hand_robot_clear_mm": L["hand_robot_clear_mm"], "hand_clear_mm": L["hand_clear_mm"],
               "standoff_m": L["standoff_m"]}
    else:
        so = st == "reach_standoff"
        v.update(condition="reach", miss_mm=b.get("standoff_miss_mm") if so else b.get("miss_mm"),
                 miss_deg=b.get("standoff_miss_deg") if so else b.get("miss_deg"), at="stand-off" if so else "place")
        lim = {"tol_pos_mm": L["tol_pos_mm"], "tol_ang_deg": L["tol_ang_deg"]}
    return {"unit": u, "rule": "rest_reach", "level": "record", "value": finding_text(u, v), "numbers": v, "limit": lim}


def refusal_line(subject, condition, text):
    """one line of a refusal (at most FINDING_TEXT_MAX characters): '<unit or mate>: <condition>: <text>' where the text
    begins with the condition's own numbers"""
    out = "%s: %s: %s" % (subject, condition, " ".join(str(text).split()))
    return out if len(out) <= FINDING_TEXT_MAX else out[:FINDING_TEXT_MAX - 3] + "..."


def turn_summary(turns):
    """the turn report of a plan (reported, never judged): {"per_unit": {unit: {"chosen", "best"}}, "above_turn_hold":
    [units whose chosen grasp's turn brings on more than the turn hold], "best_above_turn_hold": [units whose best grasp's
    does too], "turn_hold_m"}"""
    per = {u: t for u, t in turns.items() if t}
    above = sorted(u for u, t in per.items() if (t.get("chosen") or {}).get("above_turn_hold"))
    best_above = sorted(u for u, t in per.items() if t.get("best") is not None and t["best"].get("above_turn_hold"))
    best_unknown = sorted(u for u, t in per.items() if t.get("best") is None)
    return {"per_unit": per, "above_turn_hold": above, "best_above_turn_hold": best_above, "best_not_found": best_unknown,
            "turn_hold_m": LIMITS_ALL["turn_hold_m"]}


def check_plan(kit_dir, panda_dir, plan, rr=None, log=None, level="record", world=None):
    """(findings, report) of rule B10 for the rests of a bench plan as they are (nothing is re-planned); the report's
    "turn" is `turn_summary` of the units that pass. At the construct level every rest is judged by `construct_rest`
    (in the jig's `world` when one is given) and in every draw the plan keeps for its unit (else the draws of
    `jitter_draws` keyed by the plan's kit digest), every other unit of the plan beside it"""
    import time
    from .cell import load_kit
    if level not in LEVELS:
        raise ValueError("the level is one of %s" % ", ".join(LEVELS))
    t0 = time.process_time()
    kit = load_kit(kit_dir)
    rr = rr or RestReach(kit, panda_dir, log=log)
    if level == "construct":
        if world is not None:
            rr.set_world(world)
        return _check_plan_construct(kit, plan, rr, t0)
    out, rep, turns = [], {}, {}
    for u in kit["loose"]:
        pos, q = plan["rest"][u]
        R = _quat_mat(q)
        riser = ("riser_" + u) in (plan.get("risers") or {})
        res = rr.check_rest(u, R, riser=riser)
        rep[u] = dict(res["best"] or {}, grasps_from_above=res["grasps"], tried=res["tried"], stage=res.get("stage"), counts=res.get("counts"))
        if res.get("turn"):
            rep[u]["turn"] = res["turn"]
            turns[u] = res["turn"]
        if not res["ok"]:
            out.append(finding(u, res))
    ts = turn_summary(turns)
    public = {"level": "record", "refused": out, "units": {u: {"passed": u not in set(f["unit"] for f in out)} for u in kit["loose"]},
              "turn": {"above_turn_hold": ts["above_turn_hold"], "turn_hold_m": ts["turn_hold_m"]}}
    hidden = {"units": rep, "turn": ts, "cost": _cost(rr)}
    return out, report(public, hidden, level="record", cpu_s=round(time.process_time() - t0, 2))


def _check_plan_construct(kit, plan, rr, t0):
    import time
    from .draws import seed_from_key
    out, units, hid = [], {}, {}
    kept = (plan.get("construct") or {}).get("draws") or {}
    for u in kit["loose"]:
        rr.begin(u)
        pos, q = plan["rest"][u]
        T = np.eye(4)
        T[:3, :3], T[:3, 3] = _quat_mat(q), pos
        riser = ("riser_" + u) in (plan.get("risers") or {})
        draws = [tuple(d) for d in kept[u]] if u in kept else jitter_draws(
            seed_from_key(b"cell construct level check plan", "cell/construct-draws", str(plan.get("kit_sha256")), u))
        rc = rr.construct_rest(u, T[:3, :3], riser=riser)
        if not rc["ok"]:
            f = construct_finding(u, rc, n_draws=len(draws), work=_work_of(rr, u, 1, 1))
            out.append(f)
            units[u] = f
            continue
        rz = (plan.get("risers") or {}).get("riser_" + u)
        T_r = None
        if rz:
            T_r = np.eye(4)
            T_r[:3, :3], T_r[:3, 3] = _quat_mat(rz[1]), rz[0]
        near = {}
        for v, (pv, qv) in plan["rest"].items():
            if v != u:
                Tv = np.eye(4)
                Tv[:3, :3], Tv[:3, 3] = _quat_mat(qv), pv
                near[v] = Tv
        dr = rr.construct_draws(u, rc, T, draws, T_riser=T_r, span=rz[2] if rz and len(rz) > 2 else None, near=near)
        if dr["passed"] < dr["draws"]:
            worst = min(dr["failed"].values(), key=lambda w: w[2])
            f = construct_finding(u, {"stage": "pickup", "pickup": worst}, draws_failed=dr["draws"] - dr["passed"], n_draws=dr["draws"],
                                  work=_work_of(rr, u, 1, 1))
            out.append(f)
            units[u] = f
            continue
        units[u] = construct_projection(u, rc, dr)
        hid[u] = {"draws": [list(d) for d in draws], "serves": dr["serves"]}
    rr.begin(None)
    public = {"level": "construct", "refused": out, "units": units, "motion": "not judged yet"}
    return out, report(public, {"units": hid, "cost": _cost(rr)}, level="construct", cpu_s=round(time.process_time() - t0, 2))


def _work_of(rr, u, tried, n_rests, mode="search"):
    """(spent, share, rests tried, rests) when unit u's share of the work ended its search, else None"""
    if (u, mode) not in rr.exhausted:
        return None
    return (rr.spent(u, mode), rr.share(mode), tried, n_rests)


def work_bound():
    """the construct level's work for a kit, bounded by construction: {"unit" (a unit's share for its search), "check"
    (its share for the plan's own check), "units_cap" (the cap of loose units), "kit" (the most a kit at the cap can
    spend: the cap x both shares), "clearance_work" (the work one clearance counts)}; a work unit is one kinematics tick"""
    L = LIMITS_ALL
    u, c, n = int(L["unit_search_work"]), int(L["plan_check_work"]), int(L["kit_loose_units_cap"])
    return {"unit": u, "check": c, "units_cap": n, "kit": n * (u + c), "clearance_work": int(L["clearance_work"])}


def _cost(rr):
    return {"rays_cpu_s": round(rr.rays_s, 2), "ik_calls": rr.ik_calls, "ik_ticks": rr.ik_ticks, "clearance_cpu_s": round(rr.clear_s, 2),
            "seat_tests": dict(rr.seat_tests), "clearances": rr.clearances, "pairs": rr.pairs, "face_cpu_s": dict(rr.face_s),
            "work": dict(rr.work), "check_work": dict(rr.check_work),
            "exhausted": sorted("%s/%s" % k for k in rr.exhausted)}


def construct_rays_bound():
    """the most ray pairs one unit's grasps and seat tests cast at the construct level, by construction: the grasps
    enumerated by `unit_grasps` (3 closing axes x 2 approach axes x 2 senses x the depths x the offsets x the turns, 5
    pairs each) and `firm_seats_max` seat tests of 9 pairs each (a ray passes through at most 40 pieces of other units)"""
    L = LIMITS_ALL
    enum = 3 * 2 * 2 * len(L["depths_m"]) * len(L["offsets"]) * len(L["turns_deg"]) * 5
    return int(enum + int(L["firm_seats_max"]) * 9)


# the two objects of a report of the cell's check of a kit (a bench plan's report and `check_plan`'s): "public" holds
# only what may be printed to the engineer (the refusals in their one-line form, per unit its projection or whether it
# passed, the units above the turn hold); "hidden" holds the rest (the rests, risers, grasps, Pandas, draws, costs):
# it never leaves the works
REPORT_OBJECTS = ("public", "hidden")


def report(public, hidden, **top):
    """a report of the cell's check: {"public", "hidden", "refused" (= public["refused"]), ...top}"""
    out = dict(top)
    out["public"] = public
    out["hidden"] = hidden
    out["refused"] = list(public.get("refused") or [])
    return out


def _quat_mat(q):
    w, x, y, z = [float(v) for v in q]
    n = math.sqrt(w * w + x * x + y * y + z * z)
    w, x, y, z = w / n, x / n, y / n, z / n
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
