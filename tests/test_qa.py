"""Break a good model in one way at a time: exactly the right check has to notice."""

import unittest

import bmesh
import bpy
import helpers
from mathutils import Matrix, Vector
from primitive_recipe import asset, qa, recipes


def edit(obj, change):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    change(bm)
    bm.to_mesh(obj.data)
    bm.free()


class QualityTests(unittest.TestCase):
    def setUp(self):
        helpers.fresh_scene()
        self.obj = asset.create("bracket", recipes.defaults("bracket"), "AST_0001_bracket_v01")

    def failures(self, limits=None, with_log=False):
        bpy.context.view_layer.update()
        log = asset.get_log(self.obj) if with_log else None
        return helpers.failed_names(qa.run_checks(self.obj, limits, log))

    def test_every_default_model_passes_everything(self):
        for recipe_id in recipes.RECIPES:
            obj = asset.create(recipe_id, recipes.defaults(recipe_id), f"AST_0002_{recipe_id}_v01")
            bpy.context.view_layer.update()
            self.assertEqual(helpers.failed_names(qa.run_checks(obj, log=asset.get_log(obj))), set(), recipe_id)

    def test_missing_face(self):
        edit(self.obj, lambda bm: bmesh.ops.delete(bm, geom=[bm.faces[0]], context="FACES_ONLY"))
        self.assertIn("Watertight", self.failures())

    def test_loose_point(self):
        edit(self.obj, lambda bm: bm.verts.new((0, 0, 0.05)))
        self.assertEqual(self.failures(), {"No loose points"})

    def test_one_flipped_face(self):
        edit(self.obj, lambda bm: bm.faces[0].normal_flip())
        self.assertEqual(self.failures(), {"Normals outward"})

    def test_whole_model_inside_out(self):
        edit(self.obj, lambda bm: bmesh.ops.reverse_faces(bm, faces=bm.faces))
        self.assertIn("Normals outward", self.failures())

    def test_separate_and_crossing_parts(self):
        def add_cube(offset):
            return lambda bm: bmesh.ops.create_cube(bm, size=0.012, matrix=Matrix.Translation(offset))
        edit(self.obj, add_cube(Vector((0, -0.09, 0.09))))
        self.assertIn("One solid piece", self.failures())
        self.assertNotIn("No self-intersection", self.failures())
        edit(self.obj, add_cube(Vector((0.03, -0.003, 0.05))))
        self.assertIn("No self-intersection", self.failures())

    def test_wrong_scale(self):
        self.obj.scale = (1, 1, 2)
        self.assertEqual(self.failures(), {"Scale applied"})

    def test_model_in_wrong_units(self):
        self.obj.data.transform(Matrix.Scale(1000, 4))
        self.assertIn("Real-world size", self.failures())

    def test_floating_model(self):
        self.obj.location.z = 0.1
        self.assertEqual(self.failures(), {"Stands on the floor"})

    def test_missing_uv_map(self):
        self.obj.data.uv_layers.remove(self.obj.data.uv_layers[0])
        self.assertEqual(self.failures(), {"UV map"})

    def test_missing_material(self):
        self.obj.data.materials.clear()
        self.assertEqual(self.failures(), {"Materials"})

    def test_triangle_budget(self):
        self.assertEqual(self.failures(qa.Limits(max_triangles=50)), {"Triangle budget"})

    def test_bad_names(self):
        for name in ("Cube", "AST_1_bracket_v01", "AST_0001_bracket_v01.001", "ast_0001_bracket_v01"):
            self.obj.name = name
            self.assertEqual(self.failures(), {"File name"}, name)

    def test_edit_by_hand_after_the_log_was_written(self):
        self.obj.data.vertices[0].co.x += 0.001
        self.assertIn("Matches its log", self.failures(with_log=True))

    def test_log_notices_flipped_normals_and_changed_materials(self):
        edit(self.obj, lambda bm: bmesh.ops.reverse_faces(bm, faces=bm.faces))
        self.assertIn("Matches its log", self.failures(with_log=True))
        edit(self.obj, lambda bm: bmesh.ops.reverse_faces(bm, faces=bm.faces))
        self.assertEqual(self.failures(with_log=True), set())
        self.obj.data.polygons.foreach_set("material_index", [0] * len(self.obj.data.polygons))
        self.assertEqual(self.failures(with_log=True), {"Matches its log"})

    def test_step_that_misses_the_model(self):
        log = asset.get_log(self.obj)
        log["steps"][-1]["result"] = log["steps"][-2]["result"]
        self.assertEqual(helpers.failed_names(qa.log_checks(self.obj, log)), {"Every step works"})
