"""Shared set-up for the tests: makes the add-on importable and registers it once."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import bpy  # noqa: E402
import primitive_recipe  # noqa: E402

REFERENCES = ROOT / "examples" / "references"
_registered = []


def fresh_scene():
    """An empty file with the add-on switched on, so tests cannot affect each other."""
    if _registered:
        primitive_recipe.unregister()
        _registered.clear()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    primitive_recipe.register()
    _registered.append(True)


def add_object(mesh, name="AST_0001_test_v01"):
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.update()
    return obj


def failed_names(checks):
    return {check.name for check in checks if not check.passed}
