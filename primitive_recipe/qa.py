"""The quality checklist. Every check returns passed / failed and a plain explanation."""

import re
from dataclasses import asdict, dataclass

import bmesh
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import intersect_ray_tri

from . import buildlog

NAME_PATTERN = re.compile(r"^[A-Z]{2,5}_\d{4}_[a-z][a-z0-9]*_v\d{2}$")
MIN_FACE_AREA = 1e-10  # square metres: a square of 0.01 mm
FLOOR_TOLERANCE = 1e-4
SHRINK = 0.001  # share of a triangle's size, used by the self-intersection check


@dataclass(frozen=True)
class Limits:
    max_triangles: int = 2000
    min_size: float = 0.01  # metres
    max_size: float = 5.0


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def count_pieces(bm):
    """Number of separate parts, found by walking from face to face over shared edges."""
    unvisited, pieces = set(bm.faces), 0
    while unvisited:
        pieces += 1
        to_visit = [unvisited.pop()]
        while to_visit:
            for edge in to_visit.pop().edges:
                for face in edge.link_faces:
                    if face in unvisited:
                        unvisited.remove(face)
                        to_visit.append(face)
    return pieces


def pierces(first, second):
    """True if an edge of the first triangle goes through the inside of the second."""
    for start, end in zip(first, first[1:] + first[:1]):
        along = end - start
        hit = intersect_ray_tri(*second, along, start, True)
        if hit and 0 <= (hit - start).dot(along) <= along.length_squared:
            return True
    return False


def count_self_intersections(bm):
    """Pairs of triangles that really cross.

    Neighbouring triangles touch along their edges, and that is fine. So each triangle is
    first shrunk a little towards its own centre: touching pairs separate, crossing pairs stay.
    The BVH tree quickly finds pairs that may cross, then pierces() decides.
    """
    points = []
    for loops in bm.calc_loop_triangles():
        corners = [loop.vert.co for loop in loops]
        centre = sum(corners, Vector()) / 3
        points += [corner.lerp(centre, SHRINK) for corner in corners]
    triangles = [(i, i + 1, i + 2) for i in range(0, len(points), 3)]
    if not triangles:
        return 0
    tree = BVHTree.FromPolygons(points, triangles, all_triangles=True, epsilon=0.0)
    corners = [points[i:i + 3] for i in range(0, len(points), 3)]
    return sum(1 for a, b in tree.overlap(tree)
               if a < b and (pierces(corners[a], corners[b]) or pierces(corners[b], corners[a])))


def geometry_checks(bm, limits):
    open_edges = sum(1 for edge in bm.edges if len(edge.link_faces) != 2)
    loose = sum(1 for vert in bm.verts if not vert.link_faces)
    flipped = sum(1 for edge in bm.edges if len(edge.link_faces) == 2 and not edge.is_contiguous)
    volume = bm.calc_volume(signed=True)
    flat = sum(1 for face in bm.faces if face.calc_area() < MIN_FACE_AREA)
    pieces = count_pieces(bm)
    crossing = count_self_intersections(bm)
    triangles = sum(len(face.verts) - 2 for face in bm.faces)
    return [
        Check("Watertight", bool(bm.faces) and not open_edges, f"{open_edges} non-manifold edges"),
        Check("No loose points", not loose, f"{loose} points without a face"),
        Check("Normals outward", not flipped and volume > 0,
              f"{flipped} edges between opposite normals, volume {volume * 1e6:.1f} cm3"),
        Check("No flat faces", not flat, f"{flat} faces without area"),
        Check("One solid piece", pieces == 1, f"{pieces} separate pieces"),
        Check("No self-intersection", not crossing, f"{crossing} crossing triangle pairs"),
        Check("Triangle budget", triangles <= limits.max_triangles,
              f"{triangles} triangles, limit {limits.max_triangles}"),
        uv_check(bm),
    ]


def uv_check(bm):
    layer = bm.loops.layers.uv.active
    if not layer:
        return Check("UV map", False, "no UV map")
    squashed = 0
    for face in bm.faces:
        points = [loop[layer].uv for loop in face.loops]
        area = sum(a.cross(b) for a, b in zip(points, points[1:] + points[:1])) / 2
        # Compare with the real area, so that small faces are judged fairly.
        squashed += abs(area) < 1e-4 * face.calc_area()
    return Check("UV map", not squashed, f"{squashed} faces without UV area")


def object_checks(obj, limits):
    scale_ok = all(abs(value - 1.0) < 1e-4 for value in obj.matrix_world.to_scale())
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    size = [max(point[axis] for point in corners) - min(point[axis] for point in corners) for axis in range(3)]
    size_ok = max(size) <= limits.max_size and min(size) >= limits.min_size
    floor = min(point.z for point in corners)
    slots = len(obj.data.materials)
    missing = sum(1 for face in obj.data.polygons
                  if face.material_index >= slots or not obj.data.materials[face.material_index])
    return [
        Check("Scale applied", scale_ok, "object scale " + " x ".join(f"{v:.3f}" for v in obj.matrix_world.to_scale())),
        Check("Real-world size", size_ok, " x ".join(f"{value * 100:.1f}" for value in size) + " cm"),
        Check("Stands on the floor", abs(floor) <= FLOOR_TOLERANCE, f"lowest point at {floor * 100:.2f} cm"),
        Check("Materials", not missing, f"{missing} faces without a material"),
        Check("File name", bool(NAME_PATTERN.match(obj.name)), obj.name),
    ]


def log_checks(obj, log):
    wrong = buildlog.wrong_steps(log)
    same = buildlog.fingerprint(obj.data) == log["fingerprint"]
    return [
        Check("Every step works", not wrong, "steps with no or wrong effect: " + (", ".join(wrong) or "none")),
        Check("Matches its log", same, "same geometry as the log" if same else "edited after the log was written"),
    ]


def run_checks(obj, limits=None, log=None):
    limits = limits or Limits()
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        checks = geometry_checks(bm, limits)
    finally:
        bm.free()
    checks += object_checks(obj, limits)
    return checks + (log_checks(obj, log) if log else [])


def all_passed(checks):
    return all(check.passed for check in checks)


def report(checks):
    return {"passed": all_passed(checks), "checks": [asdict(check) for check in checks]}
