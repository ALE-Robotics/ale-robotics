# The twin contract: a simulation twin of the label-facing station

Before your robot goes to the site you rebuild the station as a simulation twin of your own. Nobody gives you a model of the station or its as-installed dimensions: you have the site survey pack (`given/site/survey/survey.json` with its photographs, camera frames and clips), the product data sheet (`given/site/datasheet.md`, also in the pack as `station_datasheet.md`) and the site description (`given/site/site_public.json`). The works accept the twin by how well it stands in for the station where your robot's job depends on it. This file (`given/twin/contract.md`) says what to hand in and how it is judged; `given/twin/contract.json` holds the same rules as data and `given/tools/check_twin.py` checks a hand-in against them.

## 1. What you hand in

Put these files in `handin/environment/` and submit the stage `environment`:

* `station.xml`: one MJCF file for MuJoCo 3.17.0, in the station frame S of `survey.json` (metres; the angles of `euler` and `axisangle` in degrees unless the file's `compiler` element says `angle="radian"`; a camera's `fovy` always in degrees).
* `site.json`: the installed cameras' models and the belt's travel direction (section 3).
* optionally mesh files and textures (`.stl`, `.obj`, `.msh`, `.png`) in sub-folders, referenced by plain relative paths (no absolute path, no `..`).

At most 200 files and 52428800 bytes in all; `station.xml` at most 2097152 bytes, `site.json` at most 65536 bytes. No other kind of file.

## 2. What `station.xml` must contain

