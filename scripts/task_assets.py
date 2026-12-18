#!/usr/bin/env python3
"""Task assets: keep every task's asset list pointing at the repository named in `task-assets.toml`.

A task's large agent-visible files live in the benchmark's Hugging Face dataset, under
`tasks/<platform>/<name>/payload/`. The task pins them in `environment/assets.sha256` (a header naming the endpoint,
the dataset, a dataset commit and the folder, then one sha256 per file), and `environment/fetch_assets.py` downloads
them while the image is built. The image's build context is the task's `environment/` folder (less `setup/`), so the
dataset name has to be written into each task; this script writes it from the one configuration file and checks that
nothing drifted. A task whose separate verifier image (`tests/Dockerfile`, built from `tests/`) fetches assets as well
carries the same two files in `tests/`, and they are synced and checked the same way.

A task whose grader downloads a verifier-side archive at verify time pins it by a full URL in `tests/grader_config.json`,
`<endpoint>/datasets/<owner>/<name>/resolve/<revision>/tasks/<platform>/<name>/...`. Those URLs name the dataset too, so
they are synced and checked as well: the endpoint and the dataset of each, never its revision or its path.

    python3 scripts/task_assets.py sync            # rewrite every task's endpoint / repo header and verifier-side URLs,
                                                   # re-vendor the fetcher
    python3 scripts/task_assets.py check           # CI: fail on any task that disagrees with task-assets.toml
    python3 scripts/task_assets.py list TASK_DIR PAYLOAD_DIR --revision COMMIT [--context tests]
                                                   # write TASK_DIR/environment/assets.sha256 for PAYLOAD_DIR's files
                                                   # (--context tests: the separate verifier image's list)
    python3 scripts/task_assets.py url TASK_DIR    # print where a task's files are downloaded from

A task that is not released yet keeps its files elsewhere: its lists and verifier-side URLs name an unreleased address
(`# repo: unreleased/u<40 hex>` at another endpoint; scripts/unreleased.py owns the form) instead of the dataset.
`check` and `sync` treat such a list like any other, so this repository's CI refuses it, unless they are told where
unreleased files are served from:

    python3 scripts/task_assets.py check --unreleased-config FILE   # an unreleased list or URL at FILE's endpoint passes
    python3 scripts/task_assets.py sync --unreleased-config FILE    # unreleased lists and URLs are left alone
    python3 scripts/task_assets.py release TASK_DIR --revision COMMIT
                                                   # at release: point a task's unreleased lists and URLs at the
                                                   # dataset of task-assets.toml; prints what it rewrote as JSON
    python3 scripts/task_assets.py seal TASK_DIR --endpoint URL --random HEX40 [--revision REV] [--side tests]
                                                   # the reverse: point one side of a task at an unreleased address

Stdlib only. Usage and the rename procedure: docs/task-assets.md; unreleased tasks: docs/unreleased-tasks.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11: task-assets.toml uses only [tables] and key = "string" lines
    tomllib = None

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import unreleased  # noqa: E402  (scripts/unreleased.py: the form of an unreleased asset address)

CONFIG = "task-assets.toml"
CANONICAL_FETCHER = Path("shared") / "task_assets" / "fetch_assets.py"
#: The task folder that holds the asset list and the fetcher: the image's build context.
CONTEXT_DIR = "environment"
#: Every task folder that can hold them: the image's build context, and the build context of a separate verifier image
#: (`tests/Dockerfile`).
CONTEXT_DIRS = (CONTEXT_DIR, "tests")
LIST_NAME = "assets.sha256"
FETCHER_NAME = "fetch_assets.py"
HEADER_KEYS = ("endpoint", "repo", "revision", "prefix")
SYNCED_KEYS = ("endpoint", "repo")
REVISION = re.compile(r"^[0-9a-f]{40}$")
DIGEST = re.compile(r"^[0-9a-f]{64}$")
DATASET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
#: Where a task pins a verifier-side archive, relative to the task folder.
GRADER_CONFIG = Path("tests") / "grader_config.json"
#: A file of a Hub dataset at a revision: `<endpoint>/datasets/<owner>/<name>/resolve/<revision>/<path>`.
RESOLVE_URL = re.compile(r"^(https?://[^/\s]+)/datasets/([^/\s]+/[^/\s]+)/resolve/([^/\s]+)/(\S+)$")


def _read_toml(path: Path) -> dict:
    if tomllib is not None:
        with open(path, "rb") as fh:
            return tomllib.load(fh)
    cfg: dict = {}
    table = cfg
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[([A-Za-z0-9_.-]+)\]$", line)
        if m:
            table = cfg.setdefault(m.group(1), {})
            continue
        m = re.match(r'^([A-Za-z0-9_-]+)\s*=\s*"([^"]*)"\s*(#.*)?$', line)
        if not m:
            raise SystemExit(f"{path.name}: cannot read line {line!r} (only [tables] and key = \"string\")")
        table[m.group(1)] = m.group(2)
    return cfg


def load_config(root: Path = ROOT) -> dict[str, str]:
    """{"endpoint", "repo"} from task-assets.toml."""
    cfg = _read_toml(root / CONFIG)
    hf = cfg.get("huggingface") or {}
    repo = str(hf.get("dataset", "")).strip()
    endpoint = str(hf.get("endpoint", "https://huggingface.co")).strip().rstrip("/")
    if not DATASET.match(repo):
        raise SystemExit(f"{CONFIG}: [huggingface] dataset must be '<owner>/<name>', got {repo!r}")
    if not endpoint.startswith(("https://", "http://")):
        raise SystemExit(f"{CONFIG}: [huggingface] endpoint must be an http(s) URL, got {endpoint!r}")
    return {"endpoint": endpoint, "repo": repo}


def load_unreleased_config(path: Path) -> dict[str, str]:
    """{"endpoint"} from the file given as --unreleased-config: where unreleased tasks' files are served from.

        endpoint = "https://assets.example.org"
        repo_pattern = "^unreleased/u[0-9a-f]{40}$"

    (the two keys at the top level, or in a table `[unreleased]`; `repo` is read as another name of `repo_pattern`).
    The pattern is stated in the file and is not a setting: it must be the one this repository's guards search for
    (scripts/unreleased.py), so that a list which passes with this file is always one that the default mode
    refuses."""
    try:
        cfg = _read_toml(path)
    except OSError as exc:
        raise SystemExit(f"--unreleased-config {path}: {exc.strerror or exc}")
    table = cfg.get("unreleased") if isinstance(cfg.get("unreleased"), dict) else cfg
    endpoint = str(table.get("endpoint", "")).strip().rstrip("/")
    pattern = str(table.get("repo_pattern", table.get("repo", ""))).strip()
    if not endpoint.startswith(("https://", "http://")):
        raise SystemExit(f"{path.name}: endpoint must be an http(s) URL, got {endpoint!r}")
    if pattern != unreleased.UNRELEASED_REPO_PATTERN:
        raise SystemExit(f"{path.name}: repo_pattern must be {unreleased.UNRELEASED_REPO_PATTERN!r}, the one form of "
                         f"an unreleased asset address, got {pattern!r}")
    return {"endpoint": endpoint}


def shown(text: str) -> str:
    """A header value or a URL as a message prints it: the random string of an unreleased address is left out (what
    `check` prints ends up in CI logs)."""
    return unreleased.UNRELEASED_ADDRESS.sub(unreleased.UNRELEASED_REPO_HEAD + "<40 hex>", text)


def asset_lists(root: Path = ROOT) -> list[Path]:
    """Every task's (and template's) environment/assets.sha256, and tests/assets.sha256 where a separate verifier image
    fetches assets too."""
    found = []
    for base in ("tasks", "templates"):
        found += sorted(p for context in CONTEXT_DIRS for p in (root / base).glob(f"**/{context}/{LIST_NAME}"))
    return [p for p in found if "vendor" not in p.relative_to(root).parts]


def parse(path: Path) -> tuple[dict[str, str], list[tuple[str, str]], list[str]]:
    """(header, [(sha256, relative path)], problems)."""
    head: dict[str, str] = {}
    files: list[tuple[str, str]] = []
    problems: list[str] = []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        if line.startswith("#"):
            key, _, value = line[1:].partition(":")
            head[key.strip()] = value.strip()
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or not DIGEST.match(parts[0].lower()):
            problems.append(f"line {n}: not '<sha256>  <relative path>'")
            continue
        rel = parts[1].strip().lstrip("*")
        if rel.startswith("/") or ".." in rel.split("/"):
            problems.append(f"line {n}: unsafe path {rel!r}")
        files.append((parts[0].lower(), rel))
    return head, files, problems


def render(head: dict[str, str], files: list[tuple[str, str]]) -> str:
    lines = [f"# {k}: {head[k]}" for k in HEADER_KEYS if head.get(k)]
    lines += [f"# {k}: {v}" for k, v in head.items() if k not in HEADER_KEYS]
    lines += [f"{digest}  {rel}" for digest, rel in files]
    return "\n".join(lines) + "\n"


def expected_prefix(list_path: Path, root: Path = ROOT) -> str | None:
    """tasks/<platform>/<name>/payload for a task at tasks/<platform>/<name>/ (None for a template)."""
    task = list_path.parent.parent.relative_to(root)
    if len(task.parts) == 3 and task.parts[0] == "tasks":
        return f"{task.as_posix()}/payload"
    return None


def grader_configs(root: Path = ROOT) -> list[Path]:
    """Every task's tests/grader_config.json."""
    return sorted((root / "tasks").glob(f"*/*/{GRADER_CONFIG.as_posix()}"))


