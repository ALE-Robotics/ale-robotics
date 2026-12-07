#!/usr/bin/env python3
"""Compose an unreleased task onto a commit of this repository: one commit, no checkout.

A task that is not released yet lives in a repository of its own (docs/unreleased-tasks.md). To run this repository's
checks on it, its files are laid over a commit of this repository. This tool builds that tree as a commit in a clone
of this repository, with git plumbing and a temporary index; the work tree and the clone's own index are not touched.

    python3 scripts/compose_overlay.py compose --base COMMIT \\
        (--workspace PATH --commit SHA | --pool PATH --commit SHA --task NAME) [--into PATH] [--json]
    python3 scripts/compose_overlay.py verify  ...the same... --expect-tree TREE

The source is a clone of the task's workspace (`--workspace`: exactly one task folder, its companion tests, its card in
card.toml) or of a repository that holds several unreleased tasks (`--pool`, with `--task`: the task's folder, the
companion tests that carry its marker, its table in cards.toml), read at `--commit`.

The commit's parent is `--base`. Its tree is the base's tree with
  - the task's folder at tasks/<platform>/<name>/ (a folder of that name in the base is replaced whole);
  - the task's companion tests, tests/test_*.py whose first line is the task's marker comment;
  - the task's card in tasks/cards.toml, under its marker comment: among the cards of its platform in slug order,
    or in place of a card of the same name.
Author and committer are fixed, both dates are the source commit's committer date and the message is
`overlay: <number> <source commit> on <base commit>`, so the same input gives the same commit id. The commit is stored
under refs/overlays/<number>/<first 12 digits of the source commit>. The same task composed from a workspace and from
a pool gives the same tree.

It refuses (exit status 2) a source with a second task folder, a file outside the task folder that is executable, a
symbolic link or a submodule, a missing or malformed marker, a marker whose number is not the workspace's, and a
clone (`--into`) that could push: an overlay holds an unreleased task, so every push URL of the clone must be
disabled (`git remote set-url --push origin DISABLED`). `--allow-pushable` is for tests.

`verify` composes again and compares the tree with `--expect-tree` (exit status 1 when they differ).

Stdlib only (Python 3.11+: tomllib).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    sys.exit("compose_overlay.py needs Python 3.11 or newer (tomllib); run it as "
             "`uv run python scripts/compose_overlay.py`")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import task_cards  # noqa: E402  (the card rules)
import unreleased  # noqa: E402  (the marker)

AUTHOR_NAME = "ALE Robotics overlay"
AUTHOR_EMAIL = "overlay@ale-robotics.invalid"
REF_PREFIX = "refs/overlays"
CARDS = "tasks/cards.toml"
PLATFORMS = "tasks/platforms.json"
#: A path segment of a task's folder: its platform, its name.
SEGMENT = re.compile(r"[a-z0-9][a-z0-9_-]*")
SHA = re.compile(r"[0-9a-f]{40}")
#: A workspace repository's name: the task's number, and a suffix for a later workspace of the same task.
WORKSPACE_NAME = re.compile(r"ws-(T[0-9]{4})(?:-[a-z][0-9]+)?")
#: A companion test: a test file directly under tests/.
COMPANION_TEST = re.compile(r"tests/test_[^/]+\.py")
REGULAR_FILE = "100644"
SUBMODULE = "160000"
ZERO = "0" * 40
#: Variables that would point git at another repository, index or object store than the one it is run in.
_GIT_REDIRECTS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR",
                  "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX")


class OverlayError(Exception):
    """A source, a base or a clone this tool refuses."""


class Entry(NamedTuple):
    """One line of `git ls-tree -r`."""

    mode: str
    kind: str
    oid: str
    path: str


class Source(NamedTuple):
    """What an overlay takes from a workspace or a pool at one commit."""

    layout: str                 # "workspace" | "pool"
    repo: Path
    commit: str
    platform: str
    name: str
    marker: unreleased.Marker
    files: list[Entry]          # the task folder's files, paths relative to the folder
    tests: list[Entry]          # the companion tests, paths as they are in this repository
    card: dict
    notes: list[str]

    @property
    def folder(self) -> str:
        return f"tasks/{self.platform}/{self.name}"


# --------------------------------------------------------------------------- git
def _environment(env: dict[str, str] | None = None) -> dict[str, str]:
    """The caller's environment without the variables that redirect git, plus `env`."""
    full = {key: value for key, value in os.environ.items() if key not in _GIT_REDIRECTS}
    full.update(env or {})
    return full


