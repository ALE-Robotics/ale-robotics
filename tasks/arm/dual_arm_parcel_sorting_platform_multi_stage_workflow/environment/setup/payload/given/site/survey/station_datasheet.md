# The label-facing station: product data of the conveyor, the station cameras and the robot's floor plate; the installation drawing

What the makers publish for the parts of the station (the conveyor module, its drive, its side guides, the two fixed station cameras, the robot's floor plate) and the installation drawing of the station: where the drawing places the conveyor, its zones and lines and the cameras, with the installation tolerances. The station as installed differs from the drawing within those tolerances; how it stands is what the site survey measures. Units: metres, seconds, degrees where stated. Frame S is defined in survey.json.

## 1. The conveyor module

A straight flat-belt conveyor with a rubber top cover. Parcels ride on the top run; the belt returns under the frame around a drum at each end. The figures below are the module's own, relative to its belt; where the module stands is the installation drawing's (section 4).

| item | value |
|---|---|
| top run between the drums (the belt's flat top, drum to drum) | 2.600 |
| belt width | 0.440 |
| belt top cover | rubber, friction coefficient 0.75 to 1.15 against a carton |
| frame shell | 0.010 beyond each belt edge, its top 0.002 below the belt surface, as long as the top run |
| adjustable height (belt top above the floor) | 0.780 to 1.080 |
| legs | three leg frames: one at the middle of the top run, one 0.150 in from each of its ends |
| leg frame | two square posts 0.040 x 0.040, their centres 0.110 apart across the belt and centred under it, from floor pads up to a cap plate under the frame; a brace between the posts |

## 2. Side guides and lip

| item | value |
|---|---|
| far-side rail | a flat bar 0.024 thick along the whole frame, its inner face 0.010 outside the belt's far edge, its top 0.045 above the belt surface |
| near-side guides | flat bars 0.024 thick, their inner faces 0.010 outside the belt's near edge, their tops 0.090 above the belt surface; the near side is open over the access window (the requirement specification's work window) and the guides run from the window's ends to the ends of the frame |
| near-side lip | a flat bar 0.016 thick along the access window, its inner face 0.010 outside the belt's near edge, its top 0.030 above the belt surface |

## 3. Drive

The drive unit sits under the frame at the discharge end (the downstream end), with its geared motor on the far side; it lies inside the structure volume of the site description (site_public.json, keep_outs of kind structure). The drive is stiff: parcels and a robot pressing on the belt do not change its speed measurably.

| item | value |
|---|---|
| belt speed | 0.05 to 0.35 m/s, constant through a shift |
| modes | running (the belt runs through the shift) or indexing (the belt halts while the parcel in the station has its centre inside the indexing zone, stands within about 0.2 s, and runs again once that centre has left the zone) |

## 4. The installation drawing

The drawing places the conveyor in frame S as follows; the zones and lines are marked on the conveyor (the line's own marks: for the survey they are taped, survey.json) and stand where the conveyor stands. The line sets each parcel down on the belt's centre line inside the set-down zone; the indexing zone is the stretch the indexing drive watches; each parcel is judged as its centre crosses the scan line; a parcel whose centre passes the exit line leaves the station.

The conveyor as installed differs from the drawing by a rigid placement of the whole module (with everything on it: frame, belt, guides, lip, legs, drive and the line's marks) about its centre (the middle of its top run at the belt surface), within the installation tolerance below. The frame S, the robot's floor plate and the bay, the head camera's bracket and the keep-outs of the site description do not move with it.

| item | drawing |
|---|---|
| belt surface above the floor | 0.900 |
| the belt's centre line | x = 0.380, along S y (the travel toward +y) |
| the middle of the top run | y = 0.000 |
| set-down zone | y = -1.150 to -1.000 |
| indexing zone | y = -0.150 to 0.100 |
| scan line | y = 0.950 |
| exit line | y = 1.320 (0.020 beyond the downstream end of the top run) |
| installation tolerance of the conveyor | within 0.005 across the belt (S x), 0.008 along it (S y), 0.004 in height and 0.20 deg in heading, either way |

## 5. The station cameras

Both cameras are global-shutter colour and depth cameras with no image distortion and the principal point at the image centre (cx = W / 2 - 0.5, cy = H / 2 - 0.5; fx = fy = (H / 2) / tan(vertical field / 2)). Poses are given as T_S_cam (OpenCV axes: x right, y down, z forward) in the installation drawing; the cameras as fitted differ from the drawing within the stated tolerances (position and angle in S, the focal length against the data sheet's).

Each camera is fitted on its mount: the infeed camera's housing, plate and drop rod stand where that camera is fitted (its installed position error moves them with it); the head camera's bracket (its housing and rod) is the site description's.

| camera | image (px) | vertical field (deg) | depth range (m) | drawing T_S_cam | tolerance | mount |
|---|---|---|---|---|---|---|
| infeed | 640 x 480 | 62 | 0.2 to 4 | [[-1, 0, 0, 0.38], [0, 1, 0, -0.75], [0, 0, -1, 1.75], [0, 0, 0, 1]]: above the upstream belt looking straight down, the image's top edge facing upstream | 0.015, 1.5 deg, focal 1 % | housing 0.090 x 0.028 x 0.064 on a plate 0.044 x 0.044 x 0.005, hung from the hall structure on a 0.030 x 0.030 drop rod |
| head | 640 x 400 | 66 | 0.2 to 4 | [[0, -0.8, 0.6, 0.15], [-1, 0, 0, 0], [0, -0.6, -0.8, 1.32], [0, 0, 0, 1]]: looking toward the belt and 53.13 deg down at the work window | 0.010, 1.5 deg, focal 1 % | housing 0.173 x 0.088 x 0.085 on a station bracket, hung on a 0.030 x 0.030 rod |

## 6. The robot's floor plate and bay

| item | value |
|---|---|
| floor plate | steel, 0.720 x 0.800 x 0.010; its datum mark is 0.400 from its back edge and 0.320 from its front edge (the edge toward the conveyor), centred across |
| robot bay (keep-in volume at park) | the robot bay of the site description (site_public.json: robot_bay), in S |

## 7. The parcels the line brings

Rigid parcels (cartons and boxes) and soft parcels (poly mailers), each with an equal chance. Rigid: 0.16 to 0.30 x 0.14 to 0.26 x 0.07 to 0.16; soft: 0.16 to 0.30 x 0.14 to 0.26 x 0.05 to 0.10; mass 0.2 to 2 kg; surface friction 0.3 to 1.5. Each parcel is set down at rest, lying flat, 2 mm above the belt, its centre on the belt's centre line inside the set-down zone, at any heading.
