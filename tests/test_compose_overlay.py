"""scripts/compose_overlay.py: an unreleased task laid over a commit of this repository, as one commit.

Everything here runs in throwaway git repositories under tmp_path: a small stand-in for this repository (the base),
a task's workspace and a pool that holds two tasks. No marker text is written in this file: it is built from
scripts/unreleased.py at run time, so this repository's own guard never matches its tests.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import compose_overlay as CO  # noqa: E402
import task_cards as tc  # noqa: E402
import unreleased as UN  # noqa: E402

MARKER = UN.Marker("T0042", "0123456789abcdef" * 2)
OTHER = UN.Marker("T0043", "fedcba9876543210" * 2)
CARD = {"title": "Open a demo box with a Panda", "summary": "A Panda opens a box it has never seen.",
        "platforms": ["arm"], "stages": ["behavior"]}
BASE_CARDS = '''# The task cards.

[alpha_box]
title = "Open an alpha box"
platforms = ["arm"]
stages = ["behavior"]

[zeta_box]
title = "Open a zeta box"
platforms = ["arm"]
stages = ["behavior"]

[glider]
title = "Fly a glider"
platforms = ["uav"]
stages = ["control"]
'''
SOURCE_DATE = "2026-12-01T10:00:00+08:00"


# --------------------------------------------------------------------------- throwaway repositories
def git(repo: Path, *args: str, date: str | None = None) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    if date:
        env.update(GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    done = subprocess.run(["git", "-C", str(repo), "-c", "user.name=Someone", "-c", "user.email=someone@example.invalid",
                           "-c", "commit.gpgsign=false", *args], capture_output=True, text=True, env=env, check=False)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def new_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    return path


def commit_all(repo: Path, date: str = SOURCE_DATE) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "a commit", date=date)
    return git(repo, "rev-parse", "HEAD")


def public_repo(tmp: Path, cards: str = BASE_CARDS, name: str = "public") -> tuple[Path, str]:
    """A stand-in for this repository: the platform vocabulary, three tasks with cards, one test."""
    repo = new_repo(tmp / name)
    (repo / "tasks").mkdir()
    shutil.copy(ROOT / "tasks" / "platforms.json", repo / "tasks" / "platforms.json")
    for slug, platform in (("alpha_box", "arm"), ("zeta_box", "arm"), ("glider", "uav")):
        folder = repo / "tasks" / platform / slug
        folder.mkdir(parents=True)
        (folder / "task.toml").write_text(f'[metadata]\nplatform = "{platform}"\n')
    (repo / "tasks" / "cards.toml").write_text(cards)
    (repo / "tests").mkdir()
    (repo / "tests" / "test_alpha_box.py").write_text("def test_alpha():\n    assert True\n")
    return repo, commit_all(repo, "2026-11-30T00:00:00+00:00")


def write_task(root: Path, name: str = "demo_task", platform: str = "arm", marker: UN.Marker | None = MARKER) -> Path:
    """A task folder (the bytes are the same wherever it is written) and its companion test."""
    task = root / "tasks" / platform / name
    for folder in ("environment/setup", "tests", "solution"):
        (task / folder).mkdir(parents=True)
    (task / "task.toml").write_text(f'[task]\nname = "grounded-intelligence-initiative/{name}"\n\n'
                                    f'[metadata]\nplatform = "{platform}"\n')
    (task / "instruction.md").write_text(f"# {name}\n\nLeave your work in /home/user/submission.\n")
    (task / "environment" / "Dockerfile").write_text("FROM ghcr.io/agentslastexam/container-ubuntu22-base:0.1.1\n")
    script = task / "environment" / "setup" / "setup.sh"
    script.write_text("#!/usr/bin/env bash\n")
    script.chmod(0o755)                                  # an executable file inside the task folder is fine
    (task / "tests" / "test.sh").write_text("#!/usr/bin/env bash\n")
    (task / "tests" / "verify.py").write_text("print('graded')\n")
    (task / "solution" / "solve.sh").write_text("#!/usr/bin/env bash\n")
    if marker is not None:
        (task / UN.MARKER_FILE).write_text(UN.format_marker(*marker) + "\n")
        (root / "tests").mkdir(exist_ok=True)
        (root / "tests" / f"test_{name}.py").write_text(
            UN.format_comment(marker) + f"\ndef test_{name}():\n    assert True\n")
    return task


def card_text(name: str = "demo_task", card: dict = CARD, marker: UN.Marker | None = MARKER) -> str:
    return CO.render_card(name, card, marker)


def workspace(tmp: Path, folder: str = "ws-T0042", **task) -> Path:
    """A task's workspace, not committed yet."""
    repo = new_repo(tmp / folder)
    write_task(repo, **task)
    (repo / "card.toml").write_text(card_text(task.get("name", "demo_task")))
    (repo / ".gitignore").write_text("runs/\n")
    (repo / "README.md").write_text("A workspace.\n")
    return repo


