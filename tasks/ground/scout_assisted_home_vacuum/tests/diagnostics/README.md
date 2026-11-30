# Two-slip dispatch | reviewer notes

The participant contract is [instruction.md](../../instruction.md). Grade the fraction
of six fresh homes where the entire job was physically completed; partial progress
is diagnostic. V6's Astra scores and the [earlier V7 pilot](v7-results.json) do not
measure this revision.

The work slips are independent. On the same geometry, `--order-key 0` through
`--order-key 3` produce all four combinations while keeping the initial instruction,
floor material, dirt and camera positions identical. A segmentation pass on the actual
pre-action camera scene checks the visible ink; it is never a participant observation.
The verifier tracks removal times, mat entries, subsequent docking and protected
powder independently of what the participant reports.

From the task directory, with the pinned packages and Mesa OSMesa:

```sh
python tests/diagnostics/test_task.py -v
python tests/diagnostics/ego_reference.py --seeds 617 804 2110 5201 5202 5203
python tests/diagnostics/ego_reference.py --seeds 617 --order-key 3
python tests/diagnostics/replay_ego.py
```

The author pilot uses map geometry and pose for navigation. It must read both ink
colors from rendered pixels, file real frames, and execute ordinary physical actions.
It is a feasibility witness only. The normal agent and the unprivileged reference
run through the same public RGB/odometry interface. Neither gets to call this pilot.
Native acceptance requires measuring the unprivileged submission; do not substitute
a map-assisted result for it or normalize to a non-completing baseline.
