import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import auto_hook_editor  # noqa: E402


class CutRhythmTests(unittest.TestCase):
    def test_short_clip_discards_too_dense_cut_points(self):
        selector = getattr(auto_hook_editor, "select_smooth_cut_points", None)
        self.assertTrue(callable(selector), "renderer must expose deterministic cut-point smoothing")
        selected = selector([0.5, 1.8, 2.3, 4.2, 6.9], 0.0, 7.77)
        self.assertEqual(selected, [1.8, 4.2])

    def test_long_clip_keeps_shots_separated_and_caps_cuts(self):
        selector = getattr(auto_hook_editor, "select_smooth_cut_points", None)
        self.assertTrue(callable(selector), "renderer must expose deterministic cut-point smoothing")
        selected = selector([1.5, 3.0, 4.5, 6.0, 7.5, 9.0, 12.0, 15.0, 18.0], 0.0, 20.0)
        self.assertTrue(all(b - a >= 1.2 for a, b in zip([0.0] + selected, selected)))
        self.assertTrue(all(20.0 - cut >= 1.2 for cut in selected))
        self.assertLessEqual(len(selected), auto_hook_editor.MAX_BODY_CUTS)

    def test_body_default_uses_clean_hard_cut_and_optional_xfade(self):
        builder = getattr(auto_hook_editor, "build_body_xfade_timeline", None)
        self.assertTrue(callable(builder), "renderer must build a smooth body transition timeline")
        offsets_hc, dur_hc, fade_hc = builder([3.0, 3.0, 4.0])
        self.assertEqual(offsets_hc, [])
        self.assertAlmostEqual(dur_hc, 10.0)
        self.assertAlmostEqual(fade_hc, 0.0)

        offsets, output_duration, fade = builder([3.0, 3.0, 4.0], transition_seconds=0.12)
        self.assertEqual(offsets, [2.88, 5.76])
        self.assertAlmostEqual(output_duration, 9.76)
        self.assertAlmostEqual(fade, 0.12)

    def test_hook_to_body_transition_is_short_and_consistent(self):
        duration = getattr(auto_hook_editor, "HOOK_TRANSITION_DURATION", None)
        self.assertEqual(duration, 0.35)


if __name__ == "__main__":
    unittest.main()