def own_urls(config: Path, own: str) -> list[tuple[str, str, str, str, str]]:
    """(url, endpoint, dataset, revision, path) of every string in a tests/grader_config.json that addresses a file
    under the folder `own` (`tasks/<platform>/<name>/`) of a Hub dataset. A file that is not JSON has none: the lints
    that own the file report that."""
    try:
        doc = json.loads(config.read_text())
    except (OSError, ValueError):
        return []
    found: list[tuple[str, str, str, str, str]] = []
    stack = [doc]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, str):
            m = RESOLVE_URL.match(node)
            if m and m.group(4).startswith(own):
                found.append((node, m.group(1), m.group(2), m.group(3), m.group(4)))
    return sorted(set(found))


def verifier_urls(config: Path, root: Path = ROOT) -> list[tuple[str, str, str]]:
    """(url, endpoint, dataset) of every string in a task's tests/grader_config.json that addresses a file under the
    task's own folder of a Hub dataset, `.../resolve/<revision>/tasks/<platform>/<name>/...`: a verifier-side archive,
    which the grader downloads at verify time. Only the benchmark's asset repository has that folder, so a URL into
    any other place (another dataset, another task's folder) is not read. A file that is not JSON has none: the lints
    that own the file report that."""
    own = config.parent.parent.relative_to(root).as_posix() + "/"
    return [(url, endpoint, repo) for url, endpoint, repo, _, _ in own_urls(config, own)]