def pool(tmp: Path) -> Path:
    """A repository that holds two unreleased tasks, not committed yet."""
    repo = new_repo(tmp / "pool")
    write_task(repo)
    write_task(repo, name="other_task", platform="uav", marker=OTHER)
    other_card = {"title": "Fly another glider", "platforms": ["uav"], "stages": ["control"]}
    (repo / "cards.toml").write_text("# " + UN.MARKER_PREFIX + " cards\n\n" + CO.render_card("other_task", other_card)
                                     + "\n" + CO.render_card("demo_task", CARD))
    (repo / "manifest").mkdir()
    (repo / "manifest" / "T0042.toml").write_text('number = "T0042"\nname = "demo_task"\n')
    (repo / "manifest" / "T0043.toml").write_text('number = "T0043"\nname = "other_task"\n')
    (repo / "identity-history.json").write_text("[]\n")
    return repo


def from_workspace(public: Path, base: str, ws: Path, sha: str, **kwargs) -> dict:
    return CO.compose(public, base, CO.read_workspace(ws, sha, kwargs.pop("number", None)), **kwargs)


def tree_of(repo: Path, commit: str) -> dict[str, str]:
    """{path: mode} of every file of a commit."""
    return {line.split("\t")[1]: line.split()[0] for line in git(repo, "ls-tree", "-r", commit).splitlines()}


def show(repo: Path, commit: str, path: str) -> str:
    return git(repo, "show", f"{commit}:{path}")


def refused(tmp: Path, ws: Path, needle: str, **kwargs) -> str:
    """Commit the workspace and compose it onto a new base: it is refused with `needle` in the message."""
    public, base = public_repo(tmp)
    with pytest.raises(CO.OverlayError) as error:
        from_workspace(public, base, ws, commit_all(ws), **kwargs)
    assert needle in str(error.value), str(error.value)
    assert git(public, "for-each-ref", CO.REF_PREFIX) == ""      # nothing was stored
    return str(error.value)


# --------------------------------------------------------------------------- the overlay
def test_a_workspace_overlay_is_the_base_plus_the_folder_the_tests_and_the_card(tmp_path):
    public, base = public_repo(tmp_path)
    ws = workspace(tmp_path)
    sha = commit_all(ws)
    result = from_workspace(public, base, ws, sha)
    assert sorted(result) == ["base", "card", "commit", "number", "source", "source_commit", "task", "tests", "tree"]
    assert (result["base"], result["source"], result["source_commit"]) == (base, "workspace", sha)
    assert (result["number"], result["task"]) == ("T0042", "tasks/arm/demo_task")
    assert result["tests"] == ["tests/test_demo_task.py"] and result["card"] == {"demo_task": CARD}

    before, after = tree_of(public, base), tree_of(public, result["commit"])
    added = {path: mode for path, mode in after.items() if path not in before}
    assert set(before) <= set(after)                              # nothing of the base is gone
    assert added.pop("tests/test_demo_task.py") == "100644"
    assert all(path.startswith("tasks/arm/demo_task/") for path in added)
    assert added["tasks/arm/demo_task/environment/setup/setup.sh"] == "100755"       # modes are kept
    assert "tasks/arm/demo_task/" + UN.MARKER_FILE in added
    assert not any(path in after for path in ("card.toml", "README.md", ".gitignore"))
    changed = [path for path in before if show(public, base, path) != show(public, result["commit"], path)]
    assert changed == ["tasks/cards.toml"]
    for path in added:                                            # the files are the workspace's, byte for byte
        assert show(public, result["commit"], path) == show(ws, sha, path)

    # one commit on the base, stored under refs/overlays/, with nothing checked out or staged
    assert git(public, "rev-parse", result["commit"] + "^") == base
    assert git(public, "rev-parse", result["commit"] + "^{tree}") == result["tree"]
    assert git(public, "rev-parse", f"{CO.REF_PREFIX}/T0042/{sha[:12]}") == result["commit"]
    assert git(public, "rev-parse", "HEAD") == base and git(public, "status", "--porcelain") == ""
    assert not (public / "tasks" / "arm" / "demo_task").exists()
    assert git(ws, "for-each-ref") == git(ws, "for-each-ref", "refs/heads")          # the source got no new ref


