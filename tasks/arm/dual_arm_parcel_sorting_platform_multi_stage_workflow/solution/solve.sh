#!/usr/bin/env bash
# The reference solution (runs as the agent's account, sealed, from ~/.ale-solution): the reference chain's driver
# hands in each stage's reference work through the works' wire, in order, as far as the chain reaches
# (reference/walk.py; its log beside the hand-ins).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
exec python3 -B "$HERE/reference/walk.py" --log "$HOME/handin/.reference_walk.jsonl"