def moved_url(url: str, endpoint: str, repo: str, cfg: dict[str, str]) -> str:
    """The same file at the same revision in the configured repository."""
    return f"{cfg['endpoint']}/datasets/{cfg['repo']}" + url[len(f"{endpoint}/datasets/{repo}"):]


def shared_random_strings(root: Path = ROOT) -> list[str]:
    """The one rule only unreleased lists have: a task's verifier side (tests/assets.sha256, the verifier-side URLs of
    tests/grader_config.json) names another unreleased address than its environment/assets.sha256. That list is
    copied into the image, where the agent can read it, and the address is all it takes to download what lies under
    it; the verifier side reaches a sandbox only for the verify stage."""
    problems = []
    for lst in asset_lists(root):
        if lst.parent.name != CONTEXT_DIR:
            continue
        repo = parse(lst)[0].get("repo", "")
        if not unreleased.is_unreleased_repo(repo):
            continue
        task = lst.parent.parent
        sides = []
        other = task / "tests" / LIST_NAME
        if other.is_file() and parse(other)[0].get("repo", "") == repo:
            sides.append(other.relative_to(root).as_posix())
        config = task / GRADER_CONFIG
        if config.is_file() and any(r == repo for _, _, r, _, _ in own_urls(config, task.relative_to(root).as_posix() + "/")):
            sides.append(config.relative_to(root).as_posix())
        problems += [f"{side}: names the same unreleased address as {lst.relative_to(root).as_posix()}; the verifier "
                     f"side of a task takes a random string of its own (the list in environment/ is readable in "
                     f"the image)" for side in sides]
    return problems


