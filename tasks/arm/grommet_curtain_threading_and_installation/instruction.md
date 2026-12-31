# Install a six-eyelet curtain

A Mobile FR3 Duo starts on the ground beside a residential window, facing the assembly area to the right of the window. A curtain with six steel eyelets and its separate rod lie on the ground. Two wall brackets are already mounted above the window.

Thread the rod through consecutive eyelets starting from either end of the curtain. Alternate the entry face at each eyelet. Carry the assembly to the window, raise the lift, lower the rod into both brackets, and withdraw both grippers. Keep the curtain threaded on the rod between the brackets.

Each hidden evaluation episode places the curtain and rod with a fresh planar offset and yaw on the assembly floor, distinct from the nominal development layout in practice. Use the four synchronized RGBD camera streams to locate the curtain, eyelets, and rod in every episode.

## Runtime

You have four hours in total with eight CPUs, 32 GiB of memory and one GPU (RTX 4090 or RTX 5090): a 1-hour preparation window (`3,600 s`) to build your autonomous controller and start the live graded episode, plus a 3-hour graded episode window (`10,800 s`) once you start it. The live graded episode service runs in the same sandbox and shares the 32 GiB memory budget; with MuJoCo and its four Filament RGB and EGL depth cameras open, the service peaks at roughly 1.9 GiB of RSS.

Separate verification grades the offline program item on the hidden evaluation episodes and scores the live graded episode record. The offline program verification runs under a 2.5-hour wall-clock limit across the hidden episodes, with a 32 s startup `READY` limit, an 8 s per-request deadline, a 1,800 s cumulative controller wall-clock budget per episode, and repeated-step closed-loop checks. Those program-run deadlines and closed-loop probe checks apply only to the offline program item, not to the live graded episode. Send a JSON boolean `true` in the `ok` field when your offline controller acknowledges a reset.

## Deliverable

This task has two scoring items: an **offline program item** (your autonomous controller in `/home/user/submission/`) and a **live graded episode item** (one hidden episode you play live through `/home/user/graded_curtain.py`; see **The graded episode** below).

Write a self-contained controller in `/home/user/submission/` with `run.sh` as its entry point. The verifier runs `bash run.sh` from that directory with no network access. Keep diagnostics on stderr. Stdout carries one protocol response per line.

**Program freeze.** The graded service takes one root-owned snapshot of `/home/user/submission/` at the earlier of calling `start()` on the graded episode and the close of the 1-hour preparation window. The offline program item grades that frozen snapshot; any files written or edited in `/home/user/submission/` after the freeze do not count. The session-end folder is graded only if the session ends before the 1-hour preparation window closes and the graded episode was never started. The snapshot copies regular files owned by `user` only (skipping symlinks, special files, and files of other owners) and enforces caps of 60 MiB total, 5,000 files, 20,000 entries, and directory depth 32 (exceeding a cap scores the program item 0).

For the offline program item, print `READY` within 32 seconds of launch. Then read JSON requests from stdin.

| Request | Reply |
|---|---|
| `{"type":"reset"}` | `{"ok":true}` after clearing episode state |
| `{"type":"act","t":0,"obs":{...}}` | `{"action":[...]}` with exactly 20 finite numbers, or `{"done":true}` to end the episode |
| `{"type":"close"}` | `{"ok":true}` and exit |

The control period is 0.05 simulated seconds. Each episode allows up to 7,200 control steps (360 simulated seconds). In the offline program grading, reply to `reset` and each `act` within 8 seconds of wall-clock time; a step index `t` may be queried twice with slightly perturbed joint readings (closed-loop check), and repeated queries do not advance the simulator and must be answered from the observation each carries.

Reply with `{"done":true}` once the robot has released the rod and withdrawn clear of the curtain and rod. After `{"done":true}` (or after 7,200 actions), the verifier holds the robot stationary for a 2.0-second passive settling window (40 steps) before scoring the settled scene, then sends `reset` for the next episode or `close` at the end. Keep the offline controller running until it receives `close`.

## Observations

Each observation contains one timestamp, robot feedback, and four synchronized RGBD views.

| Field | Content |
|---|---|
| `time_s` | Elapsed simulated seconds at the control boundary. |
| `robot_state` | A flat array of 40 measured numbers. |
| `cameras` | An object with `head`, `left_wrist`, `right_wrist`, and `global` views. |

Each view includes `rgb` and `depth_mm` as base64-encoded RGB and 16-bit grayscale PNGs. Depth is optical-axis distance in millimetres. Zero means no valid return. The view also supplies its pixel intrinsics `K`, the optical-frame pose `T_world_camera`, and `depth_range_m`. Resolution is 640 × 360 at the head, 424 × 240 at each wrist, and 960 × 720 at the fixed scene camera.

