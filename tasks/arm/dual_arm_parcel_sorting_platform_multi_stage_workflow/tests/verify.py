"""The verifier of the multi-stage workflow task (run by tests/test.sh as root in the separate verifier sandbox).

  1. Clears the agent's account with the benchmark kit (every process of it stopped; its supervisord programs off),
     so nothing the agent's account left can act while the grader runs.
  2. msworks.verify.evaluate on the restored record (/var/lib/msworks) with this folder's works configuration, task
     secret and hidden data, the gate plugins of the grader's own copy of the works (MSWORKS_VERIFY_WORKS), in the
     real regime, bound to the engine's episode: the ledger and the sealed record authenticated, every kept archive
     digested, the re-computable gates run again (their children as the parser account), the deployment graded (the
     frozen program as the runner account, or the live record), the score.
  3. Writes the verdict (reward, flat metrics, the progress record, the diagnostic) through ale_verify and exits with
     msworks' exit code (3 for an error of the task). The metrics carry the metric tests/anchor.json declares,
     `workflow_score` (DECLARED_METRIC): the reward itself (0.0 for an error of the task).
"""
import json
import os
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
WORKS = os.environ.get("MSWORKS_VERIFY_WORKS") or os.path.join(HERE, "works")
STATE_DIR = "/var/lib/msworks"
CONFIG = os.path.join(HERE, "works.json")
SECRET = os.path.join(HERE, "secret.hex")
HIDDEN = os.path.join(HERE, "hidden")
sys.path.insert(0, HERE)
sys.path.insert(0, WORKS)
# the metric tests/anchor.json declares (`metric`): the reward itself, written beside it into the verdict's metrics
DECLARED_METRIC = "workflow_score"


def _clear_agent():
    try:
        from robotics_grader import clear_agent_account
        return clear_agent_account(user=os.environ.get("ALE_AGENT_USER", "user"))
    except Exception as exc:  # noqa: BLE001  (recorded in the diagnostic; never a score)
        return {"error": "%s: %s" % (type(exc).__name__, exc)}


def _declare(res):
    """the declared metric beside the reward: the same unrounded number that msworks writes as `reward` and as
    `metrics.reward_exact`; never raises (a result without metrics, or one that holds the name, stays scored)"""
    try:
        metrics = res.get("metrics")
        if isinstance(metrics, dict):
            metrics[DECLARED_METRIC] = res.get("reward")
    except Exception:  # noqa: BLE001  (the verdict is written as it is)
        pass
    return res


def main():
    cleared = _clear_agent()
    from msworks.verify import evaluate, exit_code, write_result
    try:
        res = evaluate(CONFIG, STATE_DIR, SECRET, HIDDEN, require_regime="real", plugin_path=[WORKS],
                       episode_id=os.environ.get("ALE_EPISODE_ID"))
    except Exception:  # noqa: BLE001  (an error of the task: reward 0, exit 3)
        tb = traceback.format_exc()[-4000:]
        print(tb, file=sys.stderr)
        res = {"reward": 0.0, "metrics": {"task_error": 1.0, DECLARED_METRIC: 0.0},
               "task_error": {"code": "verifier_raised", "detail": tb}, "progress": None,
               "diagnostic": {"verifier_raised": tb}}
        try:
            write_result(res)
        except Exception:  # noqa: BLE001
            import ale_verify
            ale_verify.write({"reward": 0.0, "metrics": {"task_error": 1.0, DECLARED_METRIC: 0.0}})
        return 3
    diag = res.setdefault("diagnostic", {})
    if isinstance(diag, dict):
        diag["agent_account_cleared"] = json.loads(json.dumps(cleared, default=str))
    _declare(res)
    write_result(res)
    return exit_code(res)


if __name__ == "__main__":
    sys.exit(main())
