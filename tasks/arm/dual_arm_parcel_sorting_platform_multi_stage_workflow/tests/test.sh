#!/usr/bin/env bash
# Verify stage: runs as root, cwd = this staged folder, after the agent phase, in a SEPARATE verifier sandbox (a fresh
# sandbox from the task image the agent never touched, holding only the declared artifacts restored root-owned: the
# hand-in folders and the works' record /var/lib/msworks); environment/setup/setup.sh never runs here.
# The FIRST thing done is to exempt this process (and so every process of the grader it starts) from the kernel's
# out-of-memory choice: a graded program that drives the sandbox to its memory limit is taken first (the station's
# launcher sets the program's own preference to the highest, innermost, before the program runs; nothing of this
# exemption reaches it). Lowering the preference needs the resource capability: a sandbox without it keeps the
# grader at the default (the program, raised to the highest, is still taken first) and says so on stderr. Then this folder and its parent are closed to every other account, the grader's own copy of
# the works (works/ here, the image's /opt/msworks less the files the image fetched: the catalogue's meshes and the
# parcel kit's fonts, which are taken out of the image's /opt/msworks and checked against works_fetched.sha256; a
# missing or differing file ends this script before verify.py starts) is laid out for the works' accounts (the parser
# children run as the parser account and import from it), and verify.py authenticates the record, re-computes the
# gates that can be re-computed, grades the deployment and writes the verdict with the progress record.
set -euo pipefail
if ! { echo -1000 > /proc/self/oom_score_adj; } 2>/dev/null; then
  echo "[verify] the grader's out-of-memory exemption is refused here (no resource capability); its preference stays $(cat /proc/self/oom_score_adj)" >&2
fi
STAGE="$(pwd -P)"
chmod 700 "$STAGE"
PARENT="$(dirname "$STAGE")"
if [ "$PARENT" != "/" ] && [ "$PARENT" != "${ALE_HOME:-/home/user}" ]; then
  chmod 700 "$PARENT"
fi
WORKS=/opt/msworks-verify
rm -rf "$WORKS"
cp -r "$STAGE/works" "$WORKS"
# the works' fetched files, from this sandbox's own image (root-only there), each checked against its sha256
FILL="$STAGE/works_fetched.sha256"
[ -f "$FILL" ] && [ "$(wc -l < "$FILL")" -eq 329 ] \
  || { echo "[verify] works_fetched.sha256 is missing or does not list the 329 fetched files" >&2; exit 3; }
while read -r _sum rel; do
  mkdir -p "$(dirname "$WORKS/$rel")"
  cp "/opt/msworks/$rel" "$WORKS/$rel" || { echo "[verify] the image lacks /opt/msworks/$rel" >&2; exit 3; }
done < "$FILL"
(cd "$WORKS" && sha256sum --strict --quiet -c "$FILL") \
  || { echo "[verify] the works' fetched files differ from works_fetched.sha256" >&2; exit 3; }
find "$WORKS" -name '__pycache__' -type d -prune -exec rm -rf {} +
chown -R root:root "$WORKS"
chmod -R u+rwX,go-rwx "$WORKS"
# the parser account (the verifier's children) reads the works' code by name: this copy, and the image's own
# /opt/msworks, which the works' configuration also puts on the plugins' path (and which comes first there)
setfacl -R -m u:msparse:rX "$WORKS" /opt/msworks /opt/msworks-assets
chmod 600 "$STAGE/secret.hex"
export HOME=/root PYTHONNOUSERSITE=1 XDG_CONFIG_HOME=/root/.config XDG_CACHE_HOME=/root/.cache \
  MPLCONFIGDIR=/root/.config/matplotlib
export MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa LP_NUM_THREADS=8
export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json VK_DRIVER_FILES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json
# the numeric pins (BLAS kernel, the array library's dispatch, one thread per pool, the allocator's arenas) are set by
# msworks.verify itself for every process of the works, before it imports a plugin
export MSWORKS_VERIFY_WORKS="$WORKS"
exec "${ALE_VERIFY_PYTHON:-python3}" -s -B verify.py
