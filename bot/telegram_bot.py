#!/usr/bin/env python3
"""Telegram Bot for automated & manual Hook 3.2s + Commentary video editing on VPS 3."""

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
REVIEW_SESSIONS: dict[int, dict] = {}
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
        "workflow": "auto",        # auto | manual
        "commentary_mode": "hook", # hook | full
        "template": os.getenv("DEFAULT_TEMPLATE", "mau_1_xanh"),
        "color_preset": os.getenv("DEFAULT_COLOR_PRESET", "natural_warm"),
        "voice": os.getenv("DEFAULT_VOICE", "the_anh_28"),
        "overlay_mode": os.getenv("DEFAULT_OVERLAY_MODE", "hook_3s"),
        "pending_hook": "",
    })


def _mark(active: bool, label: str) -> str:
    return f"✅ {label}" if active else label


def _build_main_menu(prefs: dict[str, str]) -> tuple[str, InlineKeyboardMarkup]:
    wf = prefs["workflow"]
    cm = prefs["commentary_mode"]
    ov = prefs["overlay_mode"]
    col = prefs["color_preset"]
    drive_on = "Google Drive" if os.getenv("GDRIVE_FOLDER_ID", "").strip() else "Telegram"

    wf_label = "Thủ công" if wf == "manual" else "Tự động AI"
    cm_label = {
        "hook": "Chỉ 3s đầu",
        "full": "AI bình hài",
        "review5": "AI review 5 nhịp",
        "voice": "Gửi giọng",
    }.get(cm, cm)
    ov_label = {"hook_3s": "Phủ 3.2s", "full": "Phủ hết", "off": "Tắt phủ"}.get(ov, ov)
    col_label = {
        "natural_warm": "Tự nhiên",
        "dark_matte": "Đen mờ",
        "warm_gold": "Vàng ấm",
        "cool_shift": "Xanh mát",
    }.get(col, col)

    text = (
        "Bảng điều khiển @Reuo1bot\n\n"
        f"• Luồng: {wf_label}  (Auto / Thủ công)\n"
        f"• Thoại: {cm_label}  (3s / Bình hài / Review 5 nhịp / Gửi giọng)\n"
        f"• Phủ: {ov_label}  (3.2s / Phủ hết / Tắt phủ)\n"
        f"• Màu: {col_label}  (Tự nhiên / Đen mờ / Vàng ấm / Xanh mát)\n"
        f"• Trả video: {drive_on}\n\n"
        "Bấm nút bên dưới để đổi, rồi gửi video vào đây:"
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
            InlineKeyboardButton("Hướng dẫn nhanh", callback_data="act:help"),
            InlineKeyboardButton("Reset mặc định", callback_data="act:reset"),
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
    prefs = _get_prefs(update.effective_user.id)
    text, markup = _build_main_menu(prefs)
    await update.message.reply_text(text, reply_markup=markup)


async def cmd_myid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id if update.effective_user else None
    if uid is not None:
        await update.message.reply_text(f"Telegram User ID của bạn là: {uid}")


async def cmd_mode(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_authorized(update.effective_user.id if update.effective_user else None):
        return
    val = (context.args[0] if context.args else "").strip().lower()
    mapping = {"3s": "hook_3s", "hook_3s": "hook_3s", "hook": "hook_3s", "full": "full", "all": "full", "off": "off", "tat": "off"}
    if val not in mapping:
        await update.message.reply_text("Chọn: /mode 3s | /mode full | /mode off")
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


def _render_from_plan_sync(src_path: Path, plan: dict, prefs: dict[str, str]) -> tuple[Path, Path, dict | None]:
    out_root = ROOT / "output_videos"
    cmd = [
        PYTHON_BIN,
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
    ]
    if plan.get("commentary"):
        cmd.extend(["--commentary", plan["commentary"]])
    if plan.get("commentary_audio"):
        cmd.extend(["--commentary-audio", plan["commentary_audio"]])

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

    return mp4_path, thumb_path, drive_info


async def _enqueue_render_plan(
    reply_target,
    user_id: int,
    src_path: Path,
    plan: dict,
    cleanup_src: bool = False,
) -> None:
    global QUEUED_COUNT
    prefs = _get_prefs(user_id)

    QUEUED_COUNT += 1
    pos = QUEUED_COUNT
    if PROCESS_LOCK.locked():
        status = await reply_target.reply_text(f"⏳ Đã xếp hàng render (vị trí #{pos})...")
    else:
        status = await reply_target.reply_text("🎬 Đang render video & đẩy lên Drive...")

    try:
        async with PROCESS_LOCK:
            mp4_path, thumb_path, drive_info = await asyncio.to_thread(
                _render_from_plan_sync, src_path, plan, prefs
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
                caption += f"\n\nLink xem/tải Drive:\n{drive_info['webViewLink']}"
                if thumb_path and thumb_path.exists():
                    with thumb_path.open("rb") as tf:
                        await reply_target.reply_photo(photo=tf, caption=caption[:1024], reply_markup=menu_markup)
                else:
                    await reply_target.reply_text(caption, reply_markup=menu_markup)
            else:
                await status.edit_text(f"Đã dựng xong ({size_mb:.1f}MB)! Đang gửi video lên Telegram...")
                if thumb_path and thumb_path.exists():
                    with thumb_path.open("rb") as tf:
                        await reply_target.reply_photo(photo=tf)
                with mp4_path.open("rb") as vf:
                    await reply_target.reply_video(video=vf, caption=caption[:1024], supports_streaming=True, reply_markup=menu_markup)

            shutil.rmtree(mp4_path.parent, ignore_errors=True)
            await status.delete()
    except Exception as exc:
        import traceback
        traceback.print_exc()
        await status.edit_text(f"❌ Lỗi render: {exc}")
    finally:
        QUEUED_COUNT = max(0, QUEUED_COUNT - 1)
        if cleanup_src:
            src_path.unlink(missing_ok=True)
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
    style_label = "Review 5 nhịp tự nhiên" if _get_prefs(user_id).get("commentary_mode") == "review5" else "Bình luận hài hước"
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
        if data == "cyc:wf":
            prefs["workflow"] = "manual" if prefs["workflow"] == "auto" else "auto"
            text, markup = _build_main_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "cyc:cm":
            order = ["hook", "full", "review5", "voice"]
            cur = prefs["commentary_mode"]
            prefs["commentary_mode"] = order[(order.index(cur) + 1) % len(order)] if cur in order else "hook"
            text, markup = _build_main_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "cyc:ov":
            order = ["hook_3s", "full", "off"]
            cur = prefs["overlay_mode"]
            prefs["overlay_mode"] = order[(order.index(cur) + 1) % len(order)] if cur in order else "hook_3s"
            text, markup = _build_main_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
        elif data == "cyc:col":
            order = ["natural_warm", "dark_matte", "warm_gold", "cool_shift"]
            cur = prefs["color_preset"]
            prefs["color_preset"] = order[(order.index(cur) + 1) % len(order)] if cur in order else "natural_warm"
            text, markup = _build_main_menu(prefs)
            await query.edit_message_text(text, reply_markup=markup)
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
                "1) Tự động AI: gửi video là bot tự xem, chọn cao trào, dựng & trả link Drive.\n"
                "2) Thủ công: chuyển Luồng -> Thủ công rồi gửi video, bot sẽ hỏi từng bước (Tiêu đề, Giây, Lời bình).\n"
                "3) Gửi kèm caption: gõ `Tiêu đề {nhấn màu}` hoặc `10.8 | Tiêu đề {nhấn màu}` ngay lúc gửi video.\n"
                "4) Gửi giọng riêng: chuyển Thoại -> Gửi giọng, gửi video rồi gửi file âm thanh (.mp3/.m4a/.ogg)."
            )
        elif data == "act:reset":
            _clear_manual_session(user.id)
            _clear_review_session(user.id)
            USER_PREFS.pop(user.id, None)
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
            "title_slug": "voice_custom_video",
        }
    else:
        await dl_msg.edit_text("🤖 Đang phân tích điểm cao trào & tiêu đề Hook để ghép cùng giọng của bạn...")
        plan = await asyncio.to_thread(analyze_video, src_path, sess.get("hint", ""), custom_hook, False)
        if manual_start is not None:
            plan["hook_start"] = manual_start
        plan["commentary_audio"] = str(audio_path)

    await dl_msg.delete()
    await _enqueue_render_plan(msg, user.id, src_path, plan, cleanup_src=True)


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

    # 1. Manual workflow (when overlay != off and not already overridden by caption)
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
            "manual_start": None,
        }
        markup = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✨ Để AI tự viết tiêu đề", callback_data="man:ai_title"),
                InlineKeyboardButton("❌ Hủy", callback_data="man:cancel"),
            ]
        ])
        await dl_msg.edit_text(
            "✍️ Chế độ Thủ công — Bước 1: Nhập tiêu đề Hook\n"
            "Hãy nhắn tiêu đề bạn muốn hiện trên thẻ (đặt cụm nhấn màu xanh trong {...}, vd: Bé gái {ném búa} xuống ao).\n\n"
            "Mẹo: Gõ nhanh 10.8 | Tiêu đề {...} để nhập cả giây + tiêu đề trong 1 tin nhắn!",
            reply_markup=markup,
        )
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
    app.add_handler(CommandHandler("menu", cmd_start))
    app.add_handler(CommandHandler("help", cmd_start))
    app.add_handler(CommandHandler("myid", cmd_myid))
    app.add_handler(CommandHandler("mode", cmd_mode))
    app.add_handler(CommandHandler("hook", cmd_hook))
    app.add_handler(CommandHandler("preset", cmd_preset))
    app.add_handler(CommandHandler("template", cmd_template))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.VIDEO | filters.Document.VIDEO, handle_video))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO | filters.Document.AUDIO, handle_voice_or_audio))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_manual_text))
    print("[*] Telegram Bot started (polling, Inline UI + Manual + Commentary Approval + Drive)...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
