#!/usr/bin/env python3
"""Telegram Bot for automated & manual Hook 3.2s video editing with Inline Keyboard UI on VPS 3."""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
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
from video_analyzer import analyze_video, load_dotenv

ROOT = Path(__file__).resolve().parent.parent
PYTHON_BIN = str(ROOT / ".venv" / "bin" / "python")
if not Path(PYTHON_BIN).exists():
    PYTHON_BIN = sys.executable

MANUAL_STAGING_DIR = Path("/tmp/editbancontent_manual")
MANUAL_STAGING_DIR.mkdir(parents=True, exist_ok=True)

USER_PREFS: dict[int, dict[str, str]] = {}
MANUAL_SESSIONS: dict[int, dict] = {}
PROCESS_LOCK = asyncio.Lock()
QUEUED_COUNT = 0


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
        "workflow": "auto",  # auto | manual
        "template": os.getenv("DEFAULT_TEMPLATE", "mau_1_xanh"),
        "color_preset": os.getenv("DEFAULT_COLOR_PRESET", "warm_gold"),
        "voice": os.getenv("DEFAULT_VOICE", "the_anh_28"),
        "overlay_mode": os.getenv("DEFAULT_OVERLAY_MODE", "hook_3s"),
        "pending_hook": "",
    })


def _mark(active: bool, label: str) -> str:
    return f"✅ {label}" if active else label


def _build_main_menu(prefs: dict[str, str]) -> tuple[str, InlineKeyboardMarkup]:
    wf = prefs["workflow"]
    ov = prefs["overlay_mode"]
    col = prefs["color_preset"]
    drive_on = "Google Drive" if os.getenv("GDRIVE_FOLDER_ID", "").strip() else "Telegram"
    interval = os.getenv("GEMINI_MIN_INTERVAL_SEC", "15")

    text = (
        "🎬 BẢNG ĐIỀU KHIỂN EDIT VIDEO\n\n"
        f"• Chế độ gửi: {'✍️ Thủ công (hỏi từng bước)' if wf == 'manual' else '🤖 Tự động AI'}\n"
        f"• Lớp phủ: {'⏱️ 3.2s đầu' if ov == 'hook_3s' else ('📺 Tới hết video' if ov == 'full' else '🚫 Tắt phủ (chỉ đổi màu)')}\n"
        f"• Tông màu: {col} | Giọng: {prefs['voice']}\n"
        f"• Trả file qua: {drive_on} | Giãn cách AI: {interval}s\n\n"
        "Chọn nhanh bằng các nút bên dưới rồi gửi video vào đây:"
    )
    keyboard = [
        [
            InlineKeyboardButton(_mark(wf == "auto", "🤖 Tự động AI"), callback_data="wf:auto"),
            InlineKeyboardButton(_mark(wf == "manual", "✍️ Thủ công"), callback_data="wf:manual"),
        ],
        [
            InlineKeyboardButton(_mark(ov == "hook_3s", "⏱️ Phủ 3.2s"), callback_data="ov:hook_3s"),
            InlineKeyboardButton(_mark(ov == "full", "📺 Phủ hết"), callback_data="ov:full"),
            InlineKeyboardButton(_mark(ov == "off", "🚫 Tắt phủ"), callback_data="ov:off"),
        ],
        [
            InlineKeyboardButton(_mark(col == "natural_warm", "🌿 Tự nhiên"), callback_data="col:natural_warm"),
            InlineKeyboardButton(_mark(col == "fresh_day", "🌤️ Tươi sáng"), callback_data="col:fresh_day"),
        ],
        [
            InlineKeyboardButton(_mark(col == "warm_gold", "☀️ Vàng ấm"), callback_data="col:warm_gold"),
            InlineKeyboardButton(_mark(col == "amber_film", "🟠 Hổ phách"), callback_data="col:amber_film"),
            InlineKeyboardButton(_mark(col == "cool_shift", "❄️ Xanh mát"), callback_data="col:cool_shift"),
        ],
    ]
    return text, InlineKeyboardMarkup(keyboard)


