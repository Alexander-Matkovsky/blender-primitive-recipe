"""Recipes: functions that turn a few numbers into an ordered list of build steps.

This file does not import Blender, so the design logic can be read and tested alone.
All lengths are metres, all angles are degrees, Z is up and the model stands on Z = 0.
"""

from dataclasses import dataclass, field
from math import acos, atan2, cos, degrees, dist, pi, sin

# Cutters stick out of the surface by this much. If a cutter ended exactly on the
# surface, the Boolean would have to guess which side the shared face belongs to.
OVERSHOOT = 0.002


class RecipeError(ValueError):
    """The numbers do not describe a model that can be built."""


@dataclass(frozen=True)
class Param:
    """One adjustable control: a slider in the interface, --set name=value on the command line."""

    name: str
    label: str
    default: float
    minimum: float
    maximum: float
    is_count: bool = False


@dataclass(frozen=True)
class Step:
    """One build action: add a primitive to the model, or cut it out of the model."""

    name: str
    op: str  # "add" (Boolean union) or "cut" (Boolean difference)
    shape: str  # "box", "cylinder", "cone", "sphere" or "prism" (an extruded outline)
    size: dict = field(default_factory=dict)
    location: tuple = (0.0, 0.0, 0.0)
    rotation: tuple = (0.0, 0.0, 0.0)
    material: str = "steel"


@dataclass(frozen=True)
class Recipe:
    label: str
    params: tuple
    make_steps: object  # function: dict of values -> list of Step


def require(condition, message):
    if not condition:
        raise RecipeError(message)


def rod(name, start, end, radius, segments, material):
    """A cylinder between two points: move it to the middle, then tilt and turn it."""
    length = dist(start, end)
    dx, dy, dz = (b - a for a, b in zip(start, end))
    middle = tuple((a + b) / 2 for a, b in zip(start, end))
    tilt, turn = degrees(acos(dz / length)), degrees(atan2(dy, dx))
    size = {"radius": radius, "depth": length, "segments": segments}
    return Step(name, "add", "cylinder", size, middle, (0.0, tilt, turn), material)


def bracket_steps(p):
    """Shelf bracket: an extruded L, a triangular rib, and rows of screw holes."""
    width, depth, height, thick = p["width"], p["depth"], p["height"], p["thickness"]
    radius, per_side = p["hole_radius"], p["holes_per_side"]
    rib = thick
    side = (width - rib) / 2  # free width on each side of the rib
    pitch = side / per_side
    require(min(depth, height) > 3 * thick, "Thickness is too large for the bracket's arms.")
    require(pitch > 2 * radius + 0.002, "The holes overlap: use fewer or smaller holes, or a wider bracket.")
    hole_y = -(thick + (depth - thick) * 0.62)
    hole_z = thick + (height - thick) * 0.62
    require(depth + hole_y > radius + 0.002 and height - hole_z > radius + 0.002,
            "The holes break through the end of an arm.")

    # The outline is drawn in the (Y, Z) plane and extruded along X.
    outline = [(0, 0), (0, height), (-thick, height), (-thick, thick), (-depth, thick), (-depth, 0)]
    # The rib starts inside the arms, so the two solids truly overlap.
    inner = thick * 0.5
    rib_outline = [(-inner, inner), (-inner, height * 0.85), (-thick, height * 0.85),
                   (-depth * 0.85, thick), (-depth * 0.85, inner)]
    steps = [
        Step("l_profile", "add", "prism", {"outline": outline, "depth": width}, material="painted"),
        Step("rib", "add", "prism", {"outline": rib_outline, "depth": rib}, material="painted"),
    ]
    hole = {"radius": radius, "depth": thick + 2 * OVERSHOOT, "segments": 16}
    for sign, side_name in ((-1, "left"), (1, "right")):
        for index in range(per_side):
            x = sign * (rib / 2 + pitch * (index + 0.5))
            steps.append(Step(f"floor_hole_{side_name}_{index + 1}", "cut", "cylinder", hole,
                              (x, hole_y, thick / 2), material="steel"))
            steps.append(Step(f"wall_hole_{side_name}_{index + 1}", "cut", "cylinder", hole,
                              (x, -thick / 2, hole_z), (90.0, 0.0, 0.0), "steel"))
    return steps


