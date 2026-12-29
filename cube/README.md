# Measuring cube 100 mm

[Česky](README.cs.md)

A set of four cubes with ArUco patterns. From photos that show them, an AI agent calculates the real dimensions of objects and rooms.

## Contents
| File | What it is for |
|---|---|
| `K1` to `K4-body-white.3mf` | white body, printed without supports |
| `K1` to `K4-inlays-black.3mf` | six black inlays for each cube |
| `K1` to `K4-assembly.sc` | the assembled cube for SolidCraft |
| `../toolbox/measuring-cube/` | the skill for the AI agent: instructions, mathematical description, measuring script |
| `generator/` | the scripts that made the cubes (`python build.py K1`) |
| `test-piece*` | a piece for testing clearances and magnets |
| `test-full-cube.3mf` | a test of the whole cube |

## Printing
- PLA, 0.4 mm nozzle, layers of **0.2 mm, the first one included**, no supports, 2 perimeters, about 15 % infill. White and black are best matt.
- In the preview, check the layer at the height of 1.6 mm: the bridges on the bottom face should run diagonally at 45°.
- Do not rotate the bodies or the inlays. The side of an inlay on the bed is the visible one.
- One cube takes about 240 g of white, 25 g of black and 12 magnets of 10 × 3 mm.

## Assembly
1. Each face has two holes. **Slot at the bottom = N pole outwards. No slot = S pole outwards.** Mark the poles with a pen first.
2. Push the magnets all the way in and glue them. On the bottom face they may stand out about 0.4 mm into the recess.
3. Try the inlays dry: each fits only its own face and only one way round.
4. Check the polarity against a finished cube, then glue the inlays in flush with the surface.
5. Measure the edge (100 mm) and the width of the black pattern (75 mm) with a caliper and enter them in Cubit: Preferences, page Cubes.
   If you use the skill without the app, they belong in `scripts/sizes.json` of the installed skill, not in this repository:
   `{"K1": {"edge": 99.9, "marker": 74.9}}`

## Pattern IDs (dictionary DICT_4X4_250)
| Cube | +X | -X | +Y | -Y | +Z | -Z |
|---|---|---|---|---|---|---|
| K1 | 7 | 10 | 13 | 15 | 17 | 85 |
| K2 | 21 | 22 | 23 | 24 | 30 | 87 |
| K3 | 34 | 37 | 38 | 40 | 41 | 142 |
| K4 | 42 | 43 | 45 | 48 | 49 | 184 |

Face `-Z` is at the bottom when printing. Each cube may appear only once in a scene.

## Taking photos
| | Room | Object |
|---|---|---|
| Cubes | 3 on the floor in a triangle, the fourth in the doorway | 1 on the object or beside it, another on the floor |
| Photos | 8 to 12 from the corners and the walls | 8 to 12 all around, from above and from low down |

Every photo must share a cube with another photo. Do not move the cubes while you take photos, use one lens without zoom, and hand over the originals.
