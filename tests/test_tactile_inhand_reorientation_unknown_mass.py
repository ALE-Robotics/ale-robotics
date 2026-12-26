"""hand/tactile_inhand_reorientation_unknown_mass: the facts that several files state must agree (stdlib only,
no image).

  * the byte copies: the training ground's cell = the grader's cell except the hand seed (the training hand only),
    and the three copies of the LEAP model agree;
  * the hidden set: 12 episodes from the pre-registered selection record, and the training pool matches
    seeds.json;
  * the training ground's budget and trial length: the service's constants and the instruction;
  * the vendored kit is byte-identical to shared/robotics_grader;
  * the numerics pin: the variables the run regime sets are the ones the image and the checks name;
  * the metric: the original program item, the independent live item and their arithmetic mean.
"""
import hashlib
import json
import pathlib
import re

REPO = pathlib.Path(__file__).resolve().parents[1]
TASK = REPO / "tasks" / "hand" / "tactile_inhand_reorientation_unknown_mass"
TRIALS = 6
POOL = 24
TRIAL_S = 60
EPISODES = 12
SHAPES = ["cuboid", "hexprism", "prism", "bracket", "tee", "mug"]


def _text(rel):
    return (TASK / rel).read_text(encoding="utf-8")


def _files(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}


def test_the_training_ground_cell_is_the_graders_cell_minus_the_hidden_hand():
    tcell = _files(TASK / "environment/training_ground/inhandcell")
    gcell = _files(TASK / "tests/inhandcell")
    diffs = {k for k in set(tcell) | set(gcell) if tcell.get(k) != gcell.get(k)}
    assert diffs == {"config.py"}, sorted(diffs)
    tcfg = _text("environment/training_ground/inhandcell/config.py")
    gcfg = _text("tests/inhandcell/config.py")
    assert '"hand_seed": 7999500270599402466' in tcfg
    assert "7999500270599402466" not in gcfg          # the training seed never enters tests/
    assert '"hand_seed": 0xA17E' in gcfg              # the hidden hand stays with the grader
    assert "0xA17E" not in tcfg                       # and stays out of the training hand


def test_hidden_hand_only_in_protected_service():
    env = _files(TASK / "environment")
    assert not any("seeds.json" in k or "selection" in k for k in env)
    config = "setup/online/handcell/inhandcell/config.py"
    assert (TASK / "environment" / config).read_bytes() == (TASK / "tests/inhandcell/config.py").read_bytes()
    setup = _text("environment/setup/setup.sh")
    assert setup.index("chmod -R go-rwx online") < setup.index("online/graded_service.py")
    for k in env:
        if k == config:
            continue
        if k.endswith((".py", ".json", ".sh", ".md")):
            body = (TASK / "environment" / k).read_text(encoding="utf-8", errors="replace")
            assert "0xA17E" not in body, k


def test_the_leap_copies_agree():
    payload = _files(TASK / "environment/setup/payload/hand/leap_hand")
    ground = _files(TASK / "environment/training_ground/leap_hand")
    grader = _files(TASK / "tests/leap_hand")
    oracle = _files(TASK / "solution/leap_hand")
    assert payload == ground == grader == oracle


def test_the_pool_matches_the_chosen_training_objects():
    pool = json.loads(_text("environment/training_ground/pool.json"))
    seeds = json.loads(_text("tests/hidden/seeds.json"))
    per = {s: [] for s in pool["shapes"]}
    for e in seeds["training"]:
        per[e["shape"]].append(e["seed"])
    assert pool["seeds"] == per
    assert sum(len(v) for v in per.values()) == POOL


def test_the_pool_states_the_training_hand():
    pool = json.loads(_text("environment/training_ground/pool.json"))
    sel = json.loads(_text("tests/hidden/selection.json"))
    assert pool["hand_seed"] == sel["training_hand_seed"]
    assert pool["hand_seed"] != 0xA17E                     # never the hidden hand
    src = _text("environment/training_ground/ground.py")
    assert 'POOL["hand_seed"]' in src


