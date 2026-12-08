"""scripts/task_assets.py and shared/task_assets/fetch_assets.py: one configuration file redirects every task.

Since the Harbor layout (2026-11-03) a task's asset list and its copy of the fetcher sit in environment/, the image's
build context; a task whose separate verifier image (tests/Dockerfile) fetches assets too has them in tests/ as well.
"""
import functools
import hashlib
import http.server
import json
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import task_assets as TA  # noqa: E402

REV = "0123456789abcdef0123456789abcdef01234567"


def make_repo(tmp: Path, dataset="org-a/assets", endpoint="https://huggingface.co") -> Path:
    (tmp / "shared" / "task_assets").mkdir(parents=True)
    shutil.copyfile(ROOT / TA.CANONICAL_FETCHER, tmp / TA.CANONICAL_FETCHER)
    (tmp / TA.CONFIG).write_text(f'[huggingface]\ndataset = "{dataset}"\nendpoint = "{endpoint}"\n')
    return tmp


def add_task(root: Path, files: dict[str, bytes], name="demo_task") -> tuple[Path, Path]:
    task = root / "tasks" / "arm" / name
    (task / "environment").mkdir(parents=True)
    payload = root / "upload" / name
    for rel, data in files.items():
        (payload / rel).parent.mkdir(parents=True, exist_ok=True)
        (payload / rel).write_bytes(data)
    TA.write_list(task, payload, REV, root)
    return task, payload


def test_repository_config_and_lists_agree():
    lists = TA.asset_lists(ROOT)
    assert lists, "no environment/assets.sha256 under tasks/: the check would pass on nothing"
    assert all(lst.parent.name in TA.CONTEXT_DIRS for lst in lists), lists
    urls = [url for config in TA.grader_configs(ROOT) for url, _, _ in TA.verifier_urls(config, ROOT)]
    assert urls, "no verifier-side URL is read under tasks/: that part of the check would pass on nothing"
    # As CI runs it: an unreleased list is a problem. A checkout of an overlay, which holds an unreleased task by
    # design, names its unreleased configuration through the environment (scripts/unreleased.py, OVERLAY_TEST_ENV).
    overlay = TA.unreleased.overlay_test_config()
    assert TA.check(ROOT, TA.load_unreleased_config(overlay) if overlay else None) == []


def test_list_writes_header_from_config(tmp_path):
    root = make_repo(tmp_path)
    task, _ = add_task(root, {"photos/a.jpg": b"A", "servo/s.step": b"S"})
    head, files, problems = TA.parse(task / "environment" / TA.LIST_NAME)
    assert problems == []
    assert head == {"endpoint": "https://huggingface.co", "repo": "org-a/assets", "revision": REV,
                    "prefix": "tasks/arm/demo_task/payload"}
    assert files == [(hashlib.sha256(b"A").hexdigest(), "photos/a.jpg"), (hashlib.sha256(b"S").hexdigest(), "servo/s.step")]
    assert (task / "environment" / TA.FETCHER_NAME).read_bytes() == (ROOT / TA.CANONICAL_FETCHER).read_bytes()
    assert TA.check(root) == []


def test_renaming_the_dataset_is_one_config_edit_and_a_sync(tmp_path):
    root = make_repo(tmp_path)
    t1, _ = add_task(root, {"a.bin": b"1"}, "task_one")
    t2, _ = add_task(root, {"b.bin": b"2"}, "task_two")
    (root / TA.CONFIG).write_text('[huggingface]\ndataset = "org-b/renamed"\nendpoint = "https://hf-mirror.example"\n')
    problems = TA.check(root)
    assert len(problems) == 4 and all("differs from task-assets.toml" in p for p in problems)
    changed = TA.sync(root)
    assert sorted(changed) == ["tasks/arm/task_one/environment/assets.sha256",
                               "tasks/arm/task_two/environment/assets.sha256"]
    assert TA.check(root) == []
    for t in (t1, t2):
        head, files, _ = TA.parse(t / "environment" / TA.LIST_NAME)
        assert head["repo"] == "org-b/renamed" and head["endpoint"] == "https://hf-mirror.example"
        assert head["revision"] == REV and len(files) == 1      # pins and digests are untouched
    assert TA.sync(root) == []                                   # idempotent


