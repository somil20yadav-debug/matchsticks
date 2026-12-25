"""Menu (wizard) flow: choose by number, no command writing.

The menu asks kind -> format inside that kind -> time -> colour/title/
hook, one question at a time, and the plan reaches the renderer.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import wizard  # noqa: E402


def drive(answers, projects=("examples/demo",)):
    """Run the wizard with scripted answers; capture plan + printed text."""
    answers = iter(answers)
    printed = []
    rendered = []

    def fake_render(plan):
        rendered.append(dict(plan))
        return "exports/demo.mp4"

    plan = wizard.run_wizard(
        input_fn=lambda prompt="": next(answers),
        print_fn=printed.append,
        render_fn=fake_render,
        projects_fn=lambda: list(projects))
    return plan, rendered, "\n".join(printed)


class TestWizardMenu(unittest.TestCase):
    def test_shorts_flow_reaches_render(self):
        # Shorts, project 1, Black stage, 37 seconds, title, gold badge,
        # gentle zoom, yes make it.
        plan, rendered, text = drive(
            ["1", "1", "1", "37", "ALREADY YOURS", "2", "1", "1"])
        self.assertEqual(plan["kind"], "shorts")
        self.assertEqual(plan["mode"], "black")
        self.assertEqual(plan["seconds"], 37)
        self.assertEqual(plan["title"], "ALREADY YOURS")
        self.assertEqual(plan["settings"]["badge_colour"], "#D4AF37")
        self.assertTrue(plan["settings"]["motion_on"])
        self.assertEqual(len(rendered), 1)
        self.assertIn("What do you want to make?", text)
        self.assertIn("Choose a format:", text)
        self.assertIn("How many seconds?", text)

    def test_long_flow_asks_minutes(self):
        plan, rendered, text = drive(
            ["2", "1", "1", "12", "", "1", "1"])
        self.assertEqual(plan["kind"], "long")
        self.assertEqual(plan["preset"], "long")
        self.assertEqual(plan["minutes"], 12)
        self.assertIn("How many minutes?", text)
        self.assertEqual(len(rendered), 1)

    def test_manga_flow_hook_and_accent(self):
        # Manga, project, White+gold format, 45s, title, accent gold,
        # hook scene 11, yes.
        plan, rendered, _ = drive(
            ["3", "1", "2", "45", "SECOND BELL", "2", "11", "1"])
        self.assertEqual(plan["kind"], "manga")
        self.assertEqual(plan["settings"]["page_colour"], "#FFFFFF")
        self.assertEqual(plan["settings"]["accent_colour"], "#D4AF37")
        self.assertEqual(plan["settings"]["hook_teaser_scene"], 11)
        self.assertEqual(plan["seconds"], 45)
        self.assertEqual(len(rendered), 1)

    def test_custom_format_changes_every_part(self):
        # Shorts custom: hide badge, no movement, dark blue background,
        # clean reel layout; then time/title/yes.
        plan, rendered, _ = drive(
            ["1", "1", "4", "2", "3", "2", "2", "30", "", "1"])
        self.assertEqual(plan["format"], "Custom")
        self.assertFalse(plan["settings"]["badge_on"])
        self.assertFalse(plan["settings"]["motion_on"])
        self.assertEqual(plan["settings"]["background_colour"], "#0a1128")
        self.assertEqual(plan["mode"], "reel")
        self.assertEqual(len(rendered), 1)

    def test_no_at_confirm_renders_nothing(self):
        plan, rendered, _ = drive(
            ["1", "1", "2", "0", "", "1", "2", "2"])
        self.assertFalse(plan["rendered"])
        self.assertEqual(rendered, [])

    def test_bad_answer_asks_again(self):
        plan, rendered, text = drive(
            ["9", "1", "1", "1", "10", "", "1", "1", "1"])
        self.assertEqual(plan["kind"], "shorts")
        self.assertIn("Please type a number from 1 to 3.", text)
        self.assertEqual(len(rendered), 1)

    def test_type_own_project_path(self):
        plan, _, _ = drive(
            ["2", "2", "my-own-folder", "2", "0", "", "2", "1"],
            projects=("examples/demo",))
        self.assertEqual(plan["project"], "my-own-folder")
        self.assertTrue(plan["draft"])


if __name__ == "__main__":
    unittest.main()
