"""Run from the repo root: python -m unittest discover -s tests"""
import contextlib
import copy
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import director  # noqa: E402

EXAMPLE = ROOT / "examples" / "crossing_guard.json"
GOOD = director.load_plan(EXAMPLE)


class PlanCase(unittest.TestCase):
    def setUp(self):
        self.plan = copy.deepcopy(GOOD)
        self.s1, self.s2 = self.plan["shots"]

    def assertProblem(self, *words):
        problems = director.validate(self.plan)
        self.assertTrue(any(all(w in p for w in words) for p in problems),
                        f"no problem mentions {words}; got {problems}")

    def assertClean(self):
        self.assertEqual(director.validate(self.plan), [])


class ExampleTest(PlanCase):
    def test_example_is_clean_and_192_frames(self):
        self.assertClean()
        self.assertEqual((self.plan["fps"], self.plan["total_frames"]), (24, 192))

    def test_cut_instant_matches(self):
        for who in ("courier", "guard"):
            self.assertEqual(director.actor_at(self.s1, who, 84), director.actor_at(self.s2, who, 84))

    def test_projection(self):
        cam = {"pos": [0, -10, 1], "look_at": [0, 0, 1], "fov": 90}
        x, y, depth = director.project(cam, [5, 0, 1], [16, 9])
        self.assertAlmostEqual(x, 0.5)
        self.assertAlmostEqual(y, 0)
        self.assertAlmostEqual(depth, 10)
        self.assertGreater(director.project(cam, [0, 0, 2], [16, 9])[1], 0)
        self.assertIsNone(director.project(cam, [0, -11, 1], [16, 9]))


class TimingTest(PlanCase):
    def test_gap_between_shots(self):
        self.s2["start_frame"] = 90
        self.assertProblem("s02", "gap")

    def test_end_before_start(self):
        self.s2["end_frame"] = 80
        self.assertProblem("s02", "impossible timing")

    def test_duration_mismatch(self):
        self.plan["duration_seconds"] = 9
        self.assertProblem("timing", "216")

    def test_keys_out_of_order(self):
        self.s2["blocking"]["courier"]["via"][1]["frame"] = 88
        self.assertProblem("courier", "strictly increase")

    def test_response_before_cause(self):
        self.s1["beats"][2]["frame"] = 60
        self.assertProblem("hand_raise", "impossible timing")

    def test_superhuman_reaction(self):
        self.s2["beats"][0]["after"] = "late"
        self.s2["beats"].append({"id": "late", "frame": 90, "who": "guard", "kind": "action", "note": "Late cue."})
        self.assertProblem("courier_sees", "at least 4 frames")


class ContinuityTest(PlanCase):
    def test_unknown_cast(self):
        self.s1["framing"][0]["cast"] = "ghost"
        self.assertProblem("unknown cast", "ghost")

    def test_jump_across_cut(self):
        self.s2["blocking"]["guard"]["start"]["pos"] = [7.8, 1]
        self.assertProblem("position jump", "guard", "across the cut")

    def test_declared_jump_is_allowed(self):
        self.s2["blocking"]["guard"]["start"]["pos"] = [7.1, 1]
        self.assertProblem("position jump", "guard")
        self.s2["declared_breaks"] = [{"type": "jump", "cast": "guard", "reason": "Test cheat."}]
        self.assertClean()

    def test_jump_inside_shot(self):
        self.s2["blocking"]["courier"]["via"][0]["pos"] = [5, 0]
        self.assertProblem("position jump", "m/s")

    def test_path_through_barrier(self):
        self.s2["blocking"]["courier"]["end"]["pos"] = [6.5, 0]
        self.assertProblem("goes through", "barrier")

    def test_axis_flip_at_cut(self):
        for edge in ("start", "end"):
            for key in ("pos", "look_at"):
                self.s2["camera"][edge][key][1] *= -1
        self.s2["camera"]["start"]["pos"][1] = 6.4
        self.assertProblem("axis flip", "at the cut")

    def test_screen_sides_swap_even_with_wrong_axis(self):
        self.plan["axis"].update(a=[-15, 6.5], b=[10, 6.5])  # an axis that hides the flip
        self.s2["camera"]["start"].update(pos=[3.4, 6.4, 1.5], look_at=[3.4, 0, 1.2], fov=90)
        self.assertProblem("swap screen sides")

    def test_axis_flip_mid_shot(self):
        self.s2["camera"]["end"]["pos"] = [1.6, 5.6, 1.45]
        self.assertProblem("axis flip", "mid-shot")

    def test_light_change(self):
        self.plan["lights"]["dawn"] = copy.deepcopy(self.plan["lights"]["night_sodium"])
        self.s2["light"] = "dawn"
        self.assertProblem("light continuity")

    def test_state_change(self):
        self.s2["blocking"]["courier"]["start"]["state"]["parcel"] = "missing"
        self.assertProblem("state continuity", "parcel")

    def test_attention_misses_target(self):
        for key in (self.s2["blocking"]["courier"]["via"][3], self.s2["blocking"]["courier"]["end"]):
            key["look"] = 100
        self.assertProblem("courier_looks", "away from guard")