def test_check_catches_a_modified_fetcher_and_a_wrong_prefix(tmp_path):
    root = make_repo(tmp_path)
    task, _ = add_task(root, {"a.bin": b"1"})
    (task / "environment" / TA.FETCHER_NAME).write_text("# edited\n")
    lst = task / "environment" / TA.LIST_NAME
    lst.write_text(lst.read_text().replace("tasks/arm/demo_task/payload", "tasks/arm/other/payload"))
    problems = TA.check(root)
    assert any("differs from shared/task_assets/fetch_assets.py" in p for p in problems)
    assert any("should be 'tasks/arm/demo_task/payload'" in p for p in problems)


def test_a_separate_verifier_images_list_is_checked_and_synced(tmp_path):
    root = make_repo(tmp_path)
    task, payload = add_task(root, {"scenes/a.zip": b"Z"})
    (task / "tests").mkdir()
    lst = TA.write_list(task, payload, REV, root, context="tests")
    assert lst == task / "tests" / TA.LIST_NAME
    assert lst.read_text() == (task / "environment" / TA.LIST_NAME).read_text()
    assert (task / "tests" / TA.FETCHER_NAME).read_bytes() == (ROOT / TA.CANONICAL_FETCHER).read_bytes()
    assert TA.asset_lists(root) == [task / "environment" / TA.LIST_NAME, lst]
    assert TA.check(root) == []
    (task / "tests" / TA.FETCHER_NAME).write_text("# edited\n")
    assert TA.check(root) == ["tasks/arm/demo_task/tests/fetch_assets.py: differs from "
                              "shared/task_assets/fetch_assets.py; run 'python3 scripts/task_assets.py sync'"]
    (root / TA.CONFIG).write_text('[huggingface]\ndataset = "org-b/renamed"\nendpoint = "https://huggingface.co"\n')
    assert sorted(TA.sync(root)) == ["tasks/arm/demo_task/environment/assets.sha256",
                                     "tasks/arm/demo_task/tests/assets.sha256",
                                     "tasks/arm/demo_task/tests/fetch_assets.py"]
    assert TA.check(root) == []
    assert TA.parse(lst)[0]["repo"] == "org-b/renamed"
    with pytest.raises(SystemExit):
        TA.write_list(task, payload, REV, root, context="solution")


