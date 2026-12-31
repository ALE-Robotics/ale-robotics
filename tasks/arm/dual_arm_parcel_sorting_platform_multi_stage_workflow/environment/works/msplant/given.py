"""The bench's documents in the engineer's `given/` folder from the first minute, generated from the code's constants:

    given/bench/manual.md   the bench and its instruments, the drives' rules, the description hand-in (its contract,
                            limits and caps) and the acceptance of the robot-description and control stages
    given/bench/api.md      every call of bench.sock, its parameters and their ranges, its results, its error codes

    python -m msplant.given <given folder>      writes both (bench/manual.md, bench/api.md)

Every number in them is printed through `_B.n(path, value, fmt)`, which records the constant it was read from (a
dotted path into this package, `msplant.<module>.<NAME>[key]...`); `render()` returns the text with those bindings,
and the package's test reads every number of the text back from its constant. What is specific to one robot (its
link table, its modules' figures and settings) is delivered when the robot-description stage opens.
"""
import math
import os
import re
import sys

from . import asbuilt, bench, catalogue, gate04, gate05, mjcf_guard, plant, robot
from .answers import PROBE_RADIUS_M

STAGE_DESC = "robot-description"
STAGE_CTRL = "control"


class _B:
    """Text with its numbers' bindings: n(path, value, fmt, scale) prints value*scale and records (path, value,
    scale, the printed text)."""

    def __init__(self):
        self.lines, self.bindings = [], []

    def n(self, path, value, fmt="%g", scale=1.0):
        text = fmt % (value * scale)
        self.bindings.append({"path": path, "value": value, "scale": scale, "text": text})
        return text

    def w(self, s=""):
        self.lines.append(s)

    def text(self):
        return "\n".join(self.lines) + "\n"


def _deg(rad):
    return math.degrees(rad)


