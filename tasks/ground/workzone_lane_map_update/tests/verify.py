"""Verify a static JSON map patch without executing any submitted code."""

import json
import os
import stat
from collections import Counter

from independent import fixed_episode
from score import score_case


def evaluate(patches, episode):
    results = {}
    passed = Counter()
    totals = Counter()
    for case_id, case in episode.items():
        patch = patches.get(case_id)
        result = score_case(case["prior"], case["truth"], patch)
        variant = case["truth"]["variant"]
        group = "unchanged" if variant == "shoulder_work" else "changed"
        if group == "unchanged" and patch != {"close": [], "add": []}:
            result["passed"] = False
            if "diagnosis" in result:
                result["diagnosis"]["primary"] = "unnecessary_control_edit"
        totals[group] += 1
        passed[group] += int(result["passed"])
        results[case_id] = {"variant": variant, **result}
    score = (passed["changed"] / totals["changed"]) * (passed["unchanged"] / totals["unchanged"])
    causes = Counter(row.get("diagnosis", {}).get("primary", "invalid_or_missing_patch")
                     for row in results.values() if row["variant"] != "shoulder_work")
    gaps = Counter(row.get("diagnosis", {}).get("new_gap", {}).get("result", "invalid_or_missing_patch")
                   for row in results.values() if row["variant"] == "relocated_access")
    diagnostic = {"cases": results, "passed": dict(passed), "totals": dict(totals),
                  "changed_outcomes": dict(causes), "new_gap_outcomes": dict(gaps)}
    return score, diagnostic


MAX_BYTES = 16 * 1024 * 1024


def invalid_constant(_):
    """Reject nonstandard numeric literals even when they occur within just one site."""
    raise ValueError("Not a JSON number")


def read_document(home):
    flags = os.O_RDONLY | os.O_NOFOLLOW
    home_fd = os.open(home, flags | os.O_DIRECTORY)
    try:
        directory = os.open("submission", flags | os.O_DIRECTORY, dir_fd=home_fd)
        try:
            fd = os.open("submission.json", flags | os.O_NONBLOCK, dir_fd=directory)
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                    raise ValueError("Expected a regular submission.json up to 16 MiB")
                data = stream.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise ValueError("Submission exceeds 16 MiB")
                return json.loads(data.decode("utf-8"), parse_constant=invalid_constant)
        finally:
            os.close(directory)
    finally:
        os.close(home_fd)


def verify():
    from robotics_grader import ratio_rewards, read_anchor, stage_config, write_verdict, zero_verdict

    config = stage_config()
    anchor, meta = read_anchor()
    try:
        document = read_document(os.environ.get("ALE_HOME", "/home/user"))
        if not isinstance(document, dict) or set(document) != {"patches"} or not isinstance(document["patches"], dict):
            raise ValueError("Expected a JSON object with a patches object")
    except (OSError, ValueError, RecursionError, OverflowError, MemoryError):
        write_verdict(zero_verdict(reason="invalid submission", anchored=anchor is not None))
        return

    episode = fixed_episode()
    patches = document["patches"]
    if set(patches) - set(episode):
        write_verdict(zero_verdict(reason="Submission includes unknown case IDs", anchored=anchor is not None))
        return
    measured, detail = evaluate(patches, episode)
    verdict = ratio_rewards(measured, anchor, cap=config.get("scoring_cap", 1.5), higher_is_better=True,
                            metric_name=meta["metric"], full_at=meta["full_at"])
    public = {key: detail[key] for key in ("passed", "totals")}
    write_verdict(verdict, diagnostic=json.dumps(public, separators=(",", ":")))


if __name__ == "__main__":
    verify()
