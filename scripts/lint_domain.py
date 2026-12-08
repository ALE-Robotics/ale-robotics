"""Domain lint — the policies upstream's `ale lint` cannot know about.

`ale lint` checks what the engine owns: `task.toml` parses against the strict schema, the
stage entries exist, every base image a FROM names directly carries an exact version (a FROM
through a build argument is not checked). It has no opinion about whether
a metric can be compared across contributors' hardware, whether a metric is a score, whether
an anchor's provenance is recorded, or whether a practice grader quietly imports the anchor.
Those are the robotics domain's rules, and without this file they erode task by task.

Eight batteries:

1. **Hardware-invariant metrics.** `tests/anchor.json` names the metric (`metric`). A metric
   naming a wall-clock quantity measures the machine, not the method — two contributors doing
   identical work would score differently.
2. **A metric that is a score.** A task's reward is its metric, as measured: a quantity in
   [0, 1] where 1 is a perfect result. So `value`, what the task's reference solution measured
   on that metric when the task was reviewed, lies in (0, 1]; `full_at`, the fraction of
   `value` a later re-validation must still reach, is present and lies in (0, 1]; and a
   `direction` other than `higher` is refused (the key may be left out; a null is not
   `higher`). A metric on another scale (a cost, a count, a gain in points) has to be
   redefined in the task; the kit refuses to grade it. Its name is the task's own: not one
   of the keys the kit writes into every verdict itself.
3. **Visible-surface isolation.** Nothing in `environment/setup/payload/` (the agent-visible
   channel) may read the anchor or the grader, and the practice grader reports the raw metric
   it measured on its practice seeds only — nothing relative to the reference solution, and
   nothing it labels a score or a reward.
4. **Image hygiene.** No privileged flags, and no per-task image (`environment/Dockerfile`, or
   a separate verifier's `tests/Dockerfile`) may bake in the hidden surface (`tests/`, the
   anchor, `solution/`) or a task's answers.
5. **Anchor provenance.** Every anchor records where its number came from, and the number is
   never a paper's printed figure — the reference solution's own measured value only.
6. **Completeness.** `task.toml` carries `schema_version = "1.4+ale.1"` and a `[task].name`
   of the form `org/slug`, and the folder holds `instruction.md`, an image to run in
   (`environment/Dockerfile`, or a prebuilt `[environment].docker_image`), `tests/test.sh`,
   `solution/solve.sh` and `tests/anchor.json` — cheap static forms of what the engine would
   reject anyway, caught before a container is ever started.
7. **Identity, platform and placement.** The org part of `[task].name` is the benchmark's,
   `grounded-intelligence-initiative` (`TASK_ORG`); `metadata.platform` (`[metadata].platform`
   in `task.toml`) is one of the benchmark's platforms (`tasks/platforms.json`, owned by this
   repository); and a landed task sits exactly at `tasks/<platform>/<slug>/`: the folder name
   is the slug (the part of `[task].name` after `/`), the parent folder is
   `metadata.platform`. A contribution's pull request puts the folder there directly, so this
   is the check that keeps the tree and the registry in agreement.
8. **Unreleased tasks.** A task that has not been released into this repository is
   developed elsewhere and carries a marker (`solution/UNRELEASED`, and the same line as a
   first-line comment in its companion tests and its card) and, for large files, asset lists
   that name an unreleased address (scripts/unreleased.py owns both forms;
   docs/unreleased-tasks.md). In the default mode, which is this repository's, a marker
   file, a marker comment or an unreleased asset address is a finding: such a task must not
   be here. `--unreleased` is the mode for unreleased tasks. A task folder it is given (or
   every task of a folder of task folders) must carry a well-formed marker, and unreleased
   asset lists are accepted. A repository root it is given (a task's workspace, a checkout
   of an overlay on this repository) must hold at least one such task; a task without a
   marker there is linted as a released one; a marker comment in the tests or the cards
   must be the marker of a task of the tree; and where every task is unreleased, every
   companion test must begin with one.

A `task.yaml` with no `task.toml` in its folder or above it is a task in the retired core/v1
form. The engine finds tasks by `task.toml` alone and would pass over such a folder without a
word, so the lint reports it.

Run: `uv run python scripts/lint_domain.py [--unreleased] [paths...]` (default: this repository)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
# scripts/unreleased.py, whether this file runs as a script or is loaded by path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import unreleased as _unreleased  # noqa: E402

#: The repository root holds the task collections side by side (flat layout).
DEFAULT_DOMAIN = REPO_ROOT
#: The collections the lint walks. Never the repository root itself: a bare rglob would
#: descend into vendor/ale and the venvs.
COLLECTION_DIRS = ("tasks", "templates")
#: The slug alphabet a folder name and `metadata.platform` must share (they are path
#: segments of the landing directory).
_SEGMENT = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
#: A task id, `org/slug`, each part in the slug alphabet (the engine's `TaskId`).
_TASK_ID = re.compile(r"([a-z0-9][a-z0-9_-]*)/([a-z0-9][a-z0-9_-]*)")

#: The manifest the engine reads, and the one schema revision it accepts.
MANIFEST = "task.toml"
SCHEMA_VERSION = "1.4+ale.1"
#: The manifest of the retired core/v1 form (before the Harbor layout).
RETIRED_MANIFEST = "task.yaml"
#: The org part of every task id in this benchmark: `[task].name` is
#: "grounded-intelligence-initiative/<slug>", the GitHub organization that owns the benchmark,
#: in lower case.
TASK_ORG = "grounded-intelligence-initiative"

#: What the batteries read, relative to the task folder (Harbor layout).
ANCHOR = "tests/anchor.json"
PAYLOAD = "environment/setup/payload"
#: The images a task builds: the solver's, and a separate verifier's (build context tests/).
DOCKERFILES = ("environment/Dockerfile", "tests/Dockerfile")
#: The folders those Dockerfiles sit in, so a finding names the task, not the folder.
_IMAGE_DIRS = frozenset(path.split("/")[0] for path in DOCKERFILES)
#: The files every task needs besides task.toml, an image and the anchor (battery 6).
REQUIRED_FILES = (
    ("instruction.md", "the agent is told nothing"),
    ("tests/test.sh", "nothing scores the artifact"),
    ("solution/solve.sh", "`ale validate` has no reference solution to run"),
)

#: The benchmark's platform vocabulary: the only values `metadata.platform` may take, and so
#: the only folders directly under tasks/. This repository owns it; the registry export copies
#: it into the document it publishes.
PLATFORMS_FILE = REPO_ROOT / "tasks" / "platforms.json"


def platform_keys(path: Path = PLATFORMS_FILE) -> tuple[str, ...]:
    """The registered platform keys, in file order."""
    return tuple(str(entry["key"]) for entry in json.loads(path.read_text(encoding="utf-8")))


def read_manifest(task_dir: Path) -> dict:
    """The task's task.toml as a dict. Raises OSError or ValueError (TOMLDecodeError,
    UnicodeDecodeError) when it cannot be read."""
    with open(task_dir / MANIFEST, "rb") as fh:
        return tomllib.load(fh)


def _table(manifest: dict, key: str) -> dict:
    """A table of the manifest, or an empty one when it is absent or not a table."""
    value = manifest.get(key)
    return value if isinstance(value, dict) else {}


def split_name(name: object) -> tuple[str, str] | None:
    """(org, slug) of a valid `[task].name`, or None when it is not `org/slug`."""
    match = _TASK_ID.fullmatch(name) if isinstance(name, str) else None
    return (match.group(1), match.group(2)) if match else None


def _number(value: object) -> float | None:
    """`value` as a float when it is a JSON number (a bool, a string or a list is not one)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)

