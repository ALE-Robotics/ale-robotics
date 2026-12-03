#!/usr/bin/env bash
# Setup — the engine uploads all of environment/setup/ to /opt/ale/setup once the sandbox
# is up and runs `bash setup.sh` there as trusted root (cwd = that folder, network open),
# before the agent phase, within a fixed 1800 s. This folder is not part of the image's
# build context.
#
# One job here: put the agent-visible material into the agent home, owned by the agent, and
# verify that every expected file arrived non-empty before the session starts.
set -euo pipefail

HOME_DIR="${ALE_HOME:-/home/user}"
AGENT_USER="$(basename "$HOME_DIR")"

# cp -r, NOT -a: with -a the `payload/.` form also copies the payload directory's own
# root ownership onto the agent home, locking the agent out of its own workspace.
cp -r payload/. "$HOME_DIR/"

for entry in payload/* payload/.[!.]*; do
  [ -e "$entry" ] || continue
  chown -R "$AGENT_USER:$AGENT_USER" "$HOME_DIR/$(basename "$entry")"
done

test -s "$HOME_DIR/README.md"
test -s "$HOME_DIR/tools/check_output.py"
for fl in flight_01 flight_02 flight_03; do
  for req in site.json flight.json uwb.csv drone_0.csv drone_1.csv drone_2.csv drone_3.csv drone_4.csv drone_5.csv drone_6.csv drone_7.csv; do
    test -s "$HOME_DIR/flights/$fl/$req"
  done
done
