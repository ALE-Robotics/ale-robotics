"""The assembly cell's manual and call reference for the agent, printed from the cell's own constants.

    python -m mscell.manual <given dir>      writes <given dir>/assembly/manual.md and <given dir>/assembly/api.md

Every number in the two documents comes from a constant of the code (`bindings()`: name -> value, and where it is
read); the templates hold no digit of their own (the package's test checks both). The documents describe the cell for
any kit: what depends on the kit (the robot frame's height in the fixture, the units, the mates and their build order)
is named by its key in the kit's `kit.json`.
"""
import os
import re
import string
import sys

__all__ = ["bindings", "manual_text", "api_text", "TEMPLATE_MANUAL", "TEMPLATE_API", "RUN_END_LINES", "CLIENT_NEEDS", "DOCS",
           "write", "main"]

# the documents and their places under the agent's given folder
DOCS = (("assembly", "manual.md"), ("assembly", "api.md"))


G_EX = 9.81


def _f(v, nd=3):
    """a number as printed: integers plainly, others with at most `nd` decimals, no trailing zeros"""
    if isinstance(v, bool):
        return str(v).lower()
    if isinstance(v, int) or (isinstance(v, float) and v.is_integer() and abs(v) < 1e15):
        return "%d" % int(v)
    s = ("%." + str(nd) + "f") % v
    return s.rstrip("0").rstrip(".")