def git(repo: Path, *args: str, stdin: bytes | None = None, env: dict[str, str] | None = None,
        check: bool = True) -> bytes:
    """Run git in `repo` and return its stdout (with `check=False`: empty when git failed)."""
    proc = subprocess.run(["git", "-C", str(repo), *args], input=stdin, capture_output=True,
                          env=_environment(env), check=False)
    if proc.returncode != 0:
        if check:
            raise OverlayError(f"git {args[0]} failed in {repo}: {proc.stderr.decode(errors='replace').strip()}")
        return b""
    return proc.stdout


def text(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").strip()


def resolve_commit(repo: Path, rev: str, what: str) -> str:
    out = git(repo, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False)
    sha = text(out)
    if not SHA.fullmatch(sha):
        raise OverlayError(f"{what} {rev!r} is not a commit of {repo}")
    return sha


def ls_tree(repo: Path, treeish: str, *paths: str) -> list[Entry]:
    """Every file below a tree (recursively; a submodule shows as a `commit` entry)."""
    out = git(repo, "ls-tree", "-r", "-z", "--full-tree", treeish, "--", *paths)
    entries = []
    for record in out.split(b"\0"):
        if not record:
            continue
        meta, _, path = record.partition(b"\t")
        mode, kind, oid = meta.decode().split(" ")
        entries.append(Entry(mode, kind, oid, os.fsdecode(path)))
    return entries


def read_blob(repo: Path, oid: str, what: str) -> str:
    data = git(repo, "cat-file", "blob", oid)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise OverlayError(f"{what} is not UTF-8 text")


def read_at(repo: Path, commit: str, path: str) -> str | None:
    """A file of a commit as text, or None when the commit has no such file."""
    proc = subprocess.run(["git", "-C", str(repo), "cat-file", "blob", f"{commit}:{path}"], capture_output=True,
                          env=_environment(), check=False)
    return proc.stdout.decode("utf-8", errors="replace") if proc.returncode == 0 else None


def copy_objects(source: Path, into: Path, oids: list[str]) -> None:
    """Copy objects from one repository's store into another's, as one pack through a pipe: nothing is fetched, and
    no ref of either repository is read or written."""
    with tempfile.TemporaryFile() as names:
        names.write(("\n".join(oids) + "\n").encode())
        names.seek(0)
        packer = subprocess.Popen(["git", "-C", str(source), "pack-objects", "--stdout", "-q"], stdin=names,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_environment())
        unpacker = subprocess.run(["git", "-C", str(into), "unpack-objects", "-q"], stdin=packer.stdout,
                                  capture_output=True, env=_environment(), check=False)
        packer.stdout.close()
        errors = packer.stderr.read().decode(errors="replace").strip()
        packer.stderr.close()
        if packer.wait() != 0:
            raise OverlayError(f"git pack-objects failed in {source}: {errors}")
        if unpacker.returncode != 0:
            raise OverlayError(f"git unpack-objects failed in {into}: "
                               f"{unpacker.stderr.decode(errors='replace').strip()}")


# --------------------------------------------------------------------------- the clone that receives the overlay
def pushable_remotes(repo: Path) -> list[str]:
    """The remotes of a clone that have a push URL git could push to. Named, never printed with their URL: a URL can
    hold a credential."""
    found = []
    top = text(git(repo, "rev-parse", "--show-toplevel", check=False)) or str(repo)
    for remote in text(git(repo, "remote")).split():
        urls = text(git(repo, "remote", "get-url", "--push", "--all", remote, check=False)).splitlines()
        # No answer from git counts as usable: the check must not pass because it could not be made.
        if not urls or any(_usable(url.strip(), Path(top)) for url in urls):
            found.append(remote)
    return found


def _usable(url: str, top: Path) -> bool:
    """Whether git could push to `url`: anything with a scheme or a host (`https://...`, `host:path`), and a local
    path that exists. A disabled push URL is a word that is none of these, like `DISABLED`."""
    if not url:
        return False
    if "://" in url or ":" in url:
        return True
    path = Path(url)
    return (path if path.is_absolute() else top / path).exists()


# --------------------------------------------------------------------------- reading the source
def _segments(platform: str, name: str) -> None:
    for what, value in (("platform", platform), ("task name", name)):
        if not SEGMENT.fullmatch(value):
            raise OverlayError(f"{what} {value!r} is not a folder name of this repository (^[a-z0-9][a-z0-9_-]*$)")


def _task_files(entries: list[Entry], folder: str) -> list[Entry]:
    """The task folder's files, paths relative to it; refuses a folder without task.toml or with a submodule."""
    inside = [Entry(e.mode, e.kind, e.oid, e.path[len(folder) + 1:]) for e in entries
              if e.path.startswith(folder + "/")]
    if not any(e.path == "task.toml" for e in inside):
        raise OverlayError(f"{folder}/ has no task.toml: not a task folder")
    for entry in inside:
        if entry.mode == SUBMODULE or entry.kind != "blob":
            raise OverlayError(f"{folder}/{entry.path} is a submodule: a task folder holds its files")
    return inside


def _marker(repo: Path, files: list[Entry], folder: str) -> unreleased.Marker:
    entry = next((e for e in files if e.path == unreleased.MARKER_FILE), None)
    if entry is None:
        raise OverlayError(f"{folder}/ has no {unreleased.MARKER_FILE}: an unreleased task carries its marker")
    if entry.mode != REGULAR_FILE:
        raise OverlayError(f"{folder}/{unreleased.MARKER_FILE} is not a plain file (mode {entry.mode})")
    try:
        return unreleased.parse_marker(read_blob(repo, entry.oid, unreleased.MARKER_FILE))
    except unreleased.MarkerError as exc:
        raise OverlayError(f"{folder}/{unreleased.MARKER_FILE} is malformed: {exc}")


def _comment_of(repo: Path, entry: Entry) -> unreleased.Marker | None:
    """The marker in the comment on a file's first line (None when the line is no marker comment)."""
    try:
        return unreleased.parse_comment(unreleased.first_line(read_blob(repo, entry.oid, entry.path)))
    except unreleased.MarkerError as exc:
        raise OverlayError(f"{entry.path}: the marker comment on its first line is malformed: {exc}")


def _cards(repo: Path, entry: Entry) -> dict:
    """A TOML file of cards, parsed."""
    try:
        return tomllib.loads(read_blob(repo, entry.oid, entry.path))
    except tomllib.TOMLDecodeError as exc:
        raise OverlayError(f"{entry.path} does not parse: {exc}")


def _one_card(cards: dict, where: str, name: str) -> dict:
    """The table `[name]` of a parsed file of cards."""
    if not isinstance(cards.get(name), dict):
        raise OverlayError(f"{where} has no card [{name}]")
    return cards[name]


def workspace_number(repo: Path) -> str | None:
    """The task number a workspace clone is named for: from its origin URL (`.../ws-T0042.git`), else from its
    folder's name; None when neither is a workspace's name."""
    origin = text(git(repo, "config", "--get", "remote.origin.url", check=False))
    names = [re.split(r"[/:]", origin.rstrip("/"))[-1]] if origin else []
    names.append(repo.resolve().name)
    for name in names:
        match = WORKSPACE_NAME.fullmatch(name.removesuffix(".git"))
        if match:
            return match.group(1)
    return None


def read_workspace(repo: Path, commit: str, number: str | None = None) -> Source:
    """A task's workspace at a commit: tasks/<platform>/<name>/ (exactly one), tests/test_*.py, card.toml."""
    entries = ls_tree(repo, commit)
    folders = sorted({tuple(e.path.split("/")[1:3]) for e in entries
                      if e.path.startswith("tasks/") and e.path.count("/") >= 3})
    stray = sorted(e.path for e in entries if e.path.startswith("tasks/") and e.path.count("/") < 3)
    if stray:
        raise OverlayError(f"{stray[0]} lies under tasks/ and in no task folder; a workspace's tasks/ holds exactly "
                           f"one task folder, tasks/<platform>/<name>/")
    if not folders:
        raise OverlayError("the workspace has no task folder tasks/<platform>/<name>/")
    if len(folders) > 1:
        raise OverlayError("the workspace holds a second task folder: "
                           + ", ".join(f"tasks/{p}/{n}/" for p, n in folders))
    platform, name = folders[0]
    _segments(platform, name)
    folder = f"tasks/{platform}/{name}"
    files = _task_files(entries, folder)
    marker = _marker(repo, files, folder)
    expected = number or workspace_number(repo)
    if expected is None:
        raise OverlayError("cannot tell the workspace's task number: neither its origin URL nor its folder is named "
                           "ws-T<4 digits>; pass --number")
    if marker.number != expected:
        raise OverlayError(f"the marker's number {marker.number} is not the workspace's, {expected}")

    outside = [e for e in entries if not e.path.startswith(folder + "/")]
    for entry in outside:
        if entry.mode != REGULAR_FILE:
            kind = {"100755": "an executable file", "120000": "a symbolic link", SUBMODULE: "a submodule"}
            raise OverlayError(f"{entry.path} is {kind.get(entry.mode, 'not a plain file')} outside the task folder; "
                               f"a workspace holds only plain files there")
    tests, notes = [], []
    for entry in outside:
        if COMPANION_TEST.fullmatch(entry.path):
            found = _comment_of(repo, entry)
            if found is None:
                raise OverlayError(f"{entry.path}: its first line is not the task's marker comment")
            if found != marker:
                raise OverlayError(f"{entry.path}: its marker comment is not the task's marker")
            tests.append(entry)
        elif entry.path.startswith("tests/"):
            notes.append(f"not taken: {entry.path} (the overlay takes tests/test_*.py only)")
    card_entry = next((e for e in outside if e.path == "card.toml"), None)
    if card_entry is None:
        raise OverlayError("the workspace has no card.toml")
    found = _comment_of(repo, card_entry)
    if found is None:
        raise OverlayError("card.toml: its first line is not the task's marker comment")
    if found != marker:
        raise OverlayError("card.toml: its marker comment is not the task's marker")
    cards = _cards(repo, card_entry)
    if set(cards) != {name}:
        raise OverlayError(f"card.toml holds the task's card, [{name}], alone; it holds "
                           + (", ".join(f"[{key}]" for key in cards) or "nothing"))
    card = _one_card(cards, "card.toml", name)
    return Source("workspace", repo, commit, platform, name, marker, files, tests, card, notes)


def read_pool(repo: Path, commit: str, name: str, number: str | None = None) -> Source:
    """One task of a repository that holds several unreleased tasks, at a commit: tasks/<platform>/<name>/, the
    tests/test_*.py that carry its marker, its table in cards.toml, and manifest/<number>.toml, which names it."""
    if not SEGMENT.fullmatch(name):
        raise OverlayError(f"task name {name!r} is not a folder name of this repository (^[a-z0-9][a-z0-9_-]*$)")
    entries = ls_tree(repo, commit)
    platforms = sorted({e.path.split("/")[1] for e in entries
                        if e.path.startswith("tasks/") and e.path.count("/") >= 3 and e.path.split("/")[2] == name})
    if not platforms:
        raise OverlayError(f"the pool has no task folder tasks/<platform>/{name}/ at {commit[:12]}")
    if len(platforms) > 1:
        raise OverlayError(f"the pool holds a second task folder named {name}: "
                           + ", ".join(f"tasks/{p}/{name}/" for p in platforms))
    platform = platforms[0]
    _segments(platform, name)
    folder = f"tasks/{platform}/{name}"
    files = _task_files(entries, folder)
    marker = _marker(repo, files, folder)
    if number is not None and marker.number != number:
        raise OverlayError(f"the marker's number {marker.number} is not {number}")
    manifest = next((e for e in entries if e.path == f"manifest/{marker.number}.toml"), None)
    if manifest is None:
        raise OverlayError(f"the pool has no manifest/{marker.number}.toml: the marker's number names no task there")
    try:
        named = tomllib.loads(read_blob(repo, manifest.oid, manifest.path)).get("name")
    except tomllib.TOMLDecodeError as exc:
        raise OverlayError(f"{manifest.path} does not parse: {exc}")
    if named != name:
        raise OverlayError(f"the marker's number {marker.number} is the number of {named!r} in {manifest.path}, "
                           f"not of {name!r}")

    tests = []
    for entry in entries:
        if COMPANION_TEST.fullmatch(entry.path) and _comment_of(repo, entry) == marker:
            if entry.mode != REGULAR_FILE:
                raise OverlayError(f"{entry.path} is not a plain file (mode {entry.mode})")
            tests.append(entry)
    cards_entry = next((e for e in entries if e.path == "cards.toml"), None)
    if cards_entry is None:
        raise OverlayError("the pool has no cards.toml")
    if not unreleased.is_marker_comment(unreleased.first_line(read_blob(repo, cards_entry.oid, "cards.toml"))):
        raise OverlayError("cards.toml: its first line is not a comment that carries the marker prefix")
    card = _one_card(_cards(repo, cards_entry), "cards.toml", name)
    return Source("pool", repo, commit, platform, name, marker, files, tests, card, [])


# --------------------------------------------------------------------------- the card
def _toml_string(value: str) -> str:
    """A TOML basic string: JSON's escapes are TOML's, and DEL is the one control character JSON leaves bare."""
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def render_card(slug: str, card: dict, marker: unreleased.Marker | None = None) -> str:
    """A card as tasks/cards.toml writes one, under its marker comment when the task is unreleased."""
    lines = [unreleased.format_comment(marker)] if marker is not None else []
    lines.append(f"[{slug}]")
    for key in ("title", "summary", "platforms", "stages"):
        if key in card:
            value = card[key]
            lines.append(f"{key} = " + (_toml_string(value) if isinstance(value, str)
                                         else "[" + ", ".join(_toml_string(item) for item in value) + "]"))
    return "\n".join(lines) + "\n"


_TABLE = re.compile(r"\[([A-Za-z0-9_-]+)\][ \t]*(?:#.*)?")


def _card_blocks(lines: list[str]) -> list[tuple[str, int, int]]:
    """(slug, start, end) of each card: lines[start:end], from a marker comment directly above its header (or the
    header) to the line before the next card."""
    heads = [(match.group(1), i) for i, line in enumerate(lines) if (match := _TABLE.fullmatch(line.rstrip("\r\n")))]
    starts = []
    for _, i in heads:
        while i > 0 and unreleased.is_marker_comment(lines[i - 1]):
            i -= 1
        starts.append(i)
    return [(slug, start, starts[k + 1] if k + 1 < len(starts) else len(lines))
            for k, ((slug, _), start) in enumerate(zip(heads, starts))]


def _platform(card: object) -> str | None:
    platforms = card.get("platforms") if isinstance(card, dict) else None
    return platforms[0] if isinstance(platforms, list) and platforms and isinstance(platforms[0], str) else None


def insert_card(cards_text: str, slug: str, card: dict, marker: unreleased.Marker | None = None) -> str:
    """tasks/cards.toml with one card added or replaced; every other line stays as it is.

    A card of the same name is replaced where it stands. A new card goes among the cards of its platform, before the
    first whose slug sorts after its own, or after the last of them (the file groups cards by platform, in slug
    order); when no card has its platform, before the first card of the file whose slug sorts after its own, or at
    the end."""
    try:
        before = tomllib.loads(cards_text)
    except tomllib.TOMLDecodeError as exc:
        raise OverlayError(f"the base's {CARDS} does not parse: {exc}")
    lines = cards_text.splitlines(keepends=True)
    blocks = _card_blocks(lines)
    if [found for found, _, _ in blocks] != list(before):
        raise OverlayError(f"the base's {CARDS} is not one plain [slug] table per card; this tool cannot edit it")
    block = render_card(slug, card, marker)
    if tomllib.loads(block) != {slug: card}:
        raise OverlayError(f"the card [{slug}] cannot be written as tasks/cards.toml writes a card")
    if slug in before:
        _, start, end = next(found for found in blocks if found[0] == slug)
        while end > start and (not lines[end - 1].strip() or lines[end - 1].lstrip().startswith("#")):
            end -= 1                                    # the blank lines (and remarks) after the card stay
        new = "".join(lines[:start]) + block + "".join(lines[end:])
    else:
        same = [k for k, (found, _, _) in enumerate(blocks) if _platform(before[found]) == _platform(card)]
        at = next((k for k in (same or range(len(blocks))) if blocks[k][0] > slug),
                  same[-1] + 1 if same else len(blocks))
        if at < len(blocks):
            start = blocks[at][1]
            new = "".join(lines[:start]) + block + "\n" + "".join(lines[start:])
        else:
            head = cards_text.rstrip("\n")
            new = (head + "\n\n" if head else "") + block
    if tomllib.loads(new) != {**before, slug: card}:
        raise OverlayError(f"editing the base's {CARDS} did not give the cards it had plus [{slug}]; nothing written")
    return new


# --------------------------------------------------------------------------- composing
def compose(into: Path, base: str, source: Source, allow_pushable: bool = False) -> dict:
    """Build the overlay commit in the clone `into` and store it under refs/overlays/. Returns the JSON document."""
    into = into.resolve()
    if text(git(into, "rev-parse", "--git-dir", check=False)) == "":
        raise OverlayError(f"--into {into} is not a git repository")
    if not allow_pushable and (remotes := pushable_remotes(into)):
        raise OverlayError(f"the clone {into} can push (remote {', '.join(remotes)}): an overlay holds an unreleased "
                           f"task. Disable every push URL first: git remote set-url --push {remotes[0]} DISABLED")
    base_sha = resolve_commit(into, base, "--base")
    folder = source.folder

    # The base: its platforms, its cards, what it already holds under the task's name.
    platforms_text = read_at(into, base_sha, PLATFORMS)
    if platforms_text is None:
        raise OverlayError(f"the base {base_sha[:12]} has no {PLATFORMS}: not a commit of the benchmark repository")
    platforms = tuple(entry["key"] for entry in json.loads(platforms_text))
    problems = task_cards.card_problems(source.name, source.card, {source.name: source.platform}, platforms)
    if problems:
        raise OverlayError("the task's card breaks the card rules: " + "; ".join(problems))
    in_base = {e.path for e in ls_tree(into, base_sha, "tasks", "tests")}
    replaced = sorted(path for path in in_base if path.startswith(folder + "/"))
    elsewhere = sorted({"/".join(path.split("/")[:3]) for path in in_base
                        if path.startswith("tasks/") and path.count("/") >= 3
                        and path.split("/")[2] == source.name and not path.startswith(folder + "/")})
    if elsewhere:
        raise OverlayError(f"the base holds {elsewhere[0]}/: a task of the same name under another platform")
    for entry in source.tests:
        if entry.path in in_base and not replaced:
            raise OverlayError(f"{entry.path} exists in the base, which does not hold {folder}/: a new task's "
                               f"companion test must not replace a test of this repository; rename it")
    cards_text = insert_card(read_at(into, base_sha, CARDS) or "", source.name, source.card, source.marker)

    # The source's objects: the task folder's files and the companion tests, as one pack.
    copy_objects(source.repo, into, sorted({entry.oid for entry in source.files + source.tests}))
    cards_oid = text(git(into, "hash-object", "-w", "--stdin", stdin=cards_text.encode("utf-8")))

    # The tree, in a temporary index: the base, less the folder it has under this name, plus the overlay.
    records = [f"0 {ZERO}\t{path}" for path in replaced]
    records += [f"{e.mode} blob {e.oid}\t{folder}/{e.path}" for e in source.files]
    records += [f"{e.mode} blob {e.oid}\t{e.path}" for e in source.tests]
    records.append(f"{REGULAR_FILE} blob {cards_oid}\t{CARDS}")
    with tempfile.TemporaryDirectory(prefix="overlay-index-") as scratch:
        index = {"GIT_INDEX_FILE": str(Path(scratch) / "index")}
        git(into, "read-tree", base_sha, env=index)
        git(into, "update-index", "-z", "--index-info", env=index,
            stdin=b"".join(os.fsencode(record) + b"\0" for record in records))
        tree = text(git(into, "write-tree", env=index))

    date = text(git(source.repo, "show", "-s", "--format=%cd", "--date=raw", source.commit))
    identity = {"GIT_AUTHOR_NAME": AUTHOR_NAME, "GIT_AUTHOR_EMAIL": AUTHOR_EMAIL, "GIT_AUTHOR_DATE": date,
                "GIT_COMMITTER_NAME": AUTHOR_NAME, "GIT_COMMITTER_EMAIL": AUTHOR_EMAIL, "GIT_COMMITTER_DATE": date}
    message = f"overlay: {source.marker.number} {source.commit} on {base_sha}"
    commit = text(git(into, "-c", "commit.gpgSign=false", "-c", "i18n.commitEncoding=UTF-8",
                      "commit-tree", tree, "-p", base_sha, "-m", message, env=identity))
    git(into, "update-ref", f"{REF_PREFIX}/{source.marker.number}/{source.commit[:12]}", commit)
    return {"base": base_sha, "source": source.layout, "source_commit": source.commit,
            "number": source.marker.number, "task": folder, "tree": tree, "commit": commit,
            "tests": [entry.path for entry in source.tests], "card": {source.name: source.card}}


def read_source(args: argparse.Namespace) -> Source:
    if not SHA.fullmatch(args.commit):
        raise OverlayError(f"--commit is the source commit's full sha (40 hex digits), got {args.commit!r}")
    if args.number is not None and not unreleased.NUMBER.fullmatch(args.number):
        raise OverlayError(f"--number is 'T' and four digits, got {args.number!r}")
    repo = (args.workspace or args.pool).resolve()
    commit = resolve_commit(repo, args.commit, "--commit")
    if args.workspace is not None:
        if args.task is not None:
            raise OverlayError("--task goes with --pool; a workspace holds one task")
        return read_workspace(repo, commit, args.number)
    if args.task is None:
        raise OverlayError("--pool needs --task NAME")
    return read_pool(repo, commit, args.task, args.number)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, about in (("compose", "build the overlay commit and store it under refs/overlays/"),
                        ("verify", "compose again and compare the tree with --expect-tree")):
        p = sub.add_parser(name, help=about)
        p.add_argument("--base", required=True, help="the commit of this repository the task is laid over")
        where = p.add_mutually_exclusive_group(required=True)
        where.add_argument("--workspace", type=Path, metavar="PATH", help="a clone of the task's workspace")
        where.add_argument("--pool", type=Path, metavar="PATH",
                           help="a clone of a repository that holds several unreleased tasks (with --task)")
        p.add_argument("--commit", required=True, metavar="SHA", help="the source commit, a full sha")
        p.add_argument("--task", metavar="NAME", help="with --pool: the task's name")
        p.add_argument("--number", metavar="T0000",
                       help="the task's number; the marker must state it (default for a workspace: from its origin "
                            "URL or folder name, ws-T0000)")
        p.add_argument("--into", type=Path, default=ROOT, metavar="PATH",
                       help="the clone of this repository that receives the commit (default: this checkout)")
        p.add_argument("--allow-pushable", action="store_true",
                       help="compose although the clone has a usable push URL (for tests only)")
        p.add_argument("--json", action="store_true", help="print the result as JSON")
        if name == "verify":
            p.add_argument("--expect-tree", required=True, metavar="TREE", help="the tree id the overlay must have")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "verify" and not SHA.fullmatch(args.expect_tree):
            raise OverlayError(f"--expect-tree is a full tree id (40 hex digits), got {args.expect_tree!r}")
        source = read_source(args)
        result = compose(args.into, args.base, source, allow_pushable=args.allow_pushable)
    except OverlayError as exc:
        print(f"compose_overlay: {exc}", file=sys.stderr)
        if args.json:
            print(json.dumps({"error": str(exc)}))
        return 2
    for note in source.notes:
        print(f"compose_overlay: {note}", file=sys.stderr)
    if args.cmd == "verify":
        result = dict(result, expect_tree=args.expect_tree, match=result["tree"] == args.expect_tree)
    if args.json:
        print(json.dumps(result, indent=1, ensure_ascii=False))
    else:
        print(f"overlay {result['commit']} (tree {result['tree']}): {result['number']} {result['task']} from the "
              f"{result['source']} at {result['source_commit'][:12]} on {result['base'][:12]}; "
              f"{len(result['tests'])} companion test(s)")
        if args.cmd == "verify":
            print("the tree is the expected one" if result["match"]
                  else f"the tree is not the expected one, {args.expect_tree}")
    return 0 if args.cmd == "compose" or result["match"] else 1


if __name__ == "__main__":
    sys.exit(main())
