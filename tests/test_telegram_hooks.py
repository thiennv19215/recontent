"""Offline hook routing without Telegram credentials or model calls."""
import unittest

from bot.hook_rules import (
    bank_candidates, extract_exact_script, parse_caption, resolve_hook, selected_template,
)
from bot.video_analyzer import _apply_opening, _build_prompt


class TelegramHookTests(unittest.TestCase):
    def test_script_overrides_pending_and_bank(self):
        hint, raw, start = parse_caption("thoại: Mở nắp.\nRút dây.", "Câu cũ")
        choice = resolve_hook(raw, start, extract_exact_script(hint), ("Mẫu cũ",))
        self.assertEqual(choice.script, "Mở nắp.\nRút dây.")
        self.assertFalse(choice.bank)
        data = {"voice_text": "Không được đọc thêm"}
        _apply_opening(data, choice)
        self.assertEqual(data["voice_text"], "")

    def test_exact_voice_and_separate_card(self):
        sentence = "Sao kéo được cả hai dây cùng một lúc thế này nhỉ?"
        _, raw, start = parse_caption("hook: " + sentence, "Câu cũ")
        choice = resolve_hook(raw, start, bank=("Mẫu khác",))
        data = {"voice_text": "AI tự đổi", "hook_text": "{HAI DÂY} || Thử kéo"}
        _apply_opening(data, choice)
        self.assertEqual(data["voice_text"], sentence)
        self.assertEqual(data["hook_text"], "{HAI DÂY} || Thử kéo")
        self.assertFalse(choice.bank)
        prompt = _build_prompt(20, commentary_mode=True, brief={}, hook=choice)
        self.assertIn(sentence, prompt)
        self.assertNotIn("hook_choice", prompt)

    def test_product_and_pending_template(self):
        hint, raw, start = parse_caption("sp: Cáp sạc", "Cái [sp] này dài bao nhiêu?")
        self.assertEqual(hint, "Cáp sạc")
        choice = resolve_hook(raw, start, bank=("Mẫu cũ",))
        data = {"product_analysis": {"product": "cáp sạc"}}
        _apply_opening(data, choice)
        self.assertEqual(data["voice_text"], "Cái cáp sạc này dài bao nhiêu?")
        with self.assertRaises(ValueError):
            _apply_opening({}, choice)

    def test_timestamp_is_in_prompt_before_scene_selection(self):
        hint, raw, start = parse_caption("sp: Cáp sạc\nhook: 5,2 | Kéo thử nhé!")
        self.assertEqual((hint, raw, start), ("Cáp sạc", "Kéo thử nhé!", 5.2))
        choice = resolve_hook(raw, start)
        prompt = _build_prompt(12, durations=[12, 8], brief={}, hook=choice)
        self.assertIn('"hook_start": 5.2', prompt)
        self.assertIn('"hook_video_index": 0', prompt)
        self.assertEqual(parse_caption("0 | Mở ngay")[2], 0.0)

    def test_card_only_and_forwarded_caption(self):
        for raw in ("tieude: CỦ SẠC", "{CỦ SẠC} || Thử trên tay"):
            data = {"voice_text": "Nhìn kỹ chỗ này nhé!"}
            choice = resolve_hook(raw, bank=("Mẫu cũ",))
            _apply_opening(data, choice)
            self.assertEqual(data["voice_text"], "Nhìn kỹ chỗ này nhé!")
            self.assertEqual(data["hook_text"], choice.card)
            self.assertFalse(choice.bank)
        self.assertEqual(parse_caption("{Nguồn}", "Hook riêng", True), ("", "Hook riêng", None))

    def test_bank_uses_choices_without_mutation(self):
        recent = ["A", "B"]
        bank = bank_candidates(["A", "B", "C", "D"], recent)
        self.assertEqual(bank, ("C", "D"))
        self.assertEqual(selected_template(bank, 2), "D")
        for invalid in (0, -1, 3, True, None):
            self.assertEqual(selected_template(bank, invalid), "")
        self.assertEqual(bank_candidates(["A"], recent), ("A",))
        self.assertEqual(recent, ["A", "B"])