# A metric whose name carries one of these TOKENS measures the hardware. Matching is on
# whole tokens — the underscore-, dash- or camelCase-separated alphabetic segments of the
# name — never on substrings: `planning_time_ms`, `control_frequency_hz`, `fps`,
# `throughput_fps`, `inferenceLatency` are refused; `rms_error`, `rmse`, `items_total`,
# `timesteps_to_goal` pass (the old substring regex swept up `rms` via `ms` and
# `timesteps` via `time`). `runtime`/`walltime`/`wallclock` are listed explicitly because
# the substring rule used to catch them through `time`.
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

#: Names the grading kit uses itself in a verdict's `metrics`: `anchor_recorded` and the
#: match lock's three entries, which it writes; `reward_exact`, which it writes and refuses
#: as a task's metric; and `ratio`, which it refuses (the mark of a verdict of the earlier
#: kit, relative to the reference solution). A task's metric of one of these names is a task
#: error at grading time, or replaces the kit's entry in the record, or is replaced by it.
_KIT_METRIC_KEYS = frozenset((
    "ratio", "anchor_recorded", "reward_exact", "match_lock_ok", "probes_total", "probes_passed",
))

# An anchor `source` that cites a paper's number is refused — unless the sentence is the
# disclaimer we ask for ("not the paper's figure", "never a published figure", ...).
_PAPER_MENTION = re.compile(r"paper|reported|published", re.IGNORECASE)
_PAPER_DISCLAIMER = re.compile(r"(not|never)( the| a| any)? (paper|published|printed|reported)", re.IGNORECASE)

# Applies to Dockerfile RUN/CMD text: a task image that can escalate is not a sandbox.
_FORBIDDEN = (
    (re.compile(r"--privileged", re.IGNORECASE), "privileged mode"),
    (re.compile(r"\bcap[_-]add\b", re.IGNORECASE), "adding Linux capabilities"),
    (re.compile(r"--security-opt", re.IGNORECASE), "overriding security options"),
    (re.compile(r"--network[=\s]+host", re.IGNORECASE), "host networking"),
)