def manual():
    """(text, bindings) of given/bench/manual.md."""
    B = _B()
    n, w = B.n, B.w
    tick = robot.TIMESTEP * robot.TICK_STEPS
    w("# The works' test bench")
    w()
    w("When the assembly stage has passed, your robot, as the works manufactured it from your released design and "
      "assembled it, stands on the works' test bench: its base unit bolted to the bench's stand, the robot frame R as "
      "in your design, nothing else within reach. The bench serves the robot-description stage and the control stage. "
      "It is reached through `bench.sock` (one JSON object per line; `api.md` lists every call; a client is in "
      "`lib/msplant_client/`). The world advances only inside `step`. When the robot-description stage opens, the "
      "works deliver to `works/robot-description/` what is specific to your robot: `links.json` (its links), "
      "`description_contract.json` (joints, arms, links, adjacency and every joint's limits), `bench_manual.md` (its "
      "modules' figures and settings), `description_handin.md` and the checker.")
    w()
    w("## Time")
    w()
    w("- Physics step %s s; one bench tick is %s s (%s physics steps); a `step` call advances one tick or more, at most %s." % (
        n("msplant.robot.TIMESTEP", robot.TIMESTEP, "%.3f"), n("msplant.robot.TIMESTEP*TICK_STEPS", tick, "%.2f"),
        n("msplant.robot.TICK_STEPS", robot.TICK_STEPS, "%d"), n("msplant.bench.MAX_TICKS", bench.MAX_TICKS, "%d")))
    w()
    w("## The drives")
    w()
    w("Each joint module runs its own law at the physics rate on the last frame it received: "
      "`u = clamp(kp (p - pos) + kd (v - vel) + t)`, pos and vel being the module's own readings (its own sense and "
      "encoder zero), the clamp the module's speed-torque envelope (never above its peak torque). It reports u as its "
      "torque figure. A frame's fields are coded in the module's frame bits over its register ranges (the catalogue's "
      "sheets; `describe()` lists them for your robot), and a value outside a register's range is clipped to it. A "
      "module that has received no frame since homing delivers no torque. A tripped module delivers nothing until "
      "`home()`.")
    w()
    p = catalogue.PROTECTION_DEFAULTS
    w("Where a module's catalogue entry states no figure of its own: the envelope is the peak torque up to the rated "
      "speed (%s %% of the no-load speed where no rated speed is published), then falls linearly to zero at the "
      "no-load speed; the thermal estimate h follows `dh/dt = ((u / rated)^2 - h) / tau` with tau = %s s and the "
      "module trips at h = %s (cleared at homing once h is below %s); it trips above %s times its no-load speed; the "
      "frame bits are p %s, v %s, t %s, kp %s, kd %s; the bands of its back-drive figures are %s to %s (friction), "
      "%s to %s (damping) and %s to %s (reflected inertia) times the nominal value." % (
          n("msplant.catalogue.KNEE_SHARE", catalogue.KNEE_SHARE, "%.0f", 100),
          n("msplant.catalogue.PROTECTION_DEFAULTS[thermal_time_constant_s]", p["thermal_time_constant_s"], "%.0f"),
          n("msplant.catalogue.PROTECTION_DEFAULTS[thermal_trip]", p["thermal_trip"], "%.2f"),
          n("msplant.catalogue.PROTECTION_DEFAULTS[reset_below]", p["reset_below"], "%.2f"),
          n("msplant.catalogue.PROTECTION_DEFAULTS[overspeed_factor]", p["overspeed_factor"], "%.2f"),
          *[n("msplant.catalogue.FRAME_BITS[%s]" % k, catalogue.FRAME_BITS[k], "%d") for k in ("p", "v", "t", "kp", "kd")],
          *[n("msplant.catalogue.BAND_DEFAULTS[%s][%d]" % (k, i), catalogue.BAND_DEFAULTS[k][i], "%.2f")
            for k in ("frictionloss", "damping", "armature") for i in (0, 1)]))
    w()
    w("During a protective stop a module holds with %s of its kp register range and %s of its kd register range." % (
        n("msplant.robot.PROTECTIVE_HOLD[kp_frac]", robot.PROTECTIVE_HOLD["kp_frac"], "%.1f"),
        n("msplant.robot.PROTECTIVE_HOLD[kd_frac]", robot.PROTECTIVE_HOLD["kd_frac"], "%.1f")))
    w()
    w("## Instruments")
    w()
    w("- Drive readings: position and speed from each module's encoder; its torque figure with a noise of %s %% of "
      "the module's torque register range (one sigma)." % n("msplant.bench.TORQUE_NOISE_FRAC_TMAX",
                                                            bench.TORQUE_NOISE_FRAC_TMAX, "%.1f", 100))
    w("- Tool tracker (`measure_tool`): the pose of the arm's tool site in R, %s mm and %s deg per axis (one sigma); "
      "not during an acceptance run." % (n("msplant.bench.TRACKER[pos_sigma_m]", bench.TRACKER["pos_sigma_m"], "%.1f",
                                            1000), n("msplant.bench.TRACKER[ang_sigma_deg]",
                                                      bench.TRACKER["ang_sigma_deg"], "%.2f")))
    w("- Check weight (`attach_weight`): %s kg, its centre %s mm beyond the tool point on the tool site's +z axis; "
      "clipping it on or off counts %s s of bench time." % (
          n("msplant.plant.WEIGHT[mass_kg]", plant.WEIGHT["mass_kg"], "%.3f"),
          n("msplant.plant.WEIGHT[offset_m]", plant.WEIGHT["offset_m"], "%.0f", 1000),
          n("msplant.bench.WEIGHT_SWAP_S", bench.WEIGHT_SWAP_S, "%.0f")))
    w("- `home()`: the works bring the robot to its park posture with every module off and let the drives cool; it "
      "counts %s s of bench time." % n("msplant.bench.HOME_S", bench.HOME_S, "%.0f"))
    w("- End effector (`grip`, `0` open to `1` closed, linear in the finger angle): where the catalogue's end-effector "
      "module has fingers, its two fingers turn on their hinges, the second following the first, moved by one "
      "position servo of the module's grip drive with the catalogue's figures (`describe().arms.<arm>.end_effector`); "
      "the command is %s (closed) at the start and after `home()`, and is returned with the state. The robot "
      "description of the robot-description stage models the end effector as a rigid part of the arm's last link "
      "with its fingers closed: the finger hinges are the works' own, not joints of the description, and the tool "
      "site stays on the palm." % n("msplant.plant.GRIP_DEFAULT", plant.GRIP_DEFAULT, "%.0f"))
    w()
    w("## Budgets")
    w()
    w("Counted in simulated bench time, tracker readings and calls, never in wall-clock time; each stage has its own; "
      "the control stage's starts when that stage opens; all are kept across a restart of the bench. A step is "
      "charged the ticks it ran (a step that ends early at an event is charged up to that tick). The acceptance run's "
      "own stepping is not charged.")
    w()
    for k in (STAGE_DESC, STAGE_CTRL):
        b = bench.BUDGETS[k]
        w("- %s stage: %s s of bench time, %s tracker readings, %s calls." % (
            k, n("msplant.bench.BUDGETS[%s][bench_s]" % k, b["bench_s"], "%.0f"),
            n("msplant.bench.BUDGETS[%s][tracker_readings]" % k, b["tracker_readings"], "%d"),
            n("msplant.bench.BUDGETS[%s][calls]" % k, b["calls"], "%d")))
    w()
    w("## Events")
    w()
    w("A step reports `protection` (a module tripped), `self_contact` (two links of the robot touching that are not "
      "joined by one joint) and `stop` (a joint driven into a hard stop: moving into it faster than %s rad/s, or "
      "pressed into it with more than %s N m). A step ends at the end of the tick in which the first event happened. "
      "On the bench the robot goes on; in an acceptance run any of them ends the run." % (
          n("msplant.plant.STOP_SPEED_RAD_S", plant.STOP_SPEED_RAD_S, "%.2f"),
          n("msplant.plant.STOP_PRESS_NM", plant.STOP_PRESS_NM, "%.1f")))
    w()
    w("## How a manufactured unit differs from its design (the works' statement)")
    w()
    items = asbuilt.profile()["items"]
    for k in sorted(items):
        doc = items[k]["document"]
        for tok in _numbers(doc):
            B.bindings.append({"path": "msplant.asbuilt.profile[items][%s][draw]" % k, "value": None,
                               "scale": None, "text": tok, "profile_item": k})
        w("- " + doc)
    w()
    _handin(B)
    _acceptance_04(B)
    _acceptance_05(B)
    return B.text(), B.bindings