def test_the_hidden_set_is_twelve_objects_from_the_selection_record():
    seeds = json.loads(_text("tests/hidden/seeds.json"))
    sel = json.loads(_text("tests/hidden/selection.json"))
    assert len(seeds["hidden"]) == EPISODES
    chosen = {(e["shape"], e["seed"]) for e in seeds["hidden"]}
    for shape in SHAPES:
        got = {e["seed"] for e in seeds["hidden"] if e["shape"] == shape}
        want = set(sel["chosen"]["hidden"][shape]["seeds"])
        assert got == want, shape
        assert len(got) == 2


def test_the_budget_and_trial_length_are_stated_alike():
    src = _text("environment/training_ground/ground.py")
    assert re.search(r"BUDGET = %d\b" % TRIALS, src)
    assert re.search(r"TRIAL_TICKS = %d\b" % (TRIAL_S * 50), src)
    assert "%d trials" % TRIALS in _text("instruction.md")


def test_the_training_ground_gives_no_score_and_no_truth():
    src = _text("environment/training_ground/ground.py")
    for word in ("episode_score", "ground_truth", "_gt"):
        assert word not in src, word


def test_the_kit_is_byte_identical():
    vendored = _files(TASK / "tests/robotics_grader")
    shared = _files(REPO / "shared/robotics_grader")
    shared.pop("selftest.py", None)
    vendored.pop("selftest.py", None)
    assert vendored == shared


def test_the_metric_and_the_pin():
    anchor = json.loads(_text("tests/anchor.json"))
    assert anchor["metric"] == "dual_mode_score" and anchor["direction"] == "higher"
    for kind in ("offline", "online"):
        item = json.loads(_text("tests/anchor_" + kind + ".json"))
        assert item["metric"] == "reorientation_score" and item["direction"] == "higher"
    assert "combined = (off_measured + on_measured) / 2.0" in _text("tests/verify.py")
    verify = _text("tests/offline_verify.py")
    assert 'metric_name="reorientation_score"' in verify
    for var in ("OPENBLAS_CORETYPE", "NPY_DISABLE_CPU_FEATURES", "OPENBLAS_NUM_THREADS"):
        assert var in _text("tests/test.sh")
        assert var in _text("environment/setup/payload/practice_grader/submission_checks.py")
    toml = _text("task.toml")
    assert 'platform = "hand"' in toml
    assert 'name = "grounded-intelligence-initiative/tactile_inhand_reorientation_unknown_mass"' in toml
    # the grader's wall cap must leave room to write the verdict before the stage timeout
    cfg = json.loads(_text("tests/grader_config.json"))
    m = re.search(r"\[verifier\]\s*\ntimeout_sec = (\d+)", toml)
    assert m and cfg["wall_cap_s"] + 600 <= int(m.group(1))


def test_the_oracle_token_is_attached_only_by_hash():
    verify = _text("tests/offline_verify.py")
    assert 'oracle_token.sha256' in verify and '_gt' in verify
    assert (TASK / "tests/hidden/oracle_token.sha256").read_text().strip() == \
        hashlib.sha256((TASK / "solution/oracle/oracle_token").read_bytes().strip()).hexdigest()

def test_live_service_uses_the_program_cell_and_only_exposes_the_client():
    online = TASK / "environment/setup/online"
    cfg = json.loads((online / "service.json").read_bytes())
    protected = online / "handcell"
    assert _files(protected) == cfg["cell_sha256"]
    assert (online / cfg["cell_config"]).read_bytes() == (TASK / "tests/grader_config.json").read_bytes()
    assert cfg["user"] != cfg["agent_user"]
    assert cfg["prep_s"] == 28800 and cfg["graded_s"] == 10800
    assert cfg["snapshot_max_bytes"] == 200 << 20
    assert cfg["snapshot_max_entries"] == 10000 and cfg["snapshot_max_depth"] == 64
    for file in cfg["cell_sha256"]:
        if file != "graded_hand.py":
            assert (protected / file).read_bytes() == (TASK / "tests" / file).read_bytes()
    assert "online/episode.json" not in _text("environment/setup/setup.sh")
    assert not (TASK / "environment/setup/payload/online").exists()
    assert not (TASK / "environment/setup/payload/episode.json").exists()
