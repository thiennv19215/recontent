#!/usr/bin/env python3
"""Telegram Bot for automated & manual Hook 3.2s + Commentary video editing on VPS 3."""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardRemove,
    Update,
)
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from drive_uploader import upload_to_drive
from video_analyzer import analyze_video, analyze_videos, load_dotenv

ROOT = Path(__file__).resolve().parent.parent
PYTHON_BIN = str(ROOT / ".venv" / "bin" / "python")
if not Path(PYTHON_BIN).exists():
    PYTHON_BIN = sys.executable

MANUAL_STAGING_DIR = Path("/tmp/editbancontent_manual")
MANUAL_STAGING_DIR.mkdir(parents=True, exist_ok=True)

USER_PREFS_FILE = Path(__file__).resolve().parent / "user_prefs.json"


def _load_prefs() -> dict[int, dict[str, str]]:
    if not USER_PREFS_FILE.exists():
        return {}
    try:
        raw = json.loads(USER_PREFS_FILE.read_text(encoding="utf-8"))
        return {int(k): v for k, v in raw.items() if isinstance(v, dict)}
    except Exception:
        return {}


def _save_prefs() -> None:
    try:
        USER_PREFS_FILE.write_text(
            json.dumps({str(k): v for k, v in USER_PREFS.items()}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def _cleanup_stale_files() -> None:
    """Remove leftover output_videos > 24h and staging files > 6h to prevent disk bloat."""
    now = time.time()
    out_root = ROOT / "output_videos"
    if out_root.exists():
        for day_dir in out_root.iterdir():
            if not day_dir.is_dir():
                continue
            for item in day_dir.iterdir():
                try:
                    if now - item.stat().st_mtime > 86400:
                        shutil.rmtree(item, ignore_errors=True)
                except Exception:
                    pass
            try:
                if not any(day_dir.iterdir()):
                    day_dir.rmdir()
            except Exception:
                pass
    if MANUAL_STAGING_DIR.exists():
        for f in MANUAL_STAGING_DIR.iterdir():
            try:
                if f.is_file() and (now - f.stat().st_mtime > 21600):
                    f.unlink(missing_ok=True)
            except Exception:
                pass


USER_PREFS: dict[int, dict[str, str]] = _load_prefs()
MANUAL_SESSIONS: dict[int, dict] = {}
REVIEW_SESSIONS: dict[int, dict] = {}
# Videos waiting for the user to either skip or type product info before AI analysis
PENDING_SP: dict[int, dict] = {}
SP_PROMPT_TIMEOUT = 180  # seconds before auto-skip
PROCESS_LOCK = asyncio.Lock()
ANALYSIS_LOCK = asyncio.Lock()
QUEUED_COUNT = 0
TASK_SEQ = 0
ACTIVE_TASKS = 0


def _claim_task_ticket() -> tuple[int, int]:
    global TASK_SEQ, ACTIVE_TASKS
    TASK_SEQ += 1
    ahead = ACTIVE_TASKS
    ACTIVE_TASKS += 1
    return TASK_SEQ, ahead


def _release_task_ticket() -> None:
    global ACTIVE_TASKS
    ACTIVE_TASKS = max(0, ACTIVE_TASKS - 1)


def _allowed_users() -> set[int]:
    raw = os.getenv("ALLOWED_USER_IDS", "").strip()
    if not raw:
        return set()
    return {int(x.strip()) for x in raw.split(",") if x.strip().isdigit()}


def _is_authorized(user_id: int | None) -> bool:
    allowed = _allowed_users()
    return not allowed or (user_id is not None and user_id in allowed)


def _get_prefs(user_id: int) -> dict[str, str]:
    return USER_PREFS.setdefault(user_id, {
        "workflow": "auto",        # auto | manual
        "commentary_mode": "review5", # hook | review5 | rewrite
        "run_mode": "ai_review",   # hook_auto | ai_review | ai_rewrite | manual | color_only
        "template": os.getenv("DEFAULT_TEMPLATE", "mau_1_xanh"),
        "color_preset": os.getenv("DEFAULT_COLOR_PRESET", "dark_matte"),
        "voice": os.getenv("DEFAULT_VOICE", "the_anh_28"),
        "overlay_mode": os.getenv("DEFAULT_OVERLAY_MODE", "full"),
        "mute_orig": os.getenv("DEFAULT_MUTE_ORIG", "true").strip().lower() in {"1", "true", "yes"},
        "flip_mode": os.getenv("DEFAULT_FLIP_MODE", "off"),
        "transition": os.getenv("DEFAULT_TRANSITION", "zoomin"),
        "pending_hook": "",
        "product_info": "",
    })


def _mark(active: bool, label: str) -> str:
    return f"✅ {label}" if active else label


def _build_video_card_text(prefs: dict[str, str]) -> tuple[str, InlineKeyboardMarkup]:
    ov_label = {"hook_3s": "Tin tức (3.2s)", "full": "Thương mại (Full)", "off": "Không phủ"}.get(prefs["overlay_mode"], "")
    col_label = {
        "natural_warm": "Tự nhiên",
        "dark_matte": "Đen mờ",
        "warm_gold": "Vàng ấm",
        "cool_shift": "Xanh mát",
    }.get(prefs["color_preset"], prefs["color_preset"])
    flip_label = {"off": "Giữ góc", "hflip": "Lật ngang", "split_flip": "Lật 4s"}.get(prefs.get("flip_mode", "off"), "Giữ góc")
    trans_label = {"smoothleft": "Trượt 3s", "fade": "Mờ 3s", "zoomin": "Phóng 3s", "none": "Cắt thẳng"}.get(prefs.get("transition", "smoothleft"), "Trượt 3s")

    text = (
        "Đã nhận video! Bấm chọn 1 kiểu bên dưới để chạy ngay:\n"
        f"({col_label} | {ov_label} | {flip_label} | {trans_label})"
    )
    keyboard = [
        [InlineKeyboardButton("1. Hook 3s tự động", callback_data="vid:hook_auto")],
        [InlineKeyboardButton("2. AI Review 5 nhịp (duyệt trước)", callback_data="vid:ai_review")],
        [InlineKeyboardButton("3. Viết lại nhẹ theo thoại gốc (duyệt)", callback_data="vid:ai_rewrite")],
        [InlineKeyboardButton("4. Tự nhập Tiêu đề / Giọng riêng", callback_data="vid:manual")],
        [InlineKeyboardButton("5. Chỉ đổi màu (Không phủ)", callback_data="vid:color_only")],
        [
            InlineKeyboardButton("⚙️ Cài đặt (Màu / Phủ / Tiếng)", callback_data="vid:settings"),
            InlineKeyboardButton("Hủy", callback_data="man:cancel"),
        ],
    ]
    return text, InlineKeyboardMarkup(keyboard)


def _list_templates() -> list[tuple[str, str]]:
    """Return sorted [(template_id, display_name), ...] for every template in assets/templates/."""
    tpl_root = ROOT / "assets" / "templates"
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
        items.append(("mau_1_xanh", "Mẫu 1 - Màu Xanh Bản Đồ"))
    return items


def _build_video_settings_card(prefs: dict[str, str], submenu: str = "") -> tuple[str, InlineKeyboardMarkup]:
    rm = prefs.get("run_mode", "ask")
    ov = prefs["overlay_mode"]
    col = prefs["color_preset"]
    flip = prefs.get("flip_mode", "off")
    trans = prefs.get("transition", "zoomin")
    tpl = prefs.get("template", "mau_1_xanh")
    tpl_items = _list_templates()
    tpl_names = dict(tpl_items)

    def _p(cond: bool, label: str) -> str:
        return f"✓ {label}" if cond else label

    rm_names = {
        "ai_review": "🤖 AI Review bán hàng",
        "ai_rewrite": "📝 Viết lại thoại gốc",
        "hook_auto": "⚡ Chỉ Hook 3s đầu",
        "manual": "🎤 Tự nhập / Gửi audio",
        "color_only": "🎨 Chỉ đổi màu reup",
    }
    col_names = {
        "dark_matte": "Đen mờ (Mặc định)",
        "natural_warm": "Tự nhiên",
        "warm_gold": "Vàng ấm",
        "cool_shift": "Xanh mát",
    }
    ov_names = {
        "full": "Thương mại (Full)",
        "hook_3s": "Tin tức (3.2s)",
        "off": "Không phủ",
    }
    flip_names = {
        "off": "Giữ góc",
        "hflip": "Lật ngang",
        "split_flip": "Lật 4s luân phiên",
    }
    trans_names = {
        "zoomin": "Zoom In (Khuyên dùng)",
        "fade": "Mờ dần",
        "none": "Cắt thẳng",
        "smoothleft": "Trượt ngang",
    }

    if submenu == "rm":
        text = (
            "🎯 CHỌN KIỂU LÀM VIDEO MẶC ĐỊNH\n"
            "(Chọn xong, lần sau chỉ cần gửi video là bot tự chạy luôn)\n\n"
            "• AI Review bán hàng: AI tự xem video, cắt cảnh nhanh & viết lời bình.\n"
            "• Viết lại thoại gốc: Giữ ý thoại gốc, đổi nhẹ câu chữ tránh trùng.\n"
            "• Tự nhập / Gửi audio: Dùng tiêu đề hoặc file thu âm của riêng bạn."
        )
        keyboard = [
            [InlineKeyboardButton(_p(rm == "ai_review", "🤖 AI Review bán hàng (Khuyên dùng)"), callback_data="vid:set_rm:ai_review")],
            [
                InlineKeyboardButton(_p(rm == "ai_rewrite", "📝 Viết lại thoại gốc"), callback_data="vid:set_rm:ai_rewrite"),
                InlineKeyboardButton(_p(rm == "hook_auto", "⚡ Chỉ Hook 3s đầu"), callback_data="vid:set_rm:hook_auto"),
            ],
            [
                InlineKeyboardButton(_p(rm == "manual", "🎤 Tự nhập / Gửi audio"), callback_data="vid:set_rm:manual"),
                InlineKeyboardButton(_p(rm == "color_only", "🎨 Chỉ đổi màu reup"), callback_data="vid:set_rm:color_only"),
            ],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "col":
        text = (
            "🎨 CHỌN TÔNG MÀU LỌC VIDEO\n"
            "• Đen mờ: Tối lì sang trọng, lách màu tốt (Khuyên dùng).\n"
            "• Tự nhiên / Vàng ấm / Xanh mát: Tùy chỉnh theo sản phẩm."
        )
        keyboard = [
            [
                InlineKeyboardButton(_p(col == "dark_matte", "Đen mờ (Mặc định)"), callback_data="vid:set_col:dark_matte"),
                InlineKeyboardButton(_p(col == "natural_warm", "Tự nhiên"), callback_data="vid:set_col:natural_warm"),
            ],
            [
                InlineKeyboardButton(_p(col == "warm_gold", "Vàng ấm"), callback_data="vid:set_col:warm_gold"),
                InlineKeyboardButton(_p(col == "cool_shift", "Xanh mát"), callback_data="vid:set_col:cool_shift"),
            ],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "ov":
        text = (
            "🖼 CHỌN KIỂU KHUNG PHỦ (OVERLAY)\n"
            "• Thương mại (Full): Hiện thẻ suốt video — hợp video bán hàng.\n"
            "• Tin tức (3.2s): Chỉ hiện 3.2s đầu rồi ẩn — hợp video tin tức/kể chuyện."
        )
        keyboard = [
            [
                InlineKeyboardButton(_p(ov == "full", "Thương mại (Full)"), callback_data="vid:set_ov:full"),
                InlineKeyboardButton(_p(ov == "hook_3s", "Tin tức (3.2s)"), callback_data="vid:set_ov:hook_3s"),
            ],
            [InlineKeyboardButton(_p(ov == "off", "Không phủ (Video sạch)"), callback_data="vid:set_ov:off")],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "flip":
        text = (
            "🔄 CHỌN ĐỔI GÓC QUAY (LÁCH BẢN QUYỀN)\n"
            "• Giữ góc: Giữ nguyên chiều gốc (chọn nếu sản phẩm có chữ).\n"
            "• Lật ngang / Lật 4s: Đảo góc trái-phải giúp lách trùng lặp."
        )
        keyboard = [
            [
                InlineKeyboardButton(_p(flip == "off", "Giữ góc"), callback_data="vid:set_flip:off"),
                InlineKeyboardButton(_p(flip == "hflip", "Lật ngang"), callback_data="vid:set_flip:hflip"),
            ],
            [InlineKeyboardButton(_p(flip == "split_flip", "Lật 4s luân phiên"), callback_data="vid:set_flip:split_flip")],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "trans":
        text = (
            "✨ CHỌN CHUYỂN CẢNH TẠI MỐC 3.2S\n"
            "• Zoom In: Phóng nhẹ hút mắt (Khuyên dùng).\n"
            "• Mờ dần / Cắt thẳng: Nhẹ nhàng, tự nhiên."
        )
        keyboard = [
            [InlineKeyboardButton(_p(trans == "zoomin", "Zoom In (Khuyên dùng)"), callback_data="vid:set_trans:zoomin")],
            [
                InlineKeyboardButton(_p(trans == "fade", "Mờ dần"), callback_data="vid:set_trans:fade"),
                InlineKeyboardButton(_p(trans == "none", "Cắt thẳng"), callback_data="vid:set_trans:none"),
            ],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "tpl":
        text = (
            "🧩 CHỌN MẪU BANNER & THẺ CHỮ\n\n"
            f"Đang dùng: {tpl_names.get(tpl, tpl)}\n"
            "Bấm vào mẫu bên dưới để đổi (tự động nhận mọi mẫu trong assets/templates/):"
        )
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
            text = (
                "📦 THÔNG TIN SẢN PHẨM ĐANG LƯU\n\n"
                f"{preview}\n\n"
                "• Bot sẽ tự động đưa mô tả này cho AI cho mọi video/album bạn gửi tiếp theo để AI nói đúng sản phẩm, không đoán sai.\n"
                "• Để đổi sản phẩm khác: gửi tin nhắn `sp: <mô tả mới>` hoặc `/sp <mô tả mới>`.\n"
                "• Để tắt: bấm nút Xóa bên dưới."
            )
            keyboard = [
                [InlineKeyboardButton("🗑 Xóa thông tin sản phẩm", callback_data="vid:clear_sp")],
                [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
            ]
        else:
            text = (
                "📦 CHƯA CÓ THÔNG TIN SẢN PHẨM\n\n"
                "Bạn có thể gửi mô tả sản phẩm (copy từ Shopee / TikTok Shop đều được) để AI nói chuẩn 100%, không đoán sai theo hình:\n\n"
                "• Cách 1: Nhắn trực tiếp `sp: <tên + mô tả sản phẩm>` (hoặc `/sp <mô tả>`)\n"
                "• Cách 2: Gõ mô tả ngắn ngay vào phần Caption khi gửi video.\n\n"
                "Ví dụ:\n"
                "`sp: Đèn hoa sen LED đặt bàn thờ, dùng pin AAA gọn nhẹ, ánh sáng vàng ấm, không tỏa nhiệt, an toàn thắp cả ngày.`"
            )
            keyboard = [[InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")]]
        return text, InlineKeyboardMarkup(keyboard)

    tpl_short = tpl_names.get(tpl, tpl)
    if len(tpl_short) > 28:
        tpl_short = tpl_short[:26] + "…"
    sp_line = (
        f"• Thông tin SP: ✅ {sp_info[:42]}{'…' if len(sp_info) > 42 else ''}\n"
        if sp_info
        else "• Thông tin SP: (Chưa nhập — AI tự nhìn video)\n"
    )
    sp_btn_label = "📦 Thông tin SP: Đang bật ✅" if sp_info else "📦 Nhập thông tin SP"
    text = (
        "🎛️ BẢNG ĐIỀU KHIỂN BOT EDIT VIDEO\n\n"
        f"• Kiểu làm: {rm_names.get(rm, rm)}\n"
        f"• Mẫu khung: {tpl_names.get(tpl, tpl)}\n"
        f"{sp_line}"
        f"• Khung phủ: {ov_names.get(ov, ov)}\n"
        f"• Màu lọc: {col_names.get(col, col)}\n"
        f"• Góc quay: {flip_names.get(flip, flip)} | Chuyển 3s: {trans_names.get(trans, trans)}\n\n"
        "👉 Cách dùng: Gửi thẳng 1 video hoặc Album 2+ video vào đây, bot sẽ tự làm theo cấu hình trên!"
    )
    keyboard = [
        [InlineKeyboardButton(f"🎯 Kiểu làm: {rm_names.get(rm, rm)}", callback_data="vid:sub:rm")],
        [InlineKeyboardButton(f"🧩 Mẫu khung: {tpl_short}", callback_data="vid:sub:tpl")],
        [InlineKeyboardButton(sp_btn_label, callback_data="vid:sub:sp")],
        [
            InlineKeyboardButton(f"🖼 {ov_names.get(ov, ov)}", callback_data="vid:sub:ov"),
            InlineKeyboardButton(f"🎨 {col_names.get(col, col)}", callback_data="vid:sub:col"),
        ],
        [
            InlineKeyboardButton(f"🔄 {flip_names.get(flip, flip)}", callback_data="vid:sub:flip"),
            InlineKeyboardButton(f"✨ {trans_names.get(trans, trans)}", callback_data="vid:sub:trans"),
        ],
        [
            InlineKeyboardButton("📖 Hướng dẫn nhanh", callback_data="act:help"),
            InlineKeyboardButton("♻️ Mặc định", callback_data="act:reset"),
        ],
    ]
    return text, InlineKeyboardMarkup(keyboard)
def _active_preset_key(prefs: dict[str, str]) -> str:
    wf = prefs["workflow"]
    cm = prefs["commentary_mode"]
    ov = prefs["overlay_mode"]
    if ov == "off" and cm == "hook":
        return "color_only"
    if cm == "voice":
        return "my_voice"
    if cm == "review5":
        return "ai_review"
    if wf == "auto" and cm == "hook" and ov == "hook_3s":
        return "hook_auto"
    return "custom"


def _build_main_menu(prefs: dict[str, str]) -> tuple[str, InlineKeyboardMarkup]:
    active = _active_preset_key(prefs)
    ov_label = {"hook_3s": "Tin tức (3.2s)", "full": "Thương mại (Full)", "off": "Tắt phủ"}.get(prefs["overlay_mode"], "")
    col_label = {
        "natural_warm": "Tự nhiên",
        "dark_matte": "Đen mờ",
        "warm_gold": "Vàng ấm",
        "cool_shift": "Xanh mát",
    }.get(prefs["color_preset"], prefs["color_preset"])
    mute_label = "Tắt" if prefs.get("mute_orig") else "Bật"
    wf_label = "Thủ công" if prefs["workflow"] == "manual" else "Auto AI"

    cur_desc = {
        "hook_auto": "Hook 3.2s Tự động (Thẻ Mẫu 1 + Giọng AI 3s)",
        "ai_review": "AI Review suốt clip (Viết lời bình + Duyệt trước)",
        "my_voice": "Ghép giọng riêng (Gửi video + Gửi file âm thanh)",
        "color_only": "Chỉ đổi màu reup (Không thẻ, không AI)",
        "custom": f"Tùy chỉnh ({wf_label} | {ov_label})",
    }[active]

    text = (
        "CHỌN NHANH CHẾ ĐỘ LÀM VIDEO\n\n"
        f"• Đang bật: {cur_desc}\n"
        f"• Màu: {col_label} | Phủ: {ov_label} | Tiếng gốc: {mute_label}\n\n"
        "Bấm 1 trong 4 kiểu bên dưới rồi gửi video vào đây:"
    )

    def _p(key: str, label: str) -> str:
        return f"[Đang chọn] {label}" if active == key else label

    keyboard = [
        [InlineKeyboardButton(_p("hook_auto", "1. Hook 3s (Auto)"), callback_data="pre:hook_auto")],
        [InlineKeyboardButton(_p("ai_review", "2. AI Review suốt clip"), callback_data="pre:ai_review")],
        [InlineKeyboardButton(_p("my_voice", "3. Ghép giọng của tôi"), callback_data="pre:my_voice")],
        [InlineKeyboardButton(_p("color_only", "4. Chỉ đổi màu (Không phủ)"), callback_data="pre:color_only")],
        [
            InlineKeyboardButton("Tùy chỉnh chi tiết", callback_data="act:adv"),
            InlineKeyboardButton("Hướng dẫn", callback_data="act:help"),
        ],
    ]
    return text, InlineKeyboardMarkup(keyboard)


def _build_advanced_menu(prefs: dict[str, str]) -> tuple[str, InlineKeyboardMarkup]:
    wf_label = "Thủ công" if prefs["workflow"] == "manual" else "Auto AI"
    cm_label = {
        "hook": "Chỉ 3s",
        "full": "Bình hài",
        "review5": "Review 5 nhịp",
        "voice": "Gửi giọng",
    }.get(prefs["commentary_mode"], prefs["commentary_mode"])
    ov_label = {"hook_3s": "Tin tức (3.2s)", "full": "Thương mại (Full)", "off": "Tắt phủ"}.get(prefs["overlay_mode"], "")
    col_label = {
        "natural_warm": "Tự nhiên",
        "dark_matte": "Đen mờ",
        "warm_gold": "Vàng ấm",
        "cool_shift": "Xanh mát",
    }.get(prefs["color_preset"], "")
    mute_label = "Tắt" if prefs.get("mute_orig") else "Bật"

    text = (
        "TÙY CHỈNH CHI TIẾT\n\n"
        f"• Luồng: {wf_label} | Thoại: {cm_label}\n"
        f"• Phủ: {ov_label} | Màu: {col_label} | Tiếng gốc: {mute_label}\n\n"
        "Bấm từng mục để xoay vòng tùy chọn:"
    )
    keyboard = [
        [
            InlineKeyboardButton(f"Luồng: {wf_label}", callback_data="cyc:wf"),
            InlineKeyboardButton(f"Thoại: {cm_label}", callback_data="cyc:cm"),
        ],
        [
            InlineKeyboardButton(f"Phủ: {ov_label}", callback_data="cyc:ov"),
            InlineKeyboardButton(f"Màu: {col_label}", callback_data="cyc:col"),
        ],
        [
            InlineKeyboardButton(f"Tiếng gốc: {mute_label}", callback_data="cyc:mute"),
            InlineKeyboardButton("Reset", callback_data="act:reset"),
        ],
        [
            InlineKeyboardButton("<< Quay lại Menu chính", callback_data="act:back_main"),
        ],
    ]
    return text, InlineKeyboardMarkup(keyboard)


def _clear_manual_session(user_id: int) -> None:
    sess = MANUAL_SESSIONS.pop(user_id, None)
    if sess and sess.get("video_path"):
        Path(sess["video_path"]).unlink(missing_ok=True)


def _clear_review_session(user_id: int) -> None:
    sess = REVIEW_SESSIONS.pop(user_id, None)
    if sess and sess.get("video_path"):
        Path(sess["video_path"]).unlink(missing_ok=True)


def _parse_caption_or_hook(caption: str, pending_hook: str) -> tuple[str, str, float | None]:
    text = caption.strip() or pending_hook.strip()
    if not text:
        return "", "", None

    m_manual = re.match(r"^(\d+(?:\.\d+)?)\s*\|\s*(.+)$", text, flags=re.DOTALL)
    if m_manual:
        return "", m_manual.group(2).strip(), float(m_manual.group(1))

    m_prefix = re.match(r"^(?:hook|tieude)\s*:\s*(.+)$", text, flags=re.IGNORECASE | re.DOTALL)
    if m_prefix:
        return "", m_prefix.group(1).strip(), None

    if ("{" in text and "}" in text) or pending_hook.strip():
        return "", text, None

    return text, "", None


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    await update.message.reply_text(
        "🎬 *Hướng dẫn dùng Bot Edit Bán Content*\n\n"
        "1️⃣ Bấm /menu để chọn sẵn cấu hình (mặc định: *AI tự động review*, màu *Tối lì*, lớp phủ *Full suốt video*, chuyển cảnh *Zoom in*).\n"
        "2️⃣ *Gửi 1 video* hoặc *gửi Album 2+ video cùng lúc*:\n"
        "   • Nếu gửi **1 video**: AI tự cắt đoạn thừa, chọn Hook cao trào 3.2s, lồng thoại nối liền mạch & xuất thành phẩm.\n"
        "   • Nếu gửi **Album 2+ video**: AI xem tất cả các video, lọc những đoạn đắt giá nhất từ mỗi clip để cắt ghép thành 1 video thống nhất!\n"
        "3️⃣ *Mẹo gửi kèm thông tin / kịch bản:*\n"
        "   • Gửi video xong bot sẽ hỏi: *📝 Nhập thông tin sản phẩm* hoặc *⏭️ Bỏ qua* — nhắn mô tả sản phẩm để AI nói đúng, không đoán sai theo hình.\n"
        "   • Làm nhiều video cùng 1 sản phẩm: nhắn `sp: <mô tả>` 1 lần để bot nhớ và không hỏi lại (`/sp off` để xóa).\n"
        "   • Ghi `{từ nhấn}` để tự đặt tiêu đề thẻ (vd: `Bỏ ngay cuộn màng bọc {rối tung}`).\n"
        "   • Ghi `10.8 | Tiêu đề {...}` để chọn giây Hook + tiêu đề.\n"
        "   • Ghi `thoại: <nội dung>` để bot đọc **nguyên văn 100%** kịch bản của bạn.\n"
        "   • Hoặc gửi video ở chế độ *4. Tự nhập / Giọng riêng* rồi gửi tiếp file audio/voice note.\n"
        "4️⃣ *Đầu ra:* Tự động xuất cả video `.mp4` và file âm thanh `_audio.mp3` lên Google Drive (hoặc gửi trực tiếp qua Telegram).\n\n"
        "Lệnh nhanh: /menu | /huongdan | /mode full | /preset dark_matte",
        parse_mode="Markdown",
        reply_markup=ReplyKeyboardRemove(),
    )


async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    prefs = _get_prefs(update.effective_user.id)
    text, markup = _build_video_settings_card(prefs)
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_myid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id if update.effective_user else None
    if uid is not None:
        await update.message.reply_text(f"Telegram User ID của bạn là: {uid}")


async def cmd_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    val = (context.args[0] if context.args else "").strip().lower()
    mapping = {
        "3s": "hook_3s", "hook_3s": "hook_3s", "hook": "hook_3s", "tintuc": "hook_3s", "tin_tuc": "hook_3s",
        "full": "full", "all": "full", "thuongmai": "full", "thuong_mai": "full",
        "off": "off", "tat": "off",
    }
    if val not in mapping:
        await update.message.reply_text("Chọn: /mode tintuc (3.2s) | /mode thuongmai (Full) | /mode off")
        return
    _get_prefs(update.effective_user.id)["overlay_mode"] = mapping[val]
    text, markup = _build_main_menu(_get_prefs(update.effective_user.id))
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_hook(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    raw = " ".join(context.args).strip() if context.args else ""
    prefs = _get_prefs(update.effective_user.id)
    if not raw or raw.lower() == "auto":
        prefs["pending_hook"] = ""
        await update.message.reply_text("Đã chuyển về chế độ AI tự viết tiêu đề Hook.")
        return
    prefs["pending_hook"] = raw
    await update.message.reply_text(f"Đã lưu tiêu đề Hook cho video tiếp theo:\n{raw}")


async def cmd_preset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    val = (context.args[0] if context.args else "").strip()
    if val not in {"natural_warm", "dark_matte", "fresh_day", "warm_gold", "amber_film", "cool_shift"}:
        await update.message.reply_text("Chọn 1 trong: natural_warm, dark_matte, fresh_day, warm_gold, amber_film, cool_shift")
        return
    _get_prefs(update.effective_user.id)["color_preset"] = val
    text, markup = _build_main_menu(_get_prefs(update.effective_user.id))
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_template(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    val = (context.args[0] if context.args else "").strip()
    if not val or not (ROOT / "assets" / "templates" / val / "config.json").exists():
        await update.message.reply_text("Không tìm thấy template trong assets/templates/")
        return
    _get_prefs(update.effective_user.id)["template"] = val
    await update.message.reply_text(f"Đã đổi template thành: {val}")


async def cmd_sp(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    prefs = _get_prefs(update.effective_user.id)
    full_text = (update.message.text or "").strip()
    m = re.match(r"^/sp(?:@\S+)?\s*(.*)$", full_text, flags=re.IGNORECASE | re.DOTALL)
    raw = m.group(1).strip() if m else ""
    if not raw:
        t, mk = _build_video_settings_card(prefs, submenu="sp")
        await update.message.reply_text(t, reply_markup=mk)
        return
    if raw.lower() in {"off", "xoa", "xóa", "clear", "none", "0"}:
        prefs["product_info"] = ""
        _save_prefs()
        await update.message.reply_text("🗑 Đã xóa thông tin sản phẩm đang lưu. AI sẽ tự quan sát video như bình thường.")
        return
    prefs["product_info"] = raw[:3500]
    _save_prefs()
    mk = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🗑 Xóa thông tin SP", callback_data="vid:clear_sp"),
            InlineKeyboardButton("🎛️ Mở Menu", callback_data="vid:settings"),
        ]
    ])
    preview = prefs["product_info"][:300] + ("…" if len(prefs["product_info"]) > 300 else "")
    await update.message.reply_text(
        f"✅ Đã lưu thông tin sản phẩm cho các video tiếp theo:\n\n{preview}\n\n"
        "👉 Giờ bạn chỉ cần gửi 1 video hoặc Album 2+ video, AI sẽ bám chuẩn mô tả này!",
        reply_markup=mk,
    )


def _probe_seconds(path: Path) -> float:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, timeout=20,
        ).stdout.strip()
        return float(out) if out else 0.0
    except Exception:
        return 0.0


def _estimate_render_timeout(src_path: Path, plan: dict) -> float:
    """Render takes ~9-10x real time on VPS 3; scale the timeout with the source length."""
    total = _probe_seconds(src_path) + sum(_probe_seconds(Path(p)) for p in (plan.get("extra_paths") or []))
    return float(max(300, min(1800, int(15 * total + 120))))


def _render_from_plan_sync(
    src_path: Path,
    plan: dict,
    prefs: dict[str, str],
    progress_cb=None,
    render_timeout: float = 600.0,
) -> tuple[Path, Path, dict | None]:
    out_root = ROOT / "output_videos"
    cmd = [
        PYTHON_BIN,
        "-u",
        str(ROOT / "auto_hook_editor.py"),
        "-i", str(src_path),
        "-o", str(out_root),
        "--name", plan.get("title_slug", "video_auto"),
        "--hook-start", str(plan.get("hook_start", 0.0)),
        "--main-start", str(plan.get("main_start", 0.0)),
        "--main-end", str(plan.get("main_end", 0.0)),
        "--hook-text", plan.get("hook_text", ""),
        "--voice-text", plan.get("voice_text", ""),
        "--voice", prefs["voice"],
        "--template", prefs["template"],
        "--color-preset", prefs["color_preset"],
        "--overlay-mode", prefs["overlay_mode"],
        "--flip-mode", prefs.get("flip_mode", "off"),
        "--transition", prefs.get("transition", "zoomin"),
    ]
    if plan.get("extra_paths"):
        cmd.append("--extra-inputs")
        cmd.extend(str(p) for p in plan["extra_paths"])
    if plan.get("hook_video_index") is not None:
        cmd.extend(["--hook-video-index", str(plan["hook_video_index"])])
    if plan.get("segments"):
        cmd.extend(["--segments-json", json.dumps(plan["segments"], ensure_ascii=False)])
    if plan.get("cut_points"):
        cmd.extend(["--cut-points", ",".join(str(x) for x in plan["cut_points"])])
    if plan.get("commentary"):
        cmd.extend(["--commentary", plan["commentary"], "--remix"])
    if plan.get("commentary_audio"):
        cmd.extend(["--commentary-audio", plan["commentary_audio"], "--remix"])
    if plan.get("skip_hook_voice"):
        cmd.append("--skip-hook-voice")
    if prefs.get("mute_orig"):
        cmd.append("--mute-original")

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    out_lines: list[str] = []
    timed_out = {"v": False}

    def _kill_on_timeout() -> None:
        timed_out["v"] = True
        try:
            proc.kill()
        except Exception:
            pass

    watchdog = threading.Timer(render_timeout, _kill_on_timeout)
    watchdog.daemon = True
    watchdog.start()
    try:
        if proc.stdout:
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                out_lines.append(line)
                if line.startswith("[PROGRESS] ") and progress_cb is not None:
                    progress_cb(line.replace("[PROGRESS] ", "", 1).strip())
        rc = proc.wait()
    finally:
        watchdog.cancel()
    if timed_out["v"]:
        raise RuntimeError(f"Render quá thời gian ({int(render_timeout)}s), đã tự động hủy để không treo hàng chờ.")
    if rc != 0:
        tail = "\n".join(out_lines[-20:])
        raise RuntimeError(f"Render error:\n{tail[-800:]}")

    mp4_path = None
    audio_path = None
    thumb_path = None
    for line in out_lines:
        if line.startswith("[DONE] "):
            mp4_path = Path(line.replace("[DONE] ", "", 1).strip())
        elif line.startswith("[AUDIO] "):
            audio_path = Path(line.replace("[AUDIO] ", "", 1).strip())
        elif line.startswith("[THUMB] "):
            thumb_path = Path(line.replace("[THUMB] ", "", 1).strip())
    if not mp4_path or not mp4_path.exists():
        raise RuntimeError("Render finished but output mp4 not found.")

    drive_info = None
    folder_id = os.getenv("GDRIVE_FOLDER_ID", "").strip()
    if folder_id:
        if progress_cb is not None:
            progress_cb("Đang tải video & audio lên Google Drive...")
        public_link = os.getenv("GDRIVE_PUBLIC_LINK", "true").strip().lower() in {"1", "true", "yes"}
        drive_info = upload_to_drive(mp4_path, folder_id, public_link=public_link)
        if audio_path and audio_path.exists():
            audio_drive = upload_to_drive(audio_path, folder_id, public_link=public_link)
            drive_info["audio_webViewLink"] = audio_drive.get("webViewLink", "")

    return mp4_path, audio_path, thumb_path, drive_info


async def _enqueue_render_plan(
    reply_target,
    user_id: int,
    src_path: Path,
    plan: dict,
    cleanup_src: bool = False,
    ticket: int | None = None,
    status_msg=None,
) -> None:
    global QUEUED_COUNT
    prefs = _get_prefs(user_id)

    QUEUED_COUNT += 1
    pos = QUEUED_COUNT
    if status_msg is not None:
        status = status_msg
        if PROCESS_LOCK.locked():
            waiting = max(1, pos - 1)
            try:
                await status.edit_text(f"⏳ Đang trong hàng chờ render (còn {waiting} video phía trước)...")
            except Exception:
                pass
        else:
            try:
                await status.edit_text("🎬 Đang chuẩn bị giọng đọc & bắt đầu render...")
            except Exception:
                pass
    elif PROCESS_LOCK.locked():
        waiting = max(1, pos - 1)
        status = await reply_target.reply_text(f"⏳ Đang trong hàng chờ render (còn {waiting} video phía trước)...")
    else:
        status = await reply_target.reply_text("🎬 Đang chuẩn bị giọng đọc & bắt đầu render...")

    loop = asyncio.get_running_loop()
    last_edit_ts = 0.0
    last_label = ""

    async def _safe_edit(txt: str) -> None:
        try:
            await status.edit_text(txt)
        except Exception:
            pass

    def _on_progress(label: str) -> None:
        nonlocal last_edit_ts, last_label
        now = time.monotonic()
        if label == last_label:
            return
        if now - last_edit_ts < 4.0 and "100%" not in label and "Drive" not in label:
            return
        last_edit_ts = now
        last_label = label
        asyncio.run_coroutine_threadsafe(_safe_edit(f"⏳ Đang render: {label}"), loop)

    try:
        async with PROCESS_LOCK:
            render_timeout = await asyncio.to_thread(_estimate_render_timeout, src_path, plan)
            mp4_path, audio_path, thumb_path, drive_info = await asyncio.wait_for(
                asyncio.to_thread(_render_from_plan_sync, src_path, plan, prefs, _on_progress, render_timeout),
                timeout=render_timeout + 300,
            )
            size_mb = mp4_path.stat().st_size / (1024 * 1024)
            caption = (
                f"Mode: {prefs['overlay_mode']} | Hook: {plan.get('hook_start', 0)}s | "
                f"Trim: {plan.get('main_start', 0)}-{plan.get('main_end', 0)}s | {prefs['color_preset']} | {size_mb:.1f}MB\n"
                f"Tiêu đề: {plan.get('hook_text', '')}"
            )
            if plan.get("commentary"):
                caption += f"\n🎙️ Thoại: {plan['commentary'][:250]}..."
            menu_markup = InlineKeyboardMarkup([[InlineKeyboardButton("🎛️ Đổi chế độ (/menu)", callback_data="act:menu")]])
            if drive_info:
                caption += f"\n\n🎬 Video Drive:\n{drive_info['webViewLink']}"
                if drive_info.get("audio_webViewLink"):
                    caption += f"\n🎵 Audio Drive:\n{drive_info['audio_webViewLink']}"
                if thumb_path and thumb_path.exists():
                    with thumb_path.open("rb") as tf:
                        await reply_target.reply_photo(photo=tf, caption=caption[:1024], reply_markup=menu_markup)
                else:
                    await reply_target.reply_text(caption, reply_markup=menu_markup)
            else:
                if size_mb > 48.0:
                    await status.edit_text(f"File {size_mb:.1f}MB vượt 48MB, đang nén nhẹ để gửi Telegram...")
                    slim_mp4 = mp4_path.with_name(f"{mp4_path.stem}_tg.mp4")
                    cmp_res = await asyncio.to_thread(
                        subprocess.run,
                        [
                            "ffmpeg", "-y", "-threads", "2", "-i", str(mp4_path),
                            "-c:v", "libx264", "-crf", "26", "-preset", "veryfast",
                            "-maxrate", "3500k", "-bufsize", "7000k",
                            "-c:a", "aac", "-b:a", "128k", str(slim_mp4),
                        ],
                        capture_output=True, text=True, check=False,
                    )
                    if cmp_res.returncode == 0 and slim_mp4.exists():
                        mp4_path = slim_mp4
                        size_mb = mp4_path.stat().st_size / (1024 * 1024)
                await status.edit_text(f"Đã dựng xong ({size_mb:.1f}MB)! Đang gửi video & audio lên Telegram...")
                if thumb_path and thumb_path.exists():
                    with thumb_path.open("rb") as tf:
                        await reply_target.reply_photo(photo=tf)
                with mp4_path.open("rb") as vf:
                    await reply_target.reply_video(video=vf, caption=caption[:1024], supports_streaming=True, reply_markup=menu_markup)
                if audio_path and audio_path.exists():
                    with audio_path.open("rb") as af:
                        await reply_target.reply_audio(audio=af, title=audio_path.stem)

            shutil.rmtree(mp4_path.parent, ignore_errors=True)
            _cleanup_stale_files()
            await status.delete()
    except asyncio.TimeoutError:
        await status.edit_text("❌ Lỗi: Render hoặc tải lên Google Drive quá thời gian, đã hủy để không treo hàng chờ. Gửi lại video giúp mình nhé.")
    except Exception as exc:
        import traceback
        traceback.print_exc()
        await status.edit_text(f"❌ Lỗi render: {str(exc)[-900:] or type(exc).__name__}")
    finally:
        QUEUED_COUNT = max(0, QUEUED_COUNT - 1)
        if cleanup_src:
            src_path.unlink(missing_ok=True)
            for ep in (plan.get("extra_paths") or []):
                Path(ep).unlink(missing_ok=True)
        if plan.get("commentary_audio"):
            Path(plan["commentary_audio"]).unlink(missing_ok=True)


async def _send_review_prompt(reply_target, user_id: int, src_path: Path, plan: dict) -> None:
    _clear_review_session(user_id)
    REVIEW_SESSIONS[user_id] = {
        "video_path": str(src_path),
        "plan": plan,
        "editing": False,
    }
    markup = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Duyệt & Render ngay", callback_data="rev:approve"),
            InlineKeyboardButton("✏️ Sửa lời bình", callback_data="rev:edit"),
        ],
        [InlineKeyboardButton("❌ Hủy", callback_data="rev:cancel")],
    ])
    style_label = {
        "review5": "Review 5 nhịp tự nhiên",
        "rewrite": "Viết lại nhẹ theo thoại gốc",
    }.get(_get_prefs(user_id).get("commentary_mode", ""), "Bình luận tự nhiên")
    await reply_target.reply_text(
        f"🎙️ BẢN NHÁP LỜI BÌNH ({style_label})\n\n"
        f"• Hook: {plan['hook_start']}s\n"
        f"• Tiêu đề thẻ: {plan['hook_text']}\n\n"
        f"• Lời bình luận suốt clip:\n\"{plan['commentary']}\"\n\n"
        "Bấm ✅ Duyệt để dựng ngay, hoặc ✏️ Sửa lời bình:",
        reply_markup=markup,
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    user = query.from_user
    if not _is_authorized(user.id if user else None):
        await query.answer("Không có quyền.", show_alert=True)
        return

    await query.answer()
    data = query.data or ""
    prefs = _get_prefs(user.id)

    try:
        if data.startswith("sp:"):
            pend = PENDING_SP.get(user.id)
            if not pend:
                await query.edit_message_text("Video chờ đã hết hạn hoặc đã xử lý, bạn gửi lại video nhé.")
                return
            if data == "sp:enter":
                pend["waiting_text"] = True
                await query.edit_message_text(
                    "📝 Nhắn tên + mô tả sản phẩm vào đây (chất liệu, công dụng, dùng ở đâu...).\n"
                    "Có thể dán nguyên mô tả từ Shopee / TikTok Shop, bot tự lọc giá & từ cấm.",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton("⏭️ Thôi, bỏ qua", callback_data="sp:skip")],
                    ]),
                )
                return
            if data == "sp:skip":
                pend = _discard_pending_sp(user.id, delete_files=False)
                await query.edit_message_text("⏭️ Bỏ qua — AI tự xem video để viết.")
                await _run_ai_pipeline(pend["msg"], user.id, pend["paths"], pend["hint"], pend["custom_hook"], pend["manual_start"])
                return
        if data.startswith("pre:"):
            key = data.split(":", 1)[1]
            if key == "hook_auto":
                prefs.update({"workflow": "auto", "commentary_mode": "hook", "overlay_mode": "hook_3s"})
            elif key == "ai_review":
                prefs.update({"workflow": "auto", "commentary_mode": "review5", "overlay_mode": "hook_3s"})
            elif key == "my_voice":
                prefs.update({"workflow": "auto", "commentary_mode": "voice", "overlay_mode": "hook_3s"})
            elif key == "color_only":
                prefs.update({"workflow": "auto", "commentary_mode": "hook", "overlay_mode": "off"})
            text, markup = _build_main_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "act:adv":
            text, markup = _build_advanced_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "act:back_main":
            text, markup = _build_main_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "cyc:wf":
            prefs["workflow"] = "manual" if prefs["workflow"] == "auto" else "auto"
            text, markup = _build_advanced_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "cyc:cm":
            order = ["hook", "full", "review5", "voice"]
            cur = prefs["commentary_mode"]
            prefs["commentary_mode"] = order[(order.index(cur) + 1) % len(order)] if cur in order else "hook"
            text, markup = _build_advanced_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "cyc:ov":
            order = ["hook_3s", "full", "off"]
            cur = prefs["overlay_mode"]
            prefs["overlay_mode"] = order[(order.index(cur) + 1) % len(order)] if cur in order else "hook_3s"
            text, markup = _build_advanced_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "cyc:col":
            order = ["natural_warm", "dark_matte", "warm_gold", "cool_shift"]
            cur = prefs["color_preset"]
            prefs["color_preset"] = order[(order.index(cur) + 1) % len(order)] if cur in order else "natural_warm"
            text, markup = _build_advanced_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "cyc:mute":
            prefs["mute_orig"] = not prefs.get("mute_orig", False)
            text, markup = _build_advanced_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data.startswith("vid:"):
            action = data.split(":", 1)[1]
            sess = MANUAL_SESSIONS.get(user.id)
            if action == "settings":
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("sub:"):
                sub = action.split(":", 1)[1]
                t, m = _build_video_settings_card(prefs, submenu=sub)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "back":
                if sess:
                    t, m = _build_video_card_text(prefs)
                    await query.edit_message_text(t, reply_markup=m)
                else:
                    await query.edit_message_text("Đã lưu cài đặt mặc định! Giờ bạn chỉ cần gửi video vào đây.")
                return
            if action.startswith("set_rm:"):
                prefs["run_mode"] = action.split(":", 1)[1]
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_col:"):
                prefs["color_preset"] = action.split(":", 1)[1]
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_ov:"):
                prefs["overlay_mode"] = action.split(":", 1)[1]
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_flip:"):
                prefs["flip_mode"] = action.split(":", 1)[1]
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_trans:"):
                prefs["transition"] = action.split(":", 1)[1]
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_tpl:"):
                val = action.split(":", 1)[1]
                if (ROOT / "assets" / "templates" / val / "config.json").exists():
                    prefs["template"] = val
                    _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "clear_sp":
                prefs["product_info"] = ""
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_mute:"):
                prefs["mute_orig"] = action.split(":", 1)[1] == "1"
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return

            if not sess:
                await query.edit_message_text("Video chờ đã hết hạn, bạn gửi lại video nhé.")
                return

            src_path = Path(sess["video_path"])
            if action == "hook_auto":
                MANUAL_SESSIONS.pop(user.id, None)
                if prefs["overlay_mode"] == "off":
                    prefs["overlay_mode"] = "hook_3s"
                await query.edit_message_text("Đang phân tích & dựng Hook 3s tự động...")
                plan = await asyncio.to_thread(analyze_video, src_path, sess.get("hint", ""), "", False)
                await _enqueue_render_plan(query.message, user.id, src_path, plan, cleanup_src=True)
            elif action == "ai_review":
                MANUAL_SESSIONS.pop(user.id, None)
                if prefs["overlay_mode"] == "off":
                    prefs["overlay_mode"] = "hook_3s"
                prefs["commentary_mode"] = "review5"
                await query.edit_message_text("AI đang xem video & viết kịch bản Review 5 nhịp để bạn duyệt...")
                plan = await asyncio.to_thread(analyze_video, src_path, sess.get("hint", ""), "", True, "review5")
                await _send_review_prompt(query.message, user.id, src_path, plan)
            elif action == "ai_rewrite":
                MANUAL_SESSIONS.pop(user.id, None)
                if prefs["overlay_mode"] == "off":
                    prefs["overlay_mode"] = "hook_3s"
                prefs["commentary_mode"] = "rewrite"
                await query.edit_message_text("AI đang nghe thoại gốc & viết lại nhẹ giữ nguyên cấu trúc để bạn duyệt...")
                plan = await asyncio.to_thread(analyze_video, src_path, sess.get("hint", ""), "", True, "rewrite")
                await _send_review_prompt(query.message, user.id, src_path, plan)
            elif action == "color_only":
                MANUAL_SESSIONS.pop(user.id, None)
                old_ov = prefs["overlay_mode"]
                prefs["overlay_mode"] = "off"
                await query.edit_message_text("Đang xử lý đổi màu reup (không phủ)...")
                plan = {
                    "hook_start": 0.0,
                    "main_start": 0.0,
                    "main_end": 0.0,
                    "hook_text": "(Chỉ đổi màu reup - không phủ)",
                    "voice_text": "",
                    "commentary": "",
                    "title_slug": "reup_color_only",
                }
                await _enqueue_render_plan(query.message, user.id, src_path, plan, cleanup_src=True)
                prefs["overlay_mode"] = old_ov
            elif action == "manual":
                sess["step"] = "wait_title"
                markup = InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("Để AI tự viết tiêu đề", callback_data="man:ai_title"),
                        InlineKeyboardButton("Hủy", callback_data="man:cancel"),
                    ]
                ])
                await query.edit_message_text(
                    "Bước 1: Nhắn tiêu đề Hook (đặt cụm nhấn màu xanh trong {...}, vd: Bé gái {ném búa} xuống ao).\n\n"
                    "Hoặc gõ nhanh: `10.8 | Tiêu đề {...}`",
                    reply_markup=markup,
                )
        elif data.startswith("wf:"):
            prefs["workflow"] = data.split(":", 1)[1]
            text, markup = _build_main_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data.startswith("cm:"):
            prefs["commentary_mode"] = data.split(":", 1)[1]
            text, markup = _build_main_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data.startswith("ov:"):
            prefs["overlay_mode"] = data.split(":", 1)[1]
            text, markup = _build_main_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data.startswith("col:"):
            prefs["color_preset"] = data.split(":", 1)[1]
            text, markup = _build_main_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "act:menu":
            text, markup = _build_main_menu(prefs)
            await query.message.reply_text(text, reply_markup=markup)
        elif data == "act:help":
            await query.message.reply_text(
                "Hướng dẫn nhanh @Reuo1bot:\n"
                "1) Bấm /menu chọn sẵn kiểu chạy (Hook 3s / AI Review / Viết lại thoại / Tự nhập / Chỉ đổi màu), sau đó cứ gửi video là tự chạy luôn.\n"
                "2) Nếu muốn mỗi video chọn lại từ đầu, chọn nút `Hỏi mỗi video` trong /menu.\n"
                "3) Gửi video kèm caption `Tiêu đề {nhấn màu}` hoặc `10.8 | Tiêu đề {nhấn màu}` để đặt tiêu đề nhanh."
            )
        elif data == "act:reset":
            _clear_manual_session(user.id)
            _clear_review_session(user.id)
            USER_PREFS.pop(user.id, None)
            _save_prefs()
            text, markup = _build_main_menu(_get_prefs(user.id))
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "man:cancel":
            _clear_manual_session(user.id)
            await query.edit_message_text("❌ Đã hủy phiên dựng thủ công.")
        elif data == "rev:cancel":
            _clear_review_session(user.id)
            await query.edit_message_text("❌ Đã hủy bản nháp bình luận.")
        elif data == "rev:edit":
            sess = REVIEW_SESSIONS.get(user.id)
            if not sess:
                await query.edit_message_text("Phiên duyệt đã hết hạn, hãy gửi lại video.")
                return
            sess["editing"] = True
            await query.edit_message_text(
                "✏️ Hãy nhắn lại nội dung lời bình luận mới của bạn vào đây (gửi xong bot sẽ dựng luôn):"
            )
        elif data == "rev:approve":
            sess = REVIEW_SESSIONS.pop(user.id, None)
            if not sess:
                await query.edit_message_text("Phiên duyệt đã hết hạn, hãy gửi lại video.")
                return
            await query.edit_message_text("✅ Đã duyệt! Đang đưa vào hàng đợi render...")
            await _enqueue_render_plan(query.message, user.id, Path(sess["video_path"]), sess["plan"], cleanup_src=True)
        elif data == "man:ai_title":
            sess = MANUAL_SESSIONS.get(user.id)
            if not sess:
                await query.edit_message_text("Phiên thủ công đã hết hạn, hãy gửi lại video.")
                return
            sess["custom_hook"] = ""
            sess["step"] = "wait_start"
            markup = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("✨ Để AI tự chọn giây", callback_data="man:ai_start"),
                    InlineKeyboardButton("⏮️ Lấy từ 0.0s", callback_data="man:zero_start"),
                ],
                [InlineKeyboardButton("❌ Hủy", callback_data="man:cancel")],
            ])
            await query.edit_message_text(
                "✍️ Bước 2: Tiêu đề sẽ do AI tự viết.\n"
                "Giờ hãy nhắn giây bắt đầu Hook (vd 10.8), hoặc bấm nút bên dưới:",
                reply_markup=markup,
            )
        elif data in {"man:ai_start", "man:zero_start"}:
            sess = MANUAL_SESSIONS.get(user.id)
            if not sess:
                await query.edit_message_text("Phiên thủ công đã hết hạn, hãy gửi lại video.")
                return
            sess["manual_start"] = 0.0 if data == "man:zero_start" else None
            if prefs["commentary_mode"] in {"full", "review5", "voice"}:
                sess["step"] = "wait_commentary"
                markup = InlineKeyboardMarkup([
                    [InlineKeyboardButton("✨ AI viết lời bình để duyệt", callback_data="man:ai_comm")],
                    [
                        InlineKeyboardButton("⏭️ Bỏ qua (chỉ đọc 3s)", callback_data="man:skip_comm"),
                        InlineKeyboardButton("❌ Hủy", callback_data="man:cancel"),
                    ],
                ])
                await query.edit_message_text(
                    "🎙️ Bước 3/3: Gửi Voice Note / file audio (.mp3/.m4a) hoặc nhắn lời bình luận, hoặc bấm nút để AI viết:",
                    reply_markup=markup,
                )
            else:
                MANUAL_SESSIONS.pop(user.id, None)
                src_path = Path(sess["video_path"])
                await _finish_manual_no_comm(query.message, user.id, src_path, sess)
        elif data in {"man:ai_comm", "man:skip_comm"}:
            sess = MANUAL_SESSIONS.pop(user.id, None)
            if not sess:
                await query.edit_message_text("Phiên thủ công đã hết hạn, hãy gửi lại video.")
                return
            src_path = Path(sess["video_path"])
            if data == "man:skip_comm":
                await query.edit_message_text("🚀 Bỏ qua bình luận suốt clip, bắt đầu dựng video...")
                await _finish_manual_no_comm(query.message, user.id, src_path, sess)
            else:
                await query.edit_message_text("🤖 AI đang xem video và viết lời bình để bạn duyệt...")
                c_style = "review5" if prefs["commentary_mode"] == "review5" else "funny"
                plan = await asyncio.to_thread(
                    analyze_video, src_path, "", sess.get("custom_hook", ""), True, c_style
                )
                if sess.get("manual_start") is not None:
                    plan["hook_start"] = sess["manual_start"]
                await _send_review_prompt(query.message, user.id, src_path, plan)
    except BadRequest as exc:
        if "Message is not modified" not in str(exc):
            raise