def test_the_same_task_from_a_workspace_and_from_a_pool_gives_the_same_tree(tmp_path):
    public, base = public_repo(tmp_path)
    ws, pl = workspace(tmp_path), pool(tmp_path)
    ws_sha, pool_sha = commit_all(ws), commit_all(pl, "2026-12-03T09:00:00+00:00")
    one = from_workspace(public, base, ws, ws_sha)
    two = CO.compose(public, base, CO.read_pool(pl, pool_sha, "demo_task"))
    assert one["tree"] == two["tree"]
    assert one["commit"] != two["commit"] and two["source"] == "pool"       # another source commit, another message
    assert (one["tests"], one["card"], one["number"]) == (two["tests"], two["card"], two["number"])
    after = tree_of(public, two["commit"])
    assert not any("other_task" in path for path in after)                   # the pool's other task stays out
    assert not any(path.startswith(("manifest/", "cards.toml", "identity-history.json")) for path in after)
    assert git(public, "rev-parse", f"{CO.REF_PREFIX}/T0042/{pool_sha[:12]}") == two["commit"]
    # the other task of the same pool composes as well, onto the same base
    three = CO.compose(public, base, CO.read_pool(pl, pool_sha, "other_task"))
    assert three["task"] == "tasks/uav/other_task" and three["number"] == "T0043"
    assert three["tests"] == ["tests/test_other_task.py"]


def test_the_same_input_gives_the_same_commit(tmp_path):
    public, base = public_repo(tmp_path)
    ws = workspace(tmp_path)
    sha = commit_all(ws)
    first = from_workspace(public, base, ws, sha)
    assert from_workspace(public, base, ws, sha) == first
    clone = tmp_path / "second-clone"
    git(tmp_path, "clone", "-q", str(public), str(clone))
    git(clone, "remote", "set-url", "--push", "origin", "DISABLED")
    assert from_workspace(clone, base, ws, sha)["commit"] == first["commit"]

    fields = git(public, "show", "-s", "--format=%an|%ae|%cn|%ce|%ad|%cd|%s|%b", "--date=iso-strict", first["commit"])
    who = f"{CO.AUTHOR_NAME}|{CO.AUTHOR_EMAIL}"
    assert who == "ALE Robotics overlay|overlay@ale-robotics.invalid"
    assert fields == f"{who}|{who}|{SOURCE_DATE}|{SOURCE_DATE}|overlay: T0042 {sha} on {base}|"
    # a later commit of the workspace with the same files: the same tree, another commit
    (ws / "README.md").write_text("A workspace, edited.\n")
    later = from_workspace(public, base, ws, commit_all(ws, "2026-12-02T10:00:00+08:00"))
    assert later["tree"] == first["tree"] and later["commit"] != first["commit"]


def test_the_composed_tree_passes_the_card_check(tmp_path):
    public, base = public_repo(tmp_path)
    ws = workspace(tmp_path)
    result = from_workspace(public, base, ws, commit_all(ws))
    out = tmp_path / "checkout"
    out.mkdir()
    archive = subprocess.run(["git", "-C", str(public), "archive", result["commit"]], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(out)], input=archive.stdout, check=True)
    assert tc.check(out, strict=True) == ([], [])
    text = (out / "tasks" / "cards.toml").read_text()
    with open(out / "tasks" / "cards.toml", "rb") as fh:
        assert tomllib.load(fh)["demo_task"] == CARD
    # the card sits under its marker comment, among the arm cards in slug order
    lines = text.splitlines()
    at = lines.index("[demo_task]")
    assert lines[at - 1] == UN.format_comment(MARKER)
    assert [line for line in lines if line.startswith("[")] == ["[alpha_box]", "[demo_task]", "[zeta_box]", "[glider]"]
    assert text.replace(card_text() + "\n", "") == BASE_CARDS                # every other line is the base's


