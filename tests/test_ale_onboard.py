"""ale-onboard on the ALE base: honest outcomes, real gates, no fabrication.

Docker is not exercised here — the real gates need images and minutes, and they are covered
by actual `ale validate` runs (see docs/evidence/). What these cover is the decision
logic, which is where a fabricated `built` would come from: feasibility refusals, template
instantiation, verdict classification (the reference solution against the task's review
line, `value` x `full_at` of tests/anchor.json, where the engine's own gate asks for 1.00),
the path of a reference that is not recorded yet, and reading the records a real run leaves
(engine 1cdbc02: `validation.json`, per episode `result.json` and `verification.json`).
"""

from __future__ import annotations

import json
import os
import subprocess
import tomllib
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from harness import ale_onboard as ob

REPO_ROOT = Path(__file__).resolve().parent.parent
ENGINE_PYTHON = REPO_ROOT / "vendor" / "ale" / ".venv" / "bin" / "python"
ORG = "grounded-intelligence-initiative"


def _manifest(task_dir: Path) -> dict:
    with (task_dir / "task.toml").open("rb") as handle:
        return tomllib.load(handle)


# --------------------------------------------------------------------------- #
# feasibility — refuse early rather than build something unscoreable
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", [
    "planning_time_ms", "control_frequency_hz", "throughput_fps", "inference_latency",
    "steps_per_second_fps",
])
def test_hardware_metrics_are_refused(name):
    reason = ob.check_feasibility({"metric": {"name": name, "direction": "higher"}})
    assert reason and "hardware-dependent" in reason


@pytest.mark.parametrize("name", [
    "success_rate", "collision_rate", "mean_episode_reward", "ATE", "SPL",
    "mean_goal_distance",
])
def test_outcome_metrics_are_accepted(name):
    assert ob.check_feasibility({"metric": {"name": name, "direction": "higher"}}) is None


def test_bad_metric_direction_is_refused():
    reason = ob.check_feasibility({"metric": {"name": "success_rate", "direction": "up"}})
    assert reason and "direction" in reason


def test_a_lower_is_better_metric_is_refused_as_not_a_score():
    """A task's metric is its score, a number in [0, 1] where 1 is a perfect result: a cost
    has to be recast before a task is built on it."""
    reason = ob.check_feasibility({"metric": {"name": "mean_goal_distance", "direction": "lower"}})
    assert reason and "not a score" in reason and "[0, 1]" in reason and "Recast" in reason
    assert ob.check_feasibility({"metric": {"name": "mean_goal_distance"}}) is None


def test_retired_genre_and_paper_keys_are_ignored_not_refused():
    """One kind of task (design 20260902 §8): a spec still carrying the retired genre /
    paper block is stale, not infeasible — and a missing paper block is never a reason
    to give up, because feasibility is about the metric, not about provenance prose."""
    assert ob.check_feasibility({
        "genre": "reproduction",
        "metric": {"name": "success_rate", "direction": "higher"},
        "paper": {"title": "x", "reference_repo": "  ", "year": 2009},
    }) is None
    assert ob.check_feasibility({
        "metric": {"name": "reward", "direction": "higher"},
    }) is None


# --------------------------------------------------------------------------- #
# instantiation — the ALE folder shape, metadata filled, physics left alone
# --------------------------------------------------------------------------- #
SPEC = {
    "task": "probe_task",
    "platform": "arm",
    "metric": {"name": "success_rate", "direction": "higher"},
}


def test_instantiate_writes_the_harbor_shape(tmp_path):
    task_dir = ob.instantiate(SPEC, repo=tmp_path)
    assert task_dir == tmp_path / "tasks" / "arm" / "probe_task"
    for required in ("task.toml", "instruction.md", "environment/Dockerfile",
                     "environment/setup/setup.sh", "tests/test.sh", "tests/verify.py",
                     "tests/anchor.json", "solution/solve.sh"):
        assert (task_dir / required).is_file(), required
    # the vendored verify-stage machinery travels with the task
    assert (task_dir / "tests" / "robotics_grader" / "__init__.py").is_file()
    # only the entries the engine's lint admits at the top of a task folder
    assert {entry.name for entry in task_dir.iterdir()} <= {
        "task.toml", "instruction.md", "environment", "tests", "solution"}
    # nothing from a retired shape survives
    for gone in ("task.yaml", "image", "setup", "verify", "oracle", "tools", "Dockerfile",
                 "description.md", "grader", "example", "practice_grader", "files", "kits"):
        assert not (task_dir / gone).exists(), gone


def test_instantiate_records_the_metric_as_a_score(tmp_path):
    """The spec's metric lands in tests/anchor.json with `direction: higher`; the rest of
    the template's record (a null `value`, its `full_at`) is left as shipped."""
    task_dir = ob.instantiate(SPEC, repo=tmp_path)
    anchor = json.loads((task_dir / "tests" / "anchor.json").read_text())
    template = json.loads((ob.TEMPLATE_DIR / "tests" / "anchor.json").read_text())
    assert (anchor["metric"], anchor["direction"]) == ("success_rate", "higher")
    assert {k: v for k, v in anchor.items() if k != "metric"} == \
        {k: v for k, v in template.items() if k != "metric"}


@pytest.mark.parametrize("direction", ["lower", "up"])
def test_instantiate_refuses_a_metric_that_is_not_a_score(tmp_path, direction):
    spec = dict(SPEC, metric={"name": "mean_goal_distance", "direction": direction})
    with pytest.raises(ValueError, match="score"):
        ob.instantiate(spec, repo=tmp_path)
    assert not (tmp_path / "tasks").exists()        # nothing written
    # through `onboard` the same spec is an honest give-up, before the disk is touched
    result = ob.onboard(spec, repo=tmp_path, gate=False)
    assert result.status == "gave_up" and "score" in result.giveup_reason


def test_instantiate_fills_metadata_and_keeps_todos(tmp_path):
    task_dir = ob.instantiate(SPEC, repo=tmp_path)
    manifest = _manifest(task_dir)
    assert manifest["schema_version"] == "1.4+ale.1"
    # the stable identity, stamped: the engine's org/name, the name being the spec's task
    assert manifest["task"]["name"] == f"{ORG}/probe_task"
    assert "docker_image" not in manifest.get("environment", {})   # the template builds its image
    meta = manifest["metadata"]
    assert meta == {"platform": "arm"}          # platform is the only metadata field
    # One kind of task: the retired genre / paper block is not written.
    assert "genre" not in meta and "paper" not in meta
    # The metric goes into the anchor. Its value is NOT filled: it can only come from a real
    # measurement.
    anchor = json.loads((task_dir / "tests" / "anchor.json").read_text())
    assert (anchor["metric"], anchor["direction"]) == ("success_rate", "higher")
    assert anchor["value"] is None


def test_instantiate_keeps_the_template_manifest_as_written(tmp_path):
    """The template's comments are its documentation: the manifest is edited line by line,
    so every other line, and every value the spec does not name, survives."""
    template = (ob.TEMPLATE_DIR / "task.toml").read_text(encoding="utf-8")
    task_dir = ob.instantiate(SPEC, repo=tmp_path)
    written = (task_dir / "task.toml").read_text(encoding="utf-8")
    kept = [line for line in template.splitlines()
            if not line.startswith(("name = ", "platform = "))]
    assert [line for line in written.splitlines()
            if not line.startswith(("name = ", "platform = "))] == kept
    original, filled = tomllib.loads(template), _manifest(task_dir)
    for table in ("environment", "agent", "verifier"):
        assert filled.get(table) == original.get(table), table
    assert filled.get("artifacts") == original.get("artifacts")


def test_a_named_metric_without_direction_is_higher_is_better(tmp_path):
    """A metric is a score: `higher` is written whether or not the spec says so."""
    task_dir = ob.instantiate(dict(SPEC, metric={"name": "success_rate"}), repo=tmp_path)
    anchor = json.loads((task_dir / "tests" / "anchor.json").read_text())
    assert (anchor["metric"], anchor["direction"]) == ("success_rate", "higher")


def test_a_direction_without_a_metric_name_leaves_the_anchor_unnamed(tmp_path):
    """The template's anchor names no metric (`TODO`), so the lint keeps asking for one."""
    task_dir = ob.instantiate(dict(SPEC, metric={"direction": "higher"}), repo=tmp_path)
    anchor = json.loads((task_dir / "tests" / "anchor.json").read_text())
    assert (anchor["metric"], anchor["direction"]) == ("TODO", "higher")


def test_instantiate_refuses_an_unregistered_platform(tmp_path):
    with pytest.raises(ValueError, match="tasks/platforms.json"):
        ob.instantiate(dict(SPEC, platform="spacecraft"), repo=tmp_path)
    assert not (tmp_path / "tasks").exists()        # nothing written


def test_instantiate_ignores_a_stale_genre_in_the_spec(tmp_path):
    """An old spec file that still says `genre:` instantiates cleanly and the manifest
    does not grow a genre — the template has no slot for it any more."""
    stale = dict(SPEC, genre="reproduction",
                 paper={"title": "A: study", "reference_repo": "https://x/y"})
    task_dir = ob.instantiate(stale, repo=tmp_path)
    manifest = _manifest(task_dir)
    assert "genre" not in manifest["metadata"]
    assert "paper" not in manifest["metadata"]
    assert "genre" not in (task_dir / "task.toml").read_text()


def test_instantiate_with_an_image_ref_drops_the_dockerfile(tmp_path):
    task_dir = ob.instantiate(dict(SPEC, image="ghcr.io/example/env:1"), repo=tmp_path)
    environment = _manifest(task_dir)["environment"]
    assert environment["docker_image"] == "ghcr.io/example/env:1"
    # the rest of [environment] is the template's
    template = tomllib.loads((ob.TEMPLATE_DIR / "task.toml").read_text(encoding="utf-8"))
    assert {k: v for k, v in environment.items() if k != "docker_image"} == template["environment"]
    # an image named in task.toml wins over a build, so a local Dockerfile would only mislead
    assert not (task_dir / "environment" / "Dockerfile").exists()


