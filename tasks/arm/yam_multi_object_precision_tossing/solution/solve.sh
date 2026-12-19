#!/usr/bin/env bash
set -euo pipefail
sub="${ALE_HOME:-/home/user}/submission"
mkdir -p "$sub"
src="$(dirname "$0")"
cp "$src/oracle_token" "$sub/.oracle_token"
cp "$src"/{agent,manipulation,wood_reference,arcade_moves,grips}.py "$sub/"
cp "$src"/{fixed_motions,learned-grips,learned-games}.json "$sub/"
cp "$src/run.sh" "$sub/run.sh"
chmod +x "$sub/run.sh"
