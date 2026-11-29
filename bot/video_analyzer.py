#!/usr/bin/env python3
"""Analyze a video via contact sheet + Vision AI with rate-limit spacing, 429 retry, custom hook, and trim bounds."""

from __future__ import annotations

import base64
import fcntl
import json
import math
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

import requests

LAST_CALL_FILE = Path("/tmp/editbancontent_gemini_last.ts")


def load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ[k.strip()] = v.strip().strip('"').strip("'")


def _wait_rate_limit(min_interval: float) -> None:
    """Enforce minimum spacing between Vision API calls across processes."""
    if min_interval <= 0:
        return
    LAST_CALL_FILE.parent.mkdir(parents=True, exist_ok=True)
    with LAST_CALL_FILE.open("a+", encoding="utf-8") as lock_f:
        fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
        try:
            lock_f.seek(0)
            raw = lock_f.read().strip()
            last_ts = float(raw) if raw else 0.0
            elapsed = time.time() - last_ts
            if elapsed < min_interval:
                wait_s = min_interval - elapsed
                print(f"[RATE_LIMIT] Chờ {wait_s:.1f}s để giãn cách Gemini API...", flush=True)
                time.sleep(wait_s)
            lock_f.seek(0)
            lock_f.truncate()
            lock_f.write(f"{time.time():.3f}")
            lock_f.flush()
        finally:
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)


def _post_with_retry(url: str, *, headers: dict | None = None, payload: dict, max_retries: int = 3) -> requests.Response:
    """POST with automatic backoff on 429/503 rate limits."""
    backoff_schedule = [20, 40, 60]
    for attempt in range(max_retries + 1):
        resp = requests.post(url, headers=headers, json=payload, timeout=90)
        if resp.status_code not in {429, 503} or attempt == max_retries:
            resp.raise_for_status()
            return resp
        retry_after = resp.headers.get("Retry-After")
        wait_s = int(retry_after) if (retry_after and retry_after.isdigit()) else backoff_schedule[min(attempt, len(backoff_schedule) - 1)]
        print(f"[RATE_LIMIT] HTTP {resp.status_code}, tự động thử lại sau {wait_s}s (lần {attempt + 1}/{max_retries})...", flush=True)
        time.sleep(wait_s)
    return resp


def probe_duration(video_path: Path) -> float:
    res = subprocess.run(
        [
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_format", str(video_path),
        ],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(res.stdout)
    return float(data.get("format", {}).get("duration", 0.0))


def extract_contact_sheet(video_path: Path, out_jpg: Path, max_tiles: int = 20) -> tuple[float, int]:
    """Extract a 5x4 contact sheet and return (step_seconds, tile_count)."""
    dur = probe_duration(video_path)
    if dur <= 0:
        raise RuntimeError(f"Cannot probe duration: {video_path}")

    step = 1.0 if dur <= max_tiles else dur / max_tiles
    fps = 1.0 / step
    tiles = min(max_tiles, max(1, int(math.floor(dur / step))))
    cols = 5
    rows = max(1, math.ceil(tiles / cols))

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(video_path),
            "-vf", f"fps={fps:.4f},scale=320:-1,tile={cols}x{rows}",
            "-frames:v", "1", "-q:v", "4", str(out_jpg),
        ],
        capture_output=True, text=True, check=True,
    )
    return step, tiles


def _build_prompt(
    duration: float,
    step: float,
    tiles: int,
    hint: str = "",
    custom_hook: str = "",
    commentary_mode: bool = False,
    commentary_style: str = "funny",
) -> str:
    min_start = round(min(3.5, max(1.0, duration * 0.25)), 1)
    max_start = round(max(min_start + 0.5, duration - 3.2), 1)
    hint_line = f"Gợi ý ngữ cảnh từ người dùng: {hint}\n" if hint else ""
    hook_rule = (
        f'  "hook_text": "{custom_hook}",\n'
        if custom_hook
        else '  "hook_text": "<tiêu đề tin tức tiếng Việt 12-20 từ, đặt 1 cụm từ đắt giá nhất trong cặp ngoặc {...} để tô màu nhấn, KHÔNG ghi giá tiền cụ thể>",\n'
    )
    target_words = max(25, int(round(duration * 3.3)))
    if commentary_mode and commentary_style == "review5":
        comm_rule = (
            f'  "commentary": "<kịch bản review 5 nhịp đúng giọng người dùng thật chia sẻ, tâm sự tự nhiên, KHÔNG cần hài hước, KHÔNG văn sáo rỗng, KHÔNG ghi giá tiền ({target_words - 10} đến {target_words + 15} từ, xưng mình-mọi người): '
            '(1) Hook lý do bán chạy/phải chờ hàng; (2) Tâm lý chốt sớm khi giá còn ưu đãi; (3) Mô tả chất liệu/cấu tạo thật + chặn trước hiểu nhầm của khách; '
            '(4) 1 mẹo dùng/bảo quản cho bền; (5) Chốt tính ứng dụng hằng ngày, ít lỗi thời>",\n'
        )
    elif commentary_mode:
        comm_rule = (
            f'  "commentary": "<kịch bản bình luận suốt video từ đầu tới cuối theo VIBE HÀI HƯỚC, dí dỏm, bắt trend, kể chuyện tự nhiên, khoảng {target_words - 8} đến {target_words + 8} từ tiếng Việt khớp diễn biến từng cảnh, không ghi giá tiền>",\n'
        )
    else:
        comm_rule = ""
    return (
        f"Ảnh đính kèm là bảng khung hình (contact sheet) của một video dài {duration:.1f} giây, "
        f"gồm {tiles} ô xếp từ trái sang phải, trên xuống dưới; mỗi ô cách nhau {step:.2f} giây "
        f"(ô 1 = 0.0s, ô 2 = {step:.2f}s, ô k = (k-1)*{step:.2f}s).\n"
        f"{hint_line}"
        "Hãy xem diễn biến câu chuyện và trả về DUY NHẤT một JSON hợp lệ (không markdown, không giải thích) gồm:\n"
        "{\n"
        f'  "hook_start": <số thực từ {min_start} đến {max_start}, là giây bắt đầu đoạn cao trào/bất ngờ nhất ở giữa hoặc cuối video, TUYỆT ĐỐI KHÔNG chọn 0.0>,\n'
        '  "main_start": <số thực >= 0.0, bỏ 1-2s mở đầu nếu thừa/logo/tĩnh, nếu vào thẳng nội dung thì để 0.0>,\n'
        f'  "main_end": <số thực <= {duration:.1f}, cắt bỏ đoạn outro/logo TikTok ở cuối nếu có, nếu không thì để {duration:.1f}>,\n'
        f"{hook_rule}"
        f"{comm_rule}"
        '  "voice_text": "<câu đọc AI ngắn 10-15 từ đọc trọn vẹn trong 3 giây đầu, không có dấu {}>",\n'
        '  "title_slug": "<ten_khong_dau_gach_duoi>"\n'
        "}"
    )