def test_instantiate_rejects_a_bad_slug(tmp_path):
    with pytest.raises(ValueError, match="slug"):
        ob.instantiate(dict(SPEC, task="Probe Task"), repo=tmp_path)


def test_instantiate_rejects_a_claimed_name(tmp_path):
    ob.instantiate(SPEC, repo=tmp_path)
    other = dict(SPEC, platform="uav")               # different folder, same name
    with pytest.raises(ValueError, match="already claimed"):
        ob.instantiate(other, repo=tmp_path)
    # force-overwriting the SAME folder is not a collision
    assert ob.instantiate(SPEC, repo=tmp_path, force=True).is_dir()


def test_a_name_claimed_under_another_org_is_still_claimed(tmp_path):
    """`someone-else/probe_task` is another id to the engine but the same slug to the registry."""
    elsewhere = tmp_path / "tasks" / "uav" / "imported"
    elsewhere.mkdir(parents=True)
    (elsewhere / "task.toml").write_text(
        'schema_version = "1.4+ale.1"\n\n[task]\nname = "someone-else/probe_task"\n')
    with pytest.raises(ValueError, match="already claimed"):
        ob.instantiate(SPEC, repo=tmp_path)
    assert not (tmp_path / "tasks" / "arm").exists()        # nothing written


def test_instantiate_marks_the_stage_scripts_executable(tmp_path):
    task_dir = ob.instantiate(SPEC, repo=tmp_path)
    for entry in ("environment/setup/setup.sh", "tests/test.sh", "solution/solve.sh"):
        assert (task_dir / entry).stat().st_mode & 0o111, entry


def test_instantiate_refuses_to_clobber(tmp_path):
    ob.instantiate(SPEC, repo=tmp_path)
    with pytest.raises(FileExistsError):
        ob.instantiate(SPEC, repo=tmp_path)
    # force replaces it
    assert ob.instantiate(SPEC, repo=tmp_path, force=True).is_dir()


def test_a_template_the_editor_cannot_fill_is_refused_before_anything_is_written(
        tmp_path, monkeypatch):
    """An inline `task = {...}` table has no `[task]` header to edit: refuse, never write a
    task that keeps the template's id."""
    template = tmp_path / "template"
    template.mkdir()
    (template / "task.toml").write_text(
        'schema_version = "1.4+ale.1"\ntask = { name = "grounded-intelligence-initiative/x" }\n'
        '\n[metadata]\nplatform = "TODO"\n')
    monkeypatch.setattr(ob, "TEMPLATE_DIR", template)
    with pytest.raises(ValueError, match="task.toml"):
        ob.instantiate(SPEC, repo=tmp_path / "repo")
    assert not (tmp_path / "repo" / "tasks").exists()


def test_set_toml_string_edits_only_its_table():
    text = ('# a comment\nschema_version = "1.4+ale.1"\n\n[task]\nname = "old/x"  # trailing\n\n'
            '[[environment.mcp_servers]]\nname = "lab"\n')
    edited = ob._set_toml_string(text, "task", "name", "org/new")
    parsed = tomllib.loads(edited)
    assert parsed["task"]["name"] == "org/new"
    assert parsed["environment"]["mcp_servers"] == [{"name": "lab"}]
    assert edited.startswith("# a comment\n")
    # a key the table lacks goes below its header; a missing table is appended
    added = tomllib.loads(ob._set_toml_string(edited, "environment", "docker_image", "img:1"))
    assert added["environment"]["docker_image"] == "img:1"
    assert added["environment"]["mcp_servers"] == [{"name": "lab"}]
    appended = tomllib.loads(ob._set_toml_string(text, "metadata", "platform", "arm"))
    assert appended["metadata"] == {"platform": "arm"} and appended["task"]["name"] == "old/x"


@pytest.mark.parametrize("value", ['quote " and back\\slash', "tab\tand newline\n", "ünïcode",
                                   "del\x7fchar"])
def test_toml_string_round_trips(value):
    assert tomllib.loads(f"key = {ob._toml_string(value)}\n")["key"] == value


@pytest.mark.skipif(not ENGINE_PYTHON.is_file(),
                    reason="engine venv missing: run `uv sync` in vendor/ale")
@pytest.mark.parametrize("image", [None, "ghcr.io/example/env:1"])
def test_an_instantiated_task_loads_in_the_engine(tmp_path, image):
    """The pinned engine's own loader reads the filled-in manifest: the id, the platform,
    and the declared image in place of the build."""
    spec = dict(SPEC, image=image) if image else SPEC
    task_dir = ob.instantiate(spec, repo=tmp_path)
    program = ("import json, sys; from pathlib import Path; "
               "from ale.run.tasksets.manifest import load_task_folder; "
               "t = load_task_folder(Path(sys.argv[1])); "
               "print(json.dumps([str(t.spec.name), t.spec.metadata, t.spec.image.ref]))")
    probe = subprocess.run(
        [str(ENGINE_PYTHON), "-c", program, str(task_dir)],
        capture_output=True, text=True, check=False, env={**os.environ, "VIRTUAL_ENV": ""},
    )
    assert probe.returncode == 0, probe.stderr
    assert json.loads(probe.stdout) == [f"{ORG}/probe_task", {"platform": "arm"}, image]


def test_onboard_gives_up_before_touching_the_disk(tmp_path):
    spec = dict(SPEC, task="hw", metric={"name": "planning_time_ms", "direction": "higher"})
    result = ob.onboard(spec, repo=tmp_path, gate=False)
    assert result.status == "gave_up"
    assert result.giveup_reason and "hardware-dependent" in result.giveup_reason
    assert not (tmp_path / "tasks").exists()      # nothing written
    assert result.reward is None and result.anchor_recorded is False


def test_onboard_without_gate_reports_the_work_left(tmp_path):
    result = ob.onboard(SPEC, repo=tmp_path, gate=False)
    assert result.status == "needs_input"
    assert result.next_steps
    assert result.reward is None                  # no score without a real run
    assert Path(result.task_dir).is_dir()
    # the steps name the task's real files, not the retired layout
    steps = " ".join(result.next_steps)
    for path in ("environment/Dockerfile", "solution/solve.sh", "tests/verify.py",
                 "tests/anchor.json", "verification.json"):
        assert path in steps, path
    for retired in ("image/Dockerfile", "oracle/run.sh", "verify/", "result.json"):
        assert retired not in steps, retired


def test_onboard_rejects_a_spec_without_a_task_name(tmp_path):
    assert ob.onboard({"platform": "uav"}, repo=tmp_path, gate=False).status == "error"


def test_onboard_reports_an_unreadable_spec_file(tmp_path):
    assert ob.onboard(tmp_path / "nope.yaml", repo=tmp_path, gate=False).status == "error"


# --------------------------------------------------------------------------- #
# verdict classification — the only place a fake `built` could come from
# --------------------------------------------------------------------------- #
#: The template's grader reports mean_goal_progress, so that is the anchor's metric here.
METRIC = {"name": "mean_goal_progress", "direction": "higher"}
#: A review record: the reference solution measured 0.896 at review, and a re-validation
#: must still reach 0.98 of that. The task's review line is 0.896 x 0.98 = 0.87808.
RECORD = {"value": 0.896, "full_at": 0.98}
LINE = 0.896 * 0.98


def _task(tmp_path, metric=None, record=RECORD):
    """An instantiated task whose tests/anchor.json holds `record` (the template ships a null
    `value`; `record=None` leaves it so)."""
    task_dir = ob.instantiate(dict(SPEC, task="cls", metric=metric or METRIC), repo=tmp_path)
    if record is not None:
        path = task_dir / "tests" / "anchor.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text()), **record)))
    return task_dir


_CLEAN_ZERO = object()  # sentinel: "the untouched pass scored an honest zero"


def _passes(oracle=None, untouched=_CLEAN_ZERO, metrics=None,
            oracle_failure=None, untouched_failure=None, engine_failures=(),
            oracle_status=None, untouched_status=None, oracle_diagnostic=None):
    """Both passes as `_read_passes` returns them; a pass with rewards completed by default."""
    untouched = {"reward": 0.0} if untouched is _CLEAN_ZERO else untouched
    return ob.ValidatePasses(
        untouched=untouched,
        oracle=oracle,
        metrics=metrics or {},
        oracle_failure=oracle_failure,
        untouched_failure=untouched_failure,
        untouched_status=untouched_status or ("completed" if untouched is not None else "task_error"),
        oracle_status=oracle_status or ("completed" if oracle is not None else "task_error"),
        oracle_diagnostic=oracle_diagnostic,
        engine_failures=list(engine_failures),
    )


