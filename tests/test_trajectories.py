"""scripts/trajectories.py: inventory, curate, export, scan and upload on a synthetic runs directory.

The episodes here are written by hand in the engine's record shapes (vendor/ale/docs/specs/trace.md): lock.json,
result.json, verification.json, an ATIF trajectory.json with a picture in blobs/, the transport and execution traces,
and a run-level resources.jsonl from the sampler. No engine, docker or network is needed; rclone is replaced by a fake.

Scores are as measured. Most episodes here carry the verdict a grader gave while the graders' kit scored against the
task's reference solution (`kit_verdict`: ratio = clamp(measured / anchor, 0, 1.5), reward = clamp(ratio / full_at,
0, 1)): runs made then are still exported, and the script converts them when it selects and when it writes a log.
The kit's verdict is now the measured value itself; the tests at the end of the score section make their verdicts
with the kit as it is (shared/robotics_grader) and hold the script to leaving them as they are.
"""

from __future__ import annotations

import csv
import datetime
import gzip
import hashlib
import importlib.util
import json
import re
import struct
import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("trajectories", ROOT / "scripts" / "trajectories.py")
TR = importlib.util.module_from_spec(_SPEC)
sys.modules["trajectories"] = TR
_SPEC.loader.exec_module(TR)  # type: ignore[union-attr]

T0 = datetime.datetime(2026, 11, 1, 10, 0, 0, tzinfo=datetime.timezone.utc)
# Token-shaped strings are assembled at run time so this file never holds one.
FAKE_ANTHROPIC = "sk-" + "ant-" + "api03-" + "x" * 32
FAKE_AWS_ID = "AKIA" + "Q" * 16


