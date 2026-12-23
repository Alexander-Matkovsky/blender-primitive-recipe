"""Turn build steps into one clean Blender mesh with Booleans, materials and UVs."""

from contextlib import contextmanager
from dataclasses import dataclass
from math import radians

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from .recipes import RecipeError

TINY_EDGE = 1e-5  # a hundredth of a millimetre
SMOOTH_ANGLE = radians(35)
FLAT_SHAPES = {"box", "prism"}  # the round shapes are shaded smooth
OPERATIONS = {"add": "UNION", "cut": "DIFFERENCE"}

# name: (red, green, blue, metallic, roughness)
MATERIALS = {
    "painted": (0.62, 0.05, 0.03, 0.0, 0.42),
    "steel": (0.55, 0.57, 0.60, 1.0, 0.35),
    "glaze": (0.05, 0.20, 0.32, 0.0, 0.22),
    "inside": (0.80, 0.76, 0.68, 0.0, 0.35),
    "wood": (0.45, 0.24, 0.10, 0.0, 0.55),
    "rubber": (0.03, 0.03, 0.03, 0.0, 0.80),
}
MATERIAL_ORDER = tuple(MATERIALS)


class BuildError(RuntimeError):
    """Blender could not carry out a build step."""


@dataclass(frozen=True)
class BuildResult:
    mesh: object
    records: tuple  # one measurement per step, used by the build log


def get_material(name):
    """Reuse the material if the file already has it, otherwise create it."""
    label = f"PR_{name}"
    material = bpy.data.materials.get(label)
    if material:
        return material
    red, green, blue, metallic, roughness = MATERIALS[name]
    material = bpy.data.materials.new(label)
    material.diffuse_color = (red, green, blue, 1.0)
    material.metallic, material.roughness = metallic, roughness
    shader = next(node for node in material.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (red, green, blue, 1.0)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    return material


def add_shape(bm, step):
    """Create the raw primitive, centred on the origin."""
    size = step.size
    if step.shape == "box":
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=(size["x"], size["y"], size["z"]), verts=bm.verts)
    elif step.shape in {"cylinder", "cone"}:
        bmesh.ops.create_cone(bm, cap_ends=True, segments=size["segments"], radius1=size["radius"],
                              radius2=size.get("radius_top", size["radius"]), depth=size["depth"])
    elif step.shape == "sphere":
        bmesh.ops.create_uvsphere(bm, u_segments=size["segments"], v_segments=size["rings"],
                                  radius=size["radius"])
    elif step.shape == "prism":
        half = size["depth"] / 2
        rings = [[bm.verts.new((x, y, z)) for y, z in size["outline"]] for x in (-half, half)]
        bm.faces.new(rings[0])
        bm.faces.new(rings[1])
        count = len(rings[0])
        for i in range(count):
            j = (i + 1) % count
            bm.faces.new((rings[0][i], rings[0][j], rings[1][j], rings[1][i]))
    else:
        raise RecipeError(f"Unknown shape '{step.shape}' in step '{step.name}'.")


def primitive_mesh(step):
    """One primitive, moved into place, with outward normals and its material."""
    bm = bmesh.new()
    try:
        add_shape(bm, step)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=TINY_EDGE)
        # Point the normals outwards before moving: they are not refreshed by the move, and an
        # inside-out primitive would turn a union into a cut.
        bm.normal_update()
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        turn = Euler([radians(angle) for angle in step.rotation], "XYZ").to_matrix().to_4x4()
        bm.transform(Matrix.Translation(Vector(step.location)) @ turn)
        slot = MATERIAL_ORDER.index(step.material)
        for face in bm.faces:
            face.material_index = slot
            face.smooth = step.shape not in FLAT_SHAPES
        mesh = bpy.data.meshes.new(step.name)
        bm.to_mesh(mesh)
        # Every primitive carries the same slots, so slot numbers survive the Booleans.
        for name in MATERIAL_ORDER:
            mesh.materials.append(get_material(name))
        return mesh
    finally:
        bm.free()