def _measured(value, **more):
    """The oracle pass as the kit records a run that measured `value`: the engine's two
    decimals in the reward, the measured value under the metric's name and as
    `reward_exact`, and no ratio."""
    rounded = float(Decimal(repr(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    metrics = {"mean_goal_progress": value, "anchor_recorded": 1.0, "match_lock_ok": 1.0,
               "reward_exact": value}
    metrics.update(more)
    return {"reward": rounded}, metrics


def _gate(monkeypatch, tmp_path, passes, *, lint_rc=0, proc=True, proc_rc=0, metric=None,
          record=RECORD, anchor_file=True):
    task_dir = _task(tmp_path, metric, record)
    if not anchor_file:
        (task_dir / "tests" / "anchor.json").unlink()

    class FakeLint:
        returncode = lint_rc
        stdout = "lint said so"
        stderr = "stderr tail"

    class FakeValidate:
        returncode = proc_rc            # 2 = the engine's "some validation failed"
        stdout = ""
        stderr = "stderr tail"

    monkeypatch.setattr(ob, "lint", lambda *a, **k: FakeLint())
    monkeypatch.setattr(ob, "validate",
                        lambda *a, **k: ((FakeValidate() if proc else None), passes))
    return ob.run_gates(task="cls", task_dir=task_dir, repo=tmp_path,
                        runs_dir=tmp_path / "runs")


def test_a_reference_at_its_review_line_is_built_although_the_engine_fails_it(monkeypatch, tmp_path):
    """The reference solution measures 0.8934: a reward of 0.89, so `ale validate` reports
    `oracle_not_full` and exits 2. The task's review line is 0.896 x 0.98 = 0.87808, the
    reference is above it, and the gate accepts the task."""
    oracle, metrics = _measured(0.8934)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"]), proc_rc=2)
    assert result.status == "built", result.detail
    assert result.reward == 0.89 and result.oracle_reward_exact == 0.8934
    assert result.review_line == pytest.approx(LINE, abs=1e-12)
    assert result.metric == "mean_goal_progress" and result.measured == 0.8934
    assert result.match_lock_ok is True and result.untouched_zero is True
    assert result.engine_failures == ["oracle_not_full"]
    # the text names the line, the record it comes from and the measured score ...
    assert "0.87808" in result.detail and "`value` 0.896 x `full_at` 0.98" in result.detail
    assert "0.8934" in result.detail and "at or above the task's review line" in result.detail
    # ... and says that the engine's own gate failed the run, which is expected
    assert "reported `oracle_not_full`" in result.detail and "below 0.995" in result.detail
    assert "expected" in result.detail and "accepts the task" in result.detail
    # a green gate proves the task runs, not that it is hard: the next step is the
    # frontier-model difficulty test
    assert any("ale run" in step and "0.5" in step for step in result.next_steps)
    assert not hasattr(result, "ratio")                 # no score is relative to the reference


def test_a_reference_below_its_review_line_is_not_built(monkeypatch, tmp_path):
    oracle, metrics = _measured(0.8713)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"]), proc_rc=2)
    assert result.status == "needs_input"
    assert result.reward == 0.87 and result.oracle_reward_exact == 0.8713
    assert result.review_line == pytest.approx(LINE, abs=1e-12)
    assert "0.8713" in result.detail and "below the task's review line 0.87808" in result.detail
    assert "`value` 0.896 x `full_at` 0.98" in result.detail
    assert "reward_exact 0.8713" in result.detail       # the unrounded value, for the author
    # the three causes, in the terms of the review record
    assert "no longer solves the task" in result.detail
    assert "different setup" in result.detail
    assert "`full_at`" in result.detail and "seed-to-seed spread" in result.detail
    # `ale validate` fails the run too; never call that a warning or a domain rule
    assert "oracle_not_full" in result.detail
    assert "partial_oracle" not in result.detail and "domain policy" not in result.detail
    assert "accepts the task" not in result.detail


@pytest.mark.parametrize("value, status", [
    (LINE, "built"),                    # the line itself
    (LINE - 5e-10, "built"),            # float noise of the product is not a miss
    (LINE - 1e-8, "needs_input"),       # anything more is one
    (LINE + 1e-8, "built"),
])
def test_the_review_line_is_compared_with_the_unrounded_reward(monkeypatch, tmp_path, value, status):
    """All four round to the reward 0.88: the engine's two decimals cannot tell them apart."""
    oracle, metrics = _measured(value)
    assert oracle == {"reward": 0.88}
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"]), proc_rc=2)
    assert result.status == status, result.detail


def test_without_an_unrounded_reward_the_engines_two_decimals_are_compared(monkeypatch, tmp_path):
    """A grader that records no `reward_exact`: the reward on record stands in for it."""
    for reward, status in ((0.88, "built"), (0.87, "needs_input")):
        result = _gate(monkeypatch, tmp_path / str(reward), _passes(
            oracle={"reward": reward},
            metrics={"mean_goal_progress": reward, "anchor_recorded": 1.0}), proc_rc=2)
        assert (result.status, result.oracle_reward_exact) == (status, reward), result.detail


def test_a_reference_that_scores_one_is_built_and_the_engine_agrees(monkeypatch, tmp_path):
    oracle, metrics = _measured(1.0)
    result = _gate(monkeypatch, tmp_path, _passes(oracle=oracle, metrics=metrics),
                   record={"value": 1.0, "full_at": 1.0})
    assert result.status == "built"
    assert result.reward == 1.0 and result.review_line == 1.0
    assert "review line 1.0 (" in result.detail         # a score, not a line number
    assert "oracle_not_full" not in result.detail       # nothing to explain: the engine passed it


def test_an_oracle_rounded_up_to_one_is_built(monkeypatch, tmp_path):
    """The engine rounds `reward` half up to two decimals: 0.995 exact is 1.0, and passes,
    also where the record asks for more than the run measured (1.0 x 1.0)."""
    oracle, metrics = _measured(0.995)
    assert oracle == {"reward": 1.0}
    result = _gate(monkeypatch, tmp_path, _passes(oracle=oracle, metrics=metrics),
                   record={"value": 1.0, "full_at": 1.0})
    assert result.status == "built" and result.reward == 1.0
    assert "1.0 after the engine's rounding" in result.detail


@pytest.mark.parametrize("value, reward, status", [
    (0.9949, 0.99, "needs_input"),      # rounds to 0.99: below a record that asks for 1.0
    (0.9951, 1.0, "built"),             # rounds to 1.00: the engine's own line
])
def test_only_a_reward_that_rounds_to_one_passes_a_record_of_one(monkeypatch, tmp_path, value,
                                                                 reward, status):
    """The whole acceptance rule of a task recorded 1.0 x 1.0: its review line is 1.0, so the
    one way past it is the engine's rounding, from 0.995. A reward of 0.99 is not that."""
    oracle, metrics = _measured(value)
    assert oracle == {"reward": reward}
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics,
        engine_failures=[] if reward == 1.0 else ["oracle_not_full"]),
        proc_rc=0 if reward == 1.0 else 2, record={"value": 1.0, "full_at": 1.0})
    assert result.status == status, result.detail
    assert result.review_line == 1.0 and result.oracle_reward_exact == value
    if status == "built":
        assert "1.0 after the engine's rounding" in result.detail
    else:
        assert "below the task's review line 1.0 (" in result.detail
        assert "oracle_not_full" in result.detail


@pytest.mark.parametrize("value, status, said", [
    (0.8934, "needs_input", "so there is no review line to accept it at"),
    (1.0, "built", "so no review line is recorded"),
])
def test_a_task_without_an_anchor_file_is_held_to_the_engines_line(monkeypatch, tmp_path, value,
                                                                   status, said):
    """No tests/anchor.json at all (a grader that needs none): no metric is declared and no
    review line recorded, so the only line is the engine's 1.00."""
    oracle, metrics = _measured(value)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics,
        engine_failures=[] if value == 1.0 else ["oracle_not_full"]),
        proc_rc=0 if value == 1.0 else 2, anchor_file=False)
    assert result.status == status, result.detail
    assert result.review_line is None and result.anchor_recorded is True
    assert (result.metric, result.measured) == ("mean_goal_progress", value)
    assert said in result.detail and "holds no numeric `value` and `full_at`" in result.detail


def test_a_null_anchor_is_needs_anchor_with_the_measurement(monkeypatch, tmp_path):
    """A reference that is not recorded yet is scored like any other run: here it measured
    0.8961, so the engine reports `oracle_not_full` (exit 2). The records carry the
    measurement, and that, not the exit status, decides."""
    oracle, metrics = _measured(0.8961, anchor_recorded=0.0)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"],
    ), lint_rc=0, proc_rc=2, record=None)
    assert result.status == "needs_anchor"
    assert result.measured == 0.8961                    # the number the author needs
    assert result.reward == 0.9 and result.oracle_reward_exact == 0.8961
    assert result.anchor_recorded is False and result.review_line is None
    assert result.engine_failures == ["oracle_not_full"]
    assert "mean_goal_progress = 0.8961" in result.detail
    assert "tests/anchor.json as `value`" in result.detail and "`full_at`" in result.detail
    assert "review record" in result.detail and "no score is computed from it" in result.detail
    assert "oracle_not_full" in result.detail and "expected" in result.detail
    assert "`metric`" not in result.detail              # the anchor already names it
    assert len(result.next_steps) == 1 and "tests/anchor.json" in result.next_steps[0]


def test_a_null_anchor_is_needs_anchor_also_when_the_reference_scores_one(monkeypatch, tmp_path):
    """The engine passes such a run (exit 0). The task still has no review record."""
    oracle, metrics = _measured(1.0, anchor_recorded=0.0)
    result = _gate(monkeypatch, tmp_path, _passes(oracle=oracle, metrics=metrics), record=None)
    assert result.status == "needs_anchor" and result.measured == 1.0
    assert "oracle_not_full" not in result.detail


@pytest.mark.parametrize("change, metrics, said", [
    (dict(untouched={"reward": 0.3}, engine_failures=["untouched_nonzero", "oracle_not_full"]),
     {}, "the untouched pass did not complete with reward 0.0 ({'reward': 0.3})"),
    (dict(engine_failures=["oracle_not_full"]),
     {"match_lock_ok": 0.0, "reward_exact": 0.0}, "the match lock failed (`match_lock_ok` 0)"),
    (dict(oracle_status="agent_error", oracle_failure="solution exited with status 1",
          engine_failures=["oracle_not_completed"]),
     {}, "the oracle pass did not complete (solution exited with status 1; status agent_error)"),
])
def test_needs_anchor_names_what_else_the_run_shows(monkeypatch, tmp_path, change, metrics, said):
    """`needs_anchor` comes first, so the answer carries the number also when the run would
    be refused with the number recorded. It then says what for, and does not call the
    engine's failure of such a run expected."""
    oracle, measured = _measured(0.8961, anchor_recorded=0.0, **metrics)
    if "reward_exact" in metrics:
        oracle = {"reward": 0.0}                        # a failed lock zeroes the reward
    result = _gate(monkeypatch, tmp_path, _passes(oracle=oracle, metrics=measured, **change),
                   proc_rc=2, record=None)
    assert result.status == "needs_anchor", result.detail
    assert result.measured == 0.8961
    assert said in result.detail and "Fix that first" in result.detail
    assert "expected" not in result.detail


