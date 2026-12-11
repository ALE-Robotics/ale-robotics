#!/usr/bin/env python3
"""Unreleased tasks: the marker and the asset address that every tool here knows them by.

A task that has not been released into this repository carries a marker, so that a copy of it is recognized wherever
it turns up (docs/unreleased-tasks.md):

- the file `solution/UNRELEASED` in its folder, one line: `<MARKER_PREFIX> <number> <id>`, where the number is `T` and
  four digits and the id is 32 lowercase hex digits;
- the same line as a comment (`# <MARKER_PREFIX> <number> <id>`) on the first line of each of its companion tests and
  of its card, which lie outside the folder.

Its large files are pinned by asset lists whose `repo` is `unreleased/u` and 40 lowercase hex digits instead of the
public dataset (scripts/task_assets.py).

This module owns the prefix, the two patterns and the functions that write, read and check them. The domain lint, the
asset check and the overlay tool import it and define none of this themselves. Stdlib only, and no syntax newer than
Python 3.8: scripts/task_assets.py runs on a bare system python.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import List, NamedTuple, Optional

#: The first word of every marker line.
MARKER_PREFIX = "ale-robotics-unreleased-v1"
#: The marker file, relative to the task folder.
MARKER_FILE = "solution/UNRELEASED"
#: A task number: `T` and four digits.
NUMBER = re.compile(r"T[0-9]{4}")
#: A marker's id: 128 random bits as 32 lowercase hex digits.
IDENT = re.compile(r"[0-9a-f]{32}")
#: The `repo` of an unreleased asset list, as a configuration file states it and as the tools match it.
UNRELEASED_REPO_PATTERN = "^unreleased/u[0-9a-f]{40}$"
UNRELEASED_REPO = re.compile(UNRELEASED_REPO_PATTERN)
#: The same address anywhere in a text (a list header, a URL).
UNRELEASED_ADDRESS = re.compile(r"unreleased/u[0-9a-f]{40}")
#: What comes before the random string in such a `repo`.
UNRELEASED_REPO_HEAD = "unreleased/u"
#: The random string of such a `repo`: 40 lowercase hex digits.
RANDOM_STRING = re.compile(r"[0-9a-f]{40}")
#: How this repository's own test suite is told that it runs on a checkout of an overlay
#: (scripts/compose_overlay.py), a tree that holds an unreleased task: this environment variable names the unreleased
#: configuration file (the one given to `scripts/task_assets.py --unreleased-config`). The tests that hold the whole
#: tree to this repository's rules then lint and check it in the unreleased mode, and the tests of the CI search step
#: are skipped. Unset, which is how this repository's CI runs the suite, an unreleased task on the tree fails them.
OVERLAY_TEST_ENV = "ARB_UNRELEASED_CONFIG"


class Marker(NamedTuple):
    """What a marker line states: the task's number and its random id."""

    number: str
    ident: str


class MarkerError(ValueError):
    """A marker that is present and not in the one form the tools accept."""


def format_marker(number: str, ident: str) -> str:
    """The marker line (no newline) for a task number and an id."""
    if not NUMBER.fullmatch(number or ""):
        raise MarkerError(f"a task number is 'T' and four digits, got {number!r}")
    if not IDENT.fullmatch(ident or ""):
        raise MarkerError("a marker id is 32 lowercase hex digits")
    return f"{MARKER_PREFIX} {number} {ident}"


def parse_marker(text: str) -> Marker:
    """The marker a marker file holds: exactly one line, `<prefix> <number> <id>`, single spaces, with or without a
    final newline. Anything else raises MarkerError (the message never repeats the id)."""
    line = text[:-1] if text.endswith("\n") else text
    if "\n" in line or "\r" in line:
        raise MarkerError("the marker is one line")
    parts = line.split(" ")
    if len(parts) != 3 or parts[0] != MARKER_PREFIX:
        raise MarkerError(f"the marker line is '{MARKER_PREFIX} <number> <id>'")
    if not NUMBER.fullmatch(parts[1]):
        raise MarkerError(f"the marker's task number is 'T' and four digits, got {parts[1]!r}")
    if not IDENT.fullmatch(parts[2]):
        raise MarkerError("the marker's id is 32 lowercase hex digits")
    return Marker(parts[1], parts[2])


def format_comment(marker: Marker) -> str:
    """The first line (no newline) of a companion test or of a card: the marker line as a comment."""
    return "# " + format_marker(marker.number, marker.ident)


def is_marker_comment(line: str) -> bool:
    """Whether a line is a comment that carries the marker prefix, well formed or not."""
    return line.lstrip().startswith("#") and MARKER_PREFIX in line


def parse_comment(line: str) -> Optional[Marker]:
    """The marker of a marker comment; None for a line that is not one. A comment that carries the prefix and is not
    exactly `# <marker line>` raises MarkerError."""
    line = line.rstrip("\n")
    if not is_marker_comment(line):
        return None
    if not line.startswith("# "):
        raise MarkerError(f"a marker comment is '# {MARKER_PREFIX} <number> <id>'")
    return parse_marker(line[2:])


def first_line(text: str) -> str:
    """The first line of a text, without its line end."""
    return text.split("\n", 1)[0].rstrip("\r")


def marker_comment_lines(text: str) -> List[int]:
    """The numbers (from 1) of the lines of a text that are marker comments."""
    return [n for n, line in enumerate(text.splitlines(), 1) if is_marker_comment(line)]


def read_marker(task_dir: Path) -> Optional[Marker]:
    """The marker of a task folder; None when the folder has no marker file. Raises MarkerError for a marker that is
    not a regular file or is malformed."""
    path = Path(task_dir) / MARKER_FILE
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise MarkerError(f"{MARKER_FILE} is not a regular file")
    if not path.exists():
        return None
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise MarkerError(f"cannot read {MARKER_FILE}: {type(exc).__name__}")
    return parse_marker(text)


def overlay_test_config() -> Optional[Path]:
    """The unreleased configuration file named by OVERLAY_TEST_ENV, or None when the variable is unset or empty."""
    value = os.environ.get(OVERLAY_TEST_ENV, "").strip()
    return Path(value) if value else None


def unreleased_repo(random_string: str) -> str:
    """The `repo` of an unreleased asset list for a random string of 40 lowercase hex digits."""
    if not RANDOM_STRING.fullmatch(random_string or ""):
        raise ValueError("the random string of an unreleased asset address is 40 lowercase hex digits")
    return UNRELEASED_REPO_HEAD + random_string


def is_unreleased_repo(repo: str) -> bool:
    """Whether an asset list's `repo` is an unreleased address."""
    return bool(UNRELEASED_REPO.match(repo or ""))


def has_unreleased_address(text: str) -> bool:
    """Whether a text holds an unreleased asset address anywhere."""
    return bool(UNRELEASED_ADDRESS.search(text))
