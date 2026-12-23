"""Primitive Recipe: low-poly models from primitives, Booleans and a replayable log.

Files, in the order the data flows:
    recipes.py    numbers in, list of build steps out (plain Python, no Blender)
    builder.py    build steps in, Blender mesh out
    buildlog.py   the JSON record of a build, and how to replay it
    reference.py  compare a mesh with 2D masks, and fit the numbers to them
    qa.py         the quality checklist
    exporter.py   file names, GLB / OBJ / JSON output
    ui.py, cli.py the two ways to use all of the above
"""

from . import cli, ui


def register():
    ui.register()
    cli.register()


def unregister():
    cli.unregister()
    ui.unregister()
