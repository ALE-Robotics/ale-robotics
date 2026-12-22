"""The cell's wire: every call's parameters and the error codes, checked before anything acts.

`check_params(method, params, params_table=PARAMS)` -> None, or the error reply `{"error": code, "detail": text}` of the
first parameter that is missing, unknown, of the wrong type or out of its range. The details are fixed texts (`ERRORS`,
`PRACTICE_ERRORS`, `PARAMS`): nothing the agent sends is echoed back. `error(code)` builds an error reply of the
graded cell, `practice_error(code)` one of the practice cell. The cell's manual and its call reference are printed from
these tables (`manual.py`).

Two sockets speak this wire: the graded cell (`cell.sock`, `PUBLIC_METHODS`, `PARAMS`, `ERRORS`) and the practice cell
(`practice.sock`, `PRACTICE_METHODS`, `PRACTICE_PARAMS`, `PRACTICE_ERRORS`). The calls that drive a run are the same
on both, with the same parameters.
"""
import math

__all__ = ["PUBLIC_METHODS", "PRACTICE_METHODS", "POLLS", "RUN_METHODS", "ROBOT_NAMES", "CAMERA_NAMES", "MODES", "ENCODINGS",
           "LIMITS", "PARAMS", "PRACTICE_PARAMS", "ERRORS", "PRACTICE_ERRORS", "RUN_BEGIN_REFUSALS", "PRACTICE_BEGIN_REFUSALS",
           "HIDDEN_KINDS", "check_params", "error", "practice_error"]

# the requests that ask a cell for nothing (never a move): answered by both sockets, never counted as forbidden
POLLS = ("status", "ping", "describe", "help")
# the calls that drive a run (`episode.CellEpisode`): the same on both sockets
RUN_METHODS = ("describe", "get_state", "set_control", "command", "step", "get_camera")
PUBLIC_METHODS = ("status", "ping", "help", "start", "describe", "get_state", "set_control", "command", "step", "get_camera",
                  "inspect", "finish")
PRACTICE_METHODS = PUBLIC_METHODS
ROBOT_NAMES = ("left", "right")
CAMERA_NAMES = ("top", "wrist_left", "wrist_right")
MODES = ("joint", "cartesian")
ENCODINGS = ("png", "zlib")
# the ranges of the numbers the agent sends
LIMITS = {"stiffness_scale": [0.2, 1.0], "width_m": [0.0, 0.08], "n_ticks": [1, 500], "joint_rad": [-6.2832, 6.2832],
          "tcp_pos_m": [-2.0, 2.0], "quat_norm": [0.001, 1000.0], "token_chars": 256}
Q_LEN, POS_LEN, QUAT_LEN = 7, 3, 4

# the works' own parameters (not printed in the agent's manual, not listed in a reply)
HIDDEN_KINDS = ("token",)
# per method: {param: (kind, required, the text of a bad value)}; the texts are printed from LIMITS


def _n(v):
    return ("%d" % v) if float(v).is_integer() else ("%g" % v)


def _rng(key, unit=""):
    lo, hi = LIMITS[key]
    return "[%s, %s]%s" % (_n(lo), _n(hi), unit)