def ts(seconds: float) -> str:
    return (T0 + datetime.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def png(w: int = 4, h: int = 3) -> bytes:
    raw = b"".join(b"\x00" + b"\x10\x20\x30" * w for _ in range(h))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


#: The demo task's record of its reference solution: it measured 0.8, and its review allowed 0.9 of that.
ANCHOR = {"metric": "demo_metric", "direction": "higher", "value": 0.8, "full_at": 0.9}


def make_repo(tmp: Path, task: str = "demo_task", anchor: dict | None = None) -> Path:
    """A checkout with one task: tests/anchor.json, task.toml and a payload whose module names the task's tools."""
    folder = tmp / "repo" / "tasks" / "arm" / task
    (folder / "tests").mkdir(parents=True)
    (folder / "environment" / "setup" / "payload").mkdir(parents=True)
    (folder / "environment" / "setup" / "payload" / "sim_client.py").write_text("# the task's simulator client\n")
    (folder / "task.toml").write_text(f'[task]\nname = "grounded-intelligence-initiative/{task}"\n\n'
                                      "[agent]\ntimeout_sec = 3600\n\n[verifier]\ntimeout_sec = 1200\n")
    (folder / "tests" / "anchor.json").write_text(json.dumps(ANCHOR if anchor is None else anchor))
    return tmp / "repo"


def kit_verdict(measured: float, anchor: dict | None = None, gate: bool = True) -> tuple[float, dict]:
    """(reward, metrics) as a grader reports them while it scores against the reference: the ratio to the anchor,
    capped, saturating at full_at. A failed gate zeroes the ratio and the reward and keeps the measured value."""
    anchor = ANCHOR if anchor is None else anchor
    ratio = max(0.0, min(measured / anchor["value"], 1.5)) if gate else 0.0
    return max(0.0, min(ratio / anchor["full_at"], 1.0)), {"ratio": ratio, "anchor_recorded": 1.0,
                                                           anchor["metric"]: measured}


def make_episode(runs: Path, run: str, episode: str, repo: Path | None = None, *, task: str = "demo_task",
                 harness: str = "claude-code", model: str = "claude-opus-5-5", effort: str = "high",
                 measured: float | None = 0.24, verdict: tuple[float, dict] | None = None,
                 anchor: dict | None = None, status: str = "completed", start: float = 0.0,
                 digest: str = "sha256:" + "1" * 64, validation: bool = False, samples: bool = True) -> Path:
    """One episode folder. Its verdict is `verdict` (reward, metrics) when given, else the grader kit's verdict of
    `measured` against `anchor` (default: 0.24 against the demo task's 0.8 / 0.9, so ratio 0.3 and reward 1/3);
    `measured=None` without a verdict is an episode the grader never scored."""
    ep = runs / run / episode
    (ep / "blobs" / "image").mkdir(parents=True)
    if validation:
        (runs / run / "validation.json").write_text("{}")
    picture = png()
    pic = "blobs/image/sha256-%s.png" % hashlib.sha256(picture).hexdigest()
    (ep / pic).write_bytes(picture)
    source = ({"kind": "local", "path": str(repo / "tasks" / "arm" / task)} if repo else
              {"kind": "git", "commit": "0" * 40, "path": f"tasks/arm/{task}"})
    lock = {"agent": {"harness": harness, "model": model, "family": "autonomous", "version": "2.1.227",
                      "settings": {"effort": effort}},
            "framework": {"commit": "1" * 40, "version": "0.1.1"},
            "task": {"name": f"grounded-intelligence-initiative/{task}", "content_digest": digest, "source": source},
            "resources": {"effective": {"cpus": 2, "memory_mb": 4096, "network_mode": "block"},
                          "requested": {"gpus": 0}}}
    result = {"status": status, "started_at": ts(start), "finished_at": ts(start + 900), "failure": None,
              "phases": [{"phase": "agent", "outcome": "succeeded", "started_at": ts(start + 5),
                          "finished_at": ts(start + 305), "duration_ms": 300000},
                         {"phase": "verify", "outcome": "succeeded", "started_at": ts(start + 306),
                          "finished_at": ts(start + 900), "duration_ms": 594000}]}
    if verdict is None and measured is not None:
        verdict = kit_verdict(measured, anchor)
    if verdict is not None:
        reward, metrics = verdict
        result["rewards"] = {"reward": TR.half_up(reward)}                # the engine keeps two decimals
        (ep / "verification.json").write_text(json.dumps(
            {"reward": TR.half_up(reward), "metrics": dict(metrics, reward_exact=reward),
             "diagnostic": "demo diagnostic"}))
    trajectory = {
        "schema_version": "ATIF-v1.8", "session_id": "session-1", "trajectory_id": "trajectory-1",
        "agent": {"name": harness, "version": "2.1.227", "model_name": model},
        "steps": [
            {"step_id": 1, "source": "user", "message": "Build the demo submission."},
            {"step_id": 2, "source": "agent", "message": "Stepping the simulator, then a look.", "timestamp": ts(start + 15),
             "extra": {"ale": {"transport_call_ids": ["call_1"]}},
             "tool_calls": [
                 {"tool_call_id": "tc1", "function_name": "Bash",
                  "arguments": {"command": "python3 sim_client.py --step", "description": "Step the simulator"}},
                 {"tool_call_id": "tc2", "function_name": "Read", "arguments": {"file_path": "/home/user/cam.png"}}],
             "observation": {"results": [
                 {"source_call_id": "tc1", "content": "stepped"},
                 {"source_call_id": "tc2", "content": [{"type": "image",
                                                        "source": {"media_type": "image/png", "path": pic}}]}]}},
            {"step_id": 3, "source": "agent", "message": "Done.", "timestamp": ts(start + 25),
             "extra": {"ale": {"transport_call_ids": ["call_2"]}}},
        ]}
    calls = [
        {"kind": "call", "call_id": "call_1", "model": model, "input_tokens": 1_000_000, "cache_read_tokens": 600_000,
         "cache_write_tokens": 300_000, "output_tokens": 50_000, "timestamp": ts(start + 14), "latency_ms": 1000,
         "disposition": "forwarded", "purpose": "agent", "stop_reason": "tool_use"},
        {"kind": "call", "call_id": "call_2", "model": model, "input_tokens": 2_000_000, "cache_read_tokens": 1_900_000,
         "cache_write_tokens": 50_000, "output_tokens": 10_000, "timestamp": ts(start + 24), "latency_ms": 500,
         "disposition": "forwarded", "purpose": "agent", "stop_reason": "end_turn"},
    ]
    execution = [{"kind": "command_finished", "phase": "verify", "stderr": {"inline": "grader: 24 missions scored"}}]
    (ep / "lock.json").write_text(json.dumps(lock))
    (ep / "result.json").write_text(json.dumps(result))
    (ep / "trajectory.json").write_text(json.dumps(trajectory))
    (ep / "trace.transport.jsonl").write_text("".join(json.dumps(c) + "\n" for c in calls))
    (ep / "trace.execution.jsonl").write_text("".join(json.dumps(e) + "\n" for e in execution))
    if samples:
        row = {"episode": episode, "t": 0, "containers": [{"mem_bytes": 2_000_000_000, "pids": 12, "rw_bytes": 10**8}],
               "gpu_mem_bytes": 0}
        with open(runs / run / "resources.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")
    return ep


def inventory(runs: Path) -> list[dict]:
    return list(TR.inventory_rows(runs))


def test_inventory_lists_model_episodes_only(tmp_path):
    runs = tmp_path / "runs"
    make_episode(runs, "opus-r1", "demo_task-aaaa0001")
    make_episode(runs, "validate-1234abcd", "demo_task-oracle-bbbb0002", harness="oracle", model="", validation=True)
    make_episode(runs, "oracle-r1", "demo_task-cccc0003", harness="oracle", model="claude-opus-4-8")
    rows = inventory(runs)
    assert [(r["run"], r["episode"]) for r in rows] == [("opus-r1", "demo_task-aaaa0001")]
    assert rows[0]["task"] == "grounded-intelligence-initiative/demo_task" and rows[0]["source_kind"] == "git"
    # the grader's verdict as the engine recorded it (curate and export score it as measured)
    assert (rows[0]["reward"], rows[0]["reward_exact"]) == (0.33, 0.3333333333333333)
    assert rows[0]["metrics"] == {"anchor_recorded": 1.0, "demo_metric": 0.24, "ratio": 0.3,
                                  "reward_exact": 0.3333333333333333}
    every = list(TR.inventory_rows(runs, include_all=True))
    assert {r["run"]: r.get("skip") for r in every} == {
        "opus-r1": None, "validate-1234abcd": "validation run", "oracle-r1": "the engine's oracle harness"}


def test_curate_keeps_the_latest_version_and_its_lowest_clean_score(tmp_path):
    repo, runs = make_repo(tmp_path), tmp_path / "runs"
    tasks = TR.Tasks(repo)
    old, new = "sha256:" + "a" * 64, "sha256:" + "b" * 64
    make_episode(runs, "r-old", "demo_task-00000001", repo, measured=0.04, start=0, digest=old)  # an earlier version
    make_episode(runs, "r-new", "demo_task-00000002", repo, measured=0.48, start=100, digest=new)
    make_episode(runs, "r-new", "demo_task-00000003", repo, measured=0.16, start=200, digest=new)
    make_episode(runs, "r-new", "demo_task-00000004", repo, measured=0.0, start=300, digest=new, status="env_error")
    # a second agent: its only scored episode was lost to infrastructure, the clean one has no score
    make_episode(runs, "f-new", "demo_task-00000005", repo, model="claude-fable-5-1", measured=0.0, start=400,
                 digest=new, status="env_error")
    make_episode(runs, "f-new", "demo_task-00000006", repo, model="claude-fable-5-1", measured=None, start=500,
                 digest=new)
    rows = TR.curate(inventory(runs), official={"demo_task"}, tasks=tasks)
    assert [(r["agent"], r["episode"], r["score"]) for r in rows] == [
        ("claude-code_claude-fable-5-1_effort-high", "demo_task-00000005", 0.0),
        ("claude-code_claude-opus-5-5_effort-high", "demo_task-00000003", 0.16)]   # as measured; the verdict was 0.22
    assert {r["scoring"] for r in rows} == {"as-measured"}
    assert rows[1]["folder"] == "demo_task/claude-code_claude-opus-5-5_effort-high/r-new__demo_task-00000003"
    assert [r["episode"] for r in TR.curate(inventory(runs), official={"demo_task"}, tasks=tasks,
                                            pick="highest")][1] == "demo_task-00000002"
    assert TR.curate(inventory(runs), official={"another_task"}, tasks=tasks) == []


def test_curate_compares_what_the_task_measured_not_the_verdicts(tmp_path):
    """Two runs above the reference both had the reward 1.0 while it was relative to the reference (0.74 and 0.96
    against an anchor of 0.8, full at 0.9). As measured they differ, and the lowest is the first one."""
    repo, runs = make_repo(tmp_path), tmp_path / "runs"
    make_episode(runs, "r1", "demo_task-00000001", repo, measured=0.74, start=0)
    make_episode(runs, "r1", "demo_task-00000002", repo, measured=0.96, start=100)
    rows = inventory(runs)
    assert [r["reward"] for r in rows] == [1.0, 1.0]
    kept = TR.curate(rows, official={"demo_task"}, tasks=TR.Tasks(repo))
    assert [(r["episode"], r["score"], r["scoring"]) for r in kept] == [("demo_task-00000001", 0.74, "as-measured")]
    kept = TR.curate(rows, official={"demo_task"}, tasks=TR.Tasks(repo), pick="highest")
    assert [(r["episode"], r["score"]) for r in kept] == [("demo_task-00000002", 0.96)]


def test_curate_gives_no_score_to_a_verdict_it_cannot_convert(tmp_path):
    repo, runs = make_repo(tmp_path), tmp_path / "runs"
    # 0.9 is neither the measured 0.5 nor its reference-relative value (0.69): the record does not agree with itself
    make_episode(runs, "r1", "demo_task-00000001", repo, verdict=(0.9, {"ratio": 0.81, "demo_metric": 0.5}), start=0)
    problems = []
    alone = TR.curate(inventory(runs), official={"demo_task"}, tasks=TR.Tasks(repo), problems=problems)
    assert [(r["episode"], r["score"]) for r in alone] == [("demo_task-00000001", "")]   # kept, without a score
    assert len(problems) == 1 and problems[0].startswith("r1/demo_task-00000001 (demo_task): ")
    assert "neither the measured value (0.5)" in problems[0]
    # an episode with a score comes first, whichever is asked for; the one that was passed over is named
    make_episode(runs, "r1", "demo_task-00000002", repo, measured=0.4, start=100)
    for pick in ("lowest", "highest"):
        problems = []
        kept = TR.curate(inventory(runs), official={"demo_task"}, tasks=TR.Tasks(repo), pick=pick, problems=problems)
        assert [(r["episode"], r["score"]) for r in kept] == [("demo_task-00000002", 0.4)]
        assert len(problems) == 1 and problems[0].startswith("r1/demo_task-00000001 (demo_task): ")
    # the latest episode is chosen without comparing scores: only the kept one is scored
    problems = []
    kept = TR.curate(inventory(runs), official={"demo_task"}, tasks=TR.Tasks(repo), pick="latest", problems=problems)
    assert ([(r["episode"], r["score"]) for r in kept], problems) == ([("demo_task-00000002", 0.4)], [])
    # a checkout without the task: its metric is unknown, so a reward on record cannot be read as a measurement
    (tmp_path / "empty").mkdir()
    problems = []
    make_episode(runs, "r2", "demo_task-00000003", model="claude-fable-5-1", measured=0.4, start=200)
    kept = TR.curate(inventory(runs), official={"demo_task"}, tasks=TR.Tasks(tmp_path / "empty"), problems=problems)
    assert ("demo_task-00000003", "") in [(r["episode"], r["score"]) for r in kept]
    assert any("tests/anchor.json of demo_task was not found" in p for p in problems)
    # an inventory of an earlier version of the script has no metrics in its rows: refused, not guessed
    earlier = [{k: v for k, v in r.items() if k not in ("metrics", "reward_exact", "source_kind")}
               for r in inventory(runs)]
    with pytest.raises(SystemExit, match="Run inventory again"):
        TR.curate(earlier, official={"demo_task"}, tasks=TR.Tasks(repo))


def test_curate_renames_excludes_and_regrades(tmp_path):
    repo, runs = make_repo(tmp_path, task="new_name"), tmp_path / "runs"
    ep = make_episode(runs, "r1", "gii.old_name-00000001", repo, task="old_name", measured=0.08, start=0)
    make_episode(runs, "r2", "gii.old_name-00000002", repo, task="old_name", measured=0.0, start=10)  # superseded
    reward, metrics = kit_verdict(0.81)                                   # the regrade: ratio 1.0125, reward 1.0
    (ep / "regrade_1").mkdir()
    (ep / "regrade_1" / "verification.json").write_text(json.dumps({"metrics": dict(metrics, reward_exact=reward)}))
    rows = TR.curate(inventory(runs), official={"new_name"}, rename={"old_name": "new_name"}, exclude={"r2"},
                     regrades={"r1": {"verification": "regrade_1/verification.json", "note": "grader fixed"}},
                     tasks=TR.Tasks(repo))
    assert len(rows) == 1
    row = rows[0]
    assert (row["task"], row["score"], row["regrade"]) == ("new_name", 0.81, "regrade_1/verification.json")
    assert row["folder"] == "new_name/claude-code_claude-opus-5-5_effort-high/r1__gii.new_name-00000001"
    assert row["episode"] == "gii.old_name-00000001"                      # the records stay as the engine wrote them
    assert row["notes"] == "grader fixed | measured under its earlier name old_name"
    # a `score` in the overrides beside a record that holds the reward changes nothing: the record is what counts
    problems = []
    given = TR.curate(inventory(runs), official={"new_name"}, rename={"old_name": "new_name"}, exclude={"r2"},
                      regrades={"r1": {"verification": "regrade_1/verification.json", "score": 1.0}},
                      tasks=TR.Tasks(repo), problems=problems)
    assert (given[0]["score"], problems) == (0.81, [])
    # without a record the `score` is the reward the regrade's grader reported, and a reward relative to the
    # reference is no score when nothing says what was measured
    given = TR.curate(inventory(runs), official={"new_name"}, rename={"old_name": "new_name"}, exclude={"r2"},
                      regrades={"r1": {"score": 0.5, "note": "no record kept"}}, tasks=TR.Tasks(repo),
                      problems=problems)
    assert given[0]["score"] == "" and "no measured value on record" in problems[0]


def test_curate_reads_a_regrades_reward_from_its_record(tmp_path):
    """A `score` in the overrides written to two decimals (0.33 for 1/3) is neither rule's value of the 0.24 the
    regrade measured. The record holds the unrounded reward, and that is the one curate converts, as export does."""
    repo, runs = make_repo(tmp_path), tmp_path / "runs"
    ep = make_episode(runs, "opus-r1", "gii.demo_task-00000001", repo, measured=0.08, start=0)   # the engine's: 0.11
    make_episode(runs, "opus-r2", "gii.demo_task-00000002", repo, measured=0.5, start=100)
    reward, metrics = kit_verdict(0.24)                                   # the regrade: ratio 0.3, reward 1/3
    record = {"reward": 0.33, "metrics": dict(metrics, reward_exact=reward)}
    (ep / "regrade_1").mkdir()
    (ep / "regrade_1" / "verification.json").write_text(json.dumps(record))
    assert TR.record_reward(record) == reward == 1 / 3
    assert TR.record_reward({"reward": 0.33}) == 0.33 and TR.record_reward({"rewards": {"reward": 0.5}}) == 0.5
    assert TR.record_reward({"note": "scored by hand"}) is None
    for entry in ({"verification": "regrade_1/verification.json", "score": 0.33},
                  {"verification": "regrade_1/verification.json"}):
        problems = []
        kept = TR.curate(inventory(runs), official={"demo_task"}, tasks=TR.Tasks(repo), problems=problems,
                         regrades={"opus-r1": entry})
        assert ([(r["run"], r["score"]) for r in kept], problems) == ([("opus-r1", 0.24)], [])


def test_inventory_and_curate_from_the_command_line(tmp_path, capsys):
    repo, runs = make_repo(tmp_path), tmp_path / "runs"
    make_episode(runs, "r1", "demo_task-00000001", repo, measured=0.74)   # the verdict's reward: 1.0
    make_episode(runs, "r2", "demo_task-00000002", repo, model="claude-fable-5-1",
                 verdict=(0.9, {"ratio": 0.81, "demo_metric": 0.5}))      # a record that does not agree with itself
    inv, index = tmp_path / "inventory.jsonl", tmp_path / "index.csv"
    assert TR.main(["inventory", "--runs-dir", str(runs), "--out", str(inv)]) == 0
    curate = ["curate", str(inv), "--out", str(index), "--tasks-dir", str(repo / "tasks"), "--repo", str(repo)]
    assert TR.main(curate) == 1                                           # index.csv is written, and it is said
    out = capsys.readouterr().out
    assert "scores as measured" in out
    assert "no score, the verdict cannot be scored as measured: r2/demo_task-00000002 (demo_task)" in out
    assert "1 episode(s) could not be scored as measured" in out and "--accept-unconverted" in out
    with open(index, newline="") as f:
        rows = list(csv.DictReader(f))
    assert list(rows[0]) == TR.INDEX_FIELDS
    assert [(r["run"], r["score"], r["scoring"]) for r in rows] == [("r2", "", "as-measured"),
                                                                    ("r1", "0.74", "as-measured")]
    assert TR.main(curate + ["--accept-unconverted"]) == 0
    assert "no score, the verdict cannot be scored as measured" in capsys.readouterr().out
    assert TR.main(curate + ["--exclude-run", "r2"]) == 0
    assert "cannot be scored as measured" not in capsys.readouterr().out


def test_curate_does_not_pass_over_a_verdict_it_cannot_convert_in_silence(tmp_path, capsys):
    """The episode that cannot be scored would have been the lowest (it measured 0.5). The selection moves to the
    other one, so the exit status says that it was made without comparing every episode."""
    repo, runs = make_repo(tmp_path), tmp_path / "runs"
    make_episode(runs, "r1", "demo_task-00000001", repo, verdict=(0.9, {"ratio": 0.81, "demo_metric": 0.5}), start=0)
    make_episode(runs, "r2", "demo_task-00000002", repo, measured=0.72, start=100)
    inv, index = tmp_path / "inventory.jsonl", tmp_path / "index.csv"
    assert TR.main(["inventory", "--runs-dir", str(runs), "--out", str(inv)]) == 0
    curate = ["curate", str(inv), "--out", str(index), "--tasks-dir", str(repo / "tasks"), "--repo", str(repo)]

    def kept():
        with open(index, newline="") as f:
            return [(r["run"], r["score"]) for r in csv.DictReader(f)]

    assert TR.main(curate) == 1 and kept() == [("r2", "0.72")]
    out = capsys.readouterr().out
    assert "no score, the verdict cannot be scored as measured: r1/demo_task-00000001 (demo_task)" in out
    assert "the selection was made without comparing them" in out
    for extra in (["--accept-unconverted"], ["--exclude-run", "r1"], ["--pick", "latest"]):
        index.unlink()
        assert TR.main(curate + extra) == 0 and kept() == [("r2", "0.72")]


def setup_run(tmp_path: Path, task: str = "demo_task", **episode) -> tuple[Path, Path, Path]:
    """A checkout with `task`, a runs directory with one model episode of it (`episode`: make_episode's measured,
    verdict, anchor), and index.csv selecting it."""
    repo = make_repo(tmp_path, task, episode.get("anchor"))
    runs = tmp_path / "runs"
    make_episode(runs, "opus-r1", f"gii.{task}-abcd1234", repo, task=task, **episode)
    index = tmp_path / "index.csv"
    TR.write_index(index, TR.curate(inventory(runs), official=TR.official_tasks(repo / "tasks"), tasks=TR.Tasks(repo)))
    return repo, runs, index


def export_args(tmp_path: Path, *extra: str) -> list[str]:
    return ["export", "--runs-dir", str(tmp_path / "runs"), "--index", str(tmp_path / "index.csv"),
            "--archive", str(tmp_path / "archive"), "--repo", str(tmp_path / "repo"), *extra]


def adds_up(doc: dict) -> None:
    """A log scored as measured can be checked on its own: its three places agree, and the rule gives its score
    again from what the score block records (the verdict it kept, else its own reward; the measured value; the
    task's reference record)."""
    sc, block = doc["score"], doc["reward"]
    assert list(sc)[:4] == ["reward", "reward_exact", "scoring", "how"] and sc["scoring"] == "as-measured"
    assert 0.0 <= sc["reward_exact"] <= 1.0 and sc["reward"] == TR.half_up(sc["reward_exact"])
    assert (block["reward"], block["reward_exact"]) == (sc["reward"], sc["reward_exact"])
    success = int(sc["reward"] >= 1.0)
    assert doc["success"] == block["success"] == success and doc["state"] == ("success" if success else "failed")
    assert sc["rule"].startswith(TR.SCORE_RULE)
    before = sc.get("reference_relative")
    if before is not None:                                                # nothing of when or by what it was made
        assert list(before) == ["reward", "reward_exact", "success", "ratio", "rule"]
        assert list(sc)[list(sc).index("rule") + 1] == "reference_relative"
    recorded = before["reward_exact"] if before else sc["reward_exact"]
    assert TR.as_measured(recorded, sc["measured"], sc["anchor_record"], doc["task"]) == (sc["reward_exact"], sc["how"])


def export(tmp_path: Path, *extra: str, task: str = "demo_task", **episode) -> tuple[Path, Path, dict]:
    """Export the one selected episode; every log that has a reward is checked to add up."""
    if not (tmp_path / "index.csv").exists():
        setup_run(tmp_path, task, **episode)
    archive = tmp_path / "archive"
    assert TR.main(export_args(tmp_path, *extra)) == 0
    folder = archive / task / "claude-code_claude-opus-5-5_effort-high" / f"opus-r1__gii.{task}-abcd1234"
    doc = json.loads((folder / "run.json").read_text())
    if doc["score"]["reward"] is not None:
        adds_up(doc)
    return archive, folder, doc


def test_export_writes_the_record_and_the_index(tmp_path):
    archive, folder, doc = export(tmp_path)
    assert (doc["format"], doc["slug"], doc["task"], doc["bench"]) == (3, "demo_task--abcd1234", "demo_task", "arm")
    assert (doc["run"], doc["agent"], doc["model"], doc["effort"], doc["mode"]) == (
        "claude_code-opus_5_5-high", "claude-code", "claude-opus-5-5", "high", "autonomous")
    assert (doc["state"], doc["success"], doc["ended_by"], doc["wall_s"]) == ("failed", 0, None, 300)
    assert doc["task_text"] == "Build the demo submission."
    # tokens: input counts cache reads and writes; list price per token type
    tok = doc["tokens"]
    assert (tok["in"], tok["cached"], tok["out"], tok["cache_write"], tok["uncached_in"]) == (
        3_000_000, 2_500_000, 60_000, 350_000, 150_000)
    assert tok["usd"] == 4.05 and tok["calls"] == 2 and tok["unlinked_calls"] == 0 and tok["unpriced_calls"] == 0
    # the per-step digest: one step per model call; the task's own tools are "robot", a picture read is "look"
    steps = doc["steps"]
    assert [s["id"] for s in steps] == [2, 3] and [s["t"] for s in steps] == [10.0, 20.0]
    assert [c["kind"] for c in steps[0]["calls"]] == ["robot", "look"]
    assert steps[0]["calls"][0]["label"] == "Step the simulator" and steps[0]["calls"][0]["exit"] == 0
    assert steps[0]["say"] == "Stepping the simulator, then a look." and steps[0]["tok"]["usd"] == 3.02
    picture = png()
    assert steps[0]["out"]["pics"] == [[0, len(picture), "image/png"]]
    assert (folder / "steps.bin").read_bytes() == picture
    assert doc["pictures"][0]["w"] == 4 and doc["pictures"][0]["h"] == 3 and doc["pictures"][0]["steps"] == [2]
    assert doc["digest"]["robot_rule"] == r"\b(?:sim_client)\b"          # from the task's payload
    # score: as measured (0.24); the reference's record and the verdict as the grader gave it (0.33) beside it
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], sc["scoring"], sc["how"], sc["rule"]) == (
        0.24, 0.24, "as-measured", "measured", TR.SCORE_RULE)
    assert (sc["metric"], sc["measured"], sc["anchor"], sc["full_at"], sc["ratio"]) == ("demo_metric", 0.24, 0.8, 0.9, 0.3)
    assert sc["reference_relative"]["reward"] == 0.33 and sc["anchor_record"] == ANCHOR
    assert (doc["reward"]["reward"], doc["reward"]["reward_exact"], doc["reward"]["success"]) == (0.24, 0.24, 0)
    assert sc["grader_log_tail"] == "grader: 24 missions scored" and sc["diagnostic"] == "demo diagnostic"
    assert doc["reward"]["peak_memory_gb"] == 2.0 and doc["reward"]["resource_monitor_missing"] == 0
    assert doc["resources"]["limits"]["agent_timeout_s"] == 3600 and doc["resources"]["limits"]["verify_timeout_s"] == 1200
    assert doc["provenance"]["task"]["content_digest"] == "sha256:" + "1" * 64
    # the files: the episode as written, the trajectory as JSON lines, a poster
    for name in ("lock.json", "result.json", "trajectory.json", "trace.transport.jsonl", "resources.jsonl"):
        assert (folder / name).is_file(), name
    lines = gzip.decompress((folder / "trajectory.jsonl.gz").read_bytes()).decode().splitlines()
    assert len(lines) == 1 + 3 and "atif_header" in json.loads(lines[0])
    assert doc["poster"] in ("poster.jpg", "poster.png") and (folder / doc["poster"]).is_file()
    # the root index
    top = json.loads((archive / "index.json").read_text())
    assert (top["v"], top["total"], top["suites"], top["shards"]) == (3, 1, {"arm": 1}, {"arm": "index/arm.json"})
    shard = json.loads((archive / "index" / "arm.json").read_text())
    assert shard["runs"][0]["folder"] == folder.relative_to(archive).as_posix() and shard["runs"][0]["usd"] == 4.05
    assert shard["runs"][0]["reward"] == 0.24 and list(shard["runs"][0])[-1] == "scoring"
    assert (archive / "index.csv").is_file()