def mug_steps(p):
    """Mug: a ring for the handle first, then the body over it, then the hollow inside."""
    radius, height, wall = p["radius"], p["height"], p["wall"]
    ring, grip, segments = p["handle_radius"], p["handle_thickness"], p["segments"]
    require(wall < radius * 0.5, "The wall is too thick for this radius.")
    require(ring < height * 0.48, "The handle is taller than the mug.")
    require(grip < ring * 0.6, "The handle is too thick: a finger hole is needed.")
    require(ring - grip > wall, "The handle's hole would be hidden inside the wall.")
    centre, along_y = (radius * 0.95, 0.0, height * 0.52), (90.0, 0.0, 0.0)
    band = grip * 1.6
    return [
        Step("handle_disc", "add", "cylinder",
             {"radius": ring, "depth": band, "segments": 24}, centre, along_y, "glaze"),
        Step("handle_hole", "cut", "cylinder",
             {"radius": ring - grip, "depth": band + 2 * OVERSHOOT, "segments": 24}, centre, along_y, "glaze"),
        Step("body", "add", "cylinder",
             {"radius": radius, "depth": height, "segments": segments}, (0, 0, height / 2), material="glaze"),
        Step("hollow", "cut", "cylinder",
             {"radius": radius - wall, "depth": height, "segments": segments}, (0, 0, height / 2 + wall),
             material="inside"),
    ]


def hydrant_steps(p):
    """Street hydrant: uses all the round primitives, plus shallow cuts in the outlets."""
    radius, height, segments = p["radius"], p["height"], p["segments"]
    outlet, reach, bolts = p["outlet_radius"], p["outlet_reach"], p["bolts"]
    flange_r, flange_h = radius * 1.45, height * 0.06
    shoulder = height - radius * 1.35  # where the straight body ends and the dome begins
    outlet_z = shoulder * 0.72
    require(outlet < radius * 0.85, "The outlets are wider than the body.")
    require(shoulder * 0.28 > outlet + height * 0.03, "The outlets touch the collar: use a taller or slimmer body.")
    disc = {"segments": segments}
    steps = [
        Step("flange", "add", "cylinder", {"radius": flange_r, "depth": flange_h, **disc},
             (0, 0, flange_h / 2), material="painted"),
        Step("body", "add", "cylinder", {"radius": radius, "depth": shoulder - flange_h / 2, **disc},
             (0, 0, (shoulder + flange_h / 2) / 2), material="painted"),
        Step("collar", "add", "cylinder", {"radius": radius * 1.18, "depth": height * 0.05, **disc},
             (0, 0, shoulder), material="painted"),
        Step("dome", "add", "sphere", {"radius": radius * 0.96, "segments": segments, "rings": 10},
             (0, 0, shoulder), material="painted"),
    ]
    tip = shoulder + radius * 0.8
    steps.append(Step("cap", "add", "cone",
                      {"radius": radius * 0.42, "radius_top": radius * 0.24, "depth": height - tip, "segments": 6},
                      (0, 0, (height + tip) / 2), material="steel"))
    for name, turn in (("left", 180.0), ("right", 0.0), ("front", -90.0)):
        length, angle = radius + reach, turn * pi / 180
        def out(distance):
            return (cos(angle) * distance, sin(angle) * distance, outlet_z)
        steps.append(Step(f"outlet_{name}", "add", "cylinder",
                          {"radius": outlet, "depth": length, "segments": 12},
                          out(length / 2), (0.0, 90.0, turn), "steel"))
        steps.append(Step(f"outlet_{name}_recess", "cut", "cylinder",
                          {"radius": outlet * 0.65, "depth": reach, "segments": 12},
                          out(length), (0.0, 90.0, turn), "rubber"))
    ring = (radius + flange_r) / 2
    bolt_r = (flange_r - radius) * 0.26
    for index in range(bolts):
        angle = 2 * pi * (index + 0.5) / bolts
        steps.append(Step(f"bolt_{index + 1}", "add", "cylinder",
                          {"radius": bolt_r, "depth": flange_h * 1.2, "segments": 6},
                          (cos(angle) * ring, sin(angle) * ring, flange_h), material="steel"))
    return steps


