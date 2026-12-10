#!/usr/bin/env python3
"""Telegram Bot for automated & manual Hook 3.2s + Commentary video editing on VPS 3."""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from datetime import date
from pathlib import Path

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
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
from drive_uploader import get_or_create_subfolder, upload_to_drive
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
                max_age = 1200 if f.name.startswith("reroll_") else 21600
                if f.is_file() and (now - f.stat().st_mtime > max_age):
                    f.unlink(missing_ok=True)
            except Exception:
                pass
    # Clean cached downloads from Local Bot API Server (>30m) so 100MB+ videos don't fill VPS disk
    local_api_dir = Path(os.getenv("TELEGRAM_LOCAL_API_DIR", "/var/lib/telegram-bot-api"))
    if local_api_dir.exists():
        for f in local_api_dir.rglob("*"):
            try:
                if f.is_file() and f.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".avi", ".ogg", ".mp3", ".m4a", ".wav"}:
                    if now - f.stat().st_mtime > 1800:
                        f.unlink(missing_ok=True)
            except Exception:
                pass


USER_PREFS: dict[int, dict[str, str]] = _load_prefs()
MANUAL_SESSIONS: dict[int, dict] = {}
REVIEW_SESSIONS: dict[int, dict] = {}
# Holds Video 1/2 (Left panel) when user sends 1 video at a time in split_2 mode
SPLIT2_WAITING: dict[int, dict] = {}
# Users currently typing a saved opening hook sentence (or multi-line list) from /menu
HOOK_OPENER_WAITING: set[int] = set()
# Users currently typing a name for a new saved channel preset from /menu
PRESET_NAME_WAITING: set[int] = set()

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
    "saved_hook_opener", "use_hook_bank", "ask_sp",
)
# Recent finished jobs cached up to 20m (max 3 per user) so the user can click "🔄 Dựng lại kịch bản khác"
REROLLED_JOBS: dict[str, dict] = {}
REROLL_TTL_SEC = 1200
REROLL_MAX_PER_USER = 3
# Keep strong references to background asyncio tasks & log uncaught exceptions
BG_TASKS: set[asyncio.Task] = set()
DAILY_STATS: dict[str, object] = {"day": date.today().isoformat(), "done": 0, "failed": 0}


def _spawn_bg_task(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    BG_TASKS.add(task)

    def _on_done(t: asyncio.Task) -> None:
        BG_TASKS.discard(t)
        if t.cancelled():
            return
        exc = t.exception()
        if exc is not None:
            print(f"[BG_TASK][ERROR] {type(exc).__name__}: {exc}", flush=True)
            traceback.print_exception(type(exc), exc, exc.__traceback__)

    task.add_done_callback(_on_done)
    return task


def _record_stat(ok: bool) -> None:
    today = date.today().isoformat()
    if DAILY_STATS.get("day") != today:
        DAILY_STATS.update({"day": today, "done": 0, "failed": 0})
    key = "done" if ok else "failed"
    DAILY_STATS[key] = int(DAILY_STATS.get(key, 0)) + 1


def _disk_free_gb() -> tuple[float, float]:
    usage = shutil.disk_usage(ROOT)
    return usage.free / (1024 ** 3), usage.total / (1024 ** 3)


def _ensure_disk_space(min_gb: float = 1.0) -> tuple[bool, float]:
    """If free disk drops below min_gb, purge reroll cache & stale temp files before checking again."""
    free_gb, _ = _disk_free_gb()
    if free_gb >= min_gb:
        return True, free_gb
    for k in list(REROLLED_JOBS.keys()):
        entry = REROLLED_JOBS.pop(k, None)
        if entry:
            for p in entry.get("paths", []):
                Path(p).unlink(missing_ok=True)
    _cleanup_stale_files()
    free_gb, _ = _disk_free_gb()
    return free_gb >= 0.8, free_gb


def _kill_proc_tree(proc: subprocess.Popen) -> None:
    """Terminate the entire process group (auto_hook_editor + child ffmpeg) so no orphan ffmpeg eats CPU."""
    if proc.poll() is not None:
        return
    try:
        if os.name != "nt":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except ProcessLookupError:
        pass
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
# Videos waiting for the user to choose script / product info / AI-write before analysis.
# Keyed by a per-video id so several videos can wait at the same time without overwriting each other.
PENDING_SP: dict[str, dict] = {}
PENDING_SEQ = 0
SP_PROMPT_TIMEOUT = 180  # seconds before auto-skip
# Overall budget for one AI analysis: enough for model fallback on the primary key + rotation to the backup key
ANALYSIS_TIMEOUT_BASE = 480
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
        "commentary_mode": "story", # hook | story | review5 | rewrite
        "script_style": os.getenv("DEFAULT_SCRIPT_STYLE", "story"),  # story (Bim Beauty) | review5
        "run_mode": "ai_review",   # ai_review | ai_review_sp | hook_auto | ai_rewrite | manual | color_only
        "template": os.getenv("DEFAULT_TEMPLATE", "mau_1_xanh"),
        "color_preset": os.getenv("DEFAULT_COLOR_PRESET", "natural_warm"),
        "voice": os.getenv("DEFAULT_VOICE", "the_anh_28"),
        "with_lofi": False,
        "overlay_mode": os.getenv("DEFAULT_OVERLAY_MODE", "full"),
        "mute_orig": os.getenv("DEFAULT_MUTE_ORIG", "true").strip().lower() in {"1", "true", "yes"},
        "flip_mode": os.getenv("DEFAULT_FLIP_MODE", "off"),
        "transition": os.getenv("DEFAULT_TRANSITION", "zoomin"),
        "pending_hook": "",
        "product_info": "",
        "saved_hook_opener": "",
        "saved_hook_idx": 0,
        "use_hook_bank": False,
        "channel_presets": {},
        "active_preset": "",
        "ask_sp": True,  # ask per video: user script / product info / AI writes
    })


def _saved_hook_lines(prefs: dict) -> list[str]:
    raw = str(prefs.get("saved_hook_opener", "")).strip()
    if not raw:
        return []
    return [ln.strip() for ln in raw.splitlines() if ln.strip()]


def _append_hook_lines(prefs: dict, raw_text: str) -> tuple[int, int]:
    """Append new hook template line(s) into the user's hook bank (deduped, max 30). Returns (added_count, total_count)."""
    existing = _saved_hook_lines(prefs)
    seen = {x.lower() for x in existing}
    added = 0
    for ln in raw_text.splitlines():
        clean = ln.strip()[:220]
        if not clean or clean.lower() in seen:
            continue
        if len(existing) >= 30:
            break
        existing.append(clean)
        seen.add(clean.lower())
        added += 1
    prefs["saved_hook_opener"] = "\n".join(existing)
    if existing:
        prefs["use_hook_bank"] = True
    _save_prefs()
    return added, len(existing)


def _next_saved_hook_opener(user_id: int) -> str:
    """Return next hook template from user's bank if enabled, auto-rotating per video."""
    prefs = _get_prefs(user_id)
    if not bool(prefs.get("use_hook_bank", False)):
        return ""
    lines = _saved_hook_lines(prefs)
    if not lines:
        return ""
    if len(lines) == 1:
        return lines[0]
    idx = int(prefs.get("saved_hook_idx", 0)) % len(lines)
    chosen = lines[idx]
    prefs["saved_hook_idx"] = (idx + 1) % len(lines)
    _save_prefs()
    return chosen


def _is_ask_sp_enabled(prefs: dict) -> bool:
    return prefs.get("run_mode") == "ai_review_sp" or bool(prefs.get("ask_sp", False))


