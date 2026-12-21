# The verifier of the multi-stage workflow task

`test.sh` (root, the separate verifier sandbox) exempts the grader's own processes from the kernel's out-of-memory choice, lays out `works/` for the works' accounts and runs `verify.py`: the agent's account cleared, then `msworks.verify.evaluate` on the restored record `/var/lib/msworks` with `works.json`, `secret.hex` and `hidden/`, in the real regime, bound to the engine's episode; the verdict (reward, metrics, the progress record `ale-multistage-progress/1`, the diagnostic) written through `ale_verify`; exit 3 for an error of the task.

| path | what |
|---|---|
| `works/` | the works service and its plugins (the same bytes as the image's `/opt/msworks`) |
| `works.json` | the works' configuration (the same bytes as `environment/setup/works.json`) |
| `secret.hex` | the task secret (the same bytes as `environment/setup/secret.hex`) |
| `hidden/` | the hidden data (the same bytes as `environment/setup/hidden/`) |
| `setup_payload/` | a byte mirror of `environment/setup/payload/` (the agent's givens) |
| `robotics_grader/` | the benchmark's grader kit (byte copy) |
| `anchor.json` | the benchmark's record of the reference solution: the declared metric `workflow_score` (the reward itself), its `direction`, `value`, `full_at`, `source` and `rule`, and under `stage7_record` the deployment's anchor (the same object as `hidden/station/anchor.json`) |
