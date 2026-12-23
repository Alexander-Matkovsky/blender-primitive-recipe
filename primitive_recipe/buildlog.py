"""The build log (trajectory log): a JSON record that can rebuild the same mesh."""

import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import bpy

from . import builder
from .recipes import Step

SCHEMA = "primitive-recipe-log/1"
HASH_DECIMALS = 5  # compare positions to a hundredth of a millimetre
MIN_VOLUME_CHANGE = 1e-4  # cubic centimetres
STEP_FIELDS = {"name", "op", "shape", "size", "location", "rotation", "material"}


class LogError(ValueError):
    """The file is not a build log this add-on can use."""


def fingerprint(mesh):
    """A short code for the mesh. Moving a corner, flipping a face or changing a material changes it.

    Each face is written as its corner positions, in order, plus its material name. The order
    of the corners holds the direction of the normal. Faces are sorted, so their order in the
    file does not matter.
    """
    points = [tuple(round(value, HASH_DECIMALS) + 0.0 for value in vertex.co) for vertex in mesh.vertices]
    faces = []
    for face in mesh.polygons:
        corners = [points[index] for index in face.vertices]
        first = corners.index(min(corners))  # always start at the same corner
        material = mesh.materials[face.material_index] if face.material_index < len(mesh.materials) else None
        faces.append([corners[first:] + corners[:first], material.name if material else ""])
    return hashlib.sha256(json.dumps(sorted(faces)).encode()).hexdigest()[:16]


def make_log(recipe_id, params, steps, result):
    """Combine what was asked (steps) with what happened (records)."""
    actions = [{"index": index, **asdict(step), "result": record}
               for index, (step, record) in enumerate(zip(steps, result.records), start=1)]
    return {
        "schema": SCHEMA,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "blender": bpy.app.version_string,
        "units": {"length": "metre", "angle": "degree", "up": "Z"},
        "recipe": recipe_id,
        "params": dict(params),
        "steps": actions,
        "fingerprint": fingerprint(result.mesh),
    }


def parse_step(data):
    if not isinstance(data, dict) or not STEP_FIELDS <= data.keys():
        raise LogError("A step in the log is incomplete.")
    if data["material"] not in builder.MATERIALS:
        raise LogError(f"Unknown material '{data['material']}' in the log.")
    fields = {key: data[key] for key in STEP_FIELDS}
    return Step(**{**fields, "location": tuple(data["location"]), "rotation": tuple(data["rotation"])})


def parse_log(text):
    """Read a log from text and check it before anything is built from it."""
    try:
        log = json.loads(text)
    except json.JSONDecodeError as error:
        raise LogError(f"The log is not valid JSON: {error}") from error
    if not isinstance(log, dict) or log.get("schema") != SCHEMA:
        raise LogError(f"This is not a '{SCHEMA}' file.")
    if not isinstance(log.get("steps"), list) or not log["steps"] or "fingerprint" not in log:
        raise LogError("The log has no steps or no fingerprint.")
    return log


def read_log(path):
    try:
        return parse_log(Path(path).read_text(encoding="utf-8"))
    except UnicodeDecodeError as error:
        raise LogError(f"{path} is not a text file.") from error


def replay(log):
    """Rebuild from the steps alone. Returns the result and whether the geometry is the same."""
    try:
        result = builder.build([parse_step(step) for step in log["steps"]])
    except (KeyError, TypeError, ValueError) as error:
        raise LogError(f"A step in the log has wrong or missing values: {error}") from error
    return result, fingerprint(result.mesh) == log["fingerprint"]


def wrong_steps(log):
    """Steps that did not do their job: an add must gain volume, a cut must remove some."""
    wrong, previous = [], 0.0
    for step in log["steps"]:
        volume = step["result"]["volume_cm3"]
        gained = volume - previous
        if (gained if step["op"] == "add" else -gained) < MIN_VOLUME_CHANGE:
            wrong.append(step["name"])
        previous = volume
    return wrong
