#!/usr/bin/env bash
# Setup — runs as trusted root, cwd = this staged folder (/opt/ale/setup, root-only), before the agent phase:
# stage the agent-visible payload (the simulator, the practice units, the practice grader, the wire skeleton, the
# session-time script, the graded episode's client) into the agent home, write the session's time stamp, and start the
# graded episode's service. Nothing hidden is in the payload.
set -euo pipefail
umask 022
export HOME=/root PYTHONNOUSERSITE=1
unset PYTHONPATH PYTHONSTARTUP

HOME_DIR="${ALE_HOME:-/home/user}"
AGENT_USER="$(basename "$HOME_DIR")"

# cp -r, NOT -a: with -a the `payload/.` form also copies the payload directory's own root ownership
# onto the agent home, locking the agent out of its own workspace.
cp -r payload/. "$HOME_DIR/"
for entry in payload/* payload/.[!.]*; do
  [ -e "$entry" ] || continue
  chown -R "$AGENT_USER:$AGENT_USER" "$HOME_DIR/$(basename "$entry")"
done
mkdir -p "$HOME_DIR/submission" && chown "$AGENT_USER:$AGENT_USER" "$HOME_DIR/submission"

# The session's time stamp (session_time.sh in the agent's home reads it): written now, moments before the agent's
# session starts and before the graded episode's service starts, in a folder that is root's, so that the agent's
# account can read it and cannot change or replace it.
install -d -o root -g root -m 755 /run/session
date -u +%s > /run/session/start
chown root:root /run/session/start && chmod 0444 /run/session/start

# The dual mode (experiment): the graded episode's service (online/graded_service.py), ONE episode of the grader's
# hidden set (online/episode.json: a hidden unit and its seed) that the agent plays itself through
# ~/graded/client.py's connect_graded(). It runs the grader's own cell: /opt/arb-online/cell holds the payload's copies
# of the simulator, the environment, the episode's credit and the cameras' renderer (byte copies of tests/), readable
# by the service's account only (root:doorgrade 0750 / 0640: the render process re-reads its modules after the
# privilege drop); the worker checks them against online/service.json's digests (the grader's). Started as root, it
# reads the episode, drops to its own account `doorgrade` (environment/Dockerfile), builds the episode once to check
# it, and serves through /run/doorcell-graded/graded.sock; it writes the episode's record, its call log and the
# submission folder frozen at the graded start (or at the close of the start window) to /var/lib/arb-online (owner
# doorgrade, 0700), which task.toml declares an artifact and tests/verify.py grades. The command returns once the
# service serves. A separate verifier never runs this script, so no service runs where the controller is graded.
GRADED="$PWD/online"
id -u doorgrade > /dev/null 2>&1 || { echo "[setup] the image lacks the account doorgrade" >&2; exit 1; }
chown -R root:root "$GRADED"
chmod -R go-rwx "$GRADED"
rm -rf /opt/arb-online
install -d -o root -g doorgrade -m 0750 /opt/arb-online /opt/arb-online/cell
for f in door_sim.py door_env.py episode.py door_render.py door_scene.py door_parts.py door_geom.py door_looks.py \
         door_look.json; do
  install -o root -g doorgrade -m 0640 "payload/$f" "/opt/arb-online/cell/$f"
done
env -i PATH=/opt/venv/bin:/usr/bin:/bin LANG=C.UTF-8 HOME=/nonexistent \
    /opt/venv/bin/python3 -I -B "$GRADED/graded_service.py" --config "$GRADED/service.json" < /dev/null > /dev/null 2>&1 \
  || { echo "[setup] the graded episode's service did not come up (/var/lib/arb-online/service.log)" >&2; exit 1; }
[ -S /run/doorcell-graded/graded.sock ] || { echo "[setup] the graded episode's service has no socket" >&2; exit 1; }
! runuser -u "$AGENT_USER" -- cat /opt/arb-online/cell/door_sim.py > /dev/null 2>&1 \
  || { echo "[setup] the service's cell copy is readable by the agent's account" >&2; exit 1; }
echo "[setup] graded episode's service listening on /run/doorcell-graded/graded.sock" >&2