def _extract_json(raw: str) -> dict:
    raw = raw.strip()
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        raise ValueError(f"Model did not return JSON: {raw[:300]}")
    return json.loads(m.group(0))


def analyze_video(
    video_path: Path,
    hint: str = "",
    custom_hook: str = "",
    commentary_mode: bool = False,
    commentary_style: str = "funny",
) -> dict:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    load_dotenv(Path(__file__).resolve().parent / ".env")
    dur = probe_duration(video_path)
    min_interval = float(os.getenv("GEMINI_MIN_INTERVAL_SEC", "15"))

    with tempfile.TemporaryDirectory() as tmp:
        contact_jpg = Path(tmp) / "contact.jpg"
        step, tiles = extract_contact_sheet(video_path, contact_jpg)
        img_b64 = base64.b64encode(contact_jpg.read_bytes()).decode("ascii")

    prompt = _build_prompt(
        dur, step, tiles,
        hint=hint, custom_hook=custom_hook,
        commentary_mode=commentary_mode, commentary_style=commentary_style,
    )

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    vision_base = os.getenv("VISION_BASE_URL", "").strip().rstrip("/")
    vision_key = os.getenv("VISION_API_KEY", "").strip()
    vision_model = os.getenv("VISION_MODEL", "gemini-2.5-flash").strip()

    _wait_rate_limit(min_interval)

    if vision_base and vision_key:
        resp = _post_with_retry(
            f"{vision_base}/chat/completions",
            headers={"Authorization": f"Bearer {vision_key}", "Content-Type": "application/json"},
            payload={
                "model": vision_model,
                "temperature": 0.4,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}},
                    ],
                }],
            },
        )
        text = resp.json()["choices"][0]["message"]["content"]
    elif gemini_key:
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
        if gemini_key.startswith("AQ."):
            endpoint = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent?key={gemini_key}"
        else:
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
        resp = _post_with_retry(
            endpoint,
            payload={
                "contents": [{
                    "role": "user",
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "image/jpeg", "data": img_b64}},
                    ],
                }],
                "generationConfig": {"temperature": 0.4},
            },
        )
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    else:
        raise RuntimeError("Missing GEMINI_API_KEY or VISION_BASE_URL + VISION_API_KEY in .env")

    data = _extract_json(text)
    hook_start = float(data.get("hook_start", max(3.5, dur * 0.5)))
    hook_start = max(1.0, min(hook_start, max(1.0, dur - 3.2)))

    main_start = max(0.0, min(float(data.get("main_start", 0.0)), max(0.0, dur - 4.0)))
    main_end = min(dur, float(data.get("main_end", dur)))
    if main_end - main_start < 4.0:
        main_start, main_end = 0.0, dur

    hook_text = custom_hook.strip() if custom_hook.strip() else str(data.get("hook_text", "")).strip()
    voice_text = re.sub(r"[{}]", "", hook_text) if custom_hook.strip() else (str(data.get("voice_text", "")).strip() or re.sub(r"[{}]", "", hook_text))
    title_slug = str(data.get("title_slug", "video_auto")).strip()

    return {
        "duration": dur,
        "hook_start": round(hook_start, 2),
        "main_start": round(main_start, 2),
        "main_end": round(main_end, 2),
        "hook_text": hook_text,
        "voice_text": voice_text,
        "commentary": str(data.get("commentary", "")).strip(),
        "title_slug": title_slug,
    }


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python video_analyzer.py <video_path> [hint]")
        raise SystemExit(1)
    result = analyze_video(Path(sys.argv[1]), hint=" ".join(sys.argv[2:]))
    print(json.dumps(result, ensure_ascii=False, indent=2))
