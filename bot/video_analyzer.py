#!/usr/bin/env python3
"""Analyze a video like a human/agent: watch full MP4 (video+audio) via Gemini Files API + 2-step reasoning."""

from __future__ import annotations

import base64
try:
    import fcntl
except ImportError:
    fcntl = None  # Windows dev testing
import json
import math
import os
import random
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
    if min_interval <= 0 or fcntl is None:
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


def _post_with_retry(url: str, *, headers: dict | None = None, payload: dict, max_retries: int = 3,
                     timeout: float = 90) -> requests.Response:
    """POST with short automatic backoff on 429/503 (model fallback / key rotation handles longer outages)."""
    backoff_schedule = [8, 15, 25]
    for attempt in range(max_retries + 1):
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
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
    """Fallback high-res 5x4 contact sheet."""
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
            "-vf", f"fps={fps:.4f},scale=480:-1,tile={cols}x{rows}",
            "-frames:v", "1", "-q:v", "2", str(out_jpg),
        ],
        capture_output=True, text=True, check=True,
    )
    return step, tiles


def _upload_video_gemini(video_path: Path, api_key: str) -> str:
    """Upload MP4 to Gemini Files API so the model watches real video + audio, then wait until ACTIVE."""
    file_size = video_path.stat().st_size
    start_resp = requests.post(
        "https://generativelanguage.googleapis.com/upload/v1beta/files",
        headers={
            "x-goog-api-key": api_key,
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(file_size),
            "X-Goog-Upload-Header-Content-Type": "video/mp4",
            "Content-Type": "application/json",
        },
        json={"file": {"display_name": video_path.name}},
        timeout=60,
    )
    start_resp.raise_for_status()
    upload_url = start_resp.headers["X-Goog-Upload-URL"]

    with video_path.open("rb") as f:
        up_resp = requests.post(
            upload_url,
            headers={
                "Content-Length": str(file_size),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
            data=f,
            timeout=180,
        )
    up_resp.raise_for_status()
    file_info = up_resp.json()["file"]
    file_uri = file_info["uri"]
    file_name = file_info["name"]

    for _ in range(30):
        state = file_info.get("state")
        if state == "ACTIVE":
            return file_uri
        if state == "FAILED":
            raise RuntimeError(f"Gemini file processing failed: {file_info}")
        time.sleep(1.5)
        chk = requests.get(
            f"https://generativelanguage.googleapis.com/v1beta/{file_name}",
            headers={"x-goog-api-key": api_key},
            timeout=30,
        )
        chk.raise_for_status()
        file_info = chk.json()
    raise TimeoutError("Gemini video file processing timeout")


TTS_WORDS_PER_SEC = 4.1  # CapCut voice at rate 1.30 measured ~3.8-4.3 Vietnamese words/sec
_HISTORY_FILE = Path(tempfile.gettempdir()) / "editbancontent_recent_scripts.json"
_HISTORY_MAX_ITEMS = 12

# Price / promo talk that TikTok Shop flags (do NOT match non-money phrases like "tiết kiệm diện tích" or "đỡ tốn công")
_PRICE_RE = re.compile(
    r"\b(rẻ|đắt|hời|ưu đãi|giảm giá|khuyến mãi|trợ giá|săn sale|giá tốt|giá hời|"
    r"giá rẻ|siêu rẻ|tiết kiệm tiền|tiết kiệm chi phí|tiết kiệm được khối tiền|"
    r"đỡ tốn tiền|tốn tiền|tốn kém tiền|miễn phí vận chuyển|miễn ship|freeship|xả lỗ|thanh lý)\b"
    r"|\b\d+(?:[.,]\d+)?\s*(?:k|nghìn|ngàn|đồng|vnđ|vnd)\b",
    re.IGNORECASE,
)

# Matrix for controlled anti-repeat variation across consecutive videos
_STORY_ANGLES: list[tuple[str, str, str]] = [
    (
        "banter_situation",
        "Kể tình huống bực mình/lỉnh kỉnh có thật rồi bật sang cảnh trên hình",
        "Phong cách kiểu: 'Khổ nhất là sáng nào cũng lục tung tủ tìm cái kẹp...' (chỉ mượn giọng, không chép câu).",
    ),
    (
        "reverse_twist",
        "Nói ngược / tự thú ban đầu tưởng dở hoặc không thèm dùng, sau quay xe vì cảnh thật trên hình",
        "Phong cách kiểu: 'Thú thật lúc đầu tôi nghĩ món này làm màu thôi...' (chỉ mượn giọng, không chép câu).",
    ),
    (
        "myth_bust",
        "Bắt thẳng 1 nghi ngờ cụ thể mà người mua hay ngại nhìn từ hình (vd sợ lỏng, sợ vướng, sợ nhanh rách) rồi kiểm chứng ngay bằng thao tác",
        "Phong cách kiểu: 'Nhìn mỏng vậy ai cũng sợ dùng vài bữa là hỏng...' (chỉ mượn giọng, không chép câu).",
    ),
    (
        "before_after",
        "So sánh cách làm cũ rườm rà với đúng thao tác gọn lẹ đang diễn ra trên video",
        "Chỉ so khi nhìn rõ lợi ích thao tác; đi thẳng vào hành động, không kể lể dài dòng.",
    ),
    (
        "micro_detail",
        "Soi thẳng vào 1 chi tiết nhỏ ít ai để ý trên sản phẩm (mép bo, độ bám, tiếng lách cách, chân đế, ánh sáng) rồi kéo ra cảm giác dùng thật",
        "Phong cách kiểu: 'Khoan, để ý cái khớp nhỏ xíu chỗ này nè...' (chỉ mượn giọng, không chép câu).",
    ),
    (
        "callout_niche",
        "Gọi đúng nhóm người dùng theo tình huống thật đang hiện (tránh tuyệt đối câu mở 'Ai hay...' / 'Bạn nào hay...')",
        "Phong cách kiểu: 'Mấy bà nội trợ mà thấy cảnh này chắc mê...' (chỉ mượn giọng, không chép câu).",
    ),
    (
        "honest_verdict",
        "Nhận xét thật sau khi cầm/dùng: khen đúng 1 chỗ đáng tiền và nhắc khéo 1 lưu ý nhỏ cho người mua biết trước",
        "Lưu ý nhỏ giúp video nghe cực kỳ người thật; tránh khen kiểu quảng cáo.",
    ),
    (
        "straight_demo",
        "Vào thẳng hành động đang diễn ra ở giây hook như đang ngồi cạnh bình luận trực tiếp màn hình",
        "Phong cách kiểu: 'Nhìn kìa, kéo nhẹ một cái là...' (chỉ mượn giọng, không chép câu).",
    ),
]

_PERSONAS: list[tuple[str, str]] = [
    ("bestie_chat", "Cô bạn thân đang buôn chuyện thật tay — tự nhiên, có cảm thán ngắn ('thiệt luôn', 'mê ghê', 'hết ý'), linh hoạt 'mình / mấy bà / mọi người'."),
    ("picky_tester", "Người kỹ tính hay soi lỗi trước khi khen — xưng 'tôi / các bác' hoặc 'mình / các bác', nói thẳng thắn, câu gãy gọn, chỉ khen đúng chi tiết đã mắt."),
    ("busy_pragmatic", "Dân bận rộn ưa gọn nhanh — bỏ qua mọi câu rào đón, nói thẳng vào thao tác nhanh gọn ở từng cảnh."),
    ("witty_commentator", "Giọng kể hóm hỉnh, hơi trêu nhẹ tình huống — thỉnh thoảng tự hỏi tự đáp 1 câu ngắn 3-5 từ để giữ nhịp mắt."),
    ("calm_sharer", "Giọng chia sẻ ấm áp, điềm tĩnh — kể chậm rãi vừa phải, ưu tiên cảm giác thật khi cầm/đặt đồ vật trong không gian."),
]

_CARD_PATTERNS: list[tuple[str, str]] = [
    (
        "curiosity_contrast",
        "Tầng 1 gợi tò mò + nhấn xanh {...} ở 2-4 từ đinh || Tầng 2 kể sự thật/lật kèo ngắn (10-18 từ). Phong cách kiểu (sản phẩm khác, KHÔNG chép): 'NHÌN MỎNG MÀ {TREO NẶNG KHỎE GHÊ} || Tưởng dán tạm vài bữa ai dè treo nguyên chảo gang vẫn chưa xi nhê'",
    ),
    (
        "pain_relief",
        "Tầng 1 đánh đúng nỗi khó chịu + nhấn xanh {...} || Tầng 2 mô tả cảm giác nhẹ việc (10-18 từ). Phong cách kiểu (sản phẩm khác, KHÔNG chép): 'KHỎI CẢNH {DÂY SẠC RỐI NÙI} || Cuốn một vòng là gọn, bỏ túi xách không còn cảnh gỡ mãi không ra'",
    ),
    (
        "detail_spotlight",
        "Tầng 1 soi thẳng chi tiết ăn tiền + nhấn xanh {...} || Tầng 2 giải thích tác dụng thật (10-18 từ). Phong cách kiểu (sản phẩm khác, KHÔNG chép): 'ĂN TIỀN Ở {CÁI KHÓA GÀI NÀY} || Đậy lại bóp nhẹ là kín, lật ngược hộp canh cũng không rỉ giọt nào'",
    ),
    (
        "verdict_note",
        "Tầng 1 chốt nhận xét sắc + nhấn xanh {...} || Tầng 2 kèm bối cảnh dùng hợp nhất và 1 lưu ý thật (10-18 từ). Phong cách kiểu (sản phẩm khác, KHÔNG chép): '{MẶC MÁT THẬT} NHƯNG NÊN LẤY LỐ CỠ || Vải mỏng nhẹ đi nắng trưa vẫn thoáng, người đô con nên lên một cỡ'",
    ),
]

_CTA_PATTERNS: list[tuple[str, str]] = [
    ("variant_pick", "Gợi ý chọn phân loại/màu/cỡ hợp nhu cầu + chỉ nhẹ góc trái (vd 'Có mấy cỡ lận, mọi người bấm thử góc trái lựa đúng loại nhà mình nhé')."),
    ("situational_nudge", "Gắn CTA vào đúng tình huống vừa nói ở thân, KHÔNG copy nguyên văn 'bấm giỏ hàng góc trái xem chi tiết nhé' (vd 'Nhà nào hay trữ đồ lạnh cứ ghé góc trái ngó thử một bịch xem sao')."),
    ("casual_drop", "Chốt tự nhiên kiểu buông nhẹ cuối câu chuyện (vd 'Dùng quen rồi lười quay lại kiểu cũ luôn, chỗ đặt mình để ngay bên dưới nha')."),
    ("question_hook", "Hỏi gợi bình luận ngắn + hất nhẹ chỗ xem đồ (vd 'Có bác nào dùng kiểu này rồi thấy ổn không, ai chưa thử liếc góc trái coi nha')."),
    ("subtle_end", "Khép lại bằng trải nghiệm còn đọng lại rồi nhắc khéo 1 câu cực ngắn (vd 'Gọn vậy là đủ xài cả mấy tháng, mình gắn sẵn bên góc trái rồi đó')."),
]

_AI_CLICHE_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"\bcá nhân mình thấy\s*,?\s*", re.IGNORECASE), "", "cá nhân mình thấy"),
    (re.compile(r"\bhạn chế tình trạng\b", re.IGNORECASE), "giảm hẳn cảnh", "hạn chế tình trạng"),
    (re.compile(r"\btính ứng dụng(?:\s+cao)?\b", re.IGNORECASE), "dùng được nhiều việc", "tính ứng dụng"),
    (re.compile(r"\bsiêu phẩm\b", re.IGNORECASE), "món này", "siêu phẩm"),
    (re.compile(r"\bchân ái\b", re.IGNORECASE), "hợp ý ghê", "chân ái"),
    (re.compile(r"\bkhông thể thiếu\b", re.IGNORECASE), "rất đáng có", "không thể thiếu"),
    (re.compile(r"\bnâng tầm(?:\s+không gian)?\b", re.IGNORECASE), "làm gọn đẹp hẳn", "nâng tầm"),
    (re.compile(r"\bgiải pháp(?:\s+hoàn hảo|\s+tối ưu)?\b", re.IGNORECASE), "cách này", "giải pháp"),
    (re.compile(r"\bmột cách dễ dàng\b", re.IGNORECASE), "nhanh gọn", "một cách dễ dàng"),
    (re.compile(r"\bdùng khá tiện\b", re.IGNORECASE), "cầm lên thao tác gọn lẹ", "dùng khá tiện"),
    (re.compile(r"\bđáng đồng tiền(?:\s+bát gạo)?\b", re.IGNORECASE), "xài ổn áp thật sự", "đáng đồng tiền"),
    # TikTok Shop absolute / exaggeration terms that slip through despite the prompt
    (re.compile(r"\s*\b(?:an toàn\s+)?tuyệt đối\b", re.IGNORECASE), " an toàn", "tuyệt đối"),
    (re.compile(r"\s*(?:100\s*%|\b100 phần trăm\b|\bmột trăm phần trăm\b)", re.IGNORECASE), "", "100%"),
    (re.compile(r"\bcam kết\s*", re.IGNORECASE), "", "cam kết"),
    (re.compile(r"\bđảm bảo\b", re.IGNORECASE), "chắc chắn", "đảm bảo"),
    (re.compile(r"\bhoàn hảo\b", re.IGNORECASE), "ưng ý", "hoàn hảo"),
    (re.compile(r"\b(?:tốt nhất|đỉnh nhất|số một|số 1)\b", re.IGNORECASE), "ổn áp", "tốt nhất"),
    (re.compile(r"\bduy nhất\s*", re.IGNORECASE), "", "duy nhất"),
    (re.compile(r"\bvĩnh viễn\b", re.IGNORECASE), "rất lâu", "vĩnh viễn"),
]


