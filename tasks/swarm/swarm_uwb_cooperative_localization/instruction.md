# Localize a drone swarm in a warehouse from its own radios

A logistics operator runs eight small inventory drones in a warehouse. They fly the aisles to
scan shelf labels and hop over the racks between aisles. There is no GPS indoors and no
motion-capture system in the hall: every drone has to know where it is from what it carries: UWB radios that range to each other and to six
beacons on the walls, a downward optical-flow sensor with a ToF rangefinder, and a gyro.

The positions this gives today are off by decimetres and more, not good enough to tell which
shelf slot a scan belongs to. None of the sensors has been calibrated in this installation, and
nothing has ever measured where the drones actually were: all there is to go on is the logs.

Write the swarm's **localization program**: given the logs of one flight of all eight drones, it
reconstructs every drone's trajectory.

You have 3 hours (`10800 s`) in a sandbox with 2 CPU cores and 4096 MB of RAM (system tools such
as `nproc` or `/proc/meminfo` may report the host machine's larger figures; size worker pools for
2 cores and 4096 MB). There is no network.

## What you have (in `/home/user`)

- `README.md`: the site, the sensors and the log formats. Read it first; it is part of this
  task's specification.
- `flights/flight_01/`, `flights/flight_02/`, `flights/flight_03/`: three flights of the whole
  swarm, in exactly the format of the flights your program is graded on. There is no ground
  truth for any of them.
- `tools/check_output.py`: checks whether `<out_dir>/trajectories.csv` is complete, well-formed
  and within the size limit (it knows nothing about accuracy).

Python 3.12 with numpy, scipy, pandas and matplotlib is installed (`python3`), with single-threaded
BLAS and deterministic SIMD settings enabled by default.

## What you submit

A program in `/home/user/submission/` (regular files and directories; `run.sh` must be a regular
file, not a symlink) that runs as

```
bash /home/user/submission/run.sh <flight_dir> <out_dir>
```

with `/home/user/submission/` as its working directory. `<flight_dir>` is a read-only flight
folder in the format of `flights/flight_01/`; `<out_dir>` exists and is empty. The program writes
a regular file `<out_dir>/trajectories.csv` (not a symlink, at most `64 MiB` / `67,108,864` bytes,
with CSV fields at most `4096` characters):

```
t_s,drone,x_m,y_m,z_m
0.00,0,36.0000,4.0000,0.0000
0.00,1,37.2000,4.0000,0.0000
...
```

one row per integer drone id (`0` to `7`) and per output instant `t_s = 0.0, 0.1, ..., duration_s - 0.1`
(`flight.json`, matched within `0.005 s`), with the drone's position in the warehouse frame in
metres. Put everything the program needs (code, any calibration you derived) in
`/home/user/submission/`: when it is graded it cannot read `~/flights` or anything else outside
the submission folder. When your session ends (including at the 3-hour limit), what is at
`/home/user/submission/` is graded.

## How it is graded

After your session, your submission is graded in a fresh verifier sandbox (`2` CPU cores,
`4096 MB` of RAM, no network access for submitted code; only `AF_UNIX` local sockets are allowed)
on three fixed hidden 150-second flights of the same eight drones and six beacons in the same
warehouse, with new flight plans of the same kind as the three you have. Like those, each has its
own gyro biases, starting headings, board temperatures at take-off and stock on the racks. Your
program is run once per flight at your account's privileges and must finish within 10 minutes
(`600 s`) per flight; any background processes or `/tmp` files left behind are terminated and
removed before the next flight.

The raw metric `R` (`position_rmse_m`) is the **root-mean-square 3-D position error in metres**
over all 8 drones, all 1500 output instants (`10 Hz`) per flight, and all three flights (`36,000`
rows in total). Each row's 3-D error is capped at `10.0 m`, and a missing, malformed or non-finite
row—or every row of a flight whose `trajectories.csv` is absent, a symlink, unreadable or larger
than `64 MiB`—counts as `10.0 m` off. If `/home/user/submission/run.sh` is absent, if zero finite
rows on the output grid are produced across all three flights combined, or if `R` reaches the
`10.0 m` cap, the score is `0.0`. Otherwise `R` is compared with `R_ref`, the reference
localizer's measured value on the same three flights (not given to the agent):
`ratio = min(1.5, R_ref / R)` and `reward = min(1.0, ratio / 0.98)`.
