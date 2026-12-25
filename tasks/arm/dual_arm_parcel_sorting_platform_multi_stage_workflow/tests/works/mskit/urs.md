# Requirement specification of the label-facing station's dual-arm platform: the station's rated duty

Generated from `urs.json` (format `ms-urs/1`, issue 1). Frame: S: origin on the floor at the centre of the robot's floor plate, x toward the belt, y along the belt's travel as drawn (downstream positive), z up.

## 1. The station's rated duty

- Parcels: rigid cartons 0.16 to 0.30 m long (along the belt), 0.14 to 0.26 m wide and 0.11 to 0.18 m tall, 0.3 to 2.0 kg, set down square (within 8 deg of a quarter turn) on the belt's centre line upstream of the work window.
- Belt: a running belt at 0.15 to 0.30 m/s, its centre line at x 0.38 of the station frame.
- Labels: on the carton's downstream face or underneath; the job: each carton leaves the work window (|y| <= 0.42) with its label facing up, within its due margin.
- Due: a carton is due 5 s after the end of its free ride through the window; cartons come at most one every 10.75 s at 0.30 m/s (17.5 s at 0.15 m/s).

The graded shifts hold more than the rated duty: soft mailers and flat cartons, labels on the upstream face or a side, slower belts, an indexing belt. This specification states what every accepted platform must at least do to take the rated duty; a platform may be built to do more.

## 2. What a platform must at least do, and why

| item | rated | peak | derivation |
|---|---|---|---|
| work window (S) | x [0.24, 0.52], y [-0.42, 0.42], z [0.95, 1.1] m | | x 0.24 to 0.52: a rated carton's faces about the belt's centre line (x 0.38) +- 0.14; y -0.42 to 0.42: the window's opening; z 0.95 to 1.10: from just above the belt to above the tallest rated carton |
| payload per arm at the tool point | 1.5 kg | 2.0 kg | the heaviest rated carton (2.0 kg) shared by two palms is 1.0 kg per arm; x1.5 for 0.5 g of vertical acceleration and unequal sharing = 1.5 kg rated per arm; one arm taking the whole heaviest carton for a moment (lifting one end, holding it back) = 2.0 kg |
| push along the palm | 30.0 N | 60.0 N | sliding the heaviest carton on the belt takes 0.9 x 2.0 kg x 9.81 m/s^2 = 17.7 N (the belt's friction); turning it by a palm that lifts while it pushes needs at most 0.5 x m x g = 9.8 N; x1.7 = 30 N rated along the palm; 60 N: twice the rated push, below the station's 100 N limit on the belt and its 300 N squeeze limit on a parcel |
| tool speed | 0.5 m/s | | a palm must reach a meeting point 0.6 m from park in about half the time a carton takes to ride from where it is set down into the work window at the top rated belt speed (more than 3 s), and must follow a carton at belt speed with margin: 0.5 m/s |
| handling cycle of one carton | at most 5.0 s | | a carton's handling (up to two quarter turns for a label underneath) must end within its due margin of 5 s; the next rated carton comes 10.75 s later at the top rated belt speed |

## 3. Acceptance procedure (the works run it at the requirements review and again, with the works' computed masses, at the design review)

1. The design's two serial chains are placed in the station frame by the mount.
2. Reach, for every listed tool pose: damped least squares inverse kinematics runs from 26 starts of the arm (of either arm where the pose names either), at most 300 iterations each: the design zero, the park posture and 24 postures with every joint drawn evenly within its range by a fixed generator (the same draw at every run). From at least one start it must reach the point within 2.0 mm and the palm direction within 2.0 deg, with every joint at least 10.0 deg inside its range (a joint whose range is narrower than twice that is held at the middle of its range). The design checker that the works deliver when stage 1 opens runs the same starts.
3. Torque: at the solution with the smallest worst torque ratio, for each load case below, every joint's static torque (gravity of the arm plus the case's load at the tool point) must stay within the case's limit x 1.0.
   - `payload`: payload 1.5 kg, push 0.0 N along the palm; limit: the module's `rated_torque_Nm`.
   - `peak_payload`: payload 2.0 kg, push 0.0 N along the palm; limit: the module's `peak_torque_Nm`.
   - `push`: payload 0.0 kg, push 30.0 N along the palm; limit: the module's `rated_torque_Nm`.
   - `peak_push`: payload 0.0 kg, push 60.0 N along the palm; limit: the module's `peak_torque_Nm`.
4. Tool speed, at every listed pose: the minimum-norm joint speeds for the tool speed along +-x, +-y, +-z of S with the tool's orientation held, at every listed pose; each joint's speed against the speed its module reaches at that joint's torque of the speed case on the catalogue's speed-torque envelope (drive.envelope_rad_s_Nm: the peak torque up to the knee speed, then falling linearly to zero at the no-load speed); the torque of the `payload` case.
5. Bay: at park every joint pivot and tool point lies inside the robot bay of the site's public sheet (the design review checks the whole robot with the site's install check).
6. The hand-in's own figures: the requirements hand-in states the duty its design is built for: each figure at least the rated duty's (the cycle at most the rated one), the work window containing the rated one.