def _mark(active: bool, label: str) -> str:
    return f"✅ {label}" if active else label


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
    rm = prefs.get("run_mode", "ai_review")
    if rm == "ai_review_sp":
        rm = "ai_review"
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
        "ai_review": "AI Review tự động",
        "ai_review_sp": "AI Review + Hỏi SP",
        "split_2": "2 video song song",
        "ai_rewrite": "Viết lại thoại gốc",
        "hook_auto": "Chỉ Hook 3s đầu",
        "manual": "Tự nhập / Gửi audio",
        "color_only": "Chỉ đổi màu reup",
    }
    col_names = {
        "natural_warm": "Sáng tự nhiên",
        "dark_matte": "Đen mờ",
    }
    ov_names = {
        "full": "Full video",
        "hook_3s": "3.2s đầu",
        "off": "Không phủ",
    }
    flip_names = {
        "off": "Giữ nguyên",
        "hflip": "Lật ngang",
        "split_flip": "Lật luân phiên",
        "random": "🎲 Ngẫu nhiên",
    }
    trans_names = {
        "zoomin": "Zoom In",
        "fade": "Mờ dần",
        "smoothleft": "Trượt ngang",
        "none": "Cắt thẳng",
        "random": "🎲 Ngẫu nhiên",
    }

    if submenu == "rm":
        text = "🎯 CHỌN KIỂU LÀM VIDEO"
        keyboard = [
            [
                InlineKeyboardButton(_p(rm == "ai_review", "🤖 AI Review tự động"), callback_data="vid:set_rm:ai_review"),
                InlineKeyboardButton(_p(rm == "split_2", "🪞 2 video song song"), callback_data="vid:set_rm:split_2"),
            ],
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
        text = "🎨 CHỌN TÔNG MÀU LỌC VIDEO"
        keyboard = [
            [
                InlineKeyboardButton(_p(col == "natural_warm", "Sáng tự nhiên (Mặc định)"), callback_data="vid:set_col:natural_warm"),
                InlineKeyboardButton(_p(col == "dark_matte", "Đen mờ"), callback_data="vid:set_col:dark_matte"),
            ],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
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
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "flip":
        text = (
            "🔄 CHỌN CHẾ ĐỘ ĐỔI GÓC QUAY\n"
            f"Đang dùng: {flip_names.get(flip, flip)}\n\n"
            "• Giữ nguyên: không lật bất kỳ cảnh nào\n"
            "• Lật ngang: lật toàn bộ video\n"
            "• Lật luân phiên: đổi góc trái ↔ phải theo từng cảnh\n"
            "• 🎲 Ngẫu nhiên: mỗi video tự chọn 1 kiểu đổi góc"
        )
        keyboard = [
            [
                InlineKeyboardButton(_p(flip == "off", "Giữ nguyên"), callback_data="vid:set_flip:off"),
                InlineKeyboardButton(_p(flip == "hflip", "Lật ngang"), callback_data="vid:set_flip:hflip"),
            ],
            [
                InlineKeyboardButton(_p(flip == "split_flip", "Lật luân phiên"), callback_data="vid:set_flip:split_flip"),
                InlineKeyboardButton(_p(flip == "random", "🎲 Ngẫu nhiên"), callback_data="vid:set_flip:random"),
            ],
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
        ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "trans":
        text = (
            "✨ CHỌN CHẾ ĐỘ CHUYỂN CẢNH\n"
            f"Đang dùng: {trans_names.get(trans, trans)}\n\n"
            "• Zoom In / Mờ dần / Trượt ngang / Cắt thẳng: cố định kiểu chuyển tại 3.2s\n"
            "• 🎲 Ngẫu nhiên: mỗi video tự chọn ngẫu nhiên kiểu chuyển 3.2s & xáo trộn chuyển giữa các cảnh"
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
            [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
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

    saved_hooks = _saved_hook_lines(prefs)
    if submenu == "voice":
        cur_v = prefs.get("voice", "the_anh_28")
        text = (
            "🎙️ CHỌN GIỌNG ĐỌC AI\n"
            f"Đang dùng: {VOICE_LABELS.get(cur_v, cur_v)}"
        )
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
                "(kiểu làm, khung, màu, giọng đọc, nhạc nền, góc quay, chuyển cảnh, câu hook):"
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
                "Bạn có thể chỉnh sẵn khung, màu, giọng đọc, nhạc nền, câu hook cho từng kênh (vd: Gia Dụng, Mỹ Phẩm, Reels FB) rồi lưu lại để đổi nhanh trong 1 chạm!"
            )
            keyboard = [
                [InlineKeyboardButton("💾 Lưu cấu hình hiện tại", callback_data="vid:add_preset")],
            ]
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
            listed = "\n".join(f"{i + 1}. {ln}" for i, ln in enumerate(saved_hooks[:15]))
            more = f"\n… (+{len(saved_hooks) - 15} mẫu khác)" if len(saved_hooks) > 15 else ""
            st_line = "✅ Đang BẬT — mỗi video tự xoay 1 mẫu & AI tự điền đúng tên sản phẩm" if hook_bank_on else "⏸ Đang TẮT — AI tự viết đa dạng (kho mẫu vẫn giữ nguyên)"
            text = (
                f"🎣 KHO MẪU HOOK MỞ ĐẦU ({len(saved_hooks)} mẫu)\n"
                f"Trạng thái: {st_line}\n\n"
                f"{listed}{more}\n\n"
                "💡 Bạn có thể viết có `[sp]` hoặc viết câu mẫu tự nhiên — AI sẽ giữ đúng khung câu và tự điền tên sản phẩm của từng video!"
            )
            toggle_lbl = "⏸ Tạm tắt (về AI tự viết)" if hook_bank_on else "▶️ Bật dùng Kho Mẫu"
            keyboard = [
                [InlineKeyboardButton(toggle_lbl, callback_data="vid:toggle_hook_bank")],
                [
                    InlineKeyboardButton("➕ Thêm mẫu Hook", callback_data="vid:edit_hook_opener"),
                    InlineKeyboardButton("🗑 Xóa bớt mẫu", callback_data="vid:sub:del_hook"),
                ],
                [InlineKeyboardButton("⚡ Nạp bộ Hook Giật Tít Bản Tin (4 mẫu)", callback_data="vid:add_news_hooks")],
                [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
            ]
        else:
            text = (
                "🎣 KHO MẪU HOOK MỞ ĐẦU (Đang trống)\n\n"
                "Hiện AI đang tự viết câu mở đầu đa dạng.\n\n"
                "💡 Tùy chọn thêm: bạn có thể nạp dần các mẫu Hook hay vào đây (vd: `Nhìn nhỏ vậy thôi chứ [sp] này làm được việc phết`), "
                "bot sẽ xoay vòng từng mẫu và AI tự điền đúng sản phẩm của mỗi video!"
            )
            keyboard = [
                [InlineKeyboardButton("➕ Thêm mẫu Hook đầu tiên", callback_data="vid:edit_hook_opener")],
                [InlineKeyboardButton("⚡ Nạp bộ Hook Giật Tít Bản Tin (4 mẫu)", callback_data="vid:add_news_hooks")],
                [InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:settings")],
            ]
        return text, InlineKeyboardMarkup(keyboard)

    if submenu == "del_hook":
        text = "🗑 CHỌN MẪU HOOK MUỐN XÓA:"
        keyboard = [
            [InlineKeyboardButton(f"❌ {i + 1}. {ln[:38]}{'…' if len(ln) > 38 else ''}", callback_data=f"vid:del_hook:{i}")]
            for i, ln in enumerate(saved_hooks[:15])
        ]
        if saved_hooks:
            keyboard.append([InlineKeyboardButton("🗑 Xóa toàn bộ kho mẫu", callback_data="vid:clear_hook_opener")])
        keyboard.append([InlineKeyboardButton("⬅️ Quay lại", callback_data="vid:sub:hook_opener")])
        return text, InlineKeyboardMarkup(keyboard)

    tpl_full = tpl_names.get(tpl, tpl)
    tpl_short = "Mẫu 1 Xanh" if tpl == "mau_1_xanh" else (tpl_full[:14] + "…" if len(tpl_full) > 15 else tpl_full)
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
    lofi_on = bool(prefs.get("with_lofi", False))
    lofi_btn = "🎵 Nhạc: Lo-fi" if lofi_on else "🎵 Nhạc: Tắt"
    lofi_line = "Lo-fi nhẹ" if lofi_on else "Tắt"
    preset_btn = f"🗂 Preset ({len(preset_names)})" if preset_names else "🗂 Preset kênh"
    preset_line = f"• Preset kênh: 📁 {active_preset}\n" if (active_preset and active_preset in ch_presets) else ""
    ask_active = _is_ask_sp_enabled(prefs)
    ask_btn = "❓ Hỏi SP: Bật" if ask_active else "❓ Hỏi SP: Tắt"
    ask_line = "Bật (hỏi kịch bản / SP)" if ask_active else "Tắt (AI tự viết)"
    script_style = prefs.get("script_style", "story")
    if script_style not in {"story", "review5"}:
        script_style = "story"
    style_line = "Kể chuyện (Bim Beauty)" if script_style == "story" else "Review trực diện"
    style_btn = "📖 Văn phong: Kể chuyện" if script_style == "story" else "📦 Văn phong: Review"
    text = (
        "🎛️ CÀI ĐẶT BOT EDIT VIDEO\n\n"
        f"{preset_line}"
        f"• Kiểu làm: {rm_names.get(rm, rm)}\n"
        f"• Văn phong: {style_line}\n"
        f"• Mẫu khung: {tpl_full}\n"
        f"• Giọng đọc: {voice_line} | Nhạc: {lofi_line}\n"
        f"{hook_line}"
        f"{sp_line}"
        f"• Khung phủ: {ov_names.get(ov, ov)} | Màu: {col_names.get(col, col)}\n"
        f"• Góc quay: {flip_names.get(flip, flip)} | Chuyển: {trans_names.get(trans, trans)}\n"
        f"• Hỏi mỗi video: {ask_line}"
    )
    keyboard = [
        [InlineKeyboardButton(f"🎯 Kiểu làm: {rm_names.get(rm, rm)}", callback_data="vid:sub:rm")],
        [
            InlineKeyboardButton(style_btn, callback_data="vid:toggle_script_style"),
            InlineKeyboardButton(hook_btn, callback_data="vid:sub:hook_opener"),
        ],
    ]
    if sp_info:
        keyboard.append([InlineKeyboardButton("🗑 Xóa thông tin SP đang lưu", callback_data="vid:clear_sp")])
    keyboard.extend([
        [
            InlineKeyboardButton(f"🧩 Khung: {tpl_short}", callback_data="vid:sub:tpl"),
            InlineKeyboardButton(f"🎨 Màu: {col_names.get(col, col)}", callback_data="vid:sub:col"),
        ],
        [
            InlineKeyboardButton(f"🖼 Phủ: {ov_names.get(ov, ov)}", callback_data="vid:sub:ov"),
            InlineKeyboardButton(f"✨ Chuyển: {trans_names.get(trans, trans)}", callback_data="vid:sub:trans"),
        ],
        [
            InlineKeyboardButton(f"🔄 Góc: {flip_names.get(flip, flip)}", callback_data="vid:sub:flip"),
            InlineKeyboardButton(lofi_btn, callback_data="vid:toggle_lofi"),
        ],
        [
            InlineKeyboardButton(f"🎙️ Giọng: {voice_btn_val}", callback_data="vid:sub:voice"),
            InlineKeyboardButton(preset_btn, callback_data="vid:sub:presets"),
        ],
        [
            InlineKeyboardButton(ask_btn, callback_data="vid:toggle_ask_sp"),
            InlineKeyboardButton("♻️ Đặt lại", callback_data="act:reset"),
        ],
    ])
    return text, InlineKeyboardMarkup(keyboard)


def _clear_manual_session(user_id: int) -> None:
    sess = MANUAL_SESSIONS.pop(user_id, None)
    if sess and sess.get("video_path"):
        Path(sess["video_path"]).unlink(missing_ok=True)


def _clear_review_session(user_id: int) -> None:
    sess = REVIEW_SESSIONS.pop(user_id, None)
    if sess and sess.get("video_path"):
        Path(sess["video_path"]).unlink(missing_ok=True)


def _clear_split2_waiting(user_id: int) -> None:
    item = SPLIT2_WAITING.pop(user_id, None)
    if item and item.get("path"):
        Path(item["path"]).unlink(missing_ok=True)


def _parse_caption_or_hook(
    caption: str, pending_hook: str, is_forwarded: bool = False
) -> tuple[str, str, float | None]:
    raw_cap = caption.strip()
    # Ignore auto-attached captions on forwarded/downloaded videos unless user explicitly prefixed a directive
    if is_forwarded and raw_cap and not re.match(
        r"^(?:sp|san\s*pham|sản\s*phẩm|mo\s*ta|mô\s*tả|info|thoại|thoai|script|kịch\s*bản|kich\s*ban|hook|tieude)\s*:",
        raw_cap,
        flags=re.IGNORECASE,
    ):
        raw_cap = ""

    text = raw_cap or pending_hook.strip()
    if not text:
        return "", "", None

    m_sp = re.match(
        r"^(?:sp|san\s*pham|sản\s*phẩm|mo\s*ta|mô\s*tả|info)\s*:\s*(.+)$",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if m_sp:
        return m_sp.group(1).strip(), "", None

    if re.match(
        r"^(?:thoại|thoai|script|kịch\s*bản|kich\s*ban)\s*:\s*(.+)$",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    ):
        return text, "", None

    m_manual = re.match(r"^(\d+(?:\.\d+)?)\s*\|\s*(.+)$", text, flags=re.DOTALL)
    if m_manual:
        return "", m_manual.group(2).strip(), float(m_manual.group(1))

    m_prefix = re.match(r"^(?:hook|tieude)\s*:\s*(.+)$", text, flags=re.IGNORECASE | re.DOTALL)
    if m_prefix:
        return "", m_prefix.group(1).strip(), None

    if ("{" in text and "}" in text) or pending_hook.strip():
        return "", text, None

    return "", "", None


def _bottom_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        [
            [KeyboardButton("🎛️ Chế độ & Cài đặt"), KeyboardButton("📊 Hàng chờ")],
            [KeyboardButton("🎯 Kiểu làm video"), KeyboardButton("🧩 Mẫu khung")],
            [KeyboardButton("🔽 Ẩn bàn phím")],
        ],
        resize_keyboard=True,
        is_persistent=True,
    )


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    prefs = _get_prefs(update.effective_user.id)
    text, markup = _build_video_settings_card(prefs)
    await update.message.reply_text("⚡ Thanh điều khiển nhanh đã sẵn sàng ở dưới.", reply_markup=_bottom_keyboard())
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    prefs = _get_prefs(update.effective_user.id)
    text, markup = _build_video_settings_card(prefs)
    await update.message.reply_text("⚡ Thanh điều khiển nhanh đã sẵn sàng ở dưới.", reply_markup=_bottom_keyboard())
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_myid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id if update.effective_user else None
    if uid is not None:
        await update.message.reply_text(f"Telegram User ID của bạn là: {uid}")


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    uid = update.effective_user.id
    my_waiting = sum(1 for v in PENDING_SP.values() if v.get("user_id") == uid)
    today = date.today().isoformat()
    done_today = int(DAILY_STATS.get("done", 0)) if DAILY_STATS.get("day") == today else 0
    fail_today = int(DAILY_STATS.get("failed", 0)) if DAILY_STATS.get("day") == today else 0
    free_gb, total_gb = _disk_free_gb()
    disk_warn = " ⚠️ ĐĨA THẤP!" if free_gb < 3.0 else ""
    await update.message.reply_text(
        "📊 SỨC KHỎE & HÀNG CHỜ BOT\n"
        f"• Đang phân tích AI: {ACTIVE_TASKS} tác vụ\n"
        f"• Đang đợi / render video: {QUEUED_COUNT} video\n"
        f"• Chờ bạn chọn kịch bản: {my_waiting} video\n"
        f"• Hôm nay: ✅ {done_today} xong | ❌ {fail_today} lỗi\n"
        f"• Ổ đĩa VPS: còn {free_gb:.1f} GB / {total_gb:.1f} GB{disk_warn}"
    )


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
    prefs = _get_prefs(update.effective_user.id)
    prefs["overlay_mode"] = mapping[val]
    _save_prefs()
    text, markup = _build_video_settings_card(prefs)
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_hook(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    raw = " ".join(context.args).strip() if context.args else ""
    prefs = _get_prefs(update.effective_user.id)
    if not raw or raw.lower() == "auto":
        prefs["pending_hook"] = ""
        _save_prefs()
        await update.message.reply_text("Đã chuyển về chế độ AI tự viết tiêu đề Hook.")
        return
    prefs["pending_hook"] = raw
    _save_prefs()
    await update.message.reply_text(f"Đã lưu tiêu đề Hook cho video tiếp theo:\n{raw}")


async def cmd_preset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    val = (context.args[0] if context.args else "").strip()
    if val not in {"natural_warm", "dark_matte"}:
        await update.message.reply_text("Chọn 1 trong: natural_warm (sáng tự nhiên), dark_matte")
        return
    prefs = _get_prefs(update.effective_user.id)
    prefs["color_preset"] = val
    _save_prefs()
    text, markup = _build_video_settings_card(prefs)
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_template(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    val = (context.args[0] if context.args else "").strip()
    if not val or not (ROOT / "assets" / "templates" / val / "config.json").exists():
        await update.message.reply_text("Không tìm thấy template trong assets/templates/")
        return
    _get_prefs(update.effective_user.id)["template"] = val
    _save_prefs()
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


async def cmd_savehook(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    user_id = update.effective_user.id
    prefs = _get_prefs(user_id)
    HOOK_OPENER_WAITING.discard(user_id)
    full_text = (update.message.text or "").strip()
    m = re.match(r"^/savehook(?:@\S+)?\s*(.*)$", full_text, flags=re.IGNORECASE | re.DOTALL)
    raw = m.group(1).strip() if m else ""
    if not raw:
        t, mk = _build_video_settings_card(prefs, submenu="hook_opener")
        await update.message.reply_text(t, reply_markup=mk)
        return
    if raw.lower() in {"off", "tat", "tắt", "0"}:
        prefs["use_hook_bank"] = False
        _save_prefs()
        await update.message.reply_text("⏸ Đã tạm tắt Kho Mẫu Hook (chuyển về AI tự viết, các mẫu đã lưu vẫn giữ nguyên).")
        return
    if raw.lower() in {"on", "bat", "bật", "1"}:
        if not _saved_hook_lines(prefs):
            await update.message.reply_text("Kho Mẫu Hook đang trống, bạn gửi `/savehook <mẫu câu>` để thêm trước nhé.")
            return
        prefs["use_hook_bank"] = True
        _save_prefs()
        await update.message.reply_text(f"▶️ Đã bật Kho Mẫu Hook ({len(_saved_hook_lines(prefs))} mẫu — AI tự điền tên SP theo từng video).")
        return
    if raw.lower() in {"clear", "xoa", "xóa"}:
        prefs["saved_hook_opener"] = ""
        prefs["saved_hook_idx"] = 0
        prefs["use_hook_bank"] = False
        _save_prefs()
        await update.message.reply_text("🗑 Đã xóa toàn bộ Kho Mẫu Hook.")
        return
    added, total = _append_hook_lines(prefs, raw)
    mk = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🎣 Xem Kho Mẫu", callback_data="vid:sub:hook_opener"),
            InlineKeyboardButton("🎛️ Mở Menu", callback_data="vid:settings"),
        ]
    ])
    await update.message.reply_text(
        f"✅ Đã thêm {added} mẫu Hook mới (tổng kho: {total} mẫu, đã tự BẬT).\n"
        "👉 Mỗi video bot sẽ tự xoay 1 mẫu và AI tự điền đúng tên sản phẩm cho mượt!",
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
    voice_val = prefs.get("voice", "the_anh_28")
    if voice_val == "random":
        voice_val = random.choice(RANDOM_VOICE_POOL)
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
        "--voice", voice_val,
        "--template", prefs["template"],
        "--color-preset", prefs["color_preset"],
        "--overlay-mode", prefs["overlay_mode"],
        "--layout-mode", "split_2" if prefs.get("run_mode") == "split_2" else "single",
        "--flip-mode", prefs.get("flip_mode", "off"),
        "--transition", prefs.get("transition", "zoomin"),
    ]
    if prefs.get("with_lofi"):
        cmd.append("--with-lofi")
    if plan.get("extra_paths"):
        cmd.append("--extra-inputs")
        cmd.extend(str(p) for p in plan["extra_paths"])
    if plan.get("hook_video_index") is not None:
        cmd.extend(["--hook-video-index", str(plan["hook_video_index"])])
    if plan.get("subject_y_pct") is not None:
        cmd.extend(["--subject-y-pct", str(plan["subject_y_pct"])])
    if plan.get("hook_y_pct") is not None:
        cmd.extend(["--hook-y-pct", str(plan["hook_y_pct"])])
    if plan.get("frame_zoom") is not None:
        cmd.extend(["--frame-zoom", str(plan["frame_zoom"])])
    if plan.get("cn_sub_y_pct") is not None and float(plan["cn_sub_y_pct"]) < 0.99:
        cmd.extend(["--cn-sub-y-pct", str(plan["cn_sub_y_pct"])])
    if plan.get("has_top_watermark"):
        cmd.append("--has-top-watermark")
    if plan.get("can_reorder") is False:
        cmd.append("--no-reorder-scenes")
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

    popen_kwargs: dict = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
    }
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True
    proc = subprocess.Popen(cmd, **popen_kwargs)
    out_lines: list[str] = []
    timed_out = {"v": False}

    def _kill_on_timeout() -> None:
        timed_out["v"] = True
        _kill_proc_tree(proc)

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
        _kill_proc_tree(proc)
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
        tpl_id = prefs.get("template", "mau_1_xanh")
        channel_folder = {
            "mau_1_xanh": "Kenh 1 - Thien Review",
            "mau_4_vang_kem": "Kenh 2 - Thu Review",
        }.get(tpl_id, tpl_id)
        if progress_cb is not None:
            progress_cb(f"Đang tải video & audio lên Google Drive ({channel_folder})...")
        try:
            target_folder_id = get_or_create_subfolder(folder_id, channel_folder)
        except Exception:
            target_folder_id = folder_id
        public_link = os.getenv("GDRIVE_PUBLIC_LINK", "true").strip().lower() in {"1", "true", "yes"}
        drive_info = upload_to_drive(mp4_path, target_folder_id, public_link=public_link)
        drive_info["channel_folder"] = channel_folder
        if audio_path and audio_path.exists():
            audio_drive = upload_to_drive(audio_path, target_folder_id, public_link=public_link)
            drive_info["audio_webViewLink"] = audio_drive.get("webViewLink", "")

    return mp4_path, audio_path, thumb_path, drive_info


def _cache_reroll_job(user_id: int, src_path: Path, plan: dict) -> str:
    """Keep a 20-minute copy of source clip(s) (max 3 per user) for one-click script reroll."""
    now = time.time()
    for k in [k for k, v in REROLLED_JOBS.items() if now - v.get("ts", 0) > REROLL_TTL_SEC]:
        old = REROLLED_JOBS.pop(k, None)
        if old:
            for p in old.get("paths", []):
                Path(p).unlink(missing_ok=True)
    mine = sorted([(k, v) for k, v in REROLLED_JOBS.items() if v.get("user_id") == user_id], key=lambda kv: kv[1].get("ts", 0))
    while len(mine) >= REROLL_MAX_PER_USER:
        old_k, old_v = mine.pop(0)
        REROLLED_JOBS.pop(old_k, None)
        for p in old_v.get("paths", []):
            Path(p).unlink(missing_ok=True)
    rid = f"{user_id}_{int(now * 1000) % 10000000}"
    MANUAL_STAGING_DIR.mkdir(parents=True, exist_ok=True)
    raw_paths = [src_path] + [Path(p) for p in (plan.get("extra_paths") or [])]
    cached_paths: list[str] = []
    for idx, p in enumerate(raw_paths):
        if p.exists():
            dst = MANUAL_STAGING_DIR / f"reroll_{rid}_{idx}.mp4"
            shutil.copy2(p, dst)
            cached_paths.append(str(dst))
    if not cached_paths:
        return ""
    REROLLED_JOBS[rid] = {
        "user_id": user_id,
        "paths": cached_paths,
        "hint": str(plan.get("_hint", "")),
        "custom_hook": str(plan.get("_custom_hook", "")),
        "manual_start": plan.get("_manual_start"),
        "ts": now,
    }
    return rid


def _build_tiktok_hashtags(plan: dict) -> str:
    tags = ["#giadungthongminh", "#meohaydoisong", "#reviewthat"]
    slug = str(plan.get("title_slug", "")).strip()
    if slug and slug not in {"video_auto", "custom_hook_video", "reup_color_only", "voice_custom_video"}:
        clean_tag = re.sub(r"[^a-z0-9]", "", slug.lower())[:24]
        if len(clean_tag) >= 4:
            tags.insert(0, f"#{clean_tag}")
    return " ".join(tags[:4])


async def _enqueue_render_plan(
    reply_target,
    user_id: int,
    src_path: Path,
    plan: dict,
    cleanup_src: bool = False,
    ticket: int | None = None,
    status_msg=None,
    prefs_snapshot: dict | None = None,
) -> None:
    global QUEUED_COUNT
    prefs = dict(prefs_snapshot if prefs_snapshot is not None else _get_prefs(user_id))

    ok_disk, free_gb = _ensure_disk_space(1.0)
    if not ok_disk:
        _record_stat(False)
        warn_txt = f"❌ Ổ đĩa VPS sắp đầy (chỉ còn {free_gb:.2f} GB trống), tạm dừng render để tránh lỗi hệ thống. Hãy dọn đĩa trên VPS."
        if status_msg is not None:
            try:
                await status_msg.edit_text(warn_txt)
            except Exception:
                await reply_target.reply_text(warn_txt)
        else:
            await reply_target.reply_text(warn_txt)
        if cleanup_src:
            src_path.unlink(missing_ok=True)
            for ep in (plan.get("extra_paths") or []):
                Path(ep).unlink(missing_ok=True)
        return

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
            reroll_id = await asyncio.to_thread(_cache_reroll_job, user_id, src_path, plan) if not plan.get("commentary_audio") else ""
            spoken_parts = [x for x in (plan.get("voice_text", "").strip(), plan.get("commentary", "").strip()) if x]
            spoken_full = " ".join(spoken_parts).strip()
            hashtags = _build_tiktok_hashtags(plan)
            caption_lines = [f"🏷️ Thẻ: {plan.get('hook_text', '')}"]
            if spoken_full:
                caption_lines.append(f"🎙️ Thoại: {spoken_full}")
            caption_lines.append(f"{hashtags}")
            caption_lines.append(f"⚙️ {prefs['overlay_mode']} | Hook {plan.get('hook_start', 0)}s | {prefs['color_preset']} | {size_mb:.1f}MB")
            caption = "\n".join(caption_lines)
            btn_rows = []
            if reroll_id:
                btn_rows.append([InlineKeyboardButton("🔄 Dựng lại kịch bản khác", callback_data=f"reroll:{reroll_id}")])
            btn_rows.append([InlineKeyboardButton("🎛️ Đổi chế độ (/menu)", callback_data="act:menu")])
            menu_markup = InlineKeyboardMarkup(btn_rows)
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
                max_tg_upload_mb = 500.0 if os.getenv("TELEGRAM_API_BASE_URL", "").strip() else 48.0
                if size_mb > max_tg_upload_mb:
                    await status.edit_text(f"File {size_mb:.1f}MB vượt {int(max_tg_upload_mb)}MB, đang nén nhẹ để gửi Telegram...")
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
            _record_stat(True)
            await status.delete()
    except asyncio.TimeoutError:
        _record_stat(False)
        await status.edit_text("❌ Lỗi: Render hoặc tải lên Google Drive quá thời gian, đã hủy để không treo hàng chờ. Gửi lại video giúp mình nhé.")
    except Exception as exc:
        _record_stat(False)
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
        "story": "Kể chuyện đời thường (Bim Beauty)",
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
            parts_cb = data.split(":", 2)
            action_cb = parts_cb[1] if len(parts_cb) > 1 else ""
            pid = parts_cb[2] if len(parts_cb) > 2 else ""
            pend = PENDING_SP.get(pid)
            if not pend or pend.get("user_id") != user.id:
                await query.edit_message_text("Video chờ đã hết hạn hoặc đã xử lý, bạn gửi lại video nhé.")
                return
            seq = pend["seq"]
            back_row = [
                InlineKeyboardButton("⏭️ AI tự viết", callback_data=f"sp:skip:{pid}"),
                InlineKeyboardButton("⬅️ Chọn lại", callback_data=f"sp:back:{pid}"),
            ]
            if action_cb == "script":
                pend["waiting"] = "script"
                pend["waiting_since"] = time.time()
                await query.edit_message_text(
                    f"✍️ Video #{seq}: nhắn kịch bản lời thoại vào đây, bot đọc NGUYÊN VĂN suốt video.\n"
                    "(Đang chờ nhiều video thì bấm Trả lời vào tin nhắn này rồi gửi kịch bản.)",
                    reply_markup=InlineKeyboardMarkup([back_row]),
                )
                return
            if action_cb == "enter":
                pend["waiting"] = "sp"
                pend["waiting_since"] = time.time()
                await query.edit_message_text(
                    f"📝 Video #{seq}: nhắn tên + mô tả sản phẩm vào đây, AI viết lời thoại bám đúng mô tả.\n"
                    "(Đang chờ nhiều video thì bấm Trả lời vào tin nhắn này rồi gửi mô tả.)",
                    reply_markup=InlineKeyboardMarkup([back_row]),
                )
                return
            if action_cb == "back":
                pend["waiting"] = ""
                await query.edit_message_text(f"📥 Video #{seq} — chọn cách làm lời thoại:", reply_markup=_ask_markup(pid))
                return
            if action_cb in {"skip", "skip_off"}:
                if action_cb == "skip_off":
                    prefs["ask_sp"] = False
                    if prefs.get("run_mode") == "ai_review_sp":
                        prefs["run_mode"] = "ai_review"
                    _save_prefs()
                pend = _discard_pending_sp(pid, delete_files=False)
                await query.edit_message_text(
                    f"🔕 Video #{seq}: đã tắt hỏi cho các video sau — AI tự viết lời thoại."
                    if action_cb == "skip_off" else f"⏭️ Video #{seq}: AI tự viết lời thoại."
                )
                await _run_ai_pipeline(pend["msg"], user.id, pend["paths"], pend["hint"], pend["custom_hook"], pend["manual_start"])
                return
            return
        if data.startswith("vid:"):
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
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_rm:"):
                new_rm = action.split(":", 1)[1]
                prefs["run_mode"] = new_rm
                if new_rm == "ai_review_sp":
                    prefs["ask_sp"] = True
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "toggle_ask_sp":
                new_ask = not _is_ask_sp_enabled(prefs)
                prefs["ask_sp"] = new_ask
                if not new_ask and prefs.get("run_mode") == "ai_review_sp":
                    prefs["run_mode"] = "ai_review"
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
            if action == "edit_hook_opener":
                PRESET_NAME_WAITING.discard(user.id)
                HOOK_OPENER_WAITING.add(user.id)
                mk = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Hủy", callback_data="vid:cancel_hook_opener")]])
                await query.edit_message_text(
                    "➕ Nhắn 1 hoặc nhiều mẫu Hook muốn BỔ SUNG vào kho (mỗi dòng 1 mẫu — không ghi đè mẫu cũ):\n\n"
                    "• Có thể dùng `[sp]` để AI điền sản phẩm, hoặc viết câu mẫu tự nhiên bất kỳ.\n"
                    "• Ví dụ:\n"
                    "`Nhìn nhỏ vậy thôi chứ [sp] này làm được việc phết`\n"
                    "`Thử đổi sang [sp] này đi, đỡ tốn công hơn hẳn`",
                    reply_markup=mk,
                )
                return
            if action == "toggle_hook_bank":
                if _saved_hook_lines(prefs):
                    prefs["use_hook_bank"] = not bool(prefs.get("use_hook_bank", False))
                    _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="hook_opener")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "add_news_hooks":
                news_pack = "\n".join([
                    "Chia buồn cho ai còn đang loay hoay cách cũ, giờ người ta chuyển hết sang [sp] này rồi.",
                    "Vứt ngay đồ cũ lỉnh kỉnh đi, thử đúng một lần [sp] này là thấy nhàn hơn hẳn.",
                    "Khó tin thật sự, nhìn nhỏ gọn vậy mà [sp] này xử lý gọn băng trong vài giây.",
                    "Đổi gấp sang [sp] này đi mọi người, chứ dùng kiểu cũ vừa tốn công vừa bực mình.",
                ])
                _append_hook_lines(prefs, news_pack)
                t, m = _build_video_settings_card(prefs, submenu="hook_opener")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("del_hook:"):
                lines_h = _saved_hook_lines(prefs)
                try:
                    idx_h = int(action.split(":", 1)[1])
                except ValueError:
                    idx_h = -1
                if 0 <= idx_h < len(lines_h):
                    lines_h.pop(idx_h)
                    prefs["saved_hook_opener"] = "\n".join(lines_h)
                    prefs["saved_hook_idx"] = 0
                    if not lines_h:
                        prefs["use_hook_bank"] = False
                    _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="del_hook" if lines_h else "hook_opener")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "cancel_hook_opener":
                HOOK_OPENER_WAITING.discard(user.id)
                t, m = _build_video_settings_card(prefs, submenu="hook_opener")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "clear_hook_opener":
                HOOK_OPENER_WAITING.discard(user.id)
                prefs["saved_hook_opener"] = ""
                prefs["saved_hook_idx"] = 0
                prefs["use_hook_bank"] = False
                _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="hook_opener")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_voice:"):
                v_val = action.split(":", 1)[1]
                if v_val in VOICE_LABELS:
                    prefs["voice"] = v_val
                    _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "toggle_lofi":
                prefs["with_lofi"] = not bool(prefs.get("with_lofi", False))
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "toggle_script_style":
                cur_st = prefs.get("script_style", "story")
                prefs["script_style"] = "review5" if cur_st == "story" else "story"
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "add_preset":
                HOOK_OPENER_WAITING.discard(user.id)
                PRESET_NAME_WAITING.add(user.id)
                mk = InlineKeyboardMarkup([[InlineKeyboardButton("⬅️ Hủy", callback_data="vid:cancel_preset")]])
                await query.edit_message_text(
                    "💾 Nhắn tên Preset kênh muốn lưu (vd: `Gia Dụng`, `Mỹ Phẩm`, `Reels FB`):\n\n"
                    "(Nếu trùng tên cũ, bot sẽ cập nhật đè cấu hình mới cho kênh đó.)",
                    reply_markup=mk,
                )
                return
            if action == "cancel_preset":
                PRESET_NAME_WAITING.discard(user.id)
                t, m = _build_video_settings_card(prefs, submenu="presets")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("apply_preset:"):
                ch_presets = prefs.get("channel_presets") if isinstance(prefs.get("channel_presets"), dict) else {}
                pnames = sorted(ch_presets.keys())
                try:
                    idx_p = int(action.split(":", 1)[1])
                except ValueError:
                    idx_p = -1
                if 0 <= idx_p < len(pnames):
                    pname = pnames[idx_p]
                    snap = ch_presets.get(pname) or {}
                    for k in CHANNEL_PRESET_KEYS:
                        if k in snap:
                            prefs[k] = snap[k]
                    prefs["saved_hook_idx"] = 0
                    prefs["active_preset"] = pname
                    _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("del_preset:"):
                ch_presets = prefs.get("channel_presets") if isinstance(prefs.get("channel_presets"), dict) else {}
                pnames = sorted(ch_presets.keys())
                try:
                    idx_p = int(action.split(":", 1)[1])
                except ValueError:
                    idx_p = -1
                if 0 <= idx_p < len(pnames):
                    pname = pnames[idx_p]
                    ch_presets.pop(pname, None)
                    if prefs.get("active_preset") == pname:
                        prefs["active_preset"] = ""
                    _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="presets")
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
                job_prefs = dict(prefs)
                job_prefs["overlay_mode"] = "off"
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
                await _enqueue_render_plan(query.message, user.id, src_path, plan, cleanup_src=True, prefs_snapshot=job_prefs)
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
        elif data.startswith("reroll:"):
            rid = data.split(":", 1)[1]
            entry = REROLLED_JOBS.get(rid)
            if not entry or entry.get("user_id") != user.id:
                await query.answer("Video nguồn đã hết hạn (sau 20 phút), bạn gửi lại video nhé.", show_alert=True)
                return
            src_list = [Path(p) for p in entry.get("paths", []) if Path(p).exists()]
            if not src_list:
                REROLLED_JOBS.pop(rid, None)
                await query.answer("Video nguồn đã bị dọn, bạn gửi lại video nhé.", show_alert=True)
                return
            await query.answer("Đang viết kịch bản mới và dựng lại...")
            work_paths: list[Path] = []
            for idx_w, sp in enumerate(src_list):
                wp = MANUAL_STAGING_DIR / f"rrwork_{user.id}_{int(time.time()*1000)}_{idx_w}.mp4"
                shutil.copy2(sp, wp)
                work_paths.append(wp)
            _spawn_bg_task(
                _run_ai_pipeline(
                    query.message,
                    user.id,
                    work_paths,
                    entry.get("hint", ""),
                    entry.get("custom_hook", ""),
                    entry.get("manual_start"),
                )
            )
            return
        elif data == "act:menu":
            text, markup = _build_video_settings_card(prefs)
            await query.message.reply_text(text, reply_markup=markup)
        elif data == "act:help":
            text, markup = _build_video_settings_card(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "act:reset":
            _clear_manual_session(user.id)
            _clear_review_session(user.id)
            _clear_split2_waiting(user.id)
            _discard_all_pending_for_user(user.id)
            HOOK_OPENER_WAITING.discard(user.id)
            PRESET_NAME_WAITING.discard(user.id)
            saved_presets = prefs.get("channel_presets") if isinstance(prefs.get("channel_presets"), dict) else {}
            USER_PREFS.pop(user.id, None)
            fresh = _get_prefs(user.id)
            if saved_presets:
                fresh["channel_presets"] = saved_presets
            _save_prefs()
            text, markup = _build_video_settings_card(fresh)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "split2:cancel":
            _clear_split2_waiting(user.id)
            await query.edit_message_text("❌ Đã hủy chờ ghép 2 video song song.")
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
            if prefs["commentary_mode"] in {"full", "story", "review5", "voice"}:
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
                st = prefs.get("script_style", "story")
                c_style = st if prefs["commentary_mode"] in {"story", "review5"} else "funny"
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

    # Bottom persistent ReplyKeyboard shortcuts (checked before any pending text capture)
    if txt == "🎛️ Chế độ & Cài đặt":
        t, m = _build_video_settings_card(prefs)
        await update.message.reply_text(t, reply_markup=m)
        return
    if txt == "📊 Hàng chờ":
        await cmd_status(update, context)
        return
    if txt == "🎯 Kiểu làm video":
        t, m = _build_video_settings_card(prefs, submenu="rm")
        await update.message.reply_text(t, reply_markup=m)
        return
    if txt == "🧩 Mẫu khung":
        t, m = _build_video_settings_card(prefs, submenu="tpl")
        await update.message.reply_text(t, reply_markup=m)
        return
    if txt == "🔽 Ẩn bàn phím":
        await update.message.reply_text("Đã thu gọn thanh nút. Gõ /menu để mở lại bất cứ lúc nào.", reply_markup=ReplyKeyboardRemove())
        return

    # 0a. Saving a named channel preset from /menu -> Preset kênh
    if user.id in PRESET_NAME_WAITING:
        PRESET_NAME_WAITING.discard(user.id)
        pname = re.sub(r"\s+", " ", txt).strip()[:40]
        if not pname:
            await update.message.reply_text("Tên Preset không hợp lệ, hãy thử lại trong /menu -> Preset kênh.")
            return
        ch_presets = prefs.get("channel_presets")
        if not isinstance(ch_presets, dict):
            ch_presets = {}
            prefs["channel_presets"] = ch_presets
        if pname not in ch_presets and len(ch_presets) >= 12:
            await update.message.reply_text("⚠️ Đã đạt giới hạn tối đa 12 Preset kênh. Hãy xóa bớt Preset cũ rồi lưu mới nhé.")
            return
        ch_presets[pname] = {k: prefs.get(k) for k in CHANNEL_PRESET_KEYS}
        prefs["active_preset"] = pname
        _save_prefs()
        mk = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🗂 Mở Preset kênh", callback_data="vid:sub:presets"),
                InlineKeyboardButton("🎛️ Mở Menu", callback_data="vid:settings"),
            ]
        ])
        await update.message.reply_text(
            f"✅ Đã lưu Preset kênh: 📁 {pname}\n"
            "Lần sau chỉ cần bấm vào tên kênh trong 🗂 Preset kênh là đổi toàn bộ cấu hình trong 1 chạm!",
            reply_markup=mk,
        )
        return

    # 0b. Appending new hook template(s) into user's hook bank from /menu -> Hook mở đầu
    if user.id in HOOK_OPENER_WAITING:
        HOOK_OPENER_WAITING.discard(user.id)
        if txt.lower() in {"off", "tat", "tắt", "0"}:
            prefs["use_hook_bank"] = False
            _save_prefs()
            await update.message.reply_text("⏸ Đã tạm tắt Kho Mẫu Hook (về chế độ AI tự viết).")
            return
        added, total = _append_hook_lines(prefs, txt)
        mk = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("➕ Thêm mẫu nữa", callback_data="vid:edit_hook_opener"),
                InlineKeyboardButton("🎣 Xem Kho Mẫu", callback_data="vid:sub:hook_opener"),
            ],
            [InlineKeyboardButton("🎛️ Mở Menu", callback_data="vid:settings")],
        ])
        await update.message.reply_text(
            f"✅ Đã bổ sung {added} mẫu Hook mới (tổng kho: {total} mẫu, đã tự BẬT).\n"
            "👉 Khi gửi video, AI sẽ tự xoay mẫu trong kho và điền đúng tên sản phẩm vào khung câu!",
            reply_markup=mk,
        )
        return

    # 0. Script / product info for a video waiting on the per-video prompt
    reply_to = update.message.reply_to_message.message_id if update.message.reply_to_message else None
    pid = _pick_pending_for_text(user.id, reply_to)
    if pid:
        pend = _discard_pending_sp(pid, delete_files=False)
        body = txt[:3500]
        m_script = re.match(r"^(?:thoại|thoai|script|kịch\s*bản|kich\s*ban)\s*:\s*(.+)$", body, flags=re.IGNORECASE | re.DOTALL)
        is_script = pend.get("waiting") == "script" or bool(m_script)
        if m_script:
            body = m_script.group(1).strip()
        try:
            await pend["prompt_msg"].edit_text(
                f"✅ Video #{pend['seq']}: đã nhận kịch bản, bot sẽ đọc nguyên văn." if is_script
                else f"✅ Video #{pend['seq']}: đã nhận thông tin sản phẩm, AI sẽ bám đúng mô tả này."
            )
        except Exception:
            pass
        if is_script:
            await _run_ai_pipeline(
                pend["msg"], user.id, pend["paths"], pend["hint"], pend["custom_hook"], pend["manual_start"], script=body,
            )
        else:
            hint = f"{body}\n{pend['hint']}".strip() if pend["hint"] else body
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
            if prefs["commentary_mode"] in {"full", "story", "review5", "voice"}:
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
        if prefs["commentary_mode"] in {"full", "story", "review5", "voice"}:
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
    msg, user_id: int, paths: list[Path], hint: str, custom_hook: str, manual_start: float | None,
    script: str = "",
) -> None:
    """AI review/rewrite/hook_auto pipeline for 1 video or an album: analyze -> render.

    `script`: user-written voiceover read word-for-word (AI only writes the card/hook around it).
    """
    job_prefs = dict(_get_prefs(user_id))
    run_mode = job_prefs.get("run_mode", "ai_review")
    is_comm = run_mode in {"ai_review", "ai_review_sp", "ai_rewrite", "split_2"}
    st = job_prefs.get("script_style", "story")
    if st not in {"story", "review5"}:
        st = "story"
    c_style = "rewrite" if run_mode == "ai_rewrite" else (st if is_comm else "funny")
    job_prefs["commentary_mode"] = c_style if is_comm else "hook"
    if job_prefs["overlay_mode"] == "off":
        job_prefs["overlay_mode"] = "full" if is_comm else "hook_3s"
    exact_script = script.strip() or _extract_exact_script(hint)
    if script.strip():
        hint = (
            "Người dùng đã tự viết sẵn lời thoại sẽ được đọc NGUYÊN VĂN suốt video. "
            f"Viết tiêu đề thẻ và chọn cảnh khớp đúng nội dung lời thoại này: {script.strip()}\n{hint}"
        ).strip()
    n = len(paths)
    label = f"Album {n} video" if n > 1 else "video"
    ticket, ahead = _claim_task_ticket()
    if ahead > 0:
        dl_msg = await msg.reply_text(f"⏳ Đang chờ lượt (còn {ahead} video phía trước)...")
    else:
        dl_msg = await msg.reply_text(f"🤖 Đang xử lý {label}...")
    cancel_ev = threading.Event()
    try:
        async with ANALYSIS_LOCK:
            if ahead > 0:
                try:
                    await dl_msg.edit_text(f"🤖 Đến lượt — đang xử lý {label}...")
                except Exception:
                    pass
            saved_vh = "" if exact_script else _next_saved_hook_opener(user_id)
            l_mode = "split_2" if run_mode == "split_2" else "single"
            plan = await asyncio.wait_for(
                asyncio.to_thread(analyze_videos, paths, hint, custom_hook, is_comm, c_style, cancel_ev, saved_vh, l_mode),
                timeout=ANALYSIS_TIMEOUT_BASE + 60 * n,
            )
        if exact_script:
            plan["commentary"] = exact_script
            plan["skip_hook_voice"] = True
        if manual_start is not None:
            plan["hook_start"] = manual_start
        if n > 1:
            plan["extra_paths"] = [str(p) for p in paths[1:]]
        plan["_hint"] = hint
        plan["_custom_hook"] = custom_hook
        plan["_manual_start"] = manual_start
        await _enqueue_render_plan(
            msg, user_id, paths[0], plan,
            cleanup_src=True, ticket=ticket, status_msg=dl_msg, prefs_snapshot=job_prefs,
        )
    except asyncio.TimeoutError:
        cancel_ev.set()
        _record_stat(False)
        for p in paths:
            p.unlink(missing_ok=True)
        await dl_msg.edit_text("❌ Lỗi: Quá thời gian phân tích AI (Gemini quá tải ở cả key chính lẫn key dự phòng), đã tự hủy để không treo hàng chờ. Gửi lại video sau ít phút giúp mình nhé.")
    except Exception as exc:
        cancel_ev.set()
        _record_stat(False)
        for p in paths:
            p.unlink(missing_ok=True)
        await dl_msg.edit_text(f"❌ Lỗi xử lý {label}: {exc}")
    finally:
        cancel_ev.set()
        _release_task_ticket()


