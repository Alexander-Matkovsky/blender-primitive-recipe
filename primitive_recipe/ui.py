"""The sidebar panel (3D Viewport > N > Recipe), its sliders and its buttons."""

from pathlib import Path

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty,
                       PointerProperty, StringProperty)
from bpy.types import Operator, Panel, PropertyGroup

from . import asset, buildlog, exporter, qa, reference
from .builder import BuildError
from .recipes import RECIPES, RecipeError

EXPECTED_ERRORS = (RecipeError, BuildError, buildlog.LogError, reference.BadReference,
                   exporter.ExportError, OSError)
PATH_OPTIONS = {"PATH_SUPPORTS_BLEND_RELATIVE"}  # allows "//", the folder of the .blend file


# ---------------------------------------------------------------- settings

def rebuild(settings):
    """Build with the current sliders. A bad combination is shown, not raised."""
    old = settings.live_asset()
    if old and old.mode != "OBJECT":
        settings.message = "Leave Edit Mode first."
        return
    if settings.asset and not old:
        # Deleted by the user, but our pointer still keeps it (and its name) in the file.
        asset.discard(settings.asset)
    try:
        name = exporter.asset_name(settings.prefix, settings.number, settings.recipe, 1)
        settings.asset = asset.create(settings.recipe, settings.values(), name, old)
        settings.message = ""
    except EXPECTED_ERRORS as error:
        settings.message = str(error)
    settings.checks.clear()
    settings.match = ""


def on_slider(self, _context):
    settings = self.id_data.primitive_recipe
    if settings.live and settings.live_asset():
        rebuild(settings)


def slider(param):
    """Turn a Param from recipes.py into a Blender slider."""
    shared = {"name": param.label, "default": int(param.default) if param.is_count else param.default,
              "min": int(param.minimum) if param.is_count else param.minimum,
              "max": int(param.maximum) if param.is_count else param.maximum, "update": on_slider}
    if param.is_count:
        return IntProperty(**shared)
    if param.name == "rung_height":  # a share of the height, not a length
        return FloatProperty(**shared, precision=2)
    return FloatProperty(**shared, subtype="DISTANCE", unit="LENGTH", precision=4, step=0.1)


def slider_group(recipe_id, recipe):
    """Create one PropertyGroup class per recipe, so sliders are never written by hand."""
    fields = {param.name: slider(param) for param in recipe.params}
    return type(f"PRIMITIVERECIPE_PG_{recipe_id}", (PropertyGroup,), {"__annotations__": fields})


SLIDER_GROUPS = {recipe_id: slider_group(recipe_id, recipe) for recipe_id, recipe in RECIPES.items()}


class PRIMITIVERECIPE_PG_check(PropertyGroup):
    passed: BoolProperty()
    detail: StringProperty()


class SettingsBase:
    recipe: EnumProperty(name="Recipe", items=[(key, recipe.label, "") for key, recipe in RECIPES.items()],
                         update=lambda self, context: on_recipe(self))
    live: BoolProperty(name="Live update", default=True, description="Rebuild while a slider moves")
    asset: PointerProperty(type=bpy.types.Object)
    message: StringProperty()
    checks: CollectionProperty(type=PRIMITIVERECIPE_PG_check)
    reference: StringProperty(name="Reference", subtype="FILE_PATH", options=PATH_OPTIONS,
                              description="Reference JSON file")
    match: StringProperty()
    folder: StringProperty(name="Folder", subtype="DIR_PATH", options=PATH_OPTIONS, default="//export")
    prefix: StringProperty(name="Prefix", default="AST", maxlen=5)
    number: IntProperty(name="Number", default=1, min=1, max=9999)
    max_triangles: IntProperty(name="Triangle limit", default=2000, min=12)

    def values(self):
        group = getattr(self, self.recipe)
        return {param.name: getattr(group, param.name) for param in RECIPES[self.recipe].params}

    def live_asset(self):
        """The current model, or None if the user has deleted it from the scene."""
        return self.asset if self.asset and self.asset.name in self.id_data.objects else None

    def limits(self):
        return qa.Limits(max_triangles=self.max_triangles)


PRIMITIVERECIPE_PG_settings = type("PRIMITIVERECIPE_PG_settings", (SettingsBase, PropertyGroup), {
    "__annotations__": {key: PointerProperty(type=group) for key, group in SLIDER_GROUPS.items()}})


def on_recipe(settings):
    if settings.live and settings.live_asset():
        rebuild(settings)


# ---------------------------------------------------------------- buttons

class RecipeOperator:
    """Shared behaviour: expected errors become a message, not a Python traceback."""

    bl_options = {"REGISTER", "UNDO"}
    needs_model = True

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT" and (
            not cls.needs_model or context.scene.primitive_recipe.live_asset() is not None)

    def execute(self, context):
        try:
            level, text = self.run(context, context.scene.primitive_recipe)
        except EXPECTED_ERRORS as error:
            level, text = "ERROR", str(error)
        self.report({level}, text)
        return {"CANCELLED"} if level == "ERROR" else {"FINISHED"}


class PRIMITIVERECIPE_OT_build(RecipeOperator, Operator):
    """Build the model from the sliders"""
    bl_idname, bl_label = "primitive_recipe.build", "Build"
    needs_model = False

    def run(self, _context, settings):
        rebuild(settings)
        if settings.message:
            return "ERROR", settings.message
        exporter.select_only(settings.asset)
        return "INFO", f"Built {settings.asset.name}"


