import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import bpy
import helpers
from primitive_recipe import asset, buildlog, cli, exporter, qa, recipes


def run_cli(*arguments):
    """Run a command and return (exit code, printed text)."""
    text = io.StringIO()
    with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
        code = cli.main([str(argument) for argument in arguments])
    return code, text.getvalue()


class TempFolderTest(unittest.TestCase):
    def setUp(self):
        helpers.fresh_scene()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)


class LogTests(TempFolderTest):
    def test_replay_from_json_gives_the_same_geometry_for_every_recipe(self):
        for recipe_id in recipes.RECIPES:
            obj = asset.create(recipe_id, recipes.defaults(recipe_id), "AST_0001_test_v01")
            log = buildlog.parse_log(json.dumps(asset.get_log(obj)))
            self.assertTrue(buildlog.replay(log)[1], recipe_id)

    def test_replay_notices_a_changed_step(self):
        log = asset.get_log(asset.create("mug", recipes.defaults("mug"), "AST_0001_mug_v01"))
        log["steps"][2]["size"]["radius"] += 0.001
        self.assertFalse(buildlog.replay(log)[1])

    def test_bad_logs_give_a_clear_error(self):
        good = asset.get_log(asset.create("mug", recipes.defaults("mug"), "AST_0001_mug_v01"))
        for text in ("", "[]", "{}", json.dumps({**good, "steps": []})):
            with self.subTest(text=text[:20]), self.assertRaises(buildlog.LogError):
                buildlog.parse_log(text)
        for bad_value in ({"size": {}}, {"location": [1]}, {"material": "gold"}):
            with self.subTest(bad_value=bad_value), self.assertRaises(buildlog.LogError):
                buildlog.replay({**good, "steps": [{**good["steps"][0], **bad_value}]})