def test_export_again_and_derived_only_leave_one_consistent_folder(tmp_path):
    archive, folder, first = export(tmp_path)
    _, _, second = export(tmp_path, "--derived-only")
    assert second["steps"] == first["steps"] and second["tokens"] == first["tokens"]
    assert second["score"] == first["score"] and second["reward"] == first["reward"]
    assert (folder / "lock.json").is_file()                              # derived-only left the records alone


# ------------------------------------------------------------------------------------------------ scores as measured
HOW_GRASP = "ap_gain / (100 - baseline_mean_ap)"
#: Six real verdicts: (task, the reward on record, the measured value, the task's anchor) and, as measured,
#: (score, which branch of the rule, reward, success).
REAL = [
    # above the reference: the reference-relative reward was saturated at 1.0
    (("dexhand_shape_sorter_all_pieces", 1.0, 0.6818181818181819,
      {"metric": "fraction_pieces_passed", "direction": "higher", "value": 0.5909090909090908, "full_at": 0.85}),
     (0.6818181818181819, "measured", 0.68, 0)),
    # the metric is a gain in average-precision points, not a fraction
    (("novel_object_6dof_grasp_detection", 0.46000194810492795, 29.064506407974722,
      {"metric": "ap_gain", "direction": "higher", "value": 64.4729, "full_at": 0.98,
       "baseline_mean_ap": 7.866108398398201}),
     (0.31545944605979737, HOW_GRASP, 0.32, 0)),
    # a zero with a measured value (a failed gate): it stays 0
    (("driving_safety_supervisor", 0.0, 0.26537509675,
      {"metric": "safety_drive_score", "direction": "higher", "value": 0.8971378275677083, "full_at": 0.955}),
     (0.0, "zero", 0.0, 0)),
    # no measured value on record and nothing to divide by: the grader's reward is the measurement
    (("freeflyer_estimator_and_controller_from_docs", 0.43908627538301365, None,
      {"metric": "acceptance_score", "direction": "higher", "value": 1.0, "full_at": 1.0}),
     (0.43908627538301365, "recorded", 0.44, 0)),
    # already the measured value, although the task's full_at is 0.98
    (("dual_arm_parcel_sorting_on_conveyor", 0.12708981930993316, 0.12708981930993316,
      {"metric": "facing_score", "direction": "higher", "value": 1.0, "full_at": 0.98}),
     (0.12708981930993316, "measured", 0.13, 0)),
    # 0.99995 is the reward 1.0 once rounded, so the run is a success
    (("humanoid_robot_description_from_calibration_records", 0.9999532332059256, 0.9999532332059256,
      {"metric": "description_score", "direction": "higher", "value": 1.0, "full_at": 1.0}),
     (0.9999532332059256, "measured", 1.0, 1)),
]


