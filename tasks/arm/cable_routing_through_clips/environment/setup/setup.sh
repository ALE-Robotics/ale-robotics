#!/usr/bin/env bash
# Setup — runs as trusted root, cwd = this staged folder (/opt/ale/setup, root-only), before the agent phase:
# stage the agent-visible payload (the commissioning client and runner, the wire skeleton, the
# session-time script) into the agent home, write the session's time stamp, and start the graded
# episode's service and the commissioning service. Nothing hidden is in the payload.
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
# session starts, in a folder that is root's, so that the agent's account can read it and cannot change or replace it.
install -d -o root -g root -m 755 /run/session
date -u +%s > /run/session/start
chown root:root /run/session/start && chmod 0444 /run/session/start

# The dual mode (experiment): the graded episode's service (online/graded_service.py), ONE board of the grader's hidden
# set (online/episode.json: its seed) that the agent routes itself through ~/commission/client.py's connect_graded().
# It runs the grader's own cell: /opt/arb-online/cell holds the image's copies of the simulator, its wire and the
# cameras' renderer (/opt/harness-commission: byte copies of tests/), and /opt/arb-online/render the cameras' render
# bundle, both readable by the service's account only (root:cablegrade 0750 / 0640: the cell's process and its render
# process read them after the privilege drop); the worker checks the cell against online/service.json's digests (the
# grader's). Started as root, it reads the board, drops to its own account `cablegrade` (environment/Dockerfile), stages
# the board once to check it, and serves through /run/harnesscell-graded/graded.sock; it writes the episode's record,
# its call log and the submission folder frozen at the graded start (or at the close of the start window) to
# /var/lib/arb-online (owner cablegrade, 0700), which task.toml declares an artifact and tests/verify.py grades. The
# command returns once the service serves. Practice ends when the graded episode starts (O13): the start writes
# /run/harnesscell-graded/flags/started, and the commissioning service below ends its boards and refuses every request
# once that flag exists; checked here: the commissioning account sees the flag's directory and the flag is not set.
GRADED="$PWD/online"
id -u cablegrade > /dev/null 2>&1 || { echo "[setup] the image lacks the account cablegrade" >&2; exit 1; }
chown -R root:root "$GRADED"
chmod -R go-rwx "$GRADED"
rm -rf /opt/arb-online
install -d -o root -g cablegrade -m 0750 /opt/arb-online /opt/arb-online/cell /opt/arb-online/render
for f in harness_sim.py harness_env.py harness_render.py harness_scene.py harness_geom.py harness_parts.py \
         harness_looks.py harness_look.json; do
  install -o root -g cablegrade -m 0640 "/opt/harness-commission/$f" "/opt/arb-online/cell/$f"
done
for f in /opt/task-assets/payload/render/*; do
  install -o root -g cablegrade -m 0640 "$f" "/opt/arb-online/render/$(basename "$f")"
done
env -i PATH=/opt/venv/bin:/usr/bin:/bin LANG=C.UTF-8 HOME=/nonexistent \
    /opt/venv/bin/python3 -I -B "$GRADED/graded_service.py" --config "$GRADED/service.json" < /dev/null > /dev/null 2>&1 \
  || { echo "[setup] the graded episode's service did not come up (/var/lib/arb-online/service.log)" >&2; exit 1; }
[ -S /run/harnesscell-graded/graded.sock ] || { echo "[setup] the graded episode's service has no socket" >&2; exit 1; }
runuser -u harnessbench -- test -d /run/harnesscell-graded/flags -a -x /run/harnesscell-graded/flags \
    -a ! -e /run/harnesscell-graded/flags/started \
  || { echo "[setup] the practice flag's directory is not as the commissioning service needs it" >&2; exit 1; }
! runuser -u "$AGENT_USER" -- cat /opt/arb-online/cell/harness_env.py > /dev/null 2>&1 \
  || { echo "[setup] the service's cell copy is readable by the agent's account" >&2; exit 1; }
echo "[setup] graded episode's service listening on /run/harnesscell-graded/graded.sock" >&2


# The commissioning service (environment/commission_service, installed by the image at /opt/harness-commission,
# readable by its own account only): started here, as that account, with a fixed environment and PATH (no
# agent-writable directory on it), detached, restarted if it ever exits. It is not started in the grading sandbox:
# this script does not run there.
SERVICE=/opt/harness-commission
install -d -o harnessbench -g harnessbench -m 755 /run/harnessbench
rm -f /run/harnessbench/commission.sock
setsid runuser -u harnessbench -- /usr/bin/env -i HOME="$SERVICE/state" TMPDIR="$SERVICE/state" \
  PATH=/opt/venv/bin:/usr/bin:/bin LANG=C.UTF-8 MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa OMP_NUM_THREADS=1 \
  LP_NUM_THREADS=4 MESA_SHADER_CACHE_DISABLE=true PYTHONDONTWRITEBYTECODE=1 HARNESS_RENDER_DIR=/opt/task-assets/payload/render \
  /bin/bash -c 'cd /opt/harness-commission/state && while :; do /opt/venv/bin/python3 -B -s /opt/harness-commission/commissiond.py; /usr/bin/sleep 2; done' \
  < /dev/null > /dev/null 2>&1 &
for _ in $(seq 1 60); do [ -S /run/harnessbench/commission.sock ] && break; sleep 0.5; done
[ -S /run/harnessbench/commission.sock ] || { echo "[setup] the commissioning service did not come up" >&2; exit 1; }