def _discard_pending_sp(pid: str, delete_files: bool = True) -> dict | None:
    pend = PENDING_SP.pop(pid, None)
    if not pend:
        return None
    task = pend.get("task")
    if task and not task.done() and task is not asyncio.current_task():
        task.cancel()
    if delete_files:
        for p in pend["paths"]:
            Path(p).unlink(missing_ok=True)
    return pend


def _discard_all_pending_for_user(user_id: int) -> None:
    for pid in [k for k, v in PENDING_SP.items() if v.get("user_id") == user_id]:
        _discard_pending_sp(pid)


def _pick_pending_for_text(user_id: int, reply_to_msg_id: int | None) -> str | None:
    """Which waiting video a typed message belongs to: replied prompt > video waiting for text > newest prompt."""
    mine = [(k, v) for k, v in PENDING_SP.items() if v.get("user_id") == user_id]
    if not mine:
        return None
    if reply_to_msg_id is not None:
        for k, v in mine:
            pm = v.get("prompt_msg")
            if pm is not None and pm.message_id == reply_to_msg_id:
                return k
            if v["msg"].message_id == reply_to_msg_id:
                return k
    waiting = [(k, v) for k, v in mine if v.get("waiting") in {"script", "sp"}]
    if waiting:
        return max(waiting, key=lambda kv: kv[1].get("waiting_since", 0.0))[0]
    return max(mine, key=lambda kv: kv[1]["seq"])[0]