def test_the_rule_on_fixed_cases():
    ref = {"metric": "m", "direction": "higher", "value": 0.5909090909090908, "full_at": 0.85}
    one = {"metric": "m", "direction": "higher", "value": 1.0, "full_at": 1.0}
    grasp = {"metric": "ap_gain", "direction": "higher", "value": 64.47, "full_at": 0.98,
             "baseline_mean_ap": 7.866108398398201}
    before = 0.5 / 0.5909090909090908 / 0.85                             # what 0.5 read against that reference: 0.9955
    cases = [
        ((1.0, 0.6818181818181819, ref, "t"), (0.6818181818181819, "measured")),      # above the reference: was 1.0
        ((before, 0.5, ref, "t"), (0.5, "measured")),
        ((0.0, 0.2654, ref, "t"), (0.0, "zero")),                                      # a failed gate: stays 0
        ((0.0, None, ref, "t"), (0.0, "zero")),
        ((0.4391, None, one, "t"), (0.4391, "recorded")),                              # no metric, nothing to divide by
        ((0.4391, None, {}, "t"), (0.4391, "recorded")),
        ((0.1271, 0.1271, {**one, "full_at": 0.98}, "t"), (0.1271, "measured")),      # already absolute
        ((0.37, 0.37, one, "t"), (0.37, "measured")),
        ((0.6818181818181819, 0.6818181818181819, ref, "t"), (0.6818181818181819, "measured")),   # applied twice
        ((min(29.0645 / 64.47 / 0.98, 1.0), 29.0645, grasp, "novel_object_6dof_grasp_detection"),
         (29.0645 / (100 - 7.866108398398201), HOW_GRASP)),
        ((29.0645 / (100 - 7.866108398398201), 29.0645, grasp, "novel_object_6dof_grasp_detection"),
         (29.0645 / (100 - 7.866108398398201), HOW_GRASP)),
        # two rewards closer than 1e-6 are the same reward; so are a metric value and the end of [0, 1]
        ((0.5 + 5e-7, 0.5, ref, "t"), (0.5, "measured")),
        ((before - 5e-7, 0.5, ref, "t"), (0.5, "measured")),
        ((1.0, 1.0 + 5e-7, one, "t"), (1.0, "measured")),
    ]
    for args, want in cases:
        got = TR.as_measured(*args)
        assert abs(got[0] - want[0]) < 1e-12 and got[1] == want[1], (args[:2], got)
    for args in [(0.9, 0.5, ref, "t"),                                   # neither rule's value of 0.5
                 (0.5, None, ref, "t"),                                  # no measured value, a reference to divide by
                 (None, 0.5, ref, "t"),                                  # no reward
                 (0.5, 0.5, {**one, "direction": "lower"}, "t"),         # a lower-is-better value is no score
                 (0.7, 7.0, {**one, "value": 10.0}, "t"),                # a metric that is not a fraction: no clamp
                 (min(29.0645 / 64.47 / 0.98, 1.0), 29.0645, grasp, "another_task"),   # the grasp numbers elsewhere
                 (1.0, 1.2, one, "t"),                                   # above 1 by more than the tolerance
                 (1.0, 1.0 + 5e-6, one, "t"),
                 (0.5 + 1e-4, 0.5, ref, "t"),                            # 1e-4 away from the measured value ...
                 (before - 1e-4, 0.5, ref, "t"),                         # ... and from its reference-relative value
                 (0.5 + 5e-6, 0.5, ref, "t"),                            # the tolerance is 1e-6, not 1e-5
                 (before - 5e-6, 0.5, ref, "t"),
                 (0.3, 29.0645, {**grasp, "baseline_mean_ap": None}, "novel_object_6dof_grasp_detection")]:
        with pytest.raises(TR.CannotConvert):
            TR.as_measured(*args)
    with pytest.raises(TR.CannotConvert, match=r"the metric value on record \(7\.0\) is not in \[0, 1\]"):
        TR.as_measured(0.7, 7.0, {**one, "value": 10.0}, "t")
    # the earlier rule, which the conversion checks a record against
    assert TR.reference_relative(0.6818181818181819, ref) == 1.0 and TR.reference_relative(0.5, {}) is None
    assert TR.reference_relative(0.24, ANCHOR) == kit_verdict(0.24)[0]
    assert TR.half_up(0.125) == 0.13 and TR.half_up(0.995) == 1.0 and TR.half_up(0.9949) == 0.99
    assert TR.MARK == "as-measured" and TR.SCORE_TOL == 1e-6
    assert TR.SCORE_RULE == (
        "reward = the task's own measurement of the submission, a number in [0, 1], rounded half-up to two decimals; "
        "it is not divided by the reference solution's score; success = 1 when the reward is 1.0")


