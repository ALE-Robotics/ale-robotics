#!/usr/bin/env bash
# Setup: trusted root, cwd = this staged folder, before the agent phase. Stages the givens (the robot's handbook, the
# station's API, the site briefing, the camera datasheet, the calibration site's pages, the client library, the example
# program and the practice launcher) into the agent home, owned by the agent, and starts the practice ground (below).
# The grader never reads these copies: verification is separate (task.toml), and tests/test.sh builds the grader's own
# ROOT-OWNED read-only copy of the same givens in the fresh verifier sandbox, from tests/setup_payload/ (a byte copy of
# payload/ here: change both together, then tests/given_hashes.json). Precedent:
# quadruped_hazardous_plant_inspection/environment/setup/setup.sh (this task has no render bundle).
# Dynamic-only: packages and the practice ground's program and site packages live in environment/Dockerfile.
set -euo pipefail
HOME_DIR="${ALE_HOME:-/home/user}"
AGENT_USER="$(basename "$HOME_DIR")"
cp -r payload/. "$HOME_DIR/"
for entry in payload/* payload/.[!.]*; do
  [ -e "$entry" ] || continue
  chown -R "$AGENT_USER:$AGENT_USER" "$HOME_DIR/$(basename "$entry")"
done
mkdir -p "$HOME_DIR/submission" && chown "$AGENT_USER:$AGENT_USER" "$HOME_DIR/submission"
echo "[setup] givens staged in $HOME_DIR (owner $AGENT_USER)" >&2

# Dual mode (experimental): the graded episode's service (online/graded_service.py), ONE episode of the grader's fixed
# hidden set (online/episode.json and its site package, root-only here) that the agent plays itself through
# voidcell.graded.connect_graded(). It runs the grader's own cell: the image's practice ground holds byte copies of
# tests/voidcell and tests/voidscore (/opt/voidcell-practice/voidcell, its voidscore/ folder), copied here, before any
# other account runs, to /opt/voidgrade with the privileged reference program (online/reference, a byte copy of
# tests/reference, which the oracle's token unlocks) and the graded site's plate bundle (online/fetch_plates.py: the
# grader's pinned tarball, downloaded while setup still has network; only that site's bundle is kept), owned by root and
# readable by the service's account `voidgrade` only (the worker checks every file of the cell against
# online/cell_manifest.json before it imports the cell). Started as root, it builds the episode, then serves as
# `voidgrade` (environment/Dockerfile: not the practice ground's `voidcell`) through /run/voidgrade/graded.sock and
# writes the episode's record to /var/lib/arb-online (owner voidgrade, 0700), which task.toml declares an artifact and
# tests/verify.py scores. The program freezes at the earlier of the graded start and the start window's close: the
# service's root supervisor copies /home/user/submission into /var/lib/arb-online/submission_snapshot. The command
# returns once the service serves. Practice ends when the graded episode starts (O13): the start writes
# /run/voidgrade/flags/started, and the practice ground below ends its episodes and refuses new ones once that flag
# exists; checked here: the practice ground's account sees the flag's directory and the flag is not set.
GRADED="$PWD/online"
CELL_ROOT=/opt/voidgrade
PRACTICE_CELL=/opt/voidcell-practice/voidcell
id -u voidgrade > /dev/null 2>&1 || { echo "[setup] the image lacks the account voidgrade" >&2; exit 1; }
[ -d "$PRACTICE_CELL/voidscore" ] || { echo "[setup] the image lacks the practice ground's cell" >&2; exit 1; }
chown -R root:root "$GRADED"
chmod -R go-rwx "$GRADED"
rm -rf "$CELL_ROOT"
install -d -o root -g voidgrade -m 750 "$CELL_ROOT"
cp -r "$PRACTICE_CELL" "$CELL_ROOT/voidcell"
mv "$CELL_ROOT/voidcell/voidscore" "$CELL_ROOT/voidscore"
cp -r "$GRADED/reference" "$CELL_ROOT/reference"
find "$CELL_ROOT" -name '__pycache__' -type d -prune -exec rm -rf {} +
env -i PATH=/opt/venv/bin:/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 HOME=/root \
    ${ARB_HIDDEN_PLATES_TARBALL:+ARB_HIDDEN_PLATES_TARBALL="$ARB_HIDDEN_PLATES_TARBALL"} \
    /opt/venv/bin/python3 -I -B "$GRADED/fetch_plates.py" --cell-config "$GRADED/cell_config.json" \
    --episode "$GRADED/episode.json" --manifest "$GRADED/cell_manifest.json" --cell-root "$CELL_ROOT" \
    --dest "$CELL_ROOT/plates" --receipt "$CELL_ROOT/plates.receipt.json" --group voidgrade < /dev/null
chown -R root:voidgrade "$CELL_ROOT"
find "$CELL_ROOT" -type d -exec chmod 750 {} +
find "$CELL_ROOT" -type f -exec chmod 640 {} +
chmod 600 "$CELL_ROOT/plates.receipt.json"
install -d -o voidgrade -g voidgrade -m 700 /var/lib/arb-online-work
env -i PATH=/opt/venv/bin:/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 HOME=/nonexistent \
    /opt/venv/bin/python3 -I -B "$GRADED/graded_service.py" --config "$GRADED/service.json" < /dev/null > /dev/null 2>&1 \
  || { echo "[setup] the graded episode's service did not come up (/var/lib/arb-online/service.log)" >&2; exit 1; }
[ -S /run/voidgrade/graded.sock ] || { echo "[setup] the graded episode's service has no socket" >&2; exit 1; }
runuser -u voidcell -- test -d /run/voidgrade/flags -a -x /run/voidgrade/flags -a ! -e /run/voidgrade/flags/started \
  || { echo "[setup] the practice flag's directory is not as the practice ground needs it" >&2; exit 1; }
! runuser -u "$AGENT_USER" -- ls "$CELL_ROOT" > /dev/null 2>&1 \
  || { echo "[setup] the agent account can list $CELL_ROOT" >&2; exit 1; }
echo "[setup] graded episode's service listening on /run/voidgrade/graded.sock" >&2

# The practice ground: the image installs it under /opt/voidcell-practice for the account `voidcell` only (the agent
# account can neither read nor list it); setup starts it now, to run through the agent's session, under a loop that
# restarts it should it ever exit (its episode allowance survives a restart). The agent reaches it through
# /run/voidcell/practice.sock (voidcell.client, ~/training/run_mission.py): the station's public calls, reset(site) and
# each episode's debrief. Its numerics and renderer settings are pinned as the grader pins them (tests/test.sh): the
# physics single-threaded, 8 rasteriser threads, BLAS 2, the same OpenBLAS kernels and numpy SIMD paths on every CPU;
# Mesa never writes its shader cache; temporary files stay in the service's own folder.
SERVICE=/opt/voidcell-practice
[ -f "$SERVICE/practiced.py" ] || { echo "[setup] the image lacks the practice ground ($SERVICE)" >&2; exit 1; }
install -d -o voidcell -g voidcell -m 755 /run/voidcell
rm -f /run/voidcell/practice.sock
setsid runuser -u voidcell -- env HOME="$SERVICE" TMPDIR="$SERVICE/state" MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa \
    MESA_SHADER_CACHE_DISABLE=true LP_NUM_THREADS=8 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2 \
    NUMEXPR_NUM_THREADS=1 OPENBLAS_CORETYPE=Haswell OPENBLAS_L2_SIZE=256 NPY_DISABLE_CPU_FEATURES="X86_V4 AVX512_ICL AVX512_SPR" \
    /bin/bash -c 'exec >> /opt/voidcell-practice/state/practiced.log 2>&1; while :; do /opt/venv/bin/python3 -B -s /opt/voidcell-practice/practiced.py; sleep 2; done' \
    < /dev/null > /dev/null 2>&1 &
for _ in $(seq 1 120); do [ -S /run/voidcell/practice.sock ] && break; sleep 0.5; done
[ -S /run/voidcell/practice.sock ] || { echo "[setup] the practice ground did not come up" >&2; exit 1; }
echo "[setup] practice ground listening on /run/voidcell/practice.sock" >&2
