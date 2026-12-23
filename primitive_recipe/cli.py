"""Command line: blender -b -c primitive_recipe <list | build | fit | check | replay> ..."""

import argparse
import sys
from pathlib import Path

import bmesh
import bpy

from . import asset, buildlog, exporter, qa, reference
from .builder import BuildError
from .recipes import RECIPES, RecipeError, defaults, get_recipe

COMMAND = "primitive_recipe"
EXPECTED_ERRORS = (RecipeError, BuildError, buildlog.LogError, reference.BadReference,
                   exporter.ExportError, OSError)
GLTF_SUFFIXES = {".glb", ".gltf"}
WELD_DISTANCE = 1e-6
_handles = []


def parse_values(recipe_id, pairs):
    """Turn ["width=0.2"] into {"width": 0.2}, on top of the defaults."""
    values = defaults(recipe_id)
    counts = {param.name for param in get_recipe(recipe_id).params if param.is_count}
    for pair in pairs:
        name, _, text = pair.partition("=")
        if name not in values:
            raise RecipeError(f"Unknown parameter for {recipe_id}: {name}.")
        try:
            values[name] = int(text) if name in counts else float(text)
        except ValueError as error:
            raise RecipeError(f"'{pair}' is not name=number.") from error
    return values


def print_checks(checks):
    for check in checks:
        print(f"  {'PASS' if check.passed else 'FAIL'}  {check.name}: {check.detail}")


def export(recipe_id, params, args, views=()):
    version = exporter.next_version(args.out, args.prefix, args.number, recipe_id)
    obj = asset.create(recipe_id, params, exporter.asset_name(args.prefix, args.number, recipe_id, version))
    log, limits = asset.get_log(obj), qa.Limits(max_triangles=args.max_triangles)
    print_checks(qa.run_checks(obj, limits, log))
    for path in exporter.export_asset(obj, log, args.out, limits, views):
        print(f"  wrote {path}")
    return 0


def run_list(_args):
    for recipe_id, recipe in RECIPES.items():
        print(f"{recipe_id}: {recipe.label}")
        for param in recipe.params:
            print(f"  {param.name} = {param.default:g}  ({param.minimum:g} to {param.maximum:g})")
    return 0


def run_build(args):
    return export(args.recipe, parse_values(args.recipe, args.set), args)


def run_fit(args):
    recipe_id, views = reference.load_reference(args.reference)
    result = reference.fit(recipe_id, parse_values(recipe_id, args.set), views)
    print(f"Silhouette match {result.start_score:.4f} -> {result.score:.4f} after {result.builds} builds")
    for name, value in result.params.items():
        note = "  (not visible in these views, left as it was)" if name in result.unseen else ""
        print(f"  {name} = {value:g}{note}")
    return export(recipe_id, result.params, args, views)


def weld(mesh):
    """Rejoin corners. The glTF format stores a corner once per normal, so sharp edges arrive split."""
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=WELD_DISTANCE)
        bm.to_mesh(mesh)
    finally:
        bm.free()


def import_models(path):
    """Load a model file and return its mesh objects."""
    suffix = path.suffix.lower()
    if suffix not in GLTF_SUFFIXES | {".obj"} or not path.is_file():
        raise exporter.ExportError(f"Give an existing .glb, .gltf or .obj file, not {path}.")
    before = set(bpy.data.objects)
    try:
        if suffix == ".obj":
            bpy.ops.wm.obj_import(filepath=str(path))
        else:
            bpy.ops.import_scene.gltf(filepath=str(path))
    except RuntimeError as error:  # this is how Blender reports a failed import
        raise exporter.ExportError(f"Blender cannot read {path.name}: {error}") from error
    models = [obj for obj in bpy.data.objects if obj not in before and obj.type == "MESH"]
    if suffix in GLTF_SUFFIXES:
        for obj in models:
            weld(obj.data)
    bpy.context.view_layer.update()
    return models


def run_check(args):
    models = import_models(Path(args.model))
    passed = bool(models)
    for obj in models:
        checks = qa.run_checks(obj, qa.Limits(max_triangles=args.max_triangles))
        print(obj.name)
        print_checks(checks)
        passed = passed and qa.all_passed(checks)
    return 0 if passed else 1


def run_replay(args):
    log = buildlog.read_log(args.log)
    _result, same = buildlog.replay(log)
    print(f"{len(log['steps'])} steps replayed: geometry is {'identical' if same else 'DIFFERENT'}")
    return 0 if same else 1


def make_parser():
    parser = argparse.ArgumentParser(prog=COMMAND, description="Build, fit and check primitive models.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show recipes and parameters").set_defaults(run=run_list)
    build = commands.add_parser("build", help="build one recipe and export it")
    build.add_argument("recipe", choices=RECIPES)
    build.set_defaults(run=run_build)
    fit = commands.add_parser("fit", help="fit a recipe to reference masks and export it")
    fit.add_argument("reference", help="reference JSON file")
    fit.set_defaults(run=run_fit)
    for command in (build, fit):
        command.add_argument("--set", action="append", default=[], metavar="NAME=VALUE")
        command.add_argument("--out", required=True, type=Path)
        command.add_argument("--prefix", default="AST")
        command.add_argument("--number", default=1, type=int)
        command.add_argument("--max-triangles", default=2000, type=int)
    check = commands.add_parser("check", help="run the checklist on a GLB or OBJ file")
    check.add_argument("model")
    check.add_argument("--max-triangles", default=2000, type=int)
    check.set_defaults(run=run_check)
    replay = commands.add_parser("replay", help="rebuild a model from its log and compare")
    replay.add_argument("log")
    replay.set_defaults(run=run_replay)
    return parser


def main(arguments):
    args = make_parser().parse_args(arguments)
    try:
        return args.run(args)
    except EXPECTED_ERRORS as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


def register():
    _handles.append(bpy.utils.register_cli_command(COMMAND, main))


def unregister():
    while _handles:
        bpy.utils.unregister_cli_command(_handles.pop())
