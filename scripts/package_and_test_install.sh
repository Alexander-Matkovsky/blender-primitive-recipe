#!/bin/sh
# Build the installable zip, install it into an empty throw-away Blender profile, and use it there.
# Your own Blender settings are not touched: BLENDER_USER_RESOURCES points to a temporary folder.
set -e
cd "$(dirname "$0")/.."
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
profile=$(mktemp -d); out=$(mktemp -d)
trap 'rm -r "$profile" "$out"' EXIT
export BLENDER_USER_RESOURCES="$profile"

mkdir -p dist
"$BLENDER" -c extension validate primitive_recipe
"$BLENDER" -c extension build --source-dir primitive_recipe --output-dir dist
"$BLENDER" -c extension install-file -r user_default -e dist/primitive_recipe-1.0.0.zip

echo "--- build, check, replay with the installed add-on ---"
"$BLENDER" -c primitive_recipe build hydrant --set bolts=6 --out "$out"
"$BLENDER" -c primitive_recipe check "$out/AST_0001_hydrant_v01.glb"
"$BLENDER" -c primitive_recipe replay "$out/AST_0001_hydrant_v01_log.json"

echo "--- the panel and its button exist after a normal start ---"
"$BLENDER" -b --python-exit-code 1 --python-expr "
import bpy
assert bpy.types.VIEW3D_PT_tools_active and bpy.types.PRIMITIVERECIPE_PT_main
assert bpy.ops.primitive_recipe.build() == {'FINISHED'}
print('Built from the installed add-on:', bpy.context.scene.primitive_recipe.asset.name)"
echo "INSTALL TEST PASSED"
