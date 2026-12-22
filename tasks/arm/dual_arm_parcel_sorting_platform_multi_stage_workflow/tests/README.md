# The verifier of the multi-stage workflow task

`test.sh` (root, the separate verifier sandbox) exempts the grader's own processes from the kernel's out-of-memory choice, lays out `works/` for the works' accounts (with the works' fetched files taken out of the image's `/opt/msworks` and checked against `works_fetched.sha256`; a missing or differing file ends the verification before `verify.py` starts) and runs `verify.py`: the agent's account cleared, then `msworks.verify.evaluate` on the restored record `/var/lib/msworks` with `works.json`, `secret.hex` and `hidden/`, in the real regime, bound to the engine's episode; the verdict (reward, metrics, the progress record `ale-multistage-progress/1`, the diagnostic) written through `ale_verify`; exit 3 for an error of the task.

| path | what |
|---|---|
| `works/` | the works service and its plugins: the image's `/opt/msworks` less the catalogue's meshes (`mskit/catalogue/meshes/`) and the parcel kit's fonts (`msstation/parcelkit/fonts/*.ttf`), which the image fetches with `environment/assets.sha256` |
| `works_fetched.sha256` | the works' fetched files (sha256 and path under `works/`): taken out of the image's `/opt/msworks` and checked by `test.sh` |
| `works.json` | the works' configuration (the same bytes as `environment/setup/works.json`) |
| `secret.hex` | the task secret (the same bytes as `environment/setup/secret.hex`) |
| `hidden/` | the hidden data less its part store (`kit_store/`): the same bytes as `environment/setup/hidden/` in the folder; the session's setup fetches the part store, and nothing reads it at verification |
| `grader_config.json` | the pin of the hidden data's part store, one archive on the benchmark's asset dataset (its address at a dataset commit, its sha256 and size, its files and their digest): the session's setup fetches and checks it with the byte copy `environment/setup/hidden_fetch.json`; the grader reads neither this file nor the archive; the entry stands here because the benchmark's asset check reads such an address in this file only |
| `robotics_grader/` | the benchmark's grader kit (byte copy) |
| `anchor.json` | the benchmark's record of the reference solution: the declared metric `workflow_score` (the reward itself), its `direction`, `value`, `full_at`, `source` and `rule`, and under `stage7_record` the deployment's anchor (the same object as `hidden/station/anchor.json`) |
