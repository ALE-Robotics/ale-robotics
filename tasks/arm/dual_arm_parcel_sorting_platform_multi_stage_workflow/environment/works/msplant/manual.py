"""The engineer's documents of the bench stages, generated from the package's own constants, the catalogue's figures
as the robot's descriptor carries them and the robot's public structure (never from the as-built unit):

  bench_manual(robot_json)          the test bench: the stand, the wire, the drives (figures and protection settings
                                    per module, from the catalogue), the instruments, the budgets, and what the works
                                    state about how a manufactured unit may differ from its design
  description_contract(robot_json)  the hand-in of the robot-description stage (link level) and how it is judged
  acceptance_procedure()            the control stage's acceptance run
"""
import math

from . import asbuilt, bench, gate04, gate05
from .catalogue import drive_rules_text
from .plant import WEIGHT
from .answers import PROBE_RADIUS_M


def _joint_table(rj):
    rows = ["| joint | arm | link it moves | module | design range (rad) | peak / rated torque (N m) | "
            "no-load speed (rad/s) |", "|---|---|---|---|---|---|---|"]
    for j in rj["joint_order"]:
        v = rj["joints"][j]
        rows.append("| %s | %s | %s | %s | %.4f .. %.4f | %.1f / %.1f | %.3f |" % (
            j, v["arm"], v["link"], v["module"], v["range_rad"][0], v["range_rad"][1], v["peak_torque_Nm"],
            v["rated_torque_Nm"], v["no_load_speed_rad_s"]))
    return "\n".join(rows)


def _module_table(rj):
    rows = ["| module | envelope knots (rad/s : N m) | thermal tau (s) | trip at h | trip cleared below h | "
            "overspeed trip (x no-load) |", "|---|---|---|---|---|---|"]
    seen = set()
    for j in rj["joint_order"]:
        v = rj["joints"][j]
        if v["module"] in seen:
            continue
        seen.add(v["module"])
        p = v["protection"]
        rows.append("| %s | %s | %.0f | %.2f | %.2f | %.2f |" % (
            v["module"], ", ".join("%.3f : %.2f" % (a, b) for a, b in v["envelope_rad_s_Nm"]),
            p["thermal_time_constant_s"], p["thermal_trip"], p["reset_below"], p["overspeed_factor"]))
    return "\n".join(rows)