async def _finish_manual_no_comm(reply_target, user_id: int, src_path: Path, sess: dict) -> None:
    custom_hook = sess.get("custom_hook", "")
    manual_start = sess.get("manual_start")
    if manual_start is not None and custom_hook:
        plan = {
            "hook_start": manual_start,
            "main_start": 0.0,
            "main_end": 0.0,
            "hook_text": custom_hook,
            "voice_text": re.sub(r"[{}]", "", custom_hook),
            "commentary": "",
            "title_slug": "custom_hook_video",
        }
    else:
        plan = await asyncio.to_thread(analyze_video, src_path, "", custom_hook, False)
        if manual_start is not None:
            plan["hook_start"] = manual_start
    await _enqueue_render_plan(reply_target, user_id, src_path, plan, cleanup_src=True)


async def handle_manual_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not _is_authorized(user.id if user else None):
        return
    txt = (update.message.text or "").strip()
    if not txt:
        return

    prefs = _get_prefs(user.id)

    # 0. Product info for a video waiting on the "Skip / Enter product info" prompt
    pend = PENDING_SP.get(user.id)
    if pend:
        pend = _discard_pending_sp(user.id, delete_files=False)
        sp_text = txt[:3500]
        hint = f"{sp_text}\n{pend['hint']}".strip() if pend["hint"] else sp_text
        try:
            await pend["prompt_msg"].edit_text("✅ Đã nhận thông tin sản phẩm, AI sẽ bám đúng mô tả này.")
        except Exception:
            pass
        await _run_ai_pipeline(pend["msg"], user.id, pend["paths"], hint, pend["custom_hook"], pend["manual_start"])
        return

    # 1. Editing commentary in review mode
    rev = REVIEW_SESSIONS.get(user.id)
    if rev and rev.get("editing"):
        REVIEW_SESSIONS.pop(user.id, None)
        rev["plan"]["commentary"] = txt
        await update.message.reply_text("✅ Đã cập nhật lời bình mới! Bắt đầu render...")
        await _enqueue_render_plan(update.message, user.id, Path(rev["video_path"]), rev["plan"], cleanup_src=True)
        return

    # 2. Manual step-by-step workflow
    sess = MANUAL_SESSIONS.get(user.id)
    if not sess:
        m_sp = re.match(r"^(?:sp|san\s*pham|sản\s*phẩm|mo\s*ta|mô\s*tả|info)\s*:\s*(.+)$", txt, flags=re.IGNORECASE | re.DOTALL)
        if m_sp:
            sp_val = m_sp.group(1).strip()
            if sp_val.lower() in {"off", "xoa", "xóa", "clear", "none", "0"}:
                prefs["product_info"] = ""
                _save_prefs()
                await update.message.reply_text("🗑 Đã xóa thông tin sản phẩm đang lưu.")
            else:
                prefs["product_info"] = sp_val[:3500]
                _save_prefs()
                mk = InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("🗑 Xóa thông tin SP", callback_data="vid:clear_sp"),
                        InlineKeyboardButton("🎛️ Mở Menu", callback_data="vid:settings"),
                    ]
                ])
                preview = prefs["product_info"][:300] + ("…" if len(prefs["product_info"]) > 300 else "")
                await update.message.reply_text(
                    f"✅ Đã lưu thông tin sản phẩm cho các video tiếp theo:\n\n{preview}\n\n"
                    "👉 Giờ bạn gửi 1 video hoặc Album 2+ video, AI sẽ bám chuẩn mô tả này!",
                    reply_markup=mk,
                )
        return

    prefs = _get_prefs(user.id)

    if sess["step"] == "wait_title":
        m_both = re.match(r"^(\d+(?:\.\d+)?)\s*\|\s*(.+)$", txt, flags=re.DOTALL)
        if m_both:
            sess["manual_start"] = float(m_both.group(1))
            sess["custom_hook"] = m_both.group(2).strip()
            if prefs["commentary_mode"] in {"full", "review5", "voice"}:
                sess["step"] = "wait_commentary"
                markup = InlineKeyboardMarkup([
                    [InlineKeyboardButton("✨ AI viết lời bình để duyệt", callback_data="man:ai_comm")],
                    [
                        InlineKeyboardButton("⏭️ Bỏ qua (chỉ đọc 3s)", callback_data="man:skip_comm"),
                        InlineKeyboardButton("❌ Hủy", callback_data="man:cancel"),
                    ],
                ])
                await update.message.reply_text(
                    "🎙️ Bước 3/3: Gửi Voice Note / file audio (.mp3/.m4a) hoặc nhắn lời bình luận, hoặc bấm nút để AI viết:",
                    reply_markup=markup,
                )
                return
            MANUAL_SESSIONS.pop(user.id, None)
            await _finish_manual_no_comm(update.message, user.id, Path(sess["video_path"]), sess)
            return

        sess["custom_hook"] = txt
        sess["step"] = "wait_start"
        markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✨ Để AI tự chọn giây", callback_data="man:ai_start"),
                InlineKeyboardButton("⏮️ Lấy từ 0.0s", callback_data="man:zero_start"),
            ],
            [InlineKeyboardButton("❌ Hủy", callback_data="man:cancel")],
        ])
        await update.message.reply_text(
            f"✅ Đã lưu tiêu đề:\n{txt}\n\n"
            "✍️ Bước 2: Nhắn giây bắt đầu Hook (vd 10.8) hoặc bấm nút bên dưới:",
            reply_markup=markup,
        )
    elif sess["step"] == "wait_start":
        try:
            sec = max(0.0, float(txt.replace(",", ".")))
        except ValueError:
            await update.message.reply_text("Vui lòng nhập một số giây hợp lệ (vd 10.8) hoặc bấm ✨ Để AI tự chọn giây.")
            return
        sess["manual_start"] = sec
        if prefs["commentary_mode"] in {"full", "review5", "voice"}:
            sess["step"] = "wait_commentary"
            markup = InlineKeyboardMarkup([
                [InlineKeyboardButton("✨ AI viết lời bình để duyệt", callback_data="man:ai_comm")],
                [
                    InlineKeyboardButton("⏭️ Bỏ qua (chỉ đọc 3s)", callback_data="man:skip_comm"),
                    InlineKeyboardButton("❌ Hủy", callback_data="man:cancel"),
                ],
            ])
            await update.message.reply_text(
                "🎙️ Bước 3/3: Gửi Voice Note / file audio (.mp3/.m4a) hoặc nhắn lời bình luận, hoặc bấm nút để AI viết:",
                reply_markup=markup,
            )
            return
        MANUAL_SESSIONS.pop(user.id, None)
        await _finish_manual_no_comm(update.message, user.id, Path(sess["video_path"]), sess)
    elif sess["step"] == "wait_commentary":
        MANUAL_SESSIONS.pop(user.id, None)
        src_path = Path(sess["video_path"])
        custom_hook = sess.get("custom_hook", "")
        manual_start = sess.get("manual_start")
        if manual_start is not None and custom_hook:
            plan = {
                "hook_start": manual_start,
                "main_start": 0.0,
                "main_end": 0.0,
                "hook_text": custom_hook,
                "voice_text": re.sub(r"[{}]", "", custom_hook),
                "commentary": txt,
                "title_slug": "custom_commentary_video",
            }
        else:
            plan = await asyncio.to_thread(analyze_video, src_path, "", custom_hook, False)
            if manual_start is not None:
                plan["hook_start"] = manual_start
            plan["commentary"] = txt
        await _enqueue_render_plan(update.message, user.id, src_path, plan, cleanup_src=True)


