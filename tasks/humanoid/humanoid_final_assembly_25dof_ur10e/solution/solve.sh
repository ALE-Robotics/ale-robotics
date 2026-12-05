#!/usr/bin/env bash
# Reference solution (dual mode): both items of the task, run in place of the agent by `ale validate` as the same
# unprivileged account, in this order.
#   1. Main's oracle, unchanged: the privileged reference program. It installs assemble.py with its package href/ (the
#      program's modules and its grasp table) and the 256-bit token as .oracle_token; the offline grader compares the
#      token's sha256 with tests/hidden/oracle_token.sha256 and, on a match, gives this submission's cells the
#      privileged reads (get_state_privileged, describe_privileged: the true poses) and the nominal layout. The program
#      moves the arm only through the cell's public calls, like any program.
#   2. The live item: reference/graded_oracle.py connects to the graded episode's service through the agent-side client
#      (~/given/lib: arm.assembly_humanoid.graded.connect_graded), starts the graded episode with the same token (the
#      service compares its sha256 with environment/setup/online/oracle_token.sha256 and, on a match, answers the two
#      privileged reads on the graded episode's own layout), runs reference/assemble.py's solve(cell) on it and finishes
#      it.
# The order matters: the program is frozen when the graded episode starts, so it must be in place first.
set -euo pipefail
HOME_DIR="${ALE_HOME:-/home/user}"
SUB="$HOME_DIR/submission"
HERE="$(cd "$(dirname "$0")" && pwd -P)"
mkdir -p "$SUB"
cp "$HERE/reference/assemble.py" "$SUB/assemble.py"
rm -rf "$SUB/href"
cp -r "$HERE/reference/href" "$SUB/href"
cp "$HERE/reference/oracle_token" "$SUB/.oracle_token"
echo "[reference] submission ready at $SUB" >&2
exec /opt/venv/bin/python3 -I -B "$HERE/reference/graded_oracle.py" --token "$HERE/reference/oracle_token" \
  --program "$HERE/reference/assemble.py" --lib "$HOME_DIR/given/lib"