def _clear_manual_session(user_id: int) -> None:
    sess = MANUAL_SESSIONS.pop(user_id, None)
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
    prefs = _get_prefs(update.effective_user.id)
    text, markup = _build_main_menu(prefs)
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_myid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id if update.effective_user else None
    if uid is not None:
        await update.message.reply_text(f"Telegram User ID của bạn là: `{uid}`")


async def cmd_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    val = (context.args[0] if context.args else "").strip().lower()
    mapping = {"3s": "hook_3s", "hook_3s": "hook_3s", "hook": "hook_3s", "full": "full", "all": "full", "off": "off", "tat": "off"}
    if val not in mapping:
        await update.message.reply_text("Chọn: /mode 3s hoặc /mode full (hoặc bấm nút trong /menu)")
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
    if val not in {"natural_warm", "fresh_day", "warm_gold", "amber_film", "cool_shift"}:
        await update.message.reply_text("Chọn 1 trong: natural_warm, fresh_day, warm_gold, amber_film, cool_shift")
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


def _process_video_sync(
    src_path: Path,
    hint: str,
    custom_hook: str,
    manual_hook_start: float | None,
    prefs: dict[str, str],
) -> tuple[Path, Path, dict, dict | None]:
    if prefs["overlay_mode"] == "off":
        plan = {
            "hook_start": 0.0,
            "main_start": 0.0,
            "main_end": 0.0,
            "hook_text": "(Không chèn lớp phủ - chỉ đổi màu reup)",
            "voice_text": "",
            "title_slug": "reup_color_only",
        }
    elif manual_hook_start is not None and custom_hook:
        plan = {
            "hook_start": manual_hook_start,
            "main_start": 0.0,
            "main_end": 0.0,
            "hook_text": custom_hook,
            "voice_text": re.sub(r"[{}]", "", custom_hook),
            "title_slug": "custom_hook_video",
        }
    else:
        plan = analyze_video(src_path, hint=hint, custom_hook=custom_hook)

    out_root = ROOT / "output_videos"
    cmd = [
        PYTHON_BIN,
        str(ROOT / "auto_hook_editor.py"),
        "-i", str(src_path),
        "-o", str(out_root),
        "--name", plan["title_slug"],
        "--hook-start", str(plan["hook_start"]),
        "--main-start", str(plan.get("main_start", 0.0)),
        "--main-end", str(plan.get("main_end", 0.0)),
        "--hook-text", plan["hook_text"],
        "--voice-text", plan["voice_text"],
        "--voice", prefs["voice"],
        "--template", prefs["template"],
        "--color-preset", prefs["color_preset"],
        "--overlay-mode", prefs["overlay_mode"],
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"Render error:\n{res.stderr[-800:]}")

    mp4_path = None
    thumb_path = None
    for line in res.stdout.splitlines():
        if line.startswith("[DONE] "):
            mp4_path = Path(line.replace("[DONE] ", "", 1).strip())
        elif line.startswith("[THUMB] "):
            thumb_path = Path(line.replace("[THUMB] ", "", 1).strip())
    if not mp4_path or not mp4_path.exists():
        raise RuntimeError("Render finished but output mp4 not found.")

    drive_info = None
    folder_id = os.getenv("GDRIVE_FOLDER_ID", "").strip()
    if folder_id:
        public_link = os.getenv("GDRIVE_PUBLIC_LINK", "true").strip().lower() in {"1", "true", "yes"}
        drive_info = upload_to_drive(mp4_path, folder_id, public_link=public_link)

    return mp4_path, thumb_path, plan, drive_info