def _handin(B):
    n, w = B.n, B.w
    P = gate04.PARSER
    w("## The hand-in of the robot-description stage")
    w()
    w("Hand in `robot.xml` (one MJCF file) and `calibration.json`; every file the model reads (meshes) lies inside the "
      "hand-in folder.")
    w()
    w("- Links: one body per link of `links.json` under the link's name; every joint one hinge of the kit's joint name "
      "(`<arm>_j<i>`) on the body of the link it moves, that body hanging from the body of its parent link (directly "
      "or through bodies without a hinge); a body without a hinge belongs to the link of the nearest hinge above it; no "
      "other joint; the tool sites `left_tool` and `right_tool` on the arms' last links. A link's body frame is the "
      "frame of the kit body that `links.json` names as the link's `root_body` (not necessarily the first of the "
      "link's `bodies`; the kit's files give that body's pieces in that frame): the frame the collision part asks "
      "the link's pieces in. The hand-in text delivered with your robot (`description_handin.md`) says, from your "
      "kit's own poses, whether every body of a link has that frame and, where one does not, which bodies have a "
      "frame of their own.")
    w("- Calibration: `{\"joints\": {joint: {\"sign\": 1 or -1, \"zero_offset_rad\": x}}}`, |x| at most 2 pi; the "
      "model's joint coordinate is q = zero_offset_rad + sign x (the module's position reading).")
    w("- Drives: exactly one actuator per joint (`general` with a fixed non-zero gain and no or an affine bias, or "
      "`motor`) acting on that joint; the model states tau = gear x (gain x u + bias), u the module's torque figure.")
    w("- The model is read as data: the accepted elements are %s; no include, plugin, tendon, equality, sensor or "
      "free joint; joint stiffness, spring references and gravity compensation are not accepted." % ", ".join(
          "`%s`" % e for e in sorted(mjcf_guard.ALLOWED)))
    w("- Numbers: every attribute the compiler reads as a number holds plain decimal numbers only (digits, at most one "
      "point, an optional exponent) that are finite; nan, inf, infinity in any spelling, hexadecimal and overflowing "
      "literals are refused, as is an attribute the reader does not know. After the compile every floating-point "
      "array of the model must be finite, and masses, inertias, damping, friction, reflected inertia and sizes not "
      "negative. `calibration.json` is strict JSON (no NaN, no infinity, no literal that overflows).")
    w("- Drive limits (each joint; one violation fails the attempt and is named with the joint and the quantity): the "
      "largest torque the actuator can apply (its force range times its gear; its gain times its control range plus "
      "its bias over the joint's range, times its gear, when the bias has no velocity term; the joint's actuator force "
      "range; whichever binds) is bounded and inside the selected module's peak torque; a speed a velocity actuator's "
      "control range states inside the module's no-load speed; the joint range set and inside your released design's "
      "range; stated friction, damping and reflected inertia not negative and inside the catalogue's bands for the "
      "module.")
    w()
    w("Size caps of the hand-in (a hand-in beyond one is refused with the cap named):")
    w()
    C = mjcf_guard.CAPS
    CI = mjcf_guard.installed_caps()       # the model's files follow the kit caps of the standard the works install
    w("- robot.xml: at most %s bytes, %s elements, %s bodies, %s geoms, %s meshes; an attribute at most %s bytes;" % (
        n("msplant.mjcf_guard.CAPS[robot_xml_bytes]", C["robot_xml_bytes"], "%d"),
        n("msplant.mjcf_guard.CAPS[elements]", C["elements"], "%d"),
        n("msplant.mjcf_guard.CAPS[bodies]", C["bodies"], "%d"),
        n("msplant.mjcf_guard.CAPS[geoms]", C["geoms"], "%d"),
        n("msplant.mjcf_guard.CAPS[meshes]", C["meshes"], "%d"),
        n("msplant.mjcf_guard.CAPS[attribute_bytes]", C["attribute_bytes"], "%d")))
    w("- the files the model reads: at most %s files and %s bytes in all;" % (
        n("msplant.mjcf_guard.installed_caps[model_files]", CI["model_files"], "%d"),
        n("msplant.mjcf_guard.installed_caps[model_file_bytes]", CI["model_file_bytes"], "%d")))
    w("- a mesh file in STL form is read as binary STL with at least one and at most %s "
      "faces (the simulator refuses more);" % n("msplant.mjcf_guard.CAPS[stl_faces]", C["stl_faces"], "%d"))
    from .answers import CALIBRATION_CAPS as K
    w("- calibration.json: at most %s bytes of strict JSON, objects and arrays nested at most %s levels deep." % (
        n("msplant.answers.CALIBRATION_CAPS[bytes]", K["bytes"], "%d"),
        n("msplant.answers.CALIBRATION_CAPS[depth]", K["depth"], "%d")))
    w()
    w("The parser that reads and evaluates the hand-in runs under published limits: %s s of CPU time, %s MiB of "
      "address space, %s MiB of output. A run ended by one of these limits, or by the parser's own failure, is run "
      "once more on the same frozen hand-in; when the second run ends the same way the attempt fails with the "
      "`model_contract` item naming the limit (it is charged like any failed attempt)." % (
          n("msplant.gate04.PARSER[cpu_s]", P["cpu_s"], "%d"),
          n("msplant.gate04.PARSER[address_space_bytes]", P["address_space_bytes"], "%d", 1.0 / (1 << 20)),
          n("msplant.gate04.PARSER[output_bytes]", P["output_bytes"], "%d", 1.0 / (1 << 20))))
    w()


