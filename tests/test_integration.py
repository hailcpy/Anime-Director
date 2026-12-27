"""End to end: a real plan through both command lines, sharing one output folder."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "crossing_guard.json"


class PipelineTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.out = Path(tmp.name), Path(tmp.name) / "build"

    def cli(self, script, plan):
        run = subprocess.run([sys.executable, str(ROOT / script), str(plan), "--out", str(self.out)],
                             cwd=self.dir, capture_output=True, text=True, errors="replace")
        self.assertEqual(run.returncode, 0, run.stderr)
        return run.stdout

    def shot_lines(self):
        prompt = (self.out / "prompt.txt").read_text(encoding="utf-8")
        return [line for line in prompt.splitlines() if line.startswith("[Shot ")]

    def test_example(self):
        board, prompt = self.out / "board.html", self.out / "prompt.txt"
        self.cli("director.py", EXAMPLE)
        approved = board.read_bytes()

        printed = self.cli("h3.py", EXAMPLE)
        self.assertEqual(board.read_bytes(), approved)  # export leaves the approved board alone
        self.assertEqual({p.name for p in self.out.iterdir()}, {"board.html", "prompt.txt", "references.json"})
        self.assertIn("DRAFT", printed)
        self.assertIn("Unbound references: <Picture 1>, <Picture 2>, <Picture 3>, <Picture 4>\n", printed)

        first, second = self.shot_lines()
        self.assertNotIn("00:0", first)
        self.assertTrue(second.startswith("[Shot 2] At 00:03.500, "), second)
        self.assertIn("The camera trucks right at running pace", first)
        self.assertIn("Hold on the quiet look.", second)

        manifest = json.loads((self.out / "references.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["status"], manifest["rendered"]), ("draft", False))
        self.assertEqual([(r["slot"], r["file"], r["bound"]) for r in manifest["references"]], [
            (slot, None, False) for slot in ("courier_sheet", "guard_sheet", "street_plate", "palette")])

        exported = prompt.read_bytes()
        self.cli("director.py", EXAMPLE)
        self.assertEqual(prompt.read_bytes(), exported)  # rebuilding the board leaves the prompt alone

    def test_bom_prop_light_and_sound(self):
        plan = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        plan["x_overall_soundscape"] = "Rain and distant traffic"
        plan["reference_slots"] += [
            {"id": "parcel", "role": "prop", "brief": "Square parcel.", "file": None},
            {"id": "lamp", "role": "light", "brief": "Sodium key from upper right.", "file": None}]
        plan["shots"][0]["references"] += ["parcel", "lamp"]
        plan["shots"][1]["references"].append("lamp")
        path = self.dir / "plan.json"
        path.write_text(json.dumps(plan), encoding="utf-8-sig")

        self.cli("director.py", path)
        self.cli("h3.py", path)
        first, second = self.shot_lines()
        self.assertIn("Prop: <Subject 5>. Lighting reference: <Subject 6>.", first)
        self.assertNotIn("<Subject 5>", second)
        self.assertIn("Lighting reference: <Subject 6>.", second)
        self.assertIn("\noverall_soundscape: Rain and distant traffic.\n",
                      (self.out / "prompt.txt").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
