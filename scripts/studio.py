"""Shared render helpers: camera, light, floor. Used only to make pictures, not by the add-on."""

import bpy
from mathutils import Vector

VIEW_DIRECTIONS = {"front": (0, -1, 0), "right": (1, 0, 0), "top": (0, 0, 1)}


def clean_scene(width, height, samples=32):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = samples
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "AgX"
    return scene


def add_camera(location, target, ortho_scale=None, lens=60):
    data = bpy.data.cameras.new("camera")
    camera = bpy.data.objects.new("camera", data)
    camera.location = location
    camera.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    data.lens, data.clip_start = lens, 0.001
    if ortho_scale:
        data.type, data.ortho_scale = "ORTHO", ortho_scale
    bpy.context.scene.collection.objects.link(camera)
    bpy.context.scene.camera = camera
    return camera


def add_area_light(location, target, size, power):
    data = bpy.data.lights.new("area", "AREA")
    data.size, data.energy = size, power
    light = bpy.data.objects.new("area", data)
    light.location = location
    light.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(light)


def add_world(color, strength):
    world = bpy.data.worlds.new("world")
    bpy.context.scene.world = world
    background = next(node for node in world.node_tree.nodes if node.type == "BACKGROUND")
    background.inputs["Color"].default_value = (*color, 1.0)
    background.inputs["Strength"].default_value = strength


def light_object(size):
    """Key, fill and rim light, scaled to the object so small and large models look alike."""
    target = (0, 0, size * 0.45)
    add_area_light((-1.6 * size, -1.8 * size, 2.4 * size), target, 0.45 * size, 75 * size**2)
    add_area_light((2.4 * size, -1.2 * size, 1.2 * size), target, 1.8 * size, 28 * size**2)
    add_area_light((0.6 * size, 2.2 * size, 1.8 * size), target, 1.0 * size, 60 * size**2)


def add_floor(size, color):
    mesh = bpy.data.meshes.new("floor")
    s, back, up = 30 * size, 6 * size, 30 * size
    mesh.from_pydata([(-s, -s, 0), (s, -s, 0), (s, back, 0), (-s, back, 0)], [], [(0, 1, 2, 3)])
    material = bpy.data.materials.new("floor")
    shader = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (*color, 1.0)
    shader.inputs["Roughness"].default_value = 0.7
    mesh.materials.append(material)
    bpy.context.scene.collection.objects.link(bpy.data.objects.new("floor", mesh))


def render(path):
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