| element | name | what it is |
|---|---|---|
| geom (plane or box), a collision geom | `floor` | the hall floor: its top at the floor's level |
| body, child of the world body | `belt` | the belt: it carries one collision geom and one joint |
| slide joint of `belt` | `belt_slide` | its axis is the belt's travel direction (downstream), in S |
| box geom of `belt`, a collision geom | `belt_surface` | its top face is the belt's top surface along the whole top run, as wide as the belt |
| actuator (optional) | `belt_drive` | a `velocity` or `general` actuator on `belt_slide`, for your own simulations |
| box site | `setdown_zone` | spans the set-down zone along the belt. What is read of it: the place of the site's centre along your belt's travel (the horizontal axis of your `belt_surface` box that is nearest to the station frame's y, downstream positive), and the site's half size on its own axis that runs most nearly along the travel; its ends are that place less and plus that half size, on your belt's centre line. Where the site lies across the belt, its height, its extent across and how it is turned or tilted are not read |
| box site | `indexing_zone` | spans the indexing zone along the belt, read as `setdown_zone` |
| site | `scan_line` | on the scan line. What is read of it: the place along your belt's travel of the site's centre, on your belt's centre line; where the site lies across the belt, its height and how it is turned are not read |
| camera | `infeed`, `head` | the two fixed station cameras as installed: `mode="fixed"`, `fovy` from the installed focal length, `resolution="640 480"` (infeed), `resolution="640 400"` (head) |

A collision geom is one whose `contype` or `conaffinity` is not zero. Sites and cameras are fixed to the station (not on the belt body). Every other collision geom is the station's **structure**: the conveyor's frame, legs, rails, guides and lip, the fixed cameras' housings, mounting plates and rods, and the structure volumes the site description publishes (`site_public.json`, `keep_outs` of kind `structure`: model each as a solid). The belt's surface box is only the belt: it is never read as structure, so the frame under it must be modelled as geoms of its own. Model the structure where it stands, as plane, box, sphere, capsule, cylinder, ellipsoid, mesh. The works read every collision mesh as the convex hull of its vertices (rays, sweeps and the belt simulation alike): at most 4096 vertices each, 200000 in all. Anything else you want to see may be drawn with `contype="0" conaffinity="0"`.

Not taken: any joint but `belt_slide` (no robot, no parcels, no free bodies), more than 1 actuator, tendons, equality constraints, sensors, plugins, flexes, skins, mocap bodies, cameras with `focal`, `focalpixel`, `principal`, `principalpixel`, `sensorsize`, `target`, and any element not on the list of `contract.json`. Caps: 400 bodies, 4000 geoms, 400 collision geoms, 256 meshes; nothing farther than 20 m from the origin (geoms, sites, cameras, mesh vertices); elements nested at most 64 deep, at most 20000 elements; the model's memory (`<size memory>`) at most 268435456 bytes, its buffer of model data at most 536870912 bytes, every other count of `<size>` at most 100000.

Numbers: every number in an attribute is a plain decimal of at most 32 characters and finite; the words `nan`, `inf`, `infinity` and hexadecimal numbers are refused in every attribute; every number of the compiled model must be finite. A camera's `fovy` lies strictly between 0 and 180 degrees; its resolution between 1 and 10000 pixels.

## 3. `site.json`

```json
{"format": "mstwin-site/1",
 "travel_direction": [x, y, z],
 "cameras": {"infeed": {"width": ..., "height": ..., "fx": ..., "fy": ..., "cx": ..., "cy": ...,
                        "T_S_cam": [[...], [...], [...], [0, 0, 0, 1]]},
             "head":   {"width": ..., "height": ..., "fx": ..., "fy": ..., "cx": ..., "cy": ...,
                        "T_S_cam": [[...], [...], [...], [0, 0, 0, 1]]}}}
```

`T_S_cam` is the installed camera's pose in S with OpenCV axes (x right, y down, z forward); a pixel (u, v) of a point at (X, Y, Z) in the camera frame is (fx X / Z + cx, fy Y / Z + cy). Ranges: `width` and `height` integers from 1 to 10000; `fx`, `fy` from 1 to 10000; `cx`, `cy` from -10000 to 10000; every entry of `T_S_cam` and of `travel_direction` from -20 to 20. The file is read strictly: nesting at most 8 deep, integers of at most 12 digits, numbers of at most 32 characters, every number finite, no key twice. The MJCF cameras must agree with `site.json` (a camera whose two forms project the same points more than 1.5 px apart in the median is judged as wrong). `travel_direction` is a unit vector in S (downstream), within 0.1 deg of `belt_slide`'s axis.

## 4. How the twin is judged

Each attempt draws its own probe points, rays, sweeps, lines, boxes and times. Only the works' own instruments run, the same on your twin and on the station as installed; nothing in your file acts except the geometry it describes. The station as installed is not its drawing: the data sheet's installation drawing places the conveyor (with everything on it, the zones and lines included) within an installation tolerance, and the fixed cameras within theirs; the twin is judged against the station as it stands.

* **Geometry.** The belt's top, the belt's near edge, the belt's far edge, the far rail's inner face, the near guides' inner faces, the lip's inner face, the y face of the leg frame in the robot's reach, the infeed camera's housing, the set-down zone's ends, the indexing zone's ends and the scan line. The leg frame in the robot's reach is the one whose posts stand within |y| <= 0.95 m (the middle one): only its y face is read; its x is given by the mounting plate's front edge and is not graded, and the leg frames at the belt's ends are not graded as places. Each is read by rays cast against your collision geoms or from the named elements (the zones and the line from their sites); every ray is checked on the station to meet the part it reads before anything else, and no ray passes through a published structure volume.
* **Not graded:** the belt's travel direction as an item of its own (the belt travels along the conveyor: along the station frame's +y on the installation drawing, turned from it by the conveyor's heading as installed; the identity rule and the belt motion depend on it); the conveyor's drive at the discharge end (inside the published structure volume); the ends of the belt's top run (the drawn belt leaves its flat before the end); the ends of the near side's access window (the requirement specification states the work window); the floor's height (the station frame's origin is on the floor); the frame's near face (below the lip it can only be reached through the published structure volume; its presence is judged); the frame's underside (the pictures do not show it as a tool meets it; it lies inside the published structure volume); the head camera's housing and drop rod as places (the site description publishes them exactly; their presence is judged); the infeed camera's drop rod as a place (the pictures do not show its faces as a tool meets them; its presence is judged); the leg frames' cap plates (inside the published structure volume); the tops of the far rail, the near guides and the lip (the data sheet gives them above the belt's top, which is graded).
  These parts stand in your twin all the same where the structure item asks for them.
