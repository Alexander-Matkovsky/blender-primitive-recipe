"""The asset object: puts a finished build into the scene together with its log."""

import json

import bpy

from . import builder, buildlog
from .recipes import make_steps

LOG_KEY = "primitive_recipe_log"


def discard(obj):
    """Remove an object and its mesh from the file."""
    mesh = obj.data
    bpy.data.objects.remove(obj)
    if mesh.users == 0:
        bpy.data.meshes.remove(mesh)


def show(result, log, name, obj=None):
    """Put the mesh into obj, or into a new object, and store the log on it."""
    if obj is None:
        obj = bpy.data.objects.new(name, result.mesh)
        bpy.context.scene.collection.objects.link(obj)
    else:
        old, obj.data = obj.data, result.mesh
        if old.users == 0:
            bpy.data.meshes.remove(old)
    obj.name = obj.data.name = name
    obj[LOG_KEY] = json.dumps(log)
    return obj


def create(recipe_id, params, name, obj=None):
    """Numbers in, finished object out."""
    steps = make_steps(recipe_id, params)
    result = builder.build(steps)
    return show(result, buildlog.make_log(recipe_id, params, steps, result), name, obj)


def get_log(obj):
    """The log stored on the object, or None for objects made by hand."""
    text = obj.get(LOG_KEY)
    return buildlog.parse_log(text) if text else None