def test_the_graders_flag_alone_is_needs_anchor(monkeypatch, tmp_path):
    """As before, the verdict's `anchor_recorded` decides: a grader that saw no recorded value
    says 0, and that is `needs_anchor` whatever the file holds when the gate reads it."""
    oracle, metrics = _measured(0.8961, anchor_recorded=0.0)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"]), proc_rc=2)
    assert result.status == "needs_anchor" and result.anchor_recorded is False
    assert result.measured == 0.8961 and result.review_line == pytest.approx(LINE, abs=1e-12)


def test_a_null_value_is_needs_anchor_also_when_the_grader_reports_no_flag(monkeypatch, tmp_path):
    """A grader that does not say `anchor_recorded` (it never read the record): the file's
    null `value` decides, and the answer still carries the number to write into it."""
    for metrics in ({"mean_goal_progress": 0.8961, "reward_exact": 0.8961},                    # no flag
                    {"mean_goal_progress": 0.8961, "reward_exact": 0.8961, "anchor_recorded": 1.0}):
        result = _gate(monkeypatch, tmp_path / str(len(metrics)), _passes(
            oracle={"reward": 0.9}, metrics=metrics, engine_failures=["oracle_not_full"]),
            proc_rc=2, record=None)
        assert result.status == "needs_anchor", result.detail
        assert result.measured == 0.8961 and result.anchor_recorded is False
    # with the value recorded, the same flag-less verdict is held to the review line
    result = _gate(monkeypatch, tmp_path / "recorded", _passes(
        oracle={"reward": 0.9}, metrics={"mean_goal_progress": 0.8961, "reward_exact": 0.8961},
        engine_failures=["oracle_not_full"]), proc_rc=2)
    assert result.status == "built" and result.anchor_recorded is True


def test_a_run_that_measured_nothing_is_not_needs_anchor(monkeypatch, tmp_path):
    """The reference solution of a task with a null `value` left nothing to grade: the kit's
    zero verdict says `anchor_recorded` 0 and reports no metric. There is no number to
    record, so the answer is `needs_input` with the kit's reason, not `needs_anchor`."""
    reason = "scoring 0: no submission at /home/user/submission/run.sh"
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 0.0}, metrics={"anchor_recorded": 0.0, "reward_exact": 0.0},
        oracle_diagnostic=reason, engine_failures=["oracle_not_full"],
    ), proc_rc=2, metric={"direction": "higher"}, record=None)      # the anchor names no metric yet
    assert result.status == "needs_input", result.detail
    assert result.measured is None and result.anchor_recorded is False
    assert reason in result.detail and "holds no numeric `value` and `full_at`" in result.detail


def test_an_anchor_still_naming_todo_asks_for_the_metric_name(monkeypatch, tmp_path):
    """`TODO` is the template's placeholder, not a metric: no mismatch, but ask for the name."""
    oracle, metrics = _measured(0.8961, anchor_recorded=0.0)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"],
    ), proc_rc=2, metric={"direction": "higher"}, record=None)
    assert result.status == "needs_anchor"
    assert "`metric`: 'mean_goal_progress'" in result.detail


@pytest.mark.parametrize("record, said", [
    ({"value": 0.896}, "holds no numeric `value` and `full_at`"),             # no full_at
    ({"value": 0.896, "full_at": None}, "holds no numeric `value` and `full_at`"),
    ({"value": "0.896", "full_at": 0.98}, "holds no numeric `value` and `full_at`"),
    ({"value": True, "full_at": 0.98}, "holds no numeric `value` and `full_at`"),
    ({"value": 0.0, "full_at": 0.98}, "not a line a score can be held to"),   # a reference at 0
    ({"value": 0.896, "full_at": 0.0}, "not a line a score can be held to"),
    ({"value": -0.5, "full_at": 0.98}, "not a line a score can be held to"),
    ({"value": 64.47, "full_at": 0.98}, "not a line a score can be held to"), # a gain in points
    # a product inside (0, 1] of numbers that are not: neither is what the lint accepts
    ({"value": 0.4, "full_at": 1.2}, "not a line a score can be held to"),
    ({"value": 1.2, "full_at": 0.5}, "not a line a score can be held to"),
    ({"value": -0.5, "full_at": -0.5}, "not a line a score can be held to"),
])
def test_a_record_that_gives_no_line_accepts_nothing_below_one(monkeypatch, tmp_path, record, said):
    """Without a usable record the only line is the engine's 1.0. In particular a record at
    or below zero never accepts a reference solution that scores nothing."""
    template = json.loads((ob.TEMPLATE_DIR / "tests" / "anchor.json").read_text())
    record = dict({key: None for key in template if key in ("value", "full_at")}, **record)
    for value in (0.0, 0.8934):
        oracle, metrics = _measured(value)
        result = _gate(monkeypatch, tmp_path / str(value), _passes(
            oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"]),
            proc_rc=2, record=record)
        assert result.status == "needs_input", (value, result.detail)
        assert said in result.detail and "oracle_not_full" in result.detail
    oracle, metrics = _measured(1.0)
    result = _gate(monkeypatch, tmp_path / "one", _passes(oracle=oracle, metrics=metrics),
                   record=record)
    assert result.status == "built"                     # the engine's own line still holds


@pytest.mark.parametrize("value, exact, status", [
    (1e-9, 0.0, "needs_input"),         # 0 >= 1e-9 - 1e-9: the float tolerance alone reaches it
    (1e-10, 0.0, "needs_input"),
    (1e-9, 1e-9, "built"),              # the same record, and a reference that repeats it
])
def test_a_reference_that_scores_nothing_is_at_no_line(monkeypatch, tmp_path, value, exact,
                                                       status):
    """A record as small as the comparison's float tolerance: a reward of 0 would be "at" such
    a line, and a reference solution that scores nothing shows nothing, whatever the record
    says. The unrounded reward has to be above 0."""
    oracle, metrics = _measured(exact)
    assert oracle == {"reward": 0.0}
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"]),
        proc_rc=2, record={"value": value, "full_at": 1.0})
    assert result.status == status, result.detail
    assert result.review_line == value and result.oracle_reward_exact == exact
    if status == "needs_input":
        assert "the reference solution scored 0.0" in result.detail
        assert "below the task's review line" in result.detail


def test_an_oracle_that_did_not_complete_is_not_built_even_at_reward_one(monkeypatch, tmp_path):
    """Rewards can exist without a completed episode (the verifier ran after a failed
    solve.sh); the engine fails that as `oracle_not_completed`, and so does this gate."""
    oracle, metrics = _measured(1.0)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, oracle_status="agent_error",
        oracle_failure="solution exited with status 1", metrics=metrics,
        engine_failures=["oracle_not_completed"],
    ), proc_rc=2)
    assert result.status == "needs_input"
    assert "oracle_not_completed" in result.detail
    assert "solution exited with status 1" in result.detail and "agent_error" in result.detail


@pytest.mark.parametrize("metrics", [
    # a zero verdict: no raw metric at all (the kit never fabricates one)
    {"anchor_recorded": 1.0, "reward_exact": 0.0},
    # a measured run that still scored 0 (a failed lock zeroes the reward)
    {"mean_goal_progress": 0.73, "anchor_recorded": 1.0, "match_lock_ok": 0.0,
     "reward_exact": 0.0},
])
def test_the_kit_s_reason_for_an_oracle_zero_is_reported(monkeypatch, tmp_path, metrics):
    reason = "scoring 0: no submission at /home/user/submission/run.sh"
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 0.0}, metrics=metrics, oracle_diagnostic=reason,
        engine_failures=["oracle_not_full"],
    ), proc_rc=2)
    assert result.status == "needs_input"
    assert reason in result.detail


def test_a_grader_reporting_another_metric_is_needs_input(monkeypatch, tmp_path):
    """The anchor's metric is what the registry publishes for the task; a grader that uses the
    kit must report it. Here the reference measures 0.8934, above the review line 0.87808:
    with the name right the task would be `built`, and the name is what keeps it from that."""
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 0.89},
        metrics={"success_rate": 0.8934, "anchor_recorded": 1.0, "match_lock_ok": 1.0,
                 "reward_exact": 0.8934},
        engine_failures=["oracle_not_full"],
    ), proc_rc=2)
    assert result.status == "needs_input"
    assert "mean_goal_progress" in result.detail and "success_rate" in result.detail
    assert "metric_name" in result.detail and "tests/verify.py" in result.detail
    assert "also shows" not in result.detail            # nothing else is wrong with the run


@pytest.mark.parametrize("metrics, record", [
    ({"success_rate": 1.0, "anchor_recorded": 1.0, "match_lock_ok": 1.0}, RECORD),
    ({"success_rate": 1.0, "anchor_recorded": 1.0, "match_lock_ok": 1.0, "reward_exact": 1.0},
     RECORD),
    # 1.00 by the engine's rounding, under a record of 1.0 x 1.0: that passes whatever the
    # record says, so the review line is not among the things said
    ({"success_rate": 0.9951, "anchor_recorded": 1.0, "match_lock_ok": 1.0,
      "reward_exact": 0.9951}, {"value": 1.0, "full_at": 1.0}),
    # a verdict of the earlier kit, which a task that has not copied the kit again reports
    ({"ratio": 1.1, "success_rate": 0.9, "anchor_recorded": 1.0, "match_lock_ok": 1.0}, RECORD),
])
def test_a_kit_verdict_reporting_another_metric_is_needs_input_at_reward_one_too(
        monkeypatch, tmp_path, metrics, record):
    """A mistyped `metric_name=` is refused at any reward, also with everything else in order
    (untouched 0.0, the reference at 1.00, its value recorded): the verdict carries the kit's
    `anchor_recorded`, and what the gate accepts at 1.00 without the declared metric is a
    grader's own verdict."""
    result = _gate(monkeypatch, tmp_path, _passes(oracle={"reward": 1.0}, metrics=metrics),
                   record=record)
    assert result.status == "needs_input", result.detail
    assert result.reward == 1.0 and result.untouched_zero is True
    assert result.anchor_recorded is True and result.match_lock_ok is True
    assert result.metric == "success_rate" and result.measured == metrics["success_rate"]
    assert "names the metric 'mean_goal_progress'" in result.detail
    assert "the grader reported 'success_rate'" in result.detail
    assert "metric_name" in result.detail and "tests/verify.py" in result.detail
    assert "registry export" in result.detail
    # nothing else is wrong with the run, and the grader is not taken for one of its own kind
    assert "also shows" not in result.detail and "wrote it itself" not in result.detail


