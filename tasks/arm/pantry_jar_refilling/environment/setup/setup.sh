#!/usr/bin/env bash
# Setup — runs as trusted root, cwd = this staged folder (/opt/ale/setup, root-only), before the agent phase:
# stage the agent-visible payload (the equipment sheets, the benches' measured jar values, the commissioning client
# and runner, the wire skeleton, the session-time script) into the agent home, write the session's time stamp, and
# start the commissioning service. Nothing hidden is in this folder.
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

# The session's time stamp (session_time.sh in the agent's home reads it): written now, a few minutes before the
# agent's session starts, in a folder that is root's, so that the agent's account can read it and cannot change or
# replace it (a root-owned file in the agent's own home could be renamed away and written anew).
install -d -o root -g root -m 755 /run/session
date -u +%s > /run/session/start
chown root:root /run/session/start && chmod 0444 /run/session/start

# The commissioning service (environment/commission_service, installed by the image at /opt/jarbench-commission,
# readable by its own account only): started here, as that account, from its own launcher (the environment and the
# restart loop are in start.sh, in the service's folder), detached, restarted if it ever exits. It is not started in
# the grading sandbox: this script does not run there.
install -d -o jarbench -g jarbench -m 755 /run/jarbench
rm -f /run/jarbench/commission.sock
setsid runuser -u jarbench -- /usr/bin/env -i PATH=/usr/bin:/bin /bin/bash /opt/jarbench-commission/start.sh \
  < /dev/null > /dev/null 2>&1 &
for _ in $(seq 1 120); do [ -S /run/jarbench/commission.sock ] && break; sleep 0.5; done
[ -S /run/jarbench/commission.sock ] || { echo "[setup] the commissioning service did not come up" >&2; exit 1; }