# Applies to COPY/ADD only. An image is environment-only; the hidden surface arrives at verify
# time or not at all, and an image layer is readable by anyone who can run the image. tests/
# and solution/ lie outside the build context (environment/, less setup/), so only a copy
# placed inside it could be brought in. The names of the retired core/v1 form (verify,
# oracle, task.yaml) stay on the list.
_HIDDEN_IN_IMAGE = (
    (re.compile(r"\btests\b", re.IGNORECASE), "the tests stage (grader + anchor)"),
    (re.compile(r"\bverify\b", re.IGNORECASE), "the verify stage (grader + anchor)"),
    (re.compile(r"\banchor\.json\b", re.IGNORECASE), "the metric anchor"),
    (re.compile(r"\bsolution\b", re.IGNORECASE), "the solution (the reference solution)"),
    (re.compile(r"\boracle\b", re.IGNORECASE), "the oracle (the reference solution)"),
    (re.compile(r"\btask\.(toml|yaml)\b", re.IGNORECASE), "the manifest"),
)

# Applies to anything under environment/setup/payload/ — the agent-visible channel. The tests
# stage is matched only where a path can mean nothing else: relative to the setup stage
# (../tests: /opt/ale/setup and /opt/ale/tests are siblings), at its staged location, and by
# the grader's own files. A bare `tests/` is too common a folder name (a library's own test
# suite is not the grader). verify/ is the stage's name in the retired core/v1 form.
_VISIBLE_FORBIDDEN = (
    (re.compile(r"anchor", re.IGNORECASE), "the anchor"),
    (re.compile(r"\.\./tests\b", re.IGNORECASE), "the tests stage (../tests)"),
    (re.compile(r"/opt/ale/tests\b", re.IGNORECASE), "the tests stage (/opt/ale/tests)"),
    (re.compile(r"(?<!\w)tests/(verify|grader|grader_config|test\.sh|robotics_grader)\b",
                re.IGNORECASE),
     "the grader (tests/)"),
    (re.compile(r"\.\./verify", re.IGNORECASE), "the verify stage (../verify)"),
    (re.compile(r"(?<!\w)verify/", re.IGNORECASE), "the verify stage (verify/)"),
    (re.compile(r"robotics_grader", re.IGNORECASE), "the grading kit"),
)

# A practice grader prints the raw metric it measured on its practice seeds. A ratio to the
# reference solution would give the reference's value away by one division, and a number
# labelled as a score or a reward would pass a practice-seed measurement off as the graded
# result.
_VISIBLE_LEAKY_OUTPUT = (
    (re.compile(r'"ratio"'), "a ratio"),
    (re.compile(r'"score"'), "a score"),
    (re.compile(r'"reward"\s*:'), "a framework reward"),
)


def _strip_comments(text: str) -> str:
    """Drop full-line comments — prose mentioning the anchor is not an instruction."""
    return "\n".join(line for line in text.splitlines()
                     if not line.lstrip().startswith("#"))


def _copy_targets(dockerfile: str) -> list[str]:
    out = []
    for line in _strip_comments(dockerfile).splitlines():
        stripped = line.strip()
        if re.match(r"^(COPY|ADD)\b", stripped, re.IGNORECASE):
            out.append(stripped)
    return out


# --------------------------------------------------------------------------- #
# task batteries
# --------------------------------------------------------------------------- #
def lint_task(task_dir: Path) -> list[str]:
    rel = task_dir.name
    problems: list[str] = []

    try:
        manifest = read_manifest(task_dir)
    except (OSError, ValueError) as exc:
        return [f"{rel}: cannot read {MANIFEST}: {exc}"]

    if manifest.get("schema_version") != SCHEMA_VERSION:
        problems.append(f"{rel}: {MANIFEST} has no `schema_version = \"{SCHEMA_VERSION}\"` — "
                        f"the engine's task.toml schema requires exactly that value")
    task_name = _table(manifest, "task").get("name")
    parts = split_name(task_name)
    if parts is None:
        problems.append(f"{rel}: {MANIFEST} [task].name {task_name!r} is not 'org/slug' (each "
                        f"part ^[a-z0-9][a-z0-9_-]*$) — the stable identity the engine demands")
    elif parts[0] != TASK_ORG:
        problems.append(f"{rel}: {MANIFEST} [task].name {task_name!r} is outside the benchmark's "
                        f"org: every task here is '{TASK_ORG}/<slug>'")
    environment = _table(manifest, "environment")
    if not (task_dir / "environment" / "Dockerfile").is_file() \
            and not environment.get("docker_image") and not environment.get("vm_image"):
        problems.append(f"{rel}: no environment/Dockerfile and no [environment].docker_image — "
                        f"the task has no environment to run in")
    for entry, why in REQUIRED_FILES:
        if not (task_dir / entry).is_file():
            problems.append(f"{rel}: no {entry} — {why}")

    meta = _table(manifest, "metadata")
    platforms = platform_keys()
    if meta.get("platform") not in platforms:
        problems.append(f"{rel}: metadata.platform {meta.get('platform')!r} is not one of the "
                        f"benchmark's platforms ({' | '.join(platforms)}; tasks/platforms.json)")

    # Retired metadata keys: metadata.genre / metadata.paper (design 20260902 §8: one kind of
    # task, an agentic robotics task) and metadata.direction / metadata.metric (2026-10-15:
    # platform is the only taxonomy field, and the metric and its direction live in
    # tests/anchor.json, where the grader reads them). Nothing here reads or requires them;
    # a task that still carries them is not wrong, merely stale.

    if "validate" in manifest:
        problems.append(f"{rel}: {MANIFEST} carries a `validate` table — the engine has none "
                        f"(validate is the untouched-zero / oracle-one double pass), and "
                        f"task.toml is strict: unknown keys fail. The tolerance for a "
                        f"re-validation of the reference solution is `full_at` in {ANCHOR}")

    problems += _lint_anchor(task_dir, rel)
    problems += _lint_visible(task_dir, rel)
    return problems


