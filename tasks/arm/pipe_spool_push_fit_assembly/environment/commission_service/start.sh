#!/bin/bash
# The commissioning service's launcher (setup.sh starts it as the service's account): a fixed environment and PATH
# (no agent-writable directory on it), the service restarted if it ever exits.
export HOME=/opt/spoolbench-commission/state TMPDIR=/opt/spoolbench-commission/state PATH=/opt/venv/bin:/usr/bin:/bin \
  LANG=C.UTF-8 MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa OMP_NUM_THREADS=1 LP_NUM_THREADS=2 \
  MESA_SHADER_CACHE_DISABLE=true PYTHONDONTWRITEBYTECODE=1 SPOOL_RENDER_DIR=/opt/task-assets/payload/render
cd /opt/spoolbench-commission/state || exit 1
while :; do
  /opt/venv/bin/python3 -B -s /opt/spoolbench-commission/commissiond.py
  /usr/bin/sleep 2
done
