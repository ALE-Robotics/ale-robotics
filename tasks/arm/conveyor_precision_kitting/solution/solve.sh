#!/usr/bin/env bash
# The authenticated reference receives a measured pocket map over the ordinary wire.
# It tracks the parts, operates the turnover station and seats the parts with the robot.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
SUB=/home/user/submission
mkdir -p "$SUB"
cp "$HERE/oracle_token" "$SUB/.oracle_token"
cp "$HERE"/controller/*.py "$HERE/controller/run.sh" "$SUB/"
ls -la "$SUB"