PARAMS = {
    "status": {},
    "start": {"oracle_token": ("token", False, "a string of at most %d characters" % LIMITS["token_chars"])},
    "describe": {},
    "get_state": {},
    "set_control": {"robot": ("robot", True, "one of " + ", ".join(ROBOT_NAMES)),
                    "mode": ("mode", False, "one of " + ", ".join(MODES)),
                    "stiffness_scale": ("stiffness", False, "a number in " + _rng("stiffness_scale"))},
    "command": {"robot": ("robot", True, "one of " + ", ".join(ROBOT_NAMES)),
                "q": ("q", False, "%d joint angles in rad, each in %s" % (Q_LEN, _rng("joint_rad"))),
                "tcp_pos": ("pos", False, "%d numbers in m (the cell's frame), each in %s" % (POS_LEN, _rng("tcp_pos_m"))),
                "tcp_quat": ("quat", False, "%d numbers (w, x, y, z) of a norm in %s" % (QUAT_LEN, _rng("quat_norm"))),
                "width": ("width", False, "a number in %s" % _rng("width_m", " m"))},
    "step": {"n_ticks": ("ticks", False, "an integer in " + _rng("n_ticks"))},
    "get_camera": {"name": ("camera", False, "one of " + ", ".join(CAMERA_NAMES)),
                   "depth": ("bool", False, "true or false"),
                   "encoding": ("encoding", False, "one of " + ", ".join(ENCODINGS))},
    "inspect": {},
    "finish": {},
    "ping": {},
    "help": {},
    "get_state_privileged": {},
    "describe_privileged": {},
    "reference_assemble": {},
}
# the practice cell: the same calls; its start takes no parameter, and it has no privileged call
PRACTICE_PARAMS = {k: v for k, v in PARAMS.items() if k in PRACTICE_METHODS}
PRACTICE_PARAMS["start"] = {}

ERRORS = {
    "bad_request": "one JSON object a line: {\"id\", \"method\", \"params\"}",
    "bad_params": "a parameter is missing, unknown, of the wrong type or out of its range",
    "forbidden": "not a method of the cell",
    "not_started": "no run in progress: start the run of the kit on the bench first",
    "no_kit": "no kit of the released design is on the bench",
    "already_started": "the run of this kit is in progress",
    "run_over": "this kit's run has ended; order another kit from the works",
    "window_closed": "the session's last minutes: the works start no further run",
    "kit_replaced": "the works hold another kit on the bench; this run has ended",
    "works_fault": "a fault of the works: this kit's run has ended; what it costs is the works' rule on their own faults "
                   "(given/works/manual.md)",
    "wrong_mode": "the target needs the other control mode (q: joint; tcp_pos and tcp_quat: cartesian)",
    "pose_pair": "tcp_pos and tcp_quat go together",
    "episode_over": "this kit's run has ended",
    "camera_budget": "the run's camera frames are spent",
    "camera_unavailable": "the camera gave no frame; try again",
    "graded_run": "this is the graded cell: nothing is inspected before a graded run ends; inspect() answers on the "
                  "practice cell (practice.sock)",
    # the works' refusals of a run's beginning (the cell builds nothing of the run)
    "not_on_the_bench": "the kit is no longer the one on the bench: see status()",
    "release_in_review": "a release under review will replace the kit on the bench: no run begins now and nothing is "
                         "charged; if the release fails, start again",
    "practice_running": "a practice run is open: finish it on the practice cell first (one run at a time in the works)",
    "manufacturing": "the works are still making a kit: try again in a moment",
    "session_over": "the session's time is over",
    "not_open": "the assembly stage is not open",
    "works_fault_closed": "faults of the works closed the session's chain: no run begins",
}
# the codes of the works' refusal of a graded run's beginning that the cell passes on (with ERRORS' texts)
RUN_BEGIN_REFUSALS = ("not_on_the_bench", "release_in_review", "practice_running", "manufacturing", "window_closed",
                      "session_over", "not_open", "works_fault_closed")