* **Cameras.** Points on and above the belt in each fixed camera's view, projected through your `site.json` model and through the installed camera: the median pixel error.
* **Belt motion.** In a standard simulation of the works (fixed contact values whatever your file says), reference boxes from the parcel population are set on your belt and the works drive your `belt_slide` at drawn speeds for drawn times, on a running belt or on an indexing belt (the belt halts while a box's centre is inside your `indexing_zone`); some boxes are pushed across toward a side. Where each box ends up is compared with the station.
* **Structure.** Straight sweeps of a 25 mm sphere near the station's structure, judged hit or clear in your twin and in the station, within the robot's reach: x from -0.45 to 1 m, |y| at most 0.95 m, z from 0.03 to 2.35 m. Every part of the station's structure that stands in that reach (the far rail, the near guides, the lip, the conveyor's frame above its lowest skirt, the leg frame in the robot's reach, the infeed camera's housing, the infeed camera's plate, the infeed camera's rod, the head camera's housing and the head camera's rod; the head camera's housing and rod stand where the site description publishes them) and every published structure volume in it must be in your twin: short segments inside each must meet your structure. And your structure must leave free what the station leaves free: the robot's bay, the space over the belt and the parcels' corridor along the top run, down to 30 mm from the station's parts and volumes. A twin without one of the parts, or with a solid in that free space, scores nothing on the structure.

Acceptance limits (an item loses credit linearly from a tighter band up to its limit and scores nothing at or beyond it):

| item | full credit within | limit |
|---|---|---|
| belt top plane | 1 mm | 4 mm |
| belt edges | 1.5 mm | 8 mm |
| inner faces of the far rail, the near guides and the lip | 1.5 mm | 8 mm |
| y face of the leg frame in the robot's reach | 1.5 mm | 2.9 mm |
| infeed camera's housing (the largest error of its face across the belt, its upstream face and its bottom) | 1.5 mm | 3.4 mm |
| set-down zone's ends, indexing zone's ends, scan line | 1.5 mm | 5.5 mm |
| camera model (median over the points) | 0.6 px | 2.5 px |
| a box carried by the belt | 10 mm | 40 mm |

Geometry is the weighted mean of its items (the belt's top 2; the belt's near edge 1; the belt's far edge 1; the far rail's inner face 1; the near guides' inner faces 1; the lip's inner face 1; the y face of the leg frame in the robot's reach 0.5; the infeed camera's housing 0.5; the set-down zone's ends 1; the indexing zone's ends 1; the scan line 1). The twin's quality is 0.35 geometry + 0.25 cameras + 0.2 belt motion + 0.2 structure (each from 0 to 1; cameras: the mean of the two). It passes when the quality is at least 0.6 AND each critical item scores at least 0.6 of its own full credit: the belt's top, the belt's near edge, the belt's far edge, the far rail's inner face, the near guides' inner faces, the lip's inner face, the set-down zone's ends, the indexing zone's ends and the scan line; each camera; the belt motion (the mean over the boxes); and the structure (which is zero when a part in reach is missing or a solid stands in the free space). An item merely above zero does not pass. A twin whose belt is not where the station's belt is (its top more than 25 mm off, an edge more than 40 mm off, or its travel turned by more than 10 deg) scores nothing (the identity rule).

## 5. The program that reads your twin, and its limits

The works parse, compile and measure your twin in a separate program that holds nothing of the station (`given/tools/handin_child.py`, with `given/tools/standard.py`). It runs under these limits, the same for every hand-in:

| limit | value |
|---|---|
| CPU time of one run (`child_cpu_s`) | 240 s |
| address space (`child_address_space_bytes`) | 4294967296 bytes |
| CPU time of the MJCF compile (`compile_cpu_s`) | 60 s |
| size of its result (`output_bytes`) | 67108864 bytes |

A run that ends by one of these limits, or by the program's own crash on your twin, is run once more on the same hand-in (2 runs in all); when it ends so again, the twin is refused as one the works cannot process: the `limits` item fails, its text names the limit, and the attempt counts. A run that could not be started, that the works' own clock guard ended, or whose result the works cannot read is a fault of the works: the attempt is void and not counted (you are told `works_fault` and submit again).

`python given/tools/check_twin.py <folder>` runs the same program on your folder under the same limits, once more on a limit or a crash as the works do (it reads no probes: it exercises the instruments on probes made from your own geometry) and prints its verdict, the program's CPU seconds and peak address space and whether they lie inside half of every limit. Exit status 0: the twin meets the contract, but for the agreement of the cameras' two forms (section 3), which only the gate checks; 1: it does not (the code and the reason are printed); 2: the checker could not run.

## 6. What you learn

`submit("environment")` answers passed or failed and the names of the failed item groups: `contract`, `limits`, `identity`, `geometry.belt`, `geometry.guides`, `geometry.frame`, `geometry.mounts`, `geometry.lines`, `cameras.infeed`, `cameras.head`, `belt_motion`, `structure`, `total`. A failed group's text names what that group grades:

| group | what it grades |
|---|---|
| `contract` | the hand-in does not meet the twin contract |
| `limits` | the hand-in could not be processed within a published limit of the contract |
| `identity` | the twin's belt is not where the station's belt is |
| `geometry.belt` | the belt's top, the belt's near edge or the belt's far edge |
| `geometry.guides` | the far rail's inner face, the near guides' inner faces or the lip's inner face |
| `geometry.frame` | the y face of the leg frame in the robot's reach |
| `geometry.mounts` | the infeed camera's housing |
| `geometry.lines` | the set-down zone's ends, the indexing zone's ends or the scan line |
| `cameras.infeed` | the infeed camera's installed model |
| `cameras.head` | the head camera's installed model |
| `belt_motion` | parcels carried by the twin's belt |
| `structure` | where a tool meets the station's structure, or a part in the robot's reach is missing |
| `total` | the twin's quality |

When the `contract` or the `limits` item fails its text says which rule (the code and the reason, as the checker prints them). No measured value comes back.

## 7. How the limits were set

The works checked these limits with a study on the station as installed: twins of what the pictures show, exact only where a document states a quantity (the work window, the robot's bay, the published structure volumes, the head camera's housing and rod and the conveyor's product figures (relative to its belt)) and with a survey error of their own on everything else (the conveyor's placement (across, along, in height and its heading), every part's faces across the belt, the rails' and guides' tops, the leg frames' places, the infeed camera's mount and the tape-marked lines), 40 draws of each kind under 2 task secrets (each its own installation of the conveyor and of the fixed cameras, and its own errors), judged by the pass rule above. A careful survey (features located to 0.7 pixel in at least 3 views, the frame's origin realised to 0.5 mm, the target board's corners to 0.25 pixel: 0.73 mm on each part, 0.62 mm on the conveyor's place and 0.05 deg on its heading) passed in 40 and 38 of 40 draws; a typical one (features located to 1.5 pixel in at least 3 views, the frame's origin realised to 1 mm, the target board's corners to 0.6 pixel: 1.56 mm on each part, 1.27 mm on the conveyor's place and 0.118 deg on its heading) in 9 and 8; a rough one (features located to 4 pixel in at least 3 views, the frame's origin realised to 3 mm, the target board's corners to 1.5 pixel: 4.16 mm on each part, 3.65 mm on the conveyor's place and 0.344 deg on its heading) in 0 and 0. A twin of the documents alone (the station exactly as the data sheet's drawing places it, the fixed cameras calibrated carefully) passed in 0 and 0; a careful survey with every length it writes rounded to 5 mm passed in 0 and 0.