async def _enqueue_and_render(
    reply_target,
    user_id: int,
    src_path: Path,
    hint: str,
    custom_hook: str,
    manual_start: float | None,
    cleanup_src: bool = False,
) -> None:
    global QUEUED_COUNT
    prefs = _get_prefs(user_id)

    QUEUED_COUNT += 1
    pos = QUEUED_COUNT
    if PROCESS_LOCK.locked():
        status = await reply_target.reply_text(f"⏳ Đã xếp hàng (vị trí #{pos}), sẽ xử lý lần lượt...")
    else:
        status = await reply_target.reply_text("⏳ Đang xử lý video...")

    try:
        async with PROCESS_LOCK:
            if manual_start is not None and custom_hook:
                await status.edit_text(f"🎬 Đang dựng video thủ công (hook {manual_start}s, {prefs['overlay_mode']})...")
            elif custom_hook:
                await status.edit_text("🎬 Đang tìm cao trào & dựng theo tiêu đề bạn nhập...")
            else:
                await status.edit_text("🤖 AI đang phân tích khung hình, cắt gọn thừa & dựng video...")

            mp4_path, thumb_path, plan, drive_info = await asyncio.to_thread(
                _process_video_sync, src_path, hint, custom_hook, manual_start, prefs
            )

            size_mb = mp4_path.stat().st_size / (1024 * 1024)
            caption = (
                f"Mode: {prefs['overlay_mode']} | Hook: {plan['hook_start']}s | "
                f"Trim: {plan.get('main_start', 0)}-{plan.get('main_end', 0)}s | {prefs['color_preset']} | {size_mb:.1f}MB\n"
                f"Tiêu đề: {plan['hook_text']}"
            )
            if drive_info:
                caption += f"\n\nLink xem/tải Drive:\n{drive_info['webViewLink']}"
                if thumb_path and thumb_path.exists():
                    with thumb_path.open("rb") as tf:
                        await reply_target.reply_photo(photo=tf, caption=caption[:1024])
                else:
                    await reply_target.reply_text(caption)
            else:
                await status.edit_text(f"Đã dựng xong ({size_mb:.1f}MB)! Đang gửi video lên Telegram...")
                if thumb_path and thumb_path.exists():
                    with thumb_path.open("rb") as tf:
                        await reply_target.reply_photo(photo=tf)
                with mp4_path.open("rb") as vf:
                    await reply_target.reply_video(video=vf, caption=caption[:1024], supports_streaming=True)

            shutil.rmtree(mp4_path.parent, ignore_errors=True)
            await status.delete()
    except Exception as exc:
        import traceback
        traceback.print_exc()
        await status.edit_text(f"❌ Lỗi xử lý: {exc}")
    finally:
        QUEUED_COUNT = max(0, QUEUED_COUNT - 1)
        if cleanup_src:
            src_path.unlink(missing_ok=True)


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

    if data.startswith("wf:"):
        prefs["workflow"] = data.split(":", 1)[1]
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
    elif data == "man:cancel":
        _clear_manual_session(user.id)
        await query.edit_message_text("❌ Đã hủy phiên dựng thủ công.")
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
            "✍️ Bước 2/2: Tiêu đề sẽ do AI tự viết.\n"
            "Giờ hãy nhắn giây bắt đầu Hook (vd `10.8`), hoặc bấm nút bên dưới:",
            reply_markup=markup,
            parse_mode="Markdown",
        )
    elif data in {"man:ai_start", "man:zero_start"}:
        sess = MANUAL_SESSIONS.pop(user.id, None)
        if not sess:
            await query.edit_message_text("Phiên thủ công đã hết hạn, hãy gửi lại video.")
            return
        src_path = Path(sess["video_path"])
        custom_hook = sess.get("custom_hook", "")
        manual_start = 0.0 if data == "man:zero_start" else None
        if manual_start == 0.0 and not custom_hook:
            # Need AI for title if custom_hook is empty, so let AI pick hook_start or pass hint
            manual_start = None
        await query.edit_message_text("🚀 Đã nhận đủ thông tin! Bắt đầu dựng video...")
        await _enqueue_and_render(query.message, user.id, src_path, "", custom_hook, manual_start, cleanup_src=True)


