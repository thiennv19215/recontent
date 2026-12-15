"""Offline checks for uniform text inside the original Thien Review card."""
import unittest

from PIL import Image, ImageDraw

from bot.video_analyzer import _build_prompt
from create_hook_overlay import (
    FONT_BOLD, _fit_card, _height, _paint_card_text, parse_highlight_tokens,
    resolve_template_config,
)


class HookCardTests(unittest.TestCase):
    def setUp(self):
        self.cfg = resolve_template_config("mau_1_xanh", "green")
        self.image = Image.new("RGBA", (1080, 1920))
        self.draw = ImageDraw.Draw(self.image)

    def layout(self, text):
        left, right = self.cfg["card_left"] + 54, self.cfg["card_right"] - 54
        top = self.cfg["card_top"] + 76
        bottom = self.cfg["card_top"] + self.cfg["card_height"] - 38
        rows = _fit_card(self.draw, text, self.cfg, FONT_BOLD, FONT_BOLD, right-left, bottom-top)
        self.assertLessEqual(_height(rows), bottom-top)
        _paint_card_text(self.draw, rows, self.cfg, left, right, top, bottom)
        x0, y0, x1, y1 = self.image.getbbox()
        self.assertGreaterEqual(x0, left)
        self.assertLessEqual(x1, right)
        self.assertGreaterEqual(y0, top)
        self.assertLessEqual(y1, bottom)
        self.assertAlmostEqual((x0 + x1) / 2, 540, delta=4)
        self.assertAlmostEqual((y0 + y1) / 2, (top + bottom) / 2, delta=4)
        self.assertEqual(len({row.fnt.size for row in rows}), 1)
        return rows

    def test_cup_is_one_uniform_block(self):
        rows = self.layout("CỐC GIỮ NHIỆT MỞ BẰNG {MỘT TAY}")
        self.assertLessEqual(len(rows), 2)
        self.assertGreaterEqual(rows[0].fnt.size, 44)

    def test_original_frame_and_badge(self):
        self.assertEqual(tuple(self.cfg[k] for k in ("card_left", "card_right", "card_top", "card_height")),
                         (68, 1012, 1100, 260))
        self.assertEqual(self.cfg["badge_bg"], (253, 224, 71, 255))
        self.assertEqual(self.cfg["text_color"], (17, 17, 17, 255))

    def test_legacy_draft_has_no_markup_or_color_changes(self):
        rows = self.layout("{CỐC GIỮ NHIỆT} || Mở bằng {một tay} ?")
        words = " ".join(word for row in rows for _, word, _ in row.words)
        self.assertIn("CỐC GIỮ NHIỆT", words)
        self.assertTrue(any(accent for row in rows for _, _, accent in row.words))
        self.assertEqual(parse_highlight_tokens("{Một tay} ?"), [("Một", True), ("tay?", True)])

    def test_long_accented_text_and_unbreakable_input(self):
        rows = self.layout("BÌNH GIỮ NHIỆT MỞ BẰNG MỘT TAY CÓ GÌ KHÁC? "
                           "Đang xách đồ vẫn mở được nắp mà không cần phải đặt túi xuống trước.")
        self.assertLessEqual(len(rows), 4)
        with self.assertRaises(ValueError):
            _fit_card(self.draw, "W" * 200, self.cfg, FONT_BOLD, FONT_BOLD, 836, 316)

    def test_only_green_template_requests_uniform_copy(self):
        self.assertNotIn('"hook_subtitle"', _build_prompt(16, brief={}))
        self.assertIn('"hook_subtitle"', _build_prompt(16, brief={}, card_template="mau_4_vang_kem"))

    def test_product_intro_only_for_generated_sales_banner(self):
        rule = "Đi thẳng vào tên ngắn của sản phẩm"
        for style in ("story", "review5"):
            prompt = _build_prompt(16, brief={}, commentary_style=style)
            self.assertIn(rule, prompt)
            self.assertIn("công dụng chính", prompt)
        for style in ("news", "funny"):
            self.assertNotIn(rule, _build_prompt(16, brief={}, commentary_style=style))
        custom = _build_prompt(16, brief={}, custom_hook="Tay đang bận thì mở nắp thế nào?")
        self.assertNotIn(rule, custom)
        self.assertIn("Tay đang bận thì mở nắp thế nào?", custom)