# the practice cell's codes: its own words where a code means something else there than on the graded cell
PRACTICE_ERRORS = {
    "bad_request": ERRORS["bad_request"],
    "bad_params": ERRORS["bad_params"],
    "forbidden": "not a method of the practice cell",
    "not_started": "no practice run is open and no end report is kept: start one",
    "already_started": "a practice run is in progress: finish it first",
    "run_over": "this practice run has ended: inspect() gives its end report; start begins the next practice run",
    "wrong_mode": ERRORS["wrong_mode"],
    "pose_pair": ERRORS["pose_pair"],
    "episode_over": "this practice run has ended",
    "camera_budget": "the practice run's camera frames are spent",
    "camera_unavailable": ERRORS["camera_unavailable"],
    "works_fault": "a fault of the practice cell itself: this practice run has ended and is refunded (its simulated "
                   "time and frames are given back)",
    # the works' refusals of a practice run's beginning (nothing of the run is built)
    "practice_running": "the works hold a practice run open: finish it first",
    "graded_run": "a graded kit's run is in progress on the cell: practice begins again once that run has ended",
    "practice_spent": "the practice allowance is spent (its practice kits, simulated time or frames): see the works' "
                      "status()",
    "no_release": "no design release is in force: practice needs a released design",
    "not_open": ERRORS["not_open"],
    "window_closed": ERRORS["window_closed"],
    "session_over": ERRORS["session_over"],
    "works_fault_closed": ERRORS["works_fault_closed"],
}
PRACTICE_BEGIN_REFUSALS = ("practice_running", "graded_run", "practice_spent", "no_release", "not_open", "window_closed",
                           "session_over", "works_fault_closed")


def error(code, detail=None):
    return {"error": code, "detail": detail if detail is not None else ERRORS.get(code, "")}


def practice_error(code, detail=None):
    return {"error": code, "detail": detail if detail is not None else PRACTICE_ERRORS.get(code, "")}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _nums(v, n, lo, hi):
    return isinstance(v, list) and len(v) == n and all(_num(x) and lo <= float(x) <= hi for x in v)


def _ok(kind, v):
    if kind == "robot":
        return isinstance(v, str) and v in ROBOT_NAMES
    if kind == "mode":
        return isinstance(v, str) and v in MODES
    if kind == "camera":
        return isinstance(v, str) and v in CAMERA_NAMES
    if kind == "encoding":
        return isinstance(v, str) and v in ENCODINGS
    if kind == "bool":
        return isinstance(v, bool)
    if kind == "stiffness":
        return _num(v) and LIMITS["stiffness_scale"][0] <= float(v) <= LIMITS["stiffness_scale"][1]
    if kind == "width":
        return _num(v) and LIMITS["width_m"][0] <= float(v) <= LIMITS["width_m"][1]
    if kind == "ticks":
        return isinstance(v, int) and not isinstance(v, bool) and LIMITS["n_ticks"][0] <= v <= LIMITS["n_ticks"][1]
    if kind == "q":
        return _nums(v, Q_LEN, *LIMITS["joint_rad"])
    if kind == "pos":
        return _nums(v, POS_LEN, *LIMITS["tcp_pos_m"])
    if kind == "quat":
        if not _nums(v, QUAT_LEN, -LIMITS["quat_norm"][1], LIMITS["quat_norm"][1]):
            return False
        n = math.sqrt(sum(float(x) * float(x) for x in v))
        return LIMITS["quat_norm"][0] <= n <= LIMITS["quat_norm"][1]
    if kind == "token":
        return isinstance(v, str) and 0 < len(v) <= LIMITS["token_chars"]
    return False


def check_params(method, params, params_table=None):
    """None when the call's parameters are good, else its error reply (bad_params with the parameter's fixed text)"""
    spec = (PARAMS if params_table is None else params_table).get(method)
    if spec is None:
        return error("forbidden")
    if not isinstance(params, dict):
        return error("bad_params")
    for k in params:
        if not isinstance(k, str) or k not in spec:
            shown = sorted(x for x, v in spec.items() if v[0] not in HIDDEN_KINDS)
            return error("bad_params", "unknown parameter (the parameters of %s: %s)" % (method, ", ".join(shown) or "none"))
    for k, (kind, req, text) in spec.items():
        if k not in params:
            if req:
                return error("bad_params", "%s: missing (%s)" % (k, text))
            continue
        if not _ok(kind, params[k]):
            return error("bad_params", "%s: %s" % (k, text))
    return None
