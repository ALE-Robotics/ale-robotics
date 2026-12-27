#!/usr/bin/env bash
# The reference solution. `ale validate` uploads solution/ to ~/.ale-solution and runs `bash solve.sh` there in
# place of the agent, as the same unprivileged account, under the same timeout and network.
#
# The token unlocks plate registration on a charged image. Every prediction
# and program still follows the normal measurement and submission path.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1
exec python3 calibrate/run.py
