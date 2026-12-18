"""ale-onboard — build an ALE-shaped robotics task and gate it on the real engine.

The orchestrator behind the onboarding skills, rebuilt on upstream ALE, and the benchmark's
gate: the validation step of a contributor and of a maintainer. It is deliberately a thin,
importable core (`onboard(...)` returns a structured `OnboardResult`) so an agent and a
contributor's CLI drive exactly the same code.

What it does:

1. checks feasibility from the spec alone, and gives up honestly if the task cannot be
   scored fairly (a hardware-dependent metric, a metric that is not a score);
2. instantiates `templates/task/` into `tasks/<platform>/<task>/`, filling in
   what the spec knows and leaving TODOs where a human or an agent must still write physics;
3. runs the REAL gates — `ale lint` on the task collections, then `ale validate` on the task
   (an untouched sandbox, then the reference solution in place of the agent), both from the
   pinned engine in `vendor/ale`;
4. reports one of four honest outcomes.

What it never does: invent a score, invent a reference value, or call something `built`
that a real `ale validate` run did not produce.

The rule. A task's reward is what the task itself measures, a number in [0, 1]; nothing
divides it. `built` means: the untouched episode completed with `reward` 0.0, the reference
solution's episode completed, and the reference solution scored at or above the task's
review line. That line is recorded in `tests/anchor.json`: `value` (what the reference
solution measured when the task was reviewed) times `full_at` (the fraction of it a later
re-validation must still reach). A reference solution whose reward rounds to 1.00 passes
whatever the record says. A grader reports its measurement under the name
`tests/anchor.json` declares as `metric`. A grader that uses the shared kit must report
that metric: without it the task is refused at any reward. A grader that writes its own
verdict (one without `anchor_recorded`, which the kit puts into every verdict it builds),
reporting metrics but not the declared name, is accepted only at a reward of 1.00, and the
answer says that the name is missing.

The engine's own gate is stricter on one point and is not changed: `ale validate` asks for
exactly 0.00 untouched and 1.00 for the reference solution, after rounding `reward` to two
decimals, and reports `untouched_nonzero` / `oracle_not_full` otherwise (exit 2). A
reference solution that measures below 0.995 therefore always gets `oracle_not_full` from
the engine, although the task is sound. That is why this tool classifies from the run
records and not from the exit status, and why its answer, not the engine's, is the
benchmark's verdict on a task.

A task whose reference value is not recorded yet (`value` is null) runs and scores like
any other; it comes back as `needs_anchor` carrying the measured value (the `metrics` of
the oracle episode's `verification.json`, where the kit records it), which is the one
number the author needs and cannot get any other way.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
#: The repository root is the domain root: it holds the task collections `tasks/` and
#: `templates/` side by side (flat layout since the 2026-09 rebrand).
DOMAIN_ROOT = REPO_ROOT
TEMPLATE_DIR = REPO_ROOT / "templates" / "task"
#: The benchmark's platform vocabulary (also read by scripts/lint_domain.py and the export).
PLATFORMS_FILE = REPO_ROOT / "tasks" / "platforms.json"
ENGINE_DIR = REPO_ROOT / "vendor" / "ale"
#: The task collections the engine lints and the name-collision scan walks. Never the
#: repository root itself: that would descend into vendor/ale and the venvs.
COLLECTION_DIRS = ("tasks", "templates")
#: Every task folder's definition file (Harbor's task.toml, schema "1.4+ale.1").
MANIFEST = "task.toml"
#: The org part of every task id, `[task].name = "<org>/<slug>"`: the GitHub organization that
#: owns the benchmark, in lower case. The slug is the spec's `task` and the folder name.
TASK_ORG = "grounded-intelligence-initiative"
#: The stage entry scripts, relative to the task folder.
STAGE_ENTRIES = ("environment/setup/setup.sh", "tests/test.sh", "solution/solve.sh")

#: A metric naming a wall-clock quantity measures the machine, not the method — two
#: contributors on different hardware would get different scores for identical work.
# Whole-token rule, mirrored from scripts/lint_domain.py (kept in sync by tests): a metric
# named after wall-clock or throughput measures the machine, not the method. Tokens are the
# alphabetic runs of the name after splitting camelCase, so `rms_error` and `timesteps`
# pass while `planning_time_ms` and `controlFrequencyHz` do not.
_HW_TOKENS = frozenset((
    "time", "runtime", "walltime", "wallclock", "latency",
    "ms", "msec", "millis", "milliseconds",
    "fps", "throughput", "frequency", "freq", "hz", "khz", "mhz", "ghz",
))
_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_ALPHA_RUN = re.compile(r"[A-Za-z]+")


def hw_metric_token(name: str) -> str | None:
    """The first hardware-dependent token in a metric name, or None when it has none."""
    for token in _ALPHA_RUN.findall(_CAMEL_BOUNDARY.sub("_", name)):
        if token.lower() in _HW_TOKENS:
            return token
    return None

#: Each part of upstream's TaskId (ale.core.ids: `org/name`, both parts this shape). The
#: spec's `task` becomes the name part, which is also the folder name and the registry's
#: slug. The engine rejects a collection with two tasks of one id and the registry export
#: two tasks of one slug, so both the shape and the uniqueness are checked here, before a
#: container is ever started.
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]*$")


@dataclass
class OnboardResult:
    """The outcome of one onboarding attempt, JSON-serializable for the web layer."""

    status: str  # "built" | "needs_anchor" | "needs_input" | "gave_up" | "error"
    task: str
    task_dir: str | None = None
    #: The reference solution's reward as the engine recorded it (rounded to two decimals).
    reward: float | None = None
    #: The same reward unrounded (`metrics.reward_exact`, else the rounded reward): what the
    #: review line is compared with.
    oracle_reward_exact: float | None = None
    #: `value` x `full_at` of tests/anchor.json: what the reference solution must reach for
    #: the task to be accepted. None while the file holds no numeric `value` and `full_at`.
    review_line: float | None = None
    #: What the grader measured and the name it reported it under: tests/anchor.json's
    #: `metric` when the grader reports that name, else the first metric of its own. Both
    #: None when it reported none, and in a `built` answer whose grader reports no metric of
    #: the declared name.
    measured: float | None = None
    metric: str | None = None
    anchor_recorded: bool = False
    match_lock_ok: bool | None = None
    untouched_zero: bool | None = None
    engine_failures: list[str] = field(default_factory=list)
    giveup_reason: str | None = None
    detail: str | None = None
    next_steps: list[str] = field(default_factory=list)
    log_tail: str | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, ensure_ascii=False)


# --------------------------------------------------------------------------- #
# give-up detection — an honest abort beats a task that cannot be scored
# --------------------------------------------------------------------------- #
def check_feasibility(spec: dict[str, Any]) -> str | None:
    """Return a give-up reason if the spec cannot become a fair task, else None.

    Spec-level checks only: a metric that measures the machine, and a metric that is not a
    score (`_not_a_score`). Deeper infeasibility — a reference implementation that does
    not run, a checkpoint too large to host, a licence that forbids redistribution —
    surfaces during the build and is reported from there. Cheap refusals belong here so
    nobody spends an hour on a task that was never scoreable. Spec keys this tool does
    not know (the retired `genre` / `paper` block among them) are ignored, not refused.
    """
    metric = spec.get("metric") or {}
    name = str(metric.get("name", ""))
    if hw_metric_token(name):
        return (
            f"metric {name!r} is hardware-dependent: it measures the machine, not the "
            f"method, so two contributors would score differently for identical work. "
            f"Recast it as a pass/fail real-time threshold, or pick an outcome metric "
            f"that is a score in [0, 1] (a success rate, the fraction of the work done)."
        )
    if (reason := _not_a_score(metric)) is not None:
        return reason
    return None


def _not_a_score(metric: dict[str, Any]) -> str | None:
    """Why the spec's metric cannot be a task's score as declared, or None when it can.

    A task's metric is its score: a quantity in [0, 1] where 1 is a perfect result, so higher
    is better. The kit refuses anything else at grading time; the spec is refused here.
    """
    direction = str(metric.get("direction", "higher"))
    if direction == "higher":
        return None
    name = str(metric.get("name", "")) or "the metric"
    if direction == "lower":
        return (
            f"metric direction 'lower' ({name}): a lower-is-better quantity is not a score. A "
            f"task's metric is its score, a number in [0, 1] where 1 is a perfect result. Recast "
            f"the cost as such a score (the fraction of episodes inside a tolerance, or one "
            f"minus the error over the error of doing nothing) and declare that."
        )
    return (f"metric direction {metric.get('direction')!r} must be 'higher': a task's metric is "
            f"its score, a number in [0, 1] where 1 is a perfect result.")


# --------------------------------------------------------------------------- #
# instantiate the template
# --------------------------------------------------------------------------- #
def _substitute(text: str, spec: dict[str, Any]) -> str:
    """Fill the template manifest's TODOs with what the spec knows.

    Only matters of record are filled: the task's id (`[task].name`), its platform
    (`[metadata].platform`) and a prebuilt image (`[environment].docker_image`); the metric's
    name goes into tests/anchor.json, see `_record_metric`. Physics, the
    simulation and the grader body are left as they are, because inventing them is exactly
    the failure mode this pipeline exists to prevent — an agent that "finishes" a task by
    writing a plausible grader has produced a task that scores nothing.
    """
    text = _set_toml_string(text, "task", "name", f"{TASK_ORG}/{spec['task']}")
    text = _set_toml_string(text, "metadata", "platform", str(spec.get("platform") or "TODO"))
    if spec.get("image"):
        # A fully-qualified prebuilt image ref. The engine runs an image named here in place
        # of building environment/Dockerfile, so instantiate() removes the template's
        # Dockerfile (see there).
        text = _set_toml_string(text, "environment", "docker_image", str(spec["image"]))
    return text


#: A table header, `[name]` or `[[name]]` (an array of tables), with an optional comment.
_TOML_HEADER = re.compile(r"^\s*(\[\[?)\s*([^\[\]#]+?)\s*\]\]?\s*(?:#.*)?$")


def _set_toml_string(text: str, table: str, key: str, value: str) -> str:
    """Set `key = "value"` in `[table]`, leaving every other line of the document as written.

    The template's comments are its documentation, so the manifest is edited line by line
    instead of being re-serialized. The key's line is replaced where the table has one;
    otherwise the line goes right below the table's header, and a table the document lacks
    is appended. `_filled_manifest` parses the result and refuses it unless every value
    landed where it belongs.
    """
    lines = text.splitlines(keepends=True)
    entry = f"{key} = {_toml_string(value)}\n"
    assignment = re.compile(rf"^\s*{re.escape(key)}\s*=")
    header: int | None = None
    for index, line in enumerate(lines):
        match = _TOML_HEADER.match(line)
        if match:
            if header is not None:
                break                                   # the table ended without the key
            if match.group(1) == "[" and match.group(2) == table:
                header = index
        elif header is not None and assignment.match(line):
            lines[index] = entry
            return "".join(lines)
    if header is None:
        body = "".join(lines)
        if body and not body.endswith("\n"):
            body += "\n"
        return f"{body}\n[{table}]\n{entry}"
    lines.insert(header + 1, entry)
    return "".join(lines)


def _toml_string(value: str) -> str:
    """`value` as a TOML basic string."""
    escaped = []
    for char in value:
        if char in '"\\':
            escaped.append("\\" + char)
        elif (ord(char) < 0x20 and char != "\t") or ord(char) == 0x7F:
            escaped.append(f"\\u{ord(char):04x}")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def _filled_manifest(spec: dict[str, Any]) -> str:
    """The template's task.toml with the spec filled in, checked before anything is written.

    A template whose text the line editor cannot fill (a renamed table, an inline table)
    must fail here, not produce a task that silently keeps the template's id or platform.
    """
    source = TEMPLATE_DIR / MANIFEST
    text = _substitute(source.read_text(encoding="utf-8"), spec)
    try:
        config = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{source}: the filled-in manifest does not parse: {exc}") from exc
    expected = {
        ("task", "name"): f"{TASK_ORG}/{spec['task']}",
        ("metadata", "platform"): str(spec.get("platform") or "TODO"),
    }
    if spec.get("image"):
        expected[("environment", "docker_image")] = str(spec["image"])
    for (table, key), value in expected.items():
        section = config.get(table)
        landed = section.get(key) if isinstance(section, dict) else None
        if landed != value:
            raise ValueError(
                f"{source}: could not set [{table}].{key} to {value!r} (it reads {landed!r})"
            )
    return text


def platform_keys() -> tuple[str, ...]:
    """The benchmark's platform keys (tasks/platforms.json), in file order."""
    return tuple(str(entry["key"]) for entry in json.loads(PLATFORMS_FILE.read_text(encoding="utf-8")))