def check(root: Path = ROOT, unreleased_cfg: dict[str, str] | None = None) -> list[str]:
    """Every problem of every asset list and verifier-side URL. `unreleased_cfg` (`load_unreleased_config`) is given
    where unreleased tasks are checked: a list or URL at an unreleased address then passes when it names that
    configuration's endpoint, and `shared_random_strings` is checked. Without it an unreleased address is a problem,
    like any other name than the dataset's."""
    cfg = load_config(root)
    canonical = (root / CANONICAL_FETCHER).read_bytes()
    problems = []
    for lst in asset_lists(root):
        rel = lst.relative_to(root).as_posix()
        head, files, bad = parse(lst)
        problems += [f"{rel}: {p}" for p in bad]
        if unreleased.is_unreleased_repo(head.get("repo", "")):
            if unreleased_cfg is None:
                problems.append(f"{rel}: '# repo: {shown(head['repo'])}' is an unreleased asset address, not "
                                f"{cfg['repo']} ({CONFIG}); a task in this repository names the dataset "
                                f"('python3 scripts/task_assets.py release' rewrites the list when the task is "
                                f"released)")
            elif head.get("endpoint", "").rstrip("/") != unreleased_cfg["endpoint"]:
                problems.append(f"{rel}: '# endpoint: {head.get('endpoint', '')}' differs from the unreleased "
                                f"configuration ({unreleased_cfg['endpoint']})")
        else:
            for key in SYNCED_KEYS:
                if head.get(key, "").rstrip("/") != cfg[key]:
                    problems.append(f"{rel}: '# {key}: {head.get(key, '')}' differs from {CONFIG} ({cfg[key]}); "
                                    f"run 'python3 scripts/task_assets.py sync'")
        if not REVISION.match(head.get("revision", "")):
            problems.append(f"{rel}: '# revision:' must be a 40-hex dataset commit, got {head.get('revision')!r}")
        want = expected_prefix(lst, root)
        if want is not None and head.get("prefix") != want:
            problems.append(f"{rel}: '# prefix: {head.get('prefix')}' should be '{want}' (the task's folder in the dataset)")
        if not files:
            problems.append(f"{rel}: lists no file")
        fetcher = lst.parent / FETCHER_NAME
        if not fetcher.is_file():
            problems.append(f"{lst.parent.relative_to(root).as_posix()}: no {FETCHER_NAME} next to {LIST_NAME}")
        elif fetcher.read_bytes() != canonical:
            problems.append(f"{fetcher.relative_to(root).as_posix()}: differs from {CANONICAL_FETCHER.as_posix()}; "
                            f"run 'python3 scripts/task_assets.py sync'")
    for config in grader_configs(root):
        rel = config.relative_to(root).as_posix()
        for url, endpoint, repo in verifier_urls(config, root):
            if unreleased.is_unreleased_repo(repo):
                if unreleased_cfg is None:
                    problems.append(f"{rel}: {shown(url)} is at an unreleased asset address, not in "
                                    f"{cfg['endpoint']}/datasets/{cfg['repo']} ({CONFIG})")
                elif endpoint != unreleased_cfg["endpoint"]:
                    problems.append(f"{rel}: {shown(url)} is not at the unreleased configuration's endpoint "
                                    f"({unreleased_cfg['endpoint']})")
            elif (endpoint, repo) != (cfg["endpoint"], cfg["repo"]):
                problems.append(f"{rel}: {url} is not in "
                                f"{cfg['endpoint']}/datasets/{cfg['repo']} ({CONFIG}); "
                                f"run 'python3 scripts/task_assets.py sync'")
    if unreleased_cfg is not None:
        problems += shared_random_strings(root)
    return problems