def _lint_anchor(task_dir: Path, rel: str) -> list[str]:
    """tests/anchor.json: the task's metric, and its record of its reference solution.

    The record is review material, not a part of any score: `value` is what the reference
    solution measured on the task's metric when the task was reviewed, and `full_at` the
    fraction of it a later re-validation must still reach. Both lie in (0, 1], because the
    metric is the task's score."""
    path = task_dir / ANCHOR
    if not path.is_file():
        missing = (f"{rel}: no {ANCHOR} — the task names no metric and holds no record of "
                   f"its reference solution")
        return [missing]
    try:
        anchor = json.loads(path.read_text())
    except (OSError, ValueError) as exc:
        return [f"{rel}: cannot read {ANCHOR}: {exc}"]

    problems = []
    metric = str(anchor.get("metric") or "")
    if not metric or metric == "TODO":
        problems.append(f"{rel}: {ANCHOR} names no `metric` — a task with no named "
                        f"metric cannot be compared to anything")
    elif hw_metric_token(metric):
        problems.append(
            f"{rel}: metric {metric!r} is hardware-dependent (token {hw_metric_token(metric)!r}). "
            f"It measures the machine, not the method. Use an outcome metric, or recast a "
            f"timing headline as a pass/fail real-time threshold")
    elif metric in _KIT_METRIC_KEYS:
        problems.append(
            f"{rel}: metric {metric!r} is a name the grading kit uses itself in every "
            f"verdict's `metrics` (its own entries, and `ratio`, which it refuses). Give the "
            f"task's score a name of its own")
    # An explicit null is not `higher`: graders read the key with 'higher' as the default
    # of a missing one, and a null is neither.
    direction = anchor.get("direction")
    if "direction" in anchor and direction != "higher":
        problems.append(
            f"{rel}: {ANCHOR} `direction` is {direction!r} — a task's metric is its score, a "
            f"quantity in [0, 1] where 1 is a perfect result, so the only direction is "
            f"'higher' (the key may be left out). Redefine a lower-is-better quantity in the "
            f"task as such a score; the kit refuses to grade it as it is")

    value = anchor.get("value")
    if value is None:
        problems.append(
            f"{rel}: anchor value is null — run the gate once and record what the reference "
            f"solution measured. (Expected while authoring; never in a landed task.)")
    elif _number(value) is None:
        problems.append(f"{rel}: anchor value {value!r} is not a number")
    elif not 0 < _number(value) <= 1:
        problems.append(
            f"{rel}: anchor value {value} is not in (0, 1]. `value` records what the "
            f"reference solution measured on the task's metric, and that metric is the "
            f"task's score: a quantity in [0, 1] where 1 is a perfect result. A metric on "
            f"another scale (a cost, a count, a gain in points) has to be redefined in the "
            f"task as such a score, and a reference solution that measures nothing shows "
            f"nothing")

    full_at = anchor.get("full_at")
    if full_at is None:
        problems.append(
            f"{rel}: anchor has no `full_at` — the fraction of `value` that a later "
            f"re-validation of the reference solution must still reach: the benchmark's gate "
            f"accepts the task at `value` x `full_at`. Size it from the metric's measured "
            f"seed-to-seed spread (1.0 when the reference solution measures the same value "
            f"every time)")
    elif _number(full_at) is None:
        problems.append(f"{rel}: anchor full_at {full_at!r} is not a number")
    elif not 0 < _number(full_at) <= 1:
        problems.append(
            f"{rel}: anchor full_at {full_at} must lie in (0, 1] — it is the fraction of "
            f"`value` that a re-validation of the reference solution must still reach")

    source = anchor.get("source")
    source = source.strip() if isinstance(source, str) else ""
    if not source or source.startswith("TODO"):
        problems.append(f"{rel}: anchor has no `source` — an unattributed record of the "
                        f"reference solution cannot be audited")
    elif _PAPER_MENTION.search(source) and not _PAPER_DISCLAIMER.search(source):
        problems.append(f"{rel}: anchor source mentions the paper's number; the anchor must be "
                        f"the reference solution's own measured value")

    return problems


