"""합성 표본, 원본 지표의 경계값과 화면 데이터의 일치 여부를 검사한다."""
import io
import unittest

from metrics import DAY, HOUR, channel_medians, growth, rel_of, velocity
from radar import SAMPLE, PAGE, analyze, load, render


class MetricsTest(unittest.TestCase):
    def test_known_counts_and_integer_median(self):
        data = {"A": [(v, None, None) for v in (None, 0, 7, 2, 3)], "B": []}
        self.assertEqual(channel_medians(data), {"A": (2, 4), "B": (None, 0)})

    def test_relative_boundaries(self):
        self.assertIsNone(rel_of(1, 3, 4))
        self.assertEqual(rel_of(2, 3, 5), 0.667)
        self.assertEqual(rel_of(0, 3, 5), 0)
        self.assertIsNone(rel_of(None, 3, 5))
        self.assertIsNone(rel_of(1, 0, 5))

    def test_growth_window(self):
        pts = [(0, 100), (18 * HOUR, 130)]
        self.assertEqual(growth(pts, DAY, None), 40)
        self.assertEqual(growth([(0, 90), (DAY, 80)], DAY, None), 0)
        self.assertIsNone(growth([(0, 10), (HOUR, 20)], DAY, None))
        self.assertEqual(growth([(DAY, 50)], DAY, HOUR), 50)

    def test_exact_day_keeps_integer_difference(self):
        self.assertEqual(growth([(0, 3900), (DAY, 4680)], DAY, None), 780)

    def test_velocity_ignores_too_close_point(self):
        self.assertIsNone(velocity([(0, 1), (HOUR, 3)]))
        self.assertEqual(velocity([(0, 1), (HOUR, 3), (2 * HOUR, 11)]), 5)


class AnalysisTest(unittest.TestCase):
    def sample(self):
        with SAMPLE.open(encoding="utf-8", newline="") as source:
            return analyze(load(source))

    def test_separate_baselines_and_leaders(self):
        rows = self.sample()
        self.assertEqual(len(rows), 25)
        self.assertEqual(sum(r["rel"] is not None for r in rows), 20)
        self.assertEqual(rows[0]["clip"], "A06")
        self.assertEqual(rows[0]["rel"], 4.6)
        self.assertEqual(rows[0]["median"], 1800)
        self.assertEqual(max(rows, key=lambda r: r["views"] or 0)["clip"], "B04")
        self.assertEqual(max(rows, key=lambda r: r["speed"] or 0)["clip"], "B04")

    def test_missing_is_not_zero(self):
        clips = {r["clip"]: r for r in self.sample()}
        self.assertEqual(clips["C07"]["n"], 6)
        for key in ("rel", "speed", "gain", "views"):
            self.assertIsNone(clips["C07"][key])
        self.assertIsNone(clips["D04"]["gain"])
        self.assertIsNone(clips["D04"]["rel"])
        self.assertEqual(clips["D04"]["views"], 712)

    def test_input_validation(self):
        header = "channel,clip,before24,before6,views\n"
        for body in ("", "A,A01,1,2,-1", "A,B01,2,3,5", "A,A01,0,1,2\nA,A01,3,4,5",
                     "A,A01,1,2", "A,A01,1,2,3,4", "A,A01,0,1,1.5"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                load(io.StringIO(header + body))
        with self.assertRaises(ValueError):
            load(io.StringIO("clip,views\nA01,1"))

    def test_stable_ties(self):
        text = "channel,clip,before24,before6,views\nA,A02,0,0,0\nA,A01,0,0,0"
        rows = analyze(load(io.StringIO(text)))
        self.assertEqual([r["clip"] for r in rows], ["A01", "A02"])
        self.assertEqual(rows[0]["gain"], 0)
        self.assertIsNone(rows[0]["rel"])

    def test_dashboard_is_current(self):
        html = PAGE.read_text(encoding="utf-8")
        self.assertEqual(render(html, self.sample()), html)
        self.assertNotEqual(render(html, []), html)


if __name__ == "__main__":
    unittest.main()
