#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Generate Vietnamese CapCut/TikTok TTS audio for the video editor.

The previous project referenced this service but the executable file was missing
from the workspace.  This version deliberately pins the requested news voice
instead of silently falling back to another voice.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


REPO_DIR = Path(__file__).resolve().parent / "capcut_tts_api_repo"
VOICE_CATALOG = {
    "the_anh_28": {
        "voice_type": "multi_female_xinwenjieshuo_uranus_bigtts",
        "resource_id": "7637455039719640327",
        "name": "Nam Bản Tin (Thế Anh 28 News)",
    },
    "hoat_ngon": {
        "voice_type": "BV074_streaming",
        "resource_id": "7102355709945188865",
        "name": "Cô Gái Hoạt Ngôn (CapCut Hot)",
    },
    "nam_tiktok": {
        "voice_type": "BV075_streaming",
        "resource_id": "7102355803792740865",
        "name": "Thanh Niên Tự Tin (CapCut)",
    },
    "nam_tram": {
        "voice_type": "multi_male_felipe_uranus_bigtts",
        "resource_id": "7637456729696996628",
        "name": "Giọng Nam Trầm (Đạo Lý / Phóng Sự)",
    },
    "ngot_ngao": {
        "voice_type": "BV421_vivn_streaming",
        "resource_id": "7252594014782755330",
        "name": "Nhỏ Ngọt Ngào (CapCut)",
    },
    "review_phim": {
        "voice_type": "multi_female_richgirl_uranus_bigtts",
        "resource_id": "7637460351541447956",
        "name": "Review Phim New (TikTok Hot)",
    },
    "ban_tin_nu": {
        "voice_type": "multi_female_sisi_uranus_bigtts",
        "resource_id": "7637455857285860629",
        "name": "Bản Tin Nữ (Thời Sự VTV)",
    },
    "alex_dai_de": {
        "voice_type": "BV560_streaming",
        "resource_id": "7483736167565758992",
        "name": "Alex Đại Đế (Hài Hước / Troll)",
    },
    "chi_google": {
        "voice_type": "vi_female_huong",
        "resource_id": "7264854897953083905",
        "name": "Chị Google (Nữ Phổ Thông)",
    },
}


def _load_client():
    if not REPO_DIR.is_dir():
        raise RuntimeError(
            f"Thiếu CapCut SDK tại {REPO_DIR}. Hãy giữ thư mục capcut_tts_api_repo cạnh file này."
        )
    sys.path.insert(0, str(REPO_DIR))
    try:
        from capcut_tts_api import CapCutClient  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "Không import được capcut_tts_api. Chạy: python -m pip install requests"
        ) from exc
    return CapCutClient


def _first_audio_url(response: dict[str, Any]) -> str:
    tasks = ((response.get("data") or {}).get("tasks") or [])
    for task in tasks:
        payload = task.get("payload")
        if isinstance(payload, str):
            try:
                payload = json.loads(payload)
            except json.JSONDecodeError:
                payload = {}
        if not isinstance(payload, dict):
            continue
        for item in payload.get("audio_subtitles") or []:
            url = item.get("speech_url")
            if url:
                return str(url)
    raise RuntimeError(f"CapCut trả về task nhưng không có speech_url: {response}")


