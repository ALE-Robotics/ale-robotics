## Current calibration

The active panel is specified in fixed_panel.md and checked by select_panel.py.
The serialized course assignments are in hidden/panel.json under the tests folder.
The batch outcomes, retained order and comparisons are in hidden/admission.json.
The anchor records a complete measurement of that panel. The earlier runs and
fresh-draw calibrations below describe the historical evaluation.

# Reproducing warehouse navigation

A free-root Unitree G1 passes a moving shutter, stops at a blue station, turns toward the revealed outgoing aisle, passes underneath a warehouse shelf and stands at a green inspection station. The two outgoing racks physically exist before the turn cue. The agent receives genuine RGB-D and robot-local sensors and supplies 64 native SONIC V1 body codes at each 50 Hz row. The cameras, body meshes, contacts, doors and racks use the same MuJoCo trajectory throughout.

The public sampler supports rack height and opening-offset families. A low shelf is 1.205–1.225 m above the floor, compared with 1.36–1.42 m for a high shelf. Both offset openings are 0.96–1.06 m wide. The protected grader checks measured gate and rack passage, head-mesh clearance below the shelf, actual whole-body exit, zero obstacle contact at each 2 ms sample and physical quiet stops. At the green station the actual head-mesh apex must stay at least 1.25 m high throughout the final 0.75 s dwell. The participant can choose any body posture that fits these physical requirements. [Registered fixed panel](fixed_panel.md) and [historical scoring protocol](scoring_protocol.md)

## Public simulation

Run this smoke test from the checkout root with the public neutral starter. It exercises the wire over 20 native rows in each turn configuration. The reference needs authenticated observations from the protected verifier. Keep its files outside practice.

```sh
task_dir="$PWD/tasks/humanoid/g1_sonic_visual_navigation"
docker build -t g1-sonic-warehouse-navigation:review "$task_dir/environment"
mkdir -p "$PWD/warehouse-review"
for turn in right left; do
  docker run --rm --network none --cpus 4 --memory 8g --user root \
    -v "$task_dir/environment/setup:/setup:ro" g1-sonic-warehouse-navigation:review bash -ec '
      cd /setup && bash setup.sh
      cd /home/user
      runuser -u user -- mkdir -p submission
      runuser -u user -- cp starter.py submission/controller.py
      printf "%s\n" "exec /opt/venv/bin/python3 -u controller.py" > submission/run.sh
      chmod 755 submission/run.sh
      runuser -u user -- /opt/venv/bin/python practice.py --seed 7 --layout-seed 7 --service both \
        --tail right --right-phase-s 6.3 --left-phase-s 11.8 --rack-seed 7 \
        --right-rack low-left --left-rack high-right --turn "$1" --last-m 4.0 --submission submission --steps 20
    ' _ "$turn" > "$PWD/warehouse-review/$turn.json"
done
```

Run the optics, physical scoring and interrupted-panel accounting fixtures against the same built image.

```sh
task_dir="$PWD/tasks/humanoid/g1_sonic_visual_navigation"
for check in check_camera check_obstacle_score check_panel_budget; do
  docker run --rm --network none --cpus 4 --memory 8g -v "$task_dir/tests:/grade:ro" \
    g1-sonic-warehouse-navigation:review /opt/venv/bin/python "/grade/review/$check.py"
done
```

The camera check exchanges the unrevealed future turn while fixing both racks, both station distances and the first stage. It compares the physical geometry, current packet and native robot motion at reset and over ten additional samples. It also exchanges the shutter phases and verifies a visible RGB and depth difference at reset. Exchanging the shutter phases can also change the numerical integration before contact. The scale of this difference depends on the state and runtime. The float64 fingerprint checks one BLAS operation. It does not certify identical trajectories across different CPU or math library configurations. The public sensor protocol contains no explicit shutter phase, outgoing branch selection or private rack geometry fields.

The physical scorer fixture includes mirrored positive routes, nonfinite geometry, roof bypass, incomplete trailing-body exit, mistimed passages and unsuccessful stops. The budget fixture intentionally interrupts a worker after three successful and two failed courses: the controller clock and verdict writer preserve the raw score of 3/16. At the start of each protected course the verifier restores the authored files under the pinned verifier-owned submission directory and provides a new temporary directory for participant writes. Aggregate abort counts distinguish deadline, closed pipe and other protocol errors by request type. Local review records keep only that bounded category. Raw participant messages never become diagnostic fields.

## Official verification

Provision the recursive checkout and pinned engine using the repository contributor instructions. [Contributor setup](../../../../../CONTRIBUTING.md)

```sh
task_dir="$PWD/tasks/humanoid/g1_sonic_visual_navigation"
(
  cd vendor/ale
  .venv/bin/ale lint "$task_dir"
  .venv/bin/ale validate "$task_dir"
)
```

The frozen panel assigns sixteen courses, twelve with low shelves and four with high shelves. Review the raw low and high counts, contact samples, entry/exit and whole-head-under-roof events, upright inspection dwell and applied native motion alongside the measured reward. A full native trajectory has at most 4,350 applied rows (87 seconds). The verifier allows 60 wall seconds for `READY`, 15 wall seconds per reset/action exchange, and 3,540 seconds of total controller communication. The engine allows 16,200 seconds for grading. A failed grader produces no score.

## Historical physical calibration

The archived scoring protocol and measure_anchor.py describe the earlier kit, which returned zero reward on a null-anchor run. Use the current kit’s measured fraction for new runs.

The protected bootstrap and independent spread used the frozen participant `5561bc376e7fd86b75e82c69a1ece7107c1d147b`.

| Panel | Strict courses | Low / high strict | Approach passages | Full rack exits | Contact samples | Body rows | Native s | Acceleration RMS (rad/s²) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| WarehouseN0 | 15/16 | 12/12, 3/4 | 24/24 | 15/16 | 0 | 40,437 | 808.74 | 6.128 |
| WarehouseN1 | 16/16 | 12/12, 4/4 | 24/24 | 16/16 | 0 | 41,924 | 838.48 | 6.052 |

Bootstrap raw completion set the anchor to 0.9375. The original protocol saturated at 15/16. The current kit scores strict successes divided by 16. A score of 1 requires 16 successes. The historical anchor sets the validation review line. The missing submission scored zero. Raw physical outcomes remain visible for both null-anchor runs. [Numerical measurements and official receipt digests](anchor_measurement.json)

An independently preregistered 16-start native cohort selected eight low and eight high racks. It completed 15/16. Its 96 registered seed fingerprints had zero intersection with either protected draw’s robot, shutter, geometry or rack seed identities. [Independent native trial results](independent_native.json)


The earlier full-course practice results below used participant `5561bc376e7fd86b75e82c69a1ece7107c1d147b`.

The right-going low example finished with success in 2,346 body rows (46.92 native seconds). Its minimum measured roof-to-robot separation was 50.01 mm. The final dwell's minimum head apex was 1.28022 m.

The left-going high example finished with success in 2,441 body rows (48.82 native seconds). Its minimum measured roof-to-robot separation was 67.94 mm. The final dwell's minimum head apex was 1.28065 m.
