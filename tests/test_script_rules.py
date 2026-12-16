"""Offline cases for prompt selection, timing, price checks and history."""
import unittest
from unittest.mock import patch

from bot.duration_planner import _plan_durations, hook_tempo
from bot.script_history import _history_file, _pick_creative_brief
from bot.script_validator import _clean_card, _fit_commentary, _fit_hook, validate_hook
from bot.video_analyzer import _build_prompt, _build_system_instruction, _shorten_commentary


class ScriptRulesTests(unittest.TestCase):
    def test_voice_speed_only_changes_for_overrun(self):
        self.assertEqual(hook_tempo(2.8, 3.2), 1.0)
        self.assertAlmostEqual(hook_tempo(4, 3.2), 1.25)
        self.assertEqual(hook_tempo(6, 3.2), 1.35)

    def test_resolution_and_manual_price_checks(self):
        self.assertEqual(_clean_card("CAMERA {4K} || Quay rõ"), "CAMERA {4K} || Quay rõ")
        validate_hook("CAMERA {4K}", "Màn hình 8K")
        for text in ("Giá 4k", "Mẫu này 99K", "Tặng mã giảm giá", "Nhắn tin riêng"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate_hook(text)
        with self.assertRaises(ValueError):
            validate_hook("CAMERA 4K", "Giá chỉ 99k")

    def test_review_only_keeps_requested_invitation_after_demo(self):
        text = "Dạo này mình hay đi xa. Kéo dây ra. Mua ngay! Xem giỏ hàng nhé."
        self.assertEqual(_fit_commentary(text, 7, "review5", allow_cart=True), "Kéo dây ra. Xem giỏ hàng nhé.")
        self.assertEqual(_fit_commentary(text, 3, "review5", allow_cart=True), "Kéo dây ra.")
        self.assertEqual(_fit_commentary("Kéo dây ra. Mua ngay 99k!", 9, "review5"),
                         "Kéo dây ra.")

    def test_rewrite_and_non_sales_endings(self):
        text = "Mở hộp ra. Đặt lên trên mặt bàn. Vừa khít luôn."
        self.assertEqual(_fit_commentary(text, 6, "rewrite"), "Mở hộp ra. Vừa khít luôn.")
        self.assertEqual(_fit_commentary("Mở hộp ra. Bấm giỏ hàng nhé.", 20, "news"), "Mở hộp ra.")

    def test_short_review_does_not_force_long_narration(self):
        plan = _plan_durations([10], commentary_style="review5")
        self.assertAlmostEqual(plan["target_total"], 9.4)
        self.assertLessEqual(plan["max_words"], 24)
        self.assertEqual(_plan_durations([60], commentary_style="review5")["max_words"], 85)

    def test_split_uses_parallel_footage(self):
        self.assertLess(_plan_durations([10], "split_2")["target_total"], 6)
        self.assertLess(_plan_durations([10, 40], "split_2")["target_total"], 11)

    def test_price_in_last_or_only_sentence(self):
        self.assertEqual(_fit_commentary("Mở nắp ra. Đặt ngay 99k!", 30), "Mở nắp ra.")
        self.assertEqual(_fit_commentary("Chỉ 29.000 đồng.", 20), "")
        self.assertEqual(_clean_card("{CỦ SẠC} 45W || 99k"), "{CỦ SẠC} 45W")
        self.assertEqual(_clean_card("PIN 10.000 mAh"), "PIN 10.000 mAh")
        self.assertEqual(_fit_hook("Mua với giá 99k", "{CỦ SẠC}"), "CỦ SẠC")

    def test_keep_demo_before_filler(self):
        text = "Nghe cũng hay. Kéo dây ra. Cắm vào máy. Xem giỏ hàng nhé."
        self.assertEqual(_fit_commentary(text, 6), "Kéo dây ra. Cắm vào máy.")
        self.assertEqual(_fit_commentary(text, 0), "")
        fallback = "Sợi dây này giấu ở đâu mà kéo ra được vậy?"
        self.assertEqual(_fit_hook("dây " * 30, "{DÂY SẠC} || " + fallback), fallback)
        with self.assertRaises(ValueError):
            _fit_hook("dây " * 30, "")

    def test_scope_isolation(self):
        scopes = ["1:template:a", "1:template:b", "2:template:a"]
        self.assertEqual(len({_history_file(key) for key in scopes}), 3)

    def test_modes_have_distinct_prompts(self):
        modes = ["review5", "news", "rewrite"]
        self.assertEqual(len({_build_system_instruction("", m) for m in modes}), len(modes))
        self.assertEqual(_build_system_instruction(), _build_system_instruction("", "review5"))
        for mode in modes:
            brief = _pick_creative_brief([], mode)
            prompt = _build_prompt(10, commentary_mode=True, commentary_style=mode, brief=brief)
            self.assertIn('"commentary"', prompt)
            if mode == "news":
                self.assertNotIn("giỏ hàng", prompt)
                self.assertNotIn('"key_sentence"', prompt)

    def test_shortening_keeps_budget_without_sales_instructions(self):
        data = {"commentary": "Cả nhà đang đứng nhìn con mèo."}
        with patch("builtins.print"):
            def generate(prompt):
                self.assertIn("tối đa 4 từ", prompt)
                self.assertNotIn("giỏ hàng", prompt)
                return '{"commentary":"Mèo đang ngủ."}'

            _shorten_commentary(data, 4, generate, "news")
        self.assertEqual(data["commentary"], "Mèo đang ngủ.")