_TTS_VI_REPLACEMENTS: tuple[tuple[str, str], ...] = (
    # Abbreviations & internet slang
    (r"\bko\b", "không"),
    (r"\bk\b", "không"),
    (r"\bđc\b", "được"),
    (r"\bmn\b", "mọi người"),
    (r"\bsp\b", "sản phẩm"),
    (r"\bae\b", "anh em"),
    (r"\bvs\b", "với"),
    (r"\bib\b", "nhắn tin"),
    (r"\bcmts?\b", "bình luận"),
    (r"\bvid\b", "vi đê ô"),
    # Common English loanwords in TikTok/sales -> natural Vietnamese or phonetic
    (r"\bfreesize\b", "phờ ri sai"),
    (r"\bfreeship\b", "miễn phí vận chuyển"),
    (r"\bfeedback\b", "phản hồi"),
    (r"\breview\b", "đánh giá"),
    (r"\bcombo\b", "com bô"),
    (r"\bform\b", "phom"),
    (r"\bsize\b", "sai"),
    (r"\bship\b", "xíp"),
    (r"\bshop\b", "xốp"),
    (r"\bsale\b", "xêu"),
    (r"\bdeal\b", "điu"),
    (r"\bset\b", "xét"),
    (r"\bmix\b", "phối"),
    (r"\btrend\b", "xu hướng"),
    (r"\bhot\b", "hót"),
    (r"\bchill\b", "chiu"),
    (r"\bcrush\b", "cờ rớt"),
    (r"\bvideo\b", "vi đê ô"),
    (r"\bclip\b", "cờ líp"),
    (r"\blink\b", "linh"),
    (r"\bfull\b", "phun"),
    (r"\bbasic\b", "cơ bản"),
    (r"\boutfit\b", "bộ đồ"),
    (r"\btest\b", "thử"),
    (r"\bcheck\b", "kiểm tra"),
    (r"\border\b", "đặt hàng"),
    (r"\bbill\b", "hóa đơn"),
    (r"\bfollow\b", "theo dõi"),
    (r"\blike\b", "thích"),
    (r"\bshare\b", "chia sẻ"),
    (r"\btiktok\b", "tích tóc"),
    (r"\bdubai\b", "đu bai"),
    (r"\bcotton\b", "cốt tông"),
    (r"\bmini\b", "mi ni"),
    (r"\boke?y?\b", "ô kê"),
    (r"\bvip\b", "víp"),
    (r"\bled\b", "lét"),
    (r"\busb\b", "u ét bê"),
    (r"\buv\b", "u vê"),
    (r"\bAI\b", "ây ai"),
)


def _clean_tts_text(text: str) -> str:
    """Normalize text for Vietnamese CapCut TTS so multilingual models don't switch to English."""
    text = re.sub(r"[{}\[\]\"*`#_~]", "", text)
    text = text.replace("%", " phần trăm ").replace("&", " và ").replace("/", " ")
    for pattern, repl in _TTS_VI_REPLACEMENTS:
        flags = 0 if pattern == r"\bAI\b" else re.IGNORECASE
        text = re.sub(pattern, repl, text, flags=flags)
    text = re.sub(r"\s+([,.!?;:])", r"\1", text)
    return re.sub(r"\s+", " ", text).strip()


def _split_tts_chunks(text: str, max_chars: int = 180) -> list[str]:
    """Split long commentary into sentence/clause chunks <= max_chars for CapCut TTS stability."""
    cleaned = _clean_tts_text(text)
    if len(cleaned) <= max_chars:
        return [cleaned]

    parts = re.split(r"(?<=[.!?;,])\s+", cleaned)
    chunks: list[str] = []
    cur = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if len(part) > max_chars:
            # Fallback split by words if a single clause exceeds max_chars
            words = part.split()
            for w in words:
                if len(cur) + len(w) + 1 <= max_chars:
                    cur = f"{cur} {w}".strip()
                else:
                    if cur:
                        chunks.append(cur)
                    cur = w
        elif len(cur) + len(part) + 1 <= max_chars:
            cur = f"{cur} {part}".strip()
        else:
            if cur:
                chunks.append(cur)
            cur = part
    if cur:
        chunks.append(cur)
    return chunks