async def _sp_auto_skip(pid: str) -> None:
    await asyncio.sleep(SP_PROMPT_TIMEOUT)
    pend = _discard_pending_sp(pid, delete_files=False)
    if not pend:
        return
    try:
        await pend["prompt_msg"].edit_text(f"⏭️ Video #{pend['seq']}: không thấy trả lời, AI tự viết lời thoại.")
    except Exception:
        pass
    await _run_ai_pipeline(pend["msg"], pend["user_id"], pend["paths"], pend["hint"], pend["custom_hook"], pend["manual_start"])


def _ask_markup(pid: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ Nhập kịch bản (đọc nguyên văn)", callback_data=f"sp:script:{pid}")],
        [InlineKeyboardButton("📝 Nhập thông tin SP", callback_data=f"sp:enter:{pid}")],
        [
            InlineKeyboardButton("⏭️ AI tự viết", callback_data=f"sp:skip:{pid}"),
            InlineKeyboardButton("🔕 Bỏ hỏi từ sau", callback_data=f"sp:skip_off:{pid}"),
        ],
    ])


async def _ask_product_info(
    msg, user_id: int, paths: list[Path], hint: str, custom_hook: str, manual_start: float | None
) -> None:
    """Ask per video: user script, product info, or let AI write. Several videos can wait at once."""
    global PENDING_SEQ
    PENDING_SEQ += 1
    seq = PENDING_SEQ
    pid = f"{user_id}_{seq}"
    n = len(paths)
    others = sum(1 for v in PENDING_SP.values() if v.get("user_id") == user_id)
    note = f"\n(Đang có thêm {others} video khác chờ bạn chọn — mỗi video xử lý riêng, lần lượt.)" if others else ""
    prompt_msg = await msg.reply_text(
        f"📥 Video #{seq} ({'Album ' + str(n) + ' video' if n > 1 else '1 video'}) — chọn cách viết thoại:{note}",
        reply_markup=_ask_markup(pid),
    )
    PENDING_SP[pid] = {
        "seq": seq,
        "user_id": user_id,
        "paths": paths,
        "msg": msg,
        "hint": hint,
        "custom_hook": custom_hook,
        "manual_start": manual_start,
        "prompt_msg": prompt_msg,
        "waiting": "",
        "waiting_since": 0.0,
        "task": _spawn_bg_task(_sp_auto_skip(pid)),
    }


