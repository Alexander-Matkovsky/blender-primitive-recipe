"""Compare a mesh with 2D reference masks, and fit a recipe's numbers to them.

A reference is a small JSON file next to its images:
    {"schema": "primitive-recipe-reference/1", "recipe": "bracket",
     "views": [{"view": "front", "mask": "front_mask.png", "rgb": "front_rgb.png",
                "metres_per_pixel": 0.0005, "center": [0.0, 0.07]}]}
Views are orthographic (no perspective). White in the mask means "object".
"""

import json
from dataclasses import dataclass
from pathlib import Path

import bpy
import numpy as np

from . import builder
from .recipes import RecipeError, get_recipe, make_steps

SCHEMA = "primitive-recipe-reference/1"
# For each view: which world axis runs to the right in the image, and which runs up.
VIEW_AXES = {"front": (0, 2), "right": (1, 2), "top": (0, 1)}
FIT_PIXELS = 256  # masks are reduced to about this size while fitting
MIN_GAIN = 1e-5  # smaller score changes are rounding noise
SMALLEST_SHARE = 1 / 500  # stop when a nudge is below 0.2% of the slider's range
MAX_ROUNDS = 4


class BadReference(ValueError):
    """The reference file or one of its images cannot be used."""


@dataclass(frozen=True)
class View:
    name: str
    mask: object  # 2D array of True / False, first row at the bottom
    metres_per_pixel: float
    center: tuple  # world position of the middle of the image
    rgb_path: object = None


@dataclass(frozen=True)
class FitResult:
    params: dict
    score: float
    start_score: float
    unseen: tuple  # parameters that never changed the score: the views do not show them
    builds: int


def load_pixels(path):
    """Read an image as an array of rows, columns and RGBA values from 0 to 1."""
    if not Path(path).is_file():
        raise BadReference(f"Image not found: {path}")
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        width, height = image.size
        if not width or not height:
            raise BadReference(f"Not a readable image: {path}")
        values = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(values)
        return values.reshape(height, width, 4)
    finally:
        bpy.data.images.remove(image)


def save_pixels(path, pixels):
    height, width = pixels.shape[:2]
    image = bpy.data.images.new("PR_overlay", width, height, alpha=True)
    try:
        image.pixels.foreach_set(pixels.astype(np.float32).ravel())
        image.filepath_raw, image.file_format = str(path), "PNG"
        image.save()
    finally:
        bpy.data.images.remove(image)


def load_view(data, folder):
    try:
        name, scale = data["view"], float(data["metres_per_pixel"])
        center = tuple(float(value) for value in data["center"])
        pixels = load_pixels(folder / data["mask"])
        rgb = folder / data["rgb"] if data.get("rgb") else None
    except (KeyError, TypeError, ValueError) as error:
        raise BadReference(f"A view is missing a value or has a wrong one: {error}") from error
    if name not in VIEW_AXES or scale <= 0 or len(center) != 2:
        raise BadReference(f"View '{name}' needs a known name, a positive scale and a 2D center.")
    mask = pixels[:, :, :3].mean(axis=2) * pixels[:, :, 3] > 0.5
    if not mask.any():
        raise BadReference(f"The mask for view '{name}' is empty.")
    return View(name, mask, scale, center, rgb)


def load_reference(path):
    """Returns the recipe name and the list of views."""
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BadReference(f"Cannot read the reference file: {error}") from error
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise BadReference(f"This is not a '{SCHEMA}' file.")
    if not isinstance(data.get("views"), list) or not data["views"] or not isinstance(data.get("recipe"), str):
        raise BadReference("The reference needs a recipe name and a list of views.")
    get_recipe(data["recipe"])
    return data["recipe"], [load_view(view, path.parent) for view in data["views"]]