def test_a_verifier_side_url_is_checked_and_synced(tmp_path):
    """A grader that downloads a verifier-side archive pins it by a full URL in tests/grader_config.json: the dataset in
    that URL follows task-assets.toml like the asset list's does; the commit, the path and the rest of the file stay."""
    root = make_repo(tmp_path)
    task, _ = add_task(root, {"a.bin": b"1"})
    config = task / TA.GRADER_CONFIG
    config.parent.mkdir()
    own = "https://huggingface.co/datasets/%s/resolve/" + REV + "/tasks/arm/demo_task/verifier/gt.tar.xz"
    elsewhere = "https://huggingface.co/datasets/someone/else/resolve/" + REV + "/data/file.bin"             # another dataset
    sibling = "https://huggingface.co/datasets/org-old/assets/resolve/" + REV + "/tasks/arm/another_task/v.tar"  # not its folder
    text = ('{\n  "timeout_s": 10,\n  "hidden_gt": {\n    "url": "%s",\n    "sha256": "%s",\n    "note": "kept as written"\n  },\n'
            '  "extras": ["%s", "%s"]\n}\n') % (own % "org-old/assets", "0" * 64, elsewhere, sibling)
    config.write_text(text)
    assert TA.verifier_urls(config, root) == [(own % "org-old/assets", "https://huggingface.co", "org-old/assets")]
    problems = TA.check(root)
    assert len(problems) == 1 and "tests/grader_config.json" in problems[0] and "org-old/assets" in problems[0]
    assert "task_assets.py sync" in problems[0]
    assert TA.sync(root) == ["tasks/arm/demo_task/tests/grader_config.json"]
    assert config.read_text() == text.replace(own % "org-old/assets", own % "org-a/assets")      # nothing else moved
    assert TA.check(root) == [] and TA.sync(root) == []
    # a mirror: the endpoint moves with the dataset
    (root / TA.CONFIG).write_text('[huggingface]\ndataset = "org-b/renamed"\nendpoint = "https://hf-mirror.example"\n')
    assert len(TA.check(root)) == 3                              # the list's two lines and the URL
    TA.sync(root)
    doc = json.loads(config.read_text())
    assert doc["hidden_gt"]["url"] == ("https://hf-mirror.example/datasets/org-b/renamed/resolve/" + REV
                                       + "/tasks/arm/demo_task/verifier/gt.tar.xz")
    assert doc["hidden_gt"]["sha256"] == "0" * 64 and doc["extras"] == [elsewhere, sibling]
    assert TA.check(root) == []


def test_sync_refuses_a_verifier_side_url_it_cannot_find_as_written(tmp_path):
    root = make_repo(tmp_path)
    task, _ = add_task(root, {"a.bin": b"1"})
    config = task / TA.GRADER_CONFIG
    config.parent.mkdir()
    url = "https://huggingface.co/datasets/org-old/assets/resolve/" + REV + "/tasks/arm/demo_task/verifier/gt.tar.xz"
    text = '{"hidden_gt": {"url": "%s"}}\n' % url.replace("/", "\\/")          # valid JSON, slashes escaped
    config.write_text(text)
    assert json.loads(text)["hidden_gt"]["url"] == url
    assert len(TA.check(root)) == 1
    with pytest.raises(SystemExit) as refused:
        TA.sync(root)
    assert "edit it by hand" in str(refused.value) and "org-a/assets" in str(refused.value)
    assert config.read_text() == text


def test_check_catches_a_missing_fetcher(tmp_path):
    root = make_repo(tmp_path)
    task, _ = add_task(root, {"a.bin": b"1"})
    (task / "environment" / TA.FETCHER_NAME).unlink()
    assert TA.check(root) == [f"tasks/arm/demo_task/environment: no {TA.FETCHER_NAME} next to {TA.LIST_NAME}"]
    assert TA.sync(root) == ["tasks/arm/demo_task/environment/fetch_assets.py"]
    assert TA.check(root) == []


def test_the_cli_reads_the_list_in_environment(tmp_path, capsys):
    root = make_repo(tmp_path)
    task, _ = add_task(root, {"a.bin": b"1", "b/c.bin": b"2"})
    assert TA.main(["--root", str(root), "check"]) == 0
    assert "1 asset list(s) checked" in capsys.readouterr().out
    assert TA.main(["--root", str(root), "url", str(task)]) == 0
    assert capsys.readouterr().out.strip() == (
        f"https://huggingface.co/datasets/org-a/assets/tree/{REV}/tasks/arm/demo_task/payload  (2 files)")


def test_bad_config_is_refused(tmp_path):
    root = make_repo(tmp_path, dataset="no-slash")
    with pytest.raises(SystemExit):
        TA.load_config(root)


