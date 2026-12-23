#!/usr/bin/env bash
# The authenticated controller receives the pose of the assembly stand. It reads the picture
# manual, locates parts with the wrist camera and uses the same arm and roll test as any submission.
set -euo pipefail
HOME_DIR="${ALE_HOME:-/home/user}"
SUB="$HOME_DIR/submission"
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$SUB"
cp "$HERE/oracle_token" "$SUB/.oracle_token"
cp "$HERE/controller.py" "$HERE/read_manual.py" "$SUB/"
cat > "$SUB/run.sh" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
exec /opt/venv/bin/python3 -I controller.py
SH
chmod +x "$SUB/run.sh"
echo "[oracle] submission ready at $SUB" >&2
