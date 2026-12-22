# mstwin: the station survey, the twin contract and gate 06 (environment)

Stage 06 of the chain: before its robot goes to the site, the agent rebuilds the parcel station as a simulation twin
of its own. It gets no model of the station and no as-installed dimensions: a site survey pack (photographs with scale
references, frames of the station's two fixed cameras, clips of a reference carton on the belt), the conveyor's
product data sheet and the site description (its install keep-outs and its structure volumes). Gate 06 judges the
twin by how well it stands in for the station where the robot's job depends on it: functional geometry, the
installed cameras' models, the belt's motion and the structure a robot can meet, with the space the station keeps
free left free.

The station is judged AS INSTALLED: its conveyor (with everything on it, the zones and lines included) stands at a
rigid placement error against its drawing, drawn from the task secret at the build inside the installation tolerance
the station's configuration publishes, and the infeed camera's mount stands where that camera is fitted. The
documents state the drawing with the tolerance; the survey pack shows the site, drawn by the station's own look
rule (the station package's `look_motion.static_plan`: what moves with the conveyor and with the infeed camera's
mount). No text the agent reads depends on the installation: under two other installations of the same station
(`build_hidden --installation-variant 1`: every sign opposite; `2`: the record's signs, every size in the other half
of its window) every given file of this package and both text files of the survey pack are byte-equal with the
record's, and every picture differs (`python -m mstwin.differential`, one command for both halves).

Nothing of the station as installed is in this folder. The task's build writes it into the works' hidden folder
(`python -m mstwin.build_hidden`); the gate, the survey and the station cell read it from there.

## Files

| file | side | what it is |
|---|---|---|
| `build_hidden.py` | build | `python -m mstwin.build_hidden <secret file> <hidden dir> [--installation-variant N --record <hidden dir of record>]`: the drawing's table, the fixed cameras' and the conveyor's installation (keyed from the task secret), the gate's wall guard and, for the record, the record's digest file `twin/installation_record.json`; a variant N of `DIFFERENTIAL_VARIANTS` = 1, 2 is another installation of the same station for the build's differential check, made by the command in its own copy of the record's folder (never in the record's folder or in a folder holding its digest file), only from the record's own inputs (the record's table and gate file checked against its digest file, the table and gate file the variant would write built in memory and compared with them, the record's secret: else exit 2, nothing written); refuses a site description without structure volumes and a station configuration without the conveyor's installation tolerance |
| `differential.py` | build | `python -m mstwin.differential compare <record pack> <variant pack> ...` / `run ...`: the survey pack's differential check in one command (every text equal AND every picture different; `run` also makes the variant folders and the packs, the record's pack always from `--record`) |
| `truth.py` | works | the station's truth from the hidden folder (`load_truth`; it refuses a folder without the conveyor's installation or a camera's error, in every regime), as installed: structure boxes (the conveyor's moved and turned with it, the infeed mount with its camera), belt, lines, cameras as drawn and as installed, the install keep-outs and the structure volumes; `drawing_truth` (the station as its documents state it); `true_twin_texts` / `export_true_twin` (the reference twin and the test variants) |
| `datasheet.json` | given | the data sheet's content: the conveyor's product figures, the installation drawing (section 4) and the conveyor's installation tolerance (filled from the station's configuration by `survey.load_datasheet`); `survey.datasheet_markdown` writes it as markdown |
| `survey.py` | works | the survey plan, `survey.json`, the pack writer, `python -m mstwin.survey` |
| `survey_scene.py`, `survey_render.py` | works | the survey's scene (the render set as installed by the station's look rule: `installed_parts`) and its drawing with MuJoCo's classic renderer |
| `contract.json` | given | the twin contract's rules as data: names, caps, ranges, the child's limits |
| `contract.md` | given | the contract as the agent reads it, written by `contract_doc.py` from `contract.json`, the gate's constants and `study.json` |
| `contract_doc.py` | build | `python -m mstwin.contract_doc [--check]`: writes `contract.md`; records every number with its constant |
| `study.json` | build | the error-budget study's record that the contract's section 7 prints and nothing else: draws per class, the pass rule, the model's words (exact from a document / surveyed), each class's noise sizes, per run the passed draws of each class |
| `check_twin.py` | given | the agent's format checker: the parser child under the contract's limits (twice on a limit or crash end, as the works), never reads stdin; a kill from outside is the checker's own failure (exit 2), never the CPU limit |
| `handin_child.py` | given / works | the parser and measuring child: every breach a hand-in can cause is a contract finding here; with `--probes` it measures the twin with the gate's instruments |
| `standard.py` | given / works | the gate's instruments: probe rays, the belt's analytic frame, the standard belt simulation, sweeps, presence segments, free lines, camera projection, `measure`, `self_probes` |
| `childcall.py` | given / works | the works' answer for one child call mapped in one place (`outcome_of`: ok, a published limit or the child's own crash after the works' second run, a fault of the works); `LocalChildren`, the local stand-in of `ctx.child` (it runs a limit or crash end once more, as the works do) for the checker and tooling |
| `gate06.py` | works | the gate plugin (`GATE` with `child_wall_s` and `child_entries`, `run_gate`, `recompute`: the session's own limits, the works' verifier widens them; the test hook of the hidden file in the development regime only), one child call per parse (`parse`), the probes (`make_probes`), the free lines, the judgement (`judge`, the pass rule with the critical floor), the contract's words (`ITEM_WORDS`, `PART_WORDS`, `GROUP_TEXT`), `evaluate_folder` for tooling |
| `drawn.py` | works | the drawn-against-met audit |
| `audit.py` | works | the information audit made with the truth |
| `docaudit.py` | works (a tool) | the audit of published numbers by value, a tool of review and no step of the build (no list of record): every number of every document of every package's `AGENT_FILES.txt` (each in its own form; generated ones generated), the instruction, the files the works deliver in a session and any `--extra` file (`--only`: those alone), read as metres and as millimetres against every graded quantity's zero band of the station as installed (a hit unless a list given to it admits it at its place), beside the word-defined estimators; exit 0 / 1 (hit) / 3 (not whole) / 2 (usage) |
| `datasheet.py` | build | `python -m mstwin.datasheet <given> [--station-config F]`: writes `site/datasheet.md` (the manifest's `generate` line); a failed generation leaves no file; `--compare <hidden dir> <data sheet>`: the build's step that compares the tolerances the data sheet prints with the hidden table's (exit 1 on a difference) |
| `fixtures.py` | tests | the reference twin, mutants, the pictures' twin with and without the published volume, benign variants, a data-sheet twin, another scene, a clutter twin at the contract's caps (surveyors' twins with the study's error model are drawn by the study itself, not here) |
| `AGENT_FILES.txt` | build | what goes to the agent and where under `given/`, in the one machine form (plain, `generate`, `asset` lines) |

## The task's build

```
python -m mstwin.build_hidden <secret file> <hidden dir>          # needs site_public.json with structure volumes
MUJOCO_GL=osmesa python -m mstwin.survey --secret-file <secret file> --hidden <hidden dir> \
    --render-dir <render set> --out <pack>                         # the look: the station package's look file
python -m mstwin.contract_doc --check                              # contract.md is the constants' text
python -m mstwin.datasheet <given> [--station-config F]          # given/site/datasheet.md (F: as given to build_hidden)
python -m mstwin.datasheet --compare <hidden dir> <given>/site/datasheet.md   # exit 1: printed tolerance != hidden
# the differential check: for N in DIFFERENTIAL_VARIANTS (1, 2) the variant folder (the command copies the record's
# folder itself), the same steps on it, every file the agent reads equal with the record's except the pack's
# pictures, and every picture different
python -m mstwin.build_hidden <secret file> <variant dir N> --installation-variant N --record <hidden dir>
python -m mstwin.differential compare <pack> <pack of variant 1> <pack> <pack of variant 2>
#   (or: python -m mstwin.differential run --secret-file <secret file> --record <hidden dir> --render-dir <render set>
#        --work <new folder> --jobs 3: the variant folders, the three packs and the comparison in one command)
```

Then copy what `AGENT_FILES.txt` lists to its destinations under `given/` (`asset survey` is the pack). What the
differential check compares is in INTERFACE.md section 6, with the by-value audit's command line (a tool). The survey
needs the station's package beside this one (its look rule and its look file). The pack: 21 photographs (1600 x 1200
JPEG), 8 frames of the fixed cameras with the target board at stated placements, two clips (running and indexing,
both cameras) of the reference carton; about 140 files, 58 MB, about a minute on one CPU (MuJoCo's classic renderer
on OSMesa; it needs an address space above 12 GB, its resident peak is about 1.4 GB). These are development
pictures: path-traced ones replace them at the look stage with the same plan (`survey.plan_for_renderer`).