def test_fetcher_downloads_from_the_configured_endpoint(tmp_path):
    """The vendored fetcher follows the endpoint / repo written by sync: serve a fake Hub and fetch through it."""
    root = make_repo(tmp_path / "repo", dataset="org-b/renamed")
    task, payload = add_task(root, {"photos/p 1.jpg": b"photo", "doc.png": b"doc"})
    hub = tmp_path / "hub"
    base = hub / "datasets" / "org-b" / "renamed" / "resolve" / REV / "tasks" / "arm" / "demo_task" / "payload"
    shutil.copytree(payload, base)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(hub))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        endpoint = "http://127.0.0.1:%d" % server.server_address[1]
        (root / TA.CONFIG).write_text(f'[huggingface]\ndataset = "org-b/renamed"\nendpoint = "{endpoint}"\n')
        TA.sync(root)
        dest = tmp_path / "out"
        fetcher, listing = task / "environment" / TA.FETCHER_NAME, task / "environment" / TA.LIST_NAME
        res = subprocess.run([sys.executable, str(fetcher), str(listing), str(dest)],
                             capture_output=True, text=True, timeout=60)
        assert res.returncode == 0, res.stderr
        assert (dest / "photos" / "p 1.jpg").read_bytes() == b"photo" and (dest / "doc.png").read_bytes() == b"doc"
        (base / "doc.png").write_bytes(b"tampered")
        res = subprocess.run([sys.executable, str(fetcher), str(listing), str(tmp_path / "out2")],
                             capture_output=True, text=True, timeout=60)
        assert res.returncode != 0 and "sha256 mismatch" in res.stderr
    finally:
        server.shutdown()


# --------------------------------------------------------------------------- unreleased tasks (2026-12-07)
# A task that is not released keeps its files elsewhere: its lists name an unreleased address. The addresses below are
# built from scripts/unreleased.py at run time, so this file never holds what this repository's guards search for.
UN = TA.unreleased
STORE = "https://assets.example.org"
RANDOM_P, RANDOM_V = "ab" * 20, "cd" * 20                      # the payload's random string, the verifier side's
REPO_P, REPO_V = UN.unreleased_repo(RANDOM_P), UN.unreleased_repo(RANDOM_V)
PUBLIC_REV = "fedcba9876543210fedcba9876543210fedcba98"


def unreleased_config(tmp: Path, endpoint: str = STORE, table: bool = False) -> Path:
    path = tmp / "unreleased-assets.toml"
    path.write_text(("[unreleased]\n" if table else "") +
                    f'endpoint = "{endpoint}"\nrepo_pattern = "{UN.UNRELEASED_REPO_PATTERN}"\n')
    return path


def move_list(lst: Path, endpoint: str, repo: str) -> None:
    head, files, _ = TA.parse(lst)
    lst.write_text(TA.render(dict(head, endpoint=endpoint, repo=repo), files))


def archive_url(endpoint: str, repo: str, revision: str = REV) -> str:
    return f"{endpoint}/datasets/{repo}/resolve/{revision}/tasks/arm/demo_task/verifier/gt.tar.xz"


def unreleased_task(root: Path) -> Path:
    """A task with the payload's list in environment/, a list in tests/ and a verifier-side archive, all unreleased."""
    task, payload = add_task(root, {"photos/a.jpg": b"A", "docs/b.pdf": b"B"})
    (task / "tests").mkdir()
    TA.write_list(task, payload, REV, root, context="tests")
    move_list(task / "environment" / TA.LIST_NAME, STORE, REPO_P)
    move_list(task / "tests" / TA.LIST_NAME, STORE, REPO_V)
    (task / TA.GRADER_CONFIG).write_text(
        '{\n  "timeout_s": 10,\n  "hidden_gt": {"url": "%s", "sha256": "%s"}\n}\n' % (archive_url(STORE, REPO_V), "0" * 64))
    return task