def _lint_visible(task_dir: Path, rel: str) -> list[str]:
    """Everything under environment/setup/payload/ is handed to the agent. Nothing there may
    reach the grader. (`files/` was the old engine's name for this channel; the payload
    convention keeps the same guarantee in the Harbor layout, where
    environment/setup/setup.sh stages it into the agent home.)"""
    problems = []
    files_dir = task_dir / PAYLOAD
    if not files_dir.is_dir():
        return problems
    for path in sorted(files_dir.rglob("*")):
        if not path.is_file() or path.suffix not in (".py", ".sh", ".json", ".md", ".yaml"):
            continue
        text = _strip_comments(path.read_text(errors="replace"))
        where = path.relative_to(task_dir)
        for pattern, what in _VISIBLE_FORBIDDEN:
            if pattern.search(text):
                problems.append(f"{rel}: agent-visible {where} references {what}")
        if "practice_grader" in str(where):
            for pattern, what in _VISIBLE_LEAKY_OUTPUT:
                if pattern.search(text):
                    problems.append(
                        f"{rel}: practice grader {where} reports {what} — raw metric only: "
                        f"nothing relative to the reference solution (one division would "
                        f"give its value away), and nothing labelled as the graded result")
    problems += lint_setup_payload_mirror(task_dir)
    return problems


def lint_setup_payload_mirror(task_dir: Path) -> list[str]:
    """A separate verifier never runs environment/setup/setup.sh, so a grader that needs the
    agent's givens keeps its own copy in tests/setup_payload/ and stages it itself. That copy
    must stay byte-identical to environment/setup/payload/, or the agent and the grader see
    different givens. Checked only when tests/setup_payload/ exists."""
    rel = task_dir.name
    mirror = task_dir / "tests" / "setup_payload"
    source = task_dir / "environment" / "setup" / "payload"
    if not mirror.is_dir():
        return []
    if not source.is_dir():
        return [f"{rel}: tests/setup_payload/ exists but environment/setup/payload/ does not"]

    def files(root: Path) -> dict[str, Path]:
        return {p.relative_to(root).as_posix(): p for p in root.rglob("*")
                if p.is_file() and "__pycache__" not in p.parts}

    a, b = files(source), files(mirror)
    problems = []
    for name in sorted(set(a) | set(b)):
        if name not in b:
            problems.append(f"{rel}: tests/setup_payload/ lacks {name} (in environment/setup/payload/)")
        elif name not in a:
            problems.append(f"{rel}: tests/setup_payload/{name} is not in environment/setup/payload/")
        elif a[name].read_bytes() != b[name].read_bytes():
            problems.append(f"{rel}: tests/setup_payload/{name} differs from environment/setup/payload/{name}"
                            " — the grader's copy of the givens must stay byte-identical")
    return problems


# --------------------------------------------------------------------------- #
# placement battery
# --------------------------------------------------------------------------- #
def tasks_root_of(task_dir: Path) -> Path | None:
    """The nearest ancestor named ``tasks``, or None when the folder is not under one (a
    template, a scratch copy). Placement is checked only for folders that live under a
    ``tasks/`` collection, because only those are landed tasks."""
    for parent in task_dir.resolve().parents:
        if parent.name == "tasks":
            return parent
    return None


def lint_placement(task_dir: Path, tasks_root: Path) -> list[str]:
    """Battery 7: ``tasks/<platform>/<slug>/`` with slug == the part of ``[task].name`` after
    ``/`` and platform == ``metadata.platform``. Returns the problems; an unreadable manifest
    or a malformed name is battery 6's."""
    task_dir = task_dir.resolve()
    rel = task_dir.relative_to(tasks_root.resolve())
    shown = f"tasks/{rel.as_posix()}/"
    problems: list[str] = []
    if len(rel.parts) != 2:
        problems.append(f"{task_dir.name}: task folder must sit exactly at "
                        f"tasks/<platform>/<slug>/ (found {shown})")
    try:
        manifest = read_manifest(task_dir)
    except (OSError, ValueError):
        return problems
    name = _table(manifest, "task").get("name")
    parts = split_name(name)
    if parts is not None and parts[1] != task_dir.name:
        problems.append(f"{task_dir.name}: folder name {task_dir.name!r} != {parts[1]!r}, the "
                        f"slug of {MANIFEST} [task].name {name!r} — the engine keys the task by "
                        f"its name, the tree by folder; rename one so they agree")
    platform = _table(manifest, "metadata").get("platform")
    if len(rel.parts) == 2 and isinstance(platform, str) and _SEGMENT.match(platform) \
            and platform != rel.parts[0]:
        problems.append(f"{task_dir.name}: folder {shown} does not match metadata.platform "
                        f"{platform!r} — move the folder to tasks/{platform}/{task_dir.name}/ "
                        f"or fix {MANIFEST}")
    return problems


