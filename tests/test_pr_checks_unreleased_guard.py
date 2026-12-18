"""The first step of .github/workflows/pr-checks.yml: no material of an unreleased task in tasks/ or tests/.

The step is a plain search for two fixed strings (the marker prefix; an unreleased asset address). Its script is read
from the workflow file and run here as CI runs it, in throwaway git repositories and once in this checkout. The marker
text and the address are built from scripts/unreleased.py at run time: the step searches tests/ too, so no test of
this repository may spell them out, and the last test holds every test file to that.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import unreleased as UN  # noqa: E402

WORKFLOW = ROOT / ".github" / "workflows" / "pr-checks.yml"
STEP = "No unreleased task material in tasks/ or tests/"
#: A checkout of an overlay holds an unreleased task by design and says so through the environment
#: (scripts/unreleased.py, OVERLAY_TEST_ENV): the two tests that hold this checkout to the step do not apply there.
on_this_repository = pytest.mark.skipif(UN.overlay_test_config() is not None,
                                        reason=f"{UN.OVERLAY_TEST_ENV} is set: a checkout of an overlay")
MARKER = UN.Marker("T0042", "0123456789abcdef" * 2)
RANDOM = "ab" * 20


def steps() -> list[dict]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["static-checks"]["steps"]


def script() -> str:
    return next(step["run"] for step in steps() if step.get("name") == STEP)


def run_step(repo: Path) -> subprocess.CompletedProcess:
    """The step's script as the runner starts it (`bash -e`), with git's search threads held to four."""
    env = {**os.environ, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "grep.threads", "GIT_CONFIG_VALUE_0": "4"}
    return subprocess.run(["bash", "-e", "-c", script()], cwd=repo, capture_output=True, text=True, env=env,
                          check=False)


def repository(tmp: Path, files: dict[str, str]) -> Path:
    """A git repository whose index holds `files` (the step searches tracked files)."""
    tmp.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", str(tmp)], check=True, capture_output=True)
    for name, text in {"tasks/arm/released/task.toml": "[metadata]\n", "tests/test_released.py": "X = 1\n",
                       **files}.items():
        (tmp / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp / name).write_text(text)
    subprocess.run(["git", "-C", str(tmp), "add", "-A"], check=True, capture_output=True)
    return tmp


def test_the_step_is_the_first_thing_static_checks_runs():
    names = [step.get("name") or step.get("uses") for step in steps()]
    assert names.index(STEP) == 1 and names[0].startswith("actions/checkout")      # before anything is installed
    assert "uv" not in script() and "python" not in script()                       # a plain search, no tooling


def test_the_workflow_file_does_not_hold_what_it_searches_for():
    text = WORKFLOW.read_text(encoding="utf-8")
    assert UN.MARKER_PREFIX not in text and not UN.has_unreleased_address(text)
    # and the two parts of each string do give the string the tools write
    assert f'marker="{UN.MARKER_PREFIX[:18]}""{UN.MARKER_PREFIX[18:]}"' in script()
    head = UN.UNRELEASED_REPO_HEAD
    assert f'address="{head[:5]}""{head[5:]}[0-9a-f]{{40}}"' in script()


def test_a_tree_without_unreleased_material_passes(tmp_path):
    done = run_step(repository(tmp_path, {}))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "no marker and no asset address" in done.stdout


@pytest.mark.parametrize("name, text", [
    ("tasks/arm/new_task/" + UN.MARKER_FILE, lambda: UN.format_marker(*MARKER) + "\n"),
    ("tests/test_new_task.py", lambda: UN.format_comment(MARKER) + "\nX = 1\n"),
    ("tasks/cards.toml", lambda: UN.format_comment(MARKER) + '\n[new_task]\ntitle = "New"\n'),
    ("tasks/arm/new_task/notes.md", lambda: "copied from a place that says " + UN.MARKER_PREFIX + "\n"),
    ("tasks/arm/new_task/environment/assets.sha256",
     lambda: f"# endpoint: https://assets.example.org\n# repo: {UN.unreleased_repo(RANDOM)}\n"),
    ("tasks/arm/new_task/tests/grader_config.json",
     lambda: '{"url": "https://assets.example.org/datasets/%s/resolve/x/tasks/arm/new_task/verifier/gt.tar"}\n'
             % UN.unreleased_repo(RANDOM)),
    ("tests/data/blob.bin", lambda: "\x00\x01" + UN.unreleased_repo(RANDOM) + "\x00"),
])
def test_a_marker_or_an_asset_address_fails_the_step_and_names_the_file(tmp_path, name, text):
    done = run_step(repository(tmp_path, {name: text()}))
    assert done.returncode == 1, done.stdout + done.stderr
    assert name in done.stdout.splitlines() and "::error::" in done.stdout
    assert "tasks/arm/released/task.toml" not in done.stdout
    assert MARKER.ident not in done.stdout and RANDOM not in done.stdout          # names only, never the line


def test_the_step_searches_tasks_and_tests_only(tmp_path):
    """The tools and their documentation spell the marker prefix out; they are not tasks."""
    done = run_step(repository(tmp_path, {
        "scripts/unreleased.py": f'MARKER_PREFIX = "{UN.MARKER_PREFIX}"\n',
        "docs/unreleased-tasks.md": f"The marker line is `{UN.format_marker(*MARKER)}`.\n",
        "tasks/arm/released/notes.md": "an unreleased task; a repo named unreleased/user; forty hex: " + RANDOM + "\n",
    }))
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_step_fails_when_the_search_cannot_run(tmp_path):
    """A search that errors must not read as "nothing found"."""
    (tmp_path / "tasks").mkdir()
    env_without_git_repo = run_step(tmp_path)                                      # not a git repository
    assert env_without_git_repo.returncode == 1
    assert "did not run" in env_without_git_repo.stdout


@on_this_repository
@pytest.mark.skipif(not (ROOT / ".git").exists(), reason="not a git checkout")
def test_this_checkout_passes_the_step():
    done = run_step(ROOT)
    assert done.returncode == 0, done.stdout + done.stderr


@on_this_repository
def test_no_test_file_spells_out_what_the_step_searches_for():
    """Tracked or not yet: a test that wrote the marker prefix or an address in its source would fail the step for
    every pull request once it is committed."""
    offenders = [path.relative_to(ROOT).as_posix() for path in sorted((ROOT / "tests").rglob("*"))
                 if path.is_file() and "__pycache__" not in path.parts
                 and (UN.MARKER_PREFIX in (text := path.read_text(encoding="utf-8", errors="replace"))
                      or UN.has_unreleased_address(text))]
    assert offenders == []