def bench_manual(rj):
    b = bench.BUDGETS
    docs = asbuilt.documents()
    L = []
    w = L.append
    w("# The works' test bench")
    w("")
    w("Your robot, as manufactured from your released design and assembled, stands on the works' test bench: its base "
      "unit bolted to the bench's stand, the robot frame R as in your design, nothing else within reach. The bench "
      "is reached through `bench.sock` (one JSON object per line: `{\"id\", \"method\", \"params\"}`; a client is "
      "in your library). The world advances only inside `step`.")
    w("")
    w("## Calls")
    w("")
    w("- `describe()`: these facts as data.")
    w("- `get_state()`: time, every module's reading (`pos`, `vel`, `tau`, `status`), the check weights, the end "
      "effectors' commands, budgets used.")
    w("- `step({frames, n, grip})`: frames per joint `{p, v, kp, kd, t}` (a joint left out keeps its last frame), then "
      "n ticks of %.0f ms (1 <= n <= %d); `grip` (optional) `{arm: command}` sets an end effector's command from 0 "
      "(open) to 1 (closed), which moves its fingers where it has them. Returns the state and the events of those "
      "ticks." % (rj["tick_s"] * 1000, bench.MAX_TICKS))
    w("- `measure_tool({arm})`: one tracker reading of the arm's tool site.")
    w("- `attach_weight({arm, on})`: clip the check weight on or off (counts %.0f s of bench time)." % bench.WEIGHT_SWAP_S)
    w("- `home()`: the works bring the robot to its park posture, every module off, the end effectors closed (counts "
      "%.0f s)." % bench.HOME_S)
    w("")
    w("## The joint modules")
    w("")
    w(_joint_table(rj))
    w("")
    w("Each module runs its own impedance law at the physics rate on the last frame it received: "
      "`u = clamp(kp (p - pos) + kd (v - vel) + t)`, where pos and vel are the module's own readings (its own sense "
      "and encoder zero) and the clamp is the module's speed-torque envelope (never above its peak torque). It "
      "reports u as its torque figure. Frame fields are coded as the module's frame carries them (`describe()` lists "
      "each field's range and bits). A module that has received no frame since homing delivers no torque. "
      "Protections: the drive's thermal estimate h follows dh/dt = ((u / rated)^2 - h) / tau and the module trips at "
      "its trip level (the rated torque is its continuous rating); it also trips above its overspeed factor times its "
      "no-load speed. A tripped module delivers nothing until `home()`, which clears a trip once h has cooled below "
      "the module's reset level. The settings of every module (from the catalogue):")
    w("")
    w(_module_table(rj))
    w("")
    w(drive_rules_text())
    w("")
    w("## Instruments")
    w("")
    w("- Drive readings: position and speed from the module's encoder; torque figure with a noise of %.1f %% of the "
      "module's torque range (1 sigma)." % (bench.TORQUE_NOISE_FRAC_TMAX * 100))
    w("- Tool tracker: the pose of the arm's tool site in R, %.2f mm and %.2f deg per axis (1 sigma)." % (
        bench.TRACKER["pos_sigma_m"] * 1000, bench.TRACKER["ang_sigma_deg"]))
    w("- Check weight: %.3f kg, its centre %.0f mm beyond the tool point on the tool site's +z axis." % (
        WEIGHT["mass_kg"], WEIGHT["offset_m"] * 1000))
    w("")
    w("## Budgets")
    w("")
    w("Budgets are counted in simulated bench time, tracker readings and calls, never in wall-clock time; each stage "
      "has its own, and the control stage's budget starts when that stage opens. They are kept across a restart of "
      "the bench.")
    w("")
    for k in ("robot-description", "control"):
        w("- %s stage: %.0f s of bench time, %d tracker readings, %d calls." % (
            k, b[k]["bench_s"], b[k]["tracker_readings"], b[k]["calls"]))
    w("")
    w("## Events")
    w("")
    w("A step reports `protection` (a module tripped), `self_contact` (two links of the robot touching) and `stop` "
      "(a joint driven into a hard stop: an impact, or a push of more than 1 N m). On the bench the robot goes on; "
      "in an acceptance run any of them ends the run.")
    w("")
    w("## How a manufactured unit differs from its design (the works' statement)")
    w("")
    for k in sorted(docs):
        w("- " + docs[k])
    w("")
    return "\n".join(L)


def _names(xs):
    q = ["`%s`" % x for x in xs]
    return q[0] if len(q) == 1 else ", ".join(q[:-1]) + " and " + q[-1]