def _record_metric(anchor_path: Path, spec: dict[str, Any]) -> None:
    """Write the spec's metric name into the copied tests/anchor.json.

    The anchor is the one place a task names its metric, and the registry export publishes
    it. The contributor's grader must report that metric. `direction` is always `higher` (a
    metric is a score; `instantiate` refuses a spec that says otherwise). `value` stays
    null: only a real run of the gate fills it.
    """
    metric = spec.get("metric") or {}
    if not metric.get("name") and not metric.get("direction"):
        return
    anchor = json.loads(anchor_path.read_text(encoding="utf-8"))
    if metric.get("name"):
        anchor["metric"] = str(metric["name"])
    anchor["direction"] = "higher"
    anchor_path.write_text(json.dumps(anchor, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _name_collision(repo: Path, task: str, target: Path) -> Path | None:
    """The folder of a DIFFERENT task already claiming this name, if any.

    The name is the part of `[task].name` after the `/`, whatever the org: the engine
    refuses a collection with two tasks of one id, and the registry export refuses two
    tasks of one slug. The template itself is discovered like any task, so the scan covers
    every collection, templates included.
    """
    for manifest in _manifests(repo):
        if manifest.parent == target:
            continue
        try:
            with manifest.open("rb") as handle:
                existing = tomllib.load(handle)
        except (OSError, tomllib.TOMLDecodeError):
            continue
        table = existing.get("task")
        name = table.get("name") if isinstance(table, dict) else None
        if isinstance(name, str) and name.rpartition("/")[2] == task:
            return manifest.parent
    return None


def collection_roots(repo: Path) -> list[Path]:
    """The task collections under ``repo`` (``tasks/`` and ``templates/``), or ``repo`` itself
    when it is a bare collection with neither (a throwaway test tree, a single folder)."""
    roots = [repo / name for name in COLLECTION_DIRS if (repo / name).is_dir()]
    return roots or [repo]


def _manifests(repo: Path) -> list[Path]:
    manifests: list[Path] = []
    for root in collection_roots(repo):
        manifests += sorted(root.rglob(MANIFEST))
    return manifests


def instantiate(spec: dict[str, Any], *, repo: Path, force: bool = False) -> Path:
    """Copy the template into `<repo>/tasks/<platform>/<task>/` and fill in what the spec knows.

    The spec's `task` becomes the name part of the task's id,
    `[task].name = "grounded-intelligence-initiative/<task>"`, so it must be a valid slug and
    unique across every task.toml in the repo — checked here, because the engine's own
    rejection would otherwise surface only at gate time with a cryptic message. Its
    `platform` must be one of the benchmark's platforms (tasks/platforms.json): it names the
    folder the task lands in. Its metric, when it declares a direction, must be higher-is-
    better: a metric is the task's score.
    """
    task = str(spec["task"])
    if not _SLUG.match(task):
        raise ValueError(
            f"task name {task!r} is not a valid slug (^[a-z0-9][a-z0-9_-]*$)"
        )
    if (reason := _not_a_score(spec.get("metric") or {})) is not None:
        raise ValueError(reason)
    platform = str(spec.get("platform") or "")
    if platform not in (keys := platform_keys()):
        raise ValueError(
            f"platform {platform!r} is not one of the benchmark's platforms "
            f"({' | '.join(keys)}; tasks/platforms.json)"
        )
    target = repo / "tasks" / platform / task
    if (claimed := _name_collision(repo, task, target)) is not None:
        raise ValueError(f"task name {task!r} is already claimed by {claimed}")
    manifest = _filled_manifest(spec)
    if target.exists():
        if not force:
            raise FileExistsError(
                f"{target} already exists; pass force=True to overwrite it"
            )
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(TEMPLATE_DIR, target,
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".ale-cache"))

    (target / MANIFEST).write_text(manifest, encoding="utf-8")
    _record_metric(target / "tests" / "anchor.json", spec)
    if spec.get("image"):
        # The manifest now names a prebuilt image, which the engine runs in place of a
        # build: the template's Dockerfile would describe an image nobody runs, so it goes.
        dockerfile = target / "environment" / "Dockerfile"
        if dockerfile.is_file():
            dockerfile.unlink()
    # The engine runs each entry through `bash`, whatever its mode; the bit is for running one
    # by hand. copytree preserves modes, but a template copied through a zip or a Windows
    # checkout may not have them.
    for entry in STAGE_ENTRIES:
        path = target / entry
        if path.is_file():
            path.chmod(path.stat().st_mode | 0o111)
    return target


# --------------------------------------------------------------------------- #
# the real gates
# --------------------------------------------------------------------------- #
def _engine(argv: list[str], *, timeout: int) -> subprocess.CompletedProcess[str]:
    """Run one `ale` subcommand from the pinned engine.

    `VIRTUAL_ENV` is cleared because this harness runs inside its own venv and uv would
    otherwise refuse to use the engine's; the docker socket is pinned because this machine
    has two contexts and a build that lands on the other daemon is invisible to the run.
    """
    env = dict(os.environ)
    env["VIRTUAL_ENV"] = ""
    env.setdefault("DOCKER_HOST", "unix:///var/run/docker.sock")
    return subprocess.run(  # noqa: S603 — fixed argv, no shell
        ["uv", "run", "ale", *argv],
        cwd=str(ENGINE_DIR), env=env, capture_output=True, text=True, timeout=timeout,
    )


def lint(repo: Path, *, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    """The cheap gate: everything answerable from the files alone.

    Runs `ale lint` over each task collection under ``repo`` (``tasks/``, ``templates/``)
    and stops at the first failing one; the repository root is never linted as a whole,
    because the engine would walk into ``vendor/ale`` and the venvs."""
    result: subprocess.CompletedProcess[str] | None = None
    for root in collection_roots(repo):
        result = _engine(["lint", str(root)], timeout=timeout)
        if result.returncode != 0:
            return result
    assert result is not None
    return result


@dataclass
class ValidatePasses:
    """The two episodes one `ale validate` runs per task, read from its run records.

    `untouched` is the NopHarness pass (nobody touched the sandbox; it must complete with
    `reward` 0.0) and `oracle` is the OracleHarness pass (the reference solution ran; it
    must complete, at or above the task's review line). Both maps are the episode's
    `result.json` `rewards`, which hold only `reward`, rounded to two decimals: the one
    value the engine reads. The `*_status` fields are the same records' `status`. The
    engine's own gate asks for 0.00 and 1.00 and fails validation on any miss
    (`untouched_not_completed`, `untouched_nonzero`, `oracle_not_completed`,
    `oracle_not_full`); `engine_failures` carries those codes as read from the run's
    `validation.json`. `metrics` are the oracle pass's diagnostics, the `metrics` of its
    `verification.json` — the measured value under the metric's name, `anchor_recorded`,
    the lock outcomes and the kit's unrounded `reward_exact` — which the engine records but
    never gates on; `*_diagnostic` is the same file's `diagnostic`, the kit's reason for a
    zero.
    """

    untouched: dict[str, float] | None = None
    oracle: dict[str, float] | None = None
    metrics: dict[str, float] = field(default_factory=dict)
    untouched_failure: str | None = None
    oracle_failure: str | None = None
    untouched_status: str | None = None
    oracle_status: str | None = None
    untouched_diagnostic: str | None = None
    oracle_diagnostic: str | None = None
    engine_failures: list[str] = field(default_factory=list)


def validate(task_dir: Path, *, runs_dir: Path, timeout: int = 14400
             ) -> tuple[subprocess.CompletedProcess[str] | None, ValidatePasses | None]:
    """The real run: `ale validate`'s untouched + oracle double pass on the pinned engine.

    The engine's exit status is not the verdict: it exits 2 on any miss of its own gate,
    and a reference solution that measures below 0.995 misses it by design
    (`oracle_not_full`), so `run_gates` classifies from the run records instead. Returns
    `(process, passes)`. `passes` is None
    when the run produced no records at all — a broken image, a crash before any episode —
    which is a real outcome and is reported as such, never smoothed into a zero. Only a run
    directory this call created is read: an engine that stops before its first episode
    (an image that does not build) creates none, and an earlier run's records must not
    stand in for it.
    """
    before = {path.name for path in runs_dir.glob("validate-*")}
    try:
        proc = _engine(["validate", str(task_dir), "--runs-dir", str(runs_dir)],
                       timeout=timeout)
    except subprocess.TimeoutExpired:
        return None, None
    return proc, _read_passes(runs_dir, task_id=_task_id(task_dir), ignore=frozenset(before))


def _task_id(task_dir: Path) -> str | None:
    """`[task].name` of the folder's task.toml, or None when it cannot be read."""
    try:
        with (task_dir / MANIFEST).open("rb") as handle:
            table = tomllib.load(handle).get("task")
    except (OSError, tomllib.TOMLDecodeError):
        return None
    name = table.get("name") if isinstance(table, dict) else None
    return name if isinstance(name, str) else None


#: The two passes, as `validate` names their episodes and `validation.json` its fields.
_PASSES = ("untouched", "oracle")
#: An episode directory of a validate run: `<org>.<name>-<pass>-<8 hex>` (the engine's
#: `task_component` of the task id, the pass, a random suffix).
_EPISODE_DIR = re.compile(r"^(?P<task>.+)-(?P<pass>untouched|oracle)-[0-9a-f]{8}$")


def _read_passes(runs_dir: Path, task_id: str | None = None,
                 ignore: frozenset[str] = frozenset()) -> ValidatePasses | None:
    """Read both validation episodes out of the newest validate run directory.

    The verdict comes from the framework's own records, not from anything the task printed:
    a number a task reports about itself is not evidence. Per pass, `result.json` gives the
    status, the rounded `reward` and a failure's message; `verification.json` (what the
    verify stage wrote, kept by the engine) gives the oracle's `metrics` and either pass's
    `diagnostic`. With `task_id` (task.toml's `[task].name`) only that task's records count:
    the newest run holding them is read, and a run of other tasks never answers for this
    one. Without it, the newest run and its first task are read. Run directories named in
    `ignore` are skipped.
    """
    runs = sorted((path for path in runs_dir.glob("validate-*")
                   if path.is_dir() and path.name not in ignore),
                  key=lambda p: p.stat().st_mtime, reverse=True)
    for run in runs:
        entry = _validation_entry(run / "validation.json", task_id)
        episodes = _episode_dirs(run, entry, task_id)
        if episodes or task_id is None:
            break
    else:
        return None
    passes = ValidatePasses(engine_failures=_failure_codes(entry))
    found = False
    for name, episode in episodes.items():
        record = _read_json(episode / "result.json")
        if not isinstance(record, dict):
            continue
        found = True
        rewards = record.get("rewards")
        rewards = ({k: float(v) for k, v in rewards.items()}
                   if isinstance(rewards, dict) else None)
        failure = record.get("failure")
        failure = failure.get("message") if isinstance(failure, dict) else None
        status = record.get("status")
        status = str(status) if status is not None else None
        verification = _read_json(episode / "verification.json")
        verification = verification if isinstance(verification, dict) else {}
        diagnostic = verification.get("diagnostic")
        diagnostic = diagnostic if isinstance(diagnostic, str) and diagnostic else None
        if name == "untouched":
            passes.untouched, passes.untouched_failure = rewards, failure
            passes.untouched_status, passes.untouched_diagnostic = status, diagnostic
        else:
            passes.oracle, passes.oracle_failure = rewards, failure
            passes.oracle_status, passes.oracle_diagnostic = status, diagnostic
            passes.metrics = _numbers(verification.get("metrics"))
    return passes if found else None


def _read_json(path: Path) -> Any:
    """The parsed file, or None when it is missing or not JSON."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _numbers(value: Any) -> dict[str, float]:
    """The numeric entries of a `metrics` object; `verification.json` may hold any JSON."""
    if not isinstance(value, dict):
        return {}
    return {str(k): float(v) for k, v in value.items()
            if isinstance(v, (int, float)) and not isinstance(v, bool)}


def _validation_entry(path: Path, task_id: str | None) -> dict[str, Any] | None:
    """The task's entry in the run's `validation.json` (`tasks[]`), or None without one.

    The entry whose `name` is `task_id`; without a `task_id`, the first (every run this tool
    starts validates exactly one task).
    """
    document = _read_json(path)
    tasks = document.get("tasks") if isinstance(document, dict) else None
    if not isinstance(tasks, list):
        return None
    entries = [entry for entry in tasks if isinstance(entry, dict)]
    if task_id is None:
        return entries[0] if entries else None
    return next((entry for entry in entries if entry.get("name") == task_id), None)


def _failure_codes(entry: dict[str, Any] | None) -> list[str]:
    """The engine's failure codes for the task (`validation.json`, `tasks[].failures[].code`).

    Diagnostic only: `oracle_not_full` is what the engine reports for every reference
    solution that measures below 0.995, so a code never decides the outcome by itself; the
    episode records and the task's review line do.
    """
    notices = entry.get("failures") if entry else None
    codes: list[str] = []
    for notice in notices if isinstance(notices, list) else []:
        code = notice.get("code") if isinstance(notice, dict) else None
        if code:
            codes.append(str(code))
    return codes


def _episode_dirs(run: Path, entry: dict[str, Any] | None,
                  task_id: str | None) -> dict[str, Path]:
    """`{pass: episode directory}` for the task: as `validation.json` names them, else by name.

    The engine writes `validation.json` only once both passes are over, so a run that
    stopped early leaves just the episode directories, `<org>.<name>-<pass>-<suffix>`. With
    a `task_id` only that task's directories count; without one, the first of each pass.
    """
    found: dict[str, Path] = {}
    for name in _PASSES:
        attempt = entry.get(name) if entry else None
        result_path = attempt.get("result_path") if isinstance(attempt, dict) else None
        if isinstance(result_path, str) and result_path:
            found[name] = (run / result_path).parent
    component = task_id.replace("/", ".") if task_id else None
    for episode in sorted(run.iterdir()):
        match = _EPISODE_DIR.match(episode.name)
        if (match and episode.is_dir() and match.group("pass") not in found
                and (component is None or match.group("task") == component)):
            found[match.group("pass")] = episode
    return found


# --------------------------------------------------------------------------- #
# orchestrator
# --------------------------------------------------------------------------- #
#: What follows a green gate: validation proves the task runs, not that it is hard.
_DIFFICULTY_STEP = (
    "measure difficulty: run frontier models with `ale run <task_dir> --agent <harness> "
    "--model <model>` and read each verdict's `reward`; the target is roughly below 0.5. "
    "Raise the engineering or perception challenge if a model saturates it, and rule out the "
    "pinned claude-code harness's two defects first (docs/contributing-a-task.md section 7)."
)
_NEXT_STEPS = [
    "Write environment/Dockerfile: the simulator and every stable dependency, final stage "
    "FROM an official ALE base at an exact version (lint rejects `latest`), python3 >= 3.12 "
    "world-traversable — or name a prebuilt image in task.toml "
    "(`[environment].docker_image`) and delete environment/Dockerfile.",
    "Replace the template's reach environment with your simulator, imported from the image.",
    "Write solution/solve.sh: the reference method, trained/run inside the agent's own "
    "budget, leaving a self-contained /home/user/submission/.",
    "Adapt tests/verify.py to your physics, keeping the abort handling, the match lock and "
    "the verdict through the kit; its metric must be the task's score, a number in [0, 1] "
    "where 1 is a perfect result, reported under tests/anchor.json's `metric` "
    "(`metric_name=`).",
    "Record the reference solution: run this gate, take the measured value off its answer "
    "(or off the `metrics` of the oracle episode's verification.json), write it into "
    "tests/anchor.json as `value` with its `source`, set `full_at` (the fraction of `value` "
    "a later re-validation must still reach) from the metric's measured seed-to-seed "
    "spread, and run the gate again until it answers `built`. `ale validate` alone reports "
    "`oracle_not_full` for a reference solution that measures below 0.995; this gate decides.",
]


def onboard(spec: dict[str, Any] | Path, *, repo: Path | None = None, force: bool = False,
            gate: bool = True, runs_dir: Path | None = None,
            validate_timeout: int = 14400) -> OnboardResult:
    """Instantiate a task from a spec and run the real gates.

    `gate=False` stops after instantiation — for a caller that wants the folder to hand to
    an agent, without paying for a container.
    """
    if isinstance(spec, Path):
        import yaml

        try:
            spec = yaml.safe_load(spec.read_text()) or {}
        except (OSError, Exception) as exc:  # noqa: BLE001 — a bad spec file is an outcome
            return OnboardResult(status="error", task="?",
                                 detail=f"cannot read the spec: {exc}")
    if not isinstance(spec, dict) or not spec.get("task"):
        return OnboardResult(status="error", task="?",
                             detail="the spec has no `task` name")

    task = str(spec["task"])
    repo = repo or DOMAIN_ROOT
    runs_dir = runs_dir or (REPO_ROOT / "runs")

    if reason := check_feasibility(spec):
        return OnboardResult(status="gave_up", task=task, giveup_reason=reason)

    try:
        task_dir = instantiate(spec, repo=repo, force=force)
    except (OSError, FileExistsError, KeyError, ValueError) as exc:
        return OnboardResult(status="error", task=task, detail=str(exc))

    if not gate:
        return OnboardResult(
            status="needs_input", task=task, task_dir=str(task_dir),
            next_steps=list(_NEXT_STEPS),
            detail="instantiated from the template; the environment, the oracle and the "
                   "grader's physics still have to be written.",
        )

    return run_gates(task=task, task_dir=task_dir, repo=repo, runs_dir=runs_dir,
                     validate_timeout=validate_timeout)


def runs_dir_refusal(repo: Path, runs_dir: Path) -> str | None:
    """Why the gate does not run with this repository root and this runs folder, or None.

    A `--repo` outside this repository is a task kept elsewhere: one that is not released
    here (docs/unreleased-tasks.md). Its run records hold the task (the instruction, the
    grader's output, the reference solution's run), so they must not be written into this
    checkout, which can push to the public repository. Both paths are compared resolved."""
    here = REPO_ROOT.resolve()
    repo, runs_dir = repo.resolve(), runs_dir.resolve()
    if repo != here and here not in repo.parents and (runs_dir == here or here in runs_dir.parents):
        return (f"--repo {repo} is outside this repository and the runs folder {runs_dir} is "
                f"inside it: the run records of a task kept elsewhere must not land in this "
                f"checkout. Pass --runs-dir with a folder outside {here}.")
    return None


def run_gates(*, task: str, task_dir: Path, repo: Path, runs_dir: Path,
              validate_timeout: int = 14400) -> OnboardResult:
    """Lint, validate — and classify the honest outcome.

    Separate from `onboard` because it is also the whole job when a task folder already
    exists: an agent that has just finished writing one asks exactly this question, and so
    do a contributor and a maintainer who validate a task.

    `built` means: the untouched episode completed with `reward` 0.0, the reference
    solution's episode completed, and the reference solution scored at or above the task's
    review line (`_review_record`: tests/anchor.json's `value` x `full_at`, compared with
    the unrounded reward), or its reward is 1.0 after the engine's rounding. The engine's
    own gate asks for 1.00 and reports `oracle_not_full` below it. This function reads the
    records rather than the exit status, because a sound task whose reference solution
    measures below 0.995 fails that gate every time, and because a task whose reference
    value is not recorded yet must come back as `needs_anchor`, not as an error.

    A grader reports its measurement under the name tests/anchor.json declares as `metric`.
    A verdict of the reference solution's run that carries metrics and none of that name is
    `needs_input`, with one exception. There is none for a verdict that the shared kit
    built, at any reward: the name was mistyped (`metric_name=`) or nothing was measured (a
    zero verdict); the registry export publishes the declared name, and
    scripts/trajectories.py reads a run's measurement under it (where the record is not
    1.0 x 1.0, a run above zero without it is not exported as a task log). The exception is
    a verdict that the kit did not build, which is told by `anchor_recorded`: the kit puts
    it into every verdict it builds (`measured_rewards`, `zero_verdict`), and a grader's
    own does not carry it. A grader that writes its own verdict is `built` without the
    declared metric at a reward of 1.00 after rounding and nowhere else (the untouched pass
    at 0.0, the oracle pass completed, the reference's value recorded), and the detail says
    that it reports no metric of the declared name; below 1.00 it is `needs_input` too.
    Either refusal also says what else the same run shows.

    `needs_anchor` means: the run measured the task's metric, and the reference solution's
    value is not recorded (the grader's verdict says `anchor_recorded` 0, or
    tests/anchor.json holds no `value`). It comes before the other classifications, as it
    always did: the first thing such a task needs is the number.

    Nothing runs when `repo` lies outside this repository and `runs_dir` inside it
    (`runs_dir_refusal`): that is an `error`. `runs_dir` is made absolute first, because
    the engine runs in vendor/ale and would read a relative path from there.
    """
    runs_dir = runs_dir.resolve()
    if refusal := runs_dir_refusal(repo, runs_dir):
        return OnboardResult(status="error", task=task, task_dir=str(task_dir), detail=refusal)
    linted = lint(repo)
    if linted.returncode != 0:
        return OnboardResult(
            status="needs_input", task=task, task_dir=str(task_dir),
            detail="`ale lint` rejected the task; fix these before anything is scored.",
            log_tail=_tail(linted.stderr or linted.stdout),
            next_steps=list(_NEXT_STEPS),
        )

    proc, passes = validate(task_dir, runs_dir=runs_dir, timeout=validate_timeout)

    if proc is None:
        return OnboardResult(
            status="needs_input", task=task, task_dir=str(task_dir),
            detail=f"`ale validate` exceeded its {validate_timeout}s deadline. If the "
                   f"oracle trains, raise task.toml's `[agent].timeout_sec` and the deadline; "
                   f"if it hangs, the solver is not answering the wire.",
            next_steps=list(_NEXT_STEPS),
        )
    if passes is None or (passes.oracle is None and passes.oracle_failure is None):
        return OnboardResult(
            status="needs_input", task=task, task_dir=str(task_dir),
            detail="`ale validate` produced no verdict — the image did not build, the "
                   "oracle did not run, or the verify stage crashed. The log tail says "
                   "which.",
            log_tail=_tail((proc.stderr or "") + (proc.stdout or "")),
            next_steps=list(_NEXT_STEPS),
        )

    metrics = passes.metrics
    oracle = passes.oracle or {}
    reward = oracle.get("reward")
    # The unrounded reward the kit records; the engine's two decimals when a grader wrote none.
    exact = metrics.get("reward_exact", reward)
    declared = _declared_metric(task_dir)
    if declared is not None and declared in metrics:
        metric, measured = declared, metrics[declared]
    else:
        metric, measured = _primary_metric(metrics)
    # The grader reported metrics, and none under the name tests/anchor.json declares.
    unreported = bool(metrics) and declared is not None and declared not in metrics
    # The shared kit puts `anchor_recorded` into every verdict it builds (`measured_rewards`
    # and `zero_verdict` both write it): a verdict without it is one the grader built itself.
    own_verdict = "anchor_recorded" not in metrics
    # Recorded unless the grader says otherwise (the kit's `anchor_recorded`) or the file
    # itself holds no `value` (a grader that reports no flag: for its own verdict the file
    # alone decides).
    anchored = (metrics.get("anchor_recorded", 1.0) >= 1.0
                and not _reference_unrecorded(task_dir))
    lock_ok = metrics.get("match_lock_ok")
    record = _review_record(task_dir)
    line = record[0] * record[1] if record else None
    # A record gives a line only when both numbers are what the domain lint holds them to:
    # `value` a score in (0, 1] (a reference solution that scores nothing shows nothing),
    # `full_at` a fraction in (0, 1].
    line_usable = record is not None and all(0.0 < number <= 1.0 for number in record)
    untouched_zero = (passes.untouched_status == "completed"
                      and passes.untouched is not None
                      and passes.untouched.get("reward") == 0.0)
    oracle_completed = passes.oracle_status == "completed" and passes.oracle is not None
    # The engine's own line: 1.0 after its rounding to two decimals.
    oracle_full = oracle_completed and reward == 1.0
    # The benchmark's line: what the reference solution measured at review, times the
    # tolerance of a re-validation. A reward of 0 is at no line, whatever the record says
    # (a reference solution that scores nothing shows nothing): without that the float
    # tolerance alone would put it at a line of 1e-9 or less.
    oracle_at_line = (oracle_completed and line_usable
                      and exact is not None and exact > 0.0
                      and exact >= line - _LINE_TOLERANCE)
    common = dict(
        task=task, task_dir=str(task_dir), reward=reward, oracle_reward_exact=exact,
        review_line=line, measured=measured, metric=metric, anchor_recorded=anchored,
        match_lock_ok=None if lock_ok is None else bool(lock_ok >= 1.0),
        untouched_zero=untouched_zero,
        engine_failures=list(passes.engine_failures),
    )

    if unreported and not (own_verdict and untouched_zero and oracle_full and anchored):
        # A verdict of the kit without the declared metric is refused at any reward. (A
        # grader's own verdict at a reward of 1.00 is accepted below, with the missing name
        # in the text.)
        reported = repr(metric) if metric else "no raw metric"
        if not metric and passes.oracle_diagnostic:
            # a zero verdict reports no raw metric on purpose; its reason says why
            reported += f" (diagnostic: {passes.oracle_diagnostic})"
        detail = (f"tests/anchor.json names the metric {declared!r}, but the grader "
                  f"reported {reported}.")
        publishes = "the anchor's name is what the registry export publishes for this task"
        oracle_summary = _pass_summary(passes.oracle, passes.oracle_status,
                                       passes.oracle_failure, passes.oracle_diagnostic,
                                       reward_exact=metrics.get("reward_exact"))
        lock_failed = lock_ok is not None and lock_ok < 1.0
        if own_verdict:
            # what such a grader is accepted at, and which part of it this run does not show
            missed = _other_faults(passes, untouched_zero, oracle_completed)
            if oracle_completed and not oracle_full:
                missed.append(f"the reference solution's reward is not 1.00 ({oracle_summary})")
            if not anchored:
                missed.append("tests/anchor.json holds no `value`, so the reference "
                              "solution's value is not recorded")
            detail += (f" The verdict carries no `anchor_recorded`, which the shared kit puts "
                       f"into every verdict it builds, so the grader wrote it itself. Such a "
                       f"grader is accepted without the declared metric only at a reward of "
                       f"1.00, with the untouched pass at 0.0 and the reference solution's "
                       f"value recorded, and that is not the case here: {'; '.join(missed)}. "
                       f"To have the task held to its review line like any other, report the "
                       f"score under the anchor's metric, or fix the anchor: {publishes}.")
            if lock_failed:
                detail += " The grader also reports a failed match lock (`match_lock_ok` 0)."
        else:
            # what else the gate will not accept the task for, once the metric is reported
            also = _other_faults(passes, untouched_zero, oracle_completed)
            if not (oracle_at_line or oracle_full):
                # The reward is what the gate reads. A failed lock has zeroed it; else, where
                # the pass completed and a value is recorded, it is short of the review line.
                if lock_failed:
                    also.append(_LOCK_FAULT)
                elif anchored and oracle_completed:
                    if line_usable and exact is not None and exact < line:
                        also.append(f"the reference solution scored {exact}, below the task's "
                                    f"review line {_number(line)} ({_record_text(record)})")
                    else:
                        also.append(f"the reference solution's reward ({oracle_summary}) is "
                                    f"neither 1.00 nor at a review line "
                                    f"({_record_text(record)})")
            detail += (f" Set `metric_name=` in tests/verify.py to the anchor's metric, or fix "
                       f"the anchor: {publishes}.")
            if also:
                detail += (" The same run also shows what else keeps the task from being "
                           "accepted: " + "; ".join(also) + ".")
        return OnboardResult(
            status="needs_input",
            detail=detail,
            next_steps=list(_NEXT_STEPS),
            **common,
        )
    if not anchored and measured is not None:
        # (A run that measured nothing has no value to record: it is classified below.)
        name_it = "" if declared else f", and name the metric there (`metric`: {metric!r})"
        return OnboardResult(
            status="needs_anchor",
            detail=(f"the run measured {metric} = {measured} (reward {reward}). Record it in "
                    f"tests/anchor.json as `value`{name_it}: it is the task's review record "
                    f"of its reference solution, and no score is computed from it. Set "
                    f"`full_at` (the fraction of `value` a later re-validation must still "
                    f"reach) and `source` beside it, then run the gate again; until the "
                    f"value is recorded the gate has no line to hold the reference solution "
                    f"to." + (_unsound_note(passes, untouched_zero, oracle_completed, lock_ok)
                             or _engine_note(passes.engine_failures, reward, accepted=False))),
            next_steps=[_NEXT_STEPS[-1]],
            **common,
        )
    broken = [f"the {name} pass ended with env_error ({failure})"
              for name, status, failure in (
                  ("untouched", passes.untouched_status, passes.untouched_failure),
                  ("oracle", passes.oracle_status, passes.oracle_failure))
              if status == "env_error"]
    if broken:
        return OnboardResult(
            status="needs_input",
            detail=("; ".join(broken) + ". The sandbox side failed (provisioning, guest service "
                    "or transport), so the run says nothing about the task yet."),
            log_tail=_tail(proc.stderr or ""),
            next_steps=["Fix the host side the failure names, then re-run the gate."],
            **common,
        )
    if not untouched_zero:
        untouched = _pass_summary(passes.untouched, passes.untouched_status,
                                  passes.untouched_failure, passes.untouched_diagnostic)
        return OnboardResult(
            status="needs_input",
            detail=(f"the untouched pass did not complete with reward 0.0 ({untouched}). "
                    "The verify stage must produce a real 0 verdict when nobody has touched "
                    "the sandbox — catch the missing submission and write `zero_verdict(...)` "
                    "instead of failing."),
            log_tail=_tail(proc.stderr or ""),
            next_steps=list(_NEXT_STEPS),
            **common,
        )
    scored = _measured_text(metric, measured)
    if exact is not None and exact != reward:
        scored += f", unrounded reward {exact}"
    if unreported and oracle_full:
        # Only a grader's own verdict at a reward of 1.00 reaches this point with the
        # declared metric unreported.
        first = (f"the first metric it reports is {metric!r}" if metric
                 else "it reports no metric of its own")
        return OnboardResult(
            status="built",
            detail=(f"verified: the untouched pass scored reward 0.0 and the reference solution "
                    f"scored reward {reward}, which is 1.0 after the engine's rounding. The "
                    f"grader writes its own verdict (it carries no `anchor_recorded`, which "
                    f"the shared kit puts into every verdict it builds) and reports no metric "
                    f"named {declared!r}, the name tests/anchor.json declares as `metric` "
                    f"({first}). A reward of 1.00 accepts such a task all the same; below it "
                    f"this gate refuses it, and it refuses a verdict of the kit without the "
                    f"declared metric at any reward. The registry export publishes the "
                    f"declared name for this task."),
            next_steps=[_DIFFICULTY_STEP],
            **dict(common, metric=None, measured=None),
        )
    if oracle_at_line or oracle_full:
        if oracle_at_line:
            where = (f"at or above the task's review line {_number(line)} "
                     f"({_record_text(record)})")
        elif line is not None:
            where = (f"which is 1.0 after the engine's rounding and passes whatever the "
                     f"record says ({_record_text(record)}, a line of {_number(line)})")
        else:
            where = ("which is 1.0 after the engine's rounding (tests/anchor.json holds no "
                     "numeric `value` and `full_at`, so no review line is recorded)")
        return OnboardResult(
            status="built",
            detail=(f"verified: the untouched pass scored reward 0.0 and the reference solution "
                    f"scored reward {reward} ({scored}), {where}."
                    + _engine_note(passes.engine_failures, reward, accepted=True)),
            next_steps=[_DIFFICULTY_STEP],
            **common,
        )
    code = "oracle_not_full" if oracle_completed else "oracle_not_completed"
    oracle_summary = _pass_summary(passes.oracle, passes.oracle_status,
                                   passes.oracle_failure, passes.oracle_diagnostic,
                                   reward_exact=metrics.get("reward_exact"))
    if not oracle_completed:
        detail = (f"the oracle pass did not complete ({oracle_summary}); `ale validate` fails "
                  f"this as `{code}`. The reference solution has to run to its end and be "
                  f"scored before a task can be accepted.")
    elif line is None:
        detail = (f"the reference solution scored below 1.0 ({oracle_summary}) and "
                  f"tests/anchor.json holds no numeric `value` and `full_at`, so there is no "
                  f"review line to accept it at; the only line left is the engine's, a "
                  f"reward of 1.0 after rounding, which `ale validate` fails as `{code}`. "
                  f"Record what the reference solution measured as `value`, and `full_at`, "
                  f"the fraction of it a later re-validation must still reach.")
    elif not line_usable:
        detail = (f"the reference solution scored below 1.0 ({oracle_summary}) and the "
                  f"record in tests/anchor.json is not a line a score can be held to "
                  f"({_record_text(record)}, a line of {_number(line)}): `value` is what the "
                  f"reference solution measured on the task's metric, a score in (0, 1], and "
                  f"`full_at` a fraction in (0, 1]. `ale validate` fails this run as "
                  f"`{code}`.")
    else:
        detail = (f"the reference solution scored {exact} ({oracle_summary}), below the "
                  f"task's review line {_number(line)} ({_record_text(record)}); `ale "
                  f"validate` fails this run as `{code}` too.")
        if lock_ok is not None and lock_ok < 1.0:
            # the zero is the lock's, whatever the run measured: say that, not the causes below
            detail += (f" The match lock failed (`match_lock_ok` 0), which zeroes the reward "
                       f"whatever was measured ({_measured_text(metric, measured)}): the "
                       f"reference solution has to react to what it is given.")
        else:
            detail += (" A task whose reference solution does not reach its own review record "
                       "is not accepted: either the reference solution no longer solves the "
                       "task as it did when `value` was recorded, or the record came from a "
                       "different setup (another image, machine or set of episodes), or "
                       "`full_at`, the tolerance of a re-validation, leaves no room for the "
                       "metric's seed-to-seed spread.")
    return OnboardResult(
        status="needs_input",
        detail=detail,
        log_tail=_tail(proc.stderr or ""),
        next_steps=list(_NEXT_STEPS),
        **common,
    )


#: How far below its review line a reference solution may land and still be at it: float
#: noise of the product `value` x `full_at`, nothing more.
_LINE_TOLERANCE = 1e-9


def _review_record(task_dir: Path) -> tuple[float, float] | None:
    """`(value, full_at)` of tests/anchor.json when both are finite numbers, else None.

    `value` is what the task's reference solution measured when the task was reviewed, and
    `full_at` the fraction of it a later re-validation must still reach; their product is
    the task's review line. Neither is part of any score.
    """
    try:
        anchor = json.loads((task_dir / "tests" / "anchor.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(anchor, dict):
        return None
    numbers = (anchor.get("value"), anchor.get("full_at"))
    if any(isinstance(number, bool) or not isinstance(number, (int, float))
           or not math.isfinite(number) for number in numbers):
        return None
    return float(numbers[0]), float(numbers[1])


def _reference_unrecorded(task_dir: Path) -> bool:
    """Whether tests/anchor.json is readable and holds no `value` (null, or no such key): the
    authoring state of a task whose reference solution has not been recorded yet."""
    try:
        anchor = json.loads((task_dir / "tests" / "anchor.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(anchor, dict) and anchor.get("value") is None


def _record_text(record: tuple[float, float] | None) -> str:
    """The review record as the detail texts quote it."""
    if record is None:
        return "tests/anchor.json holds no numeric `value` and `full_at`"
    return f"tests/anchor.json: `value` {record[0]} x `full_at` {record[1]}"


def _number(value: float) -> str:
    """A review line for a detail text: ten significant digits, without float noise. A whole
    number keeps one decimal (`1.0`, not `1`), so that it reads as a score."""
    text = f"{value:.10g}"
    return text if any(mark in text for mark in ".en") else text + ".0"


def _measured_text(metric: str | None, measured: float | None) -> str:
    """What the grader measured, as the detail texts quote it."""
    if metric is None:
        return "the grader reported no metric of its own"
    return f"{metric} = {measured}"


#: A failed match lock, as the detail texts name it (the kit's rule: `locks_ok=False`).
_LOCK_FAULT = ("the match lock failed (`match_lock_ok` 0), which zeroes the reward whatever was "
               "measured")


def _other_faults(passes: ValidatePasses, untouched_zero: bool, oracle_completed: bool,
                  lock_ok: float | None = None) -> list[str]:
    """What the records of a run show beside the thing an answer is about, each as a clause:
    an untouched pass that did not complete with reward 0.0, an oracle pass that did not
    complete, and a failed match lock (looked at when `lock_ok` is given). Empty when the
    run shows none of them."""
    also = []
    if not untouched_zero:
        untouched = _pass_summary(passes.untouched, passes.untouched_status,
                                  passes.untouched_failure, passes.untouched_diagnostic)
        also.append(f"the untouched pass did not complete with reward 0.0 ({untouched})")
    if not oracle_completed:
        oracle = _pass_summary(passes.oracle, passes.oracle_status, passes.oracle_failure,
                               passes.oracle_diagnostic)
        also.append(f"the oracle pass did not complete ({oracle})")
    if lock_ok is not None and lock_ok < 1.0:
        also.append(_LOCK_FAULT)
    return also


def _unsound_note(passes: ValidatePasses, untouched_zero: bool, oracle_completed: bool,
                  lock_ok: float | None) -> str:
    """What else the records of a `needs_anchor` run show, or "" when nothing.

    `needs_anchor` comes before every other classification, so the answer carries the
    measured value even when the same run would be refused once the value is recorded. This
    says so, in place of the note about the engine's `oracle_not_full`, which is expected
    only of a sound run.
    """
    also = _other_faults(passes, untouched_zero, oracle_completed, lock_ok)
    if not also:
        return ""
    return (" The same run also shows what the gate will refuse the task for once the value "
            "is recorded: " + "; ".join(also) + ". Fix that first: a value measured in such a "
            "run may not be the one to record.")


def _engine_note(engine_failures: list[str], reward: float | None, *, accepted: bool) -> str:
    """What to say about the engine's own gate when it disagrees with this one.

    `ale validate` asks every reference solution for a reward of 1.00 after rounding, so one
    that measures below 0.995 always gets `oracle_not_full` from it. Nothing is said when
    the reference solution did score 1.0.
    """
    if reward is None or reward == 1.0:
        return ""
    reported = ("The engine's own gate reported `oracle_not_full` for this run"
                if "oracle_not_full" in engine_failures
                else "The engine's own gate fails such a run as `oracle_not_full`")
    ending = ("That is expected, and this gate accepts the task." if accepted
              else "That is expected, and is not what keeps the task from being accepted.")
    return (f" {reported}: `ale validate` asks every reference solution for a reward of 1.00, "
            f"which one that measures below 0.995 cannot give. {ending}")


def _pass_summary(rewards: dict[str, float] | None, status: str | None,
                  failure: str | None, diagnostic: str | None,
                  reward_exact: float | None = None) -> str:
    """One pass as its records state it: the failure or the rewards, then what explains them."""
    parts = [failure or str(rewards)]
    if reward_exact is not None:
        parts.append(f"reward_exact {reward_exact}")
    if status not in (None, "completed"):
        parts.append(f"status {status}")
    if diagnostic:
        parts.append(f"diagnostic: {diagnostic}")
    return "; ".join(parts)


def _declared_metric(task_dir: Path) -> str | None:
    """The metric tests/anchor.json declares, or None when it names none (the template's `TODO`)."""
    try:
        metric = json.loads((task_dir / "tests" / "anchor.json").read_text(encoding="utf-8")).get("metric")
    except (OSError, ValueError, AttributeError):
        return None
    return metric if isinstance(metric, str) and metric not in ("", "TODO") else None


def _primary_metric(metrics: dict[str, float]) -> tuple[str | None, float | None]:
    """The task's raw metric — whichever metrics key is not framework bookkeeping.

    `ratio` is bookkeeping of the earlier kit, which a task that has not copied the kit
    again still reports.
    """
    reserved = {"ratio", "anchor_recorded", "match_lock_ok", "reward_exact",
                "probes_total", "probes_passed", "episodes_aborted"}
    for name, value in metrics.items():
        if name not in reserved:
            return name, value
    return None, None


def _tail(text: str, limit: int = 2000) -> str | None:
    text = (text or "").strip()
    return text[-limit:] if text else None


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="ale-onboard",
        description="Build an ALE-shaped robotics task and gate it: `ale lint`, `ale validate`, "
                    "and the benchmark's own reading of the run records (built | needs_anchor | "
                    "needs_input | gave_up | error).",
    )
    parser.add_argument("spec", type=Path, nargs="?",
                        help="spec YAML (task, platform, metric, optional image)")
    parser.add_argument("--gate-only", type=Path, metavar="TASK_DIR",
                        help="skip instantiation; lint + validate an existing task folder")
    parser.add_argument("--repo", type=Path, default=DOMAIN_ROOT,
                        help="the repository root holding tasks/ and templates/ "
                             "(default: this repository)")
    parser.add_argument("--runs-dir", type=Path, default=None,
                        help="where `ale validate` writes its run records (default: runs/ in "
                             "this repository); made absolute. With a --repo outside this "
                             "repository it must lie outside it too")
    parser.add_argument("--force", action="store_true",
                        help="overwrite an existing task folder")
    parser.add_argument("--no-gate", action="store_true",
                        help="instantiate only; do not lint or validate")
    parser.add_argument("--validate-timeout", type=int, default=14400)
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    args = parser.parse_args(argv)

    # Absolute, from the caller's directory: the engine runs in vendor/ale, where a relative
    # path would put the run records inside this checkout and the gate would not find them.
    runs_dir = (args.runs_dir or (REPO_ROOT / "runs")).resolve()
    if args.gate_only:
        task_dir = args.gate_only.resolve()
        result = run_gates(task=task_dir.name, task_dir=task_dir, repo=args.repo.resolve(),
                           runs_dir=runs_dir, validate_timeout=args.validate_timeout)
    elif args.spec:
        result = onboard(args.spec, repo=args.repo.resolve(), force=args.force,
                         gate=not args.no_gate, runs_dir=runs_dir,
                         validate_timeout=args.validate_timeout)
    else:
        parser.error("give a spec, or --gate-only <task_dir>")

    if args.json:
        print(result.to_json())
    else:
        print(f"[ale-onboard] {result.status}: {result.task}"
              + (f"  reward={result.reward}" if result.reward is not None else "")
              + (f"  review_line={_number(result.review_line)}"
                 if result.review_line is not None else ""))
        if result.giveup_reason:
            print(f"  gave up: {result.giveup_reason}")
        if result.detail:
            print(f"  {result.detail}")
        for step in result.next_steps:
            print(f"  - {step}")
        if result.log_tail:
            print(f"  --- log tail ---\n{result.log_tail}")
    # built / needs_anchor / needs_input / gave_up are all real answers; only a crash is a
    # failure of this tool.
    return 1 if result.status == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
