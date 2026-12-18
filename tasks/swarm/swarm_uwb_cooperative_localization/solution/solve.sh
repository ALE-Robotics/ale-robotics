#!/usr/bin/env bash
# Token-privileged reference solution: installs the trajectory localizer and the reference's
# token into /home/user/submission/. During verify, a valid token unlocks the hidden hardware
# and per-flight drift/rack calibration while localize.py reconstructs trajectories from the
# noisy flight sensor logs; without a valid token, nothing privileged is granted and the
# submission produces no estimate (reward 0.0).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SUB=/home/user/submission
mkdir -p "$SUB"
cp "$HERE/oracle/common.py" "$HERE/oracle/localize.py" "$SUB/"
cp "$HERE/oracle_token" "$SUB/.oracle_token"
chmod 0600 "$SUB/.oracle_token"
cat > "$SUB/run.sh" <<'RUN'
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec python3 localize.py "$1" "$2"
RUN
chmod 0755 "$SUB/run.sh"
