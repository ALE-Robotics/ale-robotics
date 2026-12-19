#!/usr/bin/env bash
# The reference uses authenticated camera timing and plant bounds.
set -euo pipefail

SUB="${ALE_HOME:-/home/user}/submission"
mkdir -p "$SUB"
cp "$(dirname "$0")/oracle_token" "$SUB/.oracle_token"
cp "$(dirname "$0")/guard.py" "$(dirname "$0")/kinematics.py" "$SUB/"

cat > "$SUB/run.sh" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
exec /opt/venv/bin/python3 guard.py
SH
chmod +x "$SUB/run.sh"
echo "[oracle] submission ready at $SUB" >&2