async def _process_media_group_after_delay(group_id: str) -> None:
    await asyncio.sleep(3.5)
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

    if run_mode in {"ai_review", "ai_review_sp", "ai_rewrite", "hook_auto", "split_2"} and not custom_hook and manual_start is None:
        if run_mode == "split_2":
            _clear_split2_waiting(user_id)
        if _is_ask_sp_enabled(prefs) and not str(buf.get("cap_hint", "")).strip():
            await _ask_product_info(msg, user_id, paths, hint, custom_hook, manual_start)
        else:
            await _run_ai_pipeline(msg, user_id, paths, hint, custom_hook, manual_start)
        return

    job_prefs = dict(prefs)
    st = job_prefs.get("script_style", "story")
    if st not in {"story", "review5"}:
        st = "story"
    c_style = "rewrite" if run_mode == "ai_rewrite" else (st if job_prefs["commentary_mode"] in {"story", "review5", "full"} or run_mode == "ai_review" else "funny")
    is_comm = (run_mode in {"ai_review", "ai_rewrite"}) or (job_prefs["commentary_mode"] in {"full", "story", "review5"})
    exact_script = _extract_exact_script(hint)
    ticket, ahead = _claim_task_ticket()
    if ahead > 0:
        dl_msg = await msg.reply_text(f"⏳ Đang trong hàng chờ (còn {ahead} video đang xử lý phía trước)...")
    else:
        dl_msg = await msg.reply_text(f"🤖 Đang phân tích & cắt ghép {len(paths)} video...")
    cancel_ev = threading.Event()
    try:
        async with ANALYSIS_LOCK:
            if ahead > 0:
                try:
                    await dl_msg.edit_text(f"🤖 Đến lượt xử lý! Đang phân tích Album {len(paths)} video...")
                except Exception:
                    pass
            saved_vh = "" if exact_script else _next_saved_hook_opener(user_id)
            l_mode = "split_2" if run_mode == "split_2" else "single"
            plan = await asyncio.wait_for(
                asyncio.to_thread(analyze_videos, paths, hint, custom_hook, is_comm, c_style, cancel_ev, saved_vh, l_mode),
                timeout=ANALYSIS_TIMEOUT_BASE + 60 * len(paths),
            )
        if exact_script:
            plan["commentary"] = exact_script
            plan["skip_hook_voice"] = True
        if manual_start is not None:
            plan["hook_start"] = manual_start
        if len(paths) > 1:
            plan["extra_paths"] = [str(p) for p in paths[1:]]
        await _enqueue_render_plan(
            msg, user_id, paths[0], plan,
            cleanup_src=True, ticket=ticket, status_msg=dl_msg, prefs_snapshot=job_prefs,
        )
    except asyncio.TimeoutError:
        cancel_ev.set()
        _record_stat(False)
        for p in paths:
            p.unlink(missing_ok=True)
        await dl_msg.edit_text("❌ Lỗi: Quá thời gian phân tích AI (Gemini quá tải ở cả key chính lẫn key dự phòng), đã tự hủy để không treo hàng chờ. Gửi lại video sau ít phút giúp mình nhé.")
    except Exception as exc:
        cancel_ev.set()
        _record_stat(False)
        for p in paths:
            p.unlink(missing_ok=True)
        await dl_msg.edit_text(f"❌ Lỗi xử lý Album {len(paths)} video: {exc}")
    finally:
        cancel_ev.set()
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
    has_local_api = bool(os.getenv("TELEGRAM_API_BASE_URL", "").strip())
    max_in_mb = float(os.getenv("MAX_INPUT_VIDEO_MB", "500" if has_local_api else "20"))
    if file_size_mb > max_in_mb:
        await msg.reply_text(
            f"Video nặng {file_size_mb:.1f}MB vượt giới hạn tải {int(max_in_mb)}MB hiện tại. Vui lòng gửi bản nhẹ hơn (<= {int(max_in_mb)}MB)."
        )
        return

    prefs = _get_prefs(user.id)
    is_forwarded = bool(getattr(msg, "forward_origin", None) or getattr(msg, "forward_date", None))
    hint, custom_hook, manual_start = _parse_caption_or_hook(
        msg.caption or "", prefs.get("pending_hook", ""), is_forwarded=is_forwarded
    )
    prefs["pending_hook"] = ""
    # Caption directive typed by the user for THIS video (sp:/thoại:) -> no need to ask again
    cap_hint = hint.strip()
    saved_sp = str(prefs.get("product_info", "")).strip()
    if saved_sp and not _extract_exact_script(hint):
        hint = f"{saved_sp}\n{hint}".strip() if hint else saved_sp
    run_mode = prefs.get("run_mode", "ai_review")
    print(
        f"[VIDEO] user={user.id} mode={run_mode} ask={_is_ask_sp_enabled(prefs) and not cap_hint} caption_len={len(msg.caption or '')}",
        flush=True,
    )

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
                "cap_hint": cap_hint,
                "custom_hook": custom_hook,
                "manual_start": manual_start,
                "task": _spawn_bg_task(_process_media_group_after_delay(gid)),
            }
        else:
            MEDIA_GROUP_BUFFERS[gid]["paths"].append(src_path)
            if hint and not MEDIA_GROUP_BUFFERS[gid]["hint"]:
                MEDIA_GROUP_BUFFERS[gid]["hint"] = hint
            if cap_hint and not MEDIA_GROUP_BUFFERS[gid].get("cap_hint"):
                MEDIA_GROUP_BUFFERS[gid]["cap_hint"] = cap_hint
            if custom_hook and not MEDIA_GROUP_BUFFERS[gid]["custom_hook"]:
                MEDIA_GROUP_BUFFERS[gid]["custom_hook"] = custom_hook
            if manual_start is not None and MEDIA_GROUP_BUFFERS[gid]["manual_start"] is None:
                MEDIA_GROUP_BUFFERS[gid]["manual_start"] = manual_start
            MEDIA_GROUP_BUFFERS[gid]["task"].cancel()
            MEDIA_GROUP_BUFFERS[gid]["task"] = _spawn_bg_task(_process_media_group_after_delay(gid))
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
        if run_mode in {"ai_review", "ai_review_sp", "ai_rewrite", "hook_auto", "split_2"}:
            dl_msg = await msg.reply_text("📥 Đang tải video...")
            src_path = MANUAL_STAGING_DIR / f"{user.id}_{msg.message_id}.mp4"
            try:
                tg_file = await asyncio.wait_for(media.get_file(), timeout=60)
                await asyncio.wait_for(tg_file.download_to_drive(custom_path=str(src_path)), timeout=300)
            except Exception as exc:
                src_path.unlink(missing_ok=True)
                await dl_msg.edit_text(f"❌ Không tải được video: {exc}")
                return
            try:
                await dl_msg.delete()
            except Exception:
                pass
            if run_mode == "split_2":
                prev = SPLIT2_WAITING.pop(user.id, None)
                if prev and Path(prev["path"]).exists() and (time.time() - prev.get("ts", 0)) < 1800:
                    p1 = Path(prev["path"])
                    pair_paths = [p1, src_path]
                    merged_hint = "\n".join(x for x in (prev.get("hint", ""), hint) if x).strip()
                    merged_cap = prev.get("cap_hint", "") or cap_hint
                    await msg.reply_text("🪞 Đã nhận đủ 2 video (Trái + Phải)! Bắt đầu ghép song song...")
                    if _is_ask_sp_enabled(prefs) and not merged_cap:
                        await _ask_product_info(msg, user.id, pair_paths, merged_hint, "", None)
                    else:
                        await _run_ai_pipeline(msg, user.id, pair_paths, merged_hint, "", None)
                    return
                if prev and prev.get("path"):
                    Path(prev["path"]).unlink(missing_ok=True)
                SPLIT2_WAITING[user.id] = {
                    "path": str(src_path),
                    "hint": hint,
                    "cap_hint": cap_hint,
                    "ts": time.time(),
                }
                mk_sp2 = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Hủy chờ Video 2", callback_data="split2:cancel")]])
                await msg.reply_text(
                    "📥 Đã nhận **Video 1/2 (Ô Trái)**.\n"
                    "Gửi tiếp **Video 2 (Ô Phải)** để ghép song song nhé! (Hoặc gửi 2 video cùng lúc thành 1 Album)",
                    reply_markup=mk_sp2,
                )
                return
            if _is_ask_sp_enabled(prefs) and not cap_hint:
                await _ask_product_info(msg, user.id, [src_path], hint, "", None)
            else:
                await _run_ai_pipeline(msg, user.id, [src_path], hint, "", None)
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
                job_prefs = dict(prefs)
                job_prefs["overlay_mode"] = "off"
                plan = {
                    "hook_start": 0.0, "main_start": 0.0, "main_end": 0.0,
                    "hook_text": "(Chỉ đổi màu reup - không phủ)", "voice_text": "", "commentary": "",
                    "title_slug": "reup_color_only",
                }
                await _enqueue_render_plan(msg, user.id, src_path, plan, cleanup_src=False, prefs_snapshot=job_prefs)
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

    # 3. Commentary full-clip AI mode (funny, story, or review5) -> AI analyzes & sends draft for user approval
    if prefs["commentary_mode"] in {"full", "story", "review5"}:
        dl_msg = await msg.reply_text("🤖 Đang tải video và viết kịch bản bình luận để bạn duyệt...")
        src_path = MANUAL_STAGING_DIR / f"{user.id}_{msg.message_id}.mp4"
        try:
            tg_file = await media.get_file()
            await tg_file.download_to_drive(custom_path=str(src_path))
            st = prefs.get("script_style", "story")
            c_style = st if prefs["commentary_mode"] in {"story", "review5"} else "funny"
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

    builder = (
        Application.builder()
        .token(token)
        .concurrent_updates(True)
        .connect_timeout(30)
        .read_timeout(600)
        .write_timeout(600)
        .media_write_timeout(600)
        .pool_timeout(30)
    )
    api_base = os.getenv("TELEGRAM_API_BASE_URL", "").strip().rstrip("/")
    if api_base:
        api_file = os.getenv("TELEGRAM_API_FILE_URL", "").strip().rstrip("/") or api_base.replace("/bot", "/file/bot")
        use_local = os.getenv("TELEGRAM_LOCAL_MODE", "1").strip().lower() in {"1", "true", "yes"}
        builder = builder.base_url(api_base).base_file_url(api_file).local_mode(use_local)
        print(f"[*] Using Telegram Local Bot API Server: {api_base} (local_mode={use_local})", flush=True)
    app = builder.build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("huongdan", cmd_start))
    app.add_handler(CommandHandler("menu", cmd_menu))
    app.add_handler(CommandHandler("help", cmd_start))
    app.add_handler(CommandHandler("myid", cmd_myid))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(CommandHandler("mode", cmd_mode))
    app.add_handler(CommandHandler("hook", cmd_hook))
    app.add_handler(CommandHandler("preset", cmd_preset))
    app.add_handler(CommandHandler("template", cmd_template))
    app.add_handler(CommandHandler("sp", cmd_sp))
    app.add_handler(CommandHandler("savehook", cmd_savehook))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.VIDEO, handle_video))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO | filters.Document.AUDIO, handle_voice_or_audio))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_manual_text))
    print("[*] Telegram Bot started (polling, Inline UI + Manual + Commentary Approval + Drive)...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
