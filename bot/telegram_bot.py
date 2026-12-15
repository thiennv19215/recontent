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
from menu_ui import (
    CHANNEL_PRESET_KEYS,
    RANDOM_VOICE_POOL,
    VOICE_LABELS,
    build_ask_sp_markup as _ask_markup,
    build_video_settings_card as _build_settings_card_impl,
    is_ask_sp_enabled as _is_ask_sp_enabled,
    list_templates as _list_templates_impl,
    saved_hook_lines as _saved_hook_lines,
)
from video_analyzer import analyze_videos, load_dotenv
from script_validator import validate_hook
from hook_rules import (
    bank_candidates, extract_exact_script as _extract_exact_script,
    parse_caption as _parse_caption_or_hook, resolve_hook,
)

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
KEY_ADD_WAITING: set[int] = set()


def _save_gemini_api_keys(keys: list[str]) -> None:
    """Persist GEMINI_API_KEYS to os.environ and ROOT/.env."""
    cleaned: list[str] = []
    for k in keys:
        ks = k.strip()
        if ks and ks not in cleaned:
            cleaned.append(ks)
    val = ",".join(cleaned)
    os.environ["GEMINI_API_KEYS"] = val
    env_path = ROOT / ".env"
    if env_path.exists():
        lines = env_path.read_text(encoding="utf-8").splitlines()
        out_lines = [ln for ln in lines if not ln.startswith("GEMINI_API_KEYS=")]
        out_lines.append(f"GEMINI_API_KEYS={val}")
        env_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
# Users currently typing a name for a new saved channel preset from /menu
PRESET_NAME_WAITING: set[int] = set()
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
        "with_lofi": True,
        "overlay_mode": os.getenv("DEFAULT_OVERLAY_MODE", "full"),
        "mute_orig": os.getenv("DEFAULT_MUTE_ORIG", "true").strip().lower() in {"1", "true", "yes"},
        "flip_mode": os.getenv("DEFAULT_FLIP_MODE", "split_flip"),
        "transition": os.getenv("DEFAULT_TRANSITION", "zoomin"),
        "pending_hook": "",
        "product_info": "",
        "saved_hook_opener": "",
        "use_hook_bank": False,
        "channel_presets": {},
        "active_preset": "",
        "ask_sp": True,  # ask per video: user script / product info / AI writes
        "reorder_scenes": True,  # allow AI / shot-pair scene reordering
        "fast_cut": True,  # brisk 1.2-2.3s AI-driven cuts vs relaxed natural cuts
    })


def _history_scope(user_id: int, prefs: dict) -> str:
    """Keep each channel's recent scripts separate, including channels without a preset."""
    preset = str(prefs.get("active_preset") or "").strip()
    channel = f"preset:{preset}" if preset else f"template:{prefs.get('template', 'mau_1_xanh')}"
    return f"{user_id}:{channel}"


async def _analyze_draft(
    user_id: int, source: Path | list[Path], hint: str, custom_hook: str, style: str = "",
    *, manual_start: float | None = None, use_bank: bool = True,
) -> dict:
    prefs = _get_prefs(user_id)
    paths = source if isinstance(source, list) else [source]
    scope = _history_scope(user_id, prefs)
    bank = _hook_bank(prefs, scope) if use_bank and style not in {"news", "funny", "rewrite"} else ()
    hook = resolve_hook(custom_hook, manual_start, _extract_exact_script(hint), bank)
    plan = await asyncio.to_thread(
        analyze_videos, paths, hint=hint, commentary_mode=bool(style),
        commentary_style=style or "story", history_scope=scope, hook=hook,
        card_template=prefs.get("template", "mau_1_xanh"),
        reorder_scenes=bool(prefs.get("reorder_scenes", True)),
        fast_cut=bool(prefs.get("fast_cut", True)),
    )
    plan.update(_hint=hint, _custom_hook=custom_hook, _manual_start=manual_start,
                _bank_scope=scope, extra_paths=[str(p) for p in paths[1:]])
    return plan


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


