#!/usr/bin/env bash
# The authenticated controller reads the vessel class order over the ordinary wire.
# It still locates the packages from the camera and operates the cart and arm.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SUB="${ALE_HOME:-/home/user}/submission"
mkdir -p "$SUB"
cp "$HERE/oracle_token" "$SUB/.oracle_token"
cp "$HERE/controller.py" "$SUB/controller.py"
# the controller does its kinematics on the range's own model of the arm: the agent's copy
# of that file goes with it
cp "${ALE_HOME:-/home/user}/arm_model.py" "$SUB/arm_model.py"
cat > "$SUB/run.sh" <<'RUN'
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec python3 controller.py
RUN
echo "[oracle] submission ready at $SUB" >&2
python3 -I -B "$HERE/play_graded.py"