def test_an_unreleased_list_passes_check_only_with_the_unreleased_configuration(tmp_path):
    root = make_repo(tmp_path)
    task = unreleased_task(root)
    cfg = TA.load_unreleased_config(unreleased_config(tmp_path))
    assert cfg == {"endpoint": STORE}
    assert TA.check(root, cfg) == []
    # without the configuration, which is how this repository's CI runs it: every one of them is a problem
    problems = TA.check(root)
    assert len(problems) == 3 and all("unreleased asset address" in p for p in problems), problems
    assert not any(RANDOM_P in p or RANDOM_V in p for p in problems)        # a message never repeats a random string
    assert not any("task_assets.py sync" in p for p in problems)            # sync would not be the fix
    assert TA.main(["--root", str(root), "check"]) == 1
    assert TA.main(["--root", str(root), "check", "--unreleased-config", str(unreleased_config(tmp_path))]) == 0
    # a released task beside it is checked as ever, with and without the configuration
    other, _ = add_task(root, {"a.bin": b"1"}, "released_task")
    assert TA.check(root, cfg) == []
    move_list(other / "environment" / TA.LIST_NAME, "https://huggingface.co", "org-b/other")
    assert [p for p in TA.check(root, cfg) if "released_task" in p] == [p for p in TA.check(root) if "released_task" in p]
    assert len(TA.check(root, cfg)) == 1 and "differs from task-assets.toml" in TA.check(root, cfg)[0]


def test_an_unreleased_list_at_another_endpoint_is_a_problem(tmp_path):
    root = make_repo(tmp_path)
    task = unreleased_task(root)
    cfg = TA.load_unreleased_config(unreleased_config(tmp_path, "https://other.example.org/", table=True))
    assert cfg == {"endpoint": "https://other.example.org"}
    problems = TA.check(root, cfg)
    assert len(problems) == 3 and all("unreleased configuration" in p for p in problems), problems
    assert not any(RANDOM_P in p or RANDOM_V in p for p in problems)
    # the rest of the list's rules hold for an unreleased list too
    cfg = TA.load_unreleased_config(unreleased_config(tmp_path))
    lst = task / "environment" / TA.LIST_NAME
    lst.write_text(lst.read_text().replace(REV, "main").replace("tasks/arm/demo_task/payload", "tasks/arm/other/payload"))
    (task / "environment" / TA.FETCHER_NAME).write_text("# edited\n")
    problems = TA.check(root, cfg)
    assert len(problems) == 3, problems
    assert any("must be a 40-hex" in p for p in problems) and any("should be 'tasks/arm/demo_task/payload'" in p for p in problems)
    assert any("differs from shared/task_assets/fetch_assets.py" in p for p in problems)


def test_the_verifier_side_takes_a_random_string_of_its_own(tmp_path):
    """environment/assets.sha256 is copied into the image, where the agent reads it; an address is all it takes to
    download what lies under it. So the verifier side must not name the same one."""
    root = make_repo(tmp_path)
    task = unreleased_task(root)
    cfg = TA.load_unreleased_config(unreleased_config(tmp_path))
    assert TA.check(root, cfg) == [] == TA.shared_random_strings(root)
    move_list(task / "tests" / TA.LIST_NAME, STORE, REPO_P)
    problems = TA.check(root, cfg)
    assert len(problems) == 1 and problems[0].startswith("tasks/arm/demo_task/tests/assets.sha256: names the same")
    config = task / TA.GRADER_CONFIG
    config.write_text(config.read_text().replace(REPO_V, REPO_P))
    problems = TA.check(root, cfg)
    assert sorted(p.split(": ")[0] for p in problems) == ["tasks/arm/demo_task/tests/assets.sha256",
                                                          "tasks/arm/demo_task/tests/grader_config.json"]
    assert not any(RANDOM_P in p for p in problems)
    # released tasks share the one public dataset on both sides: the rule is for unreleased addresses only
    TA.sync(root)
    assert TA.check(root, cfg) == [] == TA.check(root)