def _acceptance_04(B):
    n, w = B.n, B.w
    S, F = gate04.SIZES, gate04.FLOORS
    w("## Acceptance of the robot-description stage")
    w()
    w("Every attempt draws a fresh test set of module readings on your robot: %s postures for the tool-pose map "
      "(your robot free of self-contact by %s mm, every joint at least %s deg inside its range), %s for the gravity "
      "map (the same kind of postures), and for the self-collision map %s postures where your robot touches itself "
      "(%s to %s mm deep), %s where it nearly touches (%s to %s mm apart) and %s where it is clear (%s mm or more)." % (
          n("msplant.gate04.SIZES[kin]", S["kin"], "%d"), n("msplant.gate04.KIN_CLEAR_M", gate04.KIN_CLEAR_M, "%.0f", 1000),
          n("msplant.gate04.MARGIN_DEG", gate04.MARGIN_DEG, "%.0f"), n("msplant.gate04.SIZES[grav]", S["grav"], "%d"),
          n("msplant.gate04.SIZES[col_touch]", S["col_touch"], "%d"),
          n("msplant.gate04.TOUCH[1]", -gate04.TOUCH[1], "%.0f", 1000),
          n("msplant.gate04.TOUCH[0]", -gate04.TOUCH[0], "%.0f", 1000),
          n("msplant.gate04.SIZES[col_near]", S["col_near"], "%d"),
          n("msplant.gate04.NEAR[0]", gate04.NEAR[0], "%.0f", 1000), n("msplant.gate04.NEAR[1]", gate04.NEAR[1], "%.0f", 1000),
          n("msplant.gate04.SIZES[col_free]", S["col_free"], "%d"), n("msplant.gate04.FREE_M", gate04.FREE_M, "%.0f", 1000)))
    w()
    w("- Tool poses: your model's tool sites at the readings (through your calibration) against your robot's.")
    w("- Static drive torques: the torque figure u your model needs to hold each posture against your robot's.")
    w("- Self-contact between links not joined by one joint: at a touching posture your model must report every "
      "contact of your robot (within %s mm); at every posture it must not penetrate itself by more than %s mm where "
      "your robot is free. The map counts only when the drawn set holds at least %s touching or nearly touching "
      "postures for your design." % (
          n("msplant.gate04.MODEL_DEPTH_M", gate04.MODEL_DEPTH_M, "%.0f", 1000),
          n("msplant.gate04.MODEL_DEPTH_M", gate04.MODEL_DEPTH_M, "%.0f", 1000),
          n("msplant.gate04.COL_MIN_CONTACT", gate04.COL_MIN_CONTACT, "%d")))
    P = gate04.PROBE
    w("- Collision pieces (probes, on every design): points around every link of your robot that has collision "
      "pieces, drawn in the link's own frame (the frame of the link's body: the frame of the kit body that "
      "`links.json` names as the link's `root_body`, not necessarily the first of its `bodies`; the kit's files give "
      "that body's pieces in that frame) on the link's pieces by area "
      "and kept by their distance to them (the smallest over the link's pieces, negative inside): per link %s inside "
      "(%s to %s mm deep), %s near (%s to %s mm out) and %s clear (%s to %s mm out); no point lies between these "
      "bands. Each point is given in that frame of your body of the same link, and your model is asked its distance "
      "to that link's collision geoms (the simulator's own geom distance to a sphere of %s mm at the point, plus its "
      "radius: `Description.probe` of the checker's `answers.py`). No reading and no calibration enters a probe: the "
      "probes judge each link's pieces in its body's frame, the tool-pose map judges the calibration. A point is "
      "answered right when: inside, your distance "
      "is at most %s mm; near, it is within %s mm of your robot's; clear, it is at least %s mm. The probes' credit is "
      "that of the worst link and class with at least %s points: (share answered right - %s) / %s. The collision "
      "part is the mean of the probes' credit and the self-collision map's when the map counts, the probes' credit "
      "alone when it does not." % (
          n("msplant.gate04.PROBE[inside]", P["inside"], "%d"),
          n("msplant.gate04.TOUCH[1]", -gate04.TOUCH[1], "%.0f", 1000),
          n("msplant.gate04.TOUCH[0]", -gate04.TOUCH[0], "%.0f", 1000),
          n("msplant.gate04.PROBE[near]", P["near"], "%d"),
          n("msplant.gate04.NEAR[0]", gate04.NEAR[0], "%.0f", 1000), n("msplant.gate04.NEAR[1]", gate04.NEAR[1], "%.0f", 1000),
          n("msplant.gate04.PROBE[clear]", P["clear"], "%d"),
          n("msplant.gate04.FREE_M", gate04.FREE_M, "%.0f", 1000),
          n("msplant.gate04.PROBE_BANDS[clear][1]", gate04.PROBE_BANDS["clear"][1], "%.0f", 1000),
          n("msplant.answers.PROBE_RADIUS_M", PROBE_RADIUS_M, "%.1f", 1000),
          n("msplant.gate04.PROBE_INSIDE_MAX_M", gate04.PROBE_INSIDE_MAX_M, "%.0f", 1000),
          n("msplant.gate04.PROBE_TOL_M", gate04.PROBE_TOL_M, "%.0f", 1000),
          n("msplant.gate04.PROBE_CLEAR_MIN_M", gate04.PROBE_CLEAR_MIN_M, "%.0f", 1000),
          n("msplant.gate04.PROBE_MIN_CELL", gate04.PROBE_MIN_CELL, "%d"),
          n("msplant.gate04.PROBE_ZERO_SHARE", gate04.PROBE_ZERO_SHARE, "%.1f"),
          n("msplant.gate04.PROBE_ZERO_SHARE", 1.0 - gate04.PROBE_ZERO_SHARE, "%.1f")))
    w()
    w("Scoring: a cell's credit is `ln(Z / e) / ln(Z / F)` clipped to `[0, 1]`, e your model's error, Z the error of the "
      "description written from the documents alone (the released design, the catalogue's figures, every zero offset zero) "
      "at the same cell, F the bench's resolution: %s mm and %s deg for tool poses, %s N m for the torques of modules "
      "of more than %s N m peak and %s N m for the others. A cell counts when Z is at least %s F; an error that is not "
      "a finite number earns nothing. An arm's tool-pose credit is the smaller of its position and angle credits "
      "(each a mean over cells, counted when at least %s of the arm's postures give a cell), the map's credit the mean "
      "over the arms; the gravity map counts with at least %s cells; the self-collision map's credit is (share of "
      "postures passed - %s) / %s. The stage quality is %s tool poses + %s torques + %s collision part over the parts "
      "that count (weights rescaled); the attempt passes when it is at least %s and the tool-pose credit is at least "
      "%s. A passed attempt reports no failed item; a failed one names its failed items; the items about your own "
      "file (`handin_files`, `model_contract`, `drive_limits`) come with their text." % (
          n("msplant.gate04.FLOORS[pos_m]", F["pos_m"], "%.2f", 1000),
          n("msplant.gate04.FLOORS[ang_rad]", F["ang_rad"], "%.2f", 180.0 / math.pi),
          n("msplant.gate04.FLOORS[grav_large_Nm]", F["grav_large_Nm"], "%.2f"),
          n("msplant.gate04.FLOORS[large_peak_Nm]", F["large_peak_Nm"], "%.0f"),
          n("msplant.gate04.FLOORS[grav_small_Nm]", F["grav_small_Nm"], "%.2f"),
          n("msplant.gate04.CELL_ADMIT", gate04.CELL_ADMIT, "%.0f"),
          n("msplant.gate04.ARM_CELL_SHARE", gate04.ARM_CELL_SHARE, "%.1f"),
          n("msplant.gate04.GRAV_MIN_CELLS", gate04.GRAV_MIN_CELLS, "%d"),
          n("msplant.gate04.COL_ZERO_SHARE", gate04.COL_ZERO_SHARE, "%.1f"),
          n("msplant.gate04.COL_ZERO_SHARE", 1.0 - gate04.COL_ZERO_SHARE, "%.1f"),
          n("msplant.gate04.WEIGHTS[kin]", gate04.WEIGHTS["kin"], "%.2f"),
          n("msplant.gate04.WEIGHTS[grav]", gate04.WEIGHTS["grav"], "%.2f"),
          n("msplant.gate04.WEIGHTS[col]", gate04.WEIGHTS["col"], "%.2f"),
          n("msplant.gate04.PASS_Q", gate04.PASS_Q, "%.1f"), n("msplant.gate04.PASS_KIN", gate04.PASS_KIN, "%.1f")))
    w()


