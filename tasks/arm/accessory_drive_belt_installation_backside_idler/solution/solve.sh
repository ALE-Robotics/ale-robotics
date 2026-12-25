#!/usr/bin/env bash
# The reference solution (token-privileged): the fitting program of solution/oracle/ with the engine's pose read from
# the cell's privileged call, which the grader answers only for a submission carrying the token whose sha256 is
# tests/hidden/oracle_token.sha256. Installed as the submission and graded through the agent's interface like any
# program (the same launcher, wire, client, cameras, sensors, safety watch and budgets).
set -euo pipefail
HOME_DIR="${ALE_HOME:-/home/user}"
SUB="$HOME_DIR/submission"
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$SUB"
cp "$HERE"/oracle/*.py "$SUB/"
cp "$HERE/oracle_token" "$SUB/.oracle_token"
echo "[oracle] submission ready at $SUB" >&2
python3 -I -B "$HERE/play_graded.py"
