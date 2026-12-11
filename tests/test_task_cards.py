"""scripts/task_cards.py: the task cards (tasks/cards.toml) against the task tree, and the held-out cards
(tasks/held-out.toml), the cards of tasks that are not released."""
from __future__ import annotations

import json
import shutil
import sys
import tomllib
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import task_cards as tc


def _tree(tmp_path: Path, tasks: dict[str, str], cards: str) -> Path:
    (tmp_path / "tasks").mkdir()
    shutil.copy(ROOT / "tasks" / "platforms.json", tmp_path / "tasks" / "platforms.json")
    for slug, platform in tasks.items():
        folder = tmp_path / "tasks" / platform / slug
        folder.mkdir(parents=True)
        (folder / "task.toml").write_text(f'[metadata]\nplatform = "{platform}"\n', encoding="utf-8")
        (folder / "instruction.md").write_text(f"# The {slug} brief\n\nWhat the agent does.\n\n## What you produce\n\nA file.\n",
                                               encoding="utf-8")
    (tmp_path / "tasks" / "cards.toml").write_text(cards, encoding="utf-8")
    return tmp_path


GOOD = '''
[box]
title = "Open a box"
summary = "A Panda opens a box."
platforms = ["arm"]
stages = ["behavior"]
'''


def test_the_repository_has_a_card_for_every_task():
    errors, warnings = tc.check(ROOT, strict=True)
    assert errors == [] and warnings == []