# --------------------------------------------------------------------------- the card in tasks/cards.toml
def test_a_card_goes_among_its_platforms_cards_in_slug_order():
    def order(slug: str, platform: str) -> list[str]:
        card = dict(CARD, platforms=[platform])
        return list(tomllib.loads(CO.insert_card(BASE_CARDS, slug, card)))

    assert order("aaa", "arm") == ["aaa", "alpha_box", "zeta_box", "glider"]
    assert order("mid", "arm") == ["alpha_box", "mid", "zeta_box", "glider"]
    assert order("zzz", "arm") == ["alpha_box", "zeta_box", "zzz", "glider"]        # after the last arm card
    assert order("aaa", "uav") == ["alpha_box", "zeta_box", "aaa", "glider"]
    assert order("zzz", "uav") == ["alpha_box", "zeta_box", "glider", "zzz"]
    assert order("mid", "space") == ["alpha_box", "mid", "zeta_box", "glider"]      # no card of its platform yet
    assert order("zzz", "space") == ["alpha_box", "zeta_box", "glider", "zzz"]
    assert list(tomllib.loads(CO.insert_card("", "only", CARD))) == ["only"]


def test_a_card_of_the_same_name_is_replaced_where_it_stands():
    once = CO.insert_card(BASE_CARDS, "zeta_box", CARD, MARKER)
    assert list(tomllib.loads(once)) == ["alpha_box", "zeta_box", "glider"]
    assert tomllib.loads(once)["zeta_box"] == CARD and UN.format_comment(MARKER) in once
    assert CO.insert_card(once, "zeta_box", CARD, MARKER) == once                    # composing again changes nothing
    released = CO.insert_card(once, "zeta_box", CARD)                                # without a marker: no comment
    assert UN.MARKER_PREFIX not in released and tomllib.loads(released) == tomllib.loads(once)
    assert released.count("\n\n") == BASE_CARDS.count("\n\n")                        # the blank lines between cards stay


def test_a_card_is_inserted_into_this_repositorys_cards_without_touching_another_line():
    text = (ROOT / "tasks" / "cards.toml").read_text(encoding="utf-8")
    card = dict(CARD, title='Say "hello" to a rover \\ twice', platforms=["ground"])
    new = CO.insert_card(text, "ground_demo_task", card, MARKER)
    cards = tomllib.loads(new)
    assert cards["ground_demo_task"] == card and len(cards) == len(tomllib.loads(text)) + 1
    assert new.replace(CO.render_card("ground_demo_task", card, MARKER) + "\n", "") == text
    slugs = list(cards)
    neighbours = slugs[slugs.index("ground_demo_task") - 1], slugs[slugs.index("ground_demo_task") + 1]
    assert all(cards[slug]["platforms"] == ["ground"] for slug in neighbours)
    assert neighbours[0] < "ground_demo_task" < neighbours[1]


def test_cards_this_tool_cannot_edit_are_refused():
    with pytest.raises(CO.OverlayError, match="does not parse"):
        CO.insert_card("[broken\n", "demo_task", CARD)
    with pytest.raises(CO.OverlayError, match="one plain"):
        CO.insert_card('a = {title = "A"}\n', "demo_task", CARD)


# --------------------------------------------------------------------------- a task the base already has
def test_a_folder_of_the_same_name_in_the_base_is_replaced_whole(tmp_path):
    public, _ = public_repo(tmp_path)
    old = write_task(public, marker=None)
    (old / "tests" / "stale.py").write_text("stale\n")
    (public / "tests" / "test_demo_task.py").write_text("def test_old():\n    assert True\n")
    (public / "tasks" / "cards.toml").write_text(BASE_CARDS + "\n" + CO.render_card("demo_task", dict(CARD, title="Old")))
    base = commit_all(public)
    ws = workspace(tmp_path)
    sha = commit_all(ws)
    result = from_workspace(public, base, ws, sha)
    after = tree_of(public, result["commit"])
    assert "tasks/arm/demo_task/tests/stale.py" not in after
    assert {p for p in after if p.startswith("tasks/arm/demo_task/")} == {
        "tasks/arm/demo_task/" + p for p in tree_of(ws, sha + ":tasks/arm/demo_task")}
    assert show(public, result["commit"], "tests/test_demo_task.py").startswith(UN.format_comment(MARKER))
    cards = tomllib.loads(show(public, result["commit"], "tasks/cards.toml"))
    assert cards["demo_task"] == CARD and list(cards) == ["alpha_box", "zeta_box", "glider", "demo_task"]


