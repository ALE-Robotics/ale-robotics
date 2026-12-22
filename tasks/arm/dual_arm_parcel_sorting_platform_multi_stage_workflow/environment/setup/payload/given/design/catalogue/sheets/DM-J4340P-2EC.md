# DM-J4340P-2EC, first edition (cross-roller output bearing)

Joint module, maker DAMIAO, catalogue id `DM-J4340P-2EC`.

| figure | value | unit |
|---|---|---|
| Rated torque | 9 | N m |
| Peak torque | 27 | N m |
| Rated speed | 36 | rpm |
| No-load speed | 52 | rpm |
| Reduction ratio | 40 | : 1 |
| Mass | 0.362 | kg |
| Outer diameter | 0.057 | m |
| Height | 0.0533 | m |
| Rated voltage | 24 | V |
| Rated current | 2.5 | A |
| Peak current | 8 | A |
| Pole pairs | 14 |  |
| Phase resistance | 0.76 | ohm |
| Phase inductance | 0.000317 | H |
| Rotor inertia | 2e-05 | kg m^2 |
| Rotor inertia at the output (x reduction^2) | 0.032 | kg m^2 |
| Speed-torque test (24 V) | speed 36 rpm up to about 13.5 N m, then falling to 27.5 rpm at 18 N m: points on the limit |  |

## Nominal back-drive at the output

| Coulomb friction | 0.1 N m |
|---|---|
| Viscous damping | 0.33 N m s/rad |
| Armature (reflected rotor inertia of the model) | 0.03 kg m^2 |

## Drive

- Interface: CAN, 1 Mbit/s; modes: MIT, position-speed, speed.
- MIT frame: position within +-12.5 rad, speed within +-8 rad/s, torque within +-28 N m, Kp 0 to 500, Kd 0 to 5.
- Command range: the MIT frame's torque register (+-28.0 N m) covers the peak torque.
- Speed-torque envelope (the torque the module delivers at a speed; rated speed 36.0 rpm): (0, 27); (3.76991, 27); (5.44543, 0) (rad/s, N m), linear between the points; above the last point nothing.

## Protection settings of the works' drive

- Thermal: the drive integrates dh/dt = ((torque / rated torque)^2 - h) / tau with tau = 120 s and trips at h = 1: the joint goes limp and the run in progress ends with a protection event; a trip is cleared at homing once h is below 0.9.
- Overspeed: the drive trips above 1.15 x the no-load speed (6.26224 rad/s).

## Geometry

- Module frame: origin at the centre of the output face, z the face's outward normal (the case lies at z <= 0).
- Case mesh: `meshes/DM-J4340P-2EC/case.stl` (m, module frame); collision pieces: `meshes/DM-J4340P-2EC/collision/`.
- Output flange (the works' model): disc radius 0.0226 m, 0.002 m thick, bolt pattern of 60 deg pitch; flange body 0.01 kg.
- Bolt circle: not published in the module maker's data sheet; the bolt pitch is 60 deg.