**What gate 06 needs of the verifier.** The verifier's process must run with a hard address-space limit of at least
the works' ceiling `child_limits.max_mem_bytes` (16 GiB by default), or none: below it the works refuse at the
verifier's start (`verifier_address_space`, an error of the grading environment) before anything is re-computed.
Gate 06's re-computation asks for the session's own limits (240 CPU s, 4 GiB, the 1440 s guard) and the works widen
them once (2,400 CPU s; the smaller of 40 GiB and the verifier's hard limit; 4 x the guard, 5,760 s). The child's
peak is about 1.5 GB at the contract's caps, so any hard limit the works accept passes: the re-computation tests
(`tests/test_limits_and_regime.py`, `tests/test_works_integration.py`) pass under `prlimit --as` of 32 GiB and of
64 GiB. The local runner of the tools (`gate06.run_child` / `evaluate_folder`, at `scale` 10 for a re-computation's
limits) gives its child the session's address space times the scale clamped by the same rule to its own process's
hard limit (`gate06.local_child_mem_bytes`), so it runs under any hard limit of at least 4 GiB; below that it
refuses with the limit it needs (`gate06.HardLimitTooLow`). The survey's command (a build step, not the gate) needs
an address space above 12 GB.

## Tests

```
OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 \
  <python> -B -m pytest -q -p no:cacheprovider tests
```

The tests build their own hidden folder under a test secret (`tests/conftest.py`). Its structure volumes are
`tests/files/structure_volumes.json` (a development switch of `write_hidden`) unless `MSTWIN_SITE_VOLUMES=1`, which
uses the station's site description's own. Optional: `MUJOCO_GL=osmesa MSTWIN_RENDER_DIR=<render set>` runs the
rendering tests (the drawn-against-met audit; the pictures of the pack under two installations, with
`MSTWIN_RENDER=1`); `MSTWIN_AUDIT_PACK=<depth folder>` runs the information audit on a pack rendered under the test
secret; `MSWORKS_TEST_TMP=<short folder>` for the works integration test (Unix socket paths are limited to 107
bytes); `MSTWIN_SURVEY_PACK=<pack>` checks a pack's data sheet against the generator; `MSWORKS_CONFIG=<works.json>`
gives the works' manual generator its configuration (the by-value audit's test of an incomplete audit names a
configuration that is not there).

