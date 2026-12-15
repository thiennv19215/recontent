"""Telegram Bot inline menu & keyboard builders (separated from telegram_bot.py for maintainability)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def _gemini_keys_list() -> list[tuple[str, str]]:
    """Return ordered deduplicated (role, key) list of configured Gemini keys."""
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    primary = os.getenv("GEMINI_API_KEY", "").strip()
    if primary:
        seen.add(primary)
        out.append(("Chính", primary))
    for k in os.getenv("GEMINI_API_KEYS", "").split(","):
        ks = k.strip()
        if ks and ks not in seen:
            seen.add(ks)
            out.append((f"Xoay vòng #{len(out) + 1}", ks))
    backup = os.getenv("GEMINI_BACKUP_API_KEY", "").strip()
    if backup and backup not in seen:
        seen.add(backup)
        out.append(("Dự phòng", backup))
    return out


def _gemini_keys_summary() -> str:
    """Return masked count & last-4 suffixes of all configured Gemini keys."""
    keys = _gemini_keys_list()
    if not keys:
        return "Chưa cấu hình"
    tails = ", ".join(f"...{k[-4:]}" if len(k) >= 4 else k for _, k in keys)
    return f"{len(keys)} key ({tails})"

VOICE_LABELS: dict[str, str] = {
    "the_anh_28": "Nam Bản Tin",
    "hoat_ngon": "Nữ Hoạt Ngôn",
    "nam_tiktok": "Nam Tự Tin",
    "nam_tram": "Nam Trầm",
    "ngot_ngao": "Nữ Ngọt Ngào",
    "review_phim": "Nữ Review",
    "ban_tin_nu": "Nữ Bản Tin",
    "alex_dai_de": "Nam Hài Hước",
    "chi_google": "Chị Google",
    "random": "🎲 Ngẫu nhiên",
}
RANDOM_VOICE_POOL = ("the_anh_28", "hoat_ngon", "nam_tiktok", "review_phim", "ban_tin_nu", "ngot_ngao")
CHANNEL_PRESET_KEYS = (
    "run_mode", "script_style", "template", "color_preset", "overlay_mode",
    "voice", "with_lofi", "flip_mode", "transition",
    "saved_hook_opener", "use_hook_bank", "ask_sp", "reorder_scenes", "fast_cut",
)

RM_NAMES = {
    "ai_review": "AI Tự động (Full)",
    "split_2": "2 video song song",
    "ai_rewrite": "Viết lại thoại gốc",
    "hook_auto": "Chỉ Hook 3s đầu",
    "manual": "Tự nhập / Gửi audio",
    "color_only": "Chỉ đổi màu (Sạch)",
}
COL_NAMES = {"natural_warm": "Sáng tự nhiên", "dark_matte": "Đen mờ"}
OV_NAMES = {"full": "Full video", "hook_3s": "3.2s đầu", "off": "Không phủ"}
FLIP_NAMES = {
    "off": "Không lật",
    "hflip": "Lật cả video",
    "split_flip": "Lật xen kẽ",
    "random": "🎲 Ngẫu nhiên",
}
TRANS_NAMES = {
    "zoomin": "Zoom In",
    "fade": "Mờ dần",
    "smoothleft": "Trượt ngang",
    "none": "Cắt thẳng",
    "random": "🎲 Ngẫu nhiên",
}
SCRIPT_STYLE_NAMES = {
    "story": "Kể chuyện (Bim Beauty)",
    "review5": "Review sản phẩm",
    "funny": "Bình luận hài hước",
    "news": "Dạng tin tức",
}
SCRIPT_STYLE_SHORT = {
    "story": "Kể chuyện",
    "review5": "Review SP",
    "funny": "Hài hước",
    "news": "Tin tức",
}


def saved_hook_lines(prefs: dict) -> list[str]:
    raw = str(prefs.get("saved_hook_opener", "")).strip()
    if not raw:
        return []
    return [ln.strip() for ln in raw.splitlines() if ln.strip()]


def is_ask_sp_enabled(prefs: dict) -> bool:
    return prefs.get("run_mode") == "ai_review_sp" or bool(prefs.get("ask_sp", False))


def list_templates(root: Path) -> list[tuple[str, str]]:
    """Return sorted [(template_id, display_name), ...] for every template in assets/templates/."""
    tpl_root = root / "assets" / "templates"
    items: list[tuple[str, str]] = []
    if tpl_root.exists():
        for d in sorted(tpl_root.iterdir()):
            cfg_path = d / "config.json"
            if d.is_dir() and cfg_path.exists():
                try:
                    data = json.loads(cfg_path.read_text(encoding="utf-8"))
                    name = str(data.get("name", d.name)).strip() or d.name
                except Exception:
                    name = d.name
                items.append((d.name, name))
    if not items:
        items.append(("mau_1_xanh", "Kênh 1 - Thien Review (Xanh)"))
    return items


def build_ask_sp_markup(pid: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ Nhập kịch bản (đọc nguyên văn)", callback_data=f"sp:script:{pid}")],
        [InlineKeyboardButton("📝 Nhập thông tin SP", callback_data=f"sp:enter:{pid}")],
        [
            InlineKeyboardButton("⏭️ AI tự viết", callback_data=f"sp:skip:{pid}"),
            InlineKeyboardButton("🔕 Bỏ hỏi từ sau", callback_data=f"sp:skip_off:{pid}"),
        ],
    ])


def build_video_settings_card(prefs: dict[str, str], root: Path, submenu: str = "") -> tuple[str, InlineKeyboardMarkup]:
    rm = prefs.get("run_mode", "ai_review")
    if rm == "ai_review_sp":
        rm = "ai_review"
    ov = prefs["overlay_mode"]
    col = prefs["color_preset"]
    flip = prefs.get("flip_mode", "split_flip")
    trans = prefs.get("transition", "zoomin")
    tpl = prefs.get("template", "mau_1_xanh")
    tpl_items = list_templates(root)
    tpl_names = dict(tpl_items)

    def _p(cond: bool, label: str) -> str:
        return f"✓ {label}" if cond else label

    if submenu == "style":
        cur_st = prefs.get("script_style", "story")
        if cur_st not in SCRIPT_STYLE_NAMES:
            cur_st = "story"
        text = (
            "🎭 CHỌN CHẾ ĐỘ NỘI DUNG / VĂN PHONG\n"
            f"Đang dùng: {SCRIPT_STYLE_NAMES[cur_st]}\n\n"
            "• 📖 Kể chuyện (Bim Beauty): Tâm sự đời thường, bán hàng khéo léo\n"
            "• 📦 Review sản phẩm: Đi thẳng công dụng + chốt giỏ góc trái\n"
            "• 😂 Bình luận hài hước: Cà khịa dí dỏm theo diễn biến clip (không bán hàng)\n"
            "• 📰 Dạng tin tức: Tường thuật bản tin nhanh kiểu Thế Anh 28 (không bán hàng)"
        )
        keyboard = [
            [
                InlineKeyboardButton(_p(cur_st == "story", "📖 Kể chuyện (Bim)"), callback_data="vid:set_style:story"),
                InlineKeyboardButton(_p(cur_st == "review5", "📦 Review sản phẩm"), callback_data="vid:set_style:review5"),
            ],
            [
                InlineKeyboardButton(_p(cur_st == "funny", "😂 Bình luận hài hước"), callback_data="vid:set_style:funny"),
                InlineKeyboardButton(_p(cur_st == "news", "📰 Dạng tin tức"), callback_data="vid:set_style:news"),
            ],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "rm":
        text = (
            "🎯 CHỌN KIỂU DỰNG VIDEO\n"
            f"Đang dùng: {RM_NAMES.get(rm, rm)}\n\n"
            "• 🤖 AI Tự động (Full): AI tự viết thẻ + thoại theo Chế độ đã chọn (Kể chuyện / Review / Hài hước / Tin tức)\n"
            "• 🪞 2 video song song: Ghép 2 clip chạy song song + thoại AI\n"
            "• 📝 Viết lại thoại gốc: Bóc thoại gốc rồi paraphrase ~20–30% cho tự nhiên\n"
            "• ⚡ Chỉ Hook 3s đầu: Chỉ đọc câu mở 3.2s đầu + gắn thẻ\n"
            "• 🎤 Tự nhập / Gửi audio: Tự gõ tiêu đề, kịch bản hoặc gửi file thu âm riêng\n"
            "• 🎨 Chỉ đổi màu (Sạch): Chỉ lọc màu & xóa metadata, không chèn chữ/giọng"
        )
        keyboard = [
            [
                InlineKeyboardButton(_p(rm == "ai_review", "🤖 AI Tự động (Full)"), callback_data="vid:set_rm:ai_review"),
                InlineKeyboardButton(_p(rm == "split_2", "🪞 2 video song song"), callback_data="vid:set_rm:split_2"),
            ],
            [
                InlineKeyboardButton(_p(rm == "ai_rewrite", "📝 Viết lại thoại gốc"), callback_data="vid:set_rm:ai_rewrite"),
                InlineKeyboardButton(_p(rm == "hook_auto", "⚡ Chỉ Hook 3s đầu"), callback_data="vid:set_rm:hook_auto"),
            ],
            [
                InlineKeyboardButton(_p(rm == "manual", "🎤 Tự nhập / Gửi audio"), callback_data="vid:set_rm:manual"),
                InlineKeyboardButton(_p(rm == "color_only", "🎨 Chỉ đổi màu (Sạch)"), callback_data="vid:set_rm:color_only"),
            ],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "col":
        text = "🎨 CHỌN TÔNG MÀU LỌC VIDEO"
        keyboard = [
            [
                InlineKeyboardButton(_p(col == "natural_warm", "Sáng tự nhiên (Mặc định)"), callback_data="vid:set_col:natural_warm"),
                InlineKeyboardButton(_p(col == "dark_matte", "Đen mờ"), callback_data="vid:set_col:dark_matte"),
            ],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:sub:adv")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "ov":
        text = "🖼 CHỌN KIỂU KHUNG PHỦ"
        keyboard = [
            [
                InlineKeyboardButton(_p(ov == "full", "Thương mại (Full)"), callback_data="vid:set_ov:full"),
                InlineKeyboardButton(_p(ov == "hook_3s", "Tin tức (3.2s)"), callback_data="vid:set_ov:hook_3s"),
            ],
            [InlineKeyboardButton(_p(ov == "off", "Không phủ (Video sạch)"), callback_data="vid:set_ov:off")],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:sub:adv")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "flip":
        text = (
            "🪞 LẬT HÌNH TRÁI ↔ PHẢI\n"
            f"Đang dùng: {FLIP_NAMES.get(flip, flip)}\n\n"
            "• Không lật: giữ nguyên chiều trái/phải như video gốc\n"
            "• Lật cả video: lật gương trái ↔ phải toàn bộ video\n"
            "• Lật xen kẽ: cứ 1 cảnh giữ nguyên lại 1 cảnh lật trái ↔ phải\n"
            "• 🎲 Ngẫu nhiên: mỗi video tự chọn ngẫu nhiên 1 kiểu lật"
        )
        keyboard = [
            [
                InlineKeyboardButton(_p(flip == "off", "Không lật"), callback_data="vid:set_flip:off"),
                InlineKeyboardButton(_p(flip == "hflip", "Lật cả video"), callback_data="vid:set_flip:hflip"),
            ],
            [
                InlineKeyboardButton(_p(flip == "split_flip", "Lật xen kẽ"), callback_data="vid:set_flip:split_flip"),
                InlineKeyboardButton(_p(flip == "random", "🎲 Ngẫu nhiên"), callback_data="vid:set_flip:random"),
            ],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:sub:adv")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "trans":
        text = (
            "✨ CHỌN CHẾ ĐỘ CHUYỂN CẢNH\n"
            f"Đang dùng: {TRANS_NAMES.get(trans, trans)}\n\n"
            "• Zoom In / Mờ dần / Trượt ngang / Cắt thẳng: cố định kiểu chuyển tại 3.2s\n"
            "• 🎲 Ngẫu nhiên: mỗi video tự chọn ngẫu nhiên kiểu chuyển 3.2s"
        )
        keyboard = [
            [
                InlineKeyboardButton(_p(trans == "zoomin", "Zoom In"), callback_data="vid:set_trans:zoomin"),
                InlineKeyboardButton(_p(trans == "fade", "Mờ dần"), callback_data="vid:set_trans:fade"),
            ],
            [
                InlineKeyboardButton(_p(trans == "smoothleft", "Trượt ngang"), callback_data="vid:set_trans:smoothleft"),
                InlineKeyboardButton(_p(trans == "none", "Cắt thẳng"), callback_data="vid:set_trans:none"),
            ],
            [InlineKeyboardButton(_p(trans == "random", "🎲 Ngẫu nhiên (Mỗi video 1 kiểu)"), callback_data="vid:set_trans:random")],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:sub:adv")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "tpl":
        text = f"🧩 CHỌN MẪU KHUNG\nĐang dùng: {tpl_names.get(tpl, tpl)}"
        keyboard = [
            [InlineKeyboardButton(_p(tpl == tid, tname), callback_data=f"vid:set_tpl:{tid}")]
            for tid, tname in tpl_items
        ]
        keyboard.append([InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")])
        return text, InlineKeyboardMarkup(keyboard)

    sp_info = str(prefs.get("product_info", "")).strip()
    if submenu == "sp":
        if sp_info:
            preview = sp_info if len(sp_info) <= 900 else sp_info[:900] + "…"
            text = f"📦 THÔNG TIN SẢN PHẨM ĐANG LƯU\n\n{preview}"
            keyboard = [
                [InlineKeyboardButton("🗑 Xóa thông tin SP", callback_data="vid:clear_sp")],
                [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
            ]
        else:
            text = "📦 CHƯA LƯU THÔNG TIN SẢN PHẨM\nNhắn: sp: <tên + mô tả sản phẩm>"
            keyboard = [[InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")]]
        return text, InlineKeyboardMarkup(keyboard)

    saved_hooks = saved_hook_lines(prefs)
    if submenu == "voice":
        cur_v = prefs.get("voice", "the_anh_28")
        text = f"🎙️ CHỌN GIỌNG ĐỌC AI\nĐang dùng: {VOICE_LABELS.get(cur_v, cur_v)}"
        keyboard = [
            [
                InlineKeyboardButton(_p(cur_v == "the_anh_28", "Nam Bản Tin (Mặc định)"), callback_data="vid:set_voice:the_anh_28"),
                InlineKeyboardButton(_p(cur_v == "hoat_ngon", "Nữ Hoạt Ngôn"), callback_data="vid:set_voice:hoat_ngon"),
            ],
            [
                InlineKeyboardButton(_p(cur_v == "nam_tiktok", "Nam Tự Tin"), callback_data="vid:set_voice:nam_tiktok"),
                InlineKeyboardButton(_p(cur_v == "review_phim", "Nữ Review"), callback_data="vid:set_voice:review_phim"),
            ],
            [
                InlineKeyboardButton(_p(cur_v == "ban_tin_nu", "Nữ Bản Tin"), callback_data="vid:set_voice:ban_tin_nu"),
                InlineKeyboardButton(_p(cur_v == "ngot_ngao", "Nữ Ngọt Ngào"), callback_data="vid:set_voice:ngot_ngao"),
            ],
            [
                InlineKeyboardButton(_p(cur_v == "nam_tram", "Nam Trầm"), callback_data="vid:set_voice:nam_tram"),
                InlineKeyboardButton(_p(cur_v == "alex_dai_de", "Nam Hài Hước"), callback_data="vid:set_voice:alex_dai_de"),
            ],
            [
                InlineKeyboardButton(_p(cur_v == "chi_google", "Chị Google"), callback_data="vid:set_voice:chi_google"),
                InlineKeyboardButton(_p(cur_v == "random", "🎲 Ngẫu nhiên"), callback_data="vid:set_voice:random"),
            ],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    ch_presets = prefs.get("channel_presets")
    if not isinstance(ch_presets, dict):
        ch_presets = {}
        prefs["channel_presets"] = ch_presets
    preset_names = sorted(ch_presets.keys())
    active_preset = str(prefs.get("active_preset", "")).strip()

    if submenu == "presets":
        if preset_names:
            text = (
                "🗂 BỘ CÀI ĐẶT THEO KÊNH (PRESET)\n\n"
                "Bấm vào tên kênh bên dưới để áp dụng ngay toàn bộ cấu hình "
                "(kiểu làm, văn phong, khung, màu, giọng đọc, nhạc nền, góc quay, chuyển cảnh, câu hook):"
            )
            keyboard = [
                [InlineKeyboardButton(_p(pname == active_preset, f"📁 {pname}"), callback_data=f"vid:apply_preset:{idx}")]
                for idx, pname in enumerate(preset_names[:12])
            ]
            keyboard.append([
                InlineKeyboardButton("💾 Lưu cấu hình hiện tại", callback_data="vid:add_preset"),
                InlineKeyboardButton("🗑 Xóa Preset", callback_data="vid:sub:del_preset"),
            ])
        else:
            text = (
                "🗂 BỘ CÀI ĐẶT THEO KÊNH (PRESET)\n\n"
                "Chưa có Preset nào được lưu.\n"
                "Bạn có thể chỉnh sẵn khung, màu, giọng đọc, nhạc nền, câu hook cho từng kênh (vd: Kênh 1, Kênh 2) rồi lưu lại để đổi nhanh trong 1 chạm!"
            )
            keyboard = [[InlineKeyboardButton("💾 Lưu cấu hình hiện tại", callback_data="vid:add_preset")]]
        keyboard.append([InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")])
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "del_preset":
        text = "🗑 CHỌN PRESET MUỐN XÓA:"
        keyboard = [
            [InlineKeyboardButton(f"❌ Xóa: {pname}", callback_data=f"vid:del_preset:{idx}")]
            for idx, pname in enumerate(preset_names[:12])
        ]
        keyboard.append([InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:sub:presets")])
        return text, InlineKeyboardMarkup(keyboard)

    hook_bank_on = bool(prefs.get("use_hook_bank", False)) and bool(saved_hooks)
    if submenu == "hook_opener":
        if saved_hooks:
            listed = "\n".join(
                f"{i + 1}. {line[:100]}{'…' if len(line) > 100 else ''}"
                for i, line in enumerate(saved_hooks)
            )
            st_line = "✅ Đang bật. AI chọn mẫu hợp cảnh và tránh mẫu vừa dùng." if hook_bank_on else "⏸ Đang tắt. Các mẫu đã lưu vẫn được giữ."
            text = (
                f"🎣 KHO MẪU HOOK MỞ ĐẦU ({len(saved_hooks)} mẫu)\n"
                f"Trạng thái: {st_line}\n\n"
                f"{listed}\n\n"
                "Dùng [sp] để điền tên sản phẩm. Kho mẫu áp dụng cho kể chuyện và review.\n"
                "Gửi hook: kèm câu muốn đọc hoặc /hook cho video tiếp theo. Gửi tieude: để chỉ đặt chữ trên thẻ. Kịch bản đầy đủ luôn được ưu tiên."
            )
            toggle_lbl = "⏸ Tạm tắt (về AI tự viết)" if hook_bank_on else "▶️ Bật dùng Kho Mẫu"
            keyboard = [
                [InlineKeyboardButton(toggle_lbl, callback_data="vid:toggle_hook_bank")],
                [
                    InlineKeyboardButton("➕ Thêm mẫu Hook", callback_data="vid:edit_hook_opener"),
                    InlineKeyboardButton("🗑 Xóa bớt mẫu", callback_data="vid:sub:del_hook"),
                ],
                [InlineKeyboardButton("⚡ Nạp bộ Hook Giật Tít Bản Tin (10 mẫu)", callback_data="vid:add_news_hooks")],
                [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:sub:adv")],
            ]
        else:
            text = (
                "🎣 KHO MẪU HOOK MỞ ĐẦU (Đang trống)\n\n"
                "Hiện AI đang tự viết câu mở đầu đa dạng.\n\n"
                "💡 Tùy chọn thêm: bạn có thể nạp dần các mẫu Hook hay vào đây (vd: `Nhìn nhỏ vậy thôi chứ [sp] này làm được việc phết`), "
                "AI chọn mẫu hợp cảnh và điền tên sản phẩm. Gửi hook: để dùng câu riêng, hoặc tieude: để chỉ đặt chữ trên thẻ."
            )
            keyboard = [
                [InlineKeyboardButton("➕ Thêm mẫu Hook đầu tiên", callback_data="vid:edit_hook_opener")],
                [InlineKeyboardButton("⚡ Nạp bộ Hook Giật Tít Bản Tin (10 mẫu)", callback_data="vid:add_news_hooks")],
                [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:sub:adv")],
            ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "del_hook":
        text = "🗑 CHỌN MẪU HOOK MUỐN XÓA:"
        keyboard = [
            [InlineKeyboardButton(f"❌ {i + 1}. {ln[:38]}{'…' if len(ln) > 38 else ''}", callback_data=f"vid:del_hook:{i}")]
            for i, ln in enumerate(saved_hooks)
        ]
        if saved_hooks:
            keyboard.append([InlineKeyboardButton("🗑 Xóa toàn bộ kho mẫu", callback_data="vid:clear_hook_opener")])
        keyboard.append([InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:sub:hook_opener")])
        return text, InlineKeyboardMarkup(keyboard)

    tpl_full = tpl_names.get(tpl, tpl)
    tpl_short = "Kênh 1 Xanh" if tpl == "mau_1_xanh" else ("Kênh 2 Vàng" if tpl == "mau_4_vang_kem" else (tpl_full[:14] + "…" if len(tpl_full) > 15 else tpl_full))
    sp_line = (
        f"• Thông tin SP: ✅ {sp_info[:42]}{'…' if len(sp_info) > 42 else ''}\n"
        if sp_info
        else ""
    )
    if hook_bank_on:
        hook_line = f"• Hook mở đầu: ✅ Kho mẫu ({len(saved_hooks)} mẫu — AI tự điền SP)\n"
        hook_btn = f"🎣 Hook: Kho mẫu ({len(saved_hooks)})"
    elif saved_hooks:
        hook_line = f"• Hook mở đầu: Tự động (đang lưu {len(saved_hooks)} mẫu)\n"
        hook_btn = f"🎣 Hook: Tự động ({len(saved_hooks)} mẫu)"
    else:
        hook_line = "• Hook mở đầu: Tự động (AI đa dạng)\n"
        hook_btn = "🎣 Hook: Tự động"
    cur_voice = prefs.get("voice", "the_anh_28")
    voice_label = VOICE_LABELS.get(cur_voice, cur_voice)
    voice_btn_val = "Mặc định" if cur_voice == "the_anh_28" else voice_label
    voice_line = f"{voice_label} (Mặc định)" if cur_voice == "the_anh_28" else voice_label
    lofi_on = bool(prefs.get("with_lofi", True))
    lofi_btn = "🎵 Nhạc: Lo-fi" if lofi_on else "🎵 Nhạc: Tắt"
    lofi_line = "Lo-fi nhẹ" if lofi_on else "Tắt"
    preset_btn = f"🗂 Preset ({len(preset_names)})" if preset_names else "🗂 Preset kênh"
    preset_line = f"• Preset kênh: 📁 {active_preset}\n" if (active_preset and active_preset in ch_presets) else ""
    ask_active = is_ask_sp_enabled(prefs)
    ask_btn = "❓ Hỏi SP: Bật" if ask_active else "❓ Hỏi SP: Tắt"
    ask_line = "Bật (hỏi kịch bản / SP)" if ask_active else "Tắt (AI tự viết)"
    reorder_on = bool(prefs.get("reorder_scenes", True))
    reorder_btn = "🔀 Đảo cảnh: Bật" if reorder_on else "🔀 Đảo cảnh: Tắt"
    reorder_line = "Bật" if reorder_on else "Tắt"
    fast_cut_on = bool(prefs.get("fast_cut", True))
    fast_cut_btn = "⚡ Cắt nhanh: Bật" if fast_cut_on else "⚡ Cắt nhanh: Tắt"
    fast_cut_line = "Bật (1.2–2.3s)" if fast_cut_on else "Tắt (tự nhiên)"

    if submenu == "keys":
        keys = _gemini_keys_list()
        extra_keys = [k.strip() for k in os.getenv("GEMINI_API_KEYS", "").split(",") if k.strip()]
        primary = os.getenv("GEMINI_API_KEY", "").strip()
        if keys:
            lines = [
                f"{i + 1}. ...{k[-4:] if len(k) >= 4 else k} ({role})"
                for i, (role, k) in enumerate(keys)
            ]
            body = "\n".join(lines)
        else:
            body = "Chưa có key nào."
        text = (
            "🔑 QUẢN LÝ KEY GEMINI (XOAY VÒNG)\n\n"
            f"{body}\n\n"
            "• Tự xoay vòng các key AIza... theo lượt và tự chuyển key khác khi lỗi/rate-limit."
        )
        keyboard = [[InlineKeyboardButton("➕ Thêm key mới", callback_data="vid:add_key")]]
        for idx, ek in enumerate(extra_keys):
            if ek != primary:
                keyboard.append([
                    InlineKeyboardButton(
                        f"❌ Xóa key ...{ek[-4:] if len(ek) >= 4 else ek}",
                        callback_data=f"vid:del_key:{idx}",
                    )
                ])
        keyboard.append([InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:sub:adv")])
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "adv":
        keys_list = _gemini_keys_list()
        key_btn = f"🔑 Key: {len(keys_list)} (...{keys_list[0][1][-4:]})" if keys_list else "🔑 Key Gemini"
        text = (
            "⚙️ CÀI ĐẶT NÂNG CAO\n\n"
            f"• Khung phủ: {OV_NAMES.get(ov, ov)} | Màu: {COL_NAMES.get(col, col)}\n"
            f"• Chuyển cảnh: {TRANS_NAMES.get(trans, trans)} | Lật hình: {FLIP_NAMES.get(flip, flip)}\n"
            f"• Đảo cảnh: {reorder_line} | Cắt nhanh: {fast_cut_line}\n"
            f"• Nhạc nền: {lofi_line} | Hỏi mỗi video: {ask_line}\n"
            f"{hook_line}"
            f"• Key Gemini: {_gemini_keys_summary()}"
        )
        keyboard = [
            [
                InlineKeyboardButton(f"🖼 Phủ: {OV_NAMES.get(ov, ov)}", callback_data="vid:sub:ov"),
                InlineKeyboardButton(f"🎨 Màu: {COL_NAMES.get(col, col)}", callback_data="vid:sub:col"),
            ],
            [
                InlineKeyboardButton(f"✨ Chuyển: {TRANS_NAMES.get(trans, trans)}", callback_data="vid:sub:trans"),
                InlineKeyboardButton(f"🪞 Lật hình: {FLIP_NAMES.get(flip, flip)}", callback_data="vid:sub:flip"),
            ],
            [
                InlineKeyboardButton(reorder_btn, callback_data="vid:adv_reorder"),
                InlineKeyboardButton(fast_cut_btn, callback_data="vid:adv_fast_cut"),
            ],
            [
                InlineKeyboardButton(lofi_btn, callback_data="vid:adv_lofi"),
                InlineKeyboardButton(ask_btn, callback_data="vid:adv_ask_sp"),
            ],
            [
                InlineKeyboardButton(hook_btn, callback_data="vid:sub:hook_opener"),
                InlineKeyboardButton(key_btn, callback_data="vid:sub:keys"),
            ],
            [
                InlineKeyboardButton("♻️ Đặt lại mặc định", callback_data="act:reset"),
                InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings"),
            ],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    script_style = prefs.get("script_style", "story")
    if script_style not in SCRIPT_STYLE_NAMES:
        script_style = "story"
    style_line = SCRIPT_STYLE_NAMES[script_style]
    style_btn = f"🎭 Chế độ: {SCRIPT_STYLE_SHORT[script_style]}"
    text = (
        "🎛️ CÀI ĐẶT BOT EDIT VIDEO\n\n"
        f"{preset_line}"
        f"• Kiểu dựng: {RM_NAMES.get(rm, rm)}\n"
        f"• Nội dung: {style_line}\n"
        f"• Mẫu khung: {tpl_full} | Giọng: {voice_line}\n"
        f"{sp_line}"
        f"• Nâng cao: Phủ {OV_NAMES.get(ov, ov)} · {COL_NAMES.get(col, col)} · Đảo cảnh {reorder_line} · Cắt nhanh {fast_cut_line}\n"
        f"• Key Gemini: {_gemini_keys_summary()}"
    )
    keyboard = [
        [InlineKeyboardButton(f"🎯 Kiểu dựng: {RM_NAMES.get(rm, rm)}", callback_data="vid:sub:rm")],
        [
            InlineKeyboardButton(style_btn, callback_data="vid:sub:style"),
            InlineKeyboardButton(f"🧩 Khung: {tpl_short}", callback_data="vid:sub:tpl"),
        ],
    ]
    if sp_info:
        keyboard.append([InlineKeyboardButton("🗑 Xóa thông tin SP đang lưu", callback_data="vid:clear_sp")])
    keyboard.extend([
        [
            InlineKeyboardButton(f"🎙️ Giọng: {voice_btn_val}", callback_data="vid:sub:voice"),
            InlineKeyboardButton(preset_btn, callback_data="vid:sub:presets"),
        ],
        [InlineKeyboardButton("⚙️ Cài đặt nâng cao", callback_data="vid:sub:adv")],
    ])
    return text, InlineKeyboardMarkup(keyboard)