def _generate_single_chunk(
    client: Any,
    text: str,
    voice_info: dict[str, str],
    rate: str,
    output_file: Path,
    timeout: float,
    max_retries: int = 3,
) -> None:
    """Synthesize one TTS chunk with automatic retry on transient CapCut 231048/failed errors."""
    import requests

    last_err: Exception | None = None
    for attempt in range(max_retries):
        try:
            created = client.generate_speech(
                texts=text,
                voice=voice_info["voice_type"],
                resource_id=voice_info["resource_id"],
                rate=rate,
                wait=False,
            )
            tasks = ((created.get("data") or {}).get("tasks") or [])
            if not tasks:
                raise RuntimeError(f"CapCut không trả về task TTS: {created}")
            task_id = tasks[0]["id"]
            token = tasks[0]["token"]
            deadline = time.monotonic() + timeout
            response = None
            while time.monotonic() < deadline:
                response = client.query_tts_task(task_id, token)
                query_tasks = ((response.get("data") or {}).get("tasks") or [])
                status = query_tasks[0].get("status") if query_tasks else ""
                if status in {"succeed", "success"}:
                    break
                if status in {"failed", "error"}:
                    raise RuntimeError(f"CapCut TTS thất bại: {response}")
                time.sleep(1.0)
            else:
                raise TimeoutError(f"CapCut TTS timeout sau {timeout}s: {response}")

            speech_url = _first_audio_url(response)
            output_file.parent.mkdir(parents=True, exist_ok=True)
            with requests.get(speech_url, stream=True, timeout=60) as download:
                download.raise_for_status()
                with output_file.open("wb") as handle:
                    for chunk in download.iter_content(chunk_size=1024 * 256):
                        if chunk:
                            handle.write(chunk)
            if output_file.stat().st_size == 0:
                raise RuntimeError(f"CapCut trả về file rỗng: {output_file}")
            return
        except Exception as exc:
            last_err = exc
            if attempt < max_retries - 1:
                wait_s = 2 * (attempt + 1)
                print(f"[WARN] CapCut TTS lỗi ({exc}), thử lại sau {wait_s}s ({attempt + 1}/{max_retries - 1})...")
                time.sleep(wait_s)
    raise RuntimeError(str(last_err))


def generate_speech(
    text: str,
    output_path: str | Path,
    voice: str = "the_anh_28",
    rate: str = "1.30",
    timeout: float = 120.0,
) -> Path:
    """Generate one MP3 with the explicitly selected CapCut voice (auto-chunking long commentary)."""
    if not text.strip():
        raise ValueError("text không được rỗng")
    voice_info = VOICE_CATALOG.get(voice)
    if voice_info is None:
        valid = ", ".join(sorted(VOICE_CATALOG))
        raise ValueError(f"Voice không hợp lệ: {voice}. Chọn một trong: {valid}")

    client_cls = _load_client()
    client = client_cls()
    chunks = _split_tts_chunks(text, max_chars=180)
    print(f"[*] CapCut voice: {voice_info['name']} ({voice_info['voice_type']}) | chunks={len(chunks)}")
    print(f"[*] Text: {text}")

    output = Path(output_path).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    if len(chunks) == 1:
        _generate_single_chunk(client, chunks[0], voice_info, rate, output, timeout)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            part_files: list[Path] = []
            for idx, chunk_text in enumerate(chunks):
                part_mp3 = tmp_dir / f"part_{idx:03d}.mp3"
                _generate_single_chunk(client, chunk_text, voice_info, rate, part_mp3, timeout)
                part_files.append(part_mp3)

            cmd = ["ffmpeg", "-y"]
            for pf in part_files:
                cmd.extend(["-i", str(pf)])
            inputs_tag = "".join(f"[{i}:a]" for i in range(len(part_files)))
            cmd.extend([
                "-filter_complex", f"{inputs_tag}concat=n={len(part_files)}:v=0:a=1[aout]",
                "-map", "[aout]", "-c:a", "libmp3lame", "-b:a", "192k", str(output),
            ])
            res = subprocess.run(cmd, capture_output=True, text=True, check=False)
            if res.returncode != 0 or not output.exists():
                raise RuntimeError(f"Lỗi ghép các đoạn TTS: {res.stderr[-400:]}")

    print(f"[+] Đã lưu voiceover: {output}")
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description="CapCut TTS voice generator")
    parser.add_argument("--text", required=True, help="Nội dung cần đọc")
    parser.add_argument("--voice", default="the_anh_28", choices=sorted(VOICE_CATALOG))
    parser.add_argument("--rate", default="1.30", help="Tốc độ CapCut, ví dụ 1.30")
    parser.add_argument("-o", "--output", required=True, help="Đường dẫn MP3 đầu ra")
    args = parser.parse_args()
    generate_speech(args.text, args.output, args.voice, args.rate)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
