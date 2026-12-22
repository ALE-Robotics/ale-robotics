# DM-J8009P-2EC (cross-roller output bearing)

Joint module, maker DAMIAO, catalogue id `DM-J8009P-2EC`.

| figure | value | unit |
|---|---|---|
| Rated torque | 20 | N m |
| Peak torque | 40 | N m |
| Rated speed | 100 | rpm |
| No-load speed | 160 | rpm |
| Reduction ratio | 9 | : 1 |
| Mass | 0.896 | kg |
| Outer diameter | 0.098 | m |
| Height | 0.0617 | m |
| Rated voltage | 24 | V |
| Rated current | 20 | A |
| Peak current | 50 | A |
| Pole pairs | 21 |  |
| Phase resistance | 0.09 | ohm |
| Phase inductance | 6.1e-05 | H |
| Rotor inertia | 0.000195 | kg m^2 |
| Rotor inertia at the output (x reduction^2) | 0.015795 | kg m^2 |
| Speed-torque test (24 V) | speed held at 100 rpm from 0 to 25 N m, where the torque axis ends: a LOWER bound |  |

## Nominal back-drive at the output

| Coulomb friction | 0.2 N m |
|---|---|
| Viscous damping | 0.13 N m s/rad |
| Armature (reflected rotor inertia of the model) | 0.016 kg m^2 |

## Drive

- Interface: CAN, 1 Mbit/s; modes: MIT, position-speed, speed.
- MIT frame: position within +-12.5 rad, speed within +-45 rad/s, torque within +-54 N m, Kp 0 to 500, Kd 0 to 5.
- Command range: the MIT frame's torque register (+-54.0 N m) covers the peak torque.
- Speed-torque envelope (the torque the module delivers at a speed; rated speed 100.0 rpm): (0, 40); (10.472, 40); (16.7552, 0) (rad/s, N m), linear between the points; above the last point nothing.

## Protection settings of the works' drive

- Thermal: the drive integrates dh/dt = ((torque / rated torque)^2 - h) / tau with tau = 120 s and trips at h = 1: the joint goes limp and the run in progress ends with a protection event; a trip is cleared at homing once h is below 0.9.
- Overspeed: the drive trips above 1.15 x the no-load speed (19.2684 rad/s).

## Geometry

- Module frame: origin at the centre of the output face, z the face's outward normal (the case lies at z <= 0).
- Case mesh: `meshes/DM-J8009P-2EC/case.stl` (m, module frame); collision pieces: `meshes/DM-J8009P-2EC/collision/`.
- Output flange (the works' model): disc radius 0.0355 m, 0.002 m thick, bolt pattern of 60 deg pitch; flange body 0.02 kg.
- Bolt circle: not published in the module maker's data sheet; the bolt pitch is 60 deg.
