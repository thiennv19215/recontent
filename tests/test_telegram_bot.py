"""Offline unit tests for Telegram Bot menu, key rotation/persistence, and multi-video cut padding."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bot.menu_ui as menu_ui
import bot.telegram_bot as tg_bot
import bot.video_analyzer as va


class TelegramBotTests(unittest.TestCase):
    def test_all_menu_submenus_render_without_error(self):
        prefs = tg_bot._get_prefs(999999999)
        root = tg_bot.ROOT
        for sub in ("", "style", "rm", "ov", "col", "flip", "trans", "tpl", "voice", "adv", "keys", "presets", "hook_opener"):
            with self.subTest(submenu=sub):
                text, markup = menu_ui.build_video_settings_card(prefs, root, submenu=sub)
                self.assertTrue(text.strip())
                self.assertGreater(len(markup.inline_keyboard), 0)
                if sub == "style":
                    choices = [b.callback_data for row in markup.inline_keyboard for b in row
                               if b.callback_data.startswith("vid:set_style:")]
                    self.assertEqual(choices, ["vid:set_style:review5", "vid:set_style:news"])

    def test_gemini_keys_summary_deduplicates_and_masks_keys(self):
        env = {
            "GEMINI_API_KEY": "AIzaSyAAAA1111",
            "GEMINI_API_KEYS": "AIzaSyAAAA1111, AIzaSyBBBB2222, AIzaSyCCCC3333",
            "GEMINI_BACKUP_API_KEY": "AQ.BackupKey9999",
        }
        with patch.dict(os.environ, env, clear=False):
            keys = menu_ui._gemini_keys_list()
            self.assertEqual([k for _, k in keys], [
                "AIzaSyAAAA1111",
                "AIzaSyBBBB2222",
                "AIzaSyCCCC3333",
                "AQ.BackupKey9999",
            ])
            summary = menu_ui._gemini_keys_summary()
            self.assertIn("4 key", summary)
            self.assertIn("...1111", summary)
            self.assertIn("...2222", summary)
            self.assertIn("...3333", summary)
            self.assertIn("...9999", summary)
            self.assertNotIn("AIzaSy", summary)

    def test_save_gemini_api_keys_persists_env_without_dropping_other_vars(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_root = Path(tmp)
            env_file = tmp_root / ".env"
            env_file.write_text("BOT_TOKEN=123:abc\nGEMINI_MODEL=gemini-3.5-flash-lite\n", encoding="utf-8")
            with patch.object(tg_bot, "ROOT", tmp_root), patch.dict(os.environ, {}, clear=False):
                tg_bot._save_gemini_api_keys([" AIzaKeyOne1111 ", "AIzaKeyTwo2222", "AIzaKeyOne1111"])
                self.assertEqual(os.environ["GEMINI_API_KEYS"], "AIzaKeyOne1111,AIzaKeyTwo2222")
                saved = env_file.read_text(encoding="utf-8")
                self.assertIn("BOT_TOKEN=123:abc", saved)
                self.assertIn("GEMINI_MODEL=gemini-3.5-flash-lite", saved)
                self.assertIn("GEMINI_API_KEYS=AIzaKeyOne1111,AIzaKeyTwo2222", saved)

    def test_multi_video_underfilled_segments_interleave_across_sources(self):
        # Simulate Gemini returning only 4s of segments for two 20s videos -> code must pad & interleave
        raw_json = (
            '{"scenes":"test","product_analysis":{"product":"Máy hút bụi mini"},'
            '"hook_video_index":0,"hook_start":12.0,"subject_y_pct":0.5,"hook_y_pct":0.5,'
            '"frame_zoom":1.0,"cn_sub_y_pct":1.0,"has_top_watermark":false,"can_reorder":true,'
            '"main_start":0.0,"main_end":20.0,"cut_points":[2.0,4.0],'
            '"segments":[{"video_index":0,"start":2.0,"end":4.0},{"video_index":1,"start":2.0,"end":4.0}],'
            '"hook_text":"Máy hút bụi mini {hút sạch tóc}","voice_text":"Khám phá ngay máy hút bụi mini này.",'
            '"commentary":"Đẩy nhẹ một đường là sạch bong. Bấm giỏ hàng góc trái mua ngay nhé.","title_slug":"may_hut_bui"}'
        )
        with patch("bot.video_analyzer.probe_duration", side_effect=[20.0, 20.0]), \
             patch("bot.video_analyzer._wait_rate_limit"), \
             patch("bot.video_analyzer._load_script_history", return_value=[]), \
             patch("bot.video_analyzer._save_script_history"), \
             patch("bot.video_analyzer._upload_video_gemini", return_value="https://example.com/file"), \
             patch("bot.video_analyzer._post_with_retry") as mock_post, \
             patch.dict(os.environ, {"GEMINI_API_KEY": "AIzaKeyOne1111", "GEMINI_API_KEYS": ""}, clear=False):
            mock_post.return_value.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": raw_json}]}}]
            }
            res = va.analyze_videos([Path("v0.mp4"), Path("v1.mp4")], commentary_mode=True, commentary_style="review5")
            segs = res["segments"]
            total_src = sum(s["end"] - s["start"] for s in segs)
            self.assertGreaterEqual(total_src, 20.0)
            vids_used = {s["video_index"] for s in segs}
            self.assertEqual(vids_used, {0, 1})

    def test_key_rotation_falls_back_to_second_key_on_error(self):
        raw_json = (
            '{"scenes":"test","product_analysis":{"product":"Củ sạc 20W"},'
            '"hook_video_index":0,"hook_start":5.0,"subject_y_pct":0.5,"hook_y_pct":0.5,'
            '"frame_zoom":1.0,"cn_sub_y_pct":1.0,"has_top_watermark":false,"can_reorder":true,'
            '"main_start":0.0,"main_end":20.0,"cut_points":[2.0,4.0,6.0],"segments":[],'
            '"hook_text":"Củ sạc 20W {sạc hai máy}","voice_text":"Khám phá ngay củ sạc nhỏ gọn này.",'
            '"commentary":"Cắm hai máy cùng lúc rất tiện. Bấm giỏ hàng góc trái mua ngay nhé.","title_slug":"cu_sac"}'
        )
        ok_resp = unittest.mock.MagicMock()
        ok_resp.json.return_value = {"candidates": [{"content": {"parts": [{"text": raw_json}]}}]}

        def _fake_upload(vp, api_key, cancel_event=None):
            if api_key == "AIzaKeyFail1111":
                raise RuntimeError("Gemini HTTP 429")
            return "https://example.com/ok"

        with patch("bot.video_analyzer.probe_duration", return_value=20.0), \
             patch("bot.video_analyzer._wait_rate_limit"), \
             patch("bot.video_analyzer._load_script_history", return_value=[]), \
             patch("bot.video_analyzer._save_script_history"), \
             patch("bot.video_analyzer._upload_video_gemini", side_effect=_fake_upload), \
             patch("bot.video_analyzer._post_with_retry", return_value=ok_resp), \
             patch.dict(os.environ, {
                 "GEMINI_API_KEY": "AIzaKeyFail1111",
                 "GEMINI_API_KEYS": "AIzaKeyPass2222",
                 "GEMINI_BACKUP_API_KEY": "",
             }, clear=False):
            res = va.analyze_video(Path("v0.mp4"), commentary_mode=True, commentary_style="review5")
            self.assertEqual(res["title_slug"], "cu_sac")


if __name__ == "__main__":
    unittest.main()
