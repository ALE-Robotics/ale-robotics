#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export MUJOCO_GL=egl
exec ./physics/bin/python -B -I -c 'import os,runpy,sys
sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "station")]
runpy.run_path("agent.py", run_name="__main__")'