class PRIMITIVERECIPE_OT_check(RecipeOperator, Operator):
    """Run the quality checklist on the model"""
    bl_idname, bl_label = "primitive_recipe.check", "Run Checks"

    def run(self, context, settings):
        context.view_layer.update()
        checks = qa.run_checks(settings.asset, settings.limits(), asset.get_log(settings.asset))
        settings.checks.clear()
        for check in checks:
            row = settings.checks.add()
            row.name, row.passed, row.detail = check.name, check.passed, check.detail
        failed = sum(not check.passed for check in checks)
        return ("WARNING", f"{failed} checks failed") if failed else ("INFO", "All checks passed")


class PRIMITIVERECIPE_OT_score(RecipeOperator, Operator):
    """Compare the model's outline with the reference masks"""
    bl_idname, bl_label = "primitive_recipe.score", "Score"

    def run(self, _context, settings):
        _recipe, views = reference.load_reference(bpy.path.abspath(settings.reference))
        scores = reference.score_mesh(settings.asset.data, views)
        settings.match = ", ".join(f"{name} {score:.1%}" for name, score in scores.items())
        return "INFO", f"Silhouette match: {settings.match}"


class PRIMITIVERECIPE_OT_fit(RecipeOperator, Operator):
    """Search for slider values whose outline matches the reference masks (takes some seconds)"""
    bl_idname, bl_label = "primitive_recipe.fit", "Fit to Reference"
    needs_model = False

    def run(self, _context, settings):
        recipe_id, views = reference.load_reference(bpy.path.abspath(settings.reference))
        live, settings.live = settings.live, False
        try:
            settings.recipe = recipe_id
            result = reference.fit(recipe_id, settings.values(), views)
            for name, value in result.params.items():
                setattr(getattr(settings, recipe_id), name, value)
        finally:
            settings.live = live
        rebuild(settings)
        if settings.message:
            return "ERROR", settings.message
        settings.match = f"{result.start_score:.1%} to {result.score:.1%}"
        unseen = f". Not visible in the views: {', '.join(result.unseen)}" if result.unseen else ""
        return "INFO", f"Silhouette match {settings.match} after {result.builds} builds{unseen}"


class PRIMITIVERECIPE_OT_export(RecipeOperator, Operator):
    """Check the model, then write GLB, OBJ, build log and QA report"""
    bl_idname, bl_label = "primitive_recipe.export", "Check and Export"

    def run(self, context, settings):
        if settings.folder.startswith("//") and not bpy.data.filepath:
            return "ERROR", "Save the .blend file first, or choose a full folder path."
        folder = Path(bpy.path.abspath(settings.folder))
        obj, log = settings.asset, asset.get_log(settings.asset)
        if log is None:
            return "ERROR", "This model has no build log. Press Build first."
        version = exporter.next_version(folder, settings.prefix, settings.number, log["recipe"])
        views = ()
        if settings.reference:
            recipe_id, loaded = reference.load_reference(bpy.path.abspath(settings.reference))
            views = loaded if recipe_id == log["recipe"] else ()
        old_name = obj.name
        obj.name = exporter.asset_name(settings.prefix, settings.number, log["recipe"], version)
        context.view_layer.update()
        try:
            files = exporter.export_asset(obj, log, folder, settings.limits(), views)
        except EXPECTED_ERRORS:
            obj.name = old_name
            raise
        return "INFO", f"Wrote {len(files)} files to {folder}"


# ---------------------------------------------------------------- panel

class PRIMITIVERECIPE_PT_main(Panel):
    bl_idname, bl_label = "PRIMITIVERECIPE_PT_main", "Primitive Recipe"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Recipe"

    def draw(self, context):
        layout, settings = self.layout, context.scene.primitive_recipe
        layout.prop(settings, "recipe", text="")
        sliders = layout.column(align=True)
        for param in RECIPES[settings.recipe].params:
            sliders.prop(getattr(settings, settings.recipe), param.name)
        row = layout.row(align=True)
        row.operator("primitive_recipe.build", icon="MOD_BUILD")
        row.prop(settings, "live", toggle=True)
        if settings.message:
            layout.label(text=settings.message, icon="ERROR")
        self.draw_reference(layout.box(), settings)
        self.draw_checks(layout.box(), settings)
        box = layout.box()
        box.prop(settings, "folder")
        row = box.row(align=True)
        row.prop(settings, "prefix", text="")
        row.prop(settings, "number")
        box.operator("primitive_recipe.export", icon="EXPORT")

    @staticmethod
    def draw_reference(box, settings):
        box.prop(settings, "reference")
        row = box.row(align=True)
        row.operator("primitive_recipe.score", icon="VIEWZOOM")
        row.operator("primitive_recipe.fit", icon="SHADERFX")
        if settings.match:
            box.label(text=f"Match: {settings.match}")

    @staticmethod
    def draw_checks(box, settings):
        row = box.row(align=True)
        row.operator("primitive_recipe.check", icon="CHECKMARK")
        row.prop(settings, "max_triangles", text="Tris")
        column = box.column(align=True)
        for check in settings.checks:
            line = column.row()
            line.alert = not check.passed
            text = check.name if check.passed else f"{check.name}: {check.detail}"
            line.label(text=text, icon="CHECKMARK" if check.passed else "CANCEL")


CLASSES = (*SLIDER_GROUPS.values(), PRIMITIVERECIPE_PG_check, PRIMITIVERECIPE_PG_settings,
           PRIMITIVERECIPE_OT_build, PRIMITIVERECIPE_OT_check, PRIMITIVERECIPE_OT_score,
           PRIMITIVERECIPE_OT_fit, PRIMITIVERECIPE_OT_export, PRIMITIVERECIPE_PT_main)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.primitive_recipe = PointerProperty(type=PRIMITIVERECIPE_PG_settings)


def unregister():
    del bpy.types.Scene.primitive_recipe
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