@contextmanager
def boolean_workshop():
    """A private scene for Booleans, so the user's own scene is never recalculated."""
    scene = bpy.data.scenes.new("PR_workshop")
    placeholder = bpy.data.meshes.new("PR_placeholder")
    base = bpy.data.objects.new("PR_base", placeholder)
    tool = bpy.data.objects.new("PR_tool", placeholder)
    for item in (base, tool):
        scene.collection.objects.link(item)
    modifier = base.modifiers.new("boolean", "BOOLEAN")
    modifier.object, modifier.solver, modifier.material_mode = tool, "MANIFOLD", "INDEX"

    def combine(base_mesh, tool_mesh, op):
        base.data, tool.data, modifier.operation = base_mesh, tool_mesh, OPERATIONS[op]
        layer = scene.view_layers[0]
        layer.update()
        result = bpy.data.meshes.new_from_object(base.evaluated_get(layer.depsgraph))
        base.data = tool.data = placeholder
        bpy.data.meshes.remove(base_mesh)
        bpy.data.meshes.remove(tool_mesh)
        return result

    try:
        yield combine
    finally:
        bpy.data.objects.remove(base)
        bpy.data.objects.remove(tool)
        bpy.data.meshes.remove(placeholder)
        bpy.data.scenes.remove(scene)


def measure(mesh):
    """The facts written into the log after every step."""
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        volume = bm.calc_volume(signed=True)
    finally:
        bm.free()
    points = [vertex.co for vertex in mesh.vertices]
    low = [round(min(point[axis] for point in points), 6) for axis in range(3)]
    high = [round(max(point[axis] for point in points), 6) for axis in range(3)]
    return {"vertices": len(mesh.vertices), "faces": len(mesh.polygons),
            "volume_cm3": round(volume * 1e6, 4), "bounds_min": low, "bounds_max": high}


def box_uv(bm):
    """Project every face along its main axis. One UV unit is one metre."""
    layer = bm.loops.layers.uv.verify()
    for face in bm.faces:
        normal = face.normal
        main = max(range(3), key=lambda axis: abs(normal[axis]))
        u_axis, v_axis = ((1, 2), (0, 2), (0, 1))[main]
        for loop in face.loops:
            loop[layer].uv = (loop.vert.co[u_axis], loop.vert.co[v_axis])


def assign_materials(mesh):
    """Give the mesh one slot for each material it really uses."""
    used = sorted({face.material_index for face in mesh.polygons})
    new_slot = {old: new for new, old in enumerate(used)}
    indices = [new_slot[face.material_index] for face in mesh.polygons]
    mesh.materials.clear()
    for index in used:
        mesh.materials.append(get_material(MATERIAL_ORDER[index]))
    mesh.polygons.foreach_set("material_index", indices)
    mesh.update()


def finish(mesh):
    """Clean-up after the last Boolean: tiny leftovers, UVs, shading, materials."""
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        # Only collapse tiny edges. Merging by distance would also weld corners that touch
        # but are not connected, and that would break a watertight mesh.
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges, dist=TINY_EDGE)
        # Collapsing a needle-thin triangle can leave its long edge behind, without any face.
        wires = [edge for edge in bm.edges if not edge.link_faces]
        bmesh.ops.delete(bm, geom=wires, context="EDGES")
        bm.normal_update()
        box_uv(bm)
        for edge in bm.edges:
            edge.smooth = edge.calc_face_angle(0.0) < SMOOTH_ANGLE  # sharper corners stay crisp
        bm.to_mesh(mesh)
    finally:
        bm.free()
    assign_materials(mesh)


def build(steps):
    """Run every step in order. Returns the finished mesh and one record per step."""
    if not steps or steps[0].op != "add":
        raise RecipeError("The first step must add a shape: there is nothing to cut yet.")
    current, records = None, []
    try:
        with boolean_workshop() as combine:
            for step in steps:
                if step.op not in OPERATIONS:
                    raise RecipeError(f"Unknown operation '{step.op}' in step '{step.name}'.")
                shape = primitive_mesh(step)
                current = combine(current, shape, step.op) if current else shape
                if not current.polygons:
                    raise BuildError(f"Step '{step.name}' left an empty mesh.")
                records.append(measure(current))
        finish(current)
    except Exception:
        if current:
            bpy.data.meshes.remove(current)  # do not leave half a model in the user's file
        raise
    return BuildResult(current, tuple(records))