def unreleased_files(root: Path = ROOT) -> list[str]:
    """The asset lists and grader configurations under `root` that name an unreleased address: what `sync` leaves
    alone when it is given the unreleased configuration."""
    found = [lst.relative_to(root).as_posix() for lst in asset_lists(root)
             if unreleased.is_unreleased_repo(parse(lst)[0].get("repo", ""))]
    found += [config.relative_to(root).as_posix() for config in grader_configs(root)
              if any(unreleased.is_unreleased_repo(repo) for _, _, repo in verifier_urls(config, root))]
    return found


def sync(root: Path = ROOT, unreleased_cfg: dict[str, str] | None = None) -> list[str]:
    """Rewrite the synced header keys and re-vendor the fetcher; returns the files changed. With `unreleased_cfg` a
    list or a verifier-side URL at an unreleased address keeps its endpoint and its address (the fetcher beside the
    list is re-vendored all the same); without it they are rewritten like any other."""
    cfg = load_config(root)
    canonical = root / CANONICAL_FETCHER
    changed = []
    for lst in asset_lists(root):
        head, files, bad = parse(lst)
        if bad:
            raise SystemExit(f"{lst.relative_to(root)}: {'; '.join(bad)}")
        new_head = dict(head)
        if unreleased_cfg is None or not unreleased.is_unreleased_repo(head.get("repo", "")):
            new_head.update(cfg)
        text = render(new_head, files)
        if text != lst.read_text():
            lst.write_text(text)
            changed.append(lst.relative_to(root).as_posix())
        fetcher = lst.parent / FETCHER_NAME
        if not fetcher.is_file() or fetcher.read_bytes() != canonical.read_bytes():
            shutil.copyfile(canonical, fetcher)
            changed.append(fetcher.relative_to(root).as_posix())
    for config in grader_configs(root):
        rel = config.relative_to(root).as_posix()
        text = new = config.read_text()
        for url, endpoint, repo in verifier_urls(config, root):
            if (endpoint, repo) == (cfg["endpoint"], cfg["repo"]):
                continue
            if unreleased_cfg is not None and unreleased.is_unreleased_repo(repo):
                continue
            # The file keeps its formatting: the URL is replaced as it is written, nothing is re-serialized.
            written = json.dumps(url)[1:-1]
            if written not in new:
                raise SystemExit(f"{rel}: {url} is not written in the file the way json.dumps writes it; "
                                 f"edit it by hand to {moved_url(url, endpoint, repo, cfg)}")
            new = new.replace(written, json.dumps(moved_url(url, endpoint, repo, cfg))[1:-1])
        if new != text:
            config.write_text(new)
            changed.append(rel)
    return changed


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write_list(task_dir: Path, payload: Path, revision: str, root: Path = ROOT, context: str = CONTEXT_DIR) -> Path:
    """<context>/assets.sha256 (environment/, or tests/ for a separate verifier image) for every regular file under
    `payload` (the folder uploaded to the dataset's tasks/<platform>/<name>/payload/), pinned at `revision`; vendors the
    fetcher next to it."""
    if not REVISION.match(revision):
        raise SystemExit(f"--revision must be the 40-hex dataset commit, got {revision!r}")
    if context not in CONTEXT_DIRS:
        raise SystemExit(f"--context must be one of {', '.join(CONTEXT_DIRS)}, got {context!r}")
    task_dir = task_dir.resolve()
    lst = task_dir / context / LIST_NAME
    prefix = expected_prefix(lst, root)
    if prefix is None:
        raise SystemExit(f"{task_dir} is not at tasks/<platform>/<name>/ in {root}")
    files = sorted((p.relative_to(payload).as_posix(), p) for p in payload.rglob("*") if p.is_file() and not p.is_symlink())
    if not files:
        raise SystemExit(f"{payload}: no files")
    head = dict(load_config(root), revision=revision, prefix=prefix)
    lst.write_text(render(head, [(sha256(p), rel) for rel, p in files]))
    shutil.copyfile(root / CANONICAL_FETCHER, lst.parent / FETCHER_NAME)
    return lst


