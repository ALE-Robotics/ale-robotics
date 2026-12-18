"""scripts/unreleased.py: the marker of an unreleased task and the form of an unreleased asset address.

The module is the one place that spells the marker prefix and the address pattern; the lint, the asset check and the
overlay tool import it. No marker text is written in this file: it is built from the module at run time.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import unreleased as UN  # noqa: E402

NUMBER, IDENT = "T0042", "0123456789abcdef" * 2
LINE = f"{UN.MARKER_PREFIX} {NUMBER} {IDENT}"


def test_a_marker_line_is_the_prefix_a_number_and_an_id():
    assert UN.format_marker(NUMBER, IDENT) == LINE
    assert UN.parse_marker(LINE) == UN.Marker(NUMBER, IDENT) == UN.parse_marker(LINE + "\n")
    assert UN.format_comment(UN.Marker(NUMBER, IDENT)) == "# " + LINE
    assert UN.MARKER_FILE == "solution/UNRELEASED"
    assert re.fullmatch(r"[a-z0-9-]+-v1", UN.MARKER_PREFIX)


@pytest.mark.parametrize("text", [
    "", "\n", LINE + "\n\n", LINE + "\r\n", " " + LINE, LINE + " ", LINE.replace(" ", "  ", 1), LINE.replace(" ", "\t"),
    LINE.upper(), LINE.replace(NUMBER, "T042"), LINE.replace(NUMBER, "T00420"), LINE.replace(NUMBER, "U0042"),
    LINE[:-1], LINE + "0", LINE.replace("a", "g"), LINE.replace(UN.MARKER_PREFIX, UN.MARKER_PREFIX[:-1] + "2"),
    f"{NUMBER} {IDENT}", LINE + "\n" + LINE + "\n", "# " + LINE,
])
def test_a_marker_in_any_other_form_is_refused(text):
    with pytest.raises(UN.MarkerError) as error:
        UN.parse_marker(text)
    assert IDENT not in str(error.value)               # a message never repeats the id


@pytest.mark.parametrize("number, ident", [("T42", IDENT), ("0042", IDENT), (NUMBER, IDENT.upper()), (NUMBER, IDENT[:-1]),
                                           (NUMBER, ""), ("", IDENT), (None, None)])
def test_a_marker_is_not_written_from_a_bad_number_or_id(number, ident):
    with pytest.raises(UN.MarkerError):
        UN.format_marker(number, ident)


def test_a_marker_comment_is_the_line_behind_a_hash():
    marker = UN.Marker(NUMBER, IDENT)
    assert UN.parse_comment("# " + LINE) == marker == UN.parse_comment("# " + LINE + "\n")
    for line in ("", "import os", "# a comment", LINE, '"""' + LINE + '"""'):
        assert UN.parse_comment(line) is None and not UN.is_marker_comment(line)
    for line in ("#" + LINE, "#  " + LINE, "# " + LINE + " and more", "  # " + LINE, "# " + UN.MARKER_PREFIX):
        assert UN.is_marker_comment(line)
        with pytest.raises(UN.MarkerError):
            UN.parse_comment(line)
    text = "# " + LINE + "\nimport os\n\n# a remark\n#" + UN.MARKER_PREFIX + " cards\n"
    assert UN.first_line(text) == "# " + LINE and UN.first_line("") == "" and UN.first_line("a\r\nb") == "a"
    assert UN.marker_comment_lines(text) == [1, 5]


def test_a_task_folders_marker_is_read_from_its_file(tmp_path):
    assert UN.read_marker(tmp_path) is None
    (tmp_path / "solution").mkdir()
    path = tmp_path / UN.MARKER_FILE
    path.write_text(LINE + "\n")
    assert UN.read_marker(tmp_path) == UN.Marker(NUMBER, IDENT)
    path.write_text(LINE + "\nmore\n")
    with pytest.raises(UN.MarkerError, match="one line"):
        UN.read_marker(tmp_path)
    path.write_bytes(b"\xff\xfe")
    with pytest.raises(UN.MarkerError, match="cannot read"):
        UN.read_marker(tmp_path)
    path.unlink()
    path.mkdir()
    with pytest.raises(UN.MarkerError, match="not a regular file"):
        UN.read_marker(tmp_path)
    path.rmdir()
    path.symlink_to(tmp_path / "nowhere")
    with pytest.raises(UN.MarkerError, match="not a regular file"):
        UN.read_marker(tmp_path)


def test_an_unreleased_asset_address_is_a_fixed_word_and_forty_hex_digits():
    random_string = "ab" * 20
    repo = UN.unreleased_repo(random_string)
    assert repo == UN.UNRELEASED_REPO_HEAD + random_string and UN.is_unreleased_repo(repo)
    assert re.compile(UN.UNRELEASED_REPO_PATTERN).pattern == UN.UNRELEASED_REPO.pattern
    assert UN.has_unreleased_address(f"https://assets.example.org/datasets/{repo}/resolve/x/tasks/arm/t/payload/a.png")
    for other in ("ale-robo/ale-robotics-assets", repo[:-1], repo + "0", repo.upper(), "x" + repo, repo + "/x", "", None):
        assert not UN.is_unreleased_repo(other)
    assert not UN.has_unreleased_address(UN.UNRELEASED_REPO_PATTERN)     # the pattern is not an address
    for bad in ("ab" * 19, "AB" * 20, "zz" * 20, "", None):
        with pytest.raises(ValueError):
            UN.unreleased_repo(bad)


def test_this_file_writes_no_marker_text():
    text = Path(__file__).read_text(encoding="utf-8")
    assert UN.MARKER_PREFIX not in text and not UN.has_unreleased_address(text)


def test_the_test_suite_learns_of_an_overlay_checkout_through_one_variable(monkeypatch, tmp_path):
    """Unset, which is how this repository's CI runs the suite, the whole-tree tests hold the tree to this
    repository's rules; set, it names the unreleased configuration file."""
    assert UN.OVERLAY_TEST_ENV == "ARB_UNRELEASED_CONFIG"
    monkeypatch.delenv(UN.OVERLAY_TEST_ENV, raising=False)
    assert UN.overlay_test_config() is None
    monkeypatch.setenv(UN.OVERLAY_TEST_ENV, "  ")
    assert UN.overlay_test_config() is None
    monkeypatch.setenv(UN.OVERLAY_TEST_ENV, str(tmp_path / "unreleased-assets.toml"))
    assert UN.overlay_test_config() == tmp_path / "unreleased-assets.toml"