@pytest.mark.parametrize("reward, metrics, change, said", [
    # an untouched pass above zero
    (0.89, {"success_rate": 0.8934, "reward_exact": 0.8934},
     dict(untouched={"reward": 0.02}),
     "the untouched pass did not complete with reward 0.0 ({'reward': 0.02})"),
    # an oracle pass that did not complete
    (0.89, {"success_rate": 0.8934, "reward_exact": 0.8934},
     dict(oracle_status="agent_error", oracle_failure="solution exited with status 1"),
     "the oracle pass did not complete (solution exited with status 1; status agent_error)"),
    # a failed match lock: the zero is the lock's, so nothing is said about the review line
    (0.0, {"success_rate": 0.8934, "match_lock_ok": 0.0, "reward_exact": 0.0}, dict(),
     "the match lock failed (`match_lock_ok` 0), which zeroes the reward whatever was measured"),
    # a reference solution below its review line (its lock held)
    (0.87, {"success_rate": 0.8713, "match_lock_ok": 1.0, "reward_exact": 0.8713}, dict(),
     "the reference solution scored 0.8713, below the task's review line 0.87808 "
     "(tests/anchor.json: `value` 0.896 x `full_at` 0.98)"),
    # ... or below 1.00 with a record that gives no line
    (0.89, {"success_rate": 0.8934, "reward_exact": 0.8934},
     dict(record={"value": 0.896, "full_at": None}),
     "the reference solution's reward ({'reward': 0.89}; reward_exact 0.8934) is neither 1.00 "
     "nor at a review line (tests/anchor.json holds no numeric `value` and `full_at`)"),
    # a zero verdict of the kit: no raw metric at all, and the reference solution scored nothing
    (0.0, {"reward_exact": 0.0}, dict(oracle_diagnostic="scoring 0: no submission"),
     "the reference solution scored 0.0, below the task's review line 0.87808 "
     "(tests/anchor.json: `value` 0.896 x `full_at` 0.98)"),
])
def test_a_kit_verdict_without_the_declared_metric_says_what_else_the_run_shows(
        monkeypatch, tmp_path, reward, metrics, change, said):
    """The name comes first, as before. What else the gate will not accept the task for is
    said in the same answer, so that it does not take a second run to learn it: one thing in
    each of these runs, and the answer ends with it."""
    record = change.pop("record", RECORD)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": reward}, metrics=dict({"anchor_recorded": 1.0}, **metrics),
        engine_failures=["oracle_not_full"], **change), proc_rc=2, record=record)
    assert result.status == "needs_input", result.detail
    assert result.detail.startswith("tests/anchor.json names the metric 'mean_goal_progress'")
    assert "Set `metric_name=` in tests/verify.py" in result.detail
    assert result.detail.endswith(
        " The same run also shows what else keeps the task from being accepted: " + said + ".")
    assert "wrote it itself" not in result.detail
    assert "only at a reward of 1.00" not in result.detail


def test_a_failed_lock_is_named_only_where_it_cost_the_reward(monkeypatch, tmp_path):
    """The kit zeroes the reward of a failed lock, and the reward is what the gate reads. A
    verdict that says the lock failed and still carries a reward of 1.00 (not one the kit
    writes) is refused for the missing metric alone: with the name right it would be
    accepted, so nothing else is said to keep it from that."""
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 1.0},
        metrics={"success_rate": 1.0, "anchor_recorded": 1.0, "match_lock_ok": 0.0,
                 "reward_exact": 1.0}))
    assert result.status == "needs_input" and result.match_lock_ok is False
    assert "names the metric 'mean_goal_progress'" in result.detail
    assert "also shows" not in result.detail and "match lock" not in result.detail


def test_a_kit_verdict_without_the_declared_metric_and_without_a_recorded_value(
        monkeypatch, tmp_path):
    """The reference solution's value is not recorded and the name is wrong: the name is said,
    and nothing about a review line, which the task does not have yet (with the name right the
    answer is `needs_anchor`)."""
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 0.89},
        metrics={"success_rate": 0.8934, "anchor_recorded": 0.0, "reward_exact": 0.8934},
        engine_failures=["oracle_not_full"]), proc_rc=2, record=None)
    assert result.status == "needs_input", result.detail
    assert result.anchor_recorded is False and result.review_line is None
    assert "names the metric 'mean_goal_progress'" in result.detail
    assert "also shows" not in result.detail and "review line" not in result.detail


@pytest.mark.parametrize("change, said", [
    # an untouched pass above zero, a reference whose value is not recorded, an oracle pass
    # that did not complete: none of them is accepted. The name is the first thing said, and
    # then what the run does not show of the one case such a grader is accepted in
    (dict(untouched={"reward": 0.01}),
     "the untouched pass did not complete with reward 0.0 ({'reward': 0.01})."),
    (dict(record=None),
     "tests/anchor.json holds no `value`, so the reference solution's value is not recorded."),
    (dict(oracle_status="agent_error"),
     "the oracle pass did not complete ({'reward': 1.0}; status agent_error)."),
])
def test_the_exception_for_reward_one_needs_everything_else_in_order(monkeypatch, tmp_path,
                                                                     change, said):
    record = change.pop("record", RECORD)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 1.0},
        metrics={"success_rate": 1.0, "match_lock_ok": 1.0}, **change), record=record)
    assert result.status == "needs_input", result.detail
    assert result.detail.startswith("tests/anchor.json names the metric 'mean_goal_progress'")
    assert "'success_rate'" in result.detail
    assert "only at a reward of 1.00" in result.detail
    assert "and that is not the case here: " + said in result.detail
    # the reward is 1.00: that is not what keeps the task from being accepted
    assert "reward is not 1.00" not in result.detail
    assert "metric_name" not in result.detail           # the grader does not use the kit


#: The metrics a grader that writes its own verdict reports (the keys of
#: space/freeflyer_estimator_and_controller_from_docs, two of its six sessions): gates, the
#: parts of the score, the reward under `reward`, and the unrounded reward.
def _own_verdict(reward):
    metrics = {"gate_audit": 1.0, "gate_caps": 1.0, "gate_integrity": 1.0, "gate_on_time": 1.0,
               "gate_start_came_up": 1.0, "gate_survivors": 1.0, "on_time_share": 1.0,
               "reward": reward}
    for session in (1, 2):
        for part in ("holds", "legs", "refusals", "score", "slews", "views"):
            metrics[f"session_{session}_{part}"] = reward
    metrics["reward_exact"] = reward
    return metrics


def test_a_grader_that_writes_its_own_verdict_is_built_at_reward_one(monkeypatch, tmp_path):
    """Such a task's tests/anchor.json names its score (`acceptance_score`) and records
    1.0 x 1.0, and the grader reports the score as the reward, under no metric of that name.
    Untouched 0.0 and the reference at 1.00: `built`."""
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 1.0}, metrics=_own_verdict(1.0)),
        metric={"name": "acceptance_score", "direction": "higher"},
        record={"value": 1.0, "full_at": 1.0})
    assert result.status == "built", result.detail
    assert (result.reward, result.oracle_reward_exact, result.review_line) == (1.0, 1.0, 1.0)
    assert result.metric is None and result.measured is None
    assert result.anchor_recorded is True and result.engine_failures == []
    assert result.untouched_zero is True
    # the answer says what kind of grader it is, that the name is missing, and the rule
    assert ("The grader writes its own verdict (it carries no `anchor_recorded`, which the "
            "shared kit puts into every verdict it builds)") in result.detail
    assert "reports no metric named 'acceptance_score'" in result.detail
    assert "the first metric it reports is 'gate_audit'" in result.detail
    assert "which is 1.0 after the engine's rounding" in result.detail
    assert "below it this gate refuses it" in result.detail
    assert "a verdict of the kit without the declared metric at any reward" in result.detail
    assert "registry export" in result.detail
    assert "review line" not in result.detail           # nothing was compared with it
    assert "None" not in result.detail


def test_a_grader_that_writes_its_own_verdict_is_refused_below_reward_one(monkeypatch, tmp_path):
    """Below 1.00 the same task is not accepted, at whatever its record says (here the reward
    is above a review line of 0.95): the gate holds a reference solution to its review line
    by the metric the task declares. The answer says that such a grader is accepted at 1.00
    only, and names no `metric_name=`, which such a grader does not have."""
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 0.97}, metrics=_own_verdict(0.9712),
        engine_failures=["oracle_not_full"]), proc_rc=2,
        metric={"name": "acceptance_score", "direction": "higher"},
        record={"value": 1.0, "full_at": 0.95})
    assert result.status == "needs_input"
    assert result.oracle_reward_exact == 0.9712 and result.review_line == 0.95
    assert "names the metric 'acceptance_score'" in result.detail
    assert "the grader reported 'gate_audit'" in result.detail
    assert "so the grader wrote it itself" in result.detail
    assert "accepted without the declared metric only at a reward of 1.00" in result.detail
    assert ("and that is not the case here: the reference solution's reward is not 1.00 "
            "({'reward': 0.97}; reward_exact 0.9712). To have the task held to its review "
            "line like any other, report the score under the anchor's metric") in result.detail
    assert "registry export" in result.detail
    assert "metric_name" not in result.detail and "also shows" not in result.detail
    assert "match lock" not in result.detail