def own_folder(task_dir: Path) -> str:
    """`tasks/<platform>/<name>` of a task folder that lies at such a path, in this repository or anywhere else."""
    parts = task_dir.resolve().parts
    if len(parts) < 3 or parts[-3] != "tasks":
        raise SystemExit(f"{task_dir} is not a task folder at tasks/<platform>/<name>/")
    return "/".join(parts[-3:])


def content_revision(files: list[tuple[str, str]]) -> str:
    """The `revision` of an unreleased list, which is derived from what the list pins: the first 40 hex digits of the
    sha256 of its `<sha256>  <relative path>` lines, each ended by a newline, sorted by path. The same files give the
    same revision."""
    body = "".join(f"{digest}  {rel}\n" for digest, rel in sorted(files, key=lambda item: item[1]))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:40]


def _list_rewrite(lst: Path, name: str, new: dict[str, str]) -> tuple[str, list[dict[str, str]]]:
    """(the list's text with the header values `new`, what changed). Refuses when anything but header lines would
    differ: a move changes where the files are, never which files they are."""
    head, files, bad = parse(lst)
    if bad:
        raise SystemExit(f"{name}: {'; '.join(bad)}")
    text = render(dict(head, **new), files)
    before = [line for line in lst.read_text().splitlines() if line.strip() and not line.startswith("#")]
    after = [line for line in text.splitlines() if not line.startswith("#")]
    for n, (old_line, new_line) in enumerate(zip(before, after), 1):
        if old_line != new_line:
            raise SystemExit(f"{name}: sha256 line {n} would change ({old_line!r} is not written the way this tool "
                             f"writes it, {new_line!r}); nothing was rewritten")
    if len(before) != len(after):
        raise SystemExit(f"{name}: the sha256 lines would change; nothing was rewritten")
    return text, [{"file": name, "field": key, "old": head.get(key, ""), "new": value}
                  for key, value in new.items() if head.get(key, "") != value]


def _url_rewrite(config: Path, own: str, pick, target: dict[str, str]) -> tuple[str, list[dict[str, str]]]:
    """(the grader configuration's text with every verifier-side URL that `pick(repo)` selects moved to `target`'s
    endpoint, repo and revision, what changed). The path after the revision stays, and so does the rest of the file:
    a URL is replaced as it is written."""
    name = GRADER_CONFIG.as_posix()
    text = config.read_text()
    rewrites = []
    for url, _, repo, _, path in own_urls(config, own + "/"):
        moved = f"{target['endpoint']}/datasets/{target['repo']}/resolve/{target['revision']}/{path}"
        if not pick(repo) or moved == url:
            continue
        written = json.dumps(url)[1:-1]
        if written not in text:
            raise SystemExit(f"{name}: a verifier-side URL is not written in the file the way json.dumps writes it; "
                             f"nothing was rewritten")
        text = text.replace(written, json.dumps(moved)[1:-1])
        rewrites.append({"file": name, "field": "url", "old": url, "new": moved})
    return text, rewrites


def release(task_dir: Path, revision: str, root: Path = ROOT) -> dict:
    """Point a task's unreleased asset lists and verifier-side URLs at the dataset named in `root`'s task-assets.toml,
    at the dataset commit `revision` (the commit that holds the task's files there). Lists and URLs that already name
    something else are left as they are. Returns what was rewritten: {"task", "endpoint", "repo", "revision",
    "files", "rewrites": [{"file", "field", "old", "new"}]}. Refuses, writing nothing, when the task has nothing
    unreleased or when any sha256 line would change."""
    if not REVISION.match(revision):
        raise SystemExit(f"--revision must be the 40-hex dataset commit, got {revision!r}")
    cfg = load_config(root)
    task_dir = task_dir.resolve()
    own = own_folder(task_dir)
    target = dict(cfg, revision=revision)
    planned: list[tuple[Path, str]] = []
    rewrites: list[dict[str, str]] = []
    for context in CONTEXT_DIRS:
        lst = task_dir / context / LIST_NAME
        if lst.is_file() and unreleased.is_unreleased_repo(parse(lst)[0].get("repo", "")):
            text, changed = _list_rewrite(lst, f"{context}/{LIST_NAME}", target)
            planned.append((lst, text))
            rewrites += changed
    config = task_dir / GRADER_CONFIG
    if config.is_file():
        text, changed = _url_rewrite(config, own, unreleased.is_unreleased_repo, target)
        if changed:
            planned.append((config, text))
            rewrites += changed
    if not rewrites:
        raise SystemExit(f"{own}: no asset list and no verifier-side URL at an unreleased address; nothing to release")
    for path, text in planned:
        path.write_text(text)
    return {"task": own, "endpoint": cfg["endpoint"], "repo": cfg["repo"], "revision": revision,
            "files": [path.relative_to(task_dir).as_posix() for path, _ in planned], "rewrites": rewrites}