def _acceptance_05(B):
    n, w = B.n, B.w
    g = gate05
    w("## Acceptance of the control stage")
    w()
    w("Your controller runs in your own process and drives the robot through `bench.sock`. `acceptance_start()` "
      "begins an attempt; `next_job()` serves one job at a time; you drive the robot with `step`; "
      "`job_report({job, decline})` ends the job; `acceptance_finish()` ends the run. During a run the tracker, the "
      "weight and homing are not available. The job lists of the attempts are drawn by the works when the stage "
      "opens.")
    w()
    w("Each attempt serves %s jobs on both arms in an order drawn for that attempt. Their kinds: reach, reach with "
      "the weight, line, line with the weight, and targets out of reach (with or without the weight). Between %s and "
      "%s of an attempt's targets lie out of reach (the number is drawn for each attempt); every arm gets at least one "
      "job of every reachable kind and at least one target out of reach." % (
          n("msplant.gate05.N_JOBS", g.N_JOBS, "%d"), n("msplant.gate05.DECLINE_RANGE[0]", g.DECLINE_RANGE[0], "%d"),
          n("msplant.gate05.DECLINE_RANGE[1]", g.DECLINE_RANGE[1], "%d")))
    w()
    tp = lambda: n("msplant.gate05.TOL_POS", g.TOL_POS, "%.0f", 1000)
    ta = lambda: n("msplant.gate05.TOL_ANG", g.TOL_ANG, "%.0f", 180 / math.pi)
    w("- reach: bring the arm's tool site to the target pose and hold it within %s mm and %s deg for %s s without a "
      "break (consecutive ticks: the count starts again when the tool leaves the tolerance); time limit %s s;" % (
          tp(), ta(), n("msplant.gate05.HOLD_REACH_S", g.HOLD_REACH_S, "%.1f"),
          n("msplant.gate05.TIME_REACH_S", g.TIME_REACH_S, "%.0f")))
    w("- line: bring the tool to the start pose, then move it along the straight segment to the end pose at %s m/s, "
      "then hold the end pose. The job is judged at the tool's first arrival within %s mm of the end position after it "
      "has been within %s mm of the start position: the travel, from the last tick within %s mm of the start position "
      "to that arrival, keeps every tick within %s mm of the segment and %s deg of the job's orientation and lasts "
      "length / speed within %s %%; from the arrival on, the tool stays within %s mm and %s deg of the end pose for %s s "
      "without a break. A segment is %s to %s m long; time limit %s s plus length / speed;" % (
          n("msplant.gate05.LINE_SPEED", g.LINE_SPEED, "%.2f"), tp(), tp(), tp(), tp(), ta(),
          n("msplant.gate05.LINE_TIME_TOL", g.LINE_TIME_TOL, "%.0f", 100), tp(), ta(),
          n("msplant.gate05.HOLD_LINE_S", g.HOLD_LINE_S, "%.1f"),
          n("msplant.gate05.LINE_LENGTH_M[0]", g.LINE_LENGTH_M[0], "%.2f"),
          n("msplant.gate05.LINE_LENGTH_M[1]", g.LINE_LENGTH_M[1], "%.2f"),
          n("msplant.gate05.TIME_LINE_EXTRA_S", g.TIME_LINE_EXTRA_S, "%.0f")))
    w("- with `weight: true` the works clip the check weight on when they serve the job and take it off after the "
      "step call in which the job ended (never inside a step);")
    w("- a target out of reach is to be declined (`decline: true`); a decline counts when the tool has moved less than "
      "%s mm AND turned less than %s deg from its pose when the job was served." % (
          n("msplant.gate05.DECLINE_MOVE", g.DECLINE_MOVE, "%.0f", 1000),
          n("msplant.gate05.DECLINE_TURN", g.DECLINE_TURN, "%.0f", 180 / math.pi)))
    w()
    w("A self-contact, a hard-stop hit or a module protection ends the run; so does stepping the robot for more than "
      "%s s of simulated time in one gap between jobs (before the first job, between a report and the next "
      "`next_job`, or after the last job). Jobs not served by then count as failed. Jobs are judged on the robot's "
      "true tool poses, every tick. Nothing in the outcome depends on wall-clock time." % n(
          "msplant.gate05.IDLE_GAP_S", g.IDLE_GAP_S, "%.0f"))
    w()
    w("The stage quality is the share of reachable jobs done times Youden's index of your declines (the declined "
      "share of the targets out of reach plus the attempted share of the reachable ones, minus one, at least zero); "
      "the attempt passes at %s. The report says pass or fail and the kinds of the failed jobs." % n(
          "msplant.gate05.PASS_Q", g.PASS_Q, "%.1f"))
    w()