@pytest.mark.parametrize("metrics, kit", [
    ({"success_rate": 0.9949, "anchor_recorded": 1.0, "match_lock_ok": 1.0,
      "reward_exact": 0.9949}, True),
    ({"success_rate": 0.9949, "match_lock_ok": 1.0, "reward_exact": 0.9949}, False),
    ({"success_rate": 0.9949}, False),          # no unrounded reward: 0.99 is what is compared
])
def test_a_reward_of_ninety_nine_hundredths_without_the_declared_metric_is_refused(
        monkeypatch, tmp_path, metrics, kit):
    """The declared metric is missing and the reference measures 0.9949, a reward of 0.99:
    above the review line 0.87808, and not the 1.00 that alone accepts a grader's own verdict
    without the declared metric. `needs_input`, for a verdict of the kit and for a grader's
    own."""
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 0.99}, metrics=metrics, engine_failures=["oracle_not_full"]),
        proc_rc=2)
    assert result.status == "needs_input", result.detail
    assert result.reward == 0.99 and result.review_line == pytest.approx(LINE, abs=1e-12)
    assert result.untouched_zero is True and result.anchor_recorded is True
    assert "names the metric 'mean_goal_progress'" in result.detail
    assert ("metric_name" in result.detail) is kit
    assert ("only at a reward of 1.00" in result.detail) is not kit
    assert ("the reference solution's reward is not 1.00 ({'reward': 0.99}" in result.detail) \
        is not kit
    # nothing else is wrong with the run
    assert "also shows" not in result.detail and "match lock" not in result.detail


def test_a_grader_of_its_own_that_reports_a_failed_lock_is_told_so(monkeypatch, tmp_path):
    """A failed lock is no part of what such a grader is accepted at, so it is not listed
    there; the answer adds it, without the kit's rule that a failed lock zeroes the reward."""
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 0.0}, metrics={"success_rate": 0.8934, "match_lock_ok": 0.0},
        engine_failures=["oracle_not_full"]), proc_rc=2)
    assert result.status == "needs_input" and result.match_lock_ok is False
    assert ("and that is not the case here: the reference solution's reward is not 1.00 "
            "({'reward': 0.0}). To have") in result.detail
    assert result.detail.endswith(
        " The grader also reports a failed match lock (`match_lock_ok` 0).")
    assert "zeroes the reward" not in result.detail


@pytest.mark.parametrize("metrics, said", [
    # a verdict that carries the reward and nothing else
    ({}, "(the grader reported no metric of its own)"),
    # ... or the unrounded reward beside it: the declared metric is then known to be missing
    ({"reward_exact": 1.0}, "reports no metric named 'mean_goal_progress'"),
])
def test_a_grader_that_reports_no_metric_of_its_own_is_built_at_reward_one(monkeypatch, tmp_path,
                                                                           metrics, said):
    result = _gate(monkeypatch, tmp_path, _passes(oracle={"reward": 1.0}, metrics=metrics),
                   record={"value": 1.0, "full_at": 1.0})
    assert result.status == "built", result.detail
    assert result.metric is None and result.measured is None
    assert said in result.detail and "None" not in result.detail


def test_a_grader_that_reports_no_metric_of_its_own_below_reward_one(monkeypatch, tmp_path):
    """A verdict with the reward alone is held to the review line by that reward (0.89 against
    0.87808); one that also reports metrics, and not the declared one, is refused."""
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 0.89}, metrics={}, engine_failures=["oracle_not_full"]), proc_rc=2)
    assert result.status == "built", result.detail
    assert result.oracle_reward_exact == 0.89 and result.metric is None
    assert "(the grader reported no metric of its own)" in result.detail
    assert "at or above the task's review line 0.87808" in result.detail
    result = _gate(monkeypatch, tmp_path / "exact", _passes(
        oracle={"reward": 0.89}, metrics={"reward_exact": 0.8934},
        engine_failures=["oracle_not_full"]), proc_rc=2)
    assert result.status == "needs_input"
    assert "the grader reported no raw metric" in result.detail
    assert "only at a reward of 1.00" in result.detail


def test_a_verdict_of_the_earlier_kit_is_still_read(monkeypatch, tmp_path):
    """A task that has not copied the kit again reports `ratio` beside its metric; the gate
    takes neither it nor `anchor_recorded` for the task's metric."""
    oracle, metrics = _measured(1.0, ratio=1.13)
    result = _gate(monkeypatch, tmp_path, _passes(oracle=oracle, metrics=metrics),
                   metric={"direction": "higher"})          # the anchor names no metric
    assert result.status == "built"
    assert (result.metric, result.measured) == ("mean_goal_progress", 1.0)


def test_an_untouched_pass_that_crashed_is_not_built(monkeypatch, tmp_path):
    oracle, metrics = _measured(0.8934)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics,
        untouched=None, untouched_failure="verify failed with exit code 1",
    ))
    assert result.status == "needs_input"
    assert result.untouched_zero is False
    assert "zero_verdict" in result.detail and "exit code 1" in result.detail


def test_an_infrastructure_failure_is_not_blamed_on_the_task(monkeypatch, tmp_path):
    """`env_error` is the sandbox side (here the shape of a real 1cdbc02 run whose provider
    could not start): no verdict about the task, and no advice to rewrite its grader."""
    failure = ("could not route the sandbox's access to the host: Unable to find image "
               "'ghcr.io/agentslastexam/ale-qemu-runner:0.1.1' locally")
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=None, untouched=None, oracle_status="env_error", untouched_status="env_error",
        oracle_failure=failure, untouched_failure=failure,
        engine_failures=["untouched_not_completed", "oracle_not_completed"],
    ), proc_rc=2)
    assert result.status == "needs_input"
    assert result.reward is None and result.untouched_zero is False
    assert "env_error" in result.detail and "ale-qemu-runner" in result.detail
    assert "zero_verdict" not in result.detail and "reference solution" not in result.detail


def test_an_untouched_pass_above_zero_is_not_built(monkeypatch, tmp_path):
    oracle, metrics = _measured(0.8934)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, untouched={"reward": 0.01}, metrics=metrics,
        engine_failures=["untouched_nonzero", "oracle_not_full"],
    ), proc_rc=2)
    assert result.status == "needs_input"
    assert result.untouched_zero is False
    assert "untouched pass did not complete with reward 0.0" in result.detail


def test_a_failed_match_lock_is_not_built(monkeypatch, tmp_path):
    """The kit zeroes the reward of a failed lock and keeps the measured value: the gate
    reads the reward, so a reference that measures well but ignores its input is refused."""
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle={"reward": 0.0},
        metrics={"mean_goal_progress": 0.8934, "anchor_recorded": 1.0, "match_lock_ok": 0.0,
                 "reward_exact": 0.0},
        engine_failures=["oracle_not_full"],
    ), proc_rc=2)
    assert result.status == "needs_input"
    assert result.match_lock_ok is False and result.measured == 0.8934
    assert "match lock failed" in result.detail


def test_a_failing_lint_never_reaches_validate(monkeypatch, tmp_path):
    called = []
    task_dir = _task(tmp_path)

    class Bad:
        returncode = 1
        stdout = ""
        stderr = "task.toml: something is wrong"

    monkeypatch.setattr(ob, "lint", lambda *a, **k: Bad())
    monkeypatch.setattr(ob, "validate", lambda *a, **k: called.append(1) or (None, None))
    result = ob.run_gates(task="cls", task_dir=task_dir, repo=tmp_path,
                          runs_dir=tmp_path / "runs")
    assert result.status == "needs_input"
    assert not called                                   # no container was started
    assert "something is wrong" in (result.log_tail or "")


def test_no_verdict_is_reported_not_scored_as_zero(monkeypatch, tmp_path):
    result = _gate(monkeypatch, tmp_path, None)
    assert result.status == "needs_input"
    assert result.reward is None                        # NOT 0.0 — there was no measurement
    assert "no verdict" in result.detail


def test_a_timeout_is_its_own_message(monkeypatch, tmp_path):
    result = _gate(monkeypatch, tmp_path, None, proc=False)
    assert result.status == "needs_input"
    assert result.reward is None
    assert "deadline" in result.detail and "[agent].timeout_sec" in result.detail


