#!/usr/bin/env bash
# Setup: trusted root, cwd = this staged folder (root-only while the agent works), before the agent phase.
#   0. closes this folder, then fetches the hidden data's part store (hidden/kit_store/): one archive taken from the
#      benchmark's asset dataset at the commit, with the sha256, the size and the files that hidden_fetch.json pins;
#      hidden_fetch.py checks the archive, its members and its files, and any failure ends the setup here, before
#      anything is staged for the agent;
#   1. stages the givens (payload/given/: the documents of the task, the client libraries, the catalogue, the standard,
#      the requirement specification, the survey pack, the checkers; with the Panda model, the catalogue's meshes and
#      the survey pack's pictures from the image's root-only /opt/msworks-image/given) into the agent home, owned
#      by the agent;
#   2. makes the agent's hand-in folder of every stage (/home/user/handin/<stage-key>/) and its delivery root;
#   3. starts the works service (the image's /opt/msworks) as root with this folder's works.json, the task secret
#      (secret.hex) and the hidden data (hidden/): the service copies what its account needs and drops privileges,
#      detaches itself (stdio on /dev/null) and returns once it serves; then waits for its sockets.
# The grader never reads the agent's copies: verification is separate (task.toml) and tests/ carries its own copy of
# the hidden data (without the part store, which nothing reads at verification), the secret and the works.
set -euo pipefail
# a delivery of a kit holds thousands of files that the works open together: a soft open-file limit far above the
# 1,024 some container runtimes set
ulimit -Sn 65536 2>/dev/null || ulimit -Sn "$(ulimit -Hn)" 2>/dev/null || true
HOME_DIR="${ALE_HOME:-/home/user}"
AGENT_USER="$(basename "$HOME_DIR")"
HERE="$(pwd -P)"
[ -d /opt/msworks/msworks ] || { echo "[setup] the image lacks the works service (/opt/msworks)" >&2; exit 1; }
[ -f "$HERE/secret.hex" ] && [ -f "$HERE/works.json" ] && [ -d "$HERE/hidden" ] || { echo "[setup] incomplete setup folder" >&2; exit 1; }
chmod 700 "$HERE"
chmod 600 "$HERE/secret.hex"
HOME=/root PYTHONNOUSERSITE=1 /opt/venv/bin/python3 -I -B "$HERE/hidden_fetch.py" --pin "$HERE/hidden_fetch.json" --dest "$HERE/hidden"

# the works' two accounts read the works' code and the facilities' assets through POSIX ACL entries (the image's
# folders are root's, mode 0700; image layers do not keep ACLs); the agent's account reads neither
setfacl -R -m u:msworks:rX,u:msparse:rX /opt/msworks /opt/msworks-assets
setpriv --reuid=msworks --regid=msworks --clear-groups test -r /opt/msworks/msworks/service.py \
  || { echo "[setup] the service account cannot read the works" >&2; exit 1; }
setpriv --reuid=msparse --regid=msparse --clear-groups test -r /opt/msworks/mskit/child_main.py \
  || { echo "[setup] the parser account cannot read the works" >&2; exit 1; }
if runuser -u "$AGENT_USER" -- ls /opt/msworks >/dev/null 2>&1; then echo "[setup] the agent can list the works" >&2; exit 1; fi

rm -rf "$HOME_DIR/given"
cp -r payload/given "$HOME_DIR/given"
# the givens the image fetched (the Panda model, the catalogue's meshes, the survey pack's pictures), at their paths
[ -d /opt/msworks-image/given ] && [ "$(find /opt/msworks-image/given -type f | wc -l)" -eq 538 ] \
  || { echo "[setup] the image's fetched givens (/opt/msworks-image/given) are missing or incomplete" >&2; exit 1; }
cp -r /opt/msworks-image/given/. "$HOME_DIR/given/"
chown -R "$AGENT_USER:$AGENT_USER" "$HOME_DIR/given"
chmod -R u+rwX,go-w "$HOME_DIR/given"
for key in requirements hardware-design assembly robot-description control environment behavior; do
  mkdir -p "$HOME_DIR/handin/$key"
done
mkdir -p "$HOME_DIR/works"
chown -R "$AGENT_USER:$AGENT_USER" "$HOME_DIR/handin" "$HOME_DIR/works"
echo "[setup] givens staged in $HOME_DIR/given (owner $AGENT_USER)" >&2

# the service gets the configuration's path and the episode's id by its environment, which only root can read (here
# through a pipe): a command line, which every account can read, holds neither
printf '%s\0' "$HERE/works.json" "${ALE_EPISODE_ID:-}" \
  | env -i PATH=/usr/bin:/bin LANG=C.UTF-8 HOME=/nonexistent /bin/bash -c '
      IFS= read -r -d "" MSWORKS_CONFIG && IFS= read -r -d "" ALE_EPISODE_ID || exit 1
      export MSWORKS_CONFIG ALE_EPISODE_ID
      exec /opt/venv/bin/python3 -I -B /opt/msworks/msworks/run_service.py < /dev/null'
for _ in $(seq 1 240); do [ -S /run/msworks/works.sock ] && break; sleep 0.5; done
[ -S /run/msworks/works.sock ] || { echo "[setup] the works service did not come up" >&2; exit 1; }
echo "[setup] works service listening on /run/msworks/works.sock" >&2
