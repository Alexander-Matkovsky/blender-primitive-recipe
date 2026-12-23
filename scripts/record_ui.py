"""Drive the installed add-on in a real Blender window and save a screenshot after each action.

Started by scripts/make_video.sh with a throw-away profile. Arguments after "--": output folder.
Every frame is Blender's own screenshot of its interface; nothing is drawn afterwards.
"""

import json
import sys
import traceback
from pathlib import Path

import bpy

OUT = Path(sys.argv[sys.argv.index("--") + 1])
ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "examples" / "references" / "bracket" / "reference.json"
DEMO_FILE = ROOT / "examples" / "demo_recording.blend"  # saved so that short // paths work; removed at the end


def view_area():
    return next(area for area in bpy.context.window_manager.windows[0].screen.areas if area.type == "VIEW_3D")


def aim(distance, height, turn=(1.12, 0.0, 0.62)):
    from mathutils import Euler
    region = view_area().spaces.active.region_3d
    region.view_perspective = "PERSP"
    region.view_location = (0, 0, height)
    region.view_rotation = Euler(turn).to_quaternion()
    region.view_distance = distance


def prepare():
    preferences = bpy.context.preferences
    preferences.view.show_splash = False
    preferences.view.ui_scale = 1.25
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    space = view_area().spaces.active
    space.show_region_ui, space.show_region_toolbar = True, False
    space.shading.color_type = "MATERIAL"
    space.shading.show_cavity = True
    space.overlay.show_cursor = space.overlay.show_relationship_lines = False
    space.overlay.show_outline_selected = False
    space.clip_start = 0.001


def glide(group, name, target, frames):
    """Move a slider step by step, like a hand would."""
    start = getattr(group, name)
    for frame in range(1, frames + 1):
        share = frame / frames
        value = start + (target - start) * share * share * (3 - 2 * share)
        setattr(group, name, round(value) if isinstance(start, int) else value)
        yield


def hold(frames):
    for _ in range(frames):
        yield


def scene_sliders(settings):
    aim(0.55, 0.06)
    yield from hold(6)
    bpy.ops.primitive_recipe.build()
    yield from hold(10)
    for name, value, frames in (("width", 0.22, 30), ("holes_per_side", 3, 14), ("height", 0.19, 26),
                                ("thickness", 0.018, 20), ("hole_radius", 0.009, 16)):
        yield from glide(settings.bracket, name, value, frames)
    yield from hold(8)


def scene_recipes(settings):
    for recipe, camera, moves in (
            ("hydrant", (2.6, 0.42), (("height", 1.1, 24), ("outlet_radius", 0.09, 16), ("bolts", 12, 14))),
            ("mug", (0.34, 0.05), (("height", 0.13, 22), ("handle_radius", 0.045, 18), ("segments", 12, 16))),
            ("stool", (2.5, 0.36), (("legs", 6, 12), ("splay", 0.13, 22), ("seat_radius", 0.23, 16)))):
        aim(*camera)
        settings.recipe = recipe
        yield from hold(5)
        for name, value, frames in moves:
            yield from glide(getattr(settings, recipe), name, value, frames)
        yield from hold(4)


def scene_fit(settings):
    """Run the real search once, then show each improvement it found, in order."""
    package = sys.modules[type(settings).__module__.rsplit(".", 1)[0]]
    from importlib import import_module
    reference = import_module(package.__name__ + ".reference")
    recipes = import_module(package.__name__ + ".recipes")
    _recipe, views = reference.load_reference(REFERENCE)
    start = recipes.defaults("bracket")
    history = [(start, reference.Search("bracket", start, views).score)]
    result = reference.fit("bracket", start, views, lambda values, score: history.append((dict(values), score)))
    aim(0.55, 0.05)
    settings.live = False
    settings.recipe = "bracket"
    settings.reference = "//references/bracket/reference.json"
    for index, (values, _score) in enumerate(history):
        for name, value in values.items():
            setattr(settings.bracket, name, value)
        bpy.ops.primitive_recipe.build()
        bpy.ops.primitive_recipe.score()
        for view in views[:1]:
            reference.save_overlay(settings.asset.data, view, OUT / f"overlay_{index:03d}.png")
        yield
    (OUT / "fit.json").write_text(json.dumps({"scores": [score for _values, score in history],
                                              "builds": result.builds}))
    settings.live = True
    yield from hold(8)


def scene_checks(settings):
    bpy.ops.primitive_recipe.check()
    yield from hold(20)
    import bmesh
    mesh = settings.asset.data
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bm.faces.ensure_lookup_table()
    towards_camera = [face for face in bm.faces if face.normal.y < -0.9]
    biggest = max(towards_camera, key=lambda face: face.calc_area())
    bmesh.ops.delete(bm, geom=[biggest], context="FACES_ONLY")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    yield from hold(8)
    bpy.ops.primitive_recipe.check()
    yield from hold(24)
    bpy.ops.primitive_recipe.build()
    bpy.ops.primitive_recipe.check()
    yield from hold(8)


def scene_export(settings):
    bpy.ops.primitive_recipe.export()
    yield from hold(6)


SCENES = (scene_sliders, scene_recipes, scene_fit, scene_checks, scene_export)


def frames():
    settings = bpy.context.scene.primitive_recipe
    for scene in SCENES:
        for index, _ in enumerate(scene(settings)):
            yield f"{scene.__name__.removeprefix('scene_')}_{index:03d}.png"


def screenshot(path):
    window = bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=window, area=view_area()):
        bpy.ops.wm.redraw_timer(type="DRAW_WIN_SWAP", iterations=1)
        bpy.ops.screen.screenshot(filepath=str(path))


STATE = {"ticks": 0, "frames": None}


def tick():
    """Called by Blender again and again. A crash must close the window, not leave it open."""
    try:
        STATE["ticks"] += 1
        if STATE["ticks"] == 1:
            prepare()
            with bpy.context.temp_override(window=bpy.context.window_manager.windows[0], area=view_area()):
                bpy.ops.screen.screen_full_area()
            return 0.5
        if STATE["ticks"] == 2:
            sidebar = next(region for region in view_area().regions if region.type == "UI")
            sidebar.active_panel_category = "Recipe"
            bpy.ops.wm.save_as_mainfile(filepath=str(DEMO_FILE))
            bpy.context.scene.primitive_recipe.folder = "//exports"
            STATE["frames"] = frames()
            return 0.5
        name = next(STATE["frames"], None)
        if name is None:
            DEMO_FILE.unlink()
            (OUT / "done").touch()
            bpy.ops.wm.quit_blender()
            return None
        screenshot(OUT / name)
        return 0.01
    except Exception:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()
        return None


bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