def _hook_bank(prefs: dict, scope: str) -> tuple[str, ...]:
    if not prefs.get("use_hook_bank"):
        return ()
    recent = prefs.get("recent_bank_hooks", {}).get(scope, [])
    return bank_candidates(_saved_hook_lines(prefs), recent)


def _remember_delivered_hook(user_id: int, plan: dict) -> None:
    choice = plan.get("_bank_choice")
    if not choice or plan.get("skip_hook_voice"):
        return
    prefs = _get_prefs(user_id)
    scope = plan.get("_bank_scope") or _history_scope(user_id, prefs)
    recent = prefs.setdefault("recent_bank_hooks", {})
    recent[scope] = [choice, *[item for item in recent.get(scope, []) if item != choice][:2]]
    _save_prefs()


def _mark(active: bool, label: str) -> str:
    return f"✅ {label}" if active else label


def _list_templates() -> list[tuple[str, str]]:
    return _list_templates_impl(ROOT)


def _build_video_settings_card(prefs: dict[str, str], submenu: str = "") -> tuple[str, InlineKeyboardMarkup]:
    return _build_settings_card_impl(prefs, ROOT, submenu=submenu)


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
        await update.message.reply_text("Đã bỏ hook nhập riêng. Bot sẽ dùng kho mẫu nếu đang bật, hoặc để AI tự viết.")
        return
    prefs["pending_hook"] = raw
    _save_prefs()
    await update.message.reply_text(f"Đã lưu hook cho video tiếp theo. Câu thường được đọc nguyên văn, [sp] sẽ được điền tên sản phẩm.\n{raw}")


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
        prefs.get("recent_bank_hooks", {}).pop(_history_scope(user_id, prefs), None)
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
        "👉 Bot chọn mẫu hợp cảnh, tránh mẫu vừa dùng. Hook nhập riêng luôn được ưu tiên.",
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
    """Render scales with source length & FPS; leave generous headroom for 60fps multi-segment clips."""
    total = _probe_seconds(src_path) + sum(_probe_seconds(Path(p)) for p in (plan.get("extra_paths") or []))
    return float(max(420, min(1800, int(20 * total + 180))))


def _render_from_plan_sync(
    src_path: Path,
    plan: dict,
    prefs: dict[str, str],
    progress_cb=None,
    render_timeout: float = 600.0,
) -> tuple[Path, Path, Path, dict | None]:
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
        "--keep-source",  # Telegram owns cleanup after successful delivery.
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
        "--flip-mode", prefs.get("flip_mode", "split_flip"),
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
    if not bool(prefs.get("reorder_scenes", True)) or plan.get("can_reorder") is False:
        cmd.append("--no-reorder-scenes")
    if not bool(prefs.get("fast_cut", True)) or plan.get("no_cut"):
        cmd.append("--no-fast-cut")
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
    for label, path in (("MP4", mp4_path), ("MP3", audio_path), ("thumbnail", thumb_path)):
        if not path or not path.is_file() or not path.stat().st_size:
            raise RuntimeError(f"Thiếu hoặc trống tệp {label} sau khi dựng.")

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
            shutil.copyfile(p, dst)  # Expiry starts when the reroll copy is made.
            cached_paths.append(str(dst))
    if not cached_paths:
        return ""
    REROLLED_JOBS[rid] = {
        "user_id": user_id,
        "paths": cached_paths,
        "hint": str(plan.get("_hint", "")),
        "custom_hook": str(plan.get("_custom_hook", "")),
        "manual_start": plan.get("_manual_start"),
        "script": str(plan.get("_script", "")),
        "ts": now,
    }
    return rid