def seal(task_dir: Path, endpoint: str, random_string: str, revision: str | None = None,
         side: str = CONTEXT_DIR) -> dict:
    """The reverse of `release` for one side of a task: point it at the unreleased address `unreleased/u<random
    string>` at `endpoint`. Side `environment` is environment/assets.sha256; side `tests` is tests/assets.sha256 and
    the verifier-side URLs of tests/grader_config.json. The two sides take different random strings, so each is
    sealed by its own call.

    `revision` is the revision the files are stored under. Left out, it is derived from the side's list
    (`content_revision`); a side that has only URLs needs it stated. Returns what was rewritten, in `release`'s form.
    Refuses, writing nothing, when the side has nothing to rewrite, when the other side already names the same
    address, or when any sha256 line would change."""
    endpoint = endpoint.strip().rstrip("/")
    if not endpoint.startswith(("https://", "http://")):
        raise SystemExit(f"--endpoint must be an http(s) URL, got {endpoint!r}")
    try:
        repo = unreleased.unreleased_repo(random_string)
    except ValueError as exc:
        raise SystemExit(f"--random: {exc}")
    if revision is not None and not REVISION.match(revision):
        raise SystemExit(f"--revision must be 40 hex digits, got {revision!r}")
    if side not in CONTEXT_DIRS:
        raise SystemExit(f"--side must be one of {', '.join(CONTEXT_DIRS)}, got {side!r}")
    task_dir = task_dir.resolve()
    own = own_folder(task_dir)
    config = task_dir / GRADER_CONFIG
    lst = task_dir / side / LIST_NAME
    other = task_dir / ("tests" if side == CONTEXT_DIR else CONTEXT_DIR) / LIST_NAME
    taken = {parse(other)[0].get("repo", "")} if other.is_file() else set()
    if side == CONTEXT_DIR and config.is_file():
        taken |= {r for _, _, r, _, _ in own_urls(config, own + "/")}
    if repo in taken:
        raise SystemExit(f"{own}: the other side of the task already names this address; environment/ and the "
                         f"verifier side take different random strings")
    planned: list[tuple[Path, str]] = []
    rewrites: list[dict[str, str]] = []
    if lst.is_file():
        files = parse(lst)[1]
        revision = revision or content_revision(files)
        text, changed = _list_rewrite(lst, f"{side}/{LIST_NAME}", {"endpoint": endpoint, "repo": repo,
                                                                 "revision": revision})
        planned.append((lst, text))
        rewrites += changed
    elif side == CONTEXT_DIR:
        raise SystemExit(f"{own}: no {side}/{LIST_NAME} to seal")
    if side != CONTEXT_DIR and config.is_file() and own_urls(config, own + "/"):
        if revision is None:
            raise SystemExit(f"{own}: --revision is needed: the verifier side has URLs and no list to derive it from")
        text, changed = _url_rewrite(config, own, lambda _repo: True, {"endpoint": endpoint, "repo": repo,
                                                                    "revision": revision})
        if changed:
            planned.append((config, text))
            rewrites += changed
    if not rewrites:
        raise SystemExit(f"{own}: nothing to seal on the {side} side")
    for path, text in planned:
        path.write_text(text)
    return {"task": own, "side": side, "endpoint": endpoint, "repo": repo, "revision": revision,
            "files": [path.relative_to(task_dir).as_posix() for path, _ in planned], "rewrites": rewrites}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    unreleased_help = ("where unreleased tasks' files are served from (endpoint and repo_pattern; "
                       "docs/unreleased-tasks.md); this repository has no such file")
    p = sub.add_parser("sync", help="write task-assets.toml into every task's asset list and verifier-side URLs, and "
                                    "re-vendor the fetcher")
    p.add_argument("--unreleased-config", type=Path, metavar="FILE",
                   help=unreleased_help + ". With it, lists and URLs at an unreleased address are left alone")
    p = sub.add_parser("check", help="fail if any task disagrees with task-assets.toml or the canonical fetcher")
    p.add_argument("--unreleased-config", type=Path, metavar="FILE",
                   help=unreleased_help + ". With it, a list or URL at an unreleased address passes")
    p = sub.add_parser("release", help="point a task's unreleased lists and verifier-side URLs at the dataset of "
                                       "task-assets.toml; prints what it rewrote as JSON")
    p.add_argument("task_dir", type=Path)
    p.add_argument("--revision", required=True, help="the dataset commit that holds the task's files")
    p = sub.add_parser("seal", help="the reverse of release: point one side of a task at an unreleased address; "
                                    "prints what it rewrote as JSON")
    p.add_argument("task_dir", type=Path)
    p.add_argument("--endpoint", required=True, help="where unreleased files are served from")
    p.add_argument("--random", required=True, metavar="HEX40",
                   help="the random string of the address: the repo becomes unreleased/u<HEX40>")
    p.add_argument("--revision", help="the revision the files are stored under (default: derived from the list)")
    p.add_argument("--side", choices=CONTEXT_DIRS, default=CONTEXT_DIR,
                   help="environment (default): environment/assets.sha256; tests: tests/assets.sha256 and the "
                        "verifier-side URLs. Each side takes a random string of its own")
    p = sub.add_parser("list", help="write a task's environment/assets.sha256 from a local copy of its payload")
    p.add_argument("task_dir", type=Path)
    p.add_argument("payload_dir", type=Path)
    p.add_argument("--revision", required=True, help="the dataset commit that holds these files")
    p.add_argument("--context", choices=CONTEXT_DIRS, default=CONTEXT_DIR,
                   help="the folder the list goes in: environment (default) or tests (a separate verifier image)")
    p = sub.add_parser("url", help="print where a task's files are downloaded from")
    p.add_argument("task_dir", type=Path)
    ap.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    root = args.root.resolve()
    unreleased_cfg = (load_unreleased_config(args.unreleased_config)
                      if getattr(args, "unreleased_config", None) else None)
    if args.cmd == "check":
        problems = check(root, unreleased_cfg)
        for line in problems:
            print("::error::" + line if not sys.stdout.isatty() else "ERROR " + line)
        n = len(asset_lists(root))
        urls = sum(len(verifier_urls(config, root)) for config in grader_configs(root))
        print(f"task assets: {n} asset list(s) checked against {CONFIG}, {urls} verifier-side URL(s); "
              f"{len(problems)} problem(s)")
        return 1 if problems else 0
    if args.cmd == "sync":
        changed = sync(root, unreleased_cfg)
        print("\n".join(changed) if changed else "nothing to change")
        if unreleased_cfg is not None:
            for name in unreleased_files(root):
                print(f"left alone (an unreleased address): {name}")
        return 0
    if args.cmd == "release":
        print(json.dumps(release(args.task_dir, args.revision, root), indent=1))
        return 0
    if args.cmd == "seal":
        print(json.dumps(seal(args.task_dir, args.endpoint, args.random, args.revision, args.side), indent=1))
        return 0
    if args.cmd == "list":
        print(write_list(args.task_dir, args.payload_dir.resolve(), args.revision, root, args.context))
        return 0
    head, files, _ = parse(args.task_dir.resolve() / CONTEXT_DIR / LIST_NAME)
    endpoint = (head.get("endpoint") or "https://huggingface.co").rstrip("/")
    print(f"{endpoint}/datasets/{head.get('repo')}/tree/{head.get('revision')}/{head.get('prefix')}  ({len(files)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
