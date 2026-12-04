#!/usr/bin/env bash
# Privileged reference solution: the whole-episode restocking reference (true poses and codes; the served lanes in
# an order the tote's free slots allow, per lane the old units that must move out to the tote, then the lane rebuilt
# from the back slot forward in code order, expired units left in the tote) driven over the
# grading wire on a shadow of the world that the grader's token truth sets every step (tests/verify.py adds `truth`
# to every observation only when the submission's .oracle_token hashes to tests/hidden/oracle_token.sha256). Runs as
# the agent account with the agent's timeouts and network policy; reads nothing outside solution/.
set -euo pipefail
SUB="${ALE_HOME:-/home/user}/submission"
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$SUB"
cp -r "$HERE"/oracle/. "$SUB/"
cp "$HERE/oracle_token" "$SUB/.oracle_token"
cat > "$SUB/run.sh" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
export MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa   # the grader starts run.sh with PATH, HOME and LANG only
exec /opt/venv/bin/python3 -I oracle_main.py
SH
chmod +x "$SUB/run.sh"
echo "[oracle] submission ready at $SUB" >&2
# Dual mode (experiment, never merged into main), for both items in this order (the program must be in place before
# the graded start freezes it): 1. main's reference above writes the reference controller and its token into the
# submission; 2. play_graded.py starts the graded episode with the same token (the graded episode's service compares
# its sha256 with the one it holds; at that start it freezes the submission folder, which then holds step 1's
# controller), plays it with the same reference (oracle/wire_world.py) through ~/commission/client.py and finishes it.
/opt/venv/bin/python3 -B "$HERE/play_graded.py"
echo "[oracle] the graded episode is played and finished" >&2