class FramingTest(PlanCase):
    def test_guard_demanded_too_early(self):
        self.s1["framing"][1]["from_frame"] = 0
        self.assertProblem("framing", "guard", "safe frame")

    def test_vertical_camera(self):
        self.s1["camera"]["start"]["look_at"] = [-7.6, -12, 0]
        self.assertProblem("straight up or down")


class InputTest(PlanCase):
    def run_cli(self, raw):
        with tempfile.TemporaryDirectory() as tmp:
            source, out = Path(tmp, "plan.json"), Path(tmp, "build")
            source.write_bytes(raw)
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = director.main([str(source), "--out", str(out)])
            board = out / "board.html"
            page = board.read_text(encoding="utf-8") if board.exists() else None
            self.assertEqual(out.exists(), code == 0)  # nothing written on failure
            return code, err.getvalue(), page

    def test_malformed_files(self):
        cases = {b"{\n nope": "line 2", b"\xff\xfe\x00": "UTF-8", b'{"a": NaN}': "NaN",
                 b'{"a": 1, "a": 2}': "duplicate key", b"[]": "expected an object",
                 b"null": "expected an object", b"": "line 1"}
        for raw, word in cases.items():
            with self.subTest(raw=raw):
                code, err, _ = self.run_cli(raw)
                self.assertEqual(code, 1)
                self.assertIn(word, err)

    def test_missing_file(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(director.main([str(ROOT / "no_such_plan.json")]), 2)

    def test_wrong_types_never_crash(self):
        def paths(node, trail=()):
            yield trail
            items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
            for key, child in items:
                yield from paths(child, trail + (key,))

        for trail in list(paths(GOOD))[1:]:
            for junk in (None, True, [], {}, "", -1e9):
                plan = copy.deepcopy(GOOD)
                node = plan
                for key in trail[:-1]:
                    node = node[key]
                node[trail[-1]] = junk
                with self.subTest(trail=trail, junk=junk):
                    self.assertIsInstance(director.validate(plan), list)

    def test_typo_is_reported(self):
        self.s1["promt"] = self.s1.pop("prompt")
        self.assertProblem("missing", "prompt")
        self.assertProblem("unknown key", "promt")

    def test_board_is_self_contained_and_escaped(self):
        nasty = "</script><script>alert(1)</script> __DATA__ & \u2028"
        self.plan["title"] = self.s1["prompt"] = nasty
        code, err, page = self.run_cli(json.dumps(self.plan).encode())
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("<script>alert", page)
        self.assertEqual(page.count("</script>"), 2)
        self.assertNotIn("http://", page)
        self.assertNotIn("https://", page)
        data = page.split('type="application/json">')[1].split("</script>")[0]
        self.assertEqual(json.loads(data)["plan"], self.plan)


if __name__ == "__main__":
    unittest.main()