def bindings():
    """{name: (printed value, the code it is read from)}"""
    from . import cameras as C
    from . import controller as CT
    from .benchplan import LIMITS as BL
    from .cell import CELL_CONFIG
    from .episode import BENCH_XY, DEFAULT_CONFIG, GRIPPER_PADS_M, PANDAS
    from .facility import BUDGETS
    from .inspection import MAX_MATES
    from .kitdata import CELL_STANDARD
    from .view.boards import BENCH_BOARD, FIXTURE_BOARD, HAND_PLATE, board_ref
    from .view.render.scale_refs import nominal
    from .wire import LIMITS as WL
    b = {}

    def put(name, value, src, nd=3):
        b[name] = (_f(value, nd) if isinstance(value, (int, float)) else str(value), src)

    put("bench_x", BENCH_XY[0], "episode.BENCH_XY")
    put("bench_y", BENCH_XY[1], "episode.BENCH_XY")
    put("bench_hx", BENCH_XY[0] / 2, "episode.BENCH_XY")
    put("bench_hy", BENCH_XY[1] / 2, "episode.BENCH_XY")
    put("bench_above_floor", -CELL_CONFIG["bench"]["floor_z"], "cell.CELL_CONFIG.bench.floor_z")
    pl = [p for p in PANDAS if p["arm"] == "left"][0]
    pr = [p for p in PANDAS if p["arm"] == "right"][0]
    for tag, p in (("l", pl), ("r", pr)):
        put("p%s_x" % tag, p["pos"][0], "episode.PANDAS")
        put("p%s_y" % tag, p["pos"][1], "episode.PANDAS")
        put("p%s_z" % tag, p["pos"][2], "episode.PANDAS")
        put("p%s_yaw" % tag, p["yaw_deg"], "episode.PANDAS")
        put("p%s_prefix" % tag, p["name"], "episode.PANDAS")
    put("panda_dof", 7, "the Panda model (seven arm joints)")
    put("first_joint", 1, "the Panda model's joint numbering")
    put("two", 2, "a centred board's corner formula")
    put("tcp_m", CELL_CONFIG["tcp_offset_m"], "cell.CELL_CONFIG.tcp_offset_m", 4)
    put("grip_open_mm", CELL_CONFIG["gripper"]["max_width_m"] * 1e3, "cell.CELL_CONFIG.gripper.max_width_m")
    put("grip_kp", CELL_CONFIG["gripper"]["kp"], "cell.CELL_CONFIG.gripper.kp")
    put("grip_finger_n", CELL_CONFIG["gripper"]["max_force_N"] / 2, "cell.CELL_CONFIG.gripper.max_force_N (tendon) / 2")
    put("grip_div", 4, "cell.CELL_CONFIG.gripper (half-width tendon, half per finger)")
    put("grip_rate", CT.GRIPPER_RATE_M_S, "controller.GRIPPER_RATE_M_S")
    put("pad_w_mm", GRIPPER_PADS_M[0] * 1e3, "episode.GRIPPER_PADS_M")
    put("pad_h_mm", GRIPPER_PADS_M[1] * 1e3, "episode.GRIPPER_PADS_M")
    put("pad_mu", CELL_CONFIG["pad_friction"][0], "cell.CELL_CONFIG.pad_friction[0]")
    put("pad_torsion_mm", CELL_CONFIG["pad_friction"][1] * 1e3, "cell.CELL_CONFIG.pad_friction[1] (m -> mm)")
    put("joint_rate", CT.RATE_LIMIT_RAD_S, "controller.RATE_LIMIT_RAD_S")
    put("cart_v", CT.CART_V_MAX, "controller.CART_V_MAX")
    put("cart_w", CT.CART_W_MAX, "controller.CART_W_MAX")
    wn = C.DEFAULT_INFO_LAYOUT["wrench_noise"]
    put("ft_f", wn["sigma_f_N"], "cameras.DEFAULT_INFO_LAYOUT.wrench_noise")
    put("ft_t", wn["sigma_t_Nm"], "cameras.DEFAULT_INFO_LAYOUT.wrench_noise")
    put("ft_bf", wn["bias_f_N"], "cameras.DEFAULT_INFO_LAYOUT.wrench_noise")
    put("ft_bt", wn["bias_t_Nm"], "cameras.DEFAULT_INFO_LAYOUT.wrench_noise")
    put("fix_yaw", CELL_STANDARD["fixture"]["yaw_deg"], "kitdata.CELL_STANDARD.fixture.yaw_deg")
    put("fix_jit_mm", DEFAULT_CONFIG["fixture_jitter_m"] * 1e3, "episode.DEFAULT_CONFIG.fixture_jitter_m")
    bb = BENCH_BOARD
    put("bb_c", bb["cols"], "view.boards.BENCH_BOARD")
    put("bb_r", bb["rows"], "view.boards.BENCH_BOARD")
    put("bb_s", bb["square_mm"], "view.boards.BENCH_BOARD")
    put("bb_x", bb["pos"][0], "view.boards.BENCH_BOARD")
    put("bb_y", bb["pos"][1], "view.boards.BENCH_BOARD")
    put("bb_yaw", bb["yaw_deg"], "view.boards.BENCH_BOARD")
    put("bb_t", bb["thickness_mm"], "view.boards.BENCH_BOARD")
    put("bb_m", nominal(board_ref("bench_board", bb["cols"], bb["rows"], bb["square_mm"], thickness_mm=bb["thickness_mm"]))["white_margin_mm"],
        "view.boards.BENCH_BOARD as view.agent_render draws it: render.scale_refs.nominal white_margin_mm")
    fb = FIXTURE_BOARD
    put("fb_c", fb["cols"], "view.boards.FIXTURE_BOARD")
    put("fb_r", fb["rows"], "view.boards.FIXTURE_BOARD")
    put("fb_s", fb["square_mm"], "view.boards.FIXTURE_BOARD")
    put("fb_m", fb["margin_mm"], "view.boards.FIXTURE_BOARD")
    put("fb_t", fb["thickness_mm"], "view.boards.FIXTURE_BOARD")
    put("fb_off_mm", (BL["fixture_margin_m"] + fb["gap_m"]) * 1e3 + 0.5 * (fb["cols"] * fb["square_mm"] + 2 * fb["margin_mm"]),
        "view.agent_render.fixture_board_pos: benchplan.LIMITS.fixture_margin_m + FIXTURE_BOARD gap_m + half its long side")
    put("fb_side_mm", fb["side_m"] * 1e3, "view.boards.FIXTURE_BOARD.side_m (m -> mm)")
    hp = HAND_PLATE
    put("hp_c", hp["cols"], "view.boards.HAND_PLATE")
    put("hp_r", hp["rows"], "view.boards.HAND_PLATE")
    put("hp_s", hp["square_mm"], "view.boards.HAND_PLATE")
    put("hp_m", hp["margin_mm"], "view.boards.HAND_PLATE")
    put("hp_t", hp["thickness_mm"], "view.boards.HAND_PLATE")
    put("hp_x", hp["pos_in_hand_m"][0], "view.boards.HAND_PLATE", 4)
    put("hp_y", hp["pos_in_hand_m"][1], "view.boards.HAND_PLATE", 4)
    put("hp_z", hp["pos_in_hand_m"][2], "view.boards.HAND_PLATE", 4)
    put("hp_jit_mm", C.DEFAULT_INFO_LAYOUT["hand_plate"]["jitter_mm"], "cameras.DEFAULT_INFO_LAYOUT.hand_plate")
    put("hp_jit_deg", C.DEFAULT_INFO_LAYOUT["hand_plate"]["jitter_deg"], "cameras.DEFAULT_INFO_LAYOUT.hand_plate")
    bj = DEFAULT_CONFIG["bench_jitter"]
    put("lay_xy_mm", bj["xy_m"] * 1e3, "episode.DEFAULT_CONFIG.bench_jitter.xy_m")
    put("lay_yaw", bj["yaw_deg"], "episode.DEFAULT_CONFIG.bench_jitter.yaw_deg")
    put("lay_gap_mm", bj["gap_m"] * 1e3, "episode.DEFAULT_CONFIG.bench_jitter.gap_m")
    put("unit_mass_max", BL["unit_mass_max_kg"], "benchplan.LIMITS.unit_mass_max_kg")
    put("riser_below_mm", BL["riser_below_m"] * 1e3, "benchplan.LIMITS.riser_below_m")
    rb = CELL_CONFIG["riser"]
    put("riser_x_mm", rb["block_m"][0] * 1e3, "cell.CELL_CONFIG.riser.block_m")
    put("riser_y_mm", rb["block_m"][1] * 1e3, "cell.CELL_CONFIG.riser.block_m")
    put("riser_z_mm", rb["block_m"][2] * 1e3, "cell.CELL_CONFIG.riser.block_m")
    put("riser_g", rb["mass_kg"] * 1e3, "cell.CELL_CONFIG.riser.mass_kg")
    cams = DEFAULT_CONFIG["info_layout"]["cameras"]
    put("top_w", cams["top"]["size"][0], "episode.DEFAULT_CONFIG.info_layout.cameras.top")
    put("top_h", cams["top"]["size"][1], "episode.DEFAULT_CONFIG.info_layout.cameras.top")
    put("top_fov", cams["top"]["hfov_deg"], "episode.DEFAULT_CONFIG.info_layout.cameras.top")
    put("top_z", cams["top"]["eye"][2], "episode.DEFAULT_CONFIG.info_layout.cameras.top")
    put("top_x", cams["top"]["eye"][0], "episode.DEFAULT_CONFIG.info_layout.cameras.top")
    put("top_y", cams["top"]["eye"][1], "episode.DEFAULT_CONFIG.info_layout.cameras.top")
    put("wr_w", cams["wrist"]["size"][0], "episode.DEFAULT_CONFIG.info_layout.cameras.wrist")
    put("wr_h", cams["wrist"]["size"][1], "episode.DEFAULT_CONFIG.info_layout.cameras.wrist")
    put("wr_fov", cams["wrist"]["hfov_deg"], "episode.DEFAULT_CONFIG.info_layout.cameras.wrist")
    cd = DEFAULT_CONFIG["info_layout"]["camera_draw"]
    put("cam_f_pct", cd["f_rel"] * 100, "episode.DEFAULT_CONFIG.info_layout.camera_draw.f_rel")
    put("cam_c_pct", cd["c_rel"] * 100, "episode.DEFAULT_CONFIG.info_layout.camera_draw.c_rel")
    ph = C.PHOTO_CONFIG
    dc, dfx, dn = ph["depth_common"], ph["depth_fixed"], ph["depth_near"]
    put("depth_step_mm", dc["quantisation_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_common.quantisation_m")
    put("depth_min", dc["min_range_m"], "cameras.PHOTO_CONFIG.depth_common.min_range_m")
    put("depth_max", dc["max_range_m"], "cameras.PHOTO_CONFIG.depth_common.max_range_m")
    put("depth_drop_pct", dc["dropout_rate"] * 100, "cameras.PHOTO_CONFIG.depth_common.dropout_rate")
    put("dt_a_mm", dfx["sigma_a_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_fixed.sigma_a_m")
    put("dt_b_mm", dfx["sigma_b_per_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_fixed.sigma_b_per_m")
    put("dw_a_mm", dn["sigma_a_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_near.sigma_a_m")
    put("dw_b_mm", dn["sigma_b_per_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_near.sigma_b_per_m")
    put("dt_sys_mm", dfx["wiggle_amp_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_fixed.wiggle_amp_m")
    put("bright_pct", C.DEFAULT_INFO_LAYOUT["lights"]["jitter_rel"] * 100, "cameras.DEFAULT_INFO_LAYOUT.lights.jitter_rel")
    put("depth_bits", 16, "the depth PNG's sample depth (episode.get_camera)")
    mt, cp = CELL_STANDARD["mate"], CELL_STANDARD["coupling"]
    put("cap_mm", cp["capture_pos_m"] * 1e3, "kitdata.CELL_STANDARD.coupling.capture_pos_m")
    put("cap_deg", cp["capture_ang_deg"], "kitdata.CELL_STANDARD.coupling.capture_ang_deg")
    put("cap_ax_mm", cp["capture_axial_m"] * 1e3, "kitdata.CELL_STANDARD.coupling.capture_axial_m")
    put("cap_seat_mm", cp["capture_seat_depth_m"] * 1e3, "kitdata.CELL_STANDARD.coupling.capture_seat_depth_m")
    put("tol_mm", mt["tol_pos_mm"], "kitdata.CELL_STANDARD.mate.tol_pos_mm")
    put("tol_deg", mt["tol_ang_deg"], "kitdata.CELL_STANDARD.mate.tol_ang_deg")
    put("tol_ax_mm", mt["axial_tol_mm"], "kitdata.CELL_STANDARD.mate.axial_tol_mm")
    put("bolt_deg", mt["bolt_pitch_deg"], "kitdata.CELL_STANDARD.mate.bolt_pitch_deg")
    put("hold_ticks", cp["hold_ticks"], "kitdata.CELL_STANDARD.coupling.hold_ticks")
    put("rel_mm_s", cp["rel_speed_max_m_s"] * 1e3, "kitdata.CELL_STANDARD.coupling.rel_speed_max_m_s")
    put("rel_deg_s", cp["rest_ang_speed_max_deg_s"], "kitdata.CELL_STANDARD.coupling.rest_ang_speed_max_deg_s")
    ph_ = CELL_STANDARD["power_hold"]
    put("hold_n", ph_["from_base"], "kitdata.CELL_STANDARD.power_hold.from_base")
    put("hold_table", "; ".join("joint %d from the base: kp %s N m/rad, kd %s N m s/rad, at most %s N m" % (i + 1, _f(g[0]), _f(g[1]), _f(g[2]))
                                 for i, g in enumerate(ph_["gains"])), "kitdata.CELL_STANDARD.power_hold.gains")
    sf, dm = DEFAULT_CONFIG["safety"], DEFAULT_CONFIG["damage"]
    tick_s = CELL_CONFIG["timestep"] * CELL_CONFIG["tick_steps"]
    put("safe_n", sf["panda_force_N"], "episode.DEFAULT_CONFIG.safety.panda_force_N")
    put("safe_v", sf["part_speed_m_s"], "episode.DEFAULT_CONFIG.safety.part_speed_m_s")
    put("dmg_n", dm["part_force_N"], "episode.DEFAULT_CONFIG.damage.part_force_N")
    put("dmg_s", dm["ticks"] * tick_s, "episode.DEFAULT_CONFIG.damage.ticks x the tick")
    put("tick_ms", tick_s * 1e3, "cell.CELL_CONFIG.timestep x tick_steps")
    put("sim_cap", BUDGETS["sim_cap_s"], "facility.BUDGETS.sim_cap_s")
    put("frames_cap", BUDGETS["camera_budget_frames"], "facility.BUDGETS.camera_budget_frames")
    put("ticks_max", BUDGETS["max_ticks_per_step"], "facility.BUDGETS.max_ticks_per_step")
    put("ticks_min", WL["n_ticks"][0], "wire.LIMITS.n_ticks")
    put("max_mates", MAX_MATES, "inspection.MAX_MATES")
    put("first_item", "mate.%02d" % 1, "inspection.ITEMS")
    put("last_item", "mate.%02d" % MAX_MATES, "inspection.ITEMS")
    put("stiff_lo", WL["stiffness_scale"][0], "wire.LIMITS.stiffness_scale")
    put("stiff_hi", WL["stiffness_scale"][1], "wire.LIMITS.stiffness_scale")
    put("wall_guard_h", BUDGETS["wall_guard_s"] / 3600.0, "facility.BUDGETS.wall_guard_s / 3600")
    put("internal_in_a_row", INTERNAL_IN_A_ROW, "manual.INTERNAL_IN_A_ROW (the works' facility host)")
    from .jigcheck import JIG_LIMITS as JL
    from .reach import IK_STARTS, PAD_RIG, POSTURE_STARTS, REACH_LIMITS as RL, finger_force_N, moment_limit
    put("jig_pre_mm", JL["pre_m"] * 1e3, "jigcheck.JIG_LIMITS.pre_m")
    put("jig_v_mm", JL["speed_m_s"] * 1e3, "jigcheck.JIG_LIMITS.speed_m_s")
    put("jig_hold_s", JL["hold_s"], "jigcheck.JIG_LIMITS.hold_s")
    put("jig_pen_mm", JL["max_penetration_mm"], "jigcheck.JIG_LIMITS.max_penetration_mm")
    put("jig_pre_contact_mm", JL["pre_contact_m"] * 1e3, "jigcheck.JIG_LIMITS.pre_contact_m (m -> mm)")
    put("jig_follow_mm", JL["follow_m"] * 1e3, "jigcheck.JIG_LIMITS.follow_m (m -> mm)")
    put("jig_follow_deg", JL["follow_deg"], "jigcheck.JIG_LIMITS.follow_deg")
    put("jig_after_s", JL["after_ticks"] * tick_s, "jigcheck.JIG_LIMITS.after_ticks x the tick")
    # the kit's limits and the rests (benchplan.LIMITS)
    put("b10_shoulder_mm", BL["reach_shoulder_max_m"] * 1e3, "benchplan.LIMITS.reach_shoulder_max_m (m -> mm)")
    put("b10_shoulder_z_mm", BL["panda_shoulder_z_m"] * 1e3, "benchplan.LIMITS.panda_shoulder_z_m (m -> mm)")
    put("b10_min_p", BL["min_probability"], "benchplan.LIMITS.min_probability")
    put("b10_rests", BL["max_candidates"], "benchplan.LIMITS.max_candidates")
    put("b10_cradle", BL["cradle_turns"], "benchplan.LIMITS.cradle_turns")
    put("b10_settle_mm", BL["settle_mm"], "benchplan.LIMITS.settle_mm")
    put("b10_settle_deg", BL["settle_deg"], "benchplan.LIMITS.settle_deg")
    put("b10_settle_r_mm", BL["settle_riser_mm"], "benchplan.LIMITS.settle_riser_mm")
    put("b10_settle_r_deg", BL["settle_riser_deg"], "benchplan.LIMITS.settle_riser_deg")
    put("b10_settle_s", BL["settle_s"], "benchplan.LIMITS.settle_s")
    put("b10_cell_s", BL["cell_settle_s"], "benchplan.LIMITS.cell_settle_s")
    put("b10_cell_mm", BL["cell_settle_mm"], "benchplan.LIMITS.cell_settle_mm")
    put("b10_cell_deg", BL["cell_settle_deg"], "benchplan.LIMITS.cell_settle_deg")
    put("b10_centre_lo", BL["reach_annulus_m"][0] + BL["centre_inset_m"], "benchplan.LIMITS.reach_annulus_m + centre_inset_m")
    put("b10_centre_hi", BL["reach_annulus_m"][1] - BL["centre_inset_m"], "benchplan.LIMITS.reach_annulus_m - centre_inset_m")
    # the grasp rule (reach.REACH_LIMITS)
    put("b10_mm", RL["tol_pos_mm"], "reach.REACH_LIMITS.tol_pos_mm")
    put("b10_deg", RL["tol_ang_deg"], "reach.REACH_LIMITS.tol_ang_deg")
    put("b10_tilt", RL["rest_tilt_max_deg"], "reach.REACH_LIMITS.rest_tilt_max_deg")
    put("b10_floor_mm", RL["grip_floor_m"] * 1e3, "reach.REACH_LIMITS.grip_floor_m (m -> mm)")
    put("b10_riser_mm", RL["riser_m"] * 1e3, "reach.REACH_LIMITS.riser_m (m -> mm)")
    put("b10_d_lo_mm", min(RL["depths_m"]) * 1e3, "reach.REACH_LIMITS.depths_m")
    put("b10_d_hi_mm", max(RL["depths_m"]) * 1e3, "reach.REACH_LIMITS.depths_m")
    tu = sorted(set(abs(float(x)) for x in RL["turns_deg"] if float(x) != 0.0))
    put("b10_turns", ", ".join(_f(x) for x in tu[:-1]) + " and " + _f(tu[-1]), "reach.REACH_LIMITS.turns_deg (either way)")
    put("b10_w_lo_mm", BL["grip_width_min_m"] * 1e3, "benchplan.LIMITS.grip_width_min_m")
    put("b10_w_hi_mm", BL["grip_width_max_m"] * 1e3, "benchplan.LIMITS.grip_width_max_m")
    put("b10_spread_mm", RL["width_spread_m"] * 1e3, "reach.REACH_LIMITS.width_spread_m (m -> mm)")
    put("b10_pairs_min", RL["ray_pairs_min"], "reach.REACH_LIMITS.ray_pairs_min")
    put("b10_ray_mm", RL["ray_spacing_m"] * 1e3, "reach.REACH_LIMITS.ray_spacing_m (m -> mm)")
    put("b10_axis_deg", RL["antipodal_axis_deg"], "reach.REACH_LIMITS.antipodal_axis_deg")
    put("b10_turned_deg", RL["antipodal_deg"], "reach.REACH_LIMITS.antipodal_deg")
    put("b10_pref_lo_mm", RL["width_preferred_m"][0] * 1e3, "reach.REACH_LIMITS.width_preferred_m (m -> mm)")
    put("b10_pref_hi_mm", RL["width_preferred_m"][1] * 1e3, "reach.REACH_LIMITS.width_preferred_m (m -> mm)")
    put("b10_ticks", RL["ik_ticks"], "reach.REACH_LIMITS.ik_ticks")
    put("b10_grasps", RL["ik_grasps_max"], "reach.REACH_LIMITS.ik_grasps_max")
    put("b10_starts_all", len(IK_STARTS) + len(POSTURE_STARTS), "reach.IK_STARTS + reach.POSTURE_STARTS")
    put("hold_k_mm", RL["moment_hold_m"] * 1e3, "reach.REACH_LIMITS.moment_hold_m (m -> mm)", 2)
    put("hold_margin", RL["moment_margin"], "reach.REACH_LIMITS.moment_margin")
    put("turn_samples", RL["turn_samples"], "reach.REACH_LIMITS.turn_samples")
    from .cell import CELL_CONFIG as _CC
    put("grip_fmax", _CC["gripper"]["max_force_N"] / 2.0, "cell.CELL_CONFIG.gripper.max_force_N / 2")
    put("unit_kg", 1, "a unit of 1 kg (the example)")
    for i, wmm in enumerate((22, 30, 50, 70)):
        put("ff_w%d" % (i + 1), wmm, "example seat widths (mm)")
        put("ff_f%d" % (i + 1), finger_force_N(wmm / 1000.0), "reach.finger_force_N", 1)
        put("ff_d%d" % (i + 1), 1e3 * moment_limit(wmm / 1000.0) / (1.0 * G_EX), "reach.moment_limit / (1 kg x 9.81 m/s2) (m -> mm)", 1)
    put("b10_hand_mm", -RL["hand_clear_mm"], "reach.REACH_LIMITS.hand_clear_mm (negated: at most this deep)")
    if not (RL["hand_clear_mm"] <= 0 and RL["hand_robot_clear_mm"] <= 0):
        raise ValueError("the manual prints the hand's clearances as depths it may reach: they are not positive")
    put("b10_hand_robot_mm", -RL["hand_robot_clear_mm"], "reach.REACH_LIMITS.hand_robot_clear_mm (negated: at most this deep)")
    put("b10_arm_mm", RL["arm_clear_mm"], "reach.REACH_LIMITS.arm_clear_mm")
    put("b10_standoff_mm", RL["standoff_m"] * 1e3, "reach.REACH_LIMITS.standoff_m (m -> mm)")
    cpl = CELL_STANDARD["coupling"]
    put("b10_ho_flange_mm", (cpl["capture_axial_m"] - RL["handover_margin_m"]) * 1e3, "kitdata coupling.capture_axial_m - reach handover_margin_m")
    put("b10_ho_seat_mm", (cpl["capture_seat_depth_m"] - RL["handover_margin_m"]) * 1e3, "kitdata coupling.capture_seat_depth_m - reach handover_margin_m")
    # the notes (reach.REACH_LIMITS)
    put("seat_grid", 3, "reach.seat_flatness (a 3 x 3 grid of ray pairs)")
    put("seat_ray_along_mm", RL["seat_ray_along_m"] * 1e3, "reach.REACH_LIMITS.seat_ray_along_m (m -> mm)")
    put("seat_ray_across_mm", RL["seat_ray_across_m"] * 1e3, "reach.REACH_LIMITS.seat_ray_across_m (m -> mm)")
    put("seat_patch_x_mm", RL["seat_patch_across_m"] * 1e3, "reach.REACH_LIMITS.seat_patch_across_m (m -> mm)")
    put("seat_patch_z_mm", RL["seat_patch_along_m"] * 1e3, "reach.REACH_LIMITS.seat_patch_along_m (m -> mm)")
    put("seat_flat_mm", RL["seat_flat_mm"], "reach.REACH_LIMITS.seat_flat_mm")
    put("seat_face_deg", RL["seat_face_deg"], "reach.REACH_LIMITS.seat_face_deg")
    put("seat_spread_mm", RL["seat_width_spread_mm"], "reach.REACH_LIMITS.seat_width_spread_mm")
    put("turn_k_mm", RL["turn_hold_m"] * 1e3, "reach.REACH_LIMITS.turn_hold_m (m -> mm)", 2)
    put("note_mu", RL["pad_mu"], "reach.REACH_LIMITS.pad_mu")
    put("open_side_mm", RL["hand_open_side_m"] * 1e3, "reach.REACH_LIMITS.hand_open_side_m (m -> mm)")
    put("grip_open_mm2", BL["grip_open_m"] * 1e3, "benchplan.LIMITS.grip_open_m (m -> mm)")
    put("fix_play_mm", RL["fixture_play_m"] * 1e3, "reach.REACH_LIMITS.fixture_play_m (m -> mm)")
    put("retreat_mm", RL["retreat_back_m"] * 1e3, "reach.REACH_LIMITS.retreat_back_m (m -> mm)")
    put("notes_cap_mm", RL["notes_room_cap_mm"], "reach.REACH_LIMITS.notes_room_cap_mm")
    put("notes_work", RL["notes_unit_work"], "reach.REACH_LIMITS.notes_unit_work")
    put("work_clear", RL["clearance_work"], "reach.REACH_LIMITS.clearance_work")
    put("work_pair", RL["pair_work"], "reach.REACH_LIMITS.pair_work")
    # the pad rig (reach.PAD_RIG): the moves that ended at their goal
    for k, nd in (("mass_kg", 1), ("block_across_mm", 0), ("block_height_mm", 0), ("in_front_m", 2), ("lift_m", 2), ("carry_m", 2), ("step_deg", 0),
                  ("carry_turn_deg", 1), ("carry_shift_mm", 1), ("turn_at_zero_moment_deg", 1), ("shift_at_zero_moment_mm", 1), ("back_turn_deg", 1),
                  ("back_shift_mm", 1), ("narrow_seat_mm", 0), ("pad_patch_mm", 0), ("turn_across_off_goal_mm", 0), ("turn_approach_off_goal_mm", 0)):
        put("rig_" + k, PAD_RIG[k], "reach.PAD_RIG." + k, max(nd, 1))
    for i, k in enumerate(("lo", "mid", "hi")):
        put("rig_w_%s" % k, PAD_RIG["widths_mm"][i], "reach.PAD_RIG.widths_mm")
        put("rig_f_%s" % k, PAD_RIG["finger_force_N"][i], "reach.PAD_RIG.finger_force_N", 1)
        put("rig_lift_%s" % k, ("at least " if PAD_RIG["lower_bound_from_the_lift"][i] else "") + _f(PAD_RIG["held_from_the_lift_Nm"][i], 2),
            "reach.PAD_RIG.held_from_the_lift_Nm (and lower_bound_from_the_lift)")
        put("rig_turn_%s" % k, PAD_RIG["held_when_turned_on_Nm"][i], "reach.PAD_RIG.held_when_turned_on_Nm", 2)
    from .reach import UNITS_SEEN as US
    put("seen_units", US["units"], "reach.UNITS_SEEN.units")
    put("seen_designs", US["designs"], "reach.UNITS_SEEN.designs")
    put("seen_kg_lo", US["mass_kg"][0], "reach.UNITS_SEEN.mass_kg", 2)
    put("seen_kg_hi", US["mass_kg"][1], "reach.UNITS_SEEN.mass_kg", 2)
    put("seen_seat_lo", US["seat_mm"][0], "reach.UNITS_SEEN.seat_mm")
    put("seen_seat_hi", US["seat_mm"][1], "reach.UNITS_SEEN.seat_mm")
    put("seen_placements", US["placements"], "reach.UNITS_SEEN.placements")
    put("seen_turn_lo", US["turned_deg"][0], "reach.UNITS_SEEN.turned_deg", 1)
    put("seen_turn_hi", US["turned_deg"][1], "reach.UNITS_SEEN.turned_deg", 1)
    put("seen_moved", US["moved_mm_max"], "reach.UNITS_SEEN.moved_mm_max", 1)
    put("seen_turned_10", US["turned_10"], "reach.UNITS_SEEN.turned_10")
    put("seen_t10_lo", US["turned_10_deg"][0], "reach.UNITS_SEEN.turned_10_deg", 1)
    put("seen_t10_hi", US["turned_10_deg"][1], "reach.UNITS_SEEN.turned_10_deg", 1)
    put("seen_t10_n_lo", US["turned_10_link_N"][0], "reach.UNITS_SEEN.turned_10_link_N")
    put("seen_t10_n_hi", US["turned_10_link_N"][1], "reach.UNITS_SEEN.turned_10_link_N")
    put("seen_recorded", US["contacts_recorded"], "reach.UNITS_SEEN.contacts_recorded")
    put("seen_contacts", US["contacts_seen"], "reach.UNITS_SEEN.contacts_seen")
    put("seen_c_lo", US["contact_N"][0], "reach.UNITS_SEEN.contact_N")
    put("seen_c_hi", US["contact_N"][1], "reach.UNITS_SEEN.contact_N")
    put("seen_across", US["across_deg_max"], "reach.UNITS_SEEN.across_deg_max", 1)
    put("seen_back_across", US["back_across_deg_max"], "reach.UNITS_SEEN.back_across_deg_max", 1)
    from .reach import ARM_MET_SEEN as AM
    put("met_far_mm", AM["far_mm"], "reach.ARM_MET_SEEN.far_mm")
    put("met_link", 5, "the Panda's link 5 (panda.xml)")
    put("met_runs", AM["runs"], "reach.ARM_MET_SEEN.runs")
    put("met_moved", AM["moved"], "reach.ARM_MET_SEEN.moved")
    put("met_n", AM["link5_N"], "reach.ARM_MET_SEEN.link5_N")
    put("met_peak", AM["link5_peak_N"], "reach.ARM_MET_SEEN.link5_peak_N")
    put("met_sink_mm", AM["sink_mm"], "reach.ARM_MET_SEEN.sink_mm")
    put("met_bench_n", AM["bench_N"], "reach.ARM_MET_SEEN.bench_N")
    put("met_br_probes", AM["bracket_probes"], "reach.ARM_MET_SEEN.bracket_probes")
    put("met_br_met", AM["bracket_met"], "reach.ARM_MET_SEEN.bracket_met")
    put("met_br_n", AM["bracket_link5_N_max"], "reach.ARM_MET_SEEN.bracket_link5_N_max")
    for i, k in enumerate(("lo", "mid")):
        put("rig_steps_%s" % k, PAD_RIG["held_when_turned_on_in_steps_Nm"][i], "reach.PAD_RIG.held_when_turned_on_in_steps_Nm", 2)
    from .episode import WATCH_RECORD_S
    put("watch_s", WATCH_RECORD_S, "episode.WATCH_RECORD_S")
    # the tool point's command, the given model, the fixture's draw
    put("range_margin", CT.RANGE_MARGIN, "controller.RANGE_MARGIN")
    put("fix_diag_mm", DEFAULT_CONFIG["fixture_jitter_m"] * 1e3 * 2 ** 0.5, "episode.DEFAULT_CONFIG.fixture_jitter_m x the square root of 2", 1)
    # the bench as laid out (layout.jitter_layout's defaults; the cell's geom defaults; the settle)
    import inspect as _inspect
    from .episode import SETTLE_S
    from .layout import GRID_M, jitter_layout
    jl = _inspect.signature(jitter_layout).parameters
    put("lay_tries", jl["tries"].default, "layout.jitter_layout(tries)")
    put("lay_margin_mm", jl["margin_m"].default * 1e3, "layout.jitter_layout(margin_m) (m -> mm)")
    put("lay_grid_mm", GRID_M * 1e3, "layout.GRID_M (m -> mm)")
    put("settle_s", SETTLE_S, "episode.SETTLE_S")
    put("mu_all", CELL_CONFIG["bench"]["friction"], "cell.CELL_CONFIG.bench.friction (every geom's default sliding friction)")
    put("tors_all_mm", CELL_CONFIG["geom_defaults"]["friction"][1] * 1e3, "cell.CELL_CONFIG.geom_defaults.friction[1] (m -> mm)")
    put("lost_mm", -DEFAULT_CONFIG["lost_z_m"] * 1e3, "episode.DEFAULT_CONFIG.lost_z_m (negated, m -> mm)")
    put("drop_v", DEFAULT_CONFIG["drop"]["speed_m_s"], "episode.DEFAULT_CONFIG.drop.speed_m_s")
    put("drop_s", DEFAULT_CONFIG["drop"]["watch_ticks"] * tick_s, "episode.DEFAULT_CONFIG.drop.watch_ticks x the tick")
    # the rotors' index mark (cell.MARK_DRAW)
    from .cell import MARK_DRAW as MK
    put("mark_in_pct", (MK["centre_r"] - MK["length_r"] / 2) * 100, "cell.MARK_DRAW centre_r - length_r / 2", 1)
    put("mark_out_pct", (MK["centre_r"] + MK["length_r"] / 2) * 100, "cell.MARK_DRAW centre_r + length_r / 2", 1)
    put("mark_w_mm", MK["width_m"] * 1e3, "cell.MARK_DRAW.width_m (m -> mm)")
    put("mark_t_mm", MK["thickness_m"] * 1e3, "cell.MARK_DRAW.thickness_m (m -> mm)")
    # the hold of a captured unit (kitdata.CELL_STANDARD.coupling)
    put("soft_tc_ms", cp["soft_solref"][0] * 1e3, "kitdata.CELL_STANDARD.coupling.soft_solref[0] (s -> ms)")
    put("rel_factor", cp["release_factor"], "kitdata.CELL_STANDARD.coupling.release_factor")
    # the depth sensor's fixed errors per camera unit (cameras.PHOTO_CONFIG; view.render.spec.DepthSensorSpec defaults)
    from .view.render.spec import DepthSensorSpec as DS
    put("dt_fp_a_mm", dfx["fixed_pattern_a_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_fixed.fixed_pattern_a_m")
    put("dt_fp_b_mm", dfx["fixed_pattern_b_per_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_fixed.fixed_pattern_b_per_m")
    put("dt_fp_bench_mm", (dfx["fixed_pattern_a_m"] + dfx["fixed_pattern_b_per_m"] * cams["top"]["eye"][2] ** 2) * 1e3,
        "cameras.PHOTO_CONFIG.depth_fixed.fixed_pattern_a_m + fixed_pattern_b_per_m x the top camera's height squared", 1)
    put("dt_pix_mm", dfx["pixel_offset_sigma_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_fixed.pixel_offset_sigma_m")
    put("dw_fp_a_mm", dn["fixed_pattern_a_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_near.fixed_pattern_a_m")
    put("dw_fp_b_mm", dn["fixed_pattern_b_per_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_near.fixed_pattern_b_per_m")
    put("dw_pix_mm", dn["pixel_offset_sigma_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_near.pixel_offset_sigma_m")
    put("dw_sys_mm", dn["wiggle_amp_m"] * 1e3, "cameras.PHOTO_CONFIG.depth_near.wiggle_amp_m")
    put("wiggle_period", DS.__dataclass_fields__["wiggle_period_m"].default, "view.render.spec.DepthSensorSpec.wiggle_period_m")
    put("fp_cell_px", DS.__dataclass_fields__["fixed_pattern_cell_px"].default, "view.render.spec.DepthSensorSpec.fixed_pattern_cell_px")
    # the gripper's law at the pad rig's widths (reach.finger_force_N)
    for i, k in enumerate(("lo", "mid", "hi")):
        put("rig_law_%s" % k, finger_force_N(PAD_RIG["widths_mm"][i] / 1000.0), "reach.finger_force_N at reach.PAD_RIG.widths_mm", 1)
    # a practice report's lists (practice.LIST_MAX)
    from .practice import LIST_MAX
    put("list_max", LIST_MAX, "practice.LIST_MAX")
    return b


TEMPLATE_MANUAL = """# The works' assembly cell

The cell builds your robot from the kit the works made of your released design (`kit.json` and its files, delivered
when your design release passed). Two Panda arms do the work; you drive them through the cell's socket
`cell.sock` (its calls: `given/assembly/api.md`). Nothing reports a fastening while you work a graded kit: at `finish`
the works inspect the robot. The practice cell (`practice.sock`: the same calls, and `inspect()`) runs your released
design on the same code without costing a kit (the section "Practice" below).

## Frame, bench, robots

* **Cell frame**: origin at the centre of the bench top, z up. The bench top ({bench_x} x {bench_y} m, x -{bench_hx}..{bench_hx},
  y -{bench_hy}..{bench_hy}, oak) is z = {zero}, {bench_above_floor} m above the hall floor.
* **Robots**: two {panda_dof}-joint Panda arms (their model: `given/assembly/panda/`), bolted to surveyed datums (exact):
  * `left`: base at ({pl_x}, {pl_y}, {pl_z}) m, turned {pl_yaw} deg about z; joint names `{pl_prefix}/joint{first_joint}..{panda_dof}`;
    it builds the left arm of your robot;
  * `right`: base at ({pr_x}, {pr_y}, {pr_z}) m, turned {pr_yaw} deg about z; joint names `{pr_prefix}/joint{first_joint}..{panda_dof}`;
    it builds the right arm.
  A turn about z by a positive angle is counter-clockwise seen from above (the right-hand rule about +z): the `left`
  base's x axis points along (cos {pl_yaw} deg, sin {pl_yaw} deg) of the cell's x and y. Either Panda may help the other; they
  collide with each other like with anything else. Home postures and joint ranges are in `describe()`, which answers
  once a run is started (before `start` it is refused `not_started`); a practice run's `describe()` (`practice.sock`;
  a practice run costs no kit) gives the same robots, postures and ranges.
* **The given model** (`given/assembly/panda/panda.xml`) is the cell's Panda for its kinematics, its link and collision
  shapes, its joint ranges and its seven arm servos (`actuator1` .. `actuator7`, their gains as given). Its gripper
  actuator (`actuator8`) and its pads' friction are not the cell's: the cell drives the fingers by its own law and gives
  the pads its own friction ("Grippers" below), so a grasp rehearsed with the given model's gripper is not the cell's.
  The cell compensates the Pandas' own weight.
* **Tool point** `tcp`: `tcp_pos` and `tcp_quat` of `get_state` are the pose of the point {tcp_m} m along the z axis of the
  body `hand` of the given model from that body's origin, with the axes of `hand`: z the approach (from the hand towards
  the fingertips), y the line along which the fingers close, x = y x z. `q`, `dq`, `cmd_q`, `gripper_width`, `tcp_pos`
  and `tcp_quat` are exact (no noise, no bias); only `wrench` carries an error (below).
* **Motion**: `cmd_q` of `get_state` is the commanded position: the joint angles the arm's servos drive the joints to.
  A target farther than one tick's reach is approached over the ticks: in joint mode each joint's `cmd_q` moves towards
  its target by at most {joint_rate} rad/s, each joint by itself (the joints do not arrive together), within the joint's range
  less {range_margin} rad; in Cartesian mode the tool point's command moves towards its target pose at most {cart_v} m/s and {cart_w} rad/s
  (joint speeds within {joint_rate} rad/s, joint ranges respected); it takes up that speed at once and slows down over the last
  part of the move. `stiffness_scale` ({stiff_lo} to {stiff_hi}; {stiff_hi} keeps the given gains) multiplies both gains of the seven
  arm servos (kp and kv of the given model's `actuator1` .. `actuator7`): a relative scale, no gain of its own.
* **Grippers**: parallel jaw, {zero} to {grip_open_mm} mm, rubber pads (the main pad of a finger {pad_w_mm} x {pad_h_mm} mm) with friction:
  sliding {pad_mu}, torsional {pad_torsion_mm} mm x the normal force; grip force {grip_kp} N/m x squeeze
  / {grip_div} per finger (at most {grip_finger_n} N per finger), the squeeze being the object's width less the target width; the opening
  moves at most {grip_rate} m/s.
  Every `command` that carries a `width` starts the opening's command again from the fingers' present opening
  (`gripper_width` of `get_state`), whatever its target was before; from there it moves towards the new width at that
  rate, and the squeeze is counted from that moving command. So a hand that holds a unit and is sent a width again, even
  the same width, grips the unit with almost no squeeze at first, and its grip builds up again over the ticks. A
  `command` without `width` leaves the opening's command as it was.
* **Force / torque sensors** at the origin of each Panda's `hand`, in the hand's axes: noise about {ft_f} N / {ft_t} N m rms per
  reading, an unknown bias up to about {ft_bf} N / {ft_bt} N m that differs between runs; they read the hand's own weight.

## The base unit in the fixture

The kit's base unit (the one unit of `kit.json` "units" with `free` false) stands in the cell's fixture on the bench:
the robot frame R of your design (the frame of the design poses in `kit.json`) turned {fix_yaw} deg about the vertical, so
that R's x and y lie along the cell's -x and -y (the robot faces the two Pandas). R's origin stands at (x_f, y_f, h) in the
cell's frame, h = `arm_mount.frame_above_bench_m` of your `kit.json`; nominally x_f = y_f = {zero}. Each run x_f and y_f are drawn
each by itself, evenly within {fix_jit_mm} mm of {zero} (so up to about {fix_diag_mm} mm off along a diagonal); the fixture is never
turned.

## Datum boards (the works' survey; exact)

Checkerboards printed on rigid plates. On a board of C x R squares of side s the inner corner (i, j), i = {one} .. C - {one},
j = {one} .. R - {one}, sits at ((i - C / {two}) s, (R / {two} - j) s) in the board's own frame
(x along the C squares, y along the R squares, z out of the printed face); corner ({one}, {one}) is the inner corner nearest the
board's (-x, +y) corner, and the square at that corner is black. Positions and axes below are in the cell's frame.

| board | squares | where (exact) |
|---|---|---|
| bench board | {bb_c} x {bb_r} of {bb_s} mm ({bb_t} mm plate, {bb_m} mm margin) | flat on the bench, centred at ({bb_x}, {bb_y}) m, its x axis turned {bb_yaw} deg about z from the cell's x: its x along the cell's +y, its y along the cell's -x |
| fixture board | {fb_c} x {fb_r} of {fb_s} mm ({fb_t} mm plate, {fb_m} mm margin) | flat on the bench behind the robot standing in the fixture (on the cell's +x side, away from the two Pandas): its centre {fb_off_mm} mm beyond the cell's +x edge of the collision pieces of the whole robot at its design pose in the fixture, {fb_side_mm} mm from the fixture's y towards the cell's +y; it moves with the fixture; its x axis along the cell's +y, its y along the cell's -x |
| hand plates | {hp_c} x {hp_r} of {hp_s} mm ({hp_t} mm plate, {hp_m} mm margin), one on each Panda hand | on the hand's -x face, printed face facing -x: the centre of its back at ({hp_x}, {hp_y}, {hp_z}) m in the hand frame, its x axis along the hand's y; mounting tolerance about {hp_jit_mm} mm / {hp_jit_deg} deg |

The fixture board lies further towards the cell's +y than the bench board: the two plates never overlap, whatever the
design and in every run. The boards are drawn only: no collision, no mass. A unit, the base unit or the robot standing in
the fixture can hide a part of the bench board or of the fixture board from a camera; seen from the top camera a robot
standing in the fixture can hide the whole fixture board, which a hand camera above it still sees. How near above it each
Panda can bring its hand camera depends on the design; one of the two may see it from farther away only: the `right` Panda
stands nearer to it. At a run's start, with the base unit alone in the fixture, the top camera may still see it.

## The units on the bench

* Every loose unit of the kit rests on the bench in a stable orientation that the works chose for it (a rest that stays
  put and leaves a pair of faces a gripper can hold), within reach of the Panda of its side (a unit's side is the arm that its root body
  belongs to, else that of the mate that brings it; a unit of neither arm has no side), off the Pandas' bases, the
  robot's footprint and the datum boards (a unit can lie on a part of the bench board's white margin, on none of its
  squares, and never on the fixture board). The works choose each unit's rest (the way it lies) and its bench place (where it lies) once
  for the release: every kit and every practice kit of the release lays its units out in these rests around these bench
  places, each run by a draw of its own: places differ by up to about {lay_xy_mm} mm and turns about the vertical by up to about {lay_yaw} deg,
  the footprints apart (below). A unit weighs at most {unit_mass_max} kg.
* **The layout's draw**: each unit, with its riser, is moved from its bench place by a point drawn evenly within a disc of the radius above
  and turned about the vertical within the turn above; these amounts are the largest: a draw in which two footprints would
  meet is drawn again, and so is one in which a footprint enters a box that the plan keeps free (the Pandas' bases, the robot,
  the boards) or leaves the bench's margin. After a series of failed draws the draw goes on with half the amounts (halved
  again after each further series), and after {lay_tries} failed draws every unit lies at its bench place unmoved. A footprint is the outline of a unit's collision pieces seen from above with its riser's
  blocks, on a {lay_grid_mm} mm grid; each footprint grown by {lay_gap_mm} mm meets no other grown footprint, and every footprint stays
  {lay_margin_mm} mm inside the bench's edge. Before a run's time starts the bench settles for {settle_s} s with the Pandas folded back;
  `get_state` then reads `sim_time` {zero}.
* **Risers**: a unit whose rest is lower than {riser_below_mm} mm lies across a riser under its ends, so that a finger reaches
  under its edges; a unit none of whose rests leaves a pair of faces to grip may stand on its rim on one (a cradle). A riser is two aluminium blocks
  ({riser_x_mm} x {riser_y_mm} x {riser_z_mm} mm, {riser_g} g each) joined rigidly into one free body: pushed, it moves as one piece. For the
  safety rules a riser counts as a unit (a Panda link pressing on it, a unit pressed on it, it pressed on the bench); its
  speed is not watched, and it is never counted lost or dropped.
* **Friction**: every surface but the pads has sliding friction {mu_all} and torsional friction {tors_all_mm} mm x the normal force: a unit
  on the bench, on a riser or on another unit; where a pad touches, the pads' friction holds.
* **Rotors, joints, bearings** start every run at their design angles (those of the design poses in `kit.json`):
  * a module's rotor (its output flange: the body of `kit.json` "bodies" that has a `disc`) turns on an unpowered hinge
    against the module's friction (`kit.json` "joints": "hinge") with no range until a unit is fastened onto it; it
    turns only when something presses on its own collision pieces (`kit.json` "bodies": its "collision"; the disc is
    drawn only), and a rotor without collision pieces (as the works compile every rotor) is touched by nothing: it stays
    at its angle against the module's friction until a unit is fastened onto it (the unit being mated onto it does not
    collide with it, and the capture leaves the rotation about the axis free); once a unit is fastened onto it, the
    joint turns within its design range (`kit.json` "joints": "range") in the design's own angles (the joint's angle
    read from its two links, as in the design poses; the range widened to hold the angle it was fastened at if that
    lies outside it) and the rotor turns with that unit;
  * a joint whose two links come in one unit turns against its friction within its design range;
  * a plate on a bearing (`kit.json` "bearings") has no range: only contact stops it.
* **The index mark**: the disc of every rotor carries a yellow tick on its face, along a radius from {mark_in_pct} % to {mark_out_pct} %
  of the disc's radius out from its centre, {mark_w_mm} mm wide and {mark_t_mm} mm thick, at the body's `mark_deg` about the disc's normal from
  the disc's x axis (the body's z axis crossed with the disc's normal; for a disc that faces along the body's z, the normal
  crossed with the body's x axis). Only a rotor's disc carries a mark: the body bolted onto a rotor carries none, whichever
  of the two is the mate's `carrier` and which its `part` in `kit.json` (a mate's part is the rotor when the module sits in
  the moved unit).
* **What they look like in the cameras**: `alu` a light grey metal, `steel` a darker grey metal, `dark` near black and not
  metallic; a rotor's disc a grey metal, its mark matte yellow; the risers' blocks aluminium.

## Cameras

| name | type | resolution | nominal horizontal field of view | mount (approximate, not surveyed) |
|---|---|---|---|---|
| `top` | RGB-D | {top_w} x {top_h} | about {top_fov} deg | overhead, roughly {top_z} m above the bench near ({top_x}, {top_y}) m, looking straight down at the whole bench |
| `wrist_left`, `wrist_right` | RGB-D | {wr_w} x {wr_h} | about {wr_fov} deg | on the left / right Panda's hand, a few centimetres off the flange axis, tilted towards the fingertips |

The cameras are NOT calibrated: optics with radial and tangential distortion; focal length and principal point off
their nominal values by up to about {cam_f_pct} % and {cam_c_pct} %; mounts known only as described; units swapped and
re-mounted between runs. Their conventions:
* A camera's optical frame has z along the optical axis into the scene, x to the right of the image and y down the image.
  The top camera's image has its x along the cell's +x and its y along the cell's -y (the top of the image towards +y), up to
  its mount's error. A hand camera's image has its x along the hand's y (the line along which the fingers close).
* The nominal field of view is measured across the image's width: the nominal focal length in pixels is the width / ({two} tan
  (field of view / {two})). The two focal lengths (along x and along y) are drawn each by itself, and so is the principal
  point. The distortion follows the Brown-Conrady model with two radial terms (`k1`, `k2`) and two tangential terms (`p1`, `p2`).
* Depth is registered to the colour pixels as distorted: the depth image has the colour image's pixels and its distortion.
* A frame shows the cell at the current simulated time. One call costs one of the run's camera frames, with or without
  depth, when it was rendered (a frame the cell failed to render costs nothing).

Depth runs along the optical axis, in {depth_step_mm} mm steps, range {depth_min} to {depth_max} m; there is no reading on depth edges
and on about {depth_drop_pct} % of the pixels, drawn anew in every frame. Its error, z the depth in m:
* new in every frame, independent from pixel to pixel: a normal error of standard deviation {dt_a_mm} mm + {dt_b_mm} mm per square
  metre x z squared for the top camera, {dw_a_mm} mm + {dw_b_mm} mm per square metre x z squared for the wrist cameras;
* kept by a camera unit for the whole run: a smooth field over the image, varying over about {fp_cell_px} pixels, of standard
  deviation {dt_fp_a_mm} mm + {dt_fp_b_mm} mm per square metre x z squared for the top camera (about {dt_fp_bench_mm} mm at the bench) and {dw_fp_a_mm} mm + {dw_fp_b_mm} mm per
  square metre x z squared for the wrist cameras; a ripple with the range of {dt_sys_mm} mm (top) and {dw_sys_mm} mm (wrist) amplitude and a
  period of {wiggle_period} m; a fixed offset of each pixel of standard deviation {dt_pix_mm} mm (top) and {dw_pix_mm} mm (wrist).
  Averaging frames removes only the first part.
The hall's brightness varies by up to about {bright_pct} % between runs; each camera unit has its own slight colour response;
image noise is new in every frame.

## Fastening, joints, collisions

* **On its feature** (the capture): a mate's unit comes within these limits of its home, its design pose on its carrier
  (`kit.json` "mates"): a flange: the two mate frames' axes within {cap_deg} deg, the axis lines within {cap_mm} mm of each other
  (across its feature: on the module's axis within {cap_mm} mm), the faces within {cap_ax_mm} mm along the axis; a seat: within {cap_deg} deg
  of its design orientation, within {cap_mm} mm across the mate's insertion direction (`insertion_in_carrier`; across its
  feature), and along it from at most {cap_seat_mm} mm short of home to {cap_mm} mm beyond it. The unit is then held there by the cell,
  its rotation about a flange's axis left free: while the unit is held and not yet fastened nothing but the hand (and
  the module's friction on the rotor) resists that turn where the mate's two bodies do not collide, so a unit let go
  before it has fastened can turn about the axis under its own weight. The hold PULLS the unit to its place (it does not keep it where it was
  caught): a seat to its home, a flange onto the axis and against the face; it acts as a critically damped spring that
  closes the gap in about {soft_tc_ms} ms, a soft hold that a Panda can still push against. The cell lets the unit go again
  when it leaves {rel_factor} times the capture's limits. A mate that lists `co_welds` is held only while each co-weld's part is
  within the capture's limits of its own design pose as well, and those parts are held with it.
* **Fastened**: when the unit rests within its tolerance ({tol_mm} mm / {tol_deg} deg; a flange's faces within {tol_ax_mm} mm along
  the axis; every co-weld's part within the same tolerance) for {hold_ticks} consecutive ticks, moving slower than {rel_mm_s} mm/s and turning
  slower than {rel_deg_s} deg/s relative to its carrier (it may still be held). A flange fastens only within {tol_deg} deg of a bolt
  position (one every {bolt_deg} deg of its rotation about the axis), never from anywhere between: between two bolt positions it
  stays held and does not fasten. The rotation is the turn of the part's mate frame (`frame_in_part`) about the z axis
  of the carrier's mate frame (`frame_in_carrier`), from that frame's x axis; the design bolt position is the multiple of
  `bolt_pitch_deg` nearest to the mate's `design_clock_deg` (`T_part_in_carrier` is read for a seat only). A flange
  fastened at another bolt position stays fastened for the rest of the run but counts as not mounted: the practice
  cell's report calls it `fastened_off_position`, the inspection fails its mate. A fastened unit stays where it was
  fastened and cannot be mounted again; units fastened together move as one body.
* **Order**: only `requires` is enforced: a mate is judged by its unit's pose against its carrier's whenever its
  prerequisites are fastened at their design positions, wherever the carrier is (on the robot, or still on the bench or
  a riser: a sub-assembly can be built off the robot); a mate whose prerequisites are not all fastened at their design
  positions is never captured or held, and a prerequisite fastened at another bolt position keeps its dependants from being held for
  the rest of the run. The kit's "order" only numbers the inspection's items; a mate's `weight` changes nothing of the
  inspection, which needs every mate.
* **Joints while the robot is built**: the first {hold_n} joints of each arm counted from the base hold the angle they
  were fastened at under power ({hold_table}); the others are unpowered and back-drive against their friction
  (`kit.json` "joints").
* **Collisions**: every unit collides as its convex pieces (the kit's collision meshes); its looks are drawn only.
  Contacts are off only between the two bodies of a mate whose `exclude_pair` (`kit.json` "mates") is true or absent,
  and the pairs the kit lists inside one unit (`extra_excludes`). A mate whose `exclude_pair` is false (every seat, as
  the works compile a seat) keeps its two bodies colliding like any two units: until it is fastened, a unit pressed
  onto its carrier counts under the safety rule below. The risers are boxes, the bench top a box, the Pandas their
  model's collision shapes.
* **Safety**, one rule, watched at every tick; a safety event is any of:
  * a Panda link pressing more than {safe_n} N in one contact on the bench, the fixture, the base unit, a unit, a riser
    or the other Panda. A Panda link is every collision shape of a Panda but its pads. Only the fingertip pads (the box shapes of
    each finger in the given Panda model, `fingertip_pad_collision_1` .. `fingertip_pad_collision_5`; the main one
    {pad_w_mm} x {pad_h_mm} mm on its face) may press on a unit, the unit the same hand holds included, with any force; every other
    surface of a finger counts as a Panda link. A link's touch at or below {safe_n} N is no event;
  * a unit faster than {safe_v} m/s;
  * a unit or a riser pressed on the bench, the fixture, another unit or a riser with more than {dmg_n} N in all for {dmg_s} s
    on end (two units fastened together at their interface do not press on each other).
  A link that rests on anything above the limit is a safety event for as long as it rests there (recorded once per pair
  and {watch_s} s); a Panda left leaning on the robot after a failed attempt keeps producing them. No safety event ends a
  run: one event scraps a graded kit at the inspection.

## What the cell's hand holds (measured in the cell)

These are measurements, each under the conditions given with it; none is a promise for another unit, seat or move,
and none of it is judged by the design review.
The cell's pad rig: a block of {rig_mass_kg} kg, {rig_block_across_mm} mm across and {rig_block_height_mm} mm high, held at its centre by the
left Panda {rig_in_front_m} m in front of its base, the hand pointing down, the fingers closed with the target width {zero}; each
move one Cartesian target at the controller's speed limits. Only the moves that ended at their goal with no joint at its
range limit are read (the pose the controller commanded at the end; the hand's measured pose was not compared with it): the
lift ({rig_lift_m} m), the carry ({rig_carry_m} m) and a quarter turn about the closing line and back.

* **The moment there from the lift on** (the centre of mass moved off the closing line square to the approach): on flat
  faces {rig_w_lo}, {rig_w_mid} and {rig_w_hi} mm apart ({rig_f_lo}, {rig_f_mid} and {rig_f_hi} N per finger as the rig measured them at the
  pads; the gripper's law gives {rig_law_lo}, {rig_law_mid} and {rig_law_hi} N at those widths) the block stayed put in those moves up
  to {rig_lift_lo}, {rig_lift_mid} and {rig_lift_hi} N m of the weight's moment about the closing line ("at least": the largest moment the
  rig tried).
* **The moment brought on by the turn** (the centre of mass moved off the line along the approach, the quarter turn about
  the closing line at the controller's full rate): up to {rig_turn_lo}, {rig_turn_mid} and {rig_turn_hi} N m; the same turn in {rig_step_deg} deg
  steps: {rig_steps_lo} and {rig_steps_mid} N m on the {rig_w_lo} and {rig_w_mid} mm faces.
* **The centre of mass on the closing line**: after the lift and the carry the block was turned in the hand by up to about
  {rig_carry_turn_deg} deg and moved up to about {rig_carry_shift_mm} mm; after the quarter turn about the closing line by about
  {rig_turn_at_zero_moment_deg} deg and {rig_shift_at_zero_moment_mm} mm (the weight acting in the pads' plane); after the turn back about
  {rig_back_turn_deg} deg and {rig_back_shift_mm} mm remained.
* A face narrower than the pads' patch ({rig_narrow_seat_mm} mm against {rig_pad_patch_mm} mm), or pads closing on two edges instead of two
  faces, let the block leave the hand in those moves with its centre of mass on the closing line.
* **Units in place of the block** ({seen_units} units of {seen_designs} released designs, {seen_kg_lo} to {seen_kg_hi} kg, on seats {seen_seat_lo} to
  {seen_seat_hi} mm wide that the cell found; {seen_placements} placements of the hand on them, one run each; the same posture and moves;
  the ends of the moves were not recorded in these runs): over the lift, the carry and the quarter turn about the
  closing line and back the units turned by {seen_turn_lo} to {seen_turn_hi} deg and moved up to {seen_moved} mm in the hand; in
  {seen_turned_10} placements they turned by {seen_t10_lo} to {seen_t10_hi} deg, in each with the palm or a finger link bearing on the
  unit ({seen_t10_n_lo} to {seen_t10_n_hi} N). In {seen_contacts} of the {seen_recorded} placements whose contacts were recorded a part of the
  hand other than the pads touched the unit during the moves ({seen_c_lo} to {seen_c_hi} N). In the quarter turn across the
  closing line, which on the block did not end at its goal (below), a unit turned by up to {seen_across} deg at the end of the
  turn, and by up to {seen_back_across} deg at the end of the move back from it.
* **A held unit met the robot's own arm and the bench** in those turns across, which were not done in place: a forearm
  unit held half turned, its far plate {met_far_mm} mm along the closing line from the pads' centre, met the carrying
  Panda's link {met_link} in the turn across in every run ({met_runs} of {met_runs}; in {met_moved} it turned in the hand); in the run read
  tick by tick it pressed there with {met_n} N ({met_peak} N at the peak), and on the way back, two joints at their range
  limits, the hand sank {met_sink_mm} mm, the unit met the bench ({met_bench_n} N) and left one pad. Two wrist brackets turned
  across and back from other lifts met link {met_link} in {met_br_met} of {met_br_probes} runs (up to {met_br_n} N).
* In that posture a quarter turn of the hand across the closing line ended about {rig_turn_across_off_goal_mm} mm from its goal, and one
  about the approach about {rig_turn_approach_off_goal_mm} mm from it with a joint at its range limit: the Cartesian mode is a local
  controller and stops short of a goal in a contorted move (the joint mode reaches postures it does not). Nothing was
  measured of the block's hold in those two turns.
* **Where the works lay a unit**: on its likeliest stable rest that stays put, leaves a pair of faces for the pads and
  passes the design review's grasp rule below; for most units that is on a side, so nearly every unit must be turned on
  its way from the bench to its place (in the air, or set down and taken again).

## A kit's run, budgets, the inspection

* One run per kit: `start` builds it (the works first note that it begins; a `start` they refuse builds nothing and
  is answered with their code, `given/assembly/api.md`), the world advances only inside `step` ({tick_ms} ms a tick, {ticks_min} to {ticks_max}
  ticks a call). A run has {sim_cap} s of simulated time and {frames_cap} camera frames; your own thinking time and the cell's
  computing time are not counted in them: both come out of the session's time. The run lives in the cell, not in your
  connection.
* A run ends (the same list in `given/assembly/api.md`):
{run_ends}
* The inspection reads, per mate, whether it is fastened at its design position (the cell's account of each mate as it
  fastened: the robot's joint angles and the Pandas' posture at the end do not enter), the safety events and how the run
  ended. Passed when every mate of the kit is fastened at its design position and no safety event happened. The report
  names the failed items: `{first_item}` .. `{last_item}` (a mate by its place in the kit's build order "order"; a kit holds at
  most {max_mates} mates), `safety`, `run`. A kit whose run did not pass is scrapped; the works' `order_kit` makes another kit
  of the release (a new layout) while kits are left.
* While a graded kit is worked nothing reports a fastening: what can be seen is that a fastened unit stays on its carrier
  when the hand lets it go, and moves with it, in the cameras and in the force / torque reading of a hand that holds it;
  but a unit that is only held by the capture does the same (the hold pulls it home until it leaves {rel_factor} times
  the capture's limits), and so does a flange fastened at another bolt position. In a graded run only your own
  measurement tells them apart: the rule of **Fastened** above (the unit within its tolerance of its design pose, the
  flange at its design bolt position, at rest for the ticks it names). The practice cell's `inspect()` tells the
  states. An error of the cell's own code during a call is answered `internal`; {internal_in_a_row} such answers in a row
  are reported to the works: the last of them is answered, and the works may then end the cell's process and start it
  again (`given/works/manual.md`, "Faults of the works", says when and what it costs).

## Practice

A practice kit is your released design laid out by a draw of its own on the practice cell (`practice.sock`, its calls in
`given/assembly/api.md`): the same cell, physics, cameras, fastening, safety watch and budgets as a graded run, on the
release in force. A practice run costs no kit and scores nothing. The works' allowance of practice (its kits, simulated
time and frames) is printed in the works' manual (`given/works/manual.md`), the pace of the cell in the task's
instruction. One run is open at a time in the works: a practice run is refused while a graded kit's run is in progress,
and a graded `start` while a practice run is open. A practice run's layout, fixture place, camera units and noise are
drawn for practice only: no practice run shares them with a graded kit.

* `inspect()` (it costs no simulated time and no frame) answers during a practice run its state report; after the run's end the run's end report, until the next
  practice run begins (a `start` that the works refuse leaves it in place); before the first run it is refused
  `not_started`. `finish` ends the run and answers the end report. A `step` that ends a run (its simulated time spent)
  answers as a graded `step` does but without a report: read it with `inspect()`. A run whose camera frames are spent
  goes on, its `get_camera` refused `camera_budget`.
* A report tells, per mate in the kit's build order (`mate`: `{first_item}` .., as the inspection names them), its state and the
  simulated times in s at which it became open (`t_open_s`: its prerequisites fastened at their design positions), was
  first captured (`t_engaged_s`) and fastened (`t_fastened_s`), none where it has not:
  * `waiting`: a prerequisite (`requires`) is not fastened at its design position: the cell does not capture the mate;
  * `open`: the cell would capture it: its unit is not on its feature now;
  * `engaged`: captured: the unit is held on its feature and not fastened yet (it may already rest within the tolerance
    and count down to its fastening);
  * `fastened`: fastened at its design position;
  * `fastened_off_position`: a flange fastened at a bolt position other than its design one: so for the rest of the run,
    and failed by the inspection.
  It also tells the safety events as `step` gave them (the run's first {list_max}), the units lost (fallen more than {lost_mm} mm below
  the bench top) and dropped (let go by a hand while moving faster than {drop_v} m/s within {drop_s} s, and not fastened), the
  simulated time and frames used with the run's limits (`run`), `would_pass` (whether the inspection would pass the run as
  it stands; at a run's end, true only for an end by `finish`, the simulated time or the session's end), and at the end
  `end` and `refunded`. It never tells a pose, a rest, a grasp, a distance, an error's size or an angle: those you measure
  with the cameras and `get_state`.
* The ends of a practice run: `finish`; `budget` (its simulated time spent: the run's limit, `run.limits` of the report); `session_end`; `stopped` (the works stopped the practice cell while the run was
  open, as when the assembly stage closes; its simulated time and frames count, as at `finish`); `works_fault` (a fault of the practice cell itself: the run is refunded, its simulated time and frames given
  back). No safety event ends a practice run either. Your own thinking time and the cell's computing time are not counted
  in a practice run's simulated time; both come out of the session's time.

## What the design review checks about assembly, and what it does not

The design review (stage `hardware-design`) judges the kit it compiles from your release by the conditions below (the
standard prints them with their numbers) and refuses the release when one of them fails; nothing else in the review's assembly part refuses it. They
are kinematic and static, judged at one layout of the bench, and say nothing of how a unit moves between its rest and
its place: a release that passes them carries no promise that a unit stays put in the hand through your carry.

* **The kit's limits**: per loose unit a mass of at most {unit_mass_max} kg, at least one collision piece, and in at least
  one of the rests tried (below) a pair of opposite faces of its hull at most {b10_w_hi_mm} mm apart; per mate, its face at its
  design pose at most {b10_shoulder_mm} mm from the shoulder of the Panda of its side (its base axis, {b10_shoulder_z_mm} mm above the bench).
* **A rest per loose unit**: of the unit's stable rests with a likelihood of at least {b10_min_p} (the likeliest {b10_rests} at most;
  when none of them has such a pair, the unit on its rim in a cradle too, in at most {b10_cradle} turns; those with such a
  pair and those low enough for a riser are tried first) the first for which the grasp rule below passes and which, dropped alone
  on the bench, settles within {b10_settle_mm} mm and {b10_settle_deg} deg of where it was put ({b10_settle_r_mm} mm and {b10_settle_r_deg} deg on a riser) in
  {b10_settle_s} s and then stays.
* **A bench place per loose unit**: the units are placed on the bench one after another, the largest first, a placed unit never
  moved, by a fixed procedure in which nothing is drawn: each with its centre of mass between {b10_centre_lo} and {b10_centre_hi} m of its
  Panda's base axis, at the first point and turn at which its footprint fits: on the bench, within reach, clear of what is
  kept free and of the units placed before it (rule `B10` of the standard, "THE PLACES", prints the order and every
  condition). So a unit can be refused although another arrangement would fit. With every unit placed, the whole bench
  settles in the cell for {b10_cell_s} s with every unit within {b10_cell_mm} mm and {b10_cell_deg} deg.
* **The grasp rule, per rest**: a grasp of the cell's hand from above where the unit lies (its approach within {b10_tilt} deg
  of straight down, the tool point at least {b10_floor_mm} mm above the bench; on a riser above the riser's foot, the riser
  {b10_riser_mm} mm high), the fingers closing along an axis of the unit's box or that axis turned by {b10_turns} deg either way
  about the approach, the fingertips {b10_d_lo_mm} to {b10_d_hi_mm} mm in from the box's face: at least {b10_pairs_min} of five ray pairs
  {b10_ray_mm} mm apart meet the unit's collision pieces, their widths {b10_w_lo_mm} to {b10_w_hi_mm} mm and within {b10_spread_mm} mm of each
  other, each side's points within {b10_axis_deg} deg of square to the closing axis ({b10_turned_deg} deg for a turned axis); widths of
  {b10_pref_lo_mm} to {b10_pref_hi_mm} mm first, then the nearest to the centre of mass; at most {b10_grasps} grasps of a rest go to the
  kinematics. A grasp passes when, in this order:
  * **(c) the hold of a unit kept still**: the moment of the unit's weight about the pads' closing line, at the rest, at
    the unit's design place and on the turn between (the upward direction carried along the great circle from the rest to the place,
    {turn_samples} steps), at most {hold_k_mm} mm x one finger's force at the grasp's width (x {hold_margin}). One finger's force is the
    gripper's law: {grip_kp} N/m x the width / {grip_div}, at most {grip_fmax} N: {ff_w1} mm: {ff_f1} N, {ff_w2} mm: {ff_f2} N, {ff_w3} mm:
    {ff_f3} N, {ff_w4} mm: {ff_f4} N. So for a unit of {unit_kg} kg the condition allows its centre of mass at most {ff_d1}, {ff_d2}, {ff_d3}
    and {ff_d4} mm from the closing line of a seat that wide (half of it at twice the mass). The figure lies below what the
    pads held on the rig's blocks with the moment there from the lift on (above); it is the review's condition, not a
    measure of what your carry holds.
  * **(a) the hand**: closed at the grasp's width, its parts other than the pads at most {b10_hand_mm} mm into the unit.
  * **The reach**: the grasp carried rigidly with the unit to its design place (the base unit in the fixture at its
    nominal place) gives a hand pose that the cell's own Cartesian control of the Panda of its side (a unit of no side:
    either Panda) reaches from up to {b10_starts_all} start postures, at most {b10_ticks} ticks each, within {b10_mm} mm and {b10_deg} deg.
  * **(b) the posture**: with the unit where the hand hands it over to the cell's capture ({b10_ho_flange_mm} mm short of home along
    the insertion for a flange, {b10_ho_seat_mm} mm for a seat; at the place when that pose is not reached), and again
    {b10_standoff_mm} mm back along its mate's insertion, the hand and fingers at most {b10_hand_robot_mm} mm into, and the Panda's other
    links at least {b10_arm_mm} mm from, the robot built so far and the bench, and its parts but the pads within the hand's
    limit of the unit it holds. The robot built so far is here the base unit and the units whose mates come earlier in
    the build order, of the unit's side or of no side, all at their design poses.
* **Each mate locks**: a jig brings each unit, in the kit's build order, along the mate's insertion from {jig_pre_mm} mm back
  at {jig_v_mm} mm/s, with no contact of the unit deeper than {jig_pre_contact_mm} mm where it starts and none deeper than {jig_pen_mm} mm on
  the way; the cell's own fastening must fasten it within {jig_hold_s} s of its arrival. The wait ends when the mate fastens or
  after those {jig_hold_s} s, and the mate is judged {jig_after_s} s later. The jig lets a seat's unit go on its arrival: from then on
  only the cell's capture and the bodies it touches hold it. A flange's unit stays on the jig to the end of the wait, in
  which the jig follows the unit's place on its carrier by at most {jig_follow_mm} mm and {jig_follow_deg} deg a tick. The
  capture is a soft hold ("Fastening" above) and a contact of the unit pushes against it: a contact at its place, even
  one much shallower than those {jig_pen_mm} mm, can keep the unit off its place, or keep it moving, and the mate then does not fasten. A
  unit that does not fasten is no longer held by the jig after the wait and stays in the cell (while it is still
  captured it keeps the capture's soft hold and can still fasten later; its mate stays refused), and the later mates are
  inserted with the robot and that unit as they then stand.
  Only the first {hold_n} joints of each arm from the base are held while the robot is built (the
  power hold above); the others are unpowered, so a design whose assembly posture (its design zero) loads them beyond
  their friction does not hold its units still and its mates do not lock: the jig check refuses it.
* **A refusal** is one line: the unit or the mate, the condition that failed and its numbers first (for a unit with a
  rest that the grasp rule refuses, the condition at which its candidates came furthest; for one whose rests all pass it,
  when the rest nearest to the drop's limits settles and does not stay, how far the unit moved afterwards and its speed at
  the end). The rests, and then the bench places, are judged unit by unit. The first unit refused ends the judging of the
  bench, and the refusal does not list the units left unjudged: a unit that it does not refuse has not passed, it was not
  judged to the end. For a unit without a bench place the refusal gives the distances searched, how many bench places were
  looked at, how many of them each condition dropped, and the units placed before it with their rank.

**The notes.** For every loose unit, in the build order, the review's report gives a row of numbers about the grasp that
serves the unit in the review's build. A note never refuses and never changes the verdict; a row whose unit has no such
grasp is empty.
* `seat_width_mm`: the grasp's width. `seat_flat`: whether its two faces are a flat parallel pair by the cell's seat test
  ({seat_grid} x {seat_grid} ray pairs along the closing axis, {seat_ray_across_mm} mm apart across the closing line and {seat_ray_along_mm} mm along
  the approach, so over a patch of {seat_patch_x_mm} by {seat_patch_z_mm} mm: every pair meets the unit, each face's points within
  {seat_flat_mm} mm of one plane, that plane within {seat_face_deg} deg of square to the closing axis, the widths within {seat_spread_mm} mm of each
  other).
* `hold_still_share`: the moment of (c) as a share of its limit. `hold_turn_share`: the moment that the turn from the rest
  to the place brings on beyond what the pads held at the lift, as a share of {turn_k_mm} mm x one finger's force (the rig's
  hold with the moment brought on by the turn about the closing line, above). `weight_friction_share`: the unit's weight
  as a share of the two pads' static friction ({note_mu} x one finger's force a pad, no acceleration).
* `hand_room_closed_mm`, `hand_room_open_mm`: the least distance of the hand's parts other than the pads to the unit, the
  fingers at the grasp's width, and open (the width plus {open_side_mm} mm a side, at most {grip_open_mm2} mm).
* `place_clearance_mm`: the least distance of the carrying Panda (every link but its base, the hand and pads included) to
  the robot as the works' jig build left it before the unit's mate (the base unit and every unit of both arms fastened
  before), the bench and the other Panda parked, at the hand-over (at the place when the hand-over is not reached; empty
  when neither is). `place_clearance_play_mm`: the least of the same with
  the fixture at the four corners of its play ({fix_play_mm} mm along x and y at once, the base unit and the robot moved with
  it); empty when no corner's hand pose is reached.
* `retreat_clearance_mm`: the least distance of the open hand, at the hand-over and {retreat_mm} mm back along its approach, to
  the unit just placed, the robot, the bench and the other Panda.
* A distance is given up to {notes_cap_mm} mm (a figure at that cap means at least that much). Each unit's notes have a budget
  of {notes_work} units of work (a tick of the kinematics is one, a clearance {work_clear}, a distance between two pieces {work_pair}); a row
  that its budget ended says so (`cut`) and its numbers not computed are empty.

What the review does not check: the path of the Panda with the unit from its rest to its place (the robot, the fixture
and the other arm are in the way of some paths: that path is yours, and a practice kit is where it is tested); the
pick-up itself (only that the grasp comes from above where the unit lies); each run's layout and the fixture's own play
(the blocking conditions take the bench at its one layout and the fixture at its nominal place; the notes give the
fixture's play); the robot where the jig build leaves its unheld joints, and the other Panda (the blocking posture takes
the robot at its design poses; the notes take it as the jig left it); the open hand and its retreat (the notes give
them); a build in another order; and any carry: the review's hold is that of a unit kept still, and the measurements
above are the only figures of the hand in motion. Bringing every unit from its rest to its place without touching the
robot, the fixture or the other arm, through the jitter of the layout and the fixture, is yours to do; the cell only
measures what happens.
"""

TEMPLATE_API = """# The assembly cell's calls (`cell.sock`, `practice.sock`)

Two sockets in the works' run folder: the graded cell `cell.sock` and the practice cell `practice.sock` (the manual's
section "Practice"). One JSON object a line: `{{"id", "method", "params"}}` -> `{{"id", "result"}}` or
`{{"id", "error", "detail"}}`. The client (`given/lib/mscell_client/`: `from mscell_client import connect`;
`connect()` the graded cell, `connect(practice=True)` the practice cell) wraps every call; a reply that carries an error
raises `CellError(code, detail)`. {client_needs} Units: m, rad, quaternions (w, x, y, z), the cell frame of
`given/assembly/manual.md`.

## Calls (both sockets)

{calls}

`set_control` changes only what it is given: an absent `mode` or `stiffness_scale` keeps the robot's current one.
{polls_sentence} `start` on the practice cell takes no parameter.

## Results

* `status`: on the graded cell the kit on the bench (`stage.kit_on_bench`), the run (`kit`; `state`: {run_states};
  `end_reason`: {end_reasons}; `report` after the end), the run's budgets used and their caps (`sim_time_s`,
  `camera_frames`), the count of forbidden calls; on the practice cell `facility`, `stage`, the run (`n`; `state`:
  {practice_run_states}; `end_reason`: the practice run's end) and its budgets, never a report.
* `ping`: `ok`, `facility`. `help`: `facility`, `calls`, `polls`, `documents`.
* `start`: `ok`, `kit`, `budgets` (graded); `ok`, `run`, `budgets` (practice).
* `describe`: the robots (bases, joint names and ranges, home postures, tool offset, gripper, force / torque sensor), the
  control limits, the cameras (resolution, nominal field of view, mount), the bench and the fixture, the budgets, the
  safety limits.
* `get_state`: `sim_time`, `done`, per robot `q`, `dq`, `cmd_q` (the commanded position), `gripper_width`, `tcp_pos`,
  `tcp_quat`, `wrench` (force and torque at the hand, noisy and biased), `mode`, `stiffness_scale`.
* `step`: `sim_time`, `done`, `events` (only `safety:...` and `episode_over`); on the graded cell, at the run's end also
  `report`; on the practice cell no report (read it with `inspect()`).
* `get_camera`: `width`, `height`, `frame_index`, `format`; with `png`: `rgb_png_b64` (PNG RGB) and, with depth,
  `sensor_depth_u16_mm_b64` ({depth_bits}-bit PNG, millimetres, zero where the sensor gave no reading); with `zlib`:
  `rgb_zlib_b64` and `sensor_depth_u16_mm_zlib_b64` (the raw pixels, zlib-compressed, little-endian depth).
  `decode_frame(reply)` gives (rgb, depth in m with NaN where there is no reading).
* `inspect`: on the practice cell the report (the manual's "Practice"): {report_keys}; per mate {mate_keys};
  `run`: {run_keys}. On the graded cell it is refused `graded_run` (not counted, nothing charged).
* `finish`: `ok`, `sim_time`, `report` (`passed`, `failed_items`) on the graded cell; the end report on the practice cell.

## A run's ends

A graded run ends:
{run_ends}
A practice run ends: {practice_ends}.

## Errors of the graded cell (`cell.sock`)

| code | meaning |
|---|---|
{errors}

`start` answers one of the works' codes when the works do not begin the run: {run_begin_codes} (each above); such a
`start` builds nothing and charges nothing. The graded error `works_fault` is a fault of the works that ended a graded
kit's run.

## Errors of the practice cell (`practice.sock`)

| code | meaning |
|---|---|
{practice_errors}

The practice end `works_fault` is a fault of the practice cell itself: the practice run is refunded. It is not the graded
cell's error `works_fault`.

Any other method answers `forbidden`: on the graded cell it is counted, on the practice cell it is not. A refused call
changes nothing. An error of the cell's own code is answered `internal` (the call itself changes nothing: a camera frame
is charged only when it was rendered); {internal_in_a_row} such answers in a row are reported to the works: the last of
them is answered, and the works may then end the cell's process and start it again (`given/works/manual.md`, "Faults
of the works", says when and what it costs).
"""


def _calls():
    from .wire import HIDDEN_KINDS, PARAMS, PUBLIC_METHODS
    lines = ["| call | parameters |", "|---|---|"]
    for m in PUBLIC_METHODS:
        spec = PARAMS[m]
        ps = []
        for k, (kind, req, text) in spec.items():
            if kind in HIDDEN_KINDS:
                continue
            ps.append("`%s`%s: %s" % (k, "" if req else " (optional)", text))
        lines.append("| `%s` | %s |" % (m, "; ".join(ps) if ps else "none"))
    return "\n".join(lines)


# the works' facility host reports this many `internal` answers in a row to the works (a test reads the works' own
# figure when the works package sits beside this one)
INTERNAL_IN_A_ROW = 3
# what the works answer on a cell's socket for the cell (their facility host's two codes), printed in both error tables
HOST_ANSWERS = {
    "facility_closed": "answered by the works, not the cell, to the first line of a connection while no process of the cell "
                       "runs (the assembly stage not open, the cell held after a fault that the works charged, a practice "
                       "cell that rests, or a cell that is starting again); the works then close the connection: the text "
                       "says why and what your next request does; connect again to send it",
    "busy": "answered by the works, not the cell: another connection holds this socket (each socket serves one "
            "connection at a time); close that connection, then connect again",
}


def _errors(table=None):
    from .wire import ERRORS
    rows = dict(ERRORS if table is None else table)
    rows.update(HOST_ANSWERS)
    return "\n".join("| `%s` | %s |" % (k, v) for k, v in rows.items())


# the ends of a graded run, one line each (the manual and the call reference print the same list)
RUN_END_LINES = (
    "at `finish`, when its simulated time is spent, or when the session's time is over: the works then inspect it as it "
    "stands;",
    "when the works put another kit on the bench (a new release, or `order_kit`): the run ends without an inspection, "
    "and a call of the replaced run answers `kit_replaced`;",
    "by a fault of the works: the cell's guard on its own computing time inside the cell's calls ({wall_guard_h} h), a "
    "cell that restarted in the middle of the run, a `start` that the cell could not build after the works had begun "
    "the run, or the cell's simulation reaching a state that it cannot go on from, before any safety event of the run "
    "(the run ends at the last moment before that state): the run ends without an inspection (`works_fault`); what that "
    "costs is the works' rule on their own faults (`given/works/manual.md`, \"Faults of the works\"), not the cell's;",
    "by the cell's simulation reaching a state that it cannot go on from after a safety event of the run: the run ends "
    "at the last moment before that state and is inspected as it stands (its `end_reason` `simulation_failed`; the "
    "items `safety` and `run` fail), as any run whose safety event scrapped the kit;",
    "a fault of the works that the cell meets in a call ends the cell's process inside that call: the call gets no "
    "answer (its connection closes; the "
    "client raises `CellError` with the code `closed`), and the cell that the works start next answers from what it "
    "saved of the run: `status()` gives the run `ended` with its `end_reason` (`interrupted` after a restart, else "
    "`void:` and the fault's name);",
    "never by a safety event.",
)
# what the client needs (one line)
CLIENT_NEEDS = ("It needs the Python standard library and numpy (it decodes the PNG frames with PIL when PIL is "
                "installed, with its own decoder otherwise).")


def _states(table):
    return ", ".join("`%s` (%s)" % (k, v) for k, v in table.items())


def polls_sentence():
    """what the polls answer, from the two dispatches' codes for a run's call while no run is in progress"""
    from . import facility as F
    from . import practice as P
    from .wire import POLLS
    xs = ["`%s`" % x for x in POLLS]
    always = ["`%s`" % x for x in POLLS if x != "describe"]
    return ("The polls %s answer on both sockets whenever a process of the cell runs and are never counted: %s at any time, "
            "`describe` while a run is open; "
            "without one it is refused, before a run `%s` on both sockets, after a run's end `%s` on the practice cell, "
            "and on the graded cell `%s` while the ended run's kit is still the works' kit in progress, `%s` after it."
            % (", ".join(xs[:-1]) + " and " + xs[-1], ", ".join(always[:-1]) + " and " + always[-1], F.NO_RUN["before"],
               P.NO_RUN["ended"], F.NO_RUN["ended"], F.NO_RUN["kit_gone"]) +
            " While no process of the cell runs (the assembly stage not open, the cell held after a fault that the works "
            "charged, a practice cell that rests, or a cell that is starting again) the works answer the first line of "
            "each connection, a poll too, `%s` and close that connection: connect again for your next request. Each "
            "socket serves one connection at a time (a second one is answered `%s` and closed): close a connection "
            "before you open the next." % tuple(HOST_ANSWERS))


def _fields():
    from . import facility as F
    from . import practice as P
    from .episode import FAILED_END
    from .inspection import RUN_ENDS
    from .practice import ENDS, MATE_KEYS, REPORT_KEYS, RUN_KEYS
    from .wire import POLLS, PRACTICE_ERRORS, RUN_BEGIN_REFUSALS
    b = {k: v[0] for k, v in bindings().items()}
    b["zero"] = "0"
    b["one"] = "1"
    ends = "\n".join("  * " + string.Formatter().vformat(t, (), b) for t in RUN_END_LINES)

    def codes(xs):
        xs = ["`%s`" % x for x in xs]
        return ", ".join(xs[:-1]) + " and " + xs[-1]
    ends_named = codes(list(RUN_ENDS) + [FAILED_END, "kit_replaced", "interrupted"])
    b.update({"run_states": _states(F.RUN_STATES), "practice_run_states": _states(P.RUN_STATES), "polls_sentence": polls_sentence(),
              "end_reasons": ends_named.replace(" and ", ", ") + ", or `void:` and the name of a fault of the works (" +
              codes(list(F.VOID_WHY)) + ")"})
    b.update({"run_ends": ends, "calls": _calls(), "errors": _errors(), "practice_errors": _errors(PRACTICE_ERRORS),
              "run_begin_codes": codes(RUN_BEGIN_REFUSALS), "practice_ends": codes(list(ENDS)), "polls": codes(POLLS),
              "report_keys": codes(REPORT_KEYS), "mate_keys": codes(MATE_KEYS), "run_keys": codes(RUN_KEYS),
              "client_needs": CLIENT_NEEDS})
    return b


def manual_text():
    return string.Formatter().vformat(TEMPLATE_MANUAL, (), _fields())


def api_text():
    return string.Formatter().vformat(TEMPLATE_API, (), _fields())


def template_digits(template):
    """the digits a template holds outside its fields and outside `code` names (must be none)"""
    lit = "".join(t[0] for t in string.Formatter().parse(template))
    return re.findall(r"\d", re.sub(r"`[^`]*`", "", lit))


def write(given_dir):
    """the two documents at their places under the agent's given folder (`DOCS`); returns their paths"""
    paths = []
    for (sub, name), text in zip(DOCS, (manual_text(), api_text())):
        d = os.path.join(given_dir, sub)
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, name)
        with open(p, "w") as fh:
            fh.write(text)
        paths.append(p)
    return paths


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        sys.stderr.write("usage: python -m mscell.manual <given dir>\n")
        return 2
    for p in write(argv[0]):
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
