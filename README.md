# Primitive Recipe

A Blender add-on, written in Python, that builds low-poly models from primitives and Booleans, matches them to 2D reference masks, checks the mesh, and logs every build step so the model can be rebuilt.

![Three hydrants from one recipe](examples/renders/2_hydrant.png)

**Demo video:** [demo.mp4](demo.mp4)

> **Made with AI.** Most of the code, tests and documentation was written by Claude, an AI assistant, for Alexander Matkovsky. It is a portfolio sample, not a commercial product.

## What it does

| | |
|---|---|
| **Build** | A recipe is an ordered list of steps: box, cylinder, cone, sphere or extruded outline, added or cut with a Boolean. Included: shelf bracket, mug, street hydrant, bar stool |
| **Adjust** | Sliders rebuild the model live. Impossible sizes give a clear message |
| **Match** | Scores the outline against 2D masks (intersection over union) and searches for the dimensions that fit |
| **Check** | 15 checks: watertight, normals, self-intersection, scale, size, UVs, materials, triangle budget, file name and more |
| **Log** | JSON with every step, its numbers and the measured result. `replay` rebuilds the mesh and compares it |
| **Export** | GLB, OBJ, log, QA report and alignment pictures, named like `AST_0001_bracket_v01`. Refused if a check fails |

![The panel in Blender](docs/interface.png)

## Install

Needs Blender 5.0 or newer (tested only with 5.2.5 on a Mac).

1. In Blender: *Edit > Preferences > Get Extensions*, the arrow menu at the top right, *Install from Disk*.
2. Choose `dist/primitive_recipe-1.0.0.zip`.
3. In the 3D Viewport press **N** and open the **Recipe** tab. Press **Build**.

## Command line

With the add-on installed (`blender` stands for `/Applications/Blender.app/Contents/MacOS/Blender` on a Mac):

```bash
blender -c primitive_recipe list
```
```bash
blender -c primitive_recipe build hydrant --set height=1.05 --set bolts=6 --out out
```
```bash
blender -c primitive_recipe fit examples/references/bracket/reference.json --out out
```
```bash
blender -c primitive_recipe check out/AST_0001_hydrant_v01.glb
```
```bash
blender -c primitive_recipe replay out/AST_0001_hydrant_v01_log.json
```

Exit code 0 means success, 1 a failed check, 2 a mistake in the input.

## Matching a reference

The two sample references are renders of models with hidden dimensions. The search starts from the default sizes and only sees the images.

| Start | Result |
|---|---|
| ![Start](docs/fit_start.png) | ![Result](docs/fit_result.png) |

Red: only in the reference. Blue: only in the model. In both samples every length was found within 3% (the tests require this), and the number of holes and bolts exactly.

## Tests

```bash
tests/run_all.sh
```

The 51 tests run in background Blender. They break a good model in one way at a time and expect the right check to notice, build 100 random models, re-import the exported files, compare the silhouette code with Blender's own renderer, and check that the fit finds the hidden dimensions.

```bash
scripts/package_and_test_install.sh
```

This builds the zip, installs it into an empty temporary Blender profile and uses it there.

## Limits

- Reference views must be orthographic, with a known scale. Photos with perspective need a camera match first, which is not included.
- The references here were rendered from the tool's own recipes. They test the measuring and the search, not performance on real photos.
- The fit adjusts an existing recipe. A new object needs a new recipe, which is one Python function.
- The number of facets on a round shape cannot be read reliably from an outline.
- UVs are a box projection for repeating textures; the faces overlap.
- The self-intersection check does not find faces that lie exactly on top of each other.
- The meshes can be used as static mesh colliders. Convex pieces for moving objects are not generated.

## Files

```
primitive_recipe/   the add-on (start with recipes.py)
tests/              automatic tests
scripts/            pictures, recording, video, packaging
examples/           renders, sample references, exported files
```

License: GPL-3.0-or-later, as usual for Blender add-ons.
