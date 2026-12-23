"""Render the example pictures for the README.

    blender -b --factory-startup -P scripts/render_examples.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import bpy  # noqa: E402
import studio  # noqa: E402
from primitive_recipe import asset, recipes  # noqa: E402

# file name: list of (recipe, changed numbers, x position, turn in degrees), camera height factor
SHOTS = {
    "1_bracket": [("bracket", {"holes_per_side": 1}, -0.19, 35),
                  ("bracket", {"width": 0.18, "height": 0.11, "holes_per_side": 2}, 0.0, 35),
                  ("bracket", {"width": 0.07, "height": 0.20, "thickness": 0.007}, 0.18, 35)],
    "2_hydrant": [("hydrant", {}, -0.62, 25), ("hydrant", {"height": 1.05, "radius": 0.11, "bolts": 6}, 0.0, 25),
                  ("hydrant", {"height": 0.62, "outlet_radius": 0.05, "segments": 12}, 0.58, 25)],
    "3_mug": [("mug", {}, -0.13, -35), ("mug", {"height": 0.13, "radius": 0.036}, 0.0, -35),
              ("mug", {"height": 0.07, "radius": 0.055, "handle_radius": 0.024, "segments": 12}, 0.135, -35)],
    "4_stool": [("stool", {}, -0.52, 20), ("stool", {"legs": 3, "height": 0.48, "splay": 0.11}, 0.0, 10),
                ("stool", {"legs": 6, "height": 0.85, "seat_radius": 0.20, "rung_height": 0.45}, 0.56, 15)],
}


def shoot(name, models):
    studio.clean_scene(1600, 900, samples=48)
    studio.add_world((0.75, 0.82, 0.9), 0.45)
    objects = []
    for recipe_id, changes, x, turn in models:
        obj = asset.create(recipe_id, {**recipes.defaults(recipe_id), **changes}, recipe_id)
        obj.location.x, obj.rotation_euler.z = x, turn * 3.14159 / 180
        objects.append(obj)
    bpy.context.view_layer.update()
    tallest = max(obj.dimensions.z for obj in objects)
    left = min(obj.location.x - obj.dimensions.x / 2 for obj in objects)
    right = max(obj.location.x + obj.dimensions.x / 2 for obj in objects)
    middle, span = (left + right) / 2, max(right - left, tallest * 1.5)
    studio.light_object(span * 0.75)
    studio.add_floor(span, (0.32, 0.36, 0.40))
    target = (middle, 0, tallest * 0.42)
    studio.add_camera((middle, -2.1 * span, tallest * 0.42 + 0.85 * span), target, lens=58)
    studio.render(ROOT / "examples" / "renders" / f"{name}.png")


for shot_name, shot_models in SHOTS.items():
    shoot(shot_name, shot_models)
