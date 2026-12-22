# two-finger parallel gripper, right-hand part

End effector, catalogue id `EE-2F-R`; drive: joint module `DM-J4310-2EC`.

| figure | value |
|---|---|
| Mass (hand and drive) | 0.64929 kg |
| Fingers | 2 |
| Camera | in-hand USB camera (1920 x 1200) |

## Frames

- The hand frame: origin on the axis of the joint module the hand bolts to (see mount_face), z along the hand away from the fingers; the module's meshes are given in it.
- Tool frame (the palm point: the end face of the closed fingertips, +z out of the palm): position [0.0, 0.0, -0.17] m, z [0.0, 0.0, -1.0], x [1.0, 0.0, 0.0] (in the hand frame).
- Grasp point: [0.0, 0.0, -0.135] m.
- Fingers (positions in the hand frame at the closed posture; the second finger's angle equals the first's): inner finger: hinge at [-0.00143, 0.018, -0.068] m, axis [-1.0, 0.0, 0.0], range [-0.7854, 0.0] rad, 0.084131 kg (centre [0.017658, 0.020891, -0.10528] m), meshes `meshes/EE-2F-R/fingers/inner__alu.stl`, `meshes/EE-2F-R/fingers/inner__dark.stl`, `meshes/EE-2F-R/fingers/inner__steel.stl`, pads `meshes/EE-2F-R/fingers/inner_collision/`; outer finger: hinge at [-0.00143, -0.018, -0.068] m, axis [1.0, 0.0, 0.0], range [-0.7854, 0.0] rad, 0.108085 kg (centre [0.012362, -0.022164, -0.099814] m), meshes `meshes/EE-2F-R/fingers/outer__alu.stl`, `meshes/EE-2F-R/fingers/outer__dark.stl`, `meshes/EE-2F-R/fingers/outer__steel.stl`, pads `meshes/EE-2F-R/fingers/outer_collision/`; fingertips 0.17 m from the hand frame's origin.
- The hand without its fingers: 0.157074 kg, centre [0.01011, -0.000268, -0.052587] m (one solid: the CAD hand's material below the finger hinges, by side of the hand's mid-plane, is each finger's (mass, centre, inertia, collision pieces, look meshes); the rest is the palm's; palm + closed fingers = the hand body).
- The hand without its fingers, collision pieces `meshes/EE-2F-R/fingers/palm_collision/`: the palm's own convex pieces (11): the hand body's pieces cut by the plane of the finger hinges (hand z -0.0680 m), the part of each piece at or above the plane kept (the region rule of the mass split: the hand's material below the hinges is the fingers'); no piece reaches below the plane; every point of the palm's surface lies within 0.1 mm of the pieces and no piece reaches more than 6.9 mm outside the hand.
- The hand without its fingers, meshes `meshes/EE-2F-R/fingers/palm__alu.stl`, `meshes/EE-2F-R/fingers/palm__dark.stl`, `meshes/EE-2F-R/fingers/palm__steel.stl`.
- The inner finger's collision pieces: the hand body's pieces cut by the plane of the finger hinges (hand z -0.0680 m) and by the hand's mid-plane y = 0: the part of each piece below the hinge plane on this finger's side (11 pieces); its look meshes the hand's look meshes cut the same way.
- The outer finger's collision pieces: the hand body's pieces cut by the plane of the finger hinges (hand z -0.0680 m) and by the hand's mid-plane y = 0: the part of each piece below the hinge plane on this finger's side (16 pieces); its look meshes the hand's look meshes cut the same way.
- Opening (measured on the fingers' collision pieces): the fingers touch when closed (gap 0 m); at the open end of their range the smallest gap between them is 0.0105 m and the open fingers span 0.1755 m across; the fingertips reach hand z -0.1733 m.
- Fingertip opening by command (the fingers at the angle the command gives, no load; the smallest distance between a tip pad of one finger and a tip pad of the other, 0 where they touch (a finger's pads are its collision pieces, each its convex hull; a tip pad reaches at most 33 mm from the finger's tip toward its hinge, the reach being the largest distance of the finger's pads from its hinge line less the pad's smallest distance from that line)): at the commands 0, 0.25, 0.5, 0.75 and 1 the fingertip opening is 134.8, 103.8, 70.1, 35.0 and 0.0 mm.
- The open hand, collision pieces `meshes/EE-2F-R/fingers/open_hand/`: the hand with its fingers at the open end of their range (-0.7854 rad): the palm's pieces (palm_*.stl) and each finger's pieces turned about its hinge (<finger>_*.stl), convex pieces in the hand frame.
- Finger drive: position on the first finger's hinge, kp 10 N m/rad, kv 0.2 N m s/rad, torque within [-7.0, 7.0] N m, command range [-0.7854, 0.4] rad; hinge damping 0.6 N m s/rad, friction 0 N m; module DM-J4310-2EC.
- Command 0 to 1: 0 = open, finger angle -0.7854 rad; 1 = closed, finger angle 0.0000 rad (linear in the angle).
- Pads: every collision piece of a finger is a pad: the finger's pieces are the hand body's pieces below the hinge plane on its side, its whole contact surface (the maker's finger has no separate pad part) (contact dimension 4, torsional friction 0.01).
- Mounting: bolts onto the output flange of the arm's last joint module; mount face at [-0.021629, 0.0, 0.0] m with the module's output normal [-1.0, 0.0, 0.0] (in the hand frame: the centre of the face the hand's adapter takes and the outward normal of the module's output face it bolts to (the module's case lies on the +x side, inside the hand's housing)).

## Meshes

- drive: `meshes/EE-2F-R/drive__dark.stl`; collision pieces `meshes/EE-2F-R/collision/drive/`; mass 0.3 kg, centre [-0.0018, 0.018271, -0.068564] m.
- hand: `meshes/EE-2F-R/hand__alu.stl`, `meshes/EE-2F-R/hand__dark.stl`, `meshes/EE-2F-R/hand__steel.stl`; collision pieces `meshes/EE-2F-R/collision/hand/`; mass 0.34929 kg, centre [0.012625, -0.001947, -0.079893] m.