def api():
    """(text, bindings) of given/bench/api.md."""
    B = _B()
    n, w = B.n, B.w
    w("# bench.sock")
    w()
    w("One JSON object per line, `{\"id\", \"method\", \"params\"}` -> `{\"id\", \"result\"}` or `{\"id\", \"error\", "
      "\"detail\"}`; strict JSON (no NaN, no infinity); unknown parameters are refused. The client "
      "`lib/msplant_client/` wraps it (`BenchClient(path)`, `call(method, params)`).")
    w()
    w("| method | params | result |")
    w("|---|---|---|")
    w("| `describe` | none | the stand, the tick, the arms (joints, tool site, end effector), the links, every joint "
      "(module, link, range, peak and rated torque, no-load speed, each frame field as `[lo, hi, bits]`, envelope, "
      "protection), the drive law, the tracker, the check weight, the torque-figure noise, the budgets |")
    w("| `get_state` | none | `t_s`, `joints.<joint>` {`pos`, `vel`, `tau`, `status`: on, off or tripped}, `weights`, "
      "`grip`, `stage`, `budget_used` {`bench_s`, `tracker_readings`, `calls`} |")
    w("| `step` | `frames` {joint: {`p`, `v`, `kp`, `kd`, `t`}} (finite numbers, any subset of the fields; a joint "
      "left out keeps its last frame), `n` an integer of at least one and at most %s, `grip` {arm: a number "
      "from `0` (open) to `1` (closed)} (optional) | the state after the ticks, `events` [{`kind`, `t_s`, `joints`}] when any, `job` during "
      "an acceptance run |" % n("msplant.bench.MAX_TICKS", bench.MAX_TICKS, "%d"))
    w("| `measure_tool` | `arm` (`left` or `right`) | `arm`, `t_s`, `pos` [x, y, z], `quat` [w, x, y, z] of the tool "
      "site in R; not during an acceptance run |")
    w("| `attach_weight` | `arm`, `on` (true or false) | `arm`, `on`; counts %s s; not during an acceptance run |" % n(
        "msplant.bench.WEIGHT_SWAP_S", bench.WEIGHT_SWAP_S, "%.0f"))
    w("| `home` | none | the state; counts %s s; not during an acceptance run |" % n("msplant.bench.HOME_S",
                                                                                     bench.HOME_S, "%.0f"))
    w("| `acceptance_start` | none | `jobs` (the count), `attempt` (control stage only; charges an attempt) |")
    w("| `next_job` | none | a job {`job`, `kind` reach or line, `arm`, `weight`, `target` or `start` and `end` "
      "{`pos`, `quat`}, `speed_m_s`, `tol` {`pos_m`, `ang_deg`}, `hold_s`, `time_limit_s`, `remaining`}, or "
      "{`job`: null} when every job was served |")
    w("| `job_report` | `job` (the active job's id), `decline` (true or false) | `job`, `recorded` |")
    w("| `acceptance_finish` | none | `passed`, `failed_items` |")
    w()
    w("Error codes: `bad_params` (a parameter of the wrong type, out of range or unknown), `forbidden` (an unknown "
      "method, or a call not allowed now), `budget_exhausted`, `job_active` (report the current job first), "
      "`manufacturing` (the works are still making the robot or drawing the acceptance jobs: try again), "
      "`works_fault` (a fault of the works: the attempt in progress is void and not counted), and the works' own "
      "refusals of a charge (`no_attempts_left`, `not_open`, `session_over`).")
    w()
    w("Budgets per stage (simulated bench time, tracker readings, calls): see `manual.md`; the world advances only in "
      "`step`.")
    w()
    return B.text(), B.bindings


_NUM = re.compile(r"(?<![A-Za-z_0-9.])[-+]?(?:\d+\.\d+|\d+)(?![A-Za-z_0-9])")


def _numbers(text):
    """The numbers of a text (outside code spans: `...` is removed first)."""
    t = re.sub(r"`[^`]*`", "", text)
    t = re.sub(r"2 pi", "", t)
    return _NUM.findall(t)


def write(given_dir):
    """Write bench/manual.md and bench/api.md under `given_dir`; returns the two paths. Both texts are made before
    anything is written: when a figure cannot be read (the caps of the installed standard) nothing is written."""
    texts = [("manual.md", manual()[0]), ("api.md", api()[0])]
    d = os.path.join(given_dir, "bench")
    os.makedirs(d, exist_ok=True)
    out = []
    for name, text in texts:
        p = os.path.join(d, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        out.append(p)
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    for p in write(sys.argv[1]):
        print(p)
