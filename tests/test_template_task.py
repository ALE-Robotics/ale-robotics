"""The shipped task template — what contributors copy — keeps its promises.

These are the rehearsal findings of 2026-09-02, pinned (paths as of the Harbor layout,
2026-11-03): the probe wire is indistinguishable (step index `t`, never a probe marker),
the two environment copies are byte-identical, `environment/setup/setup.sh` stages
`payload/` without naming its files, the manifest's platform hint lists the benchmark's own
platform keys, no file of the template or the kit names the repository's gate tool (the
docs say how to run it), and the instruction states what the kit actually enforces (cwd,
READY deadline, repeated-`t` semantics). Since 2026-12-03 the reward is the task's metric as
measured: the template's metric is a score in [0, 1] (goal progress, not a distance), its
grader and its practice grader compute the same number, the instruction says that this
number is the reward, and tests/anchor.json is the record of the reference solution.
"""

from __future__ import annotations

import importlib.util
import json
import math
import re
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = REPO_ROOT / "templates" / "task"
KIT = REPO_ROOT / "shared" / "robotics_grader"
# The benchmark's platform keys: this repository's own vocabulary, not the website's.
PLATFORM_KEYS = [entry["key"] for entry in
                 json.loads((REPO_ROOT / "tasks" / "platforms.json").read_text(encoding="utf-8"))]

CONTRIBUTOR_FACING = ["task.toml", "instruction.md", "environment/Dockerfile",
                      "environment/setup/setup.sh", "tests/test.sh", "tests/verify.py",
                      "tests/anchor.json", "tests/env.py", "solution/solve.sh",
                      "solution/solver.py", "environment/setup/payload/template_env.py",
                      "environment/setup/payload/practice_grader/grade.py"]


def _text(rel: str) -> str:
    return (TEMPLATE / rel).read_text()


# --------------------------------------------------------------------------- #
# the probe wire
# --------------------------------------------------------------------------- #
def test_no_probe_marker_anywhere_on_the_agent_facing_surface():
    """Neither the instruction, the practice grader nor the kit ever says `"probe"` on
    the wire; a solver has nothing to key on."""
    for rel in ("instruction.md", "environment/setup/payload/practice_grader/grade.py",
                "solution/solver.py"):
        assert '"probe"' not in _text(rel), rel
    for path in KIT.glob("*.py"):
        src = path.read_text()
        assert 'message["probe"]' not in src and '"probe": True' not in src, path.name
        assert "probe=True" not in src, path.name


def test_instruction_states_the_wire_the_kit_speaks():
    text = _text("instruction.md")
    assert '{"type": "act", "t": 0, "obs": [x, y, vx, vy, gx, gy]}' in text
    assert '{"obs": {"obs"' not in text          # the double nesting is gone
    assert "same `t`" in text
    assert "do not advance the episode" in text
    assert "do not count requests as steps" in text
    assert "/home/user/submission" in text and "working directory" in text
    assert "/opt/venv/bin/python3" in text and "numpy" in text


def test_instruction_says_the_reward_is_the_metric_itself():
    """The agent is told what is measured and that this number, between 0 and 1, is its reward.
    Nothing in the instruction speaks of a reference solution, of a result relative to one, or
    of a reward that saturates."""
    text = " ".join(_text("instruction.md").split())
    assert "goal progress" in text and "a number between 0 and 1" in text
    assert "higher is better" in text and "that number is your reward" in text
    for gone in ("reference", "saturates?", "not disclosed", "full credit", "lower is better",
                 "anchor", "ratio"):
        assert not re.search(rf"\b{gone}\b", text, re.IGNORECASE), gone