def test_the_cards_match_the_schema():
    with open(ROOT / "tasks" / "cards.toml", "rb") as fh:
        cards = tomllib.load(fh)
    schema = json.loads((ROOT / "schemas" / "task-cards.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(cards, schema)


def test_a_missing_card_warns_and_fails_strict(tmp_path):
    root = _tree(tmp_path, {"box": "arm", "drone": "uav"}, GOOD)
    errors, warnings = tc.check(root)
    assert errors == [] and len(warnings) == 1 and "tasks/uav/drone/ has no card" in warnings[0]
    errors, warnings = tc.check(root, strict=True)
    assert len(errors) == 1 and warnings == []
    assert tc.main(["--root", str(root), "check", "--strict"]) == 1
    assert tc.main(["--root", str(root), "check"]) == 0


@pytest.mark.parametrize("card, needle", [
    ('title = "Open a box"\nplatforms = ["uav"]\nstages = ["behavior"]', "the platform is the folder's"),
    ('title = "Open a box"\nplatforms = ["arm", "rover"]\nstages = ["behavior"]', "'rover' is not a key"),
    ('title = "Open a box"\nplatforms = ["arm", "uav"]\nstages = ["behavior"]', "exactly one platform"),
    ('title = "Open a box"\nplatforms = ["arm"]\nstages = ["planning"]', "'planning' is not one of"),
    ('title = "Open a box"\nplatforms = ["arm"]\nstages = "behavior"', "a list of one stage key"),
    ('title = "open a box"\nplatforms = ["arm"]\nstages = ["behavior"]', "sentence case"),
    ('title = "Open a box."\nplatforms = ["arm"]\nstages = ["behavior"]', "without a period"),
    ('title = "' + "A" * 49 + '"\nplatforms = ["arm"]\nstages = ["behavior"]', "more than 48"),
    ('title = "Open a box"\nsummary = "no period"\nplatforms = ["arm"]\nstages = ["behavior"]', "one sentence"),
    ('title = "Open a box"\nplatforms = ["arm"]', "missing 'stages'"),
    ('title = "Open a box"\nplatforms = ["arm"]\nstages = ["behavior"]\nstage = "x"', "unknown key 'stage'"),
])
def test_a_card_that_breaks_a_rule_is_an_error(tmp_path, card, needle):
    root = _tree(tmp_path, {"box": "arm"}, "[box]\n" + card + "\n")
    errors, _ = tc.check(root)
    assert any(needle in e for e in errors), errors


def test_a_card_for_no_task_and_a_title_used_twice_are_errors(tmp_path):
    cards = GOOD + '\n[ghost]\ntitle = "Open a box"\nplatforms = ["arm"]\nstages = ["behavior"]\n'
    root = _tree(tmp_path, {"box": "arm"}, cards)
    errors, _ = tc.check(root)
    assert any("no task tasks/<platform>/ghost/" in e for e in errors), errors
    assert any("the same title as [box]" in e for e in errors), errors


@pytest.mark.parametrize("stages", [
    '["hardware-design", "environment", "behavior"]',
    '["behavior", "control"]',
    '["behavior", "behavior"]',
    '["end-to-end", "control"]',
    '[]',
])
def test_a_card_must_hold_exactly_one_stage(tmp_path, stages):
    root = _tree(tmp_path, {"box": "arm"}, f'[box]\ntitle = "Open a box"\nplatforms = ["arm"]\nstages = {stages}\n')
    errors, _ = tc.check(root)
    assert any("stages holds exactly one stage" in e for e in errors), errors
    assert tc.main(["--root", str(root), "check"]) == 1
    with open(root / "tasks" / "cards.toml", "rb") as fh:
        cards = tomllib.load(fh)
    schema = json.loads((ROOT / "schemas" / "task-cards.schema.json").read_text(encoding="utf-8"))
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(cards, schema)


def test_one_stage_and_end_to_end_pass(tmp_path):
    cards = ('[box]\ntitle = "Open a box"\nplatforms = ["arm"]\nstages = ["behavior"]\n'
             '[line]\ntitle = "Build a robot end to end"\nplatforms = ["uav"]\nstages = ["end-to-end"]\n')
    root = _tree(tmp_path, {"box": "arm", "line": "uav"}, cards)
    assert tc.check(root, strict=True) == ([], [])


def test_todo_and_context(tmp_path, capsys):
    root = _tree(tmp_path, {"box": "arm", "robotic_arm_cad_design_from_photos": "arm",
                            "uav_cad_design_from_photos": "uav"},
                 GOOD + '\n[uav_cad_design_from_photos]\ntitle = "Model a quadrotor in CAD"\nplatforms = ["uav"]\n'
                        'stages = ["hardware-design"]\n\n[ghost]\ntitle = "Gone"\nplatforms = ["arm"]\nstages = ["behavior"]\n')
    assert tc.main(["--root", str(root), "todo"]) == 0
    out = capsys.readouterr().out
    assert "no card: tasks/arm/robotic_arm_cad_design_from_photos/" in out and "no task: [ghost]" in out
    text = tc.context(root, "robotic_arm_cad_design_from_photos")
    assert "title: The robotic_arm_cad_design_from_photos brief" in text
    assert "What the agent does." in text and "A file." in text
    assert "uav_cad_design_from_photos" in text  # a card of its family, for the title pattern


# --------------------------------------------------------------------------- held-out cards (tasks/held-out.toml)
#: The fields of a well-formed held-out card, each as the TOML text of its value.
HELD_OUT = {
    "title": '"Dock a spacecraft with faulty thrusters"',
    "summary": '"A spacecraft docks with a station while some of its thrusters fail."',
    "platforms": '["space"]',
    "stages": '["control"]',
    "credits": '["some-login", "another-login"]',
}
WHERE = "tasks/held-out.toml [T0042]: "


def _table(number: str = "T0042", **changes: str | None) -> str:
    """One table of tasks/held-out.toml: the well-formed card with fields replaced or added (a TOML value as text) or
    left out (None)."""
    fields = {**HELD_OUT, **changes}
    return f"[{number}]\n" + "".join(f"{key} = {value}\n" for key, value in fields.items() if value is not None)


def _held_out(root: Path, text: str) -> Path:
    (root / "tasks" / "held-out.toml").write_text(text, encoding="utf-8")
    return root


def test_the_held_out_cards_of_the_repository_pass():
    assert tc.check_held_out(ROOT) == []
    assert all(isinstance(card, dict) for card in tc.load_held_out(ROOT).values())


def test_no_held_out_file_and_a_file_without_a_table_pass(tmp_path, capsys):
    root = _tree(tmp_path, {"box": "arm"}, GOOD)
    assert tc.load_held_out(root) == {} and tc.check_held_out(root) == []
    assert tc.check(root, strict=True) == ([], [])
    for text in ("", "# The held-out cards: the cards of tasks that are not released.\n#\n# One table per task.\n\n"):
        _held_out(root, text)
        assert tc.load_held_out(root) == {} and tc.check_held_out(root) == []
        assert tc.check(root, strict=True) == ([], [])
        assert tc.main(["--root", str(root), "check", "--strict"]) == 0
        assert capsys.readouterr().out == "task cards: 0 error(s), 0 warning(s); 1 card(s) for 1 task(s)\n"


def test_a_well_formed_held_out_card_passes(tmp_path, capsys):
    text = _table() + "\n" + _table("T0107", title='"Sort parcels by touch"', credits='["A-1"]')
    root = _held_out(_tree(tmp_path, {"box": "arm"}, GOOD), text)
    held_out = tc.load_held_out(root)
    assert list(held_out) == ["T0042", "T0107"]                                   # the file's order
    assert held_out["T0042"]["credits"] == ["some-login", "another-login"]
    assert tc.held_out_problems("T0042", held_out["T0042"], {"box": "arm"}, tc.platform_keys(root)) == []
    assert tc.check_held_out(root) == [] and tc.check(root, strict=True) == ([], [])
    assert tc.main(["--root", str(root), "check", "--strict"]) == 0
    assert capsys.readouterr().out == ("task cards: 0 error(s), 0 warning(s); 1 card(s) for 1 task(s); "
                                       "2 held-out card(s)\n")


@pytest.mark.parametrize("changes, needle", [
    # all five fields are required: a held-out card has no brief to fall back on
    ({"title": None}, "missing 'title'"),
    ({"summary": None}, "missing 'summary'"),
    ({"platforms": None}, "missing 'platforms'"),
    ({"stages": None}, "missing 'stages'"),
    ({"credits": None}, "missing 'credits'"),
    # title, summary, platforms, stages: the rules of a card
    ({"title": '"dock a spacecraft"'}, "title starts with a capital letter or a digit (sentence case)"),
    ({"title": '"Dock a spacecraft."'}, "title ends without a period"),
    ({"title": '"' + "A" * 49 + '"'}, "title is 49 characters, more than 48"),
    ({"title": '"Dock a  spacecraft"'}, "title has stray spaces"),
    ({"title": '""'}, "title must be a non-empty string"),
    ({"title": '7'}, "title must be a non-empty string"),
    ({"summary": '"a spacecraft docks."'}, "summary is one sentence: a capital letter first, a period last"),
    ({"summary": '"A spacecraft docks"'}, "summary is one sentence: a capital letter first, a period last"),
    ({"summary": '"' + "A" * 200 + '."'}, "summary is 201 characters, more than 200"),
    ({"summary": '""'}, "summary must be a non-empty string"),
    ({"platforms": '["rover"]'}, "platform 'rover' is not a key of tasks/platforms.json"),
    ({"platforms": '["space", "arm"]'}, "platforms holds exactly one platform, not 2"),
    ({"platforms": '[]'}, "platforms is a non-empty list of platform keys"),
    ({"platforms": '"space"'}, "platforms is a non-empty list of platform keys"),
    ({"stages": '["planning"]'}, "stage 'planning' is not one of"),
    ({"stages": '["control", "behavior"]'}, "stages holds exactly one stage, not 2"),
    ({"stages": '[]'}, "stages holds exactly one stage, not 0"),
    ({"stages": '"control"'}, "stages is a list of one stage key"),
    # credits: a non-empty list of GitHub logins, each once
    ({"credits": '[]'}, "credits is a non-empty list of GitHub logins"),
    ({"credits": '"some-login"'}, "credits is a non-empty list of GitHub logins"),
    ({"credits": '["some-login", 7]'}, "credits is a non-empty list of GitHub logins"),
    ({"credits": '["some login"]'}, "credits: 'some login' is not a GitHub login"),
    ({"credits": '["some_login"]'}, "credits: 'some_login' is not a GitHub login"),
    ({"credits": '["@some-login"]'}, "credits: '@some-login' is not a GitHub login"),
    ({"credits": '["-login"]'}, "credits: '-login' is not a GitHub login"),
    ({"credits": '[""]'}, "credits: '' is not a GitHub login"),
    ({"credits": '["' + "a" * 40 + '"]'}, "credits: '" + "a" * 40 + "' is not a GitHub login"),
    ({"credits": '["some-login\\n"]'}, "credits: 'some-login\\n' is not a GitHub login"),
    ({"credits": '["some-login", "another-login", "some-login"]'}, "credits lists 'some-login' twice"),
    ({"credits": '["some-login", "Some-Login"]'}, "credits lists 'Some-Login' twice"),
    # no other key
    ({"brief": '"What the agent is told."'}, ("unknown key 'brief' (a held-out card has credits, platforms, stages, "
                                              "summary, title)")),
    ({"folder": '"tasks/space/some_task"'}, "unknown key 'folder'"),
    ({"seeds": '[1, 2]'}, "unknown key 'seeds'"),
])
def test_a_held_out_card_that_breaks_a_rule_is_an_error(tmp_path, changes, needle):
    root = _held_out(_tree(tmp_path, {"box": "arm"}, GOOD), _table(**changes))
    errors, warnings = tc.check(root, strict=True)
    assert errors and all(e.startswith(WHERE) for e in errors) and warnings == []     # each names the table
    assert any(needle in e for e in errors), errors                                   # and one of them the field
    assert errors == tc.check_held_out(root)
    assert tc.main(["--root", str(root), "check"]) == 1


def test_a_login_of_39_characters_and_one_character_pass(tmp_path):
    root = _held_out(_tree(tmp_path, {"box": "arm"}, GOOD), _table(credits='["' + "a" * 39 + '", "b", "0-9"]'))
    assert tc.check_held_out(root) == []


@pytest.mark.parametrize("name", ["t0042", "T042", "T00420", "0042", "X0042", "T-0042", '"T0042 "', '"T0042\\n"',
                                  "some_task"])
def test_a_held_out_table_is_named_by_a_task_number(tmp_path, name):
    root = _held_out(_tree(tmp_path, {"box": "arm"}, GOOD), _table(name))
    errors = tc.check_held_out(root)
    assert len(errors) == 1 and errors[0].startswith("tasks/held-out.toml [")
    assert errors[0].endswith("]: a table is named by the task's number, 'T' and four digits")
    assert tc.main(["--root", str(root), "check"]) == 1


def test_a_held_out_table_is_never_named_by_a_task_folder(tmp_path):
    root = _held_out(_tree(tmp_path, {"box": "arm"}, GOOD), _table("box"))
    assert tc.check_held_out(root) == [
        "tasks/held-out.toml [box]: a table is named by the task's number, 'T' and four digits",
        "tasks/held-out.toml [box]: a table is never named by a task folder (tasks/arm/box/)"]


@pytest.mark.parametrize("title", ["Box", "Sort parcels by touch", "Sort-parcels by Touch"])
def test_a_held_out_title_is_not_the_name_of_a_task_folder(tmp_path, title):
    root = _held_out(_tree(tmp_path, {"box": "arm", "sort_parcels_by_touch": "arm"}, GOOD), _table(title=f'"{title}"'))
    errors = tc.check_held_out(root)
    assert len(errors) == 1 and errors[0].startswith(WHERE + "title is the name of a task folder, "), errors
    assert tc.main(["--root", str(root), "check"]) == 1
    # a title that only holds a folder's name among other words is no folder's name
    _held_out(root, _table(title='"Sort parcels by touch with a Panda"'))
    assert tc.check_held_out(root) == []


def test_held_out_tables_stand_in_ascending_order_of_their_number(tmp_path):
    first, second = _table(), _table("T0043", title='"Sort parcels by touch"')
    third = _table("T0107", title='"Fly a gate course at night"')
    root = _held_out(_tree(tmp_path, {"box": "arm"}, GOOD), first + "\n" + second + "\n" + third)
    assert tc.check_held_out(root) == []
    _held_out(root, second + "\n" + first + "\n" + third)
    assert tc.check_held_out(root) == [
        WHERE + "stands after [T0043] (the tables are in ascending order of their number)"]
    assert tc.main(["--root", str(root), "check"]) == 1
    _held_out(root, third + "\n" + first + "\n" + second)
    assert tc.check_held_out(root) == [
        WHERE + "stands after [T0107] (the tables are in ascending order of their number)"]


def test_two_held_out_cards_with_one_title_are_an_error(tmp_path):
    root = _held_out(_tree(tmp_path, {"box": "arm"}, GOOD), _table() + "\n" + _table("T0043"))
    assert tc.check_held_out(root) == ["tasks/held-out.toml [T0043]: the same title as [T0042]"]


def test_a_held_out_entry_that_is_not_a_table_is_an_error(tmp_path):
    root = _held_out(_tree(tmp_path, {"box": "arm"}, GOOD), 'T0042 = "Dock a spacecraft with faulty thrusters"\n')
    assert tc.check_held_out(root) == [WHERE + "a held-out card is a table"]
    _held_out(root, _table() + "\n[T0042.more]\nnote = 1\n")                     # a table inside a card is a key of it
    assert tc.check_held_out(root) == [
        WHERE + "unknown key 'more' (a held-out card has credits, platforms, stages, summary, title)"]


@pytest.mark.parametrize("text", [_table() + "\n" + _table(), "[T0042\n", _table() + "credits = []\n"])
def test_a_held_out_file_that_does_not_parse_is_an_error(tmp_path, text):
    """A number that stands twice is one of these: TOML does not let a table be declared twice."""
    root = _held_out(_tree(tmp_path, {"box": "arm", "drone": "uav"}, GOOD), text)
    errors, warnings = tc.check(root)
    assert len(errors) == 1 and errors[0].startswith("tasks/held-out.toml does not parse: "), errors
    assert warnings == ["tasks/uav/drone/ has no card in tasks/cards.toml"]       # the cards are still checked
    assert tc.main(["--root", str(root), "check"]) == 1


def test_held_out_problems_are_reported_like_card_problems(tmp_path, capsys, monkeypatch):
    root = _held_out(_tree(tmp_path, {"box": "arm", "drone": "uav"}, GOOD), _table(credits=None))
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert tc.main(["--root", str(root), "check"]) == 1
    assert capsys.readouterr().out == ("warning: tasks/uav/drone/ has no card in tasks/cards.toml\n"
                                       "error: tasks/held-out.toml [T0042]: missing 'credits'\n"
                                       "task cards: 1 error(s), 1 warning(s)\n")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert tc.main(["--root", str(root), "check", "--strict"]) == 1
    assert capsys.readouterr().out == ("::error::tasks/uav/drone/ has no card in tasks/cards.toml\n"
                                       "::error::tasks/held-out.toml [T0042]: missing 'credits'\n"
                                       "task cards: 2 error(s), 0 warning(s)\n")


#: Three cards that break the card rules, and what the card check said about them before there were held-out cards,
#: word for word and in its order.
BROKEN_CARDS = (GOOD + '\n[ghost]\ntitle = "open a box."\nsummary = "no period"\nplatforms = ["arm", "rover"]\n'
                'stages = []\nstage = "x"\n\n[crate]\ntitle = "Open a box"\nplatforms = ["uav"]\n')
CARD_ERRORS = [
    "tasks/cards.toml [ghost]: no task tasks/<platform>/ghost/ on the tree",
    "tasks/cards.toml [ghost]: unknown key 'stage' (a card has platforms, stages, summary, title)",
    "tasks/cards.toml [ghost]: title starts with a capital letter or a digit (sentence case)",
    "tasks/cards.toml [ghost]: title ends without a period",
    "tasks/cards.toml [ghost]: summary is one sentence: a capital letter first, a period last",
    "tasks/cards.toml [ghost]: platform 'rover' is not a key of tasks/platforms.json",
    ("tasks/cards.toml [ghost]: platforms holds exactly one platform, not 2 (a task is filed under one platform, its "
     "folder's)"),
    ("tasks/cards.toml [ghost]: stages holds exactly one stage, not 0 (a task is filed under the last stage of the "
     "workflow that its score depends on)"),
    "tasks/cards.toml [crate]: missing 'stages'",
    "tasks/cards.toml [crate]: the platform is the folder's, 'arm', not 'uav'",
    "tasks/cards.toml [crate]: the same title as [box]",
]
CARD_WARNINGS = ["tasks/uav/drone/ has no card in tasks/cards.toml"]


@pytest.mark.parametrize("held_out", [None, "", _table(), _table(credits=None)])
def test_the_card_checks_are_unchanged_beside_the_held_out_cards(tmp_path, capsys, monkeypatch, held_out):
    """No held-out file, one without a table and one with a good card leave the result and the output as they were;
    a held-out card's errors follow the cards' own."""
    root = _tree(tmp_path, {"box": "arm", "crate": "arm", "drone": "uav"}, BROKEN_CARDS)
    if held_out is not None:
        _held_out(root, held_out)
    more = [WHERE + "missing 'credits'"] if held_out == _table(credits=None) else []
    assert tc.check(root) == (CARD_ERRORS + more, CARD_WARNINGS)
    assert tc.check(root, strict=True) == (CARD_ERRORS + CARD_WARNINGS + more, [])
    cards = tc.load_cards(root)
    assert [e for slug in cards for e in tc.card_problems(slug, cards[slug], tc.tasks_on_tree(root),
                                                          tc.platform_keys(root))] == CARD_ERRORS[:-1]
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    assert tc.main(["--root", str(root), "check"]) == 1
    assert capsys.readouterr().out == "".join(
        [f"warning: {w}\n" for w in CARD_WARNINGS] + [f"error: {e}\n" for e in CARD_ERRORS + more]
        + [f"task cards: {len(CARD_ERRORS + more)} error(s), 1 warning(s)\n"])


def test_a_card_file_that_does_not_parse_is_reported_as_before(tmp_path):
    root = _tree(tmp_path, {"box": "arm"}, "[box\n")
    errors, warnings = tc.check(root)
    assert len(errors) == 1 and errors[0].startswith("tasks/cards.toml does not parse: ") and warnings == []
    _held_out(root, _table(stages=None))
    errors, warnings = tc.check(root)
    assert len(errors) == 2 and errors[0].startswith("tasks/cards.toml does not parse: ") and warnings == []
    assert errors[1] == WHERE + "missing 'stages'"


def test_a_held_out_card_and_a_card_may_share_a_title(tmp_path):
    """On a checkout of an overlay (docs/unreleased-tasks.md, section 4) a task's card stands beside its held-out
    card, and there the task's folder is on the tree for the title to be held against."""
    cards = GOOD + '\n[fault_docking]\ntitle = "Dock a spacecraft with faulty thrusters"\nplatforms = ["space"]\n' \
                   'stages = ["control"]\n'
    root = _held_out(_tree(tmp_path, {"box": "arm", "fault_docking": "space"}, cards), _table())
    assert tc.check(root, strict=True) == ([], [])
    _held_out(root, _table(title='"Fault docking"'))
    assert tc.check(root, strict=True) == (
        [WHERE + "title is the name of a task folder, 'fault_docking' (a held-out card never names a folder)"], [])