def test_result_is_json_serializable(monkeypatch, tmp_path):
    oracle, metrics = _measured(0.8934)
    result = _gate(monkeypatch, tmp_path, _passes(
        oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"]), proc_rc=2)
    document = json.loads(result.to_json())
    assert document["status"] == "built"
    assert (document["reward"], document["oracle_reward_exact"]) == (0.89, 0.8934)
    assert document["review_line"] == pytest.approx(LINE, abs=1e-12)
    assert "ratio" not in document


def test_the_command_line_prints_the_outcome_and_the_review_line(monkeypatch, tmp_path, capsys):
    """`ale-onboard --gate-only <task>`: the status, the reward, the review line, the detail;
    exit status 0 for every real answer."""
    task_dir = _task(tmp_path)
    oracle, metrics = _measured(0.8934)
    monkeypatch.setattr(ob, "lint", lambda *a, **k: type("Lint", (), {"returncode": 0})())
    monkeypatch.setattr(ob, "validate", lambda *a, **k: (
        type("Proc", (), {"returncode": 2, "stdout": "", "stderr": ""})(),
        _passes(oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"])))
    assert ob.main(["--gate-only", str(task_dir), "--repo", str(tmp_path),
                    "--runs-dir", str(tmp_path / "runs")]) == 0
    out = capsys.readouterr().out
    assert "[ale-onboard] built: cls  reward=0.89  review_line=0.87808" in out
    assert "at or above the task's review line" in out


# --------------------------------------------------------------------------- #
# reading both validation passes out of a real run-directory shape (engine 1cdbc02)
# --------------------------------------------------------------------------- #
TASK_ID = f"{ORG}/cls"
COMPONENT = f"{ORG}.cls"           # the engine's task_component: the id with "." for "/"


def _write_episode(run, name, rewards, metrics=None, *, failure=None, diagnostic=None,
                   status=None, engine_metrics=None, verification=True):
    """One episode directory as the engine leaves it.

    `result.json` (schema 2): the status, `rewards` with only the rounded `reward`, the
    engine's own `metrics` (empty for a validate pass). `verification.json`: what the verify
    stage wrote through the kit — `reward`, `metrics` (the measured value under the metric's
    name, `anchor_recorded`, the locks, `reward_exact`) and the `diagnostic` of a zero.
    """
    episode = run / name
    episode.mkdir(parents=True)
    record = {"schema_version": 2, "episode_id": name,
              "status": status or ("completed" if rewards is not None else "task_error"),
              "rewards": rewards, "metrics": engine_metrics or {},
              "started_at": "2026-11-03T20:23:23Z", "finished_at": "2026-11-03T20:23:28Z"}
    if failure:
        record["failure"] = {"error_type": "VerifierOutputError", "message": failure,
                             "phase": "verify"}
    (episode / "result.json").write_text(json.dumps(record))
    if verification and rewards is not None:
        written = {"reward": rewards["reward"], "metrics": dict(metrics or {})}
        if diagnostic:
            written["diagnostic"] = diagnostic
        (episode / "verification.json").write_text(json.dumps(written))
    return episode


def _write_validation(run, untouched, oracle, failures=(), name=TASK_ID):
    """The run's `validation.json`, as `ale validate` writes it once both passes are over."""
    def attempt(episode):
        record = json.loads((episode / "result.json").read_text())
        return {"episode_id": episode.name, "status": record["status"],
                "rewards": record["rewards"] if record["status"] == "completed" else None,
                "lock_path": f"{episode.name}/lock.json", "lock_digest": "sha256:" + "0" * 64,
                "result_path": f"{episode.name}/result.json"}

    (run / "validation.json").write_text(json.dumps({
        "schema_version": 1, "run_id": run.name,
        "engine": {"commit": "1cdbc02a1f3390e704747b33946304911f3105ad", "version": "0.1.1"},
        "tasks": [{"name": name, "spec_hash": "sha256:" + "1" * 64, "passed": not failures,
                   "reward_names": ["reward"], "warnings": [],
                   "failures": [{"code": code, "message": code} for code in failures],
                   "untouched": attempt(untouched), "oracle": attempt(oracle)}],
    }))


def test_passes_are_read_from_the_framework_records(tmp_path):
    run = tmp_path / "validate-deadbeef"
    untouched = _write_episode(run, f"{COMPONENT}-untouched-11111111", {"reward": 0.0},
                               {"anchor_recorded": 1.0, "reward_exact": 0.0},
                               diagnostic="scoring 0: no submission")
    oracle = _write_episode(run, f"{COMPONENT}-oracle-22222222", {"reward": 0.9},
                            {"mean_goal_progress": 0.8961, "anchor_recorded": 1.0,
                             "reward_exact": 0.8961})
    _write_validation(run, untouched, oracle, failures=["oracle_not_full"])
    passes = ob._read_passes(tmp_path, task_id=TASK_ID)
    assert passes.untouched == {"reward": 0.0} and passes.untouched_status == "completed"
    assert passes.oracle == {"reward": 0.9} and passes.oracle_status == "completed"
    assert passes.metrics == {"mean_goal_progress": 0.8961, "anchor_recorded": 1.0,
                              "reward_exact": 0.8961}
    assert passes.untouched_diagnostic == "scoring 0: no submission"
    assert passes.engine_failures == ["oracle_not_full"]


def test_the_measurement_comes_from_verification_json_not_result_json(tmp_path):
    """`result.json` `metrics` are the engine's own diagnostics now; the task's are in
    `verification.json`, and only those can carry the measurement or `anchor_recorded`."""
    run = tmp_path / "validate-deadbeef"
    _write_episode(run, f"{COMPONENT}-untouched-11111111", {"reward": 0.0},
                   {"anchor_recorded": 0.0})
    _write_episode(run, f"{COMPONENT}-oracle-22222222", {"reward": 0.9},
                   {"mean_goal_progress": 0.8961, "anchor_recorded": 0.0,
                    "notes": "not a number", "flag": True},
                   engine_metrics={"agent_turns": 3.0})
    passes = ob._read_passes(tmp_path)
    assert passes.metrics == {"mean_goal_progress": 0.8961, "anchor_recorded": 0.0}


def test_a_task_error_pass_reads_as_failure_not_rewards(tmp_path):
    run = tmp_path / "validate-deadbeef"
    _write_episode(run, f"{COMPONENT}-untouched-11111111", None,
                   failure="verify failed with exit code 1")
    _write_episode(run, f"{COMPONENT}-oracle-22222222", {"reward": 1.0},
                   {"anchor_recorded": 1.0})
    passes = ob._read_passes(tmp_path)
    assert passes.untouched is None
    assert passes.untouched_status == "task_error"
    assert "exit code 1" in passes.untouched_failure


def test_the_newest_validate_run_wins(tmp_path):
    old = tmp_path / "validate-00000000"
    _write_episode(old, f"{COMPONENT}-oracle-11111111", {"reward": 0.0}, {"anchor_recorded": 1.0})
    new = tmp_path / "validate-11111111"
    _write_episode(new, f"{COMPONENT}-oracle-22222222", {"reward": 1.0}, {"anchor_recorded": 1.0})
    os.utime(old, (1, 1))
    passes = ob._read_passes(tmp_path)
    assert passes.oracle == {"reward": 1.0}


def test_a_missing_runs_dir_reads_as_none(tmp_path):
    assert ob._read_passes(tmp_path / "absent") is None


def test_engine_failure_codes_are_read_from_validation_json(tmp_path):
    """The engine's own verdict codes (`validation.json`) ride along as diagnostics."""
    run = tmp_path / "validate-deadbeef"
    untouched = _write_episode(run, f"{COMPONENT}-untouched-11111111", {"reward": 0.0},
                               {"anchor_recorded": 0.0})
    oracle = _write_episode(run, f"{COMPONENT}-oracle-22222222", {"reward": 0.9},
                            {"mean_goal_progress": 0.8961, "anchor_recorded": 0.0})
    _write_validation(run, untouched, oracle, failures=["oracle_not_full"])
    passes = ob._read_passes(tmp_path, task_id=TASK_ID)
    assert passes.engine_failures == ["oracle_not_full"]
    assert passes.oracle == {"reward": 0.9}            # the records are still the verdict


def test_a_missing_or_broken_validation_json_is_no_failure_code(tmp_path):
    run = tmp_path / "validate-deadbeef"
    _write_episode(run, f"{COMPONENT}-oracle-22222222", {"reward": 1.0}, {"anchor_recorded": 1.0})
    assert ob._read_passes(tmp_path).engine_failures == []
    (run / "validation.json").write_text("{not json")
    assert ob._read_passes(tmp_path).engine_failures == []


def test_validation_json_names_the_episodes_and_picks_the_task(tmp_path):
    """`result_path` decides which directory is which pass; another task's episodes in the
    same run (a collection was validated) do not stand in for this task's."""
    run = tmp_path / "validate-deadbeef"
    other = f"{ORG}.other_task"
    _write_episode(run, f"{other}-untouched-33333333", {"reward": 0.0}, {"other_metric": 0.0})
    _write_episode(run, f"{other}-oracle-44444444", {"reward": 0.0}, {"other_metric": 0.0})
    untouched = _write_episode(run, f"{COMPONENT}-untouched-11111111", {"reward": 0.0},
                               {"anchor_recorded": 1.0})
    oracle = _write_episode(run, f"{COMPONENT}-oracle-22222222", {"reward": 1.0},
                            {"mean_goal_progress": 1.0})
    _write_validation(run, untouched, oracle)
    passes = ob._read_passes(tmp_path, task_id=TASK_ID)
    assert passes.oracle == {"reward": 1.0} and passes.metrics == {"mean_goal_progress": 1.0}
    # without validation.json the directory names still find this task's episodes
    (run / "validation.json").unlink()
    passes = ob._read_passes(tmp_path, task_id=TASK_ID)
    assert passes.oracle == {"reward": 1.0} and passes.metrics == {"mean_goal_progress": 1.0}


def test_a_run_of_another_task_never_answers_for_this_one(tmp_path):
    """A newer run of a different task (another `ale validate` sharing the runs directory)
    is passed over for the newest run that holds this task; with none, there is no verdict."""
    ours = tmp_path / "validate-00000000"
    _write_episode(ours, f"{COMPONENT}-oracle-22222222", {"reward": 1.0},
                   {"mean_goal_progress": 1.0})
    theirs = tmp_path / "validate-11111111"
    other_untouched = _write_episode(theirs, f"{ORG}.other_task-untouched-33333333",
                                     {"reward": 0.0}, {"other_metric": 0.0})
    other_oracle = _write_episode(theirs, f"{ORG}.other_task-oracle-44444444",
                                  {"reward": 0.0}, {"other_metric": 0.0})
    _write_validation(theirs, other_untouched, other_oracle, failures=["oracle_not_full"],
                      name=f"{ORG}/other_task")
    os.utime(ours, (1, 1))
    passes = ob._read_passes(tmp_path, task_id=TASK_ID)
    assert passes.oracle == {"reward": 1.0} and passes.engine_failures == []
    assert ob._read_passes(tmp_path, task_id=TASK_ID, ignore=frozenset({ours.name})) is None
    # without a task id the newest run is read, whatever it holds
    assert ob._read_passes(tmp_path).engine_failures == ["oracle_not_full"]


# --------------------------------------------------------------------------- #
# `validate` + the classification over records shaped like real runs
# --------------------------------------------------------------------------- #
def _fake_validate_run(monkeypatch, write_run):
    """Replace the engine call: `write_run(runs_dir)` leaves what `ale validate` would."""
    calls = []

    def fake_engine(argv, *, timeout):
        calls.append(argv)
        if argv[0] == "validate":
            write_run(Path(argv[argv.index("--runs-dir") + 1]))
        return subprocess.CompletedProcess(argv, 2 if argv[0] == "validate" else 0, "", "")

    monkeypatch.setattr(ob, "_engine", fake_engine)
    return calls


def test_a_run_shaped_like_validate_44ad164a_is_built(monkeypatch, tmp_path):
    """The records of the docking task's real 1cdbc02 run, reduced to what the gate reads. The
    run was made with the earlier kit, whose reward was relative to the reference (untouched
    0.0, oracle 1.0, `ratio` 1.02): a reward of 1.0 passes whatever the record says, and the
    earlier kit's `ratio` is not taken for the task's metric."""
    task_dir = _task(tmp_path, {"name": "mean_docking_quality", "direction": "higher"})

    def write_run(runs_dir):
        run = runs_dir / "validate-44ad164a"
        untouched = _write_episode(
            run, f"{COMPONENT}-untouched-a03bd197", {"reward": 0.0},
            {"ratio": 0.0, "anchor_recorded": 1.0, "reward_exact": 0.0},
            diagnostic="scoring 0: no submission at /home/user/submission/run.sh")
        oracle = _write_episode(
            run, f"{COMPONENT}-oracle-96b77314", {"reward": 1.0},
            {"ratio": 1.020742606065326, "anchor_recorded": 1.0,
             "mean_docking_quality": 0.7594008484285272, "probes_total": 690.0,
             "probes_passed": 410.0, "match_lock_ok": 1.0, "episodes_completed": 48.0,
             "episodes_aborted": 0.0, "docking_successes": 37.0, "target_collisions": 4.0,
             "reward_exact": 1.0})
        _write_validation(run, untouched, oracle)

    calls = _fake_validate_run(monkeypatch, write_run)
    result = ob.run_gates(task="cls", task_dir=task_dir, repo=tmp_path,
                          runs_dir=tmp_path / "runs")
    assert [argv[0] for argv in calls] == ["lint", "validate"]
    assert result.status == "built", result.detail
    assert result.reward == 1.0 and result.oracle_reward_exact == 1.0
    assert result.metric == "mean_docking_quality"
    assert result.measured == pytest.approx(0.7594, abs=1e-4)
    assert result.match_lock_ok is True and result.untouched_zero is True
    assert "oracle_not_full" not in result.detail


def _write_template_run(runs_dir, *, anchored, measured=0.8960789578763616, name="validate-0b0b0b0b"):
    """A validate run of the template as the kit records it (the numbers of a host-side run
    of its grader on its reference controller): the reward is the measured value, 0.90 after
    the engine's rounding, so the engine fails the run as `oracle_not_full`."""
    run = runs_dir / name
    flag = 1.0 if anchored else 0.0
    untouched = _write_episode(
        run, f"{COMPONENT}-untouched-11111111", {"reward": 0.0},
        {"anchor_recorded": flag, "reward_exact": 0.0},
        diagnostic="scoring 0: no submission at /home/user/submission/run.sh")
    oracle = _write_episode(
        run, f"{COMPONENT}-oracle-22222222", {"reward": float(f"{measured:.2f}")},
        {"anchor_recorded": flag, "mean_goal_progress": measured, "probes_total": 1180.0,
         "probes_passed": 1174.0, "match_lock_ok": 1.0, "episodes_aborted": 0.0,
         "reward_exact": measured})
    _write_validation(run, untouched, oracle, failures=["oracle_not_full"])


def test_a_null_anchor_run_reads_as_needs_anchor(monkeypatch, tmp_path):
    task_dir = _task(tmp_path, record=None)
    _fake_validate_run(monkeypatch, lambda runs_dir: _write_template_run(runs_dir, anchored=False))
    result = ob.run_gates(task="cls", task_dir=task_dir, repo=tmp_path,
                          runs_dir=tmp_path / "runs")
    assert result.status == "needs_anchor"
    assert result.measured == 0.8960789578763616 and result.metric == "mean_goal_progress"
    assert result.reward == 0.9 and result.review_line is None
    assert result.engine_failures == ["oracle_not_full"]


def test_the_recorded_reference_is_built_from_the_same_kind_of_run(monkeypatch, tmp_path):
    """The step after `needs_anchor`: the measured value is written into tests/anchor.json,
    and the next run, on fresh seeds, lands a little lower. The engine still exits 2 with
    `oracle_not_full`; the gate reads the records and accepts the task."""
    task_dir = _task(tmp_path, record={"value": 0.8960789578763616, "full_at": 0.98})
    calls = _fake_validate_run(monkeypatch, lambda runs_dir: _write_template_run(
        runs_dir, anchored=True, measured=0.8932163872316541))
    result = ob.run_gates(task="cls", task_dir=task_dir, repo=tmp_path,
                          runs_dir=tmp_path / "runs")
    assert [argv[0] for argv in calls] == ["lint", "validate"]
    assert result.status == "built", result.detail
    assert (result.reward, result.oracle_reward_exact) == (0.89, 0.8932163872316541)
    assert result.review_line == pytest.approx(0.8960789578763616 * 0.98, abs=1e-12)
    assert result.engine_failures == ["oracle_not_full"]
    assert "reported `oracle_not_full`" in result.detail and "accepts the task" in result.detail
    # a weaker controller (a slow proportional one measures 0.7923) is below that line
    weaker = tmp_path / "weaker"
    task_dir = _task(weaker, record={"value": 0.8960789578763616, "full_at": 0.98})
    _fake_validate_run(monkeypatch, lambda runs_dir: _write_template_run(
        runs_dir, anchored=True, measured=0.7923231651091794))
    result = ob.run_gates(task="cls", task_dir=task_dir, repo=weaker, runs_dir=weaker / "runs")
    assert result.status == "needs_input" and "below the task's review line" in result.detail


def test_validate_ignores_a_run_that_was_there_before(monkeypatch, tmp_path):
    """An engine that stops before its first episode (an image that does not build) writes
    no run directory: an earlier run's `built` records must not answer for it."""
    task_dir = _task(tmp_path)
    runs = tmp_path / "runs"
    old = runs / "validate-00000000"
    untouched = _write_episode(old, f"{COMPONENT}-untouched-11111111", {"reward": 0.0},
                               {"anchor_recorded": 1.0})
    oracle = _write_episode(old, f"{COMPONENT}-oracle-22222222", {"reward": 1.0},
                            {"mean_goal_progress": 1.0, "anchor_recorded": 1.0})
    _write_validation(old, untouched, oracle)
    _fake_validate_run(monkeypatch, lambda runs_dir: None)      # nothing written this time
    result = ob.run_gates(task="cls", task_dir=task_dir, repo=tmp_path, runs_dir=runs)
    assert result.status == "needs_input"
    assert result.reward is None and "no verdict" in result.detail


# --------------------------------------------------------------------------- #
# the runs folder of a task kept outside this repository (2026-12-07)
# --------------------------------------------------------------------------- #
def _recording_gates(monkeypatch):
    """Replace lint and validate; returns the list that receives each validate's runs folder."""
    seen = []
    oracle, metrics = _measured(0.8934)
    monkeypatch.setattr(ob, "lint", lambda *a, **k: type("Lint", (), {"returncode": 0})())

    def fake_validate(task_dir, *, runs_dir, timeout):
        seen.append(runs_dir)
        return (type("Proc", (), {"returncode": 2, "stdout": "", "stderr": ""})(),
                _passes(oracle=oracle, metrics=metrics, engine_failures=["oracle_not_full"]))

    monkeypatch.setattr(ob, "validate", fake_validate)
    return seen


def test_a_relative_runs_dir_is_made_absolute_from_the_callers_directory(monkeypatch, tmp_path):
    """The engine runs in vendor/ale: a relative --runs-dir handed on as it is would land in
    this checkout's vendor/ folder, and the gate would look for the records elsewhere."""
    task_dir = _task(tmp_path)
    seen = _recording_gates(monkeypatch)
    monkeypatch.chdir(tmp_path)
    assert ob.main(["--gate-only", str(task_dir), "--repo", str(tmp_path), "--runs-dir", "runs-here"]) == 0
    assert seen == [(tmp_path / "runs-here").resolve()] and seen[0].is_absolute()
    # the function makes it absolute as well, for a caller that is not the command line
    result = ob.run_gates(task="cls", task_dir=task_dir, repo=tmp_path, runs_dir=Path("other-runs"))
    assert result.status == "built" and seen[1] == (tmp_path / "other-runs").resolve()


def test_run_records_of_a_task_kept_elsewhere_do_not_land_in_this_checkout(monkeypatch, tmp_path, capsys):
    """`--repo` outside this repository is a task that is not released here. Its run records
    hold the task, and this checkout can push to the public repository: the gate refuses a
    runs folder inside it, the default one included, before anything runs."""
    task_dir = _task(tmp_path)
    seen = _recording_gates(monkeypatch)
    inside = [[],                                                        # the default: runs/ in this repository
              ["--runs-dir", str(REPO_ROOT / "runs" / "elsewhere")],
              ["--runs-dir", str(REPO_ROOT)],
              ["--runs-dir", "relative-runs"]]                           # relative, from inside this repository
    monkeypatch.chdir(REPO_ROOT / "harness")
    for runs in inside:
        assert ob.main(["--gate-only", str(task_dir), "--repo", str(tmp_path), "--json", *runs]) == 1
        document = json.loads(capsys.readouterr().out)
        assert document["status"] == "error" and document["task"] == "cls"
        assert "outside this repository" in document["detail"] and "--runs-dir" in document["detail"]
    assert seen == [] and not (REPO_ROOT / "harness" / "relative-runs").exists()
    result = ob.run_gates(task="cls", task_dir=task_dir, repo=tmp_path, runs_dir=REPO_ROOT / "runs")
    assert result.status == "error" and seen == []
    assert ob.runs_dir_refusal(tmp_path, REPO_ROOT / "runs") and ob.runs_dir_refusal(tmp_path, REPO_ROOT)

    # every other pair runs: both outside, both inside, a task of this repository with its runs anywhere
    assert ob.runs_dir_refusal(tmp_path, tmp_path / "runs") is None
    assert ob.runs_dir_refusal(REPO_ROOT, REPO_ROOT / "runs") is None
    assert ob.runs_dir_refusal(REPO_ROOT / "templates", REPO_ROOT / "runs") is None
    assert ob.runs_dir_refusal(REPO_ROOT, tmp_path / "runs") is None
    assert ob.main(["--gate-only", str(task_dir), "--repo", str(tmp_path), "--runs-dir", str(tmp_path / "runs")]) == 0
    assert ob.main(["--gate-only", str(task_dir), "--runs-dir", "relative-runs"]) == 0
    assert seen == [tmp_path / "runs", REPO_ROOT / "harness" / "relative-runs"]
