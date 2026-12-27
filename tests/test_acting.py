"""Acting tracks, the crane offering, and embedding of the drawing scripts."""
import contextlib
import copy
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import director  # noqa: E402

EXAMPLE = ROOT / "examples" / "crossing_guard.json"
GOOD = director.load_plan(EXAMPLE)


def hand(frame, pos, weight=1, grip="open"):
    return {"frame": frame, "pos": pos, "grip": grip, "weight": weight}


class ActingCase(unittest.TestCase):
    def setUp(self):
        self.plan = copy.deepcopy(GOOD)
        self.palm = [*self.plan["shots"][1]["blocking"]["guard"]["end"]["pos"], 1.1]
        self.plan["acting"] = {
            "guard": {
                "right": [hand(0, self.palm, 0, "relax"), hand(100, self.palm, 1, "hold"), hand(191, self.palm)],
                "gaze": [{"frame": 0, "pitch": -10, "yaw": 180}, {"frame": 191, "pitch": 5.5, "yaw": -170}],
                "blink": [0, 60, 191],
            },
            "courier": {"right": [hand(120, self.palm)], "left": [hand(0, self.palm, 0.5)]},
        }
        self.guard, self.courier = self.plan["acting"]["guard"], self.plan["acting"]["courier"]
        self.offer = self.plan["offering"] = {
            "kind": "crane", "giver": "guard", "receiver": "courier", "transfer": 150,
            "door": self.plan["set"]["props"][0]["id"], "handle": self.palm, "shadow": self.palm, "appear": 40}

    def assertProblem(self, *words):
        problems = director.validate(self.plan)
        self.assertTrue(any(all(w in p for w in words) for p in problems),
                        f"no problem mentions {words}; got {problems}")


class ValidationTest(ActingCase):
    def test_good_and_partial_plans(self):
        self.assertEqual(director.validate(self.plan), [])
        del self.plan["offering"]
        self.assertEqual(director.validate(self.plan), [])
        self.plan["acting"] = {}
        self.assertEqual(director.validate(self.plan), [])

    def test_bad_track_values(self):
        cases = [("pos", [0, 0]), ("pos", [0, 0, float("nan")]), ("pos", [0, 0, float("inf")]),
                 ("weight", 1.1), ("weight", -0.1), ("weight", True), ("grip", "fist"), ("frame", 1.5)]
        for key, value in cases:
            with self.subTest(key=key, value=value):
                self.setUp()
                self.guard["right"][0][key] = value
                self.assertProblem("acting.guard.right[0]." + key)

    def test_bad_gaze_blink_and_shape(self):
        self.guard["gaze"][0]["pitch"] = 91
        self.guard["blink"][1] = 60.0
        self.guard["rihgt"] = []
        self.courier["left"] = []
        self.assertProblem("gaze[0].pitch")
        self.assertProblem("blink[1]", "whole number")
        self.assertProblem("unknown key", "rihgt")
        self.assertProblem("acting.courier.left", "1 to")

    def test_frames_ascend_and_stay_in_film(self):
        self.guard["right"][1]["frame"] = 0
        self.guard["gaze"][1]["frame"] = 192
        self.guard["blink"] = [60, 60]
        self.assertProblem("acting.guard.right", "strictly increase")
        self.assertProblem("acting.guard.gaze", "outside 0-191")
        self.assertProblem("acting.guard.blink", "strictly increase")

    def test_positions_stay_in_the_set(self):
        self.guard["right"][0]["pos"] = [999, 0, 1]
        self.offer["shadow"] = [*self.palm[:2], -0.5]
        self.assertProblem("acting.guard.right frame 0", "outside set.bounds")
        self.assertProblem("offering.shadow", "below the ground")

    def test_links(self):
        self.plan["acting"]["ghost"] = {}
        self.offer["door"] = "ghost_door"
        self.assertProblem("acting", "unknown cast", "ghost")
        self.assertProblem("offering", "unknown door", "ghost_door")
        self.offer["giver"] = "ghost"
        self.assertProblem("offering.giver", "unknown cast")
        self.offer["giver"] = "courier"
        self.assertProblem("must be different cast")

    def test_offering_timing(self):
        self.offer["appear"] = 150
        self.assertProblem("appear before the transfer")
        self.offer["transfer"] = 192
        self.assertProblem("offering.transfer", "outside 0-191")

    def test_offering_needs_both_right_hands_in_every_shot(self):
        del self.courier["right"]
        self.assertProblem("receiver", "\"right\" track")
        del self.plan["acting"]
        self.assertProblem("giver", "\"right\" track")
        del self.plan["shots"][0]["blocking"]["guard"]
        self.assertProblem("giver", "no blocking", "s01")

    def test_palm_contact(self):
        self.courier["right"][0]["pos"] = [self.palm[0] - 0.05, *self.palm[1:]]
        self.assertProblem("right palms", "0.05 m apart")
        self.courier["right"][0]["weight"] = 0.9
        self.assertProblem("receiver", "weight is 0.90")

    def test_contact_is_checked_between_keys(self):
        self.guard["right"][2]["weight"] = 0  # fading out by the transfer
        self.assertProblem("giver", "weight is")

    def test_wrong_types_never_crash(self):
        def paths(node, trail):
            yield trail
            items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
            for key, child in items:
                yield from paths(child, trail + (key,))

        for trail in [t for key in ("acting", "offering") for t in paths(self.plan[key], (key,))]:
            for junk in (None, True, [], {}, "", -1e9):
                plan = copy.deepcopy(self.plan)
                node = plan
                for key in trail[:-1]:
                    node = node[key]
                node[trail[-1]] = junk
                with self.subTest(trail=trail, junk=junk):
                    self.assertIsInstance(director.validate(plan), list)

    def test_hand_at_clamps_and_smooths(self):
        keys = [hand(10, [0, 0, 1], 0), hand(20, [4, 0, 1], 1)]
        for frame, x, weight in ((0, 0, 0), (10, 0, 0), (12.5, 0.625, 0.15625), (15, 2, 0.5), (20, 4, 1), (99, 4, 1)):
            with self.subTest(frame=frame):
                now = director.hand_at(keys, frame)
                self.assertAlmostEqual(now["pos"][0], x)
                self.assertAlmostEqual(now["weight"], weight)


