#!/usr/bin/env bash
# Privileged reference: replays the plans stored in solution/ref/plans/. They were produced offline by a ground-truth-state
# planner (scripted Wuji grasp, re-orientation and insertion primitives, servo alignment on the true state and roll-back
# search over grasp variants; no refinement backend, see each plan's `_provenance`), using the TRUE hidden start states
# (piece poses and cube offset), the TRUE hidden physics of unit 0 and the TRUE hidden calibration error of each scene
# (the plans pre-compensate the calibration error). It also installs the 256-bit oracle token as .oracle_token: the
# grader compares its sha256 with tests/ref/oracle_token.sha256 and on a match grades this submission on the reference's
# rated items on unit 0 (tests/README.md); a token that does not match changes nothing. The oracle reads only its own
# staged folder and writes the submission; it needs no network and no simulation.
set -euo pipefail
SUB="${ALE_HOME:-/home/user}/submission"
mkdir -p "$SUB/plans"
cp "$(dirname "$0")"/ref/plans/inst_*.json "$SUB/plans/"
cp "$(dirname "$0")"/ref/oracle_token "$SUB/.oracle_token"
echo "[oracle] wrote $(ls "$SUB/plans" | wc -l) plans and the token" >&2
