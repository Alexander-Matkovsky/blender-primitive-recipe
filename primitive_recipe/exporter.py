"""File names and output files. Nothing is exported unless the checklist passes."""

import json
from pathlib import Path

import bpy

from . import qa, reference


class ExportError(RuntimeError):
    """The asset was not exported."""


def asset_name(prefix, number, recipe_id, version):
    """For example AST_0001_bracket_v01."""
    name = f"{prefix}_{number:04d}_{recipe_id}_v{version:02d}"
    if not qa.NAME_PATTERN.match(name):
        raise ExportError(f"'{name}' does not follow the naming rule PREFIX_0001_name_v01.")
    return name


def next_version(folder, prefix, number, recipe_id):
    """The first version number that has no files yet, so old exports are never overwritten."""
    for version in range(1, 100):
        if not any(Path(folder).glob(asset_name(prefix, number, recipe_id, version) + "*")):
            return version
    raise ExportError("All 99 versions of this asset are used.")


def select_only(obj):
    bpy.context.view_layer.update()  # a model that was just built is not listed before this
    if obj.name not in bpy.context.view_layer.objects:
        raise ExportError("The model is not in the active scene.")
    for other in bpy.context.view_layer.objects:
        other.select_set(False)
    # A hidden or locked object cannot be selected, and Blender does not complain about it.
    obj.hide_select = obj.hide_viewport = False
    obj.hide_set(False)
    obj.select_set(True)
    if not obj.select_get():
        raise ExportError("The model cannot be selected. Is its collection hidden or locked?")
    bpy.context.view_layer.objects.active = obj


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def export_asset(obj, log, folder, limits=None, views=()):
    """Check, then write GLB, OBJ, build log, QA report and alignment pictures."""
    if obj.modifiers:
        raise ExportError("Apply or remove the modifiers first: the checks look at the mesh without them.")
    checks = qa.run_checks(obj, limits, log)
    failed = [check.name for check in checks if not check.passed]
    if failed:
        raise ExportError("Not exported, failed checks: " + ", ".join(failed) + ".")
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    base = folder / obj.name
    select_only(obj)
    bpy.ops.export_scene.gltf(filepath=f"{base}.glb", export_format="GLB", use_selection=True, export_yup=True)
    bpy.ops.wm.obj_export(filepath=f"{base}.obj", export_selected_objects=True, export_triangulated_mesh=True)
    write_json(folder / f"{obj.name}_log.json", {**log, "asset": obj.name})
    scores = {name: round(score, 4) for name, score in reference.score_mesh(obj.data, views).items()}
    write_json(folder / f"{obj.name}_qa.json",
               {"asset": obj.name, **qa.report(checks), "silhouette_match": scores})
    for view in views:
        reference.save_overlay(obj.data, view, folder / f"{obj.name}_align_{view.name}.png")
    return sorted(folder.glob(f"{obj.name}*"))
