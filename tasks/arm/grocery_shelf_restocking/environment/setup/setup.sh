#!/usr/bin/env bash
# Setup — runs as trusted root, cwd = this staged folder (/opt/ale/setup, root-only), before the agent phase:
# stage the agent-visible payload (the equipment sheets, the commissioning bays' measured values, the commissioning
# client and runners, the wire skeleton, the session-time script) into the agent home, write the session's time stamp,
# start the graded episode's service (dual mode) and the commissioning service. The only hidden material in this folder
# is online/episode.json (the graded episode), which only the graded episode's worker reads.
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

# The dual mode (experiment, never merged into main): the graded episode's service (online/graded_service.py), ONE
# episode of the grader's hidden set (online/episode.json) that the agent restocks itself through
# ~/commission/client.py's connect_graded(). It runs the grader's own cell: online/cell/ holds byte copies of the
# grader's simulator, cameras and credit rule, which the service checks against online/service.json's digests and
# copies into a folder only its account can read (/run/shelfbench-graded/cell). Started as root, it reads the episode,
# then serves as its own account `shelfgrade` (environment/Dockerfile: not the commissioning service's `shelfbench`,
# whose group it holds only to read the cameras' render bundle) through /run/shelfbench-graded/graded.sock and writes
# the episode's record, and the submission folder frozen at the graded start (or at the close of the start window), to
# /var/lib/arb-online (owner shelfgrade, 0700), which task.toml declares an artifact and tests/verify.py grades. It
# starts after the session's time stamp, so that session_time.sh never shows more of the start window than the service
# grants. The command returns once the service serves (its first worker builds the graded episode once, checks its
# first observation and closes it: about 20 s). Commissioning ends when the graded episode starts (O13): the start
# writes /run/shelfbench-graded/flags/started, and the commissioning service below ends its benches and refuses every
# request once that flag exists; checked here: the commissioning account sees the flag's directory and the flag is not
# set.
GRADED="$PWD/online"
id -u shelfgrade > /dev/null 2>&1 || { echo "[setup] the image lacks the account shelfgrade" >&2; exit 1; }
chown -R root:root "$GRADED"
chmod -R go-rwx "$GRADED"
env -i PATH=/opt/venv/bin:/usr/bin:/bin LANG=C.UTF-8 HOME=/nonexistent \
    /opt/venv/bin/python3 -I -B "$GRADED/graded_service.py" --config "$GRADED/service.json" < /dev/null > /dev/null 2>&1 \
  || { echo "[setup] the graded episode's service did not come up (/var/lib/arb-online/service.log)" >&2; exit 1; }
[ -S /run/shelfbench-graded/graded.sock ] || { echo "[setup] the graded episode's service has no socket" >&2; exit 1; }
runuser -u shelfbench -- test -d /run/shelfbench-graded/flags -a -x /run/shelfbench-graded/flags \
    -a ! -e /run/shelfbench-graded/flags/started \
  || { echo "[setup] the commissioning flag's directory is not as the commissioning service needs it" >&2; exit 1; }
echo "[setup] graded episode's service listening on /run/shelfbench-graded/graded.sock" >&2

# The commissioning service (environment/commission_service, installed by the image at /opt/shelfbench-commission,
# readable by its own account only): started here, as that account, from its own launcher (the environment and the
# restart loop are in start.sh, in the service's folder), detached, restarted if it ever exits. It is not started in
# the grading sandbox: this script does not run there.
install -d -o shelfbench -g shelfbench -m 755 /run/shelfbench
rm -f /run/shelfbench/commission.sock
setsid runuser -u shelfbench -- /usr/bin/env -i PATH=/usr/bin:/bin /bin/bash /opt/shelfbench-commission/start.sh \
  < /dev/null > /dev/null 2>&1 &
for _ in $(seq 1 120); do [ -S /run/shelfbench/commission.sock ] && break; sleep 0.5; done
[ -S /run/shelfbench/commission.sock ] || { echo "[setup] the commissioning service did not come up" >&2; exit 1; }