def test_a_new_task_does_not_replace_a_test_of_the_base(tmp_path):
    ws = workspace(tmp_path)
    shutil.copy(ws / "tests" / "test_demo_task.py", ws / "tests" / "test_alpha_box.py")
    refused(tmp_path, ws, "tests/test_alpha_box.py exists in the base")


def test_the_same_name_under_another_platform_of_the_base_is_refused(tmp_path):
    ws = workspace(tmp_path, name="glider")
    refused(tmp_path, ws, "the same name under another platform")


# --------------------------------------------------------------------------- sources that are refused
def test_a_second_task_folder_is_refused(tmp_path):
    ws = workspace(tmp_path)
    write_task(ws, name="second_task", marker=None)
    refused(tmp_path, ws, "a second task folder")


def test_a_file_under_tasks_outside_the_task_folder_is_refused(tmp_path):
    ws = workspace(tmp_path)
    (ws / "tasks" / "cards.toml").write_text(card_text())
    refused(tmp_path, ws, "lies under tasks/ and in no task folder")


@pytest.mark.parametrize("path", ["tests/test_demo_task.py", "run.sh", "tools/helper.py"])
def test_an_executable_file_outside_the_task_folder_is_refused(tmp_path, path):
    ws = workspace(tmp_path)
    (ws / path).parent.mkdir(exist_ok=True)
    if not (ws / path).exists():
        (ws / path).write_text("#!/bin/sh\n")
    (ws / path).chmod(0o755)
    refused(tmp_path, ws, f"{path} is an executable file outside the task folder")


def test_a_symbolic_link_outside_the_task_folder_is_refused(tmp_path):
    ws = workspace(tmp_path)
    (ws / "tests" / "test_link.py").symlink_to("../tasks/arm/demo_task/tests/verify.py")
    refused(tmp_path, ws, "tests/test_link.py is a symbolic link outside the task folder")


def test_a_missing_marker_is_refused(tmp_path):
    ws = workspace(tmp_path)
    (ws / "tasks" / "arm" / "demo_task" / UN.MARKER_FILE).unlink()
    refused(tmp_path, ws, "has no " + UN.MARKER_FILE)


@pytest.mark.parametrize("text", [
    lambda: UN.format_marker(*MARKER).upper() + "\n",                    # the id in capitals, the prefix too
    lambda: UN.format_marker(*MARKER) + "\nmore\n",                      # a second line
    lambda: UN.format_marker(*MARKER).replace("T0042", "T42") + "\n",    # not four digits
    lambda: UN.format_marker(*MARKER)[:-1] + "\n",                       # 31 hex digits
    lambda: "\n",
])
def test_a_malformed_marker_is_refused(tmp_path, text):
    ws = workspace(tmp_path)
    (ws / "tasks" / "arm" / "demo_task" / UN.MARKER_FILE).write_text(text())
    refused(tmp_path, ws, "is malformed")


def test_a_marker_number_that_is_not_the_workspaces_is_refused(tmp_path):
    refused(tmp_path, workspace(tmp_path, "ws-T0041"), "the marker's number T0042 is not the workspace's, T0041")
    refused(tmp_path / "again", workspace(tmp_path / "again"), "is not the workspace's, T0007", number="T0007")


def test_the_workspaces_number_comes_from_its_origin_url_its_folder_or_the_caller(tmp_path):
    public, base = public_repo(tmp_path)
    ws = workspace(tmp_path, "checkout")                                 # a folder that names no workspace
    sha = commit_all(ws)
    assert CO.workspace_number(ws) is None
    with pytest.raises(CO.OverlayError, match="pass --number"):
        from_workspace(public, base, ws, sha)
    stated = from_workspace(public, base, ws, sha, number="T0042")
    git(ws, "remote", "add", "origin", "https://example.invalid/some-org/ws-T0042-m1.git")
    assert CO.workspace_number(ws) == "T0042"
    assert from_workspace(public, base, ws, sha) == stated
    git(ws, "remote", "set-url", "origin", "git@example.invalid:some-org/ws-T0041.git")
    assert CO.workspace_number(ws) == "T0041"
    assert CO.workspace_number(workspace(tmp_path / "x", "ws-T0009-r2")) == "T0009"


