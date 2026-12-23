import random
import unittest
from math import cos, pi, sin

import bpy
import helpers
from primitive_recipe import builder, buildlog, qa, recipes
from primitive_recipe.recipes import RecipeError, Step


def random_values(recipe, rng):
    return {p.name: rng.randint(p.minimum, p.maximum) if p.is_count else rng.uniform(p.minimum, p.maximum)
            for p in recipe.params}


class RecipeTests(unittest.TestCase):
    def setUp(self):
        helpers.fresh_scene()

    def test_rejects_unknown_recipe_parameter_and_out_of_range_value(self):
        for recipe_id, values in (("sofa", {}), ("mug", {"legs": 3}), ("mug", {"height": 9.0}),
                                  ("mug", {"height": "tall"}), ("mug", {"height": float("nan")})):
            with self.subTest(recipe=recipe_id, values=values), self.assertRaises(RecipeError):
                recipes.make_steps(recipe_id, values)

    def test_rejects_holes_that_overlap(self):
        with self.assertRaisesRegex(RecipeError, "holes overlap"):
            recipes.make_steps("bracket", {"width": 0.05, "holes_per_side": 4})
        with self.assertRaisesRegex(RecipeError, "end of an arm"):
            recipes.make_steps("bracket", {"width": 0.3, "depth": 0.25, "height": 0.05,
                                           "thickness": 0.016, "hole_radius": 0.015})

    def test_step_names_are_unique_so_the_log_is_unambiguous(self):
        for recipe_id in recipes.RECIPES:
            names = [step.name for step in recipes.make_steps(recipe_id)]
            self.assertEqual(len(names), len(set(names)), recipe_id)


class BuilderTests(unittest.TestCase):
    def setUp(self):
        helpers.fresh_scene()

    def test_box_minus_cylinder_has_the_calculated_volume(self):
        steps = [Step("block", "add", "box", {"x": 0.1, "y": 0.1, "z": 0.02}),
                 Step("hole", "cut", "cylinder", {"radius": 0.02, "depth": 0.03, "segments": 16})]
        prism_area = 16 / 2 * 0.02**2 * sin(2 * pi / 16)  # area of a regular 16-sided polygon

        result = builder.build(steps)

        self.assertAlmostEqual(result.records[-1]["volume_cm3"], (0.1 * 0.1 - prism_area) * 0.02 * 1e6, places=2)

    def test_rotated_primitives_are_never_inside_out(self):
        # Regression: normals used to be fixed after the rotation, so some unions became cuts.
        for shape, size in (("cylinder", {"radius": 1, "depth": 3, "segments": 12}),
                            ("cone", {"radius": 1, "radius_top": 0.0, "depth": 2, "segments": 12}),
                            ("sphere", {"radius": 1, "segments": 12, "rings": 6}),
                            ("box", {"x": 1, "y": 2, "z": 3}),
                            ("prism", {"outline": [(0, 0), (0, 1), (1, 0)], "depth": 1})):
            for angles in ((0, 0, 0), (90, 0, 0), (0, 90, 180), (0, 90, -90), (33, 71, 128)):
                with self.subTest(shape=shape, angles=angles):
                    mesh = builder.primitive_mesh(Step("s", "add", shape, size, (1, 2, 3), angles))
                    self.assertGreater(builder.measure(mesh)["volume_cm3"], 0)

    def test_rod_connects_its_two_points(self):
        start, end = (0.1, -0.2, 0.0), (0.3, 0.1, 0.5)
        mesh = builder.primitive_mesh(recipes.rod("rod", start, end, 0.001, 12, "steel"))
        for point in (start, end):
            nearest = min((v.co - v.co.__class__(point)).length for v in mesh.vertices)
            self.assertAlmostEqual(nearest, 0.001, places=5)

    def test_first_step_cannot_be_a_cut(self):
        with self.assertRaises(RecipeError):
            builder.build([Step("hole", "cut", "box", {"x": 1, "y": 1, "z": 1})])

    def test_cutting_everything_away_is_an_error(self):
        with self.assertRaises(builder.BuildError):
            builder.build([Step("a", "add", "box", {"x": 1, "y": 1, "z": 1}),
                           Step("b", "cut", "box", {"x": 2, "y": 2, "z": 2})])
        self.assertEqual(len(bpy.data.meshes), 0)

    def test_materials_survive_the_booleans(self):
        mesh = builder.build(recipes.make_steps("mug")).mesh
        self.assertEqual({m.name for m in mesh.materials}, {"PR_glaze", "PR_inside"})
        self.assertEqual({f.material_index for f in mesh.polygons}, {0, 1})

    def test_flat_walls_are_shaded_flat_and_holes_smooth(self):
        mesh = builder.build(recipes.make_steps("bracket")).mesh
        walls = [face for face in mesh.polygons if abs(face.normal.y) > 0.999]
        self.assertTrue(walls)
        for face in walls:
            for loop in face.loop_indices:
                self.assertGreater(mesh.corner_normals[loop].vector.dot(face.normal), 0.9999)
        self.assertTrue(any(face.use_smooth for face in mesh.polygons))

    def test_no_helper_data_is_left_in_the_file(self):
        mesh = builder.build(recipes.make_steps("hydrant")).mesh
        self.assertEqual(list(bpy.data.meshes), [mesh])
        self.assertEqual((len(bpy.data.objects), len(bpy.data.scenes)), (0, 1))

    def test_random_buildable_models_pass_the_geometry_checks(self):
        rng = random.Random(42)
        for recipe_id, recipe in recipes.RECIPES.items():
            built = 0
            while built < 25:
                values = random_values(recipe, rng)
                try:
                    steps = recipes.make_steps(recipe_id, values)
                except RecipeError:
                    continue
                built += 1
                result = builder.build(steps)
                obj = helpers.add_object(result.mesh)
                checks = qa.run_checks(obj, qa.Limits(max_triangles=5000),
                                       buildlog.make_log(recipe_id, values, steps, result))
                self.assertEqual(helpers.failed_names(checks), set(), f"{recipe_id} {values}")
                bpy.data.meshes.remove(result.mesh)
