"""Combine the two already-validated measurements, after their respective gates."""
import math
from robotics_grader import measured_rewards


def combine(offline_reward, online_reward, recorded=False):
    for value in (offline_reward, online_reward):
        if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError("invalid item measurement")
    return measured_rewards(
        (offline_reward + online_reward) / 2,
        metric_name="dual_mode_score",
        extra={"offline_measured": offline_reward, "online_measured": online_reward},
        anchor_recorded=recorded,
    )