RGB views are rendered with MuJoCo Filament on CPU Vulkan in the furnished sunlit interior room (perimeter furniture stands outside the assembly floor and robot workspace), while depth images are rendered directly from the physics model. Colour frames are not guaranteed bit-identical across runs or CPU architectures; depth, physics, and scoring are deterministic.

The first 20 values of `robot_state` are positions. The next 20 values are velocities, in the same order.

| Position indices | Velocity indices | Feedback |
|---|---|---|
| 0–2 | 20–22 | World-frame chassis `x, y, yaw` in m, m, rad, and chassis-frame `vx, vy, omega` in m/s, m/s, rad/s |
| 3 | 23 | Lift height in m and speed in m/s |
| 4–10 | 24–30 | Left arm joint angles in rad and angular velocities in rad/s |
| 11 | 31 | Left gripper opening in m and opening speed in m/s |
| 12–18 | 32–38 | Right arm joint angles in rad and angular velocities in rad/s |
| 19 | 39 | Right gripper opening in m and opening speed in m/s |

Use the camera observations to locate the rod and curtain. The fixed bracket geometry is available in `/home/user/given/scene_calibration.json`.

## Actions

Send twenty **targets** in this order. The simulator applies them through the actuators for the next 0.05 simulated seconds.

| Indices | Target | Range |
|---|---|---|
| 0–2 | Chassis forward speed, leftward speed, and yaw rate | ±0.70 m/s per translation axis, ±1.94 rad/s yaw rate |
| 3 | Lift height, m | 0–0.827 m |
| 4–10 | Left arm joint angles 1–7, rad | Joint limits in the URDF |
| 11 | Left gripper opening, m | 0–0.085 m |
| 12–18 | Right arm joint angles 1–7, rad | Joint limits in the URDF |
| 19 | Right gripper opening, m | 0–0.085 m |

Positive chassis commands mean forward, left, and counterclockwise as viewed from above. The steering and drive actuators track the requested twist. When the wheel speed limit binds, both wheel targets scale together. Use zero for all three chassis targets to stop driving. To hold an arm, gripper or lift target, send the same target again.

## Robot model and calibration

- `/home/user/given/mobile_fr3_duo.urdf` contains the kinematic tree of the simulated FR3 Duo. For each arm use `<side>_fr3v2_1_link0` as the arm base, `<side>_fr3v2_1_link8` as the flange, and `<side>_tcp` as the nominal grasp frame between the gripper fingers. Use the matching left or right joint names in the URDF. The base is planar and is controlled separately.
- `/home/user/given/calibration.json` gives the transforms from the chassis `base_link` to the lift carriage at zero height and from the carriage to each arm base. The URDF's `franka_spine_vertical_joint` gives the height-dependent transform.
- The calibration file gives the intrinsics and parent-to-camera transform for each stream. Optical frames use +X right, +Y down and +Z forward. Chassis coordinates use +X forward, +Y left and +Z up. All transforms are row-major 4 × 4 matrices, with `p_parent = T_parent_child @ p_child`. Camera frames attached to the lift or arms move with their URDF parents.
- `/home/user/given/scene_calibration.json` gives the two bracket slot centers, insertion directions, and seated rod direction in the world frame. It also provides the rod length and eyelet opening radius.

### Optional inverse kinematics

The environment includes `fr3_ik`, a Python helper that converts a chosen gripper TCP pose into seven joint targets using measured robot feedback. The chassis frame (`frame="base"`, corresponding to `base_link`) gives both arms a common coordinate system with +X forward, +Y left and +Z up. Use `frame="carriage"` for targets attached to the moving lift carriage (`franka_spine_mounting_point`) or `frame="world"` for world poses. Supply the frame explicitly when constructing a target.

```python
from fr3_ik import FR3IK

ik = FR3IK("/home/user/given/mobile_fr3_duo.urdf", "/home/user/given/calibration.json")
# Update from the current act request before computing targets.
ik.observe(obs)
target = ik.tcp_pose("left", frame="base")
target[2, 3] += 0.02
action[4:11] = ik.solve("left", target, frame="base").tolist()
```

Create the helper once and refresh it with each observation. The target is a rigid 4 × 4 transform from the TCP to the selected frame. The helper raises `IKError` when it cannot meet the target within tolerance. Your controller chooses the targets, collision-free waypoints, and how quickly to command them.

Run a short rollout on the nominal development layout with `python3 /opt/curtain/practice.py /home/user/submission 120`. Adjust the number of steps as needed. This local script uses only the nominal development layout shipped in `/opt/curtain/` (there is no hidden practice service); like your own scripts and tools, it remains available throughout the session, while `/home/user/submission/` is frozen once the graded episode starts or the 1-hour preparation window closes.

## The graded episode