@pytest.mark.parametrize("case", REAL, ids=[c[0][0] for c in REAL])
def test_the_rule_on_real_verdicts(case):
    (task, recorded, measured, anchor), (score, how, reward, success) = case
    assert TR.as_measured(recorded, measured, anchor, task) == (score, how)
    # converting a second time changes nothing: the score is its own measured value
    again = TR.as_measured(score, measured, anchor, task)
    assert again == (score, how if recorded else "zero")
    metrics = {} if measured is None else {anchor["metric"]: measured}
    got = TR.score_as_measured(recorded, metrics, anchor, "tests/anchor.json", task)
    assert (got["reward_exact"], got["reward"], got["success"]) == (score, reward, success)


def test_score_as_measured_keeps_the_verdict_only_when_it_was_relative_to_the_reference():
    where = "tests/anchor.json"
    reward, metrics = kit_verdict(0.24)
    got = TR.score_as_measured(reward, metrics, ANCHOR, where, "demo_task")
    assert (got["reward"], got["reward_exact"], got["success"], got["measured"], got["ratio"]) == (0.24, 0.24, 0, 0.24, 0.3)
    assert (got["how"], got["rule"]) == ("measured", TR.SCORE_RULE)
    # what the verdict read under the earlier rule, and nothing about when or by what it was converted
    assert got["before"] == {"reward": 0.33, "reward_exact": reward, "success": 0, "ratio": 0.3,
                             "rule": TR.REFERENCE_RELATIVE_RULE}
    assert list(got["before"]) == ["reward", "reward_exact", "success", "ratio", "rule"]
    assert "full_at" in TR.REFERENCE_RELATIVE_RULE and "full_at" not in TR.SCORE_RULE
    # a verdict that is the measured value itself, from a grader that reports no ratio: nothing to keep
    got = TR.score_as_measured(0.24, {"demo_metric": 0.24}, ANCHOR, where, "demo_task")
    assert (got["reward"], got["how"], got["before"], got["ratio"]) == (0.24, "measured", None, 0.3)
    # the same verdict from a grader that still reports its ratio: kept, with the same reward
    got = TR.score_as_measured(0.24, {"demo_metric": 0.24, "ratio": 0.3}, ANCHOR, where, "demo_task")
    assert (got["reward"], got["how"], got["before"]["reward"]) == (0.24, "measured", 0.24)
    # a reward on record that is the measured value within the tolerance, but not the same number: it is kept
    got = TR.score_as_measured(0.24 + 1e-7, {"demo_metric": 0.24}, ANCHOR, where, "demo_task")
    assert (got["reward_exact"], got["before"]["reward_exact"], got["before"]["reward"]) == (0.24, 0.24 + 1e-7, 0.24)
    # the reward is rounded half-up, not to the nearest even digit: 0.125 is 0.13
    got = TR.score_as_measured(0.125, {"demo_metric": 0.125}, ANCHOR, where, "demo_task")
    assert (got["reward"], got["reward_exact"], round(0.125, 2)) == (0.13, 0.125, 0.12)
    # the grasp task's own case puts its sentence after the rule; its zero is a zero like any other
    (task, recorded, measured, anchor), _ = REAL[1]
    got = TR.score_as_measured(recorded, {"ap_gain": measured}, anchor, where, task)
    assert (got["how"], got["rule"]) == (HOW_GRASP, TR.SCORE_RULE + TR.SPECIAL[task]["rule"])
    assert got["rule"].endswith("; for this task the measurement is ap_gain / (100 - baseline_mean_ap), the gain in "
                                "mean average precision over the starter detector as a fraction of the largest "
                                "possible gain")
    got = TR.score_as_measured(0.0, {"ap_gain": 0.0, "ratio": 0.0}, anchor, where, task)
    assert (got["how"], got["rule"], got["before"]["reward"]) == ("zero", TR.SCORE_RULE, 0.0)
    # no verdict at all: no score under any rule, and nothing to convert
    got = TR.score_as_measured(None, {}, ANCHOR, where, "demo_task")
    assert (got["reward"], got["reward_exact"], got["success"], got["before"]) == (None, None, 0, None)
    # an anchor that was not found: only a zero can be told
    assert TR.score_as_measured(0.0, {}, {}, None, "demo_task")["reward"] == 0.0
    with pytest.raises(TR.CannotConvert, match="was not found"):
        TR.score_as_measured(0.5, {}, {}, None, "demo_task")
    with pytest.raises(TR.CannotConvert, match="holds no reward"):
        TR.score_as_measured("0.5", {}, ANCHOR, where, "demo_task")


def test_export_converts_a_reference_relative_verdict(tmp_path, monkeypatch):
    """A run above the reference had the reward 1.0; its log says what the task measured, and keeps the verdict."""
    monkeypatch.setattr(TR, "now_utc", lambda: "2026-12-02T10:00:00Z")
    anchor = REAL[0][0][3]
    archive, _, doc = export(tmp_path, task="dexhand_shape_sorter_all_pieces", anchor=anchor,
                             measured=0.6818181818181819)
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], sc["scoring"], sc["how"], sc["rule"]) == (
        0.68, 0.6818181818181819, "as-measured", "measured", TR.SCORE_RULE)
    assert (doc["state"], doc["success"]) == ("failed", 0)               # success follows the reward
    assert (doc["reward"]["reward"], doc["reward"]["reward_exact"], doc["reward"]["success"]) == (
        0.68, 0.6818181818181819, 0)
    # the grader's own metrics stay as it wrote them
    assert (doc["reward"]["ratio"], doc["reward"]["anchor_recorded"], doc["reward"]["fraction_pieces_passed"]) == (
        1.1538461538461542, 1.0, 0.6818181818181819)
    # the reference's record stays in the score block
    assert (sc["ratio"], sc["measured"], sc["anchor"], sc["full_at"], sc["cap"]) == (
        1.1538461538461542, 0.6818181818181819, 0.5909090909090908, 0.85, 1.5)
    assert sc["anchor_record"] == anchor and "tests/anchor.json" in sc["anchor_source"]
    assert sc["reference_relative"] == {
        "reward": 1.0, "reward_exact": 1.0, "success": 1, "ratio": 1.1538461538461542,
        "rule": TR.REFERENCE_RELATIVE_RULE}
    assert list(sc) == ["reward", "reward_exact", "scoring", "how", "ratio", "metric", "direction", "measured",
                        "anchor", "full_at", "cap", "anchor_source", "anchor_record", "rule", "reference_relative",
                        "diagnostic", "criteria", "grader_log_tail", "regrade", "engine"]
    # the index row: the reward as measured, the reference's record, and the mark as its last field
    row = json.loads((archive / "index" / "arm.json").read_text())["runs"][0]
    assert (row["reward"], row["success"], row["state"], row["scoring"]) == (0.68, 0, "failed", "as-measured")
    assert (row["ratio"], row["anchor"], row["full_at"]) == (1.1538, 0.5909090909090908, 0.85)
    assert list(row)[-1] == "scoring"
    top = json.loads((archive / "index.json").read_text())
    assert (top["v"], top["solved"]) == (3, {"arm": 0})
    with open(archive / "index.csv", newline="") as f:
        assert [(r["score"], r["scoring"]) for r in csv.DictReader(f)] == [("0.6818", "as-measured")]
    # the same episode exported on another day: the same score block, to the byte
    monkeypatch.setattr(TR, "now_utc", lambda: "2026-12-09T10:00:00Z")
    _, _, later = export(tmp_path, task="dexhand_shape_sorter_all_pieces")
    assert (doc["exported"]["at"], later["exported"]["at"]) == ("2026-12-02T10:00:00Z", "2026-12-09T10:00:00Z")
    assert json.dumps(later["score"]) == json.dumps(sc) and later["reward"] == doc["reward"]


def test_export_takes_success_from_the_reward(tmp_path):
    """0.99995 was no success while success meant ratio >= full_at; the reward is 1.0, so it is one."""
    (task, _, measured, anchor), _ = REAL[5]
    archive, _, doc = export(tmp_path, task=task, anchor=anchor, measured=measured)
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], doc["state"], doc["success"], doc["reward"]["success"]) == (
        1.0, 0.9999532332059256, "success", 1, 1)
    assert (sc["reference_relative"]["reward"], sc["reference_relative"]["success"]) == (1.0, 0)
    assert json.loads((archive / "index.json").read_text())["solved"] == {"arm": 1}


def test_export_of_a_verdict_that_is_already_the_measured_value(tmp_path):
    """A grader that reports the measured value as the reward, and no ratio: the log has the mark and the rule,
    and nothing to keep from before."""
    _, _, doc = export(tmp_path, verdict=(0.24, {"demo_metric": 0.24}))
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], sc["scoring"], sc["how"], sc["rule"]) == (
        0.24, 0.24, "as-measured", "measured", TR.SCORE_RULE)
    assert "reference_relative" not in sc and "ratio" not in doc["reward"]
    assert (sc["measured"], sc["ratio"], sc["anchor"], sc["full_at"]) == (0.24, 0.3, 0.8, 0.9)   # the reference's record
    assert (doc["state"], doc["success"]) == ("failed", 0)