async def handle_voice_or_audio(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not _is_authorized(user.id if user else None):
        return

    sess = MANUAL_SESSIONS.get(user.id)
    if not sess or sess.get("step") != "wait_commentary":
        await update.message.reply_text(
            "Hãy gửi Video trước (ở chế độ 🎤 Gửi giọng hoặc ✍️ Thủ công), rồi mới gửi Voice Note / file audio nhé!"
        )
        return

    msg = update.message
    audio_obj = msg.voice or msg.audio or msg.document
    if not audio_obj:
        return

    dl_msg = await msg.reply_text("🎤 Đã nhận giọng đọc của bạn! Đang tải về và chuẩn bị ghép vào video...")
    ext = ".ogg" if msg.voice else ".mp3"
    audio_path = MANUAL_STAGING_DIR / f"{user.id}_{msg.message_id}{ext}"
    try:
        tg_file = await audio_obj.get_file()
        await tg_file.download_to_drive(custom_path=str(audio_path))
    except BadRequest as exc:
        await dl_msg.edit_text(f"Không tải được file âm thanh: {exc}")
        return

    MANUAL_SESSIONS.pop(user.id, None)
    src_path = Path(sess["video_path"])
    extra_paths = [Path(p) for p in (sess.get("extra_paths") or [])]
    all_paths = [src_path] + extra_paths
    prefs = _get_prefs(user.id)
    custom_hook = sess.get("custom_hook", "")
    manual_start = sess.get("manual_start")

    if prefs["overlay_mode"] == "off":
        plan = {
            "hook_start": 0.0,
            "main_start": 0.0,
            "main_end": 0.0,
            "hook_text": "(Không chèn lớp phủ - giọng đọc riêng)",
            "voice_text": "",
            "commentary": "",
            "commentary_audio": str(audio_path),
            "skip_hook_voice": True,
            "title_slug": "voice_reup_video",
        }
    elif manual_start is not None and custom_hook:
        plan = {
            "hook_start": manual_start,
            "main_start": 0.0,
            "main_end": 0.0,
            "hook_text": custom_hook,
            "voice_text": re.sub(r"[{}]", "", custom_hook),
            "commentary": "",
            "commentary_audio": str(audio_path),
            "skip_hook_voice": True,
            "title_slug": "voice_custom_video",
        }
    else:
        await dl_msg.edit_text("🤖 Đang phân tích điểm cao trào & tiêu đề Hook để ghép cùng giọng của bạn...")
        plan = await asyncio.to_thread(analyze_videos, all_paths, sess.get("hint", ""), custom_hook, False)
        if manual_start is not None:
            plan["hook_start"] = manual_start
        plan["commentary_audio"] = str(audio_path)
        plan["skip_hook_voice"] = True
    if extra_paths:
        plan["extra_paths"] = [str(p) for p in extra_paths]

    await dl_msg.delete()
    await _enqueue_render_plan(msg, user.id, src_path, plan, cleanup_src=True)


MEDIA_GROUP_BUFFERS: dict[str, dict] = {}


def _extract_exact_script(hint: str) -> str:
    m = re.match(r"^(?:thoại|thoai|script|kịch bản|kich ban)\s*:\s*(.+)$", hint.strip(), flags=re.IGNORECASE | re.DOTALL)
    return m.group(1).strip() if m else ""


async def _run_ai_pipeline(
    msg, user_id: int, paths: list[Path], hint: str, custom_hook: str, manual_start: float | None
) -> None:
    """AI review/rewrite pipeline for 1 video or an album: analyze -> render."""
    prefs = _get_prefs(user_id)
    run_mode = prefs.get("run_mode", "ai_review")
    c_style = "rewrite" if run_mode == "ai_rewrite" else "review5"
    prefs["commentary_mode"] = c_style
    if prefs["overlay_mode"] == "off":
        prefs["overlay_mode"] = "hook_3s"
    exact_script = _extract_exact_script(hint)
    n = len(paths)
    label = f"Album {n} video" if n > 1 else "video"
    ticket, ahead = _claim_task_ticket()
    if ahead > 0:
        dl_msg = await msg.reply_text(f"⏳ Đang trong hàng chờ (còn {ahead} video đang xử lý phía trước)...")
    else:
        dl_msg = await msg.reply_text(f"🤖 Đang phân tích {label}, viết kịch bản & render tự động...")
    try:
        async with ANALYSIS_LOCK:
            if ahead > 0:
                try:
                    await dl_msg.edit_text(f"🤖 Đến lượt xử lý! Đang phân tích {label}...")
                except Exception:
                    pass
            plan = await asyncio.wait_for(
                asyncio.to_thread(analyze_videos, paths, hint, custom_hook, True, c_style),
                timeout=120 + 60 * n,
            )
        if exact_script:
            plan["commentary"] = exact_script
            plan["skip_hook_voice"] = True
        if manual_start is not None:
            plan["hook_start"] = manual_start
        if n > 1:
            plan["extra_paths"] = [str(p) for p in paths[1:]]
        await _enqueue_render_plan(msg, user_id, paths[0], plan, cleanup_src=True, ticket=ticket, status_msg=dl_msg)
    except asyncio.TimeoutError:
        for p in paths:
            p.unlink(missing_ok=True)
        await dl_msg.edit_text("❌ Lỗi: Phân tích AI quá thời gian, đã tự hủy để không treo hàng chờ.")
    except Exception as exc:
        for p in paths:
            p.unlink(missing_ok=True)
        await dl_msg.edit_text(f"❌ Lỗi xử lý {label}: {exc}")
    finally:
        _release_task_ticket()


def _discard_pending_sp(user_id: int, delete_files: bool = True) -> dict | None:
    pend = PENDING_SP.pop(user_id, None)
    if not pend:
        return None
    task = pend.get("task")
    if task and not task.done() and task is not asyncio.current_task():
        task.cancel()
    if delete_files:
        for p in pend["paths"]:
            Path(p).unlink(missing_ok=True)
    return pend


async def _sp_auto_skip(user_id: int) -> None:
    await asyncio.sleep(SP_PROMPT_TIMEOUT)
    pend = _discard_pending_sp(user_id, delete_files=False)
    if not pend:
        return
    try:
        await pend["prompt_msg"].edit_text("⏭️ Không thấy thông tin sản phẩm, bot tự chạy với AI xem video.")
    except Exception:
        pass
    await _run_ai_pipeline(pend["msg"], user_id, pend["paths"], pend["hint"], pend["custom_hook"], pend["manual_start"])


async def _ask_product_info(
    msg, user_id: int, paths: list[Path], hint: str, custom_hook: str, manual_start: float | None
) -> None:
    """Ask: skip (AI looks at the video) or type product info before analysis."""
    _discard_pending_sp(user_id)  # a newer video replaces an unanswered one
    n = len(paths)
    markup = InlineKeyboardMarkup([
        [InlineKeyboardButton("📝 Nhập thông tin sản phẩm", callback_data="sp:enter")],
        [InlineKeyboardButton("⏭️ Bỏ qua (AI tự xem video)", callback_data="sp:skip")],
    ])
    prompt_msg = await msg.reply_text(
        f"📥 Đã nhận {'Album ' + str(n) + ' video' if n > 1 else 'video'}!\n\n"
        "Bạn có muốn đưa thông tin sản phẩm để AI viết chuẩn hơn không?\n"
        "• 📝 Nhập thông tin: nhắn tên + mô tả sản phẩm (copy từ Shopee / TikTok Shop cũng được).\n"
        "• ⏭️ Bỏ qua: AI tự xem video để viết.\n\n"
        f"(Không trả lời sau {SP_PROMPT_TIMEOUT // 60} phút bot sẽ tự Bỏ qua.)",
        reply_markup=markup,
    )
    PENDING_SP[user_id] = {
        "paths": paths,
        "msg": msg,
        "hint": hint,
        "custom_hook": custom_hook,
        "manual_start": manual_start,
        "prompt_msg": prompt_msg,
        "waiting_text": False,
        "task": asyncio.create_task(_sp_auto_skip(user_id)),
    }


async def _process_media_group_after_delay(group_id: str) -> None:
    await asyncio.sleep(2.2)
    buf = MEDIA_GROUP_BUFFERS.pop(group_id, None)
    if not buf:
        return
    paths: list[Path] = buf["paths"]
    msg = buf["msg"]
    user_id: int = buf["user_id"]
    hint: str = buf["hint"]
    custom_hook: str = buf["custom_hook"]
    manual_start = buf["manual_start"]
    prefs = _get_prefs(user_id)
    run_mode = prefs.get("run_mode", "ai_review")

    if run_mode == "manual" or prefs.get("commentary_mode") == "voice":
        _clear_manual_session(user_id)
        MANUAL_SESSIONS[user_id] = {
            "video_path": str(paths[0]),
            "extra_paths": [str(p) for p in paths[1:]],
            "step": "wait_commentary" if prefs.get("commentary_mode") == "voice" else "wait_title",
            "custom_hook": custom_hook,
            "manual_start": manual_start,
            "hint": hint,
        }
        if prefs.get("commentary_mode") == "voice":
            markup = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Hủy", callback_data="man:cancel")]])
            await msg.reply_text(
                f"🎤 Đã nhận Album {len(paths)} video! Giờ bạn gửi file audio / voice note lên để bot cắt ghép khớp giọng nhé.",
                reply_markup=markup,
            )
        else:
            markup = InlineKeyboardMarkup([[
                InlineKeyboardButton("Để AI tự viết tiêu đề", callback_data="man:ai_title"),
                InlineKeyboardButton("Hủy", callback_data="man:cancel"),
            ]])
            await msg.reply_text(
                f"📥 Đã nhận Album {len(paths)} video!\nBước 1: Nhắn tiêu đề Hook (đặt cụm nhấn trong {{...}}) hoặc bấm để AI tự viết.",
                reply_markup=markup,
            )
        return

    if run_mode in {"ai_review", "ai_rewrite"} and not custom_hook:
        if not hint.strip():
            await _ask_product_info(msg, user_id, paths, hint, custom_hook, manual_start)
        else:
            await _run_ai_pipeline(msg, user_id, paths, hint, custom_hook, manual_start)
        return

    c_style = "rewrite" if run_mode == "ai_rewrite" else ("review5" if prefs["commentary_mode"] in {"review5", "full"} or run_mode == "ai_review" else "funny")
    is_comm = (run_mode in {"ai_review", "ai_rewrite"}) or (prefs["commentary_mode"] in {"full", "review5"})
    exact_script = _extract_exact_script(hint)
    ticket, ahead = _claim_task_ticket()
    if ahead > 0:
        dl_msg = await msg.reply_text(f"⏳ Đang trong hàng chờ (còn {ahead} video đang xử lý phía trước)...")
    else:
        dl_msg = await msg.reply_text(f"🤖 Đang phân tích & cắt ghép {len(paths)} video...")
    try:
        async with ANALYSIS_LOCK:
            if ahead > 0:
                try:
                    await dl_msg.edit_text(f"🤖 Đến lượt xử lý! Đang phân tích Album {len(paths)} video...")
                except Exception:
                    pass
            plan = await asyncio.wait_for(
                asyncio.to_thread(analyze_videos, paths, hint, custom_hook, is_comm, c_style),
                timeout=120 + 60 * len(paths),
            )
        if exact_script:
            plan["commentary"] = exact_script
            plan["skip_hook_voice"] = True
        if manual_start is not None:
            plan["hook_start"] = manual_start
        if len(paths) > 1:
            plan["extra_paths"] = [str(p) for p in paths[1:]]
        await _enqueue_render_plan(msg, user_id, paths[0], plan, cleanup_src=True, ticket=ticket, status_msg=dl_msg)
    except asyncio.TimeoutError:
        for p in paths:
            p.unlink(missing_ok=True)
        await dl_msg.edit_text("❌ Lỗi: Quá thời gian phân tích AI (180s), đã tự hủy để không treo hàng chờ.")
    except Exception as exc:
        for p in paths:
            p.unlink(missing_ok=True)
        await dl_msg.edit_text(f"❌ Lỗi xử lý Album {len(paths)} video: {exc}")
    finally:
        _release_task_ticket()


async def handle_video(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not _is_authorized(user.id if user else None):
        return

    msg = update.message
    media = msg.video or msg.document
    if not media:
        return
    if msg.document and not (msg.document.mime_type or "").startswith("video/"):
        await msg.reply_text("Vui lòng gửi file video (.mp4/.mov).")
        return

    file_size_mb = (media.file_size or 0) / (1024 * 1024)
    if file_size_mb > 20.0:
        await msg.reply_text(
            f"Video nặng {file_size_mb:.1f}MB vượt giới hạn tải 20MB của Telegram Bot API. Vui lòng gửi bản nhẹ hơn (<= 20MB)."
        )
        return

    prefs = _get_prefs(user.id)
    hint, custom_hook, manual_start = _parse_caption_or_hook(msg.caption or "", prefs.get("pending_hook", ""))
    prefs["pending_hook"] = ""
    saved_sp = str(prefs.get("product_info", "")).strip()
    if saved_sp and not _extract_exact_script(hint):
        hint = f"{saved_sp}\n{hint}".strip() if hint else saved_sp

    if msg.media_group_id:
        gid = f"{user.id}_{msg.media_group_id}"
        src_path = MANUAL_STAGING_DIR / f"{user.id}_{msg.message_id}.mp4"
        try:
            tg_file = await media.get_file()
            await tg_file.download_to_drive(custom_path=str(src_path))
        except BadRequest as exc:
            await msg.reply_text(f"Không tải được video trong album: {exc}")
            return
        if gid not in MEDIA_GROUP_BUFFERS:
            MEDIA_GROUP_BUFFERS[gid] = {
                "paths": [src_path],
                "msg": msg,
                "user_id": user.id,
                "hint": hint,
                "custom_hook": custom_hook,
                "manual_start": manual_start,
                "task": asyncio.create_task(_process_media_group_after_delay(gid)),
            }
        else:
            MEDIA_GROUP_BUFFERS[gid]["paths"].append(src_path)
            if hint and not MEDIA_GROUP_BUFFERS[gid]["hint"]:
                MEDIA_GROUP_BUFFERS[gid]["hint"] = hint
            if custom_hook and not MEDIA_GROUP_BUFFERS[gid]["custom_hook"]:
                MEDIA_GROUP_BUFFERS[gid]["custom_hook"] = custom_hook
            if manual_start is not None and MEDIA_GROUP_BUFFERS[gid]["manual_start"] is None:
                MEDIA_GROUP_BUFFERS[gid]["manual_start"] = manual_start
            MEDIA_GROUP_BUFFERS[gid]["task"].cancel()
            MEDIA_GROUP_BUFFERS[gid]["task"] = asyncio.create_task(_process_media_group_after_delay(gid))
        return

    # Run directly using configured run_mode in /menu (default: ai_review)
    run_mode = prefs.get("run_mode", "ai_review")
    if not custom_hook and manual_start is None:
        if run_mode == "manual":
            _clear_manual_session(user.id)
            dl_msg = await msg.reply_text("📥 Đang tải video để nhập tiêu đề / giọng riêng...")
            src_path = MANUAL_STAGING_DIR / f"{user.id}_{msg.message_id}.mp4"
            try:
                tg_file = await media.get_file()
                await tg_file.download_to_drive(custom_path=str(src_path))
            except BadRequest as exc:
                await dl_msg.edit_text(f"Không tải được video: {exc}")
                return
            MANUAL_SESSIONS[user.id] = {
                "video_path": str(src_path),
                "step": "wait_title",
                "custom_hook": "",
                "manual_start": None,
                "hint": hint,
            }
            markup = InlineKeyboardMarkup([[
                InlineKeyboardButton("Để AI tự viết tiêu đề", callback_data="man:ai_title"),
                InlineKeyboardButton("Hủy", callback_data="man:cancel"),
            ]])
            await dl_msg.edit_text(
                "Bước 1: Nhắn tiêu đề Hook (đặt cụm nhấn màu xanh trong {...}, vd: Bé gái {ném búa} xuống ao).\n\n"
                "Hoặc gõ nhanh: 10.8 | Tiêu đề {...}",
                reply_markup=markup,
            )
            return
        if run_mode in {"ai_review", "ai_rewrite"}:
            if not hint.strip():
                dl_msg = await msg.reply_text("📥 Đang tải video...")
                src_path = MANUAL_STAGING_DIR / f"{user.id}_{msg.message_id}.mp4"
                try:
                    tg_file = await asyncio.wait_for(media.get_file(), timeout=60)
                    await asyncio.wait_for(tg_file.download_to_drive(custom_path=str(src_path)), timeout=90)
                except Exception as exc:
                    src_path.unlink(missing_ok=True)
                    await dl_msg.edit_text(f"❌ Không tải được video: {exc}")
                    return
                try:
                    await dl_msg.delete()
                except Exception:
                    pass
                await _ask_product_info(msg, user.id, [src_path], hint, "", None)
                return
            c_style = "rewrite" if run_mode == "ai_rewrite" else "review5"
            prefs["commentary_mode"] = c_style
            if prefs["overlay_mode"] == "off":
                prefs["overlay_mode"] = "hook_3s"
            ticket, ahead = _claim_task_ticket()
            if ahead > 0:
                dl_msg = await msg.reply_text(f"⏳ Đang trong hàng chờ (còn {ahead} video đang xử lý phía trước)...")
            else:
                dl_msg = await msg.reply_text("🤖 Đang tải video, viết kịch bản & render tự động...")
            src_path = MANUAL_STAGING_DIR / f"{user.id}_{msg.message_id}.mp4"
            try:
                tg_file = await asyncio.wait_for(media.get_file(), timeout=60)
                await asyncio.wait_for(tg_file.download_to_drive(custom_path=str(src_path)), timeout=90)
                async with ANALYSIS_LOCK:
                    if ahead > 0:
                        try:
                            await dl_msg.edit_text("🤖 Đến lượt xử lý! Đang phân tích & viết kịch bản...")
                        except Exception:
                            pass
                    plan = await asyncio.wait_for(
                        asyncio.to_thread(analyze_video, src_path, hint, "", True, c_style),
                        timeout=180,
                    )
                exact_script = _extract_exact_script(hint)
                if exact_script:
                    plan["commentary"] = exact_script
                    plan["skip_hook_voice"] = True
                await _enqueue_render_plan(msg, user.id, src_path, plan, cleanup_src=True, ticket=ticket, status_msg=dl_msg)
            except asyncio.TimeoutError:
                src_path.unlink(missing_ok=True)
                await dl_msg.edit_text("❌ Lỗi: Tải video hoặc phân tích AI quá thời gian, đã tự hủy để không treo hàng chờ.")
            except Exception as exc:
                src_path.unlink(missing_ok=True)
                await dl_msg.edit_text(f"❌ Lỗi xử lý video: {exc}")
            finally:
                _release_task_ticket()
            return
        if run_mode == "color_only":
            with tempfile.TemporaryDirectory() as tmp:
                src_path = Path(tmp) / "input.mp4"
                try:
                    tg_file = await media.get_file()
                    await tg_file.download_to_drive(custom_path=str(src_path))
                except BadRequest as exc:
                    await msg.reply_text(f"Không tải được video: {exc}")
                    return
                old_ov = prefs["overlay_mode"]
                prefs["overlay_mode"] = "off"
                plan = {
                    "hook_start": 0.0, "main_start": 0.0, "main_end": 0.0,
                    "hook_text": "(Chỉ đổi màu reup - không phủ)", "voice_text": "", "commentary": "",
                    "title_slug": "reup_color_only",
                }
                await _enqueue_render_plan(msg, user.id, src_path, plan, cleanup_src=False)
                prefs["overlay_mode"] = old_ov
            return
        # run_mode == "hook_auto" falls through to Standard Auto mode below!

    # 2. Custom Voice/Audio mode (even in Auto workflow) -> stage video and ask for Voice Note / Audio
    if prefs["commentary_mode"] == "voice":
        _clear_manual_session(user.id)
        dl_msg = await msg.reply_text("📥 Đang tải video, chuẩn bị nhận giọng đọc của bạn...")
        src_path = MANUAL_STAGING_DIR / f"{user.id}_{msg.message_id}.mp4"
        try:
            tg_file = await media.get_file()
            await tg_file.download_to_drive(custom_path=str(src_path))
        except BadRequest as exc:
            await dl_msg.edit_text(f"Không tải được video: {exc}")
            return
        MANUAL_SESSIONS[user.id] = {
            "video_path": str(src_path),
            "step": "wait_commentary",
            "custom_hook": custom_hook,
            "manual_start": manual_start,
            "hint": hint,
        }
        markup = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Hủy", callback_data="man:cancel")]])
        await dl_msg.edit_text(
            "🎤 Đã nhận video!\n"
            "Giờ bạn hãy tải file âm thanh giọng đọc (.mp3 / .m4a / .wav / .ogg) lên đây, bot sẽ tự căn khớp tốc độ video với giọng của bạn và ghép hoàn chỉnh!",
            reply_markup=markup,
        )
        return

    # 3. Commentary full-clip AI mode (funny or review5) -> AI analyzes & sends draft for user approval
    if prefs["commentary_mode"] in {"full", "review5"}:
        dl_msg = await msg.reply_text("🤖 Đang tải video và viết kịch bản bình luận để bạn duyệt...")
        src_path = MANUAL_STAGING_DIR / f"{user.id}_{msg.message_id}.mp4"
        try:
            tg_file = await media.get_file()
            await tg_file.download_to_drive(custom_path=str(src_path))
            c_style = "review5" if prefs["commentary_mode"] == "review5" else "funny"
            plan = await asyncio.to_thread(analyze_video, src_path, hint, custom_hook, True, c_style)
            if manual_start is not None:
                plan["hook_start"] = manual_start
            await dl_msg.delete()
            await _send_review_prompt(msg, user.id, src_path, plan)
        except Exception as exc:
            src_path.unlink(missing_ok=True)
            await dl_msg.edit_text(f"❌ Lỗi phân tích: {exc}")
        return

    # 3. Standard Auto mode (or overlay off)
    with tempfile.TemporaryDirectory() as tmp:
        src_path = Path(tmp) / "input.mp4"
        try:
            tg_file = await media.get_file()
            await tg_file.download_to_drive(custom_path=str(src_path))
        except BadRequest as exc:
            await msg.reply_text(f"Không tải được video: {exc}")
            return

        if prefs["overlay_mode"] == "off":
            plan = {
                "hook_start": 0.0,
                "main_start": 0.0,
                "main_end": 0.0,
                "hook_text": "(Không chèn lớp phủ - chỉ đổi màu reup)",
                "voice_text": "",
                "commentary": "",
                "title_slug": "reup_color_only",
            }
        elif manual_start is not None and custom_hook:
            plan = {
                "hook_start": manual_start,
                "main_start": 0.0,
                "main_end": 0.0,
                "hook_text": custom_hook,
                "voice_text": re.sub(r"[{}]", "", custom_hook),
                "commentary": "",
                "title_slug": "custom_hook_video",
            }
        else:
            plan = await asyncio.to_thread(analyze_video, src_path, hint, custom_hook, False)

        await _enqueue_render_plan(msg, user.id, src_path, plan, cleanup_src=False)


def main() -> None:
    load_dotenv(ROOT / ".env")
    load_dotenv(Path(__file__).resolve().parent / ".env")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Missing TELEGRAM_BOT_TOKEN in .env")

    app = (
        Application.builder()
        .token(token)
        .connect_timeout(30)
        .read_timeout(600)
        .write_timeout(600)
        .media_write_timeout(600)
        .pool_timeout(30)
        .build()
    )
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("huongdan", cmd_start))
    app.add_handler(CommandHandler("menu", cmd_menu))
    app.add_handler(CommandHandler("help", cmd_start))
    app.add_handler(CommandHandler("myid", cmd_myid))
    app.add_handler(CommandHandler("mode", cmd_mode))
    app.add_handler(CommandHandler("hook", cmd_hook))
    app.add_handler(CommandHandler("preset", cmd_preset))
    app.add_handler(CommandHandler("template", cmd_template))
    app.add_handler(CommandHandler("sp", cmd_sp))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.VIDEO, handle_video))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO | filters.Document.AUDIO, handle_voice_or_audio))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_manual_text))
    print("[*] Telegram Bot started (polling, Inline UI + Manual + Commentary Approval + Drive)...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