@pytest.mark.parametrize("first_line, needle", [
    (lambda: "import os", "its first line is not the task's marker comment"),
    (lambda: UN.format_comment(OTHER), "its marker comment is not the task's marker"),
    (lambda: UN.format_comment(MARKER) + " and more", "is malformed"),
])
def test_a_companion_test_or_a_card_without_the_tasks_marker_comment_is_refused(tmp_path, first_line, needle):
    ws = workspace(tmp_path)
    test = ws / "tests" / "test_demo_task.py"
    test.write_text(first_line() + "\n" + test.read_text().split("\n", 1)[1])
    assert refused(tmp_path, ws, needle).startswith("tests/test_demo_task.py: ")
    ws = workspace(tmp_path / "card")
    (ws / "card.toml").write_text(first_line() + "\n" + card_text(marker=None))
    assert refused(tmp_path / "card", ws, needle).startswith("card.toml: ")


def test_a_workspace_without_a_card_or_with_a_card_that_breaks_the_rules_is_refused(tmp_path):
    ws = workspace(tmp_path)
    (ws / "card.toml").unlink()
    refused(tmp_path, ws, "has no card.toml")
    ws = workspace(tmp_path / "two")
    (ws / "card.toml").write_text(card_text() + "\n" + CO.render_card("another", CARD))
    refused(tmp_path / "two", ws, "alone")
    ws = workspace(tmp_path / "name")
    (ws / "card.toml").write_text(card_text("another_name"))
    refused(tmp_path / "name", ws, "alone")
    ws = workspace(tmp_path / "rules")
    (ws / "card.toml").write_text(card_text(card=dict(CARD, platforms=["uav"], title="lower case.")))
    refused(tmp_path / "rules", ws, "breaks the card rules")


def test_a_submodule_in_the_task_folder_is_refused(tmp_path):
    ws = workspace(tmp_path)
    commit_all(ws)
    git(ws, "update-index", "--add", "--cacheinfo", f"160000,{'1' * 40},tasks/arm/demo_task/environment/vendored")
    public, base = public_repo(tmp_path)
    git(ws, "commit", "-q", "-m", "with a submodule", date=SOURCE_DATE)
    with pytest.raises(CO.OverlayError, match="is a submodule"):
        from_workspace(public, base, ws, git(ws, "rev-parse", "HEAD"))


def test_files_in_tests_that_are_no_companion_tests_stay_out_and_are_named(tmp_path):
    public, base = public_repo(tmp_path)
    ws = workspace(tmp_path)
    (ws / "tests" / "helpers.py").write_text("X = 1\n")
    source = CO.read_workspace(ws, commit_all(ws))
    assert source.notes == ["not taken: tests/helpers.py (the overlay takes tests/test_*.py only)"]
    assert "tests/helpers.py" not in tree_of(public, CO.compose(public, base, source)["commit"])


def test_a_pool_task_needs_its_manifest_and_one_folder(tmp_path):
    public, base = public_repo(tmp_path)
    pl = pool(tmp_path)
    (pl / "manifest" / "T0042.toml").write_text('number = "T0042"\nname = "other_task"\n')
    with pytest.raises(CO.OverlayError, match="is the number of 'other_task'"):
        CO.read_pool(pl, commit_all(pl), "demo_task")
    (pl / "manifest" / "T0042.toml").unlink()
    with pytest.raises(CO.OverlayError, match="has no manifest/T0042.toml"):
        CO.read_pool(pl, commit_all(pl), "demo_task")
    with pytest.raises(CO.OverlayError, match="has no task folder"):
        CO.read_pool(pl, git(pl, "rev-parse", "HEAD"), "no_such_task")
    with pytest.raises(CO.OverlayError, match="the marker's number T0043 is not T0042"):
        CO.read_pool(pl, git(pl, "rev-parse", "HEAD"), "other_task", number="T0042")
    shutil.copytree(pl / "tasks" / "uav" / "other_task", pl / "tasks" / "arm" / "other_task")
    with pytest.raises(CO.OverlayError, match="a second task folder named other_task"):
        CO.read_pool(pl, commit_all(pl), "other_task")
    assert git(public, "for-each-ref", CO.REF_PREFIX) == "" and base


