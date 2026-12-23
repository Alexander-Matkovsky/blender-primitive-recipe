"""Render the sample reference images (RGB + mask) of models with 'hidden' dimensions.

    blender -b --factory-startup -P scripts/make_references.py

The fit never sees HIDDEN: it only gets the images. The tests compare its answer with HIDDEN.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

import bpy  # noqa: E402
import studio  # noqa: E402
from primitive_recipe import asset, reference  # noqa: E402

PIXELS = 512
HIDDEN = {
    "bracket": {"width": 0.164, "depth": 0.128, "height": 0.108, "thickness": 0.0125,
                "hole_radius": 0.0085, "holes_per_side": 2},
    "hydrant": {"radius": 0.112, "height": 0.92, "outlet_radius": 0.081, "outlet_reach": 0.105,
                "bolts": 6, "segments": 24},
}


def render_view(obj, view, folder):
    """One orthographic picture. The alpha channel of the same render becomes the mask."""
    right, up = reference.VIEW_AXES[view]
    size = max(obj.dimensions) * 1.15
    centre = [(low + high) / 2 for low, high in zip(obj.bound_box[0], obj.bound_box[6])]
    direction = studio.VIEW_DIRECTIONS[view]
    studio.add_camera([c + d * size * 4 for c, d in zip(centre, direction)], centre, ortho_scale=size)
    bpy.context.scene.render.film_transparent = True
    raw = folder / "raw.png"
    studio.render(raw)
    pixels = reference.load_pixels(raw)
    raw.unlink()
    alpha = pixels[:, :, 3:4].copy()
    rgb, mask = pixels.copy(), pixels.copy()
    rgb[:, :, :3] = pixels[:, :, :3] * alpha + 0.82 * (1 - alpha)
    mask[:, :, :3] = alpha > 0.5
    rgb[:, :, 3] = mask[:, :, 3] = 1.0
    reference.save_pixels(folder / f"{view}_rgb.png", rgb)
    reference.save_pixels(folder / f"{view}_mask.png", mask)
    return {"view": view, "mask": f"{view}_mask.png", "rgb": f"{view}_rgb.png",
            "metres_per_pixel": size / PIXELS, "center": [round(centre[right], 6), round(centre[up], 6)]}


for recipe_id, params in HIDDEN.items():
    target = ROOT / "examples" / "references" / recipe_id
    target.mkdir(parents=True, exist_ok=True)
    studio.clean_scene(PIXELS, PIXELS)
    studio.add_world((0.8, 0.85, 0.9), 0.6)
    model = asset.create(recipe_id, params, "hidden")
    bpy.context.view_layer.update()
    studio.light_object(max(model.dimensions))
    views = [render_view(model, view, target) for view in reference.VIEW_AXES]
    data = {"schema": reference.SCHEMA, "recipe": recipe_id, "views": views}
    (target / "reference.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
(ROOT / "examples" / "references" / "hidden_answers.json").write_text(json.dumps(HIDDEN, indent=2) + "\n")