In addition to your offline program, you play **one hidden graded episode live** through the client module `/home/user/graded_curtain.py`. The episode is drawn from the same hidden distribution as the offline evaluation episodes and obeys the same simulator, observation format, 20-element action format, 0.05 s control period, 7,200-step (360 s) simulated limit, simulation-warning abort rule, and 2.0-second (40-step) passive settling window before scoring.

The offline program's 32 s `READY` limit, 8 s per-request timeout, 1,800 s controller wall-clock budget, no-stdout rule, and closed-loop repeated-step probe check do **not** apply to the live graded episode. Between your `act()` calls, the simulation is paused and no simulated time elapses while you think or run your own code.

### Client interface

Import `connect_graded` from `/home/user/graded_curtain.py` (which communicates with the root-owned service socket `/run/curtain-graded/graded.sock`):

```python
import sys
sys.path.insert(0, "/home/user")
from graded_curtain import connect_graded, GradedCurtainError

with connect_graded() as cell:
    print(cell.status())
    cell.start()                    # freezes /home/user/submission/ and starts the single live episode
    snap = cell.observe()           # {"t": 0, "obs": {...}, "ended": False}
    while not snap["ended"]:
        action = compute_action(snap["t"], snap["obs"])
        snap = cell.act(action)     # {"t": ..., "obs": {...}, "ended": ...}
        if ready_to_finish(snap):
            cell.finish()           # runs the 40-step passive settle and ends the episode
            break
```

- `status()` returns `{"started", "ended", "end", "steps", "images_requested", "prep_window_left_s", "graded_window_left_s", "program_frozen"}`. Before `start()`, every cell call (`observe`, `act`, `finish`) is refused with `not_started`.
- `start()` freezes `/home/user/submission/` and starts the single graded episode. It is **one-shot**: once started, the episode cannot be reset or restarted (`already_started`). Starting after the 1-hour preparation window closes is refused (`prep_window_closed`) and the graded episode item scores 0 (while the frozen program is still graded).
- `observe()` returns the current step index `t`, the observation dict `obs` (identical schema to the offline protocol), and `ended`.
- `act(action)` validates and applies a 20-element finite action for 0.05 simulated seconds, returning `{"t", "obs", "ended"}` (or `{"t", "ended": True, "aborted": ...}` on a simulation warning).
- `finish()` ends the episode, runs the 40-step passive settling window, and records the final settled score.

### Persistence, windows, and ending

- **Persistent and resumable.** The episode lives in the service, not in your client connection. Disconnecting and calling `connect_graded()` again resumes at the same step. Only one client connection may hold the service at a time (a second concurrent connection receives `busy`), and an idle connection is dropped after 900 seconds (`15 min`) without ending the episode.
- **Two windows.** The preparation window is `3,600 s` (1 hour) from service startup; the graded window is `10,800 s` (3 hours) from `start()`, for a maximum session length of `14,400 s` (4 hours).
- **Ending and mid-episode scoring.** The episode ends when you call `finish()`, when 7,200 steps are reached, when a simulation warning aborts the episode, or when the 3-hour graded window expires. If your session ends mid-episode (before calling `finish()`) or the worker restarts, the verifier replays every recorded `act()` call in order, applies the same 2.0-second (40-step) passive settling window, and scores the resulting settled scene. You never see the episode's score, id, or seed during the session.

## Scoring

The task reward is the **mean of two measured items**, each in `[0, 1]`:

$$\text{reward} = \frac{\text{program item} + \text{graded episode item}}{2}$$

- **Program item**: the mean episode score of your frozen controller in `/home/user/submission/` across the hidden evaluation episodes.
- **Graded episode item**: the episode score of the single live graded episode (0 if never started).

Each episode is scored on its settled final scene after the 2.0-second (40-step) passive settling window. Starting from each end of the rod, count the consecutive threaded eyelets starting at a curtain end, with adjacent eyelets and alternating faces. Stop at the first violation and keep the larger of the two counts (`k`, from 0 to 6). The rod axis must intersect the eyelet plane strictly inside the opening and strictly between the rod ends, with absolute dot product of unit rod axis and eyelet normal at least 0.2.

- **Threading score**: `0.6 × (k / 6)` (0.1 per correctly threaded eyelet, up to 0.6).
- **Installation score**: `0.4 × (k / 6)` when all three conditions hold after the 2.0-second settling window, else 0:
  - Each bracket supports the rod with at least 0.2 N of upward force on its seat (the overlapping part of the backing rail counts as part of the seat; the extension toward the wall does not).
  - Every fingertip link origin is at least 5 cm from the rod's axis segment, every eyelet center and every cloth mesh vertex, **and** no part of the robot is in physical contact with the rod, eyelets, or cloth.
  - At least one **correctly threaded** eyelet intersects the rod axis strictly between the brackets' inner faces.

A full score of 1.0 on an item requires all six correctly threaded eyelets and successful settled installation.
