# Iterative RGB-D-only solvability study with AGP Next

## Scope and current evidence

The owner requested iterative tuning on one representative layout per piece,
not a one-shot frontier-model evaluation or a sweep over all layouts. The study
uses the selected public layout (seed 17) and records each reset as a separate
training trial. Results across trials must not be presented as one complete
thirteen-piece episode.

Currently verified:

| Piece | Fresh native AGP trial | Actions | Independent replay |
| --- | --- | ---: | --- |
| Wood | wood05 / 1 | 2 | Success before and after the continuity correction |
| Small ring | ring-small04 / 1 | 3 | Success with continuous scoring; old evaluator misses it |

Wood also had three terminal-confirmed successes before the evaluator correction
(wood04 / 50, 52, 54). Its original and fresh verification trajectories replay
successfully. The small-ring old/new replay has an identical complete physics
trace; only event bookkeeping changes its credit. See continuous-scoring.md.
The other eleven pieces remain under investigation at this checkpoint.

## Policy information boundary

An independent gpt-6-astra native model session calls an AGP Next task adapter.
Initial sessions used medium reasoning; continuations use high reasoning and
retain only their own policy history and previously emitted public observations.
The adapter reuses the RoboDojo AGP runner's unchanged pixel-candidate measurement,
label handling, quaternion conventions and arm-step expansion. Public robot FK
and scipy IK compile stages to ordinary joint waypoints. This is a task-specific
adapter, not the original RoboDojo ControlRuntime or a real-hardware bridge.

The policy receives RGB-D, public camera/own-robot calibration, proprioception
and terminal per-item binary rewards. It does not receive object poses, physical
properties, contact labels, private dynamics rollouts or reference motions. Shell,
apps, plugins, web and policy subagents are disabled. The coordinating chat does
not generate the successful robot actions; maintainer replay scripts only verify
frozen model-authored actions. Private evaluator evidence is outside the policy
filesystem and is not fed back into policy prompts.

The policy can propose batches of up to eight independent candidates. Each gets
its own reset, at most twenty ordinary six-second actions, and a terminal result.
Execution failure locks that trial and forces failure. Historical depth queries
read only previously emitted public RGB-D; their labels cannot enter live plans.
The adapter has fourteen passing tests plus real native-MCP protocol checks.

## Interpretation and remaining work

This is author-side development support, not an additional practice service in
the released task. Original official runtime and isolation limits remain intact.
Historical trial counts include deliberate diagnostic probes, interrupted runs
and failures under the defective evaluator; they are not an unbiased difficulty
or first-attempt success-rate estimate. All raw records are retained.

Successful native sessions save perception evidence and exact action recipes.
No standalone run.sh has yet been produced or verified against the formal
fifteen-second response deadline. The evidence currently establishes online
RGB-D-only per-piece execution on the selected layout, not generalization or a
complete thirteen-piece ordinary submission. Continue the remaining pieces and
keep every success separately reproducible.

Public evidence: current chat outputs/yam-agp-next/verified-sessions and
verified-public-cases.json. Full study records are retained in the author's
yam-agp-next workspace on the validation host. Credentials are excluded from
all exported evidence.