def reduce_view(view):
    """A smaller copy of the view: keep every n-th pixel. Used to make fitting faster."""
    step = max(1, min(view.mask.shape) // FIT_PIXELS)
    if step == 1:
        return view
    rows, columns = view.mask.shape
    small = view.mask[step // 2::step, step // 2::step]
    # The kept pixels are not exactly centred, so the centre moves by a fraction of a pixel.
    shift = [((step // 2 + (kept - 1) * step / 2) - (full - 1) / 2) * view.metres_per_pixel
             for kept, full in ((small.shape[1], columns), (small.shape[0], rows))]
    center = (view.center[0] + shift[0], view.center[1] + shift[1])
    return View(view.name, small, view.metres_per_pixel * step, center, view.rgb_path)


def silhouette(mesh, view):
    """Draw the mesh's shadow into a True / False image, triangle by triangle.

    A pixel is inside a triangle when it lies on the same side of all three edges.
    """
    rows, columns = view.mask.shape
    points = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3)[:, VIEW_AXES[view.name]]
    middle = np.array([(columns - 1) / 2, (rows - 1) / 2])
    pixels = (points - np.array(view.center)) / view.metres_per_pixel + middle

    mesh.calc_loop_triangles()
    corners = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", corners)
    image = np.zeros((rows, columns), dtype=bool)
    for a, b, c in pixels[corners.reshape(-1, 3)]:
        low = np.maximum(np.ceil(np.minimum(np.minimum(a, b), c)), 0).astype(int)
        high = np.minimum(np.floor(np.maximum(np.maximum(a, b), c)), (columns - 1, rows - 1)).astype(int)
        if (low > high).any():
            continue
        x = np.arange(low[0], high[0] + 1)[None, :]
        y = np.arange(low[1], high[1] + 1)[:, None]
        sides = [(q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0]) for p, q in ((a, b), (b, c), (c, a))]
        inside = ((sides[0] >= 0) & (sides[1] >= 0) & (sides[2] >= 0)) | \
                 ((sides[0] <= 0) & (sides[1] <= 0) & (sides[2] <= 0))
        image[low[1]:high[1] + 1, low[0]:high[0] + 1] |= inside
    return image


def overlap_score(first, second):
    """Intersection over union: 1.0 is a perfect match, 0.0 means no overlap at all."""
    union = np.count_nonzero(first | second)
    return np.count_nonzero(first & second) / union if union else 0.0


def score_mesh(mesh, views):
    """The score for every view, by view name."""
    return {view.name: overlap_score(silhouette(mesh, view), view.mask) for view in views}


def save_overlay(mesh, view, path):
    """Alignment picture. Red: only the reference. Blue: only the model.

    Where both agree you see the reference photo, or plain grey if there is no photo.
    """
    model, mask = silhouette(mesh, view), view.mask
    picture = np.ones((*mask.shape, 4), dtype=np.float32)
    if view.rgb_path:
        photo = load_pixels(view.rgb_path)
        if photo.shape[:2] != mask.shape:
            raise BadReference(f"The photo and the mask of view '{view.name}' have different sizes.")
        picture[:, :, :3] = photo[:, :, :3] * 0.6 + 0.4
    else:
        picture[model & mask, :3] = 0.65
    picture[mask & ~model, :3] = (0.90, 0.10, 0.10)
    picture[model & ~mask, :3] = (0.10, 0.35, 0.95)
    save_pixels(path, picture)


class Search:
    """Remembers the best numbers so far. Every trial builds the real model and scores it."""

    def __init__(self, recipe_id, start, views, on_progress=None):
        self.recipe_id, self.views, self.on_progress = recipe_id, views, on_progress
        self.params = get_recipe(recipe_id).params
        self.best, self.builds = dict(start), 0
        self.unseen = {param.name for param in self.params}
        self.score = self.start_score = self.score_of(self.best)

    def score_of(self, values):
        """Average score over the views. Numbers that cannot be built get 0."""
        self.builds += 1
        try:
            mesh = builder.build(make_steps(self.recipe_id, values)).mesh
        except (RecipeError, builder.BuildError):
            return 0.0
        try:
            scores = score_mesh(mesh, self.views)
            return float(sum(scores.values()) / len(scores))
        finally:
            bpy.data.meshes.remove(mesh)

    def try_value(self, param, value):
        """Keep the new value if the outline matches better. Returns True if it was kept."""
        value = min(max(value, param.minimum), param.maximum)
        if value == self.best[param.name]:
            return False
        trial = {**self.best, param.name: value}
        score = self.score_of(trial)
        if score > 0 and abs(score - self.score) > MIN_GAIN:
            self.unseen.discard(param.name)
        if score <= self.score + MIN_GAIN:
            return False
        self.best, self.score = trial, score
        if self.on_progress:
            self.on_progress(self.best, self.score)
        return True


def refine_lengths(search, share):
    """Nudge one length at a time, up or down. When nothing helps any more, halve the nudge."""
    lengths = [param for param in search.params if not param.is_count]
    while share >= SMALLEST_SHARE:
        improved = False
        for param in lengths:
            nudge = (param.maximum - param.minimum) * share
            value = search.best[param.name]
            improved |= search.try_value(param, value + nudge) or search.try_value(param, value - nudge)
        if not improved:
            share /= 2


def scan_counts(search):
    """Try every whole number. Nudging is not enough here: 2 holes are not 'nearly' 3 holes."""
    improved = False
    for param in search.params:
        if param.is_count:
            for value in range(int(param.minimum), int(param.maximum) + 1):
                improved |= search.try_value(param, value)
    return improved


def fit(recipe_id, start, views, on_progress=None):
    """Find numbers whose outline matches the masks: lengths first, then counts, then again."""
    search = Search(recipe_id, start, [reduce_view(view) for view in views], on_progress)
    refine_lengths(search, share=1 / 4)
    for _round in range(MAX_ROUNDS):
        if not scan_counts(search):
            break
        refine_lengths(search, share=1 / 16)
    return FitResult(search.best, search.score, search.start_score, tuple(sorted(search.unseen)), search.builds)