# --------------------------------------------------------------------------- #
# image battery
# --------------------------------------------------------------------------- #
def lint_image(dockerfile: Path) -> list[str]:
    # The task folder the Dockerfile serves: <task>/environment/Dockerfile, or a separate
    # verifier's <task>/tests/Dockerfile.
    in_task = dockerfile.parent.name in _IMAGE_DIRS
    rel = dockerfile.parent.parent.name if in_task else dockerfile.parent.name
    shown = f"{dockerfile.parent.name}/{dockerfile.name}" if in_task else dockerfile.name
    try:
        text = dockerfile.read_text()
    except OSError as exc:
        return [f"{rel}: cannot read {shown}: {exc}"]

    problems = []
    body = _strip_comments(text)
    for pattern, what in _FORBIDDEN:
        if pattern.search(body):
            problems.append(f"{rel}: {shown} requests {what}")
    for line in _copy_targets(text):
        for pattern, what in _HIDDEN_IN_IMAGE:
            if pattern.search(line):
                problems.append(
                    f"{rel}: COPY/ADD in {shown} brings in {what}; an image layer is readable "
                    f"by anyone who can run the image: {line[:80]}")
    if re.search(r"^\s*ENTRYPOINT\b", body, re.MULTILINE):
        problems.append(f"{rel}: {shown} declares an ENTRYPOINT; the image contract forbids it "
                        f"(the framework needs to run its own commands)")
    return problems


# --------------------------------------------------------------------------- #
# unreleased battery
# --------------------------------------------------------------------------- #
#: Where a task folder can name an asset address: its asset lists (the image's, a separate
#: verifier image's, and lists under other names beside them) and the grader's configuration,
#: which pins a verifier-side archive by URL.
_ADDRESS_FILES = ("environment/*.sha256", "tests/*.sha256", "tests/grader_config.json")


def _marker_of(task_dir: Path) -> tuple[object, str | None]:
    """(marker or None, what is wrong with the marker file or None)."""
    try:
        return _unreleased.read_marker(task_dir), None
    except _unreleased.MarkerError as exc:
        return None, str(exc)


def _has_marker_file(task_dir: Path) -> bool:
    path = task_dir / _unreleased.MARKER_FILE
    return path.exists() or path.is_symlink()


def _unreleased_address_files(task_dir: Path) -> list[str]:
    """The files of a task folder, relative to it, that name an unreleased asset address."""
    found = []
    for pattern in _ADDRESS_FILES:
        for path in sorted(task_dir.glob(pattern)):
            if path.is_file() and _unreleased.has_unreleased_address(path.read_text(errors="replace")):
                found.append(path.relative_to(task_dir).as_posix())
    return found


def lint_unreleased(task_dir: Path, unreleased: bool = False) -> list[str]:
    """Battery 8 for one task folder. Default mode: the folder carries no marker file and
    names no unreleased asset address. `unreleased=True`: it carries a well-formed marker.
    A finding names the file, never the marker's id or an address's random string."""
    rel = task_dir.name
    marker_file = _unreleased.MARKER_FILE
    present = _has_marker_file(task_dir)
    marker, wrong = _marker_of(task_dir)
    if unreleased:
        if not present:
            return [(f"{rel}: no {marker_file} — an unreleased task carries its marker, one line "
                     f"'{_unreleased.MARKER_PREFIX} <number> <id>' (docs/unreleased-tasks.md)")]
        if marker is None:
            return [f"{rel}: {marker_file} is malformed: {wrong}"]
        return []
    problems = []
    if present:
        problems.append(f"{rel}: {marker_file} marks an unreleased task — it must not be in this "
                        f"repository before it is released (docs/unreleased-tasks.md)")
    for name in _unreleased_address_files(task_dir):
        problems.append(f"{rel}: {name} names an unreleased asset address — the lists of a task "
                        f"in this repository name the dataset of task-assets.toml "
                        f"(`scripts/task_assets.py release` rewrites them when a task is released)")
    return problems


def _companion_tests(root: Path) -> list[Path]:
    """The Python files directly under a root's tests/ folder."""
    return sorted(p for p in (root / "tests").glob("*.py") if p.is_file())