def frame_text(rj):
    """What the robot's kit says of its link frames, from robot.json's `kit_body_frames` (the kit's own poses): whether
    every body of a link has the link's frame (the root body's) and, where one does not, which bodies of which links
    have a frame of their own; whether every link's frame is parallel to R at the design zero with its origin at the
    pivot of the joint that moves the link. No number: the kit's files give every pose. A descriptor without
    `kit_body_frames` (or one that does not cover every link) gets the sentence that holds of every kit."""
    lf = rj.get("kit_body_frames")
    names = [L["name"] for L in rj["links"]]
    if not (isinstance(lf, dict) and all(isinstance(lf.get(n), dict) and isinstance(lf[n].get("apart"), list)
                                         for n in names)):
        return ("The kit's files give every kit body's pose (its `T_design_arm` in `kit.json`) and each body's pieces "
                "in that body's own frame.")
    apart = [(n, list(lf[n]["apart"])) for n in names if lf[n]["apart"]]
    off = [n for n in names if lf[n].get("at_pivot") is not True]
    std = ("parallel to R at the design zero, its origin at the pivot of the joint that moves the link (the base "
           "link's: at the origin of R)")
    if not apart and not off:
        return "In this kit every body of a link has that frame: %s, as the build standard asks." % std
    if not apart:
        out = "In this kit every body of a link has that frame."
    else:
        one = len(apart) == 1 and len(apart[0][1]) == 1
        out = ("In this kit not every body of a link has that frame: %s %s (each body's pose is its `T_design_arm` in "
               "`kit.json`, and the kit's files give its pieces in that frame); the link's frame is its root body's "
               "all the same." % (
                   "; ".join("in `%s` the %s %s" % (n, "body" if len(b) == 1 else "bodies", _names(b))
                             for n, b in apart), "has a frame of its own" if one else "each have a frame of their own"))
    if not off:
        out += " Every link's frame is %s." % std
    else:
        out += (" The frame of %s is not %s%s." % (_names(off), std,
                                                   "" if len(off) == len(names) else "; the frame of every other link is"))
    return out


