---
name: measuring-cube
description: Measures real dimensions and geometry from photos that show the black and white 100 mm measuring cube (ArUco). Use when a photo contains the cube, or when the user wants dimensions, a 3D model of an object or a floor plan of a room from photos.
---

# Measuring cube

The cube in a photo gives the scale, the position of the camera and the plane of the floor. **Calculate dimensions with the script, do not estimate them by eye.** Your part is to find the right points in the photo.

- A 100 mm cube, each face with a 75 mm black square holding an ArUco pattern (`DICT_4X4_250`), cells of 12.5 mm, a white border of 12.5 mm.
- Cubes K1 to K4, every face with its own ID. The full mathematical description and the table of IDs: `references/geometry.md`.

## Procedure
1. **Preparation:** `pip install numpy scipy opencv-contrib-python pillow` (for HEIC also `pillow-heif`). The script is `scripts/cube.py`, its help is in its header.
2. **Check the photos:** `python scripts/cube.py detect *.jpg`. Read `quality` and `warnings`. `quality.score` goes from 1 to 10: 7 and more is good, 4 to 6 makes the results less exact, and a photo with `"use": false` spoils them, so do not measure in it. The lowest of its `checks` tells why: `faces` (sides of the cube seen), `size` (px of the pattern), `sharp` (width of a blurred edge, % of the photo), `light` (contrast), `focal`, `fit` (whether the pattern is where it should be) and `exact` (by how many % a metre beside the cube may be off in this photo alone). You need originals with EXIF, not reduced copies from a chat. When a photo cannot be used, say so and describe how to take it again.
3. **Choose a method:**

| What you measure | Command |
|---|---|
| Distances on the floor or table the cube stands on | `plane PHOTO --on floor --pts "x,y x,y"` |
| Something in the plane of a cube's face (the cube is pushed against a wall) | `plane PHOTO --on=+X --pts ...` (always with `=`, otherwise `-X` is not accepted) |
| A plane parallel to the floor or a face, at a known distance | add `--offset` (mm outwards from the cube in the direction of that face; so negative above the floor) |
| The vertical height of a thing standing on the floor | `height PHOTO --base x,y --top x,y` |
| A room, an object in 3D, anything outside a known plane | `solve project.json` (several photos) |

4. **Read the points exactly:** first `zoom PHOTO X Y --size 400 -o crop.png`, look at the crop and read the coordinates off its grid. The reading error is usually the main source of inaccuracy. Give a corner hidden by furniture as the intersection of two lines.
5. **Check the result:** go through `warnings` (`notes` from `solve`) and `sigma_mm`, compare with something known (a door leaf is usually 600 to 900 × 1970 mm). Read a suspicious point again.
6. **Hand over the result:** always a dimension with its uncertainty, such as "4998 ± 12 mm" (2 × sigma). Keep what was measured apart from what was estimated, and make nothing up.

## Several photos: project.json
```json
{"photos": ["a.jpg", "b.jpg"],
 "cubes_off_floor": ["K2"],
 "reading_accuracy_px": 4,
 "points": {
  "A":  {"on": "floor", "obs": {"a.jpg": [812, 2210], "b.jpg": [[100,2000,900,2100],[850,300,870,1900]]}},
  "A2": {"above": "A", "obs": {"a.jpg": [820, 310]}},
  "o1": {"wall": ["A", "B"], "obs": {"a.jpg": [1500, 900]}},
  "s":  {"obs": {"a.jpg": [2000, 1500], "b.jpg": [1800, 1450]}}},
 "dimensions": [["A", "A2"]],
 "room": {"outline": ["A", "B", "C", "D"], "openings": [{"type": "window", "points": ["o1", "o2"]}]}}
```
- `on: floor` lies on the floor, `above` is vertically above another point (a corner at the ceiling), `wall` lies in the vertical wall between two points. One photo is enough for these, more are better. A point without a constraint needs at least 2 photos from different places.
- Give a constraint only when it really holds. A wrong one spoils the other points too.
- An observation is `[x, y]`, or two lines `[[x1,y1,x2,y2],[x1,y1,x2,y2]]` whose intersection is the point.
- Cubes standing on another cube or on furniture belong in `cubes_off_floor`. At least one has to stand on the floor (or on a table top, which is then Z = 0).
- Give `room.outline` around the room in order. An opening's `type` is `window` or `door`. `--dxf plan.dxf` saves the floor plan.