class ExportTests(TempFolderTest):
    def test_exported_files_reimport_as_the_same_solid(self):
        obj = asset.create("hydrant", recipes.defaults("hydrant"), "AST_0001_hydrant_v01")
        bpy.context.view_layer.update()
        exporter.export_asset(obj, asset.get_log(obj), self.folder)
        self.assertEqual({p.name.removeprefix("AST_0001_hydrant_v01") for p in self.folder.iterdir()},
                         {".glb", ".obj", ".mtl", "_log.json", "_qa.json"})
        for suffix in (".glb", ".obj"):
            code, text = run_cli("check", self.folder / f"AST_0001_hydrant_v01{suffix}")
            # The original still owns the name, so the import is called ...001. Nothing else may fail.
            failed = {line.split("FAIL")[1].split(":")[0].strip() for line in text.splitlines() if "FAIL" in line}
            self.assertEqual((code, failed), (1, {"File name"}), text)

    def test_failed_model_is_not_exported(self):
        obj = asset.create("mug", recipes.defaults("mug"), "AST_0001_mug_v01")
        obj.scale.x = 2
        bpy.context.view_layer.update()
        with self.assertRaisesRegex(exporter.ExportError, "Scale applied"):
            exporter.export_asset(obj, asset.get_log(obj), self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_locked_model_is_exported_and_modifiers_are_refused(self):
        obj = asset.create("mug", recipes.defaults("mug"), "AST_0001_mug_v01")
        obj.hide_select = True
        files = exporter.export_asset(obj, asset.get_log(obj), self.folder)
        self.assertEqual(len(files), 5)
        obj.modifiers.new("array", "ARRAY")
        with self.assertRaisesRegex(exporter.ExportError, "modifiers"):
            exporter.export_asset(obj, asset.get_log(obj), self.folder)

    def test_versions_count_up_and_names_are_checked(self):
        (self.folder / "AST_0007_mug_v01.glb").touch()
        self.assertEqual(exporter.next_version(self.folder, "AST", 7, "mug"), 2)
        with self.assertRaises(exporter.ExportError):
            exporter.asset_name("a/b", 1, "mug", 1)


class CommandLineTests(TempFolderTest):
    def test_build_then_check_then_replay(self):
        code, text = run_cli("build", "bracket", "--set", "width=0.2", "--out", self.folder)
        self.assertEqual(code, 0, text)
        helpers.fresh_scene()
        code, text = run_cli("check", self.folder / "AST_0001_bracket_v01.glb")
        self.assertEqual(code, 0, text)
        code, text = run_cli("replay", self.folder / "AST_0001_bracket_v01_log.json")
        self.assertEqual((code, "identical" in text), (0, True), text)

    def test_mistakes_return_exit_code_2_with_a_message(self):
        broken = self.folder / "broken.glb"
        broken.write_bytes(b"\xff\xfe not a model")
        for arguments in (("build", "mug", "--set", "height=tall", "--out", self.folder),
                          ("build", "mug", "--set", "legs=3", "--out", self.folder),
                          ("check", self.folder / "missing.glb"), ("replay", self.folder / "missing.json"),
                          ("check", broken), ("replay", broken),
                          ("fit", self.folder / "missing.json", "--out", self.folder)):
            code, text = run_cli(*arguments)
            self.assertEqual((code, "Error:" in text), (2, True), text)

    def test_list_shows_every_recipe(self):
        _code, text = run_cli("list")
        self.assertTrue(all(recipe_id in text for recipe_id in recipes.RECIPES))


class InterfaceTests(TempFolderTest):
    def settings(self):
        return bpy.context.scene.primitive_recipe

    def test_sliders_rebuild_the_same_object(self):
        bpy.ops.primitive_recipe.build()
        settings = self.settings()
        obj = settings.asset
        settings.bracket.width = 0.2
        self.assertEqual(settings.asset, obj)
        self.assertAlmostEqual(max(v.co.x for v in obj.data.vertices), 0.1, places=5)
        self.assertEqual(len(bpy.data.meshes), 1)

    def test_impossible_sliders_show_a_message_and_keep_the_model(self):
        bpy.ops.primitive_recipe.build()
        settings = self.settings()
        before = buildlog.fingerprint(settings.asset.data)
        settings.bracket.hole_radius = 0.015
        settings.bracket.holes_per_side = 4
        self.assertIn("holes overlap", settings.message)
        settings.bracket.holes_per_side = 1
        settings.bracket.hole_radius = 0.006
        self.assertEqual((settings.message, buildlog.fingerprint(settings.asset.data)), ("", before))

    def test_build_again_after_the_object_was_deleted(self):
        bpy.ops.primitive_recipe.build()
        bpy.ops.object.delete()  # like the X key: the add-on's pointer still holds the object
        self.assertEqual(bpy.ops.primitive_recipe.build(), {"FINISHED"})
        self.assertEqual(self.settings().asset.name, "AST_0001_bracket_v01")

    def test_sliders_do_nothing_in_edit_mode(self):
        bpy.ops.primitive_recipe.build()
        bpy.ops.object.mode_set(mode="EDIT")
        self.settings().bracket.width = 0.2
        bpy.ops.object.mode_set(mode="OBJECT")
        self.assertIn("Edit Mode", self.settings().message)
        obj = self.settings().asset
        self.assertEqual(buildlog.fingerprint(obj.data), asset.get_log(obj)["fingerprint"])

    def test_export_without_a_log_or_with_a_failed_check(self):
        bpy.ops.primitive_recipe.build()
        settings = self.settings()
        settings.folder, obj = str(self.folder), settings.asset
        (self.folder / "AST_0001_bracket_v01.glb").touch()
        obj.scale.x = 2
        with self.assertRaisesRegex(RuntimeError, "Scale applied"):
            bpy.ops.primitive_recipe.export()
        self.assertEqual(obj.name, "AST_0001_bracket_v01")
        del obj[asset.LOG_KEY]
        with self.assertRaisesRegex(RuntimeError, "no build log"):
            bpy.ops.primitive_recipe.export()

    def test_fit_button_moves_the_sliders_and_builds_a_model(self):
        settings = self.settings()
        settings.recipe = "mug"  # the button has to switch to the reference's recipe
        settings.reference = str(helpers.REFERENCES / "bracket" / "reference.json")
        self.assertEqual(bpy.ops.primitive_recipe.fit(), {"FINISHED"})
        self.assertEqual((settings.recipe, settings.bracket.holes_per_side, settings.live), ("bracket", 2, True))
        self.assertAlmostEqual(settings.asset.dimensions.x, 0.164, delta=0.002)

    def test_check_score_and_export_buttons(self):
        settings = self.settings()
        settings.recipe = "hydrant"
        settings.folder = str(self.folder)
        settings.reference = str(helpers.REFERENCES / "hydrant" / "reference.json")
        bpy.ops.primitive_recipe.build()
        bpy.ops.primitive_recipe.check()
        self.assertTrue(len(settings.checks) == 15 and all(check.passed for check in settings.checks))
        bpy.ops.primitive_recipe.score()
        self.assertIn("front", settings.match)
        bpy.ops.primitive_recipe.export()
        self.assertEqual(len(list(self.folder.glob("*_align_*.png"))), 3)
        report = json.loads((self.folder / "AST_0001_hydrant_v01_qa.json").read_text())
        self.assertTrue(report["passed"] and len(report["checks"]) == 15)
