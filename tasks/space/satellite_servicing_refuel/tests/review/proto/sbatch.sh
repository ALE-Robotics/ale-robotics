#!/bin/bash
cd "$(dirname "$0")"; PY=${PY:-python3}
for nz in 0 0.0005; do "$PY" sensor_cap.py 20 $nz > out/sensor_$nz.jsonl 2>&1; done