class EmbedTest(ActingCase):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.files = [self.dir / "gait.js", self.dir / "rig.js"]
        self.files[0].write_text("function gaitAt() { return '__DATA__ \\1'; }", encoding="utf-8-sig")
        self.files[1].write_text("function drawRig() {}\nfunction drawOffering() {}", encoding="utf-8")
        patch = mock.patch.object(director, "SCRIPTS", self.files)
        patch.start()
        self.addCleanup(patch.stop)

    def test_scripts_are_inlined_verbatim_in_order(self):
        for plan in (self.plan, GOOD):
            page = director.render(plan)
            marks = ["function actorAt(", "function gaitAt() { return '__DATA__ \\1'; }", "function drawRig() {}",
                     "function drawView("]
            spots = [page.index(m) for m in marks]
            self.assertEqual(spots, sorted(spots))
            self.assertEqual(page.count("</script>"), 2)
            self.assertNotIn("__SCRIPTS__", page)
            self.assertNotIn("\ufeff", page)
            self.assertNotIn("src=", page)

    def test_unsafe_or_missing_script_writes_nothing(self):
        out = self.dir / "build"
        for raw in (b"// </SCRIPT>", b"// <!-- <script>", b"\xff\xfe", None):
            with self.subTest(raw=raw):
                self.files[1].unlink() if raw is None else self.files[1].write_bytes(raw)
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(director.main([str(EXAMPLE), "--out", str(out)]), 2)
                self.assertIn("rig.js", err.getvalue())
                self.assertFalse(out.exists())

    def test_real_scripts_sit_beside_director(self):
        with mock.patch.object(director, "SCRIPTS", [ROOT / "gait.js", ROOT / "rig.js"]):
            page = director.render(self.plan)
        for name in ("gaitAt", "drawRig", "drawOffering"):
            self.assertRegex(page, rf"(function|const|let|var) {name}\b")


if __name__ == "__main__":
    unittest.main()