The error-budget study of record on the station as installed (careful, typical, rough, a twin of the documents alone,
a careful survey rounded to 5 mm and the same with the cameras unrounded; the runs under two task secrets) is a
privileged tool of the works' side and is not part of this package; `study.json` holds what the contract prints of its record. `tests/test_installed.py`
compares the truth with the station package's own station as installed (`msstation.config.cell_station`) and with
this tests' stand-in (`tests/installed_stand_in.py`). `tests/test_differential.py` holds the property that no text
this package gives depends on the installation (under both variants), the refusals of a hidden folder without it,
a data sheet that is not made leaving no file, and the one reader of the tolerance; `tests/test_zones.py` the zones'
ends and the scan line read on the twin's own centre line (the site centre's place along the travel; across,
height and turn not read); `tests/test_look_as_installed.py` (with the render set) the survey's render set
against the station's look, triangle by triangle under a full-size installation; `tests/test_zones.py` also holds
the two cases of the zone sentence (a site square to the station frame 0.2 m off the centre line on a belt turned
0.2 deg; a site tilted 5 deg and lifted 50 mm: both read exactly, and the gate gives the reference twin with its line
sites so placed q 1.0); `tests/test_datasheet_compare.py` the build's comparison of the printed tolerances;
`tests/test_child_phase_findings.py` the hand-in child's phases: an ordinary exception met while the files are read and checked is the contract finding of its phase, naming the phase and the exception's type (an unknown encoding in station.xml's declaration among them), and a passing twin is described as before; `tests/test_differential_command.py` the one differential command (`MSTWIN_DIFFERENTIAL_RUN=1` with the render set
runs the whole `run`: three packs).