def _kit():
    """The graders' kit as it is (shared/robotics_grader), under a module name of its own so that no other test's
    `robotics_grader` (a task's vendored copy) is touched."""
    name = "trajectories_test_kit"
    if name not in sys.modules:
        folder = ROOT / "shared" / "robotics_grader"
        spec = importlib.util.spec_from_file_location(name, folder / "__init__.py",
                                                      submodule_search_locations=[str(folder)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    return sys.modules[name]


def recorded_by_the_engine(verdict: dict, monkeypatch) -> tuple[float, dict]:
    """(reward, metrics) of a kit verdict as the engine records it: what the kit's `write_verdict` hands to the
    engine's `ale_verify.write` inside the verify stage (the exact reward as `reward_exact` among the metrics)."""
    written = []
    fake = type(sys)("ale_verify")
    fake.write = written.append
    monkeypatch.setitem(sys.modules, "ale_verify", fake)
    monkeypatch.delenv("ROBOTICS_GRADER_VERDICT_PATH", raising=False)
    monkeypatch.setenv("ALE_VERIFY_PYTHON", "python3")
    _kit().write_verdict(verdict)
    (result,) = written
    return result["reward"], {k: v for k, v in result["metrics"].items() if k != "reward_exact"}


#: The grasp task once its metric is the gain over the largest possible gain: what its reference measured then.
GRASP_FRACTION = {"metric": "ap_gain_fraction", "direction": "higher", "value": 64.4729 / (100 - 7.866108398398201),
                  "full_at": 0.98, "baseline_mean_ap": 7.866108398398201}
#: Verdicts the kit gives: (what is checked, the task's anchor, the kit call, its arguments) and, from the script,
#: (reward_exact, how, reward, success). In every one the reward on record is already what the task measured.
KIT_VERDICTS = [
    # a run above a reference below 1: the earlier kit gave 1.0 (REAL[0]); the kit's reward is what was measured
    (("above the reference", REAL[0][0][3], "ratio_rewards",
      {"measured": 0.6818181818181819, "anchor": 0.5909090909090908, "cap": 1.5, "full_at": 0.85,
       "metric_name": "fraction_pieces_passed", "extra": {"match_lock_ok": 1.0}}),
     (0.6818181818181819, "measured", 0.68, 0)),
    (("measured_rewards", ANCHOR, "measured_rewards", {"measured": 0.24, "metric_name": "demo_metric"}),
     (0.24, "measured", 0.24, 0)),
    (("a perfect run", ANCHOR, "measured_rewards", {"measured": 1.0, "metric_name": "demo_metric"}),
     (1.0, "measured", 1.0, 1)),
    # rounding at the end of [0, 1]: the kit clamps the reward and records the value as measured
    (("clamped at 1", ANCHOR, "measured_rewards", {"measured": 1.0 + 5e-7, "metric_name": "demo_metric"}),
     (1.0, "measured", 1.0, 1)),
    # a failed lock: the reward is 0 and the measured value stays on record
    (("a failed lock", ANCHOR, "measured_rewards",
      {"measured": 0.9, "metric_name": "demo_metric", "locks_ok": False, "extra": {"match_lock_ok": 0.0}}),
     (0.0, "zero", 0.0, 0)),
    (("no submission", ANCHOR, "zero_verdict", {"reason": "no submission", "anchored": True}),
     (0.0, "zero", 0.0, 0)),
    # a task whose reference is not recorded yet is scored like any other
    (("no recorded reference", dict(ANCHOR, value=None), "ratio_rewards",
      {"measured": 0.83, "anchor": None, "metric_name": "demo_metric", "full_at": 0.9}),
     (0.83, "measured", 0.83, 0)),
    # the grasp task's metric as a fraction: scored by the general case, without the case of its own
    (("the grasp task's fraction", GRASP_FRACTION, "measured_rewards",
      {"measured": 29.064506407974722 / (100 - 7.866108398398201), "metric_name": "ap_gain_fraction",
       "extra": {"mean_ap": 36.93061480637292, "ap_gain": 29.064506407974722}}),
     (0.31545944605979737, "measured", 0.32, 0)),
]


@pytest.mark.parametrize("case", KIT_VERDICTS, ids=[c[0][0] for c in KIT_VERDICTS])
def test_a_verdict_of_the_kit_is_scored_as_it_is(case, monkeypatch):
    """The graders' kit reports the measured value as the reward, and no `ratio`. Such a verdict goes through the
    rule unchanged: the same exact reward, by the case `measured` (or `zero`), and nothing kept from before."""
    (_, anchor, call, kwargs), (score, how, reward, success) = case
    verdict = getattr(_kit().scoring, call)(**kwargs)
    recorded, metrics = recorded_by_the_engine(verdict, monkeypatch)
    assert "ratio" not in metrics and metrics["anchor_recorded"] == (0.0 if anchor["value"] is None else 1.0)
    measured = metrics.get(anchor["metric"])
    task = "novel_object_6dof_grasp_detection" if anchor is GRASP_FRACTION else "demo_task"
    assert TR.as_measured(recorded, measured, anchor, task) == (recorded, how) == (score, how)
    got = TR.score_as_measured(recorded, metrics, anchor, "tests/anchor.json", task)
    assert (got["reward_exact"], got["how"], got["reward"], got["success"]) == (score, how, reward, success)
    assert got["before"] is None and got["rule"] == TR.SCORE_RULE     # also for the grasp task: no case of its own
    assert got["measured"] == measured


def test_export_of_a_verdict_of_the_kit(tmp_path, monkeypatch):
    """An episode graded by the kit as it is: the log's reward is the verdict's, it carries the mark and the rule,
    and no `reference_relative`; the kit's own metrics (`anchor_recorded`) are kept as written."""
    (_, anchor, call, kwargs), (score, how, reward, success) = KIT_VERDICTS[0]
    verdict = recorded_by_the_engine(getattr(_kit().scoring, call)(**kwargs), monkeypatch)
    archive, _, doc = export(tmp_path, task="dexhand_shape_sorter_all_pieces", anchor=anchor, verdict=verdict)
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], sc["scoring"], sc["how"], sc["rule"]) == (
        reward, score, "as-measured", how, TR.SCORE_RULE)
    assert "reference_relative" not in sc and "ratio" not in doc["reward"]
    assert (doc["reward"]["reward_exact"], doc["reward"]["anchor_recorded"], doc["reward"]["match_lock_ok"]) == (
        score, 1.0, 1.0)
    assert (doc["state"], doc["success"]) == ("failed", success)
    # the reference's record stays beside the score: what it measured, the review's tolerance, how the run compares
    assert (sc["measured"], sc["anchor"], sc["full_at"]) == (score, 0.5909090909090908, 0.85)
    assert sc["ratio"] == pytest.approx(0.6818181818181819 / 0.5909090909090908)
    row = json.loads((archive / "index" / "arm.json").read_text())["runs"][0]
    assert (row["reward"], row["success"], row["scoring"]) == (reward, success, "as-measured")
    # the same episode under the earlier kit read 1.0 and is converted to the same score
    earlier = TR.score_as_measured(*kit_verdict(0.6818181818181819, anchor), anchor, "tests/anchor.json", "t")
    assert (earlier["reward_exact"], earlier["before"]["reward"]) == (score, 1.0)


def test_export_rounds_the_reward_half_up(tmp_path):
    """0.125 is the reward 0.13 (the engine's rounding), where round() gives 0.12."""
    archive, _, doc = export(tmp_path, verdict=(0.125, {"demo_metric": 0.125}))
    assert (doc["score"]["reward"], doc["score"]["reward_exact"], doc["reward"]["reward"]) == (0.13, 0.125, 0.13)
    assert json.loads((archive / "index" / "arm.json").read_text())["runs"][0]["reward"] == 0.13


def test_export_of_an_episode_without_a_verdict(tmp_path):
    """The grader never scored it: no reward under any rule, no case of the rule that gave one, nothing to convert.
    Such a log carries no mark (the mark says how a reward was scored), and its row has no `scoring`."""
    archive, _, doc = export(tmp_path, measured=None)
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], sc.get("how"), sc["measured"], sc["ratio"]) == (
        None, None, None, None, None)
    assert sc["scoring"] is None and "scoring" not in TR.index_row(doc)
    assert "reference_relative" not in sc and (doc["state"], doc["success"]) == ("failed", 0)
    assert (doc["reward"]["reward"], doc["reward"]["reward_exact"], doc["reward"]["success"]) == (None, None, 0)
    row = json.loads((archive / "index" / "arm.json").read_text())["runs"][0]
    assert (row["reward"], row["success"]) == (None, 0)


def test_export_of_a_reward_without_a_measured_value(tmp_path):
    """The grader writes its reward itself and records no metric value; the task's reference record is 1.0 / 1.0."""
    (task, recorded, _, anchor), _ = REAL[3]
    _, _, doc = export(tmp_path, task=task, anchor=anchor, verdict=(recorded, {}))
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], sc["measured"], sc["ratio"]) == (0.44, 0.43908627538301365, None, None)
    assert (sc["scoring"], sc["how"]) == ("as-measured", "recorded") and "reference_relative" not in sc


def test_export_of_an_absolute_verdict_that_still_reports_a_ratio(tmp_path):
    """The reward on record is the measured value although the task's full_at is 0.98: unchanged. The grader's
    metrics carry `ratio`, so the log keeps the verdict."""
    (task, recorded, measured, anchor), _ = REAL[4]
    _, _, doc = export(tmp_path, task=task, anchor=anchor,
                       verdict=(recorded, {"ratio": recorded, "anchor_recorded": 1.0, "facing_score": measured}))
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], sc["how"]) == (0.13, 0.12708981930993316, "measured")
    assert sc["reference_relative"] == {"reward": 0.13, "reward_exact": 0.12708981930993316, "success": 0,
                                        "ratio": 0.12708981930993316, "rule": TR.REFERENCE_RELATIVE_RULE}