## 4. Tool poses (palm = the tool frame's +z)

| id | arm | point in S (m) | palm direction | what the job needs there |
|---|---|---|---|---|
| P01 | either | [0.38, 0.12, 1.0] | [0.0, -1.0, 0.0] | a palm facing upstream on the belt's centre line at y 0.12, low on a carton's downstream face: where a carton running down the belt meets a waiting palm |
| P02 | either | [0.38, 0.12, 1.05] | [0.0, -1.0, 0.0] | as P01, high on a carton's downstream face |
| P03 | either | [0.38, -0.06, 1.0] | [0.0, -1.0, 0.0] | as P01 at y -0.06 (a carton met earlier in the window) |
| P04 | either | [0.38, -0.06, 1.05] | [0.0, -1.0, 0.0] | as P02 at y -0.06 |
| P05 | either | [0.38, 0.0, 1.05] | [0.0, -0.6178, -0.7863] | the palm on the top edge of a carton's downstream face while the carton is turned about its upstream bottom edge toward its balance point, pressing along the face (the palm turned down from the belt's direction as for a carton 0.14 m long and 0.11 m tall), on the centre line at y 0 |
| P06 | either | [0.38, 0.0, 1.1] | [0.0, -0.7894, -0.6139] | as P05, higher, the palm turned as for a carton 0.14 m long and 0.18 m tall |
| P07 | either | [0.38, -0.3, 0.95] | [0.0, 0.0, -1.0] | a palm facing down on the centre line at y -0.30, low over the belt (the top face of a low turned carton, early in the window) |
| P08 | either | [0.38, -0.3, 1.1] | [0.0, 0.0, -1.0] | a palm facing down on the centre line at y -0.30, high over the belt (above a rated carton's top) |
| P09 | either | [0.38, -0.15, 0.95] | [0.0, 0.0, -1.0] | as P07 at y -0.15 |
| P10 | either | [0.38, -0.15, 1.1] | [0.0, 0.0, -1.0] | as P08 at y -0.15 |
| P11 | either | [0.38, 0.0, 0.95] | [0.0, 0.0, -1.0] | as P07 at y 0 |
| P12 | either | [0.38, 0.0, 1.1] | [0.0, 0.0, -1.0] | as P08 at y 0 |
| P13 | either | [0.38, 0.15, 0.95] | [0.0, 0.0, -1.0] | as P07 at y 0.15 |
| P14 | either | [0.38, 0.15, 1.1] | [0.0, 0.0, -1.0] | as P08 at y 0.15 |
| P15 | either | [0.38, 0.3, 0.95] | [0.0, 0.0, -1.0] | as P07 at y 0.30 (late in the window) |
| P16 | either | [0.38, 0.3, 1.1] | [0.0, 0.0, -1.0] | as P08 at y 0.30 |
| P17 | either | [0.26, 0.0, 1.05] | [0.0, 0.0, -1.0] | a palm facing down over the belt's near half (x 0.26) at y 0, above a rated carton's top (a carton that rides near the robot's side) |
| P18 | either | [0.32, -0.15, 1.0] | [0.0, 0.866, -0.5] | a palm pushing downstream and down (30 deg below the belt's direction) on a carton's upstream face at x 0.32, y -0.15 (moving a carton along the belt, or holding it against a palm on its far side) |
| P19 | either | [0.32, 0.0, 1.0] | [0.0, 0.866, -0.5] | as P18 at y 0 |
| P20 | either | [0.32, 0.12, 1.0] | [0.0, 0.866, -0.5] | as P18 at y 0.12 |
| P21 | left | [0.38, 0.12, 1.0] | [0.0, -1.0, 0.0] | the left palm facing upstream at y 0.12 on the centre line: one of two palms holding a carton 0.24 m long between them |
| P22 | right | [0.38, -0.12, 1.0] | [0.0, 1.0, 0.0] | the right palm facing downstream at y -0.12: the other palm of the hold of P21 |

## 5. Notes

- palm: the tool frame's +z (out of the palm) in S; the tool point is the end effector's palm point (the catalogue's tool frame)
- arm: left / right: that arm must reach the pose; either: at least one arm
- torque: static joint torque at the reached posture: gravity of the arm plus the case's payload weight at the tool point, or plus the case's push force at the tool point along the palm; each joint against its module's rated or peak torque (the case's limit) x torque_derating
- speed: the minimum-norm joint speeds for the tool speed along +-x, +-y, +-z of S with the tool's orientation held, at every listed pose; each joint's speed against the speed its module reaches at that joint's torque of the speed case on the catalogue's speed-torque envelope (drive.envelope_rad_s_Nm: the peak torque up to the knee speed, then falling linearly to zero at the no-load speed)
- requirements: the requirements hand-in states the duty its design is built for: each figure at least the rated duty's (the cycle at most the rated one), the work window containing the rated one
- heights: the poses' heights lie on the envelope of round heights 0.95, 1.00, 1.05 and 1.10 m over the work window; they belong to no particular carton
- positions: the positions this specification states (the work window, the belt's centre line, the tool poses) are the station drawing's; the station as installed departs from its drawing within the installation tolerance its data sheet prints