def lint_unreleased_outside(root: Path, unreleased: bool = False) -> list[str]:
    """Battery 8 for what lies outside the task folders of a root: the companion tests in
    tests/ and the cards (tasks/cards.toml here; card.toml in a task's workspace; cards.toml
    where several unreleased tasks are kept).

    Default mode: none of them carries a marker comment. `unreleased=True`: a marker comment
    is well formed and is the marker of a task under the root's tasks/; in a test file and
    in card.toml it is the first line. A root's card.toml must begin with one, a root's
    cards.toml with a comment that carries the marker prefix, and where every task of the
    root is unreleased, so must every tests/test_*.py (on a tree that also holds released
    tasks, a test without the comment is a released task's)."""
    problems = []

    def shown(path: Path) -> str:
        return path.relative_to(root).as_posix()

    tests = _companion_tests(root)
    composed_cards = root / "tasks" / "cards.toml"
    card, pool_cards = root / "card.toml", root / "cards.toml"
    if not unreleased:
        for path in tests + [p for p in (composed_cards, card, pool_cards) if p.is_file()]:
            if _unreleased.marker_comment_lines(path.read_text(errors="replace")):
                problems.append(f"{shown(path)}: carries the marker comment of an unreleased task — "
                                f"it must not be in this repository before the task is released")
        return problems

    tasks = [m.parent for m in sorted((root / "tasks").rglob(MANIFEST))] if (root / "tasks").is_dir() else []
    markers = {marker for marker, _ in map(_marker_of, tasks) if marker is not None}
    all_unreleased = bool(tasks) and all(_has_marker_file(task) for task in tasks)

    def comment_problem(path: Path, line: str, where: str) -> str | None:
        try:
            marker = _unreleased.parse_comment(line)
        except _unreleased.MarkerError as exc:
            return f"{shown(path)}: the marker comment {where} is malformed: {exc}"
        if marker is None:
            return (f"{shown(path)}: its first line is not the task's marker comment, "
                    f"'# {_unreleased.MARKER_PREFIX} <number> <id>'")
        if marker not in markers:
            return f"{shown(path)}: the marker comment {where} is not the marker of a task under tasks/"
        return None

    def first_line_problems(path: Path, required: bool) -> list[str]:
        text = path.read_text(errors="replace")
        found = _unreleased.marker_comment_lines(text)
        if not found and not required:
            return []
        if found and found != [1]:
            return [(f"{shown(path)}: a marker comment is the file's first line (found on line "
                     f"{', '.join(str(n) for n in found if n != 1)})")]
        problem = comment_problem(path, _unreleased.first_line(text), "on its first line")
        return [problem] if problem else []

    for path in tests:
        problems += first_line_problems(path, required=all_unreleased and path.name.startswith("test_"))
    if card.is_file():
        problems += first_line_problems(card, required=True)
    if composed_cards.is_file():
        lines = composed_cards.read_text(errors="replace").splitlines()
        for n in _unreleased.marker_comment_lines("\n".join(lines)):
            problem = comment_problem(composed_cards, lines[n - 1], f"on line {n}")
            problems += [problem] if problem else []
    if pool_cards.is_file() and not _unreleased.is_marker_comment(
            _unreleased.first_line(pool_cards.read_text(errors="replace"))):
        problems.append(f"cards.toml: its first line is not a comment that carries the marker "
                        f"prefix, '# {_unreleased.MARKER_PREFIX} ...'")
    return problems


# --------------------------------------------------------------------------- #
# retired form
# --------------------------------------------------------------------------- #
def _inside_a_task(folder: Path, root: Path) -> bool:
    """Whether ``folder`` or a folder above it, up to ``root``, holds a task.toml."""
    for candidate in (folder, *folder.parents):
        if (candidate / MANIFEST).is_file():
            return True
        if candidate == root:
            break
    return False


def retired_manifests(root: Path) -> list[str]:
    """Task folders below ``root`` still in the core/v1 form: a task.yaml with no task.toml
    in its folder or above it (a task.yaml inside a converted task, a vendored library's
    file, is not one). The engine finds tasks by task.toml alone and skips such a folder
    without a word."""
    root = root.resolve()
    problems = []
    for old in sorted(root.rglob(RETIRED_MANIFEST)):
        if not _inside_a_task(old.parent, root):
            problems.append(
                f"{old.parent.name}: {RETIRED_MANIFEST} without {MANIFEST} is the retired "
                f"core/v1 form; the engine finds tasks by {MANIFEST} only, so neither "
                f"`ale lint` nor a run sees this folder. Convert it to the Harbor layout "
                f"({MANIFEST}, environment/, tests/, solution/)")
    return problems


# --------------------------------------------------------------------------- #
def _lint_task_folder(task_dir: Path, unreleased: bool = False) -> list[str]:
    """Every task battery, the image battery for the folder's Dockerfiles, placement when
    the folder lives under a ``tasks/`` root, and the unreleased battery in the caller's
    mode: the same checks the repository walk runs, so a maintainer's one-folder lint is the
    pull request's."""
    problems = lint_task(task_dir)
    for dockerfile in DOCKERFILES:
        path = task_dir / dockerfile
        if path.is_file():
            problems += lint_image(path)
    root = tasks_root_of(task_dir)
    if root is not None:
        problems += lint_placement(task_dir, root)
    problems += lint_unreleased(task_dir, unreleased)
    return problems


def unseen_task_folders(tasks_dir: Path) -> list[str]:
    """``tasks/<platform>/<slug>/`` folders with no task.toml: the engine discovers tasks by
    that file alone, so a misnamed or missing manifest leaves the folder unseen by `ale lint`,
    by a run and by the registry export, without a word."""
    problems = []
    for platform in sorted(p for p in tasks_dir.iterdir() if p.is_dir()):
        for folder in sorted(p for p in platform.iterdir() if p.is_dir()):
            if not (folder / MANIFEST).is_file() and not (folder / RETIRED_MANIFEST).is_file():
                problems.append(
                    f"{platform.name}/{folder.name}: no {MANIFEST}; the engine does not see "
                    f"this folder (a task at tasks/<platform>/<slug>/ needs task.toml)")
    return problems


