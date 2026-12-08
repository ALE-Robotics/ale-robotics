"""Score measured completion, retaining aborted layouts in the denominator."""

from robotics_grader import measured_rewards, read_anchor


def score_verdict(left, right, episodes, aborted, lock):
    if episodes <= 0 or not (0 <= left <= 6 * episodes and 0 <= right <= 7 * episodes):
        raise ValueError("invalid completion counts")
    metric = (left + right) / (13 * episodes)
    anchor, _ = read_anchor()
    return measured_rewards(
        metric, metric_name="completion_fraction", anchor_recorded=anchor is not None,
        locks_ok=bool(lock["match_lock_ok"]),
        extra={"left": left, "right": right,
               "left_total": 6 * episodes, "right_total": 7 * episodes,
               "episodes": episodes, "episodes_aborted": aborted, **lock},
    )


def diagnostic_verdict(left, right, aborted):
    """Public-layout diagnostics never award the formal benchmark reward."""
    return {"rewards": {"reward": 0.0}, "metrics": {
        "diagnostic_only": 1, "diagnostic_completion_fraction": (left + right) / 13,
        "left": left, "right": right, "left_total": 6, "right_total": 7,
        "episodes": 1, "episodes_aborted": aborted,
    }}