async def handle_manual_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not _is_authorized(user.id if user else None):
        return
    sess = MANUAL_SESSIONS.get(user.id)
    if not sess:
        return

    txt = (update.message.text or "").strip()
    if not txt:
        return

    if sess["step"] == "wait_title":
        m_both = re.match(r"^(\d+(?:\.\d+)?)\s*\|\s*(.+)$", txt, flags=re.DOTALL)
        if m_both:
            MANUAL_SESSIONS.pop(user.id, None)
            src_path = Path(sess["video_path"])
            await _enqueue_and_render(
                update.message, user.id, src_path, "", m_both.group(2).strip(), float(m_both.group(1)), cleanup_src=True
            )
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
            f"✅ Đã lưu tiêu đề:\n`{txt}`\n\n"
            "✍️ Bước 2/2: Nhắn giây bắt đầu Hook (vd `10.8`) hoặc bấm nút bên dưới:",
            reply_markup=markup,
            parse_mode="Markdown",
        )
    elif sess["step"] == "wait_start":
        try:
            sec = float(txt.replace(",", "."))
        except ValueError:
            await update.message.reply_text("Vui lòng nhập một số giây hợp lệ (vd `10.8`) hoặc bấm nút ✨ Để AI tự chọn giây.")
            return
        MANUAL_SESSIONS.pop(user.id, None)
        src_path = Path(sess["video_path"])
        await _enqueue_and_render(
            update.message, user.id, src_path, "", sess.get("custom_hook", ""), max(0.0, sec), cleanup_src=True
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
    if file_size_mb > 20.0:
        await msg.reply_text(
            f"Video nặng {file_size_mb:.1f}MB vượt giới hạn tải 20MB của Telegram Bot API. Vui lòng gửi bản nhẹ hơn (<= 20MB)."
        )
        return

    prefs = _get_prefs(user.id)
    hint, custom_hook, manual_start = _parse_caption_or_hook(msg.caption or "", prefs.get("pending_hook", ""))
    prefs["pending_hook"] = ""

    # Manual interactive mode when workflow == "manual" and no inline caption hook provided
    if prefs["workflow"] == "manual" and prefs["overlay_mode"] != "off" and not custom_hook and manual_start is None:
        _clear_manual_session(user.id)
        dl_msg = await msg.reply_text("📥 Đang tải video để vào chế độ thủ công...")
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
        }
        markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✨ Để AI tự viết tiêu đề", callback_data="man:ai_title"),
                InlineKeyboardButton("❌ Hủy", callback_data="man:cancel"),
            ]
        ])
        await dl_msg.edit_text(
            "✍️ Chế độ Thủ công — Bước 1/2: Nhập tiêu đề Hook\n"
            "Hãy nhắn tiêu đề bạn muốn hiện trên thẻ (đặt cụm nhấn màu xanh trong `{...}`, vd: `Bé gái {ném búa} xuống ao`).\n\n"
            "💡 *Mẹo:* Gõ nhanh `10.8 | Tiêu đề {...}` để nhập cả giây + tiêu đề trong 1 tin nhắn!",
            reply_markup=markup,
            parse_mode="Markdown",
        )
        return

    # Auto mode (or caption already provided)
    with tempfile.TemporaryDirectory() as tmp:
        src_path = Path(tmp) / "input.mp4"
        try:
            tg_file = await media.get_file()
            await tg_file.download_to_drive(custom_path=str(src_path))
        except BadRequest as exc:
            await msg.reply_text(f"Không tải được video: {exc}")
            return
        await _enqueue_and_render(msg, user.id, src_path, hint, custom_hook, manual_start, cleanup_src=False)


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
    app.add_handler(CommandHandler("menu", cmd_start))
    app.add_handler(CommandHandler("help", cmd_start))
    app.add_handler(CommandHandler("myid", cmd_myid))
    app.add_handler(CommandHandler("mode", cmd_mode))
    app.add_handler(CommandHandler("hook", cmd_hook))
    app.add_handler(CommandHandler("preset", cmd_preset))
    app.add_handler(CommandHandler("template", cmd_template))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.VIDEO, handle_video))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_manual_text))
    print("[*] Telegram Bot started (polling, Inline UI + Manual mode + Drive delivery)...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
