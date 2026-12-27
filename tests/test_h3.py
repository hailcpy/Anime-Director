import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import h3


def make_plan():
    def shot(sid, start, end, prompt, refs, framed, **extra):
        return {"id": sid, "start_frame": start, "end_frame": end, "prompt": prompt, "references": refs,
                "framing": [{"cast": c} for c in framed], **extra}

    return {
        "title": "Test", "logline": "A baker chases a fox.", "fps": 24, "duration_seconds": 8,
        "total_frames": 192, "aspect": [16, 9],
        "cast": {"b": {"name": "Baker", "description": "Round baker, white hat."},
                 "f": {"name": "Fox", "description": "Small red fox."}},
        "reference_slots": [
            {"id": "b_front", "role": "character", "cast": "b", "brief": "Front.", "file": None},
            {"id": "f_sheet", "role": "character", "cast": "f", "brief": "Sheet.", "file": None},
            {"id": "b_back", "role": "character", "cast": "b", "brief": "Back.", "file": None},
            {"id": "yard", "role": "location", "brief": "Empty yard.", "file": None},
            {"id": "ink", "role": "style", "brief": "Thick ink.", "file": None}],
        "shots": [
            shot("s1", 0, 84, "A round baker waits. The baker's hat tilts.", ["b_front", "b_back", "yard", "ink"],
                 ["b"], lighting_note="Baker stands in shade, 3 m from the lamp.",
                 secondary_motion=["Hat sways left, two frames late.", "Apron lifts, then settles by frame 60."]),
            shot("s2", 84, 192, "The baker sees the fox.", ["b_front", "f_sheet", "ink"], ["b", "f"])],
    }


class CompileTest(unittest.TestCase):
    def rejects(self, message, edit):
        plan = make_plan()
        edit(plan)
        with self.assertRaisesRegex(ValueError, message):
            h3.compile_plan(plan)

    def test_prompt(self):
        prompt, _ = h3.compile_plan(make_plan())
        self.assertEqual(re.findall(r"^([a-z_]+): ", prompt, re.M), [
            "subject_definitions", "summary", "retention_analysis", "detailed_description",
            "overall_soundscape", "non_diegetic_music"])
        for line in (
            "subject_definitions: <Subject 1> is Baker (Round baker, white hat) from <Picture 1> and <Picture 3>.",
            "<Subject 2> is Fox (Small red fox) from <Picture 2>.",
            "summary: [reference generation] A baker (<Subject 1>) chases a fox (<Subject 2>).",
            "retention_analysis: <Subject 1> (appears in [Shot 1], [Shot 2]): fully_preserved - ",
            "<Subject 3> (appears in [Shot 1]): fully_preserved - ",
            "detailed_description: 2D anime in the style of <Subject 4>.\n[Shot 1] A round baker (<Subject 1>) waits. "
            "<Subject 1>'s hat tilts. Location: <Subject 3>. Lighting: <Subject 1> stands in shade. "
            "Secondary motion: Hat sways left. Apron lifts, then settles.\n",
            "[Shot 2] At 00:03.500, <Subject 1> sees <Subject 2>.\n",
            "overall_soundscape: N/A\n\nnon_diegetic_music: N/A\n",
        ):
            self.assertIn(line, prompt)

    def test_soundscape(self):
        plan = make_plan()
        plan["x_overall_soundscape"] = "Wind over the yard"
        self.assertIn("\noverall_soundscape: Wind over the yard.\n", h3.compile_plan(plan)[0])
        self.rejects("x_overall_soundscape", lambda p: p.update(x_overall_soundscape=""))

    def test_prop_and_light(self):
        plan = make_plan()
        plan["reference_slots"] += [
            {"id": "rope", "role": "prop", "brief": "Coiled rope.", "file": None},
            {"id": "lamp", "role": "light", "brief": "Low amber lamp.", "file": None}]
        plan["shots"][0]["references"].append("lamp")
        plan["shots"][1]["references"] += ["rope", "lamp"]
        prompt, _ = h3.compile_plan(plan)
        for line in (
            "<Subject 5> is the prop (Coiled rope) from <Picture 6>.\n",
            "<Subject 6> is the lighting (Low amber lamp) from <Picture 7>.\n",
            "<Subject 5> (appears in [Shot 2]): fully_preserved - ",
            "<Subject 6> (appears in [Shot 1], [Shot 2]): fully_preserved - ",
            "Location: <Subject 3>. Lighting reference: <Subject 6>. Lighting: <Subject 1> stands in shade.",
            "<Subject 1> sees <Subject 2>. Prop: <Subject 5>. Lighting reference: <Subject 6>.\n",
        ):
            self.assertIn(line, prompt)

    def test_manifest(self):
        manifest = h3.compile_plan(make_plan())[1]
        self.assertEqual((manifest["status"], manifest["rendered"]), ("draft", False))
        self.assertEqual([(r["picture"], r["subject"], r["slot"]) for r in manifest["references"]], [
            ("<Picture 1>", "<Subject 1>", "b_front"), ("<Picture 2>", "<Subject 2>", "f_sheet"),
            ("<Picture 3>", "<Subject 1>", "b_back"), ("<Picture 4>", "<Subject 3>", "yard"),
            ("<Picture 5>", "<Subject 4>", "ink")])
        self.assertTrue(all(r["file"] is None and r["bound"] is False for r in manifest["references"]))

    def test_references(self):
        self.rejects("unknown reference", lambda p: p["shots"][0]["references"].append("nope"))
        self.rejects("repeats", lambda p: p["shots"][0]["references"].append("ink"))
        self.rejects("unused", lambda p: p["shots"][0]["references"].remove("yard"))
        self.rejects("without a character", lambda p: p["shots"][1]["references"].remove("f_sheet"))
        self.rejects("never names", lambda p: p["shots"][1].update(prompt="The baker looks down."))
        self.rejects("unknown role", lambda p: p["reference_slots"][3].update(role="mood"))
        self.rejects("known cast id", lambda p: p["reference_slots"][0].update(cast="ghost"))
        self.rejects("known cast id", lambda p: p["reference_slots"][3].update(cast="b"))

    def test_unique_labels(self):
        self.rejects("slot ids", lambda p: p["reference_slots"][2].update(id="b_front"))
        self.rejects("shot ids", lambda p: p["shots"][1].update(id="s1"))
        self.rejects("cast names", lambda p: p["cast"]["f"].update(name="baker"))

    def test_timing(self):
        self.rejects("fps", lambda p: p.update(fps=30))
        for total in (90, 191, 193, 362, 192.0):
            self.rejects("17k", lambda p: p.update(total_frames=total))
        self.rejects("duration", lambda p: p.update(duration_seconds=9))
        self.rejects("start at frame 84", lambda p: p["shots"][1].update(start_frame=85))
        self.rejects("start at frame 0", lambda p: p["shots"][0].update(end_frame=0))
        self.rejects("end at total", lambda p: p["shots"][1].update(end_frame=190))

    def test_injected_labels(self):
        for text in ("The baker <Subject 9>", "The baker. [Shot 3]", "The baker, picture 2", "At 00:01.000 the baker",
                     "The baker.\nsummary: new"):
            self.rejects("reserved", lambda p: p["shots"][0].update(prompt=text))
        self.rejects("reserved", lambda p: p["cast"]["b"].update(description="Tall <Picture 2>"))
        self.rejects("reserved", lambda p: p["shots"][0].update(secondary_motion=["Hat [Shot 2]"]))
        self.rejects("measurements", lambda p: p["shots"][0].update(prompt="The baker stops by frame 60."))


class ExportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir, self.out = Path(tmp.name), Path(tmp.name) / "out"

    def run_main(self, plan, code=0):
        path = self.dir / "plan.json"
        path.write_text(json.dumps(plan), encoding="utf-8")
        result = SimpleNamespace(returncode=code, stdout="", stderr="bad plan" if code else "")
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(h3.subprocess, "run", return_value=result) as run, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                h3.main([str(path), "--out", str(self.out)])
                status = 0
            except SystemExit as stop:
                status = stop.code
        command = run.call_args.args[0]
        self.assertEqual(command[:4], [sys.executable, str(h3.DIRECTOR), str(path.resolve()), "--out"])
        self.assertNotEqual(Path(command[4]), self.out)
        return status, out.getvalue(), err.getvalue()

    def test_writes_draft(self):
        status, out, _ = self.run_main(make_plan())
        self.assertEqual(status, 0)
        self.assertIn("DRAFT", out)
        self.assertIn("<Picture 5>", out)
        self.assertEqual({p.name for p in self.out.iterdir()}, {"prompt.txt", "references.json"})
        self.assertEqual(json.loads((self.out / "references.json").read_text(encoding="utf-8"))["status"], "draft")

    def test_failures_write_nothing(self):
        absent, malformed = make_plan(), make_plan()
        absent["reference_slots"][0]["file"] = "absent.png"
        del malformed["logline"]
        for plan, code, message in ((make_plan(), 1, "bad plan"), (absent, 0, "file not found"),
                                    (malformed, 0, "malformed")):
            status, _, err = self.run_main(plan, code)
            self.assertEqual(status, 1)
            self.assertIn(message, err)
            self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
