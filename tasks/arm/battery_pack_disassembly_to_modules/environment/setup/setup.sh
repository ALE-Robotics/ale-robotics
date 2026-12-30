#!/usr/bin/env bash
# Setup: trusted root, cwd = this staged folder, before the agent phase. Stages the givens (the pack series' service
# manual, the tool catalog, the cell's interface document and configuration, the robot's model, the client library,
# the commissioning launcher and the example program) into the agent home, owned by the agent, and starts the
# commissioning service (below). The grader never reads these copies: verification is separate (task.toml), and a
# program under test is given nothing but its own submission folder.
# Dynamic-only: packages, the robot's model and the commissioning service's program live in environment/Dockerfile.
set -euo pipefail
HOME_DIR="${ALE_HOME:-/home/user}"
AGENT_USER="$(basename "$HOME_DIR")"
# cp -r, NOT -a: with -a the `payload/.` form also copies the payload directory's own root ownership onto the agent
# home, locking the agent out of its own workspace.
cp -r payload/. "$HOME_DIR/"
# the robot's description as NVIDIA's asset library ships it (USD), beside the task's own summary of it
if [ -d /opt/assets/isaac/Isaac/Robots/UniversalRobots/ur20 ]; then
  mkdir -p "$HOME_DIR/given/robot"
  cp -r /opt/assets/isaac/Isaac/Robots/UniversalRobots/ur20 "$HOME_DIR/given/robot/ur20_usd"
fi
for entry in payload/* payload/.[!.]*; do
  [ -e "$entry" ] || continue
  chown -R "$AGENT_USER:$AGENT_USER" "$HOME_DIR/$(basename "$entry")"
done
mkdir -p "$HOME_DIR/submission" && chown "$AGENT_USER:$AGENT_USER" "$HOME_DIR/submission"
echo "[setup] givens staged in $HOME_DIR (owner $AGENT_USER)" >&2

# The commissioning service: the cell on its development packs (never a graded pack). The image installs it under
# /opt/packcell-commission for the account `packcell` only; setup starts it now, to run through the agent's session,
# under a loop that restarts it should it ever exit. The agent reaches it through the socket
# /run/packcell/commission.sock (given/lib/packcell_client.py, ~/commission/run_session.py): the cell's public
# actions on a fixed number of sessions, one at a time; no ground truth, no credit. A session starts Isaac Sim on the
# sandbox's GPU; the first one also compiles the renderer's shaders (a few minutes).
SERVICE=/opt/packcell-commission
[ -f "$SERVICE/commissiond.py" ] || { echo "[setup] the image lacks the commissioning service ($SERVICE)" >&2; exit 1; }
install -d -o packcell -g packcell -m 755 /run/packcell
rm -f /run/packcell/commission.sock
test "$(id -u)" -eq 0
chmod -R go-rwx online
test -f online/episode.json
if ! id -u packgrade >/dev/null 2>&1; then
    useradd --system --user-group --no-create-home --home-dir /var/lib/packgrade --shell /usr/sbin/nologin packgrade
fi
test "$(id -u packgrade)" != "$(id -u packcell)"
test "$(id -u packgrade)" != "$(id -u "$AGENT_USER")"
install -d -o root -g packgrade -m 0750 /opt/pack-grade
install -d -o root -g packgrade -m 0750 /opt/pack-grade/cell /opt/pack-grade/cell/packcell
install -o root -g packgrade -m 0640 online/cell/*.py /opt/pack-grade/cell/
install -o root -g packgrade -m 0640 online/cell/packcell/*.py /opt/pack-grade/cell/packcell/
install -o root -g packgrade -m 0640 online/grader_config.json /opt/pack-grade/
install -o root -g root -m 0600 online/service.json online/episode.json online/graded_service.py /opt/pack-grade/
install -d -o packgrade -g packgrade -m 0700 /var/lib/packgrade /var/lib/packgrade/{home,kit,tmp,optix,warp}
install -d -o root -g packcell -m 0750 /opt/pack-practice
install -o root -g packcell -m 0640 online/{practice_guard,graded_service}.py /opt/pack-practice/
rm -f /run/packcell/practice_closed
setsid runuser -u packcell -- env HOME=/var/lib/packcell PACKCELL_STATE_DIR="$SERVICE/state" \
    OMNI_KIT_ACCEPT_EULA=YES ACCEPT_EULA=Y PRIVACY_CONSENT=Y OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
    NVIDIA_DRIVER_CAPABILITIES="${NVIDIA_DRIVER_CAPABILITIES:-}" NVIDIA_VISIBLE_DEVICES="${NVIDIA_VISIBLE_DEVICES:-}" \
    /opt/venv/bin/python3 -I -B /opt/pack-practice/practice_guard.py </dev/null >>/var/lib/packcell/commission.log 2>&1 &
for _ in $(seq 1 60); do [ -S /run/packcell/commission.sock ] && break; sleep 0.5; done
test -S /run/packcell/commission.sock
/opt/venv/bin/python3 -I -B /opt/pack-grade/graded_service.py --config /opt/pack-grade/service.json