def lint_domain(domain: Path, unreleased: bool = False) -> list[str]:
    """Policy-lint the repository: every task under tasks/ (task batteries + placement),
    plus every per-task image Dockerfile (environment/Dockerfile, a separate verifier's
    tests/Dockerfile) under tasks/ and templates/ (a template image that bakes in the hidden
    surface would replicate the leak into every instantiated task), plus any folder of
    either collection still in the retired core/v1 form, plus the unreleased battery over
    the task folders, the companion tests and the cards. Only the collections are walked,
    never the repository root.

    `unreleased=True` is the mode for a root that holds unreleased tasks: a task's
    workspace, or a checkout of an overlay on this repository. A task that carries a marker
    file is linted as an unreleased one (the marker well formed, unreleased asset lists
    accepted), a task without one as a released one, and a root without any marked task is a
    finding."""
    problems = []
    tasks_dir = domain / "tasks"
    marked = 0
    if tasks_dir.is_dir():
        for manifest in sorted(tasks_dir.rglob(MANIFEST)):
            as_unreleased = unreleased and _has_marker_file(manifest.parent)
            marked += as_unreleased
            # task batteries, images, placement, the marker
            problems += _lint_task_folder(manifest.parent, as_unreleased)
        problems += unseen_task_folders(tasks_dir)
    if unreleased and not marked:
        problems.append(f"{domain.name}: no task under tasks/ carries {_unreleased.MARKER_FILE} — "
                        f"`--unreleased` is for a tree that holds an unreleased task "
                        f"(docs/unreleased-tasks.md)")
    problems += lint_unreleased_outside(domain, unreleased)
    for collection in COLLECTION_DIRS:
        root = domain / collection
        if not root.is_dir():
            continue
        if collection != "tasks":
            for manifest in sorted(root.rglob(MANIFEST)):
                for dockerfile in DOCKERFILES:
                    path = manifest.parent / dockerfile
                    if path.is_file():
                        problems += lint_image(path)
        problems += retired_manifests(root)
    return problems


def lint_paths(paths: list[Path], unreleased: bool = False) -> list[str]:
    """Lint whatever the caller points at: the repository (or any root holding a
    `tasks/` or `templates/` collection), a single task folder, or a tree holding several
    task folders.

    The single-task form is what a maintainer runs on one contribution
    (`tasks/<platform>/<slug>/`) before merging; placement is checked whenever the folder
    lives under a `tasks/` root.

    `unreleased` is the mode of battery 8: False for this repository (no marker, no
    unreleased asset address), True for unreleased tasks. In that mode a task folder, and
    every task of a folder of task folders, must carry a well-formed marker; a root that
    holds a `tasks/` collection is linted as `lint_domain` describes (at least one marked
    task; the others as released ones).
    """
    problems: list[str] = []
    for path in paths:
        path = path.resolve()
        if (path / MANIFEST).is_file():
            problems += _lint_task_folder(path, unreleased)      # a single task folder
            continue
        if any((path / name).is_dir() for name in COLLECTION_DIRS):
            problems += lint_domain(path, unreleased)            # the repository (or a like root)
            continue
        # A container of task folders (e.g. the tasks/ collection itself, or one platform
        # folder), or one folder still in the retired form.
        found = sorted(path.rglob(MANIFEST))
        retired = retired_manifests(path)
        if not found and not retired:
            problems.append(f"{path}: no {MANIFEST} and no tasks/ or templates/ — "
                            f"nothing to lint")
            continue
        for manifest in found:
            problems += _lint_task_folder(manifest.parent, unreleased)
        problems += retired
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", type=Path, nargs="*",
                        help="task folders, repository roots, or a tree of either "
                             "(default: this repository)")
    parser.add_argument("--repo", type=Path, default=None,
                        help="deprecated alias for a positional repository root")
    parser.add_argument("--unreleased", action="store_true",
                        help="the paths hold unreleased tasks: a task folder must carry a "
                             "well-formed marker; a root (a task's workspace, a checkout of an "
                             "overlay) must hold at least one task that does, and its other "
                             "tasks are linted as released ones; unreleased asset lists are "
                             "accepted. Without it, a marker or an unreleased asset address is "
                             "a finding")
    args = parser.parse_args(argv)

    targets = list(args.paths)
    if args.repo is not None:
        targets.append(args.repo)
    if not targets:
        targets = [DEFAULT_DOMAIN]

    problems = lint_paths(targets, unreleased=args.unreleased)
    for problem in problems:
        print(problem, file=sys.stderr)
    if problems:
        print(f"{len(problems)} problem(s)", file=sys.stderr)
        return 1
    print("ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