def test_export_keeps_a_zero_with_a_recorded_metric_value(tmp_path):
    """A failed gate: the grader measured 0.265 and gave 0. A zero is the grader's verdict and stays."""
    (task, _, measured, anchor), _ = REAL[2]
    _, _, doc = export(tmp_path, task=task, anchor=anchor, verdict=kit_verdict(measured, anchor, gate=False))
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], sc["measured"], sc["ratio"]) == (0.0, 0.0, 0.26537509675, 0.0)
    assert (doc["state"], doc["success"], doc["reward"]["reward"]) == ("failed", 0, 0.0)
    assert (sc["how"], sc["rule"]) == ("zero", TR.SCORE_RULE)
    assert sc["reference_relative"] == {"reward": 0.0, "reward_exact": 0.0, "success": 0, "ratio": 0.0,
                                        "rule": TR.REFERENCE_RELATIVE_RULE}


def test_export_of_the_grasp_task(tmp_path):
    """Its metric is a gain in average-precision points over the starter detector: as measured, the reward is the
    gain over the largest possible gain, not the gain over the reference's. The log's rule says so."""
    (task, recorded, measured, anchor), _ = REAL[1]
    assert kit_verdict(measured, anchor)[0] == recorded                  # the verdict the grader gave: 0.46
    archive, _, doc = export(tmp_path, task=task, anchor=anchor, measured=measured)
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], sc["measured"]) == (0.32, 0.31545944605979737, 29.064506407974722)
    assert sc["reward_exact"] == measured / (100 - anchor["baseline_mean_ap"])
    assert (sc["how"], sc["rule"]) == (HOW_GRASP, TR.SCORE_RULE + TR.SPECIAL[task]["rule"])
    assert sc["reference_relative"] == {
        "reward": 0.46, "reward_exact": 0.46000194810492795, "success": 0, "ratio": 0.45080190914282936,
        "rule": TR.REFERENCE_RELATIVE_RULE}
    assert json.loads((archive / "index" / "arm.json").read_text())["runs"][0]["reward"] == 0.32


def test_export_of_a_regrade_scores_the_regrade_and_keeps_both_verdicts(tmp_path):
    repo, runs = make_repo(tmp_path), tmp_path / "runs"
    ep = make_episode(runs, "opus-r1", "gii.demo_task-abcd1234", repo, measured=0.08)   # the engine's verdict: 0.11
    reward, metrics = kit_verdict(0.81)                                   # the regrade's: ratio 1.0125, reward 1.0
    (ep / "regrade_1").mkdir()
    (ep / "regrade_1" / "verification.json").write_text(json.dumps({"metrics": dict(metrics, reward_exact=reward)}))
    rows = TR.curate(inventory(runs), official={"demo_task"}, tasks=TR.Tasks(repo),
                     regrades={"opus-r1": {"verification": "regrade_1/verification.json", "note": "grader fixed"}})
    TR.write_index(tmp_path / "index.csv", rows)
    _, _, doc = export(tmp_path)
    sc = doc["score"]
    assert (rows[0]["score"], sc["reward"], sc["reward_exact"], sc["measured"]) == (0.81, 0.81, 0.81, 0.81)
    assert (sc["reference_relative"]["reward"], sc["reference_relative"]["success"]) == (1.0, 1)
    # the two verdicts as they were recorded, under the rule they were made under
    assert (sc["regrade"]["reward"], sc["regrade"]["metrics"]["ratio"], sc["engine"]["reward"]) == (1.0, 1.0125, 0.11)
    assert doc["reward"]["demo_metric"] == 0.81 and doc["notes"] == ["grader fixed"]


def test_export_fails_for_a_regrade_whose_reward_cannot_be_read(tmp_path, capsys):
    """A regrade is the verdict that counts. When no reward can be read for it, the export of the episode fails:
    the episode is not written as one the grader never scored, and not with the engine's verdict."""
    repo, runs = make_repo(tmp_path), tmp_path / "runs"
    ep = make_episode(runs, "opus-r1", "gii.demo_task-abcd1234", repo, measured=0.08)   # the engine's verdict: 0.11
    (ep / "regrade_1").mkdir()
    (ep / "regrade_1" / "verification.json").write_text(json.dumps({"note": "scored by hand"}))
    regrades = {"opus-r1": {"verification": "regrade_1/verification.json", "score": 0.5, "note": "grader fixed"}}
    problems = []
    rows = TR.curate(inventory(runs), official={"demo_task"}, tasks=TR.Tasks(repo), regrades=regrades,
                     problems=problems)
    assert (rows[0]["score"], rows[0]["regrade"]) == ("", "regrade_1/verification.json")
    assert "no measured value on record and the reference record is 0.8 / 0.9" in problems[0]
    TR.write_index(tmp_path / "index.csv", rows)
    assert TR.main(export_args(tmp_path)) == 1
    assert ("cannot be scored as measured: the regrade regrade_1/verification.json holds no reward"
            in capsys.readouterr().out)
    assert not list((tmp_path / "archive").glob("*/*/*/run.json"))
    # the record says what was measured, but not the reward its grader gave. curate has that reward from the
    # overrides; export has only the selection's score, which is as measured and is not that reward
    reward, metrics = kit_verdict(0.24)
    (ep / "regrade_1" / "verification.json").write_text(json.dumps({"metrics": metrics}))
    regrades["opus-r1"]["score"] = reward
    rows = TR.curate(inventory(runs), official={"demo_task"}, tasks=TR.Tasks(repo), regrades=regrades)
    assert rows[0]["score"] == 0.24
    TR.write_index(tmp_path / "index.csv", rows)
    assert TR.main(export_args(tmp_path)) == 1
    assert "records demo_metric = 0.24 but not the reward its grader gave" in capsys.readouterr().out
    assert not list((tmp_path / "archive").glob("*/*/*/run.json"))
    # with the reward in the record the log is written: the regrade's score, and both verdicts as recorded
    (ep / "regrade_1" / "verification.json").write_text(json.dumps({"metrics": dict(metrics, reward_exact=reward)}))
    _, _, doc = export(tmp_path)
    sc = doc["score"]
    assert (sc["reward"], sc["reference_relative"]["reward"], sc["regrade"]["reward"], sc["engine"]["reward"]) == (
        0.24, 0.33, reward, 0.11)


def test_export_of_a_regrade_given_by_its_score_alone(tmp_path):
    """The regrade's record holds neither a reward nor a metric value, and the task scores without a reference to
    divide by: the `score` given in the overrides is the measurement, and the selection carries it to the log."""
    one = {"metric": "demo_metric", "direction": "higher", "value": 1.0, "full_at": 1.0}
    repo, runs = make_repo(tmp_path, anchor=one), tmp_path / "runs"
    ep = make_episode(runs, "opus-r1", "gii.demo_task-abcd1234", repo, measured=0.2, anchor=one)
    (ep / "regrade_1").mkdir()
    (ep / "regrade_1" / "verification.json").write_text(json.dumps({"note": "scored by hand"}))
    rows = TR.curate(inventory(runs), official={"demo_task"}, tasks=TR.Tasks(repo),
                     regrades={"opus-r1": {"verification": "regrade_1/verification.json", "score": 0.5}})
    assert rows[0]["score"] == 0.5
    TR.write_index(tmp_path / "index.csv", rows)
    _, _, doc = export(tmp_path)
    sc = doc["score"]
    assert (sc["reward"], sc["reward_exact"], sc["how"], sc["measured"]) == (0.5, 0.5, "recorded", None)
    assert "reference_relative" not in sc and (sc["regrade"]["reward"], sc["engine"]["reward"]) == (0.5, 0.2)


@pytest.mark.parametrize("verdict, anchor, reason", [
    ((0.9, {"ratio": 0.81, "demo_metric": 0.5}), None, "neither the measured value (0.5)"),
    ((0.5, {"ratio": 0.45}), None, "no measured value on record and the reference record is 0.8 / 0.9"),
    ((0.5, {"demo_metric": 0.5}), dict(ANCHOR, direction="lower"), "a lower-is-better value is no score"),
    # a metric in points, not a fraction: the verdict 0.7 was 7.0 against the reference's 10.0, and 7.0 is no score
    ((0.7, {"ratio": 0.7, "demo_metric": 7.0}), dict(ANCHOR, value=10.0, full_at=1.0),
     "the metric value on record (7.0) is not in [0, 1]"),
], ids=["inconsistent", "no-measured-value", "lower-is-better", "not-a-fraction"])
def test_export_fails_for_a_record_that_cannot_be_converted(tmp_path, capsys, verdict, anchor, reason):
    """No number is written for it: no run.json, no index row, exit status 1 and the reason."""
    setup_run(tmp_path, verdict=verdict, anchor=anchor)
    with open(tmp_path / "index.csv", newline="") as f:
        assert [r["score"] for r in csv.DictReader(f)] == [""]            # curate gave it no score either
    assert TR.main(export_args(tmp_path)) == 1
    out = capsys.readouterr().out
    assert "cannot be scored as measured" in out and reason in out and "CannotConvert" in out
    archive = tmp_path / "archive"
    assert not list(archive.glob("*/*/*/run.json")) and not (archive / "demo_task").exists()
    assert json.loads((archive / "index.json").read_text())["total"] == 0


