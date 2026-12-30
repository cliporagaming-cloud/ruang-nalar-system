import json, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "orchestrator"))
from rnctl import validate_project

class ValidatorTests(unittest.TestCase):
    def test_missing_files_fail(self):
        with tempfile.TemporaryDirectory() as d:
            errors, warnings = validate_project(Path(d))
            self.assertTrue(errors)
    def test_example_reports_missing_audio_not_crash(self):
        folder = Path(__file__).resolve().parents[1] / "examples" / "project"
        errors, warnings = validate_project(folder)
        self.assertTrue(any("voiceover.mp3" in e for e in errors))
    def test_scene_plan_schema(self):
        folder = Path(__file__).resolve().parents[1] / "examples" / "project"
        data = json.loads((folder/"scene_plan.json").read_text())
        self.assertEqual(data["format"], "short")
        self.assertEqual(data["scenes"][-1]["end"], data["duration_seconds"])

if __name__ == "__main__":
    unittest.main()
