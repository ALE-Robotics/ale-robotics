"""Deterministic second-cohort admission and selection from two authenticated measurements."""
from collections import Counter
import hashlib
import math

PRIMARY = ("unseen_clutter_free", "curtain_pruning")
OTHER = ("nominal_arm", "person_shallow", "person_seen_only", "person_slow")


def rank(key, purpose, index):
    return hashlib.sha256(f"{key}/{purpose}/{index}".encode()).hexdigest()


def admission(a, b):
    trace = a["progress_trace"]
    quota = math.floor(trace[26] * 1000) / 1000 if len(trace) >= 27 else 0.
    if a != b:
        return False, quota, "different repetitions"
    if a["breach"] or a["contact"]:
        return False, quota, "safety incident"
    if quota < 0.3:
        return False, quota, "below minimum quota"
    if a["progress"] < quota:
        return False, quota, "progress fell below quota"
    return True, quota, "eligible"


def select(rows, key, rehearsal):
    targets = dict(nominal=6, empty=2, stress=4) if rehearsal else dict(nominal=24, empty=8, stress=16)
    required = 1 if rehearsal else 4
    eligible = [i for i, r in enumerate(rows) if r["eligible"]]
    modes = Counter()
    scenarios = Counter()
    chosen = []

    def catches(index, name):
        result = rows[index]["shortcuts"][name]
        return bool(result["contact"] or result["breach"])

    def take(index):
        row = rows[index]
        if index not in chosen and modes[row["mode"]] < targets[row["mode"]] and scenarios[row["scenario"]] < 4:
            chosen.append(index)
            modes[row["mode"]] += 1
            scenarios[row["scenario"]] += 1

    for name in sorted(PRIMARY, key=lambda k: (sum(catches(i, k) for i in eligible), k)):
        for i in sorted(eligible, key=lambda j: rank(key, name, j)):
            if sum(catches(k, name) for k in chosen) >= required:
                break
            if catches(i, name):
                take(i)
        if sum(catches(k, name) for k in chosen) < required:
            raise ValueError("insufficient mutation coverage")
    for mode in ("empty", "stress", "nominal"):
        for i in sorted(eligible, key=lambda j: rank(key, mode, j)):
            if rows[i]["mode"] == mode:
                take(i)
    if modes != targets:
        raise ValueError("unfilled mode quota")
    return sorted(chosen, key=lambda i: rank(key, "final", i))