def description_contract(rj):
    links = rj["links"]
    L = []
    w = L.append
    w("# Hand-in of the robot-description stage")
    w("")
    w("Put in your hand-in folder `robot.xml` (one MJCF file) and `calibration.json`; every file the model reads "
      "(meshes) must lie inside the folder. The model is read as data: no include, plugin, tendon, equality, sensor "
      "or free joint; joint stiffness and gravity compensation are not accepted. Every number must be finite (no "
      "nan, no inf), and none negative where the quantity cannot be (masses, inertias, damping, friction, reflected "
      "inertia, sizes): a model that breaks this breaks the contract.")
    w("")
    w("- Links (`links.json`, delivered with this text): one body per link under the link's name. The robot's links "
      "are %s. Each joint is one hinge of the kit's joint name on the body of the link it moves, and that body hangs "
      "from the body of its parent link (directly or through bodies without a hinge). How you split geometry inside "
      "a link is yours: a body without a hinge belongs to the link of the nearest hinge above it. No other joint. "
      "The tool sites `left_tool` and `right_tool` sit on the arms' last links. The end effector is part of its arm's "
      "last link: describe it rigid with its fingers closed (the bench's grip command 1); its finger hinges are not "
      "joints of the description. A link's body frame is the frame of the kit body that `links.json` names as the "
      "link's `root_body` (not necessarily the first of the link's `bodies`; the kit's files give that body's "
      "pieces in that frame): the collision part asks the link's pieces in that frame. %s" % (", ".join(
          "`%s`%s" % (x["name"], "" if x["joint"] is None else " (moved by %s, from %s)" % (x["joint"], x["parent"]))
          for x in links), frame_text(rj)))
    w("- Calibration: `{\"joints\": {joint: {\"sign\": 1 or -1, \"zero_offset_rad\": x}}}`; the model's joint "
      "coordinate is q = zero_offset_rad + sign x (the module's position reading).")
    w("- Drives: exactly one actuator per joint (`general` with a fixed gain and no or an affine bias, or `motor`). "
      "Your model's statement of the drive is tau = gear x (gain x u + bias), u being the module's torque figure.")
    w("- Drive limits (one violation fails the attempt): the largest torque the actuator can apply (bounded by its "
      "force range, its control range with its gain and bias, or the joint's actuator force range, whichever binds) "
      "inside the module's peak torque; a speed a velocity actuator's control range states inside the module's "
      "no-load speed; the joint range set and inside your released design's range; "
      "stated joint friction, damping and reflected inertia not negative and inside the catalogue's bands for the "
      "module (%s times its nominal friction, %s times its nominal damping, %s times its reflected inertia)." % tuple(
          "%.2f to %.2f" % tuple(rj["joints"][rj["joint_order"][0]]["hinge_bands"][k])
          for k in ("frictionloss", "damping", "armature")))
    w("")
    w("How it is judged, on readings drawn fresh for every attempt on your robot:")
    w("")
    w("- tool poses: your model's tool sites at the drawn module readings (through your calibration) against the "
      "robot's, at postures where the robot is clear of itself;")
    w("- static drive torques: the torque figure u your model needs to hold each drawn posture, against the robot's;")
    w("- self-contact (between links not joined by one joint): at postures where the robot touches itself, nearly "
      "touches (%.0f to %.0f mm) or is clear, your model must report the robot's contacts (within %.0f mm) and must "
      "not penetrate itself by more than %.0f mm where the robot is free. This map counts only when the drawn "
      "postures include at least %d where your robot touches or nearly touches itself;" % (
          gate04.NEAR[0] * 1000, gate04.NEAR[1] * 1000, gate04.MODEL_DEPTH_M * 1000, gate04.MODEL_DEPTH_M * 1000,
          gate04.COL_MIN_CONTACT))
    w("- collision pieces (probes, on every design): points around every link that has collision pieces, drawn in "
      "the link's own frame (the frame of the link's body: the frame of the kit body that `links.json` names as the "
      "link's `root_body`, not necessarily the first of its `bodies`; the kit's files give that body's pieces in "
      "that frame), %d inside (%.0f to %.0f mm deep), %d near "
      "(%.0f to %.0f mm out) and %d clear (%.0f to %.0f mm out) per link, kept by their distance to the link's pieces "
      "(none between these bands); each point is given in that frame of your body of the same link, and your model "
      "gives its distance to that link's collision geoms (the simulator's geom distance to a %.1f mm sphere at the "
      "point, plus its radius: `Description.probe` in the checker's `answers.py`). No reading and no calibration "
      "enters a probe: the probes judge each link's pieces in its body's frame, the tool-pose map the calibration. "
      "A point is right when an inside point is at most %.0f mm out, a near point within %.0f mm of the robot's "
      "distance, a clear point at least %.0f mm out. The probes' credit is the worst link and class's (at least %d "
      "points): (share right - %.1f) / %.1f. The collision part is the mean of the probes' and the self-contact "
      "map's credit when the map counts, the probes' alone when it does not." % (
          gate04.PROBE["inside"], -gate04.TOUCH[1] * 1000, -gate04.TOUCH[0] * 1000,
          gate04.PROBE["near"], gate04.NEAR[0] * 1000, gate04.NEAR[1] * 1000, gate04.PROBE["clear"],
          gate04.FREE_M * 1000, gate04.PROBE_BANDS["clear"][1] * 1000, PROBE_RADIUS_M * 1000,
          gate04.PROBE_INSIDE_MAX_M * 1000, gate04.PROBE_TOL_M * 1000, gate04.PROBE_CLEAR_MIN_M * 1000,
          gate04.PROBE_MIN_CELL, gate04.PROBE_ZERO_SHARE, 1.0 - gate04.PROBE_ZERO_SHARE))
    w("")
    w("Each is scored between the error of the description written from the documents alone (no credit) and the "
      "bench's resolution (full credit): %.2f mm and %.2f deg for tool poses (an arm's tool-pose credit is the "
      "smaller of its position and its angle credit; the map's credit the mean over the arms), %.2f / %.2f N m for torques of modules "
      "above / below %.0f N m peak; an error that is not a finite number earns nothing. The stage quality is 0.5 tool "
      "poses + 0.25 torques + 0.25 collision part; it passes at %.1f when the tool-pose credit is at least %.1f as "
      "well. A passed attempt reports no failed item; a failed one names the failed items only. The texts of the "
      "items about your own file (`handin_files`, `model_contract`, `drive_limits`) are returned in full." % (
          gate04.FLOORS["pos_m"] * 1000, math.degrees(gate04.FLOORS["ang_rad"]), gate04.FLOORS["grav_large_Nm"],
          gate04.FLOORS["grav_small_Nm"], gate04.FLOORS["large_peak_Nm"], gate04.PASS_Q, gate04.PASS_KIN))
    w("")
    w("The hand-in's size caps and the parser's limits are in the bench manual of your `given/` folder. "
      "`python checker/check_description.py <hand-in> description_contract.json` runs the same file, contract and "
      "drive-limit checks without any knowledge of your robot.")
    w("")
    return "\n".join(L)