## An object with the cube on it (table, cabinet)
The cube stands on the top, so the plane `floor` and Z = 0 are the **table top**, not the floor. Everything under the top has a negative Z.
- Give the corners of the top with `on: floor`. The lower edges of the top, the feet of the legs and their edges are points without a constraint, each in at least 2, better 3 or more photos from different sides.
- Height of the table = -Z of the feet. Compare all legs, the difference shows the real accuracy.
- Small dimensions (thickness of the top, section of the legs) tend to be off by several mm. Average several identical parts, or ask for a caliper measurement.
- Check right angles and identical legs on the measured points first, only then straighten them in the model. Tell the user what you straightened.
- A second cube on the floor belongs in `cubes_off_floor` and connects the photos taken from below.

## The model over the photos
A finished model drawn over the photos shows at a glance whether it is right. `solve project.json -o solved.json` saves the cameras, `place` then finds where the model stands:

`place MODEL.3mf --cameras solved.json --points "A=-700,-400,745 B=700,-400,745 C=700,400,745" --check check.png`

- Each point is one of `solve` with its coordinates **in the model**. Give all that the model has, at least 2 that are not above each other. The model is only turned about the vertical; `--free` (3 points or more) also tilts it, for a model that lies on another side than the object.
- `off_mm` is how far each point of the model is from the measured one. Everything far off means swapped corners; a single point, a wrong reading.
- Without points: `--at=x,y,z --turn DEG` (with the `=`, or a negative x is taken for an option), the place of the model's origin in the frame of `solve` and its turn. When the model was built right in that frame, leave both out.
- Look at the picture of `--check` (it needs trimesh). Where the model does not cover the object, correct the model or its place.
- The place belongs to that very file: after every change of the model, run `place` again.
- Only one photo, or nothing measured with `solve` yet: `solve` also takes a project with photos and no points.

`camera PHOTO...` gives the camera above the floor (or table) under the clearest cube from a single photo, and in `cubes` where the bottom of every cube is: the third number of `base` is how much higher that one stands.

## Output to CAD
**Object → SolidCraft.** Measure the main dimensions, diameters and spacings, round them only where the uncertainty allows it, and build a parametric model with named parameters. If the SolidCraft tools (MCP) are available, read its skill `solidcraft-modeling` first. Mark hidden parts as an estimate.

**Room, house → CadCraft.** `solve ... --dxf plan.dxf` makes a floor plan in mm with the layers WALLS, WINDOWS, DOORS, DIMENSIONS. Open it in CadCraft, or draw from the values with its MCP tools if they are available. The drawing shows the inner faces of the walls; photos of one room cannot give the thickness of a wall, so ask for it. Rooms are joined through a cube in the doorway that is seen from both.

## How the user should take the photos
- Room: 3 cubes on the floor in a triangle, 8 to 12 photos from the corners and the walls, a wide lens (0.5×) is fine, always the same one. Object: 1 or 2 cubes right beside it, 6 or more photos all around.
- Every photo must share a cube with another photo. The cubes must not move while the photos are taken.
- 2 or 3 faces of the cube should be visible, with the pattern at least 30 px, better 60 px.
- No digital zoom, cropping, filters or blur. Send the originals.

## Limits
- One photo cannot give the depth of a point that is neither in a known plane nor vertically above it.
- With one visible face the tilt is uncertain (`TWO POSSIBLE SOLUTIONS`): do not use the result, ask for another photo.
- `sigma_mm` does not include a wrongly chosen point, crooked walls or an uneven floor.
- For made-to-measure furniture and building work, check the dimensions with a tape or a laser.
- **Without running code:** read the pattern from the table and estimate a dimension by its ratio to the 100 mm edge (pattern 75 mm), only for things at the same distance and in the same plane. Mark the result as a rough estimate.

## Calibrating a cube
Measure the edge and the width of the black pattern with a caliper and save them in `scripts/sizes.json`: `{"K1": {"edge": 99.9, "marker": 74.9}}`. Without the file 100 and 75 mm apply. An error of 0.1 mm in the pattern makes about 7 mm over 5 metres.
