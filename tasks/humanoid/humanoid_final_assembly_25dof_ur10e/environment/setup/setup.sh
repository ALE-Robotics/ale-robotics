#!/usr/bin/env bash
# Setup: trusted root, cwd = this staged folder (/opt/ale/setup, root-only while the agent works), before the agent
# phase. Two jobs:
# (1) The givens (as on main): the packing list, the units' files, the fixtures, the cell documents, the robot models and
#     the cell library, and the cameras' scenery, staged into the agent home, owned by the agent. The scoring stage never
#     reads these copies: it runs in a separate sandbox (task.toml) and builds its own root-owned read-only copy of the
#     same givens from the image's task assets and a byte copy of payload/ here (tests/setup_payload/; change both
#     together, then tests/given_hashes.json). Dynamic-only: packages live in environment/Dockerfile.
# (2) The graded episode's service (dual mode, experimental; online/): the dedicated lab account `arbcell` (created here,
#     so the image stays as main builds it); the offline grader's cell code (online/cell, a byte copy of the grader's
#     tests/arm, tests/render_seam and tests/cell_roots.py) at /opt/arb-online/cell; a root-owned copy of the givens at
#     /opt/arb-online/payload, built as tests/test.sh builds the grader's /opt/arb (payload/ and the image's task assets;
#     the service checks it against the grader's given_hashes.json); the cell's hidden kit (online/fetch_kit.py:
#     downloaded while setup still has network, with the grader's pin, grader_config.json hidden_gt) at
#     /opt/arb-online/gt; all three root:arbcell 0750 / 0640, which the agent's account cannot read. Then
#     online/graded_server.py, which reads the hidden graded episode (online/graded_episode.json) as root, drops to
#     `arbcell` and serves /run/arb-graded/graded.sock. The episode's record goes to /var/lib/arb-online (the lab
#     account's, 0700: the agent can neither read nor write it; a declared artifact, scored by tests/verify.py in the
#     separate verifier), the cell's camera frames to /var/lib/arb-online-work (the lab account's, 0700, not collected).
#     At the earlier of the graded start (before it is charged) and the preparation window's close, the service's root
#     supervisor freezes the agent's program (/home/user/submission -> /var/lib/arb-online/submission_snapshot), the copy
#     the verifier grades as the program item. The command returns once the service serves (or fails setup). There is no
#     practice facility.
set -euo pipefail
HOME_DIR="${ALE_HOME:-/home/user}"
AGENT_USER="$(basename "$HOME_DIR")"
ASSETS=/opt/task-assets/payload
# the large givens and the cameras' scenery (render/) come from the image (environment/Dockerfile, task assets)
[ -d "$ASSETS" ] || { echo "[setup] $ASSETS missing: the image was built without its task assets" >&2; exit 1; }
[ -d payload ] || { echo "[setup] payload/ missing next to setup.sh" >&2; exit 1; }
cp -r payload/. "$HOME_DIR/"
cp -r "$ASSETS/." "$HOME_DIR/"
for entry in payload/* payload/.[!.]* "$ASSETS"/*; do
  [ -e "$entry" ] || continue
  chown -R "$AGENT_USER:$AGENT_USER" "$HOME_DIR/$(basename "$entry")"
done
mkdir -p "$HOME_DIR/submission" && chown "$AGENT_USER:$AGENT_USER" "$HOME_DIR/submission"
echo "[setup] givens staged in $HOME_DIR (owner $AGENT_USER)" >&2

# (2) the graded episode's service
LAB_USER=arbcell
SERVICE_DIR=/opt/arb-online
PY=/opt/venv/bin/python3
SETUP_DIR="$(pwd -P)"
umask 022
for f in online/graded_server.py online/graded_cell.py online/fetch_kit.py online/graded_config.json \
         online/graded_episode.json online/grader_config.json online/given_hashes.json online/oracle_token.sha256 \
         online/cell/cell_roots.py online/cell/render_seam/twin_worker.py online/cell/arm/assembly_humanoid/server.py; do
  [ -f "$f" ] || { echo "[setup] online/ is incomplete: $f is missing" >&2; exit 1; }
done
id -u "$LAB_USER" >/dev/null 2>&1 || \
  useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$LAB_USER"
if id -nG "$AGENT_USER" | tr ' ' '\n' | grep -qx "$LAB_USER"; then
  echo "[setup] $AGENT_USER is in group $LAB_USER" >&2; exit 1
fi
chmod 0700 online
chmod 0600 online/*.json online/*.sha256
rm -rf "$SERVICE_DIR"
install -d -o root -g root -m 0755 "$SERVICE_DIR"
# the cell's code and the root-owned copy of the givens: root:arbcell, directories 0750, files 0640
cp -r online/cell "$SERVICE_DIR/cell"
find "$SERVICE_DIR/cell" -name '__pycache__' -type d -prune -exec rm -rf {} +
mkdir -p "$SERVICE_DIR/payload"
cp -r payload/. "$SERVICE_DIR/payload/"
cp -r "$ASSETS/." "$SERVICE_DIR/payload/"
for d in "$SERVICE_DIR/cell" "$SERVICE_DIR/payload"; do
  chown -R "root:$LAB_USER" "$d"
  find "$d" -type d -exec chmod 0750 {} +
  find "$d" -type f -exec chmod 0640 {} +
done
env -i PATH=/opt/venv/bin:/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 HOME=/root \
  ${ARB_HIDDEN_GT_TARBALL:+ARB_HIDDEN_GT_TARBALL="$ARB_HIDDEN_GT_TARBALL"} \
  "$PY" -I -B "$SETUP_DIR/online/fetch_kit.py" --grader-config "$SETUP_DIR/online/grader_config.json" \
  --dest "$SERVICE_DIR/gt" --receipt "$SERVICE_DIR/gt.receipt.json" --group "$LAB_USER" </dev/null
install -d -o root -g root -m 0755 /run/arb-graded
install -d -o "$LAB_USER" -g "$LAB_USER" -m 0700 /var/lib/arb-online
install -d -o "$LAB_USER" -g "$LAB_USER" -m 0700 /var/lib/arb-online-work
umask 077
# Returns once the service serves (the daemon is detached, its stdio on /dev/null) or fails setup. The numerics pins
# are the image's and tests/test.sh's (the cell's physics must run on the same kernels as the offline grader's); the
# service sets them again for its worker and the camera worker from graded_config.json.
if ! env -i PATH=/opt/venv/bin:/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 HOME=/nonexistent \
    OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256 NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR" \
    "$PY" -I -B "$SETUP_DIR/online/graded_server.py" --config "$SETUP_DIR/online/graded_config.json" </dev/null; then
  echo "[setup] the graded episode's service did not come up; its logs:" >&2
  tail -n 40 /var/lib/arb-online/service.log /var/lib/arb-online/supervisor.log >&2 || true
  exit 1
fi
echo "[setup] the graded episode's service is up (/run/arb-graded/graded.sock)" >&2