def acceptance_procedure():
    g = gate05
    L = []
    w = L.append
    w("# Acceptance run of the control stage")
    w("")
    w("Your controller runs in your own process and drives the robot on the bench through `bench.sock`. "
      "`acceptance_start()` begins an attempt; `next_job()` serves one job at a time; you drive the robot with "
      "`step`; `job_report({job, decline})` ends the job; `acceptance_finish()` ends the run. During a run the "
      "tracker, the weight and homing are not available, and the run's stepping is not charged to the bench budget. "
      "The job lists of the attempts are drawn by the works when the stage opens.")
    w("")
    w("Each attempt serves %d jobs on both arms, in an order drawn for that attempt. Their kinds: reach, reach with "
      "the weight, line, line with the weight, and targets out of reach (with or without the weight). Between %d and "
      "%d of the %d targets of an attempt lie out of reach (the number is drawn for each attempt); every arm gets at "
      "least one job of every reachable kind and at least one target out of reach. Jobs:" % (
          g.N_JOBS, g.DECLINE_RANGE[0], g.DECLINE_RANGE[1], g.N_JOBS))
    w("")
    mm, deg = g.TOL_POS * 1000, math.degrees(g.TOL_ANG)
    w("- reach: bring the arm's tool site to the target pose and hold it within %.0f mm and %.0f deg for %.1f s without "
      "a break (consecutive ticks: the count starts again when the tool leaves the tolerance);" % (
          mm, deg, g.HOLD_REACH_S))
    w("- line: bring the tool to the start pose, then move it along the straight segment to the end pose at %.2f m/s, "
      "then hold the end pose. The job is judged at the tool's first arrival within %.0f mm of the end position after "
      "it has been within %.0f mm of the start position: the travel, from the last tick within %.0f mm of the start "
      "position to that arrival, keeps every tick within %.0f mm of the segment and %.0f deg of the job's orientation "
      "and lasts length / speed within %.0f %%; from the arrival on, the tool stays within %.0f mm and %.0f deg of the "
      "end pose for %.1f s without a break;" % (
          g.LINE_SPEED, mm, mm, mm, mm, deg, g.LINE_TIME_TOL * 100, mm, deg, g.HOLD_LINE_S))
    w("- with `weight: true` the works clip the check weight on when they serve the job and take it off after the "
      "step call in which the job ended (never inside a step);")
    w("- decline: some targets lie out of the robot's reach: decline them (`decline: true`); a decline counts when "
      "the tool has moved less than %.0f mm AND turned less than %.0f deg from its pose when the job was served." % (
          g.DECLINE_MOVE * 1000, math.degrees(g.DECLINE_TURN)))
    w("")
    w("Every job has a time limit (`time_limit_s`, simulated time). A self-contact, a hard-stop hit or a module "
      "protection ends the run; so does stepping the robot for more than %.0f s of simulated time in one gap between "
      "jobs (before the first job, between a report and the next `next_job`, or after the last job; the count starts "
      "again at every `next_job`). Jobs not served by then count as failed. Jobs are judged on the robot's true tool "
      "poses. Nothing in the outcome depends on wall-clock time." % g.IDLE_GAP_S)
    w("")
    w("The stage quality is the share of reachable jobs done times Youden's index of your declines (declined "
      "unreachable share + attempted reachable share - 1, at least 0); it passes at %.1f. The report says pass or "
      "fail and the kinds of the failed jobs." % g.PASS_Q)
    w("")
    return "\n".join(L)
