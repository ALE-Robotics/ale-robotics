#!/usr/bin/env bash
set -euo pipefail

HOME_DIR="${ALE_HOME:-/home/user}"
AGENT_USER="$(basename "$HOME_DIR")"
AGENT_GROUP="$(id -gn "$AGENT_USER")"
HERE="$(cd -- "$(dirname -- "$0")" && pwd)"

install -d -o "$AGENT_USER" -g "$AGENT_GROUP" "$HOME_DIR/given" "$HOME_DIR/submission"
install -o "$AGENT_USER" -g "$AGENT_GROUP" -m 0644 \
  /opt/curtain/robot_description/mobile_fr3_duo.urdf \
  /opt/curtain/robot_description/calibration.json \
  "$HOME_DIR/given/"

test "$(id -u)" = 0
if ! id -u curtaingrade >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin curtaingrade
fi
chmod -R go-rwx "$HERE/online"
install -d -o root -g curtaingrade -m 0750 /opt/arb-curtain /opt/arb-curtain/cell
install -o root -g curtaingrade -m 0640 \
  "$HERE/online/cell/curtain_session.py" \
  "$HERE/online/cell/eval_scene.py" \
  "$HERE/online/cell/curtain_scoring.py" \
  "$HERE/online/cell/grader_config.json" \
  /opt/arb-curtain/cell/
install -o "$AGENT_USER" -g "$AGENT_GROUP" -m 0644 "$HERE/graded_curtain.py" "$HOME_DIR/graded_curtain.py"
/opt/venv/bin/python3 -I -B "$HERE/online/graded_service.py" --config "$HERE/online/service.json"