def test_export_that_fails_leaves_the_folder_it_had(tmp_path, capsys):
    archive, folder, first = export(tmp_path)
    before = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    # the episode's record is replaced by one that does not agree with itself
    ep = tmp_path / "runs" / "opus-r1" / "gii.demo_task-abcd1234"
    (ep / "verification.json").write_text(json.dumps(
        {"reward": 0.9, "metrics": {"ratio": 0.81, "demo_metric": 0.5, "reward_exact": 0.9}}))
    for extra in ((), ("--derived-only",)):
        assert TR.main(export_args(tmp_path, *extra)) == 1
        assert {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()} == before
    assert "demo_task: not exported, opus-r1/gii.demo_task-abcd1234 cannot be scored as measured" in capsys.readouterr().out
    assert json.loads((archive / "index" / "arm.json").read_text())["runs"][0]["reward"] == first["score"]["reward"]


def test_export_fails_without_the_tasks_anchor(tmp_path, capsys):
    """The run names a task commit; a checkout that has neither that commit nor the task cannot say what the task's
    metric is, so the reward on record is not taken for a measurement."""
    runs = tmp_path / "runs"
    make_episode(runs, "opus-r1", "gii.demo_task-abcd1234")              # a git source, no checkout given
    (tmp_path / "repo").mkdir()
    TR.write_index(tmp_path / "index.csv", TR.curate(inventory(runs), official={"demo_task"},
                                                     tasks=TR.Tasks(tmp_path / "repo")))
    assert TR.main(export_args(tmp_path)) == 1
    assert "tests/anchor.json of demo_task was not found" in capsys.readouterr().out
    assert not list((tmp_path / "archive").glob("*/*/*/run.json"))


def test_the_index_marks_logs_scored_as_measured_and_tolerates_earlier_ones(tmp_path, capsys):
    archive, _, doc = export(tmp_path)
    assert "carry no `scoring`" not in capsys.readouterr().out            # a selection of this curate: nothing to say
    # a second folder holds a run.json written under the reference-relative rule: no score.scoring
    rel = "demo_task/claude-code_claude-fable-5-1_effort-high/fable-r1__gii.demo_task-00000009"
    earlier = json.loads(json.dumps(doc))
    earlier.update(slug="demo_task--00000009", model="claude-fable-5-1", run="claude_code-fable_5_1-high", folder=rel)
    del earlier["score"]["scoring"], earlier["score"]["how"], earlier["score"]["reference_relative"]
    earlier["score"].update(reward=0.33, reward_exact=1 / 3, rule=TR.REFERENCE_RELATIVE_RULE)
    (archive / rel).mkdir(parents=True)
    (archive / rel / "run.json").write_text(json.dumps(earlier))
    # ... listed by a selection that was written before the `scoring` column existed
    with open(archive / "index.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    rows.append(dict(rows[0], agent="claude-code_claude-fable-5-1_effort-high", score="0.33", run="fable-r1",
                     episode="gii.demo_task-00000009", folder=rel))
    with open(tmp_path / "index.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TR.INDEX_FIELDS[:-1], extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    assert TR.INDEX_FIELDS[-1] == "scoring"
    assert [r["scoring"] for r in TR.read_index(tmp_path / "index.csv")] == ["", ""]
    capsys.readouterr()
    assert TR.main(export_args(tmp_path, "--only", "another_task")) == 0  # nothing exported again; the index rebuilt
    out = capsys.readouterr().out
    assert f"not scored as measured: {rel}" in out
    # the selection itself is named too: the archive's index.csv is a copy of it, verdict rewards and all
    assert "index.csv: 2 of 2 row(s) carry no `scoring`" in out and "Run curate again" in out
    with open(archive / "index.csv", newline="") as f:
        assert "scoring" not in (csv.DictReader(f).fieldnames or [])
    runs = {r["run"]: r for r in json.loads((archive / "index" / "arm.json").read_text())["runs"]}
    assert (runs["claude_code-opus_5_5-high"]["reward"], runs["claude_code-opus_5_5-high"]["scoring"]) == (
        0.24, "as-measured")
    assert runs["claude_code-fable_5_1-high"]["reward"] == 0.33 and "scoring" not in runs["claude_code-fable_5_1-high"]
    assert json.loads((archive / "index.json").read_text())["v"] == 3


def test_scan_reports_configured_secrets_and_token_patterns(tmp_path, capsys):
    secret_value = "s3cr3t-value-" + "z" * 20
    env = tmp_path / "gateway.env"
    env.write_text(f'ALE_ANTHROPIC_API_KEY="{secret_value}"\nOTHER_SETTING=plain-value-that-is-long\n')
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "log.txt").write_text(f"the key was {secret_value} once\n")
    (tree / "notes.txt").write_text(f"token {FAKE_ANTHROPIC}\n")
    with gzip.open(tree / "trace.jsonl.gz", "wt") as f:
        f.write(f'{{"id": "{FAKE_AWS_ID}"}}\n')
    (tree / "picture.png").write_bytes(png() + FAKE_AWS_ID.encode())      # pictures are skipped
    assert TR.configured_secrets([env]) == [secret_value]
    hits = TR.scan_paths([tree], [secret_value], context=12)
    assert sorted((Path(p).name, k) for p, k, _, _ in hits) == [
        ("log.txt", "configured-secret-0"), ("notes.txt", "anthropic_key"), ("trace.jsonl.gz", "aws_access_key_id")]
    assert TR.main(["scan", str(tree), "--secrets-from", str(env), "--context", "12"]) == 1
    out = capsys.readouterr().out
    assert secret_value not in out and FAKE_ANTHROPIC not in out and "<redacted" in out
    (tree / "log.txt").unlink()
    (tree / "notes.txt").unlink()
    (tree / "trace.jsonl.gz").unlink()
    assert TR.main(["scan", str(tree), "--secrets-from", str(env)]) == 0


class FakeRclone:
    """Records rclone calls; `lsf` lists what `listing` holds."""

    def __init__(self, listing=""):
        self.calls, self.listing = [], listing

    def __call__(self, args, dry_run=False, check=True):
        self.calls.append(list(args))

        class Result:
            returncode, stdout, stderr = 0, (self.listing if args[0] == "lsf" else ""), ""
        return Result()


def test_upload_refuses_a_secret_and_copies_checks_and_prunes(tmp_path, monkeypatch):
    archive, folder, _ = export(tmp_path)
    monkeypatch.setattr(TR.shutil, "which", lambda name: "/usr/bin/" + name)
    rel = folder.relative_to(archive).as_posix()
    stale = "demo_task/claude-code_claude-opus-5-5_effort-high/opus-r0__gii.demo_task-00000000/"
    fake = FakeRclone(listing=f"demo_task/\ndemo_task/claude-code_claude-opus-5-5_effort-high/\n{rel}/\n{stale}\n"
                              "index/\n")
    monkeypatch.setattr(TR, "rclone", fake)
    (folder / "artifacts").mkdir(exist_ok=True)
    (folder / "artifacts" / "leak.txt").write_text(f"export KEY={FAKE_ANTHROPIC}\n")
    args = ["upload", "--archive", str(archive), "--dest", "remote:trajectories"]
    assert TR.main(args) == 1 and fake.calls == []                       # refused before any copy
    assert TR.main(args + ["--accept", f"{rel}/artifacts/leak.txt"]) == 0
    (folder / "artifacts" / "leak.txt").unlink()
    fake.calls.clear()
    assert TR.main(args + ["--prune"]) == 0
    verbs = [(c[0], c[2] if len(c) > 2 and c[0] in ("copy", "copyto") else c[1]) for c in fake.calls]
    assert ("copy", f"remote:trajectories/{rel}") in verbs
    assert ("check", "--one-way") in verbs
    assert ("copyto", "remote:trajectories/index.json") in verbs
    purged = [c[1] for c in fake.calls if c[0] == "purge"]
    assert purged == ["remote:trajectories/" + stale.rstrip("/")]        # only the folder index.csv no longer lists


def test_index_csv_round_trip_and_unsafe_folders(tmp_path):
    rows = [{"task": "t", "agent": "a", "score": 0.5, "status": "completed", "run_date": "2026-11-01",
             "task_commit": "", "run": "r", "episode": "e", "regrade": "", "notes": "", "folder": "t/a/r__e"}]
    TR.write_index(tmp_path / "index.csv", rows)
    assert TR.read_index(tmp_path / "index.csv")[0]["folder"] == "t/a/r__e"
    with open(tmp_path / "bad.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TR.INDEX_FIELDS)
        w.writeheader()
        w.writerow(dict(rows[0], folder="../outside"))
    with pytest.raises(ValueError):
        TR.read_index(tmp_path / "bad.csv")


def test_helpers():
    assert TR.image_size(png(7, 5)) == (7, 5)
    assert TR.to_bytes("1.5GiB") == int(1.5 * 1024**3) and TR.to_bytes("10.2kB") == 10200 and TR.to_bytes("") is None
    assert TR.half_up(0.125) == 0.13 and TR.half_up(0.004) == 0.0
    assert TR.price_for("us.anthropic.claude-opus-5-5", TR.PRICES) == TR.PRICES["claude-opus-5-5"]
    assert TR.cap("x" * 100, 40).count("characters left out") == 1


def test_the_script_holds_no_machine_path_remote_or_key():
    """Every machine path, remote and destination is a parameter: none is written into the script."""
    text = (ROOT / "scripts" / "trajectories.py").read_text(encoding="utf-8")
    assert not re.search(r"/home/(?!user\b)|/data/|/mnt/|root_folder_id|\.config/rclone", text)
    assert not re.search(r"\b[a-z0-9_]+_drive:|\bgdrive:", text)
    for pattern in TR.TOKEN_RX.values():
        assert not pattern.search(text.encode())
