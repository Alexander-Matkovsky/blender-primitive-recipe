import json
import tempfile
import unittest
from pathlib import Path

import bpy
import helpers
import numpy as np
from primitive_recipe import builder, recipes, reference
from primitive_recipe.recipes import Step

HIDDEN = json.loads((helpers.REFERENCES / "hidden_answers.json").read_text())


class SilhouetteTests(unittest.TestCase):
    def setUp(self):
        helpers.fresh_scene()

    def test_box_covers_the_calculated_number_of_pixels(self):
        mesh = builder.build([Step("box", "add", "box", {"x": 0.4, "y": 0.1, "z": 0.2})]).mesh
        for name, expected in (("front", 40 * 20), ("right", 10 * 20), ("top", 40 * 10)):
            view = reference.View(name, np.zeros((100, 100), dtype=bool), 0.01, (0.0, 0.0))
            self.assertEqual(np.count_nonzero(reference.silhouette(mesh, view)), expected, name)

    def test_agrees_with_blenders_own_renderer(self):
        for recipe_id, params in HIDDEN.items():
            _id, views = reference.load_reference(helpers.REFERENCES / recipe_id / "reference.json")
            mesh = builder.build(recipes.make_steps(recipe_id, params)).mesh
            for name, score in reference.score_mesh(mesh, views).items():
                self.assertGreater(score, 0.995, f"{recipe_id} {name}")

    def test_smaller_mask_keeps_its_position(self):
        _id, views = reference.load_reference(helpers.REFERENCES / "bracket" / "reference.json")
        mesh = builder.build(recipes.make_steps("bracket", HIDDEN["bracket"])).mesh
        self.assertGreater(min(reference.score_mesh(mesh, map(reference.reduce_view, views)).values()), 0.995)


class BadReferenceTests(unittest.TestCase):
    def test_broken_references_give_a_clear_error(self):
        view = {"view": "front", "mask": "none.png", "metres_per_pixel": 0.001, "center": [0, 0]}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reference.json"
            for text in ("nonsense", "[]", json.dumps({"schema": reference.SCHEMA, "recipe": "mug", "views": [view]}),
                         json.dumps({"schema": reference.SCHEMA, "recipe": "mug", "views": [{"view": "front"}]}),
                         json.dumps({"schema": reference.SCHEMA, "recipe": "mug", "views": 5}),
                         json.dumps({"schema": reference.SCHEMA, "recipe": [], "views": [view]}),
                         json.dumps({"schema": reference.SCHEMA, "recipe": "mug",
                                     "views": [{**view, "metres_per_pixel": "abc"}]})):
                path.write_text(text)
                with self.subTest(text=text[:30]), self.assertRaises(reference.BadReference):
                    reference.load_reference(path)


class FitTests(unittest.TestCase):
    """The fit only gets images. It has to find the numbers they were rendered with."""

    def setUp(self):
        helpers.fresh_scene()

    def fit(self, recipe_id):
        _id, views = reference.load_reference(helpers.REFERENCES / recipe_id / "reference.json")
        result = reference.fit(recipe_id, recipes.defaults(recipe_id), views)
        self.assertGreater(result.score, 0.99)
        for param in recipes.get_recipe(recipe_id).params:
            if param.name == "segments":
                continue  # a smooth outline does not show the exact number of facets
            found, truth = result.params[param.name], HIDDEN[recipe_id][param.name]
            self.assertAlmostEqual(found / truth, 1, delta=0 if param.is_count else 0.03, msg=param.name)


class FitBracketTests(FitTests):
    def test_recovers_the_hidden_numbers(self):
        self.fit("bracket")


class FitHydrantTests(FitTests):
    def test_recovers_the_hidden_numbers(self):
        self.fit("hydrant")