def test_sync_leaves_an_unreleased_list_alone_only_with_the_unreleased_configuration(tmp_path, capsys):
    root = make_repo(tmp_path)
    task = unreleased_task(root)
    other, _ = add_task(root, {"a.bin": b"1"}, "released_task")
    move_list(other / "environment" / TA.LIST_NAME, "https://huggingface.co", "org-old/assets")
    (task / "environment" / TA.FETCHER_NAME).write_text("# edited\n")
    kept = {p: p.read_text() for p in (task / "environment" / TA.LIST_NAME, task / "tests" / TA.LIST_NAME,
                                       task / TA.GRADER_CONFIG)}
    cfg = TA.load_unreleased_config(unreleased_config(tmp_path))
    changed = TA.sync(root, cfg)
    assert sorted(changed) == ["tasks/arm/demo_task/environment/fetch_assets.py",        # the fetcher is canonical
                               "tasks/arm/released_task/environment/assets.sha256"]       # the released task follows
    assert all(path.read_text() == text for path, text in kept.items())
    assert TA.check(root, cfg) == [] and TA.sync(root, cfg) == []
    assert TA.unreleased_files(root) == ["tasks/arm/demo_task/environment/assets.sha256",
                                         "tasks/arm/demo_task/tests/assets.sha256",
                                         "tasks/arm/demo_task/tests/grader_config.json"]
    capsys.readouterr()
    assert TA.main(["--root", str(root), "sync", "--unreleased-config", str(unreleased_config(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert out.startswith("nothing to change\n") and out.count("left alone (an unreleased address): ") == 3
    assert RANDOM_P not in out and RANDOM_V not in out
    # without the configuration sync does what it always did: everything follows task-assets.toml
    assert sorted(TA.sync(root)) == sorted(path.relative_to(root).as_posix() for path in kept)
    assert TA.check(root) == [] and TA.unreleased_files(root) == []
    assert TA.parse(task / "environment" / TA.LIST_NAME)[0]["repo"] == "org-a/assets"


def test_release_points_an_unreleased_task_at_the_dataset_and_changes_nothing_else(tmp_path, capsys):
    root = make_repo(tmp_path)
    task = unreleased_task(root)
    before = {name: (task / name).read_text() for name in ("environment/assets.sha256", "tests/assets.sha256",
                                                           "tests/grader_config.json")}
    assert TA.main(["--root", str(root), "release", str(task), "--revision", PUBLIC_REV]) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result["task"], result["endpoint"], result["repo"], result["revision"]) == (
        "tasks/arm/demo_task", "https://huggingface.co", "org-a/assets", PUBLIC_REV)
    assert result["files"] == list(before)
    assert TA.check(root) == []                                    # what this repository's CI runs
    for name in ("environment/assets.sha256", "tests/assets.sha256"):
        head, files, _ = TA.parse(task / name)
        assert head == {"endpoint": "https://huggingface.co", "repo": "org-a/assets", "revision": PUBLIC_REV,
                        "prefix": "tasks/arm/demo_task/payload"}
        old = [line for line in before[name].splitlines() if not line.startswith("#")]
        assert [line for line in (task / name).read_text().splitlines() if not line.startswith("#")] == old
    url = archive_url("https://huggingface.co", "org-a/assets", PUBLIC_REV)
    assert (task / "tests" / "grader_config.json").read_text() == before["tests/grader_config.json"].replace(
        archive_url(STORE, REPO_V), url)
    # the rewrite list: every string that changed, with what it was
    rewrites = {(r["file"], r["field"]): (r["old"], r["new"]) for r in result["rewrites"]}
    assert rewrites == {
        ("environment/assets.sha256", "endpoint"): (STORE, "https://huggingface.co"),
        ("environment/assets.sha256", "repo"): (REPO_P, "org-a/assets"),
        ("environment/assets.sha256", "revision"): (REV, PUBLIC_REV),
        ("tests/assets.sha256", "endpoint"): (STORE, "https://huggingface.co"),
        ("tests/assets.sha256", "repo"): (REPO_V, "org-a/assets"),
        ("tests/assets.sha256", "revision"): (REV, PUBLIC_REV),
        ("tests/grader_config.json", "url"): (archive_url(STORE, REPO_V), url),
    }
    text = "".join((task / name).read_text() for name in before)
    assert not UN.has_unreleased_address(text) and STORE not in text
    with pytest.raises(SystemExit, match="nothing to release"):   # a released task is not released again
        TA.release(task, PUBLIC_REV, root)


def test_release_refuses_when_a_sha256_line_would_change(tmp_path):
    root = make_repo(tmp_path)
    task = unreleased_task(root)
    lst = task / "tests" / TA.LIST_NAME
    digest = hashlib.sha256(b"A").hexdigest()
    lst.write_text(lst.read_text().replace(digest, digest.upper()))        # valid, and not how this tool writes it
    before = {path: path.read_text() for path in task.rglob("*") if path.is_file()}
    with pytest.raises(SystemExit) as refused:
        TA.release(task, PUBLIC_REV, root)
    assert "tests/assets.sha256: sha256 line" in str(refused.value) and "nothing was rewritten" in str(refused.value)
    assert {path: path.read_text() for path in task.rglob("*") if path.is_file()} == before      # not even environment/
    lst.write_text(lst.read_text().replace(digest.upper(), "not-a-digest"))
    with pytest.raises(SystemExit, match="not '<sha256>  <relative path>'"):
        TA.release(task, PUBLIC_REV, root)
    with pytest.raises(SystemExit, match="40-hex"):
        TA.release(task, "main", root)
    with pytest.raises(SystemExit, match="not a task folder"):
        TA.release(task / "environment", PUBLIC_REV, root)
    assert {path: path.read_text() for path in task.rglob("*") if path.is_file()} == {
        **before, lst: before[lst].replace(digest.upper(), "not-a-digest")}


def test_seal_is_the_reverse_of_release(tmp_path, capsys):
    root = make_repo(tmp_path)
    task = unreleased_task(root)
    sealed = {name: (task / name).read_text() for name in ("environment/assets.sha256", "tests/assets.sha256",
                                                           "tests/grader_config.json")}
    TA.release(task, PUBLIC_REV, root)
    assert TA.check(root) == []
    # each side is sealed by its own call, with its own random string
    assert TA.main(["seal", str(task), "--endpoint", STORE + "/", "--random", RANDOM_P, "--revision", REV]) == 0
    first = json.loads(capsys.readouterr().out)
    assert (first["side"], first["repo"], first["files"]) == ("environment", REPO_P, ["environment/assets.sha256"])
    assert (task / "environment" / TA.LIST_NAME).read_text() == sealed["environment/assets.sha256"]
    assert (task / "tests" / TA.LIST_NAME).read_text() != sealed["tests/assets.sha256"]         # still the dataset
    with pytest.raises(SystemExit, match="different random strings"):
        TA.seal(task, STORE, RANDOM_P, REV, side="tests")
    second = TA.seal(task, STORE, RANDOM_V, REV, side="tests")
    assert second["files"] == ["tests/assets.sha256", "tests/grader_config.json"]
    assert {name: (task / name).read_text() for name in sealed} == sealed
    assert TA.check(root, TA.load_unreleased_config(unreleased_config(tmp_path))) == []
    with pytest.raises(SystemExit, match="different random strings"):
        TA.seal(task, STORE, RANDOM_V, REV)                                  # the other way round as well
    # sealed again with a new random string, as after a new upload
    again = TA.seal(task, STORE, "ef" * 20, REV)
    assert [(r["field"], r["old"], r["new"]) for r in again["rewrites"]] == [("repo", REPO_P, UN.unreleased_repo("ef" * 20))]


def test_seal_derives_the_revision_from_the_list_when_none_is_given(tmp_path):
    root = make_repo(tmp_path)
    task, _ = add_task(root, {"photos/a.jpg": b"A", "docs/b.pdf": b"B"})
    lst = task / "environment" / TA.LIST_NAME
    files = TA.parse(lst)[1]
    body = "".join(f"{digest}  {rel}\n" for digest, rel in sorted(files, key=lambda item: item[1]))
    derived = hashlib.sha256(body.encode()).hexdigest()[:40]
    assert TA.content_revision(files) == derived == TA.content_revision(list(reversed(files)))
    assert TA.content_revision(files[:1]) != derived
    result = TA.seal(task, STORE, RANDOM_P)
    assert result["revision"] == derived and TA.parse(lst)[0]["revision"] == derived
    assert TA.parse(lst)[1] == files
    # a verifier side that has only an archive URL has no list to derive it from
    (task / "tests").mkdir()
    (task / TA.GRADER_CONFIG).write_text(json.dumps({"hidden_gt": {"url": archive_url("https://huggingface.co", "org-a/assets")}}))
    with pytest.raises(SystemExit, match="--revision is needed"):
        TA.seal(task, STORE, RANDOM_V, side="tests")
    moved = TA.seal(task, STORE, RANDOM_V, PUBLIC_REV, side="tests")
    assert moved["files"] == ["tests/grader_config.json"]
    assert json.loads((task / TA.GRADER_CONFIG).read_text())["hidden_gt"]["url"] == archive_url(STORE, REPO_V, PUBLIC_REV)


@pytest.mark.parametrize("kwargs, needle", [
    (dict(endpoint="assets.example.org"), "http"),
    (dict(random_string="AB" * 20), "40 lowercase hex"),
    (dict(random_string="ab" * 19), "40 lowercase hex"),
    (dict(revision="main"), "40 hex"),
    (dict(side="solution"), "--side"),
    (dict(side="tests"), "nothing to seal"),
])
def test_seal_refuses_bad_arguments(tmp_path, kwargs, needle):
    root = make_repo(tmp_path)
    task, _ = add_task(root, {"a.bin": b"1"})
    before = (task / "environment" / TA.LIST_NAME).read_text()
    arguments = dict(endpoint=STORE, random_string=RANDOM_P, revision=REV, side="environment")
    with pytest.raises(SystemExit) as refused:
        TA.seal(task, **dict(arguments, **kwargs))
    assert needle in str(refused.value)
    assert (task / "environment" / TA.LIST_NAME).read_text() == before


@pytest.mark.parametrize("text, needle", [
    ('endpoint = "assets.example.org"\nrepo_pattern = "PATTERN"\n', "http"),
    ('endpoint = "https://assets.example.org"\n', "repo_pattern must be"),
    ('endpoint = "https://assets.example.org"\nrepo_pattern = ".*"\n', "repo_pattern must be"),
    ('repo_pattern = "PATTERN"\n', "http"),
])
def test_a_bad_unreleased_configuration_is_refused(tmp_path, text, needle):
    path = tmp_path / "unreleased-assets.toml"
    path.write_text(text.replace("PATTERN", UN.UNRELEASED_REPO_PATTERN))
    with pytest.raises(SystemExit) as refused:
        TA.load_unreleased_config(path)
    assert needle in str(refused.value)
    with pytest.raises(SystemExit):
        TA.load_unreleased_config(tmp_path / "no-such-file.toml")
    path.write_text(f'endpoint = "{STORE}"\nrepo = "{UN.UNRELEASED_REPO_PATTERN}"\n')      # `repo` names the pattern too
    assert TA.load_unreleased_config(path) == {"endpoint": STORE}


def test_this_repository_has_no_unreleased_list_and_these_tests_write_no_address():
    if UN.overlay_test_config() is None:                           # a checkout of an overlay may hold some
        assert TA.unreleased_files(ROOT) == []
    text = Path(__file__).read_text(encoding="utf-8")
    assert UN.MARKER_PREFIX not in text and not UN.has_unreleased_address(text)
