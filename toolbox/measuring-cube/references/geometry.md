# Mathematical description of the measuring cube

All lengths in mm. These are nominal values; real ones, once measured, belong in `scripts/sizes.json`.

## Body
- A cube with the edge **E = 100**, edges chamfered 1 × 45°. White body, black inlays flush with the surface.
- The origin of the cube's frame is at its centre, the axes are perpendicular to the faces, the frame is right-handed. Face `+X` lies in the plane x = +50 and so on.
- Each face has a grid of 8 × 8 cells of **12.5** (E/8): the outside is a white border (1 cell), inside is the pattern of 6 × 6 cells, a **75 × 75** square in the middle of the face.
- Pattern = ArUco from the dictionary `DICT_4X4_250` (4 × 4 data cells + a black frame).

## Coordinates on a face
Seen from outside, `u` points right and `v` up, `u × v = n`. A point of a face: `P = 50·n + a·u + b·v`.

| Face | n | u (right) | v (up) |
|---|---|---|---|
| +X | (1,0,0) | (0,1,0) | (0,0,1) |
| -X | (-1,0,0) | (0,-1,0) | (0,0,1) |
| +Y | (0,1,0) | (-1,0,0) | (0,0,1) |
| -Y | (0,-1,0) | (1,0,0) | (0,0,1) |
| +Z | (0,0,1) | (1,0,0) | (0,1,0) |
| -Z | (0,0,-1) | (1,0,0) | (0,-1,0) |

Corners of the pattern in OpenCV's order (top left, top right, bottom right, bottom left): (a,b) = (-37.5, 37.5), (37.5, 37.5), (37.5, -37.5), (-37.5, -37.5).

## Table of patterns
Bits by rows from the top, left to right, with `v` up; 1 = white, 0 = black.

| Cube | Face | ID | Bits 4 × 4 |
|---|---|---|---|
| K1 | +X | 7 | `1100 0100 1111 0010` |
| K1 | -X | 10 | `1111 1001 1001 0001` |
| K1 | +Y | 13 | `0010 1010 0000 1111` |
| K1 | -Y | 15 | `0010 0110 0011 1110` |
| K1 | +Z | 17 | `0110 0110 0000 0000` |
| K1 | -Z | 85 | `1111 1011 1011 1011` |
| K2 | +X | 21 | `1011 0000 0010 1011` |
| K2 | -X | 22 | `1100 1100 1101 0101` |
| K2 | +Y | 23 | `1101 1101 1000 0010` |
| K2 | -Y | 24 | `1111 1110 0100 0111` |
| K2 | +Z | 30 | `0100 0100 0001 0101` |
| K2 | -Z | 87 | `1111 0111 0100 1101` |
| K3 | +X | 34 | `0000 1000 1010 1110` |
| K3 | -X | 37 | `0000 0100 1111 1111` |
| K3 | +Y | 38 | `0000 1101 1111 0110` |
| K3 | -Y | 40 | `0001 0111 0001 1000` |
| K3 | +Z | 41 | `0010 1010 0010 1000` |
| K3 | -Z | 142 | `0001 1111 1000 1011` |
| K4 | +X | 42 | `0011 0010 1000 1100` |
| K4 | -X | 43 | `0011 1000 1011 0010` |
| K4 | +Y | 45 | `0010 1110 1110 1011` |
| K4 | -Y | 48 | `0101 0000 0010 1110` |
| K4 | +Z | 49 | `0101 0000 0001 0011` |
| K4 | -Z | 184 | `0011 1111 0110 1100` |

A cube has six different IDs, so a single face that was read gives the cube, the face and the rotation.

## Stacking
Every face hides two magnets (on a diagonal, a, b = ±31.25). Cubes with the same orientation attract each other along all axes. The centres of neighbouring cubes are then exactly 100 mm apart. Cubes turned differently can join rotated by a multiple of 90°; so the script calculates the pose of every cube separately and does not rely on stacking.

## Projection
Camera: `x = K·(R·P + t)`, `K = [[f,0,(w-1)/2],[0,f,(h-1)/2],[0,0,1]]`. From EXIF: `f_px = f35 / 43.27 · √(w² + h²)`.
- **Distance** (roughly): `Z ≈ f_px · 75 / pattern_size_px`, holds for a frontal view.
- **Plane:** ray of a pixel `d = Rᵀ·K⁻¹·(x,y,1)`, centre of the camera `C = -Rᵀt`, point in the plane `n·X = D`: `X = C + d·(D - n·C)/(n·d)`. The floor is the plane of the face the cube stands on (D = 50 along its normal).
- **Homography** (without knowing f): the 4 corners of the pattern give H from pixels to (a,b). It holds only for points in the plane of that face.
- The error of a length grows in proportion to the distance from the cube, and in inverse proportion to the size of the pattern in pixels.