def _load_script_history() -> list[dict]:
    if not _HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(_HISTORY_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_script_history(items: list[dict]) -> None:
    try:
        _HISTORY_FILE.write_text(
            json.dumps(items[-_HISTORY_MAX_ITEMS:], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def _pick_creative_brief(history: list[dict]) -> dict:
    """Pick angle/persona/card/cta excluding recently used options so consecutive scripts stay fresh."""
    def _pick_non_recent(pool: list[tuple], key: str, exclude_n: int):
        recent = [h.get(key) for h in history[-exclude_n:] if h.get(key)]
        candidates = [item for item in pool if item[0] not in recent]
        if not candidates:
            # Drop only the single most-recent if pool is smaller than exclude_n
            last_one = history[-1].get(key) if history else None
            candidates = [item for item in pool if item[0] != last_one] or pool
        return random.choice(candidates)

    angle = _pick_non_recent(_STORY_ANGLES, "angle_id", 4)
    persona = _pick_non_recent(_PERSONAS, "persona_id", 3)
    card_pat = _pick_non_recent(_CARD_PATTERNS, "card_pattern_id", 2)
    cta_pat = _pick_non_recent(_CTA_PATTERNS, "cta_pattern_id", 3)

    recent_voices = [str(h.get("voice_text", "")).strip() for h in history[-5:] if h.get("voice_text")]
    recent_ctas = [str(h.get("cta_tail", "")).strip() for h in history[-5:] if h.get("cta_tail")]
    return {
        "angle_id": angle[0],
        "angle_desc": angle[1],
        "angle_example": angle[2],
        "persona_id": persona[0],
        "persona_desc": persona[1],
        "card_pattern_id": card_pat[0],
        "card_pattern_desc": card_pat[1],
        "cta_pattern_id": cta_pat[0],
        "cta_pattern_desc": cta_pat[1],
        "recent_voices": recent_voices,
        "recent_ctas": recent_ctas,
    }


def _clean_ai_cliches(text: str) -> tuple[str, list[str]]:
    hits: list[str] = []
    out = text
    for pat, repl, label in _AI_CLICHE_PATTERNS:
        if pat.search(out):
            hits.append(label)
            out = pat.sub(repl, out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    out = re.sub(r"\s+([,.!?…])", r"\1", out)
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out, hits


def _plan_durations(durations: list[float]) -> dict:
    """Estimate final video length and body word budget the same way auto_hook_editor.py renders it."""
    total_dur = sum(durations)
    if len(durations) > 1:
        if total_dur >= 28.0:
            est_total = max(25.0, min(42.0, total_dur * 0.78))
        else:
            est_total = max(12.0, total_dur * 0.85)
        n_segs_min = max(5, int(est_total // 2.4))
        n_segs_max = max(n_segs_min + 3, int(est_total // 1.6))
    else:
        d = durations[0]
        hook_reuse = 3.2 if (d - 3.2) >= 9.0 else 0.0  # renderer drops the hook range from the body on longer clips
        est_total = 3.2 + max(1.0, d - hook_reuse) / 1.25 - 0.6
        n_segs_min, n_segs_max = 4, 8
    # Body voice starts after the ~3.2s hook voice + breath and must end ~0.2s before the video ends
    body_sec = max(3.0, est_total - 3.55)
    max_words = max(12, int(round(body_sec * TTS_WORDS_PER_SEC)))
    min_words = max(8, int(round(body_sec * 2.8)))
    return {
        "target_total": est_total,
        "body_sec": body_sec,
        "min_words": min_words,
        "max_words": max_words,
        "n_segs_min": n_segs_min,
        "n_segs_max": n_segs_max,
    }


_DANGLING_TAIL = {
    "và", "nhưng", "mà", "thì", "là", "của", "với", "cho", "rất", "cực", "kỳ", "siêu",
    "quá", "thật", "nên", "để", "vì", "khi", "đã", "đang", "sẽ", "cũng", "luôn", "lại", "hơn",
}


def _trim_words(text: str, limit: int) -> str:
    """Trim text to `limit` words at a natural boundary and keep {highlight} braces balanced."""
    words = text.split()
    if len(words) <= limit:
        return text
    cut = " ".join(words[:limit])
    min_keep = max(4, int(limit * 0.5))
    m = re.search(r"^(.*[,.!?…])\s", cut + " ")
    brace_end = cut.rfind("}")
    if m and len(m.group(1).split()) >= min_keep:
        cut = m.group(1)
    elif brace_end != -1 and len(cut[: brace_end + 1].split()) >= min_keep:
        cut = cut[: brace_end + 1]  # end right after the highlighted phrase
    tail = cut.split()
    for _ in range(2):  # drop a dangling connector/intensifier left at the end
        if len(tail) > min_keep and tail[-1].strip(",.!?…").lower() in _DANGLING_TAIL:
            tail.pop()
    cut = " ".join(tail).rstrip(" ,;:-")
    if cut.count("{") > cut.count("}"):
        cut += "}"
    elif cut.count("}") > cut.count("{"):
        cut = cut.replace("}", "")
    return cut


def _fit_commentary(text: str, max_words: int) -> str:
    """Only trim genuinely overlong commentary cleanly without jumping from sentence 1 straight to CTA."""
    if len(text.split()) <= max_words:
        return text
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s.strip()]
    if len(sentences) <= 1:
        return _trim_words(text, max_words)
    # Keep first sentence + closing CTA; drop trailing excess middle sentences first while keeping flow intact
    last = sentences[-1]
    middle = sentences[1:-1]
    head = sentences[0]
    used = len(head.split()) + len(last.split())
    kept_mid: list[str] = []
    for s in middle:
        n = len(s.split())
        if used + n <= max_words:
            kept_mid.append(s)
            used += n
    if not kept_mid and used > max_words and len(head.split()) + len(last.split()) > max_words:
        return _trim_words(f"{head} {last}", max_words)
    return " ".join([head] + kept_mid + [last])


def _build_prompt(
    duration: float,
    hint: str = "",
    custom_hook: str = "",
    commentary_mode: bool = False,
    commentary_style: str = "funny",
    is_contact_sheet: bool = False,
    step: float = 1.0,
    tiles: int = 1,
    durations: list[float] | None = None,
    brief: dict | None = None,
) -> str:
    dur_list = durations or [duration]
    multi_video = len(dur_list) > 1
    total_dur = sum(dur_list)
    first_dur = dur_list[0]
    min_start = round(min(3.5, max(1.0, first_dur * 0.25)), 1)
    max_start = round(max(min_start + 0.5, first_dur - 3.2), 1)
    if brief is None:
        brief = _pick_creative_brief(_load_script_history())

    hint_line = (
        "=== THÔNG TIN SẢN PHẨM CHÍNH THỨC DO NGƯỜI DÙNG CUNG CẤP (NGUỒN CHUẨN BẮT BUỘC) ===\n"
        f"{hint}\n"
        "QUY TẮC BẮT BUỘC KHI CÓ THÔNG TIN SẢN PHẨM TRÊN:\n"
        "- BẮT BUỘC dùng đúng tên sản phẩm, chất liệu, công dụng, cách dùng và không gian sử dụng theo đúng mô tả người dùng cung cấp (nếu hình ảnh dễ nhìn nhầm thì ƯU TIÊN TUYỆT ĐỐI thông tin người dùng, KHÔNG tự đoán sai hoặc bịa thêm công dụng lệch mô tả).\n"
        "- Gọi sản phẩm bằng ngôn ngữ tự nhiên đúng ngữ cảnh nói chuyện, KHÔNG đọc máy móc nguyên tiêu đề danh mục TMĐT.\n"
        "- Nếu đoạn mô tả người dùng dán từ sàn TMĐT có dính giá tiền, khuyến mãi, link, số điện thoại hay từ cấm TikTok Shop thì TỰ ĐỘNG LỌC BỎ.\n"
        "=========================================================================\n"
        if hint
        else ""
    )
    if multi_video:
        dur_desc = ", ".join(f"Video {i} dài {d:.1f}s" for i, d in enumerate(dur_list))
        media_desc = (
            f"Bạn nhận được {len(dur_list)} video nguồn ({dur_desc}). "
            "Hãy xem kỹ cả hình ảnh lẫn âm thanh của TẤT CẢ các video để chọn lọc các đoạn đắt giá nhất từ mỗi video và cắt ghép mượt mà thành 1 video thống nhất."
        )
    else:
        media_desc = (
            f"Ảnh đính kèm là contact sheet của video dài {duration:.1f}s ({tiles} ô, mỗi ô cách {step:.2f}s)."
            if is_contact_sheet
            else f"Hãy xem kỹ cả hình ảnh lẫn âm thanh trong video dài {duration:.1f} giây này."
        )

    anti_repeat_block = ""
    if brief.get("recent_voices") or brief.get("recent_ctas"):
        lines_ar = ["CHỐNG LẶP KỊCH BẢN (ĐÃ DÙNG Ở CÁC VIDEO TRƯỚC — TUYỆT ĐỐI KHÔNG VIẾT NA NÁ):"]
        if brief.get("recent_voices"):
            lines_ar.append("- Câu mở hook vừa dùng gần đây (phải đổi hẳn cấu trúc & cách vào): " + " | ".join(f'"{v}"' for v in brief["recent_voices"]))
        if brief.get("recent_ctas"):
            lines_ar.append("- Câu kết/CTA vừa dùng gần đây (phải đổi hẳn cách chốt): " + " | ".join(f'"{c}"' for c in brief["recent_ctas"]))
        anti_repeat_block = "\n".join(lines_ar) + "\n"

    creative_block = (
        f"=== ĐỊNH HƯỚNG SÁNG TẠO RIÊNG CHO VIDEO NÀY (BẮT BUỘC THEO ĐÚNG SẮC THÁI) ===\n"
        f"- Góc kể chuyện [{brief['angle_id']}]: {brief['angle_desc']}. ({brief['angle_example']})\n"
        f"- Vai người nói / Persona [{brief['persona_id']}]: {brief['persona_desc']}\n"
        f"- Kiểu thẻ 2 tầng [{brief['card_pattern_id']}]: {brief['card_pattern_desc']}\n"
        f"- Kiểu kết/CTA [{brief['cta_pattern_id']}]: {brief['cta_pattern_desc']}\n"
        "- LƯU Ý: Mọi câu 'phong cách kiểu' ở trên chỉ để minh họa GIỌNG ĐIỆU (thuộc sản phẩm khác). TUYỆT ĐỐI KHÔNG chép lại câu chữ ví dụ — phải viết câu mới bám đúng sản phẩm và cảnh trong video này.\n"
        f"{anti_repeat_block}"
        "==============================================================================\n"
    )

    hook_rule = (
        f'  "hook_text": "{custom_hook}",\n'
        if custom_hook
        else (
            '  "hook_text": "<Thẻ 2 tầng ngăn bằng ||. '
            'Tầng 1: 4-8 từ IN HOA khơi tò mò hoặc nêu tình huống đinh, đặt {...} quanh 2-4 từ đắt giá để tô xanh (không spoil hết tên/công dụng nếu chưa cần) || '
            'Tầng 2: 10-18 từ văn nói tự nhiên lật góc, bổ sung bối cảnh hoặc cảm xúc thật (TUYỆT ĐỐI không lặp lại ý Tầng 1 kiểu tờ rơi thông số, không giá, không từ cấm). '
            f'Áp dụng đúng kiểu [{brief["card_pattern_id"]}] đã giao ở trên>",\n'
        )
    )

    plan_d = _plan_durations(dur_list)
    target_total = plan_d["target_total"]
    body_sec = plan_d["body_sec"]
    min_words = plan_d["min_words"]
    max_words = plan_d["max_words"]
    n_segs_min, n_segs_max = plan_d["n_segs_min"], plan_d["n_segs_max"]

    voice_rule = (
        '  "voice_text": "<Câu Hook mở đầu 8-13 từ (TỐI ĐA 13 từ), đọc trọn 2.4-3.0s ở đoạn hook. '
        f'Viết đúng theo Góc [{brief["angle_id"]}] và Vai [{brief["persona_id"]}]. '
        'Đời thường như đang buôn chuyện với người xem, KHÔNG dấu {}, KHÔNG dùng các mẫu sáo như Sợ... thì né..., Ai hay..., Nếu bạn đang...>",\n'
    )

    if commentary_mode and commentary_style == "rewrite":
        if is_contact_sheet:
            comm_rule = (
                f'  "commentary": "<Chỉ có hình ảnh từng mốc giây, nối tiếp NGAY SAU câu voice_text vừa viết ở trên (khoảng {body_sec:.1f}s, tối đa {max_words} từ). '
                'Kể tự nhiên diễn biến từng cảnh theo đúng Vai người nói đã chọn, câu dài ngắn xen kẽ có nhịp thở, không bịa lời không có trên hình, không giá tiền>",\n'
            )
        else:
            comm_rule = (
                f'  "commentary": "<Nghe kỹ lời thoại gốc trong video và VIẾT LẠI NHẸ NHÀNG (đổi khoảng 20-30% từ ngữ/cách diễn đạt để tránh trùng), '
                f'nối tiếp NGAY SAU câu voice_text vừa viết ở trên, giữ đúng mạch ý và tông giọng của bản gốc (tối đa {max_words} từ, '
                f'độ dài vừa vặn {min_words}-{max_words} từ). Nếu cuối clip chưa có lời kết, khép theo kiểu [{brief["cta_pattern_id"]}]. KHÔNG ghi giá tiền>",\n'
            )
    elif commentary_mode and commentary_style == "review5":
        comm_rule = (
            f'  "commentary": "<Phần thoại nối tiếp NGAY SAU dấu ngắt của voice_text vừa viết ở trên — đọc liền thành một hơi kể chuyện thống nhất (dự kiến ~{body_sec:.1f}s, TỐI ĐA {max_words} từ, không cần ép nhồi chữ nếu clip ngắn ít cảnh). '
            'BẮT BUỘC ĐỦ KHUNG BÁN HÀNG TIKTOK SHOP nhưng kể như người thật, KHÔNG gạch đầu dòng, KHÔNG báo cáo thông số: '
            '(1) BỐI CẢNH/NỖI ĐAU: 1 câu nối từ hook vào đúng pain_point trong product_analysis (tình huống thật người xem gặp hằng ngày); '
            '(2) DEMO ĐIỂM BÁN: kể 1-2 selling_points đang hiện rõ trên hình theo đúng thứ tự proof_moments, mắt thấy thao tác nào nói thao tác đó; '
            '(3) NIỀM TIN: 1 chi tiết làm người xem tin (chất liệu/độ chắc nhìn thấy, cảm giác cầm thật, hoặc 1 lưu ý nhỏ thật thà) — không bịa thông số; '
            f'(4) CHỐT: khép theo kiểu [{brief["cta_pattern_id"]}]: {brief["cta_pattern_desc"]}. '
            'Clip ngắn được gộp (1)+(2) hoặc (2)+(3) trong cùng câu, nhưng không được bỏ DEMO và CHỐT. '
            'TUYỆT ĐỐI KHÔNG lặp lại ý hay cụm từ của voice_text/hook_text, KHÔNG chào hỏi, KHÔNG bịa hiểu nhầm/mẹo bảo quản nếu hình không có. '
            'NHỊP CÂU CO GIÃN TỰ NHIÊN theo Vai đã giao: xen câu cực ngắn 3-6 từ để nhấn (vd: Nhìn kỹ chỗ này., Khác hẳn luôn.) với câu kể 10-16 từ; dùng từ nối khẩu ngữ (nhưng mà, tính ra, nói thiệt, cái hay là); không viết đều mỗi câu 10 từ. '
            'CẤM VĂN AI: siêu phẩm, chân ái, không thể thiếu, đáng đồng tiền, tính ứng dụng, hạn chế tình trạng, nâng tầm, giải pháp, cá nhân mình thấy, dùng khá tiện, hỗ trợ, một cách dễ dàng, Mình biết lý do tại sao>",\n'
        )
    elif commentary_mode:
        comm_rule = (
            f'  "commentary": "<Lời bình luận tự nhiên nối tiếp NGAY SAU voice_text vừa viết ở trên (~{body_sec:.1f}s, khoảng {min_words}-{max_words} từ nhưng chừa nhịp thở nhẹ, không nhồi chữ vô nghĩa). '
            f'Giữ đúng Góc [{brief["angle_id"]}] và Vai [{brief["persona_id"]}], bám sát từng cảnh trong scenes, câu dài ngắn đan xen dí dỏm, '
            'cấm văn mẫu AI (siêu phẩm, chân ái, cá nhân mình thấy, dùng khá tiện, hạn chế tình trạng), KHÔNG giá tiền, '
            f'kết tự nhiên theo kiểu [{brief["cta_pattern_id"]}]>",\n'
        )
    else:
        comm_rule = ""

    return (
        f"{media_desc}\n"
        f"{hint_line}"
        f"{creative_block}"
        "Làm theo đúng 3 bước trong đầu rồi trả về DUY NHẤT một JSON hợp lệ (không markdown):\n"
        "1. Quan sát kỹ diễn biến thật từng cảnh, ghi ngắn vào `scenes`.\n"
        "2. PHÂN TÍCH BÁN HÀNG như một người làm TikTok Shop lâu năm vào `product_analysis`: món này là gì, ai cần, nỗi phiền nào nó giải quyết, điểm bán nào CHỨNG MINH ĐƯỢC bằng hình (kèm mốc giây), và chi tiết gì làm người xem tin. Toàn bộ thẻ, hook và lời thoại phía sau PHẢI dựa trên phân tích này.\n"
        "3. Viết lời thoại 100% tiếng Việt khẩu ngữ tự nhiên để giọng đọc AI không đọc ngọng (KHÔNG từ tiếng Anh như combo, review, form, size, video, clip, crush, trend, sale, deal, ship, ok -> đổi sang tiếng Việt tự nhiên hoặc phiên âm; KHÔNG viết tắt ko/đc/mn/sp/ib; viết rõ đơn vị phần trăm). Hook phải chạm đúng pain_point hoặc điểm bán đắt nhất để giữ người xem.\n"
        "4. TUYỆT ĐỐI TUÂN THỦ CHÍNH SÁCH TIKTOK SHOP trong cả `hook_text`, `voice_text` và `commentary`:\n"
        "   - CẤM từ phóng đại tuyệt đối: tuyệt đối, 100%, một trăm phần trăm, duy nhất, số 1, tốt nhất, rẻ nhất, đỉnh nhất, vĩnh viễn, hoàn hảo, cam kết, đảm bảo.\n"
        "   - CẤM kéo traffic & giao dịch: miễn ship, miễn phí vận chuyển, giá tiền cụ thể (30k, 99k...), xả lỗ, thanh lý toàn bộ, inbox, nhắn tin riêng, Zalo, Facebook, chuyển khoản, đặt ngoài.\n"
        "   - CẤM y tế / thần thánh: thần thánh, dứt điểm, khỏi hẳn, chữa khỏi, đặc trị, trị tận gốc, giảm cân cấp tốc, trắng bật tông, siêu phẩm.\n"
        "   - CẤM nói giá & so sánh giá: không so với chợ/siêu thị; không dùng rẻ, đắt, hời, giá tốt, giá hời, ưu đãi, khuyến mãi, giảm giá, trợ giá, săn sale, tiết kiệm tiền, đỡ tốn tiền.\n"
        "   - CÁCH NÓI AN TOÀN MÀ ĐỜI THƯỜNG: thay vì dùng từ sáo rỗng ('cá nhân mình thấy', 'dùng khá tiện'), hãy tả thẳng hành động hoặc cảm giác mắt thấy ('kéo một phát ôm khít', 'cầm đầm tay', 'khỏi lo tràn nước').\n"
        "5. Gọi rõ món đồ đó là gì một cách tự nhiên giữa câu chuyện (vd 'cặp đèn sen này', 'bịch túi chun bọc bát'), KHÔNG đọc cứng như tên sản phẩm trên sàn TMĐT. Không bịa thông số hay chi tiết không thấy trên hình.\n\n"
        "{\n"
        '  "scenes": "<tóm tắt ngắn diễn biến thật theo mốc giây>",\n'
        '  "product_analysis": {\n'
        '    "product": "<món đồ là gì, gọi theo cách người Việt nói hằng ngày>",\n'
        '    "target_user": "<ai cần nhất: vd người hay nấu ăn, nhà có bàn thờ, dân văn phòng...>",\n'
        '    "pain_point": "<nỗi phiền/nhu cầu thật mà món này giải quyết, gắn với đời sống>",\n'
        '    "selling_points": ["<1-3 điểm bán NHÌN THẤY RÕ trên hình, không bịa>"],\n'
        '    "proof_moments": ["<mốc giây + thao tác chứng minh từng điểm bán, vd 9.5s bật đáy đèn sáng vàng>"],\n'
        '    "trust_detail": "<1 chi tiết tạo tin tưởng nhìn thấy được hoặc 1 lưu ý nhỏ thật thà>"\n'
        '  },\n'
        f'  "hook_video_index": <số nguyên 0..{len(dur_list)-1}, chọn video có cảnh cao trào nhất làm Hook>,\n'
        f'  "hook_start": <số thực từ {min_start} đến {max_start}, giây bắt đầu đoạn cao trào nhất ở giữa/cuối clip, KHÔNG chọn 0.0>,\n'
        '  "main_start": <số thực >= 0.0, bỏ đoạn mở đầu tĩnh/thừa nếu có, không thì 0.0>,\n'
        f'  "main_end": <số thực <= {first_dur:.1f}, bỏ đoạn outro/logo cuối nếu có, không thì {first_dur:.1f}>,\n'
        '  "cut_points": [<3 đến 7 mốc giây tăng dần trong phần chính (nhịp cắt nhanh 1.4-2.0s/cảnh, tránh cắt ngang thao tác)>],\n'
        + (
            f'  "segments": [<chọn {n_segs_min}-{n_segs_max} đoạn đắt giá nhất cắt XEN KẼ giữa các video (video 0 ↔ video 1...), mỗi đoạn 1.5-2.6s, tổng thời lượng phần thân ~{body_sec * 1.2:.0f}s gốc (sau khi tăng tốc 1.2x sẽ thành ~{target_total:.0f}s tổng video): {{"video_index": 0, "start": 0.0, "end": 2.2, "hflip": false}}>],\n'
            if multi_video
            else ""
        )
        + f"{hook_rule}"
        f"{voice_rule}"
        f"{comm_rule}"
        '  "title_slug": "<ten_khong_dau_gach_duoi>"\n'
        "}"
    )


def _extract_json(raw: str) -> dict:
    raw = raw.strip()
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        raise ValueError(f"Model did not return JSON: {raw[:300]}")
    return json.loads(m.group(0))


def _key_generate(key: str, model: str, payload: dict) -> str:
    """Generate with any key type (AIza... -> Gemini API, AQ.... -> Vertex AI express). Errors never contain the key."""
    if key.startswith("AQ."):
        url = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent"
        params = {"key": key}
        headers = None
    else:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        params = None
        headers = {"x-goog-api-key": key}
    backoff = [15, 30]
    for attempt in range(len(backoff) + 1):
        resp = requests.post(url, params=params, headers=headers, json=payload, timeout=120)
        if resp.status_code in {429, 503} and attempt < len(backoff):
            print(f"[RATE_LIMIT] Key dự phòng HTTP {resp.status_code}, thử lại sau {backoff[attempt]}s...", flush=True)
            time.sleep(backoff[attempt])
            continue
        if resp.status_code >= 400:
            raise RuntimeError(f"Gemini {model} (key dự phòng) lỗi HTTP {resp.status_code}")
        return resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    raise RuntimeError(f"Gemini {model} (key dự phòng) không phản hồi")


def _shorten_commentary(data: dict, budget_w: int, gen_fn) -> None:
    """If commentary is far over budget, ask the model to compress it while keeping all sales beats."""
    raw_comm = str(data.get("commentary", "")).strip()
    if not raw_comm or len(raw_comm.split()) <= int(budget_w * 1.25):
        return
    print(f"[SHORTEN] Commentary {len(raw_comm.split())} từ > ngân sách {budget_w}, nhờ Gemini rút gọn...", flush=True)
    shorten_prompt = (
        f"Câu hook đã đọc trước: \"{data.get('voice_text', '')}\"\n"
        f"Lời thoại phần thân hiện tại ({len(raw_comm.split())} từ):\n\"{raw_comm}\"\n\n"
        f"Viết lại phần thân này còn TỐI ĐA {budget_w} từ. Giữ nguyên giọng kể, vai người nói và sự tự nhiên; "
        "vẫn phải đủ nhịp bán hàng: nối từ hook vào bối cảnh/nỗi đau, demo điểm bán đang thấy trên hình, "
        "1 chi tiết tạo tin tưởng (được gộp chung câu), và câu chốt cuối giữ đúng ý cũ. "
        "Không lặp lại câu hook, không thêm từ cấm, không nói giá. "
        'Trả về DUY NHẤT JSON: {"commentary": "..."}'
    )
    try:
        short_comm = str(_extract_json(gen_fn(shorten_prompt)).get("commentary", "")).strip()
        if short_comm and len(short_comm.split()) < len(raw_comm.split()):
            print(f"[SHORTEN] {len(raw_comm.split())} -> {len(short_comm.split())} từ", flush=True)
            data["commentary"] = short_comm
    except Exception as exc:
        print(f"[SHORTEN] Bỏ qua bước rút gọn: {exc}", flush=True)


def analyze_video(
    video_path: Path,
    hint: str = "",
    custom_hook: str = "",
    commentary_mode: bool = False,
    commentary_style: str = "funny",
) -> dict:
    return analyze_videos(
        [video_path],
        hint=hint,
        custom_hook=custom_hook,
        commentary_mode=commentary_mode,
        commentary_style=commentary_style,
    )


def analyze_videos(
    video_paths: list[Path],
    hint: str = "",
    custom_hook: str = "",
    commentary_mode: bool = False,
    commentary_style: str = "funny",
) -> dict:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    load_dotenv(Path(__file__).resolve().parent / ".env")
    durations = [probe_duration(p) for p in video_paths]
    dur = durations[0]
    min_interval = float(os.getenv("GEMINI_MIN_INTERVAL_SEC", "15"))

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    vision_base = os.getenv("VISION_BASE_URL", "").strip().rstrip("/")
    vision_key = os.getenv("VISION_API_KEY", "").strip()
    vision_model = os.getenv("VISION_MODEL", "gemini-2.5-flash").strip()

    _wait_rate_limit(min_interval)
    history = _load_script_history()
    brief = _pick_creative_brief(history)
    print(
        f"[BRIEF] angle={brief['angle_id']} persona={brief['persona_id']} card={brief['card_pattern_id']} cta={brief['cta_pattern_id']}",
        flush=True,
    )

    data: dict | None = None
    text = ""
    budget_w = _plan_durations(durations)["max_words"]
    backup_key = os.getenv("GEMINI_BACKUP_API_KEY", "").strip()
    use_full_video = bool(gemini_key) and not gemini_key.startswith("AQ.") and not (vision_base and vision_key)
    if use_full_video:
        primary_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
        primary_chain = [primary_model] + [
            m.strip() for m in os.getenv("GEMINI_FALLBACK_MODEL", "gemini-flash-latest,gemini-3.5-flash-lite").split(",")
            if m.strip() and m.strip() != primary_model
        ]
        # Backup key (AI Studio key, incl. new "AQ." format) runs the same full-video path with newer models
        backup_chain = [
            m.strip() for m in os.getenv("GEMINI_BACKUP_MODELS", "gemini-flash-latest,gemini-3.5-flash-lite,gemini-3.5-flash").split(",")
            if m.strip()
        ]
        key_plan = [("chính", gemini_key, primary_chain)]
        if backup_key and backup_key != gemini_key:
            key_plan.append(("dự phòng", backup_key, backup_chain))

        def _make_generate(api_key: str, chain: list[str], deadline: float):
            def _gemini_generate(p: dict) -> str:
                # Key goes in a header (never in the URL) so it cannot leak into error messages sent to Telegram
                last_exc: Exception | None = None
                for idx_m, m_name in enumerate(chain):
                    remaining = deadline - time.monotonic()
                    if remaining < 15:
                        raise RuntimeError(f"hết thời gian dành cho key này ({last_exc or 'chưa có phản hồi'})")
                    try:
                        resp = _post_with_retry(
                            f"https://generativelanguage.googleapis.com/v1beta/models/{m_name}:generateContent",
                            headers={"x-goog-api-key": api_key},
                            payload=p,
                            max_retries=1,
                            timeout=min(90.0, remaining),
                        )
                        return resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                    except requests.HTTPError as exc:
                        status_code = exc.response.status_code if exc.response is not None else 0
                        last_exc = RuntimeError(f"Gemini {m_name} lỗi HTTP {status_code}")
                        if status_code in {404, 429, 500, 503} and idx_m < len(chain) - 1:
                            print(f"[FALLBACK] {m_name} lỗi HTTP {status_code}, chuyển sang {chain[idx_m + 1]}...", flush=True)
                            continue
                        raise last_exc from None
                    except requests.RequestException as exc:
                        # Read timeout / connection drop on an overloaded model: try the next model
                        last_exc = RuntimeError(f"Gemini {m_name} không phản hồi ({type(exc).__name__})")
                        if idx_m < len(chain) - 1:
                            print(f"[FALLBACK] {m_name} treo/mất kết nối, chuyển sang {chain[idx_m + 1]}...", flush=True)
                            continue
                        raise last_exc from None
                raise last_exc or RuntimeError("Gemini không phản hồi")
            return _gemini_generate

        last_key_exc: Exception | None = None
        # Time budget per key: primary must leave room for the backup key inside the bot's overall analysis timeout
        key_budgets = [float(os.getenv("GEMINI_PRIMARY_BUDGET_SEC", "200")), float(os.getenv("GEMINI_BACKUP_BUDGET_SEC", "230"))]
        for idx_k, (key_label, api_key, chain) in enumerate(key_plan):
            budget = key_budgets[min(idx_k, len(key_budgets) - 1)] if len(key_plan) > 1 else 400.0
            gen = _make_generate(api_key, chain, time.monotonic() + budget)
            try:
                parts: list[dict] = []
                for vp in video_paths:
                    file_uri = _upload_video_gemini(vp, api_key)
                    parts.append({"file_data": {"mime_type": "video/mp4", "file_uri": file_uri}})
                prompt = _build_prompt(
                    dur, hint=hint, custom_hook=custom_hook,
                    commentary_mode=commentary_mode, commentary_style=commentary_style,
                    is_contact_sheet=False, durations=durations, brief=brief,
                )
                parts.append({"text": prompt})
                payload = {
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"temperature": 0.95, "topP": 0.95, "responseMimeType": "application/json"},
                }
                text = gen(payload)
                try:
                    data = _extract_json(text)
                except ValueError as exc:
                    # Malformed JSON (e.g. unterminated string): ask once more with a cooler temperature
                    print(f"[RETRY] Gemini trả JSON lỗi ({exc}), gọi lại 1 lần...", flush=True)
                    payload["generationConfig"]["temperature"] = 0.6
                    text = gen(payload)
                    data = _extract_json(text)
                if commentary_mode:
                    _shorten_commentary(data, budget_w, lambda p_txt: gen({
                        "contents": [{"role": "user", "parts": [{"text": p_txt}]}],
                        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
                    }))
                if idx_k > 0:
                    print(f"[KEY ROTATE] Đã chạy xong bằng key {key_label}.", flush=True)
                break
            except Exception as exc:
                data = None
                last_key_exc = exc
                if idx_k < len(key_plan) - 1:
                    print(f"[KEY ROTATE] Key {key_label} lỗi ({exc}), chuyển sang key {key_plan[idx_k + 1][0]}...", flush=True)
                    continue
                raise RuntimeError(f"Tất cả key Gemini đều lỗi: {exc}") from None
        if data is None and last_key_exc is not None:
            raise RuntimeError(f"Tất cả key Gemini đều lỗi: {last_key_exc}")
        contact_key = gemini_key
    else:
        contact_key = gemini_key

    if data is None:
        img_b64_list: list[str] = []
        step, tiles = 1.0, 1
        with tempfile.TemporaryDirectory() as tmp:
            for idx_vp, vp in enumerate(video_paths):
                contact_jpg = Path(tmp) / f"contact_{idx_vp}.jpg"
                step, tiles = extract_contact_sheet(vp, contact_jpg)
                img_b64_list.append(base64.b64encode(contact_jpg.read_bytes()).decode("ascii"))

        prompt = _build_prompt(
            dur, hint=hint, custom_hook=custom_hook,
            commentary_mode=commentary_mode, commentary_style=commentary_style,
            is_contact_sheet=True, step=step, tiles=tiles, durations=durations, brief=brief,
        )
        if vision_base and vision_key:
            content_parts: list[dict] = [{"type": "text", "text": prompt}]
            for img_b64 in img_b64_list:
                content_parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}})
            resp = _post_with_retry(
                f"{vision_base}/chat/completions",
                headers={"Authorization": f"Bearer {vision_key}", "Content-Type": "application/json"},
                payload={
                    "model": vision_model,
                    "temperature": 0.95,
                    "messages": [{"role": "user", "content": content_parts}],
                },
            )
            text = resp.json()["choices"][0]["message"]["content"]
        elif contact_key:
            model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
            g_parts: list[dict] = [{"text": prompt}]
            for img_b64 in img_b64_list:
                g_parts.append({"inline_data": {"mime_type": "image/jpeg", "data": img_b64}})
            text = _key_generate(contact_key, model, {
                "contents": [{"role": "user", "parts": g_parts}],
                "generationConfig": {"temperature": 0.95, "topP": 0.95},
            })
            data = _extract_json(text)
            if commentary_mode:
                _shorten_commentary(data, budget_w, lambda p_txt: _key_generate(contact_key, model, {
                    "contents": [{"role": "user", "parts": [{"text": p_txt}]}],
                    "generationConfig": {"temperature": 0.7},
                }))
        else:
            raise RuntimeError("Missing GEMINI_API_KEY or VISION_BASE_URL + VISION_API_KEY in .env")

    if data is None:
        data = _extract_json(text)
    hook_video_index = int(data.get("hook_video_index", 0) or 0)
    hook_video_index = max(0, min(hook_video_index, len(durations) - 1))
    hook_dur_src = durations[hook_video_index]

    hook_start = float(data.get("hook_start", max(1.5, hook_dur_src * 0.45)))
    hook_start = max(1.0, min(hook_start, max(1.0, hook_dur_src - 3.2)))

    main_start = max(0.0, min(float(data.get("main_start", 0.0)), max(0.0, dur - 4.0)))
    main_end = min(dur, float(data.get("main_end", dur)))
    if main_end - main_start < 4.0:
        main_start, main_end = 0.0, dur

    raw_cuts = data.get("cut_points") or []
    cut_points: list[float] = []
    if isinstance(raw_cuts, list):
        last_cp = main_start
        for item in raw_cuts:
            try:
                cp = float(item)
            except (TypeError, ValueError):
                continue
            if cp >= last_cp + 1.4 and cp <= main_end - 1.0:
                cut_points.append(round(cp, 2))
                last_cp = cp
            if len(cut_points) >= 8:
                break

    raw_segs = data.get("segments") or []
    segments: list[dict] = []
    if isinstance(raw_segs, list):
        for sp in raw_segs:
            if not isinstance(sp, dict):
                continue
            try:
                v_idx = max(0, min(int(sp.get("video_index", 0)), len(durations) - 1))
                v_d = durations[v_idx]
                s0 = max(0.0, float(sp.get("start", 0.0)))
                s1 = min(v_d, float(sp.get("end", v_d)))
                if s1 - s0 >= 0.8:
                    segments.append({
                        "video_index": v_idx,
                        "start": round(s0, 2),
                        "end": round(s1, 2),
                        "hflip": bool(sp.get("hflip", False)),
                    })
            except (TypeError, ValueError):
                continue

    hook_text = custom_hook.strip() if custom_hook.strip() else str(data.get("hook_text", "")).strip()
    hook_title_only = re.sub(r"[{}]", "", hook_text.split("||", 1)[0]).strip()
    voice_text = hook_title_only if custom_hook.strip() else (str(data.get("voice_text", "")).strip() or hook_title_only)
    title_slug = str(data.get("title_slug", "video_auto")).strip()

    commentary_str = str(data.get("commentary", "")).strip()
    # Safety net: strip duplicate voice_text if model repeated it at the start of commentary
    if voice_text and commentary_str:
        vt_clean = re.sub(r"[^\w\s]", "", voice_text.lower()).strip()
        vt_words = vt_clean.split()
        if len(vt_words) >= 4:
            first_sent_m = re.match(r"^([^.!?,\n]+[.!?,]?\s*)", commentary_str)
            if first_sent_m:
                fs_clean = re.sub(r"[^\w\s]", "", first_sent_m.group(1).lower()).strip()
                if fs_clean == vt_clean or (len(fs_clean.split()) >= 4 and fs_clean.split()[:5] == vt_words[:5]):
                    commentary_str = commentary_str[len(first_sent_m.group(1)):].lstrip(" ,.-")

    # Hard limits + AI cliché soft-scrubbing
    if not custom_hook.strip():
        hook_text, hc_hits = _clean_ai_cliches(hook_text)
        voice_text, vc_hits = _clean_ai_cliches(voice_text)
        if hc_hits or vc_hits:
            print(f"[SCRIPT][CLICHE] hook/voice cleaned: {hc_hits + vc_hits}", flush=True)
        if "||" in hook_text:
            h_parts = [x.strip() for x in hook_text.split("||") if x.strip()]
            h_t = h_parts[0]
            h_s = ", ".join(h_parts[1:]) if len(h_parts) > 1 else ""
            hook_text = f"{_trim_words(h_t, 10)} || {_trim_words(h_s, 22)}" if h_s else _trim_words(h_t, 11)
        else:
            hook_text = _trim_words(hook_text, 11)
        # The renderer can squeeze up to ~16 words into the 3.2s hook; only trim clearly overlong lines
        voice_text = _trim_words(voice_text, 20)
        # Price talk slipped into the spoken hook: scrub offending phrase instead of reading ALL-CAPS card title
        if _PRICE_RE.search(voice_text):
            cleaned_vt = re.sub(r"\s{2,}", " ", _PRICE_RE.sub("", voice_text)).strip(" ,.-")
            if len(cleaned_vt.split()) >= 4:
                print(f"[SCRIPT] Scrub cụm giá khỏi voice_text: {voice_text} -> {cleaned_vt}", flush=True)
                voice_text = cleaned_vt
            elif "||" in hook_text:
                sub_t = re.sub(r"[{}]", "", hook_text.split("||", 1)[1]).strip()
                if sub_t and not _PRICE_RE.search(sub_t):
                    print(f"[SCRIPT] Thay voice_text dính giá bằng tầng 2: {voice_text}", flush=True)
                    voice_text = _trim_words(sub_t, 16)
    if _PRICE_RE.search(hook_text):
        print(f"[SCRIPT][WARN] Tiêu đề thẻ có nói về giá: {hook_text}", flush=True)
    if commentary_str:
        commentary_str = re.sub(r"xem\s+(mức\s+)?ưu đãi(\s+hôm nay)?", "xem chi tiết", commentary_str, flags=re.IGNORECASE)
        commentary_str, cc_hits = _clean_ai_cliches(commentary_str)
        if cc_hits:
            print(f"[SCRIPT][CLICHE] commentary cleaned: {cc_hits}", flush=True)
        sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", commentary_str) if s.strip()]
        if len(sentences) > 1:
            kept = [s for s in sentences[:-1] if not _PRICE_RE.search(s)] + [sentences[-1]]
            if len(kept) < len(sentences):
                print(f"[SCRIPT] Bỏ {len(sentences) - len(kept)} câu nói về giá trong phần thân", flush=True)
                commentary_str = " ".join(kept)
        word_budget = _plan_durations(durations)["max_words"]
        before = len(commentary_str.split())
        commentary_str = _fit_commentary(commentary_str, int(round(word_budget * 1.22)))
        after = len(commentary_str.split())
        if after < before:
            print(f"[SCRIPT] Commentary {before} -> {after} words (budget {word_budget})", flush=True)

    # Persist anti-repeat history for subsequent requests
    cta_tail = ""
    if commentary_str:
        sents_hist = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", commentary_str) if s.strip()]
        cta_tail = sents_hist[-1] if sents_hist else ""
    history.append({
        "ts": round(time.time(), 1),
        "angle_id": brief["angle_id"],
        "persona_id": brief["persona_id"],
        "card_pattern_id": brief["card_pattern_id"],
        "cta_pattern_id": brief["cta_pattern_id"],
        "voice_text": voice_text,
        "cta_tail": cta_tail,
    })
    _save_script_history(history)

    return {
        "duration": dur,
        "scenes": str(data.get("scenes", "")).strip(),
        "product_analysis": data.get("product_analysis") if isinstance(data.get("product_analysis"), dict) else {},
        "hook_video_index": hook_video_index,
        "hook_start": round(hook_start, 2),
        "main_start": round(main_start, 2),
        "main_end": round(main_end, 2),
        "cut_points": cut_points,
        "segments": segments,
        "hook_text": hook_text,
        "voice_text": voice_text,
        "commentary": commentary_str,
        "title_slug": title_slug,
    }


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python video_analyzer.py <video_path> [hint]")
        raise SystemExit(1)
    result = analyze_video(Path(sys.argv[1]), hint=" ".join(sys.argv[2:]))
    print(json.dumps(result, ensure_ascii=False, indent=2))
