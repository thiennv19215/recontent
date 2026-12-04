#!/usr/bin/env python3
"""Analyze a video like a human/agent: watch full MP4 (video+audio) via Gemini Files API + 2-step reasoning."""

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
        resp = requests.post(url, headers=headers, json=payload, timeout=120)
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
        f"https://generativelanguage.googleapis.com/upload/v1beta/files?key={api_key}",
        headers={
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
        chk = requests.get(f"https://generativelanguage.googleapis.com/v1beta/{file_name}?key={api_key}", timeout=30)
        chk.raise_for_status()
        file_info = chk.json()
    raise TimeoutError("Gemini video file processing timeout")


TTS_WORDS_PER_SEC = 3.9  # CapCut voice at rate 1.30 measured ~3.8-4.2 Vietnamese words/sec

# Price / promo talk that TikTok Shop may flag (comparisons, "cheap", promos)
_PRICE_RE = re.compile(
    r"\b(rẻ|đắt|hời|ưu đãi|giảm giá|khuyến mãi|tiết kiệm|trợ giá|săn sale|giá tốt|giá hời|"
    r"tốn kém|khá tốn|đỡ tốn|tốn tiền)\b",
    re.IGNORECASE,
)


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
    """Drop middle sentences (keep the opening and the closing CTA) until the body fits the word budget."""
    if len(text.split()) <= max_words:
        return text
    sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s.strip()]
    if len(sentences) <= 1:
        return _trim_words(text, max_words)
    last = sentences[-1]
    kept: list[str] = []
    used = len(last.split())
    for s in sentences[:-1]:
        n = len(s.split())
        if used + n <= max_words:
            kept.append(s)
            used += n
        else:
            break
    if not kept and len(last.split()) > max_words:
        return _trim_words(last, max_words)
    return " ".join(kept + [last])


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
) -> str:
    dur_list = durations or [duration]
    multi_video = len(dur_list) > 1
    total_dur = sum(dur_list)
    first_dur = dur_list[0]
    min_start = round(min(3.5, max(1.0, first_dur * 0.25)), 1)
    max_start = round(max(min_start + 0.5, first_dur - 3.2), 1)
    hint_line = (
        "=== THÔNG TIN SẢN PHẨM CHÍNH THỨC DO NGƯỜI DÙNG CUNG CẤP (NGUỒN CHUẨN BẮT BUỘC) ===\n"
        f"{hint}\n"
        "QUY TẮC BẮT BUỘC KHI CÓ THÔNG TIN SẢN PHẨM TRÊN:\n"
        "- BẮT BUỘC dùng đúng tên sản phẩm, chất liệu, công dụng, cách dùng và không gian sử dụng theo đúng mô tả người dùng cung cấp (nếu hình ảnh dễ nhìn nhầm thì ƯU TIÊN TUYỆT ĐỐI thông tin người dùng, KHÔNG tự đoán sai hoặc bịa thêm công dụng lệch mô tả).\n"
        "- Dùng hình ảnh video để mô tả thao tác tay, cảnh cận và đồng bộ nhịp chuyển cảnh cho khớp với thông tin sản phẩm trên.\n"
        "- Nếu đoạn mô tả người dùng dán từ sàn TMĐT có dính giá tiền, khuyến mãi, link, số điện thoại hay từ cấm TikTok Shop thì TỰ ĐỘNG LỌC BỎ, chỉ giữ thông tin sản phẩm và trải nghiệm an toàn.\n"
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

    hook_rule = (
        f'  "hook_text": "{custom_hook}",\n'
        if custom_hook
        else '  "hook_text": "<ĐỊNH DẠNG 2 TẦNG ngăn bằng dấu || kiểu Bim Beauty: Tầng 1 là TIÊU ĐỀ NGẮN 5-8 TỪ (1-2 dòng, nổi bật điểm đắt giá sản phẩm) || Tầng 2 là mô tả ngắn 14-22 từ (2-3 dòng viết bằng văn nói tiếng Việt đời thường, tự nhiên như người dùng thật chia sẻ, ĐỒNG NHẤT chủ đề và không gian với Tầng 1, KHÔNG dịch máy lủng củng, KHÔNG ghi giá tiền, KHÔNG dùng từ cấm). Ví dụ: NỒI NIÊU SÁNG BÓNG NHỜ CHAI XỊT NÀY || Vết bẩn cứng đầu trên bếp ga hay mặt bếp xịt một lượt là sạch bong, nhìn đã mắt thật sự>",\n'
    )

    # Pre-calculate the expected output length before writing the script (mirrors auto_hook_editor.py):
    # - Multi-video: ideal 25-42s of interleaved highlights (trim down if the sources are long)
    # - Single video: natural length; the hook range is dropped from the body when >= 9s of other footage remains
    plan_d = _plan_durations(dur_list)
    ref_dur = total_dur if multi_video else duration
    target_total = plan_d["target_total"]
    body_sec = plan_d["body_sec"]
    min_words = plan_d["min_words"]
    max_words = plan_d["max_words"]
    n_segs_min, n_segs_max = plan_d["n_segs_min"], plan_d["n_segs_max"]
    if commentary_mode and commentary_style == "rewrite":
        comm_rule = (
            f'  "commentary": "<nghe kỹ lời thoại gốc trong video và VIẾT LẠI NHẸ NHÀNG (paraphrase khoảng 20-30%% từ ngữ/cách mở đầu để tránh trùng lặp), '
            f'BẮT BUỘC giữ nguyên cấu trúc, thứ tự từng ý, tông giọng và viết ĐỦ DÀI ({min_words} đến {max_words} từ) để đọc kín tới hết clip (không để hụt trống cuối video). '
            'Nếu cuối clip còn thiếu lời hoặc chưa có kêu gọi, kết thúc bằng 1 câu CTA tự nhiên hướng dẫn bấm giỏ hàng góc trái. KHÔNG ghi giá tiền cụ thể>",\n'
        )
    elif commentary_mode and commentary_style == "review5":
        story_angles = [
            "GÓC KỂ CHUYỆN ĐỜI THƯỜNG: Mở đầu bằng một tình huống bực mình/bất tiện có thật trong sinh hoạt hằng ngày, rồi kể tự nhiên như đang buôn chuyện với bạn thân khi chuyển sang dùng món đồ trên hình.",
            "GÓC NÓI NGƯỢC / TRÊU NHẸ GÂY TÒ MÒ: Mở đầu bằng một câu nói ngược hoặc tự trêu hài hước liên quan trực tiếp tới cảnh đang chiếu, rồi lật ý ngay ở câu thứ 2.",
            "GÓC BẮT BỆNH / GIẢI NGHI NGỜ CỦA KHÁCH: Mở đầu bằng một băn khoăn thật mà người mua hay ngại (vd nhìn tưởng mỏng, tưởng khó dùng, sợ nhanh hỏng...) rồi chứng minh bằng đúng cảnh trên hình.",
            "GÓC SO SÁNH TRƯỚC & SAU: Nhắc ngắn gọn cách cũ lỉnh kỉnh/mất thời gian trước đây, đối chiếu ngay với thao tác gọn lẹ đang diễn ra trên video.",
            "GÓC SOI CHI TIẾT NHỎ BẤT NGỜ: Bắt ngay vào một chi tiết nhỏ ít ai để ý trên sản phẩm (viền, chất liệu, độ đàn hồi, cách đóng gói, thao tác một tay) rồi dẫn sang trải nghiệm thật.",
            "GÓC GỌI ĐÚNG TỆP NGƯỜI DÙNG: Gọi thẳng nhóm người dùng cụ thể đang hiện tình huống trên hình (vd người hay nấu ăn, mẹ bỉm, dân văn phòng, hay đi mưa...) bằng giọng gần gũi, không sáo rỗng.",
            "GÓC CHIA SẺ THẬT SAU KHI DÙNG: Vào thẳng cảm nhận thật tay/thật mắt khi cầm món đồ trên hình, khen đúng chỗ đáng khen và nhắc khéo 1 lưu ý nhỏ cho khách biết trước.",
        ]
        hint_line += (
            "Sau khi quan sát cảnh, chọn góc kể phù hợp nhất cho voice_text và triển khai tiếp trong commentary. "
            "Ưu tiên chi tiết hoặc thao tác nhìn rõ ở đoạn hook. Chỉ so sánh trước và sau khi có hình minh họa cả hai. "
            "Các góc dưới đây là gợi ý, có thể mở thẳng vào chi tiết nếu không góc nào hợp:\n- "
            + "\n- ".join(story_angles) + "\n"
        )
        comm_rule = (
            f'  "commentary": "<Phần thân sau lời hook, dự kiến có khoảng {body_sec:.1f} giây. '
            'Canh lời theo thời lượng các đoạn thực sự giữ lại sau cắt và tăng tốc. '
            f'TỐI ĐA {max_words} từ (đếm kỹ, viết dài hơn sẽ bị cắt bớt câu), không có số từ tối thiểu. '
            'Clip ít chi tiết chỉ cần một ý hữu ích và một câu chốt. Chừa nhịp thở ngắn, không thêm câu đệm cho đủ chữ. '
            'Mở đầu nối liền mạch tiếp ý từ câu voice_text (TUYỆT ĐỐI KHÔNG lặp lại câu voice_text hay tiêu đề hook_text ở đầu commentary, KHÔNG chào hỏi xin chào, nhắc tên sản phẩm tự nhiên trong câu thay vì đọc như bảng thông số). '
            'MẮT THẤY GÌ MIỆNG NÓI NẤY: chỉ mô tả đúng cảnh/thao tác thật có trong scenes (không bịa cảnh không có trên hình). '
            'Dùng văn nói đời thường, thay đổi độ dài câu theo ý và ngắt nhịp tự nhiên. '
            'TUYỆT ĐỐI CẤM văn mẫu AI & cụm từ sáo rỗng lặp đi lặp lại: không dùng siêu phẩm, chân ái, không thể thiếu, đáng đồng tiền, tính ứng dụng, hạn chế tình trạng, nâng tầm, giải pháp, Mình biết lý do tại sao, không ghi giá tiền. '
            'Chốt nhẹ một câu về giỏ hàng góc trái, ưu tiên gắn với chi tiết hoặc nhu cầu vừa nhắc và không bịa thông tin sản phẩm>",\n'
        )
    elif commentary_mode:
        comm_rule = (
            f'  "commentary": "<lời bình luận tự nhiên suốt video, BẮT BUỘC viết ĐỦ DÀI từ {min_words} đến {max_words} từ để đọc KÍN HẾT tới giây cuối clip (không để hụt trống cuối video). '
            'Bám sát diễn biến thật trong scenes, nói như người thật đang kể/nhận xét cùng bạn bè, câu ngắn gọn có ngắt nhịp, không sáo rỗng, KHÔNG ghi giá tiền, '
            'và câu cuối có CTA rõ ràng (vd: bấm giỏ hàng góc trái hoặc theo dõi kênh)>",\n'
        )
    else:
        comm_rule = ""

    return (
        f"{media_desc}\n"
        f"{hint_line}"
        "Làm theo đúng 2 bước trong đầu rồi trả về DUY NHẤT một JSON hợp lệ (không markdown):\n"
        "1. Quan sát & ghi ngắn gọn diễn biến thật từng cảnh vào trường `scenes`.\n"
        "2. Dựa đúng vào `scenes` đó, chọn giây cao trào và viết lời thoại 100% tiếng Việt thuần Việt để giọng đọc AI không bị ngọng hay đọc sang tiếng Anh (KHÔNG dùng từ tiếng Anh như combo, review, form, size, video, clip, crush, trend, sale, deal, ship, ok -> đổi sang tiếng Việt tương đương hoặc phiên âm tiếng Việt; KHÔNG viết tắt ko/đc/mn/sp/ib; viết rõ đơn vị như phần trăm).\n"
        "3. TUYỆT ĐỐI TUÂN THỦ CHÍNH SÁCH TIKTOK SHOP trong cả `hook_text`, `voice_text` và `commentary`:\n"
        "   - CẤM từ khẳng định tuyệt đối / phóng đại: tuyệt đối, 100%, một trăm phần trăm, duy nhất, số 1, tốt nhất, rẻ nhất, đỉnh nhất, vĩnh viễn, hoàn hảo, cam kết, đảm bảo.\n"
        "   - CẤM từ dễ vi phạm TikTok Shop: miễn ship, miễn phí vận chuyển, giá tiền cụ thể, xả lỗ, thanh lý toàn bộ, inbox, nhắn tin riêng, Zalo, Facebook, chuyển khoản, đặt ngoài.\n"
        "   - CẤM từ y tế / thần thánh hóa: thần thánh, dứt điểm, khỏi hẳn, chữa khỏi, đặc trị, trị tận gốc, giảm cân cấp tốc, trắng bật tông ngay lập tức, siêu phẩm.\n"
        "   - CẤM nói về giá & so sánh giá: không so với chợ/siêu thị/nơi khác, không dùng rẻ, rẻ hơn, rẻ bất ngờ, đắt, đắt quá, hời, giá tốt, giá hời, tiết kiệm hơn, đỡ tốn kém, ưu đãi, khuyến mãi, giảm giá, trợ giá, săn sale.\n"
        "   - Thay bằng trải nghiệm cá nhân an toàn: 'cá nhân mình thấy...', 'dùng khá tiện', 'hỗ trợ...', 'bấm giỏ hàng góc trái xem chi tiết nhé'.\n"
        "4. BẮT BUỘC nói rõ đây là sản phẩm gì (tên gọi thông dụng hoặc công dụng nhìn thấy trên hình, vd 'túi bọc thực phẩm có chun') ít nhất 1 lần trong voice_text hoặc commentary. Ghi tên đó vào `scenes`. Không bịa thông số hay chất liệu không nhìn thấy.\n\n"
        "{\n"
        '  "scenes": "<tóm tắt ngắn diễn biến thật theo mốc giây>",\n'
        f'  "hook_video_index": <số nguyên 0..{len(dur_list)-1}, chọn video có cảnh cao trào tốt nhất làm Hook>,\n'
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
        f"{comm_rule}"
        '  "voice_text": "<câu Hook mở đầu 8-14 từ (TỐI ĐA 14 từ) thật đời thường, sáng tạo và khớp đúng góc tiếp cận đã chọn (TUYỆT ĐỐI tránh lặp lại mãi các mẫu sáo như Sợ... thì né... hay Ai hay... thì xem ngay...), đọc trọn 2.5-3.0s để nối liền mạch sang commentary, không dấu {}>",\n'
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

    data: dict | None = None
    if gemini_key and not gemini_key.startswith("AQ.") and not (vision_base and vision_key):
        model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
        parts: list[dict] = []
        for vp in video_paths:
            file_uri = _upload_video_gemini(vp, gemini_key)
            parts.append({"file_data": {"mime_type": "video/mp4", "file_uri": file_uri}})
        prompt = _build_prompt(
            dur, hint=hint, custom_hook=custom_hook,
            commentary_mode=commentary_mode, commentary_style=commentary_style,
            is_contact_sheet=False, durations=durations,
        )
        parts.append({"text": prompt})
        payload = {
            "contents": [{
                "role": "user",
                "parts": parts,
            }],
            "generationConfig": {"temperature": 0.88, "responseMimeType": "application/json"},
        }

        def _gemini_generate(p: dict) -> str:
            try:
                resp = _post_with_retry(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}",
                    payload=p,
                )
            except requests.HTTPError as exc:
                status_code = exc.response.status_code if exc.response is not None else 0
                fallback_model = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash-lite").strip()
                if status_code in {429, 503} and fallback_model and fallback_model != model:
                    print(f"[FALLBACK] {model} lỗi HTTP {status_code}, chuyển sang {fallback_model}...", flush=True)
                    resp = _post_with_retry(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{fallback_model}:generateContent?key={gemini_key}",
                        payload=p,
                        max_retries=1,
                    )
                else:
                    raise
            return resp.json()["candidates"][0]["content"]["parts"][0]["text"]

        text = _gemini_generate(payload)
        try:
            data = _extract_json(text)
        except ValueError as exc:
            # Malformed JSON (e.g. unterminated string): ask once more with a cooler temperature
            print(f"[RETRY] Gemini trả JSON lỗi ({exc}), gọi lại 1 lần...", flush=True)
            payload["generationConfig"]["temperature"] = 0.6
            text = _gemini_generate(payload)
            data = _extract_json(text)
    else:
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
            is_contact_sheet=True, step=step, tiles=tiles, durations=durations,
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
                    "temperature": 0.88,
                    "messages": [{
                        "role": "user",
                        "content": content_parts,
                    }],
                },
            )
            text = resp.json()["choices"][0]["message"]["content"]
        elif gemini_key:
            model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
            endpoint = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent?key={gemini_key}"
            g_parts: list[dict] = [{"text": prompt}]
            for img_b64 in img_b64_list:
                g_parts.append({"inline_data": {"mime_type": "image/jpeg", "data": img_b64}})
            resp = _post_with_retry(
                endpoint,
                payload={
                    "contents": [{
                        "role": "user",
                        "parts": g_parts,
                    }],
                    "generationConfig": {"temperature": 0.88},
                },
            )
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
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

    # Hard limits so the voice never has to be rushed or cut off at the end
    if not custom_hook.strip():
        if "||" in hook_text:
            h_t, h_s = hook_text.split("||", 1)
            hook_text = f"{_trim_words(h_t.strip(), 10)} || {_trim_words(h_s.strip(), 24)}"
        else:
            hook_text = _trim_words(hook_text, 11)
        hook_title_only = re.sub(r"[{}]", "", hook_text.split("||", 1)[0]).strip()
        # The renderer can squeeze up to ~16 words into the 3.2s hook; only trim clearly overlong lines
        voice_text = _trim_words(voice_text, 20)
        # Price talk slipped into the spoken hook: fall back to the (clean) card title
        if _PRICE_RE.search(voice_text) and hook_title_only and not _PRICE_RE.search(hook_title_only):
            print(f"[SCRIPT] voice_text có nói về giá, thay bằng tiêu đề thẻ: {voice_text}", flush=True)
            voice_text = hook_title_only
    if _PRICE_RE.search(hook_text):
        print(f"[SCRIPT][WARN] Tiêu đề thẻ có nói về giá: {hook_text}", flush=True)
    if commentary_str:
        commentary_str = re.sub(r"xem\s+(mức\s+)?ưu đãi(\s+hôm nay)?", "xem chi tiết", commentary_str, flags=re.IGNORECASE)
        sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", commentary_str) if s.strip()]
        if len(sentences) > 1:
            kept = [s for s in sentences[:-1] if not _PRICE_RE.search(s)] + [sentences[-1]]
            if len(kept) < len(sentences):
                print(f"[SCRIPT] Bỏ {len(sentences) - len(kept)} câu nói về giá trong phần thân", flush=True)
                commentary_str = " ".join(kept)
        word_budget = _plan_durations(durations)["max_words"]
        before = len(commentary_str.split())
        commentary_str = _fit_commentary(commentary_str, int(round(word_budget * 1.1)))
        after = len(commentary_str.split())
        if after < before:
            print(f"[SCRIPT] Commentary {before} -> {after} words (budget {word_budget})", flush=True)

    return {
        "duration": dur,
        "scenes": str(data.get("scenes", "")).strip(),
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