def test_instruction_quotes_the_kits_real_deadlines():
    """The READY deadline is READY_TIMEOUT_FACTOR step deadlines; the instruction must
    quote the product of the real config and the real factor, not a remembered number."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("kit_solver", KIT / "solver.py",
                                                  submodule_search_locations=[])
    factor = int(re.search(r"^READY_TIMEOUT_FACTOR = (\d+)", (KIT / "solver.py").read_text(),
                           re.MULTILINE).group(1))
    step = json.loads(_text("tests/grader_config.json"))["step_timeout_s"]
    text = _text("instruction.md")
    assert f"within {step * factor} s" in text, (step, factor)
    assert f"within {step} s" in text
    grade = _text("environment/setup/payload/practice_grader/grade.py")
    assert f"STEP_TIMEOUT_S = {float(step)}" in grade
    assert f"READY_TIMEOUT_S = {factor} * STEP_TIMEOUT_S" in grade
    assert spec is not None


def test_verify_loop_owns_t_and_probes_through_the_lock():
    src = _text("tests/verify.py")
    assert "for t in range(env.max_steps)" in src
    assert "lock.probe(solver, t, obs)" in src
    assert "solver.act(t, obs)" in src
    assert "probe=True" not in src and '{"obs": obs}' not in src


def _load(rel: str, name: str):
    """A module of the template, imported without leaving a `__pycache__` in its folder (a
    task folder's digest covers every file in it)."""
    spec = importlib.util.spec_from_file_location(name, TEMPLATE / rel)
    module = importlib.util.module_from_spec(spec)
    saved, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = saved
    return module


def _goal_progress(policy, seed: int) -> float:
    """One episode's goal progress, computed here from the environment alone: at every step
    the fraction of the starting distance to the goal that is closed, averaged."""
    env = _load("tests/env.py", "template_env_under_test").TemplateReach()
    obs = env.reset(seed)
    start = math.sqrt((obs[0] - obs[4]) ** 2 + (obs[1] - obs[5]) ** 2)     # as the graders take it
    total = 0.0
    for _ in range(env.max_steps):
        obs, reward, _ = env.step(policy(obs))
        total += max(0.0, 1.0 - (-reward) / start)
    return total / env.max_steps


def test_the_template_metric_is_a_score():
    """Goal progress is a number in [0, 1] where 1 is a perfect result: standing still scores
    0, the reference controller scores well below 1 (which is why the template is the worked
    example of a reference solution below 1), and a slower controller scores less."""
    reference = _load("solution/solver.py", "template_reference_solver").act
    seeds = [11, 22, 33, 44, 55, 2 ** 63 + 12345, 2 ** 64 - 1]
    scores = [_goal_progress(reference, seed) for seed in seeds]
    assert all(0.85 < score < 0.92 for score in scores), scores
    assert all(_goal_progress(lambda obs: [0.0, 0.0], seed) == 0.0 for seed in seeds)

    def slow(obs):
        x, y, vx, vy, gx, gy = obs
        return [max(-1.0, min(1.0, 0.6 * (gx - x) - 0.8 * vx)),
                max(-1.0, min(1.0, 0.6 * (gy - y) - 0.8 * vy))]

    assert all(0.0 < _goal_progress(slow, seed) < score for seed, score in zip(seeds, scores))


def test_the_graders_take_the_starting_distance_as_the_environment_computes_it():
    """`math.hypot` can differ from the environment's `math.sqrt(dx ** 2 + dy ** 2)` in the
    last bit, and a policy that never moves would then measure about 1e-17 instead of the 0
    the texts promise. Both graders use the environment's formula, as `_goal_progress` here."""
    assert ("distance = math.sqrt((self.x - self.gx) ** 2 + (self.y - self.gy) ** 2)"
            in _text("tests/env.py"))
    for rel in ("tests/verify.py", "environment/setup/payload/practice_grader/grade.py"):
        src = _text(rel)
        assert "math.sqrt((obs[0] - obs[4]) ** 2 + (obs[1] - obs[5]) ** 2)" in src, rel
        assert "hypot" not in src, rel


def test_verify_scores_the_metric_as_measured():
    """The grader hands its own metric to `measured_rewards`, under the name the practice
    grader prints: no reference value, cap or `full_at` is part of the score, and nothing
    reads a `ratio` off the verdict (the kit reports none)."""
    src = _text("tests/verify.py")
    assert "measured_rewards(" in src and 'metric_name="mean_goal_progress"' in src
    assert "anchor_recorded=anchor is not None" in src
    assert "ratio_rewards" not in src and '"ratio"' not in src
    for gone in ("scoring_cap", "full_at", "higher_is_better", "mean_goal_distance"):
        assert gone not in src, gone
    assert "scoring_cap" not in json.loads(_text("tests/grader_config.json"))
    # the grader's per-step progress is the formula above, floored and capped
    namespace: dict = {}
    exec(re.search(r"^def _progress\(.*?(?=^\S)", src, re.MULTILINE | re.DOTALL).group(0), namespace)
    progress = namespace["_progress"]
    assert [progress(d, 2.0) for d in (0.0, 0.5, 2.0, 3.0)] == [1.0, 0.75, 0.0, 0.0]
    assert progress(0.0, 0.0) == 1.0 and progress(1.0, 0.0) == 0.0


def test_the_anchor_is_the_record_of_the_reference_solution():
    """Shipped unrecorded (`value` null, the metric a `TODO`), with the tolerance of a
    re-validation and a note that says what the file is and how the gate reads it."""
    anchor = json.loads(_text("tests/anchor.json"))
    assert (anchor["metric"], anchor["direction"], anchor["value"]) == ("TODO", "higher", None)
    assert 0.9 <= anchor["full_at"] < 1.0
    note = anchor["note"]
    for said in ("No score is computed from it", "`value` x `full_at`", "needs_anchor", "built",
                 "oracle_not_full", "below 0.995", "the gate decides", "[0, 1]"):
        assert said in note, said
    for gone in ("saturat", "ratio", "denominator", "positive scale", "direction lower"):
        assert gone not in note.lower(), gone


def test_practice_grader_speaks_the_same_wire_with_repeated_t():
    src = _text("environment/setup/payload/practice_grader/grade.py")
    assert '{"type": "act", "t": t, "obs": obs}' in src
    assert "REPEAT_STEPS" in src and "perturbed" in src
    assert "queue.Queue" in src and "threading.Thread" in src   # real deadlines, not readline()
    for leak in ("anchor", "robotics_grader", "tests/", "verify/"):
        assert leak not in src, leak
    # it prints the metric the grader computes, under the same name, and calls it nothing else
    assert '"metric": "mean_goal_progress"' in src and '"raw_value"' in src
    assert "max(0.0, 1.0 - distance / start)" in src
    for label in ('"score"', '"ratio"', '"reward":', '"direction"'):
        assert label not in src, label


# --------------------------------------------------------------------------- #
# the two environment copies
# --------------------------------------------------------------------------- #
def test_grader_env_and_agent_dev_env_are_byte_identical():
    """The agent develops against exactly the dynamics it is scored on. Edit one, copy."""
    assert (TEMPLATE / "tests" / "env.py").read_bytes() == \
        (TEMPLATE / "environment" / "setup" / "payload" / "template_env.py").read_bytes()


def test_setup_stages_payload_without_naming_its_files():
    src = _text("environment/setup/setup.sh")
    assert "cp -r payload/." in src
    assert 'for entry in payload/*' in src and "chown -R" in src
    for hardcoded in ("template_env.py", "practice_grader"):
        assert hardcoded not in src, hardcoded


# --------------------------------------------------------------------------- #
# the manifest, the verify entry and the maintainers' tooling
# --------------------------------------------------------------------------- #
def test_task_toml_platform_hint_lists_the_platform_keys():
    text = _text("task.toml")
    listed = [k for k in PLATFORM_KEYS if re.search(rf"\b{k}\b", text)]
    assert listed == PLATFORM_KEYS, set(PLATFORM_KEYS) - set(listed)
    assert "drone" not in text
    assert "tasks/platforms.json" in text
    assert "needs a maintainer" in text
    manifest = tomllib.loads(text)
    assert manifest["metadata"] == {"platform": "TODO"}   # direction and metric are retired


def test_task_toml_names_the_benchmark_org_and_the_scaffold_org_to_replace():
    """The identity is `grounded-intelligence-initiative/<slug>`; `ale new-task` writes the
    engine's own org, and the manifest's comment says to change it."""
    text = _text("task.toml")
    assert tomllib.loads(text)["task"]["name"] == "grounded-intelligence-initiative/template_reach"
    assert "ale new-task" in text and "agentslastexam" in text


def test_verify_entry_runs_the_interpreter_the_engine_staged():
    """`tests/test.sh` execs `$ALE_VERIFY_PYTHON`, the interpreter `ale_verify` was staged
    into; a bare `python3` may be another interpreter, without it. The `python3` default only
    serves a run by hand outside the engine, where the variable is unset."""
    lines = [line.strip() for line in _text("tests/test.sh").splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    assert lines == ["set -euo pipefail", 'exec "${ALE_VERIFY_PYTHON:-python3}" verify.py']


def test_no_contributor_facing_file_points_at_the_maintainers_harness():
    """A task folder and the kit name the benchmark's gate, never the tool that runs it: the
    folder travels without the repository's tooling, and the docs say how to run the gate."""
    for rel in CONTRIBUTOR_FACING:
        assert "ale_onboard" not in _text(rel) and "ale-onboard" not in _text(rel), rel
    for path in KIT.glob("*.py"):
        assert "ale_onboard" not in path.read_text(), path.name


def test_requirements_txt_is_the_single_dependency_list():
    """environment/requirements.txt is the ONE list of Python deps; the Dockerfile installs
    from it and nothing is pip-installed inline."""
    requirements = (TEMPLATE / "environment" / "requirements.txt").read_text()
    packages = [line.split("#")[0].strip() for line in requirements.splitlines()]
    packages = [line for line in packages if line]
    assert packages == ["numpy>=1.26,<3"]
    dockerfile = _text("environment/Dockerfile")
    assert "COPY requirements.txt /tmp/requirements.txt" in dockerfile
    assert "uv pip install --python /opt/venv -r /tmp/requirements.txt" in dockerfile
    # no package literal installed inline — that would be a second list
    assert not re.search(r'uv pip install[^\n]*"[a-zA-Z]', dockerfile)
    assert "uv venv /opt/venv --python 3.12" in dockerfile
    assert "runuser -u user -- python3 -c" in dockerfile      # the agent-UID self-check stays


def test_vendored_kit_is_byte_identical_to_the_canonical():
    vendored = TEMPLATE / "tests" / "robotics_grader"
    canonical = {p.name: p.read_bytes() for p in KIT.glob("*.py")}
    shipped = {p.name: p.read_bytes() for p in vendored.glob("*.py")}
    assert shipped == canonical
