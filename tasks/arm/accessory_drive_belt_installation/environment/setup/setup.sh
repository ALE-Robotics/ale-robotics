#!/usr/bin/env bash
# Setup: trusted root, cwd = this staged folder, before the agent phase. Stages the givens (the cell documents, the
# client library, the parts catalogue and the example program) into the agent home, owned by the agent. The grader
# never reads these copies: verification is separate (task.toml), and tests/test.sh builds the grader's own ROOT-OWNED read-only
# copy of the same givens in the fresh verifier sandbox, from tests/setup_payload/ (a byte copy of payload/ here: change
# both together, then tests/given_hashes.json) and the image's robot model (/opt/task-assets/panda).
# Dynamic-only: packages and the robot model live in environment/Dockerfile.
set -euo pipefail
HOME_DIR="${ALE_HOME:-/home/user}"
AGENT_USER="$(basename "$HOME_DIR")"
cp -r payload/. "$HOME_DIR/"
if [ -d /opt/task-assets/panda ]; then
  mkdir -p "$HOME_DIR/given"
  cp -r /opt/task-assets/panda "$HOME_DIR/given/panda"
fi
for entry in payload/* payload/.[!.]*; do
  [ -e "$entry" ] || continue
  chown -R "$AGENT_USER:$AGENT_USER" "$HOME_DIR/$(basename "$entry")"
done
mkdir -p "$HOME_DIR/submission" && chown "$AGENT_USER:$AGENT_USER" "$HOME_DIR/submission"
echo "[setup] givens staged in $HOME_DIR (owner $AGENT_USER)" >&2


# Only the client belongs in the agent's account. The protected cell is read-only for the service.
test "$(id -u)" = 0
if ! id -u beltgrade >/dev/null 2>&1; then
  useradd --system --no-create-home --shell /usr/sbin/nologin beltgrade
fi
chmod -R go-rwx online
install -d -o root -g beltgrade -m 0750 /opt/arb-belt /opt/arb-belt/cell /opt/arb-belt/cell/beltcell
install -o root -g beltgrade -m 0640 online/cell/beltcell/*.py /opt/arb-belt/cell/beltcell/
install -o root -g beltgrade -m 0640 online/cell/belt_session.py online/cell/grader_config.json /opt/arb-belt/cell/
install -o "$AGENT_USER" -g "$(id -gn "$AGENT_USER")" -m 0644 graded_belt.py "$HOME_DIR/graded_belt.py"
python3 -I -B online/graded_service.py --config online/service.json