def stool_steps(p):
    """Bar stool: tilted legs and rungs, then one flat cut that levels all the feet."""
    seat_r, seat_h, height = p["seat_radius"], p["seat_thickness"], p["height"]
    leg_r, legs, splay = p["leg_radius"], p["legs"], p["splay"]
    rung_z = height * p["rung_height"]
    top_r = seat_r * 0.62
    require(leg_r < top_r * 0.4, "The legs are too thick for this seat.")
    seat_low = height - seat_h
    require(rung_z > 3 * leg_r and rung_z < seat_low - 3 * leg_r, "The rungs touch the seat or the floor.")

    def leg_point(index, z):
        """The centre of a leg at height z. Legs lean outwards towards the floor."""
        angle = 2 * pi * (index + 0.5) / legs
        distance = top_r + splay * (1 - z / seat_low)
        return (cos(angle) * distance, sin(angle) * distance, z)

    below, inside_seat = -2 * leg_r, seat_low + seat_h * 0.5
    steps = [Step("seat", "add", "cylinder", {"radius": seat_r, "depth": seat_h, "segments": 32},
                  (0, 0, height - seat_h / 2), material="wood")]
    for index in range(legs):
        steps.append(rod(f"leg_{index + 1}", leg_point(index, below), leg_point(index, inside_seat),
                         leg_r, 12, "painted"))
    for index in range(legs):
        steps.append(rod(f"rung_{index + 1}", leg_point(index, rung_z), leg_point(index + 1, rung_z),
                         leg_r * 0.6, 8, "steel"))
    span = 4 * (top_r + splay + leg_r)
    steps.append(Step("level_feet", "cut", "box", {"x": span, "y": span, "z": 1.0}, (0, 0, -0.5),
                      material="rubber"))
    return steps


RECIPES = {
    "bracket": Recipe("Shelf bracket", (
        Param("width", "Width", 0.12, 0.05, 0.30),
        Param("depth", "Depth", 0.10, 0.05, 0.25),
        Param("height", "Height", 0.14, 0.05, 0.30),
        Param("thickness", "Thickness", 0.010, 0.004, 0.025),
        Param("hole_radius", "Hole radius", 0.006, 0.002, 0.015),
        Param("holes_per_side", "Holes per side", 1, 1, 4, True),
    ), bracket_steps),
    "mug": Recipe("Mug", (
        Param("radius", "Radius", 0.042, 0.025, 0.07),
        Param("height", "Height", 0.095, 0.05, 0.16),
        Param("wall", "Wall", 0.004, 0.002, 0.012),
        Param("handle_radius", "Handle radius", 0.030, 0.015, 0.05),
        Param("handle_thickness", "Handle thickness", 0.009, 0.004, 0.02),
        Param("segments", "Segments", 32, 12, 64, True),
    ), mug_steps),
    "hydrant": Recipe("Street hydrant", (
        Param("radius", "Body radius", 0.13, 0.08, 0.20),
        Param("height", "Height", 0.80, 0.50, 1.20),
        Param("outlet_radius", "Outlet radius", 0.065, 0.03, 0.12),
        Param("outlet_reach", "Outlet reach", 0.07, 0.03, 0.15),
        Param("bolts", "Bolts", 8, 4, 12, True),
        Param("segments", "Segments", 24, 12, 48, True),
    ), hydrant_steps),
    "stool": Recipe("Bar stool", (
        Param("seat_radius", "Seat radius", 0.17, 0.12, 0.25),
        Param("seat_thickness", "Seat thickness", 0.035, 0.02, 0.07),
        Param("height", "Height", 0.68, 0.40, 0.90),
        Param("leg_radius", "Leg radius", 0.014, 0.008, 0.025),
        Param("legs", "Legs", 4, 3, 6, True),
        Param("splay", "Splay", 0.07, 0.0, 0.15),
        Param("rung_height", "Rung height (share)", 0.32, 0.20, 0.70),
    ), stool_steps),
}


def get_recipe(recipe_id):
    require(recipe_id in RECIPES, f"Unknown recipe '{recipe_id}'. Available: {', '.join(RECIPES)}.")
    return RECIPES[recipe_id]


def defaults(recipe_id):
    return {param.name: param.default for param in get_recipe(recipe_id).params}


def make_steps(recipe_id, values=None):
    """Check the numbers, fill in the defaults, and return the ordered build steps."""
    recipe = get_recipe(recipe_id)
    values = dict(values or {})
    unknown = set(values) - {param.name for param in recipe.params}
    require(not unknown, f"Unknown parameter for {recipe_id}: {', '.join(sorted(unknown))}.")
    checked = {}
    for param in recipe.params:
        value = values.get(param.name, param.default)
        require(isinstance(value, (int, float)) and not isinstance(value, bool),
                f"{param.label} must be a number.")
        # The small margin forgives Blender's 32-bit sliders: 0.12 arrives as 0.11999999731.
        margin = 1e-6
        require(param.minimum - margin <= value <= param.maximum + margin,
                f"{param.label} must be between {param.minimum:g} and {param.maximum:g}, got {value:g}.")
        checked[param.name] = int(round(value)) if param.is_count else round(float(value), 6)
    return recipe.make_steps(checked)