def _clean_color_only_slug(hint: str = "") -> str:
    """Build a clean, unique output filename slug without 'reup'."""
    import unicodedata
    raw = unicodedata.normalize("NFKD", str(hint or "").strip()).encode("ascii", "ignore").decode("ascii")
    words = re.findall(r"[a-z0-9]+", raw.lower())
    if words:
        return "_".join(words[:5])[:36]
    return f"clip_{time.strftime('%H%M%S')}"


def _build_tiktok_hashtags(plan: dict) -> str:
    tags = ["#giadungthongminh", "#meohaydoisong", "#reviewthat"]
    slug = str(plan.get("title_slug", "")).strip()
    if slug and slug not in {"video_auto", "custom_hook_video", "voice_custom_video", "voice_clip_video"} and not slug.startswith("clip_"):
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

    if prefs.get("overlay_mode") != "off":
        try:
            validate_hook(plan.get("hook_text", ""), "" if plan.get("skip_hook_voice") else plan.get("voice_text", ""))
        except ValueError as exc:
            if status_msg is not None:
                await status_msg.edit_text(str(exc))
            else:
                await reply_target.reply_text(str(exc))
            return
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
            spoken_hook = "" if plan.get("skip_hook_voice") else plan.get("voice_text", "")
            spoken_full = "" if plan.get("commentary_audio") else " ".join(
                part.strip() for part in (spoken_hook, plan.get("commentary", "")) if part
            ).strip()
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

            _remember_delivered_hook(user_id, plan)
            # Keep downloads in staging on any render/upload/send failure.
            delivered = [src_path, *map(Path, plan.get("extra_paths") or [])] if cleanup_src else []
            if plan.get("commentary_audio"):
                delivered.append(Path(plan["commentary_audio"]))
            for path in delivered:
                try:
                    path.unlink(missing_ok=True)
                except OSError as exc:
                    print(f"[CLEANUP] {exc}", flush=True)
            shutil.rmtree(mp4_path.parent, ignore_errors=True)
            _record_stat(True)
            try:
                await status.delete()
            except Exception:
                pass
            _cleanup_stale_files()
    except asyncio.TimeoutError:
        _record_stat(False)
        await status.edit_text("❌ Lỗi: Render hoặc tải lên Google Drive quá thời gian, đã hủy để không treo hàng chờ. Gửi lại video giúp mình nhé.")
    except Exception as exc:
        _record_stat(False)
        traceback.print_exc()
        await status.edit_text(f"❌ Lỗi render: {str(exc)[-900:] or type(exc).__name__}")
    finally:
        QUEUED_COUNT = max(0, QUEUED_COUNT - 1)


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
        f"• Câu mở sẽ đọc: {plan.get('voice_text') or 'Dùng lời có sẵn'}\n"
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
                t, m = _build_video_settings_card(prefs, submenu="adv")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_ov:"):
                prefs["overlay_mode"] = action.split(":", 1)[1]
                _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="adv")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_flip:"):
                prefs["flip_mode"] = action.split(":", 1)[1]
                _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="adv")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_trans:"):
                prefs["transition"] = action.split(":", 1)[1]
                _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="adv")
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
                    "Đừng dùng [sp] theo cách cũ nữa, đổi sang kiểu này xem khác hẳn.",
                    "Vứt ngay đồ cũ lỉnh kỉnh đi, thử đúng một lần [sp] này là thấy nhàn hơn hẳn.",
                    "Khó tin thật sự, nhìn nhỏ gọn vậy mà [sp] này xử lý gọn băng trong vài giây.",
                    "Đổi gấp sang [sp] này đi mọi người, chứ dùng kiểu cũ vừa tốn công vừa bực mình.",
                    "Hóa ra lâu nay mình toàn làm sai cách, dùng thử [sp] này mới thấy khác biệt hẳn.",
                    "Đừng dại dùng kiểu cũ nữa, xem [sp] này xử lý ngay trên tay chỉ mất vài giây nè.",
                    "Đang rần rần mấy hôm nay cũng có lý do cả, thử tận tay [sp] này mới hiểu vì sao.",
                    "Tưởng mấy món nhỏ nhỏ này bình thường, ai dè [sp] làm được việc thật sự.",
                    "Ít ai ngờ chỉ đổi sang [sp] này thôi mà sinh hoạt hằng ngày nhẹ đi bao nhiêu.",
                    "Thẳng thắn đánh giá thực tế thì [sp] này ăn đứt mấy kiểu cũ lỉnh kỉnh trước đây.",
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
                prefs.get("recent_bank_hooks", {}).pop(_history_scope(user.id, prefs), None)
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
            if action == "adv_lofi":
                prefs["with_lofi"] = not bool(prefs.get("with_lofi", True))
                _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="adv")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "adv_reorder":
                prefs["reorder_scenes"] = not bool(prefs.get("reorder_scenes", True))
                _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="adv")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "adv_fast_cut":
                prefs["fast_cut"] = not bool(prefs.get("fast_cut", True))
                _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="adv")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "adv_ask_sp":
                cur_ask = _is_ask_sp_enabled(prefs)
                prefs["ask_sp"] = not cur_ask
                if prefs.get("run_mode") == "ai_review_sp":
                    prefs["run_mode"] = "ai_review"
                _save_prefs()
                t, m = _build_video_settings_card(prefs, submenu="adv")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "add_key":
                KEY_ADD_WAITING.add(user.id)
                await query.message.reply_text(
                    "🔑 Hãy dán API key Gemini mới (bắt đầu bằng `AIza...`) vào đây để thêm vào danh sách xoay vòng.\n"
                    "(Gõ `hủy` để bỏ qua.)"
                )
                return
            if action.startswith("del_key:"):
                try:
                    idx = int(action.split(":", 1)[1])
                except ValueError:
                    idx = -1
                extra_keys = [k.strip() for k in os.getenv("GEMINI_API_KEYS", "").split(",") if k.strip()]
                if 0 <= idx < len(extra_keys):
                    extra_keys.pop(idx)
                    _save_gemini_api_keys(extra_keys)
                t, m = _build_video_settings_card(prefs, submenu="keys")
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "toggle_lofi":
                prefs["with_lofi"] = not bool(prefs.get("with_lofi", True))
                _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action.startswith("set_style:"):
                val = action.split(":", 1)[1]
                if val in {"story", "review5", "funny", "news"}:
                    prefs["script_style"] = val
                    _save_prefs()
                t, m = _build_video_settings_card(prefs)
                await query.edit_message_text(t, reply_markup=m)
                return
            if action == "toggle_script_style":
                order = ("story", "review5", "funny", "news")
                cur_st = prefs.get("script_style", "story")
                prefs["script_style"] = order[(order.index(cur_st) + 1) % len(order)] if cur_st in order else "story"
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
            paths = [src_path, *(Path(p) for p in sess.get("extra_paths", []))]
            draft_args = dict(user_id=user.id, source=paths, hint=sess.get("hint", ""),
                              custom_hook=sess.get("custom_hook", ""), manual_start=sess.get("manual_start"))
            if action == "hook_auto":
                MANUAL_SESSIONS.pop(user.id, None)
                if prefs["overlay_mode"] == "off":
                    prefs["overlay_mode"] = "hook_3s"
                await query.edit_message_text("Đang phân tích & dựng Hook 3s tự động...")
                plan = await _analyze_draft(**draft_args)
                await _enqueue_render_plan(query.message, user.id, src_path, plan, cleanup_src=True)
            elif action == "ai_review":
                MANUAL_SESSIONS.pop(user.id, None)
                if prefs["overlay_mode"] == "off":
                    prefs["overlay_mode"] = "full"
                st_cur = prefs.get("script_style", "story")
                if st_cur not in {"story", "review5", "funny", "news"}:
                    st_cur = "story"
                prefs["commentary_mode"] = st_cur
                await query.edit_message_text("AI đang xem video & viết kịch bản để bạn duyệt...")
                plan = await _analyze_draft(**draft_args, style=st_cur)
                await _send_review_prompt(query.message, user.id, src_path, plan)
            elif action == "ai_rewrite":
                MANUAL_SESSIONS.pop(user.id, None)
                if prefs["overlay_mode"] == "off":
                    prefs["overlay_mode"] = "hook_3s"
                prefs["commentary_mode"] = "rewrite"
                await query.edit_message_text("AI đang nghe thoại gốc & viết lại nhẹ giữ nguyên cấu trúc để bạn duyệt...")
                plan = await _analyze_draft(**draft_args, style="rewrite")
                await _send_review_prompt(query.message, user.id, src_path, plan)
            elif action == "color_only":
                MANUAL_SESSIONS.pop(user.id, None)
                await query.edit_message_text("Đang xử lý đổi màu reup (không phủ)...")
                await _render_color_only(query.message, user.id, paths, sess.get("hint", ""), cleanup_src=True)
            elif action == "manual":
                sess["step"] = "wait_title"
                markup = InlineKeyboardMarkup([
                    [
                        InlineKeyboardButton("Để AI tự viết tiêu đề", callback_data="man:ai_title"),
                        InlineKeyboardButton("Hủy", callback_data="man:cancel"),
                    ]
                ])
                await query.edit_message_text(
                    "Bước 1: Nhắn một câu cho thẻ hook. Bot sẽ tự chia dòng.\n\n"
                    "Để chọn cả mốc bắt đầu, gõ 10.8 | Nội dung thẻ",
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
                shutil.copyfile(sp, wp)
                work_paths.append(wp)
            _spawn_bg_task(
                _run_ai_pipeline(
                    query.message,
                    user.id,
                    work_paths,
                    entry.get("hint", ""),
                    entry.get("custom_hook", ""),
                    entry.get("manual_start"),
                    script=entry.get("script", ""),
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
                c_style = st if prefs["commentary_mode"] in {"story", "review5", "funny", "news"} else "funny"
                paths = [src_path, *(Path(p) for p in sess.get("extra_paths", []))]
                plan = await _analyze_draft(user.id, paths, sess.get("hint", ""), sess.get("custom_hook", ""),
                                            c_style, manual_start=sess.get("manual_start"))
                await _send_review_prompt(query.message, user.id, src_path, plan)
    except BadRequest as exc:
        if "Message is not modified" not in str(exc):
            raise


async def _manual_plan(user_id: int, src_path: Path, sess: dict) -> dict:
    raw = sess.get("custom_hook", "")
    start = sess.get("manual_start")
    paths = [src_path, *(Path(p) for p in sess.get("extra_paths", []))]
    hook = resolve_hook(raw, start)
    if start is not None and raw and not hook.template and "[" not in raw and len(paths) == 1:
        # Explicit manual title and timestamp still work without an AI request.
        card = hook.card or hook.voice
        return dict(hook_start=start, hook_text=card, commentary="",
                    voice_text=re.sub(r"[{}]", "", card.split("||", 1)[0]).strip(),
                    title_slug="custom_hook_video", _custom_hook=raw, _manual_start=start)
    return await _analyze_draft(user_id, paths, sess.get("hint", ""), raw, manual_start=start)


async def _finish_manual_no_comm(reply_target, user_id: int, src_path: Path, sess: dict) -> None:
    plan = await _manual_plan(user_id, src_path, sess)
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

    # 0c. Adding a Gemini API key from /menu -> Key Gemini
    if user.id in KEY_ADD_WAITING:
        KEY_ADD_WAITING.discard(user.id)
        if txt.lower() in {"hủy", "huy", "cancel", "off", "0"}:
            await update.message.reply_text("⏸ Đã hủy thêm key.")
            return
        new_key = txt.strip()
        if not (new_key.startswith("AIza") or new_key.startswith("AQ.")) or len(new_key) < 20:
            await update.message.reply_text("⚠️ Key không hợp lệ (phải bắt đầu bằng `AIza...`). Hãy bấm lại ➕ Thêm key mới để thử lại.")
            return
        existing = {
            k.strip()
            for k in [
                os.getenv("GEMINI_API_KEY", ""),
                *os.getenv("GEMINI_API_KEYS", "").split(","),
                os.getenv("GEMINI_BACKUP_API_KEY", ""),
            ]
            if k.strip()
        }
        if new_key in existing:
            await update.message.reply_text(f"⚠️ Key `...{new_key[-4:]}` đã có sẵn trong hệ thống rồi (không thêm trùng).")
            return
        extra_keys = [k.strip() for k in os.getenv("GEMINI_API_KEYS", "").split(",") if k.strip()]
        extra_keys.append(new_key)
        _save_gemini_api_keys(extra_keys)
        mk = InlineKeyboardMarkup([[InlineKeyboardButton("🔑 Xem danh sách Key", callback_data="vid:sub:keys")]])
        await update.message.reply_text(
            f"✅ Đã thêm key `...{new_key[-4:]}` vào danh sách xoay vòng!",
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
            "👉 AI chọn mẫu hợp cảnh và tránh mẫu vừa dùng. Bạn vẫn có thể nhập hook riêng cho từng video.",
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
        script = _extract_exact_script(txt)
        if script:
            paths = [src_path, *(Path(p) for p in sess.get("extra_paths", []))]
            await _run_ai_pipeline(update.message, user.id, paths, sess.get("hint", ""), "",
                                   sess.get("manual_start"), script=script)
            return
        plan = await _manual_plan(user.id, src_path, sess)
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
            "title_slug": "voice_clip_video",
        }
    elif manual_start is not None and custom_hook and not extra_paths and not resolve_hook(custom_hook).template and "[" not in custom_hook:
        card = resolve_hook(custom_hook).card or custom_hook
        plan = {
            "hook_start": manual_start,
            "main_start": 0.0,
            "main_end": 0.0,
            "hook_text": card,
            "voice_text": "",
            "commentary": "",
            "commentary_audio": str(audio_path),
            "skip_hook_voice": True,
            "title_slug": "voice_custom_video",
        }
    else:
        await dl_msg.edit_text("🤖 Đang phân tích điểm cao trào & tiêu đề Hook để ghép cùng giọng của bạn...")
        plan = await _analyze_draft(user.id, all_paths, sess.get("hint", ""), custom_hook,
                                    manual_start=manual_start, use_bank=False)
        plan["commentary_audio"] = str(audio_path)
        plan["skip_hook_voice"] = True
    if extra_paths:
        plan["extra_paths"] = [str(p) for p in extra_paths]

    await dl_msg.delete()
    await _enqueue_render_plan(msg, user.id, src_path, plan, cleanup_src=True)


MEDIA_GROUP_BUFFERS: dict[str, dict] = {}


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
    if st not in {"story", "review5", "funny", "news"}:
        st = "story"
    c_style = "rewrite" if run_mode == "ai_rewrite" else st
    job_prefs["commentary_mode"] = c_style if is_comm else "hook"
    if not is_comm:
        job_prefs["overlay_mode"] = "hook_3s"
    elif job_prefs["overlay_mode"] == "off":
        job_prefs["overlay_mode"] = "full"
    exact_script = script.strip() or _extract_exact_script(hint)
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
            scope = _history_scope(user_id, job_prefs)
            bank = _hook_bank(job_prefs, scope) if c_style in {"story", "review5"} else ()
            hook = resolve_hook(custom_hook, manual_start, exact_script, bank)
            l_mode = "split_2" if run_mode == "split_2" else "single"
            plan = await asyncio.wait_for(
                asyncio.to_thread(
                    analyze_videos, paths, hint=hint, commentary_mode=is_comm and not exact_script,
                    commentary_style=c_style, cancel_event=cancel_ev, layout_mode=l_mode,
                    history_scope=scope, hook=hook,
                    card_template=job_prefs.get("template", "mau_1_xanh"),
                    reorder_scenes=bool(job_prefs.get("reorder_scenes", True)),
                    fast_cut=bool(job_prefs.get("fast_cut", True)),
                ),
                timeout=ANALYSIS_TIMEOUT_BASE + 60 * n,
            )
        plan["_bank_scope"] = scope
        plan["_script"] = exact_script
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
        print(f"[ERROR] Timeout phân tích AI ({label})", flush=True)
        await dl_msg.edit_text("❌ Phân tích quá thời gian. Bản tải về vẫn được giữ trong thư mục tạm.")
    except Exception as exc:
        cancel_ev.set()
        _record_stat(False)
        print(f"[ERROR] Lỗi xử lý {label}: {exc}", flush=True)
        traceback.print_exc()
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

    if _extract_exact_script(hint) and run_mode != "color_only":
        await _run_ai_pipeline(msg, user_id, paths, hint, "", manual_start)
        return
    if (run_mode == "manual" and not custom_hook) or prefs.get("commentary_mode") == "voice":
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
                f"📥 Đã nhận Album {len(paths)} video!\nBước 1: Nhắn một câu cho thẻ hook hoặc bấm để AI tự viết.",
                reply_markup=markup,
            )
        return

    if run_mode == "color_only":
        await _render_color_only(msg, user_id, paths, hint, cleanup_src=True)
        return
    if run_mode == "split_2":
        _clear_split2_waiting(user_id)
    has_directive = bool(custom_hook or manual_start is not None or str(buf.get("cap_hint", "")).strip())
    if not has_directive and _is_ask_sp_enabled(prefs):
        await _ask_product_info(msg, user_id, paths, hint, custom_hook, manual_start)
    else:
        await _run_ai_pipeline(msg, user_id, paths, hint, custom_hook, manual_start)


async def _render_color_only(msg, user_id: int, paths: list[Path], hint: str, *, cleanup_src: bool) -> None:
    """Skip analysis and speech for both single videos and albums."""
    plan = {
        "hook_text": "(Chỉ đổi màu - không phủ)",
        "title_slug": _clean_color_only_slug(hint),
        "extra_paths": [str(path) for path in paths[1:]],
    }
    await _enqueue_render_plan(
        msg, user_id, paths[0], plan, cleanup_src=cleanup_src,
        prefs_snapshot={**_get_prefs(user_id), "overlay_mode": "off"},
    )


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
    pending = prefs.get("pending_hook", "")

    def consume_pending() -> None:
        # A failed download or an unrelated caption must not use up /hook.
        if pending and custom_hook and prefs.get("pending_hook") == pending:
            _, direct, _ = _parse_caption_or_hook(msg.caption or "", "", is_forwarded=is_forwarded)
            if not direct:
                prefs["pending_hook"] = ""
                _save_prefs()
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
        except Exception as exc:
            print(f"[ERROR] Không tải được video trong album: {exc}", flush=True)
            traceback.print_exc()
            await msg.reply_text(f"Không tải được video trong album: {exc}")
            return
        if run_mode != "color_only":
            consume_pending()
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
            buf = MEDIA_GROUP_BUFFERS[gid]
            if _extract_exact_script(hint) or (cap_hint and not buf.get("cap_hint")):
                buf.update(cap_hint=cap_hint, hint=hint)
            if custom_hook and (not buf.get("custom_hook") or msg.caption):
                buf.update(custom_hook=custom_hook, manual_start=manual_start)
            MEDIA_GROUP_BUFFERS[gid]["task"].cancel()
            MEDIA_GROUP_BUFFERS[gid]["task"] = _spawn_bg_task(_process_media_group_after_delay(gid))
        return

    # Run directly using configured run_mode in /menu (default: ai_review)
    run_mode = prefs.get("run_mode", "ai_review")
    if run_mode == "color_only" or (prefs.get("commentary_mode") != "voice"
                                    or _extract_exact_script(hint)):
        if run_mode == "manual" and not custom_hook and not _extract_exact_script(hint):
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
                "Bước 1: Nhắn một câu cho thẻ hook. Bot sẽ tự chia dòng.\n\n"
                "Để chọn cả mốc bắt đầu, gõ 10.8 | Nội dung thẻ",
                reply_markup=markup,
            )
            return
        if run_mode in {"ai_review", "ai_review_sp", "ai_rewrite", "hook_auto", "split_2", "manual"}:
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
            consume_pending()
            if run_mode == "split_2":
                prev = SPLIT2_WAITING.pop(user.id, None)
                if prev and Path(prev["path"]).exists() and (time.time() - prev.get("ts", 0)) < 1800:
                    p1 = Path(prev["path"])
                    pair_paths = [p1, src_path]
                    pair_hints = [prev.get("hint", ""), hint]
                    merged_hint = next((x for x in pair_hints if _extract_exact_script(x)), "")
                    if not merged_hint:
                        merged_hint = "\n".join(dict.fromkeys(x for x in pair_hints if x))
                    merged_cap = prev.get("cap_hint", "") or cap_hint
                    if not custom_hook:
                        custom_hook, manual_start = prev.get("custom_hook", ""), prev.get("manual_start")
                    await msg.reply_text("🪞 Đã nhận đủ 2 video (Trái + Phải)! Bắt đầu ghép song song...")
                    if _is_ask_sp_enabled(prefs) and not merged_cap and not custom_hook:
                        await _ask_product_info(msg, user.id, pair_paths, merged_hint, custom_hook, manual_start)
                    else:
                        await _run_ai_pipeline(msg, user.id, pair_paths, merged_hint, custom_hook, manual_start)
                    return
                if prev and prev.get("path"):
                    Path(prev["path"]).unlink(missing_ok=True)
                SPLIT2_WAITING[user.id] = {
                    "path": str(src_path),
                    "hint": hint,
                    "cap_hint": cap_hint,
                    "custom_hook": custom_hook, "manual_start": manual_start,
                    "ts": time.time(),
                }
                mk_sp2 = InlineKeyboardMarkup([[InlineKeyboardButton("❌ Hủy chờ Video 2", callback_data="split2:cancel")]])
                await msg.reply_text(
                    "📥 Đã nhận **Video 1/2 (Ô Trái)**.\n"
                    "Gửi tiếp **Video 2 (Ô Phải)** để ghép song song nhé! (Hoặc gửi 2 video cùng lúc thành 1 Album)",
                    reply_markup=mk_sp2,
                )
                return
            if _is_ask_sp_enabled(prefs) and not cap_hint and not custom_hook:
                await _ask_product_info(msg, user.id, [src_path], hint, custom_hook, manual_start)
            elif custom_hook and run_mode in {"ai_review", "ai_review_sp", "manual"} and not _extract_exact_script(hint):
                try:
                    plan = await _analyze_draft(user.id, src_path, hint, custom_hook,
                                                prefs.get("script_style", "story"), manual_start=manual_start)
                    await _send_review_prompt(msg, user.id, src_path, plan)
                except Exception as exc:
                    await msg.reply_text(f"❌ Lỗi phân tích: {exc}")
            else:
                await _run_ai_pipeline(msg, user.id, [src_path], hint, custom_hook, manual_start)
            return
        if run_mode == "color_only":
            src_path = MANUAL_STAGING_DIR / f"{user.id}_{msg.message_id}.mp4"
            try:
                tg_file = await media.get_file()
                await tg_file.download_to_drive(custom_path=str(src_path))
            except BadRequest as exc:
                await msg.reply_text(f"Không tải được video: {exc}")
                return
            await _render_color_only(msg, user.id, [src_path], hint, cleanup_src=True)
            return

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
        consume_pending()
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