def test_a_pool_companion_test_is_known_by_its_marker_comment(tmp_path):
    public, base = public_repo(tmp_path)
    pl = pool(tmp_path)
    (pl / "tests" / "test_layout_of_the_demo.py").write_text(UN.format_comment(MARKER) + "\nX = 1\n")
    (pl / "tests" / "test_demo_task_unmarked.py").write_text("X = 2\n")
    result = CO.compose(public, base, CO.read_pool(pl, commit_all(pl), "demo_task"))
    assert result["tests"] == ["tests/test_demo_task.py", "tests/test_layout_of_the_demo.py"]


# --------------------------------------------------------------------------- the clone that receives the overlay
def test_a_clone_that_can_push_is_refused(tmp_path):
    public, base = public_repo(tmp_path)
    ws = workspace(tmp_path)
    sha = commit_all(ws)
    git(public, "remote", "add", "origin", "https://user:secret@example.invalid/org/repo.git")
    with pytest.raises(CO.OverlayError) as error:
        from_workspace(public, base, ws, sha)
    assert "can push (remote origin)" in str(error.value) and "set-url --push origin DISABLED" in str(error.value)
    assert "secret" not in str(error.value)                              # a URL can hold a credential
    assert git(public, "for-each-ref", CO.REF_PREFIX) == ""
    allowed = from_workspace(public, base, ws, sha, allow_pushable=True)
    git(public, "remote", "set-url", "--push", "origin", "DISABLED")
    assert CO.pushable_remotes(public) == []
    assert from_workspace(public, base, ws, sha) == allowed
    # a second remote with a usable address, a local path included, counts as well
    git(public, "remote", "add", "backup", str(tmp_path / "ws-T0042"))
    assert CO.pushable_remotes(public) == ["backup"]


# --------------------------------------------------------------------------- the command line
def cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "scripts" / "compose_overlay.py"), *args],
                          capture_output=True, text=True, check=False)


def test_the_command_line_composes_verifies_and_refuses(tmp_path):
    public, base = public_repo(tmp_path)
    ws, pl = workspace(tmp_path), pool(tmp_path)
    ws_sha, pool_sha = commit_all(ws), commit_all(pl)
    done = cli("compose", "--base", base, "--workspace", str(ws), "--commit", ws_sha, "--into", str(public), "--json")
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert result == from_workspace(public, base, ws, ws_sha)

    same = cli("verify", "--base", base, "--pool", str(pl), "--commit", pool_sha, "--task", "demo_task",
               "--into", str(public), "--expect-tree", result["tree"], "--json")
    assert same.returncode == 0, same.stderr
    assert json.loads(same.stdout)["match"] is True and json.loads(same.stdout)["tree"] == result["tree"]
    (pl / "tasks" / "arm" / "demo_task" / "tests" / "verify.py").write_text("print('changed')\n")
    differs = cli("verify", "--base", base, "--pool", str(pl), "--commit", commit_all(pl), "--task", "demo_task",
                  "--into", str(public), "--expect-tree", result["tree"], "--json")
    assert differs.returncode == 1 and json.loads(differs.stdout)["match"] is False
    plain = cli("verify", "--base", base, "--workspace", str(ws), "--commit", ws_sha, "--into", str(public),
                "--expect-tree", result["tree"])
    assert plain.returncode == 0 and "the tree is the expected one" in plain.stdout

    short = cli("compose", "--base", base, "--workspace", str(ws), "--commit", ws_sha[:12], "--into", str(public),
                "--json")
    assert short.returncode == 2 and "full sha" in short.stderr and "full sha" in json.loads(short.stdout)["error"]
    no_task = cli("compose", "--base", base, "--pool", str(pl), "--commit", pool_sha, "--into", str(public))
    assert no_task.returncode == 2 and "--pool needs --task" in no_task.stderr
    no_base = cli("compose", "--base", "0" * 40, "--workspace", str(ws), "--commit", ws_sha, "--into", str(public))
    assert no_base.returncode == 2 and "is not a commit" in no_base.stderr


def test_this_file_writes_no_marker_text():
    """What the pull-request guard searches tasks/ and tests/ for must not be spelled out in a test."""
    text = Path(__file__).read_text(encoding="utf-8")
    assert UN.MARKER_PREFIX not in text and not UN.has_unreleased_address(text)
