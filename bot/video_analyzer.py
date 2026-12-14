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
import threading
import time
from pathlib import Path

import requests

LAST_CALL_FILE = Path("/tmp/editbancontent_gemini_last.ts")


def _check_cancel(cancel_event: threading.Event | None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        raise TimeoutError("Phân tích AI đã bị hủy do quá thời gian.")


def _sleep_cancelable(seconds: float, cancel_event: threading.Event | None) -> None:
    if seconds <= 0:
        return
    if cancel_event is None:
        time.sleep(seconds)
    elif cancel_event.wait(seconds):
        raise TimeoutError("Phân tích AI đã bị hủy do quá thời gian.")


def load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ[k.strip()] = v.strip().strip('"').strip("'")


def _wait_rate_limit(min_interval: float, cancel_event: threading.Event | None = None) -> None:
    """Enforce minimum spacing between Vision API calls across processes."""
    if min_interval <= 0 or fcntl is None:
        return
    _check_cancel(cancel_event)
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
                _sleep_cancelable(wait_s, cancel_event)
            lock_f.seek(0)
            lock_f.truncate()
            lock_f.write(f"{time.time():.3f}")
            lock_f.flush()
        finally:
            fcntl.flock(lock_f.fileno(), fcntl.LOCK_UN)


def _post_with_retry(url: str, *, headers: dict | None = None, payload: dict, max_retries: int = 3,
                     timeout: float = 90, cancel_event: threading.Event | None = None) -> requests.Response:
    """POST with short automatic backoff on 429/503 (model fallback / key rotation handles longer outages)."""
    backoff_schedule = [8, 15, 25]
    for attempt in range(max_retries + 1):
        _check_cancel(cancel_event)
        resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
        if resp.status_code not in {429, 503} or attempt == max_retries:
            resp.raise_for_status()
            return resp
        retry_after = resp.headers.get("Retry-After")
        wait_s = int(retry_after) if (retry_after and retry_after.isdigit()) else backoff_schedule[min(attempt, len(backoff_schedule) - 1)]
        print(f"[RATE_LIMIT] HTTP {resp.status_code}, tự động thử lại sau {wait_s}s (lần {attempt + 1}/{max_retries})...", flush=True)
        _sleep_cancelable(wait_s, cancel_event)
    return resp


def probe_duration(video_path: Path) -> float:
    res = subprocess.run(
        [
            "ffprobe", "-v", "error", "-print_format", "json",
            "-show_format", str(video_path),
        ],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        err_tail = (res.stderr or "").strip().splitlines()[-1:] or ["không đọc được định dạng video"]
        hint = " (thiếu moov atom / file MP4 bị hỏng hoặc tải chưa xong — hãy xuất lại file mới)" if "moov atom" in (res.stderr or "").lower() else ""
        raise RuntimeError(f"Video không hợp lệ{hint}: {err_tail[0]}")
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


def _upload_video_gemini(video_path: Path, api_key: str, cancel_event: threading.Event | None = None) -> str:
    """Upload MP4 to Gemini Files API so the model watches real video + audio, then wait until ACTIVE."""
    _check_cancel(cancel_event)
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

    _check_cancel(cancel_event)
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
        _check_cancel(cancel_event)
        state = file_info.get("state")
        if state == "ACTIVE":
            return file_uri
        if state == "FAILED":
            raise RuntimeError(f"Gemini file processing failed: {file_info}")
        _sleep_cancelable(1.5, cancel_event)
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
    r"\b(rẻ|đắt|hời|ưu đãi|giảm giá|khuyến mãi|trợ giá|săn sale|flash sale|deal hời|voucher|mã giảm giá|"
    r"giá tốt|giá hời|giá rẻ|siêu rẻ|giá sốc|giá hủy diệt|giá gốc|phá giá|sập giá|rẻ vô địch|rẻ nhất|"
    r"tiết kiệm tiền|tiết kiệm chi phí|tiết kiệm được khối tiền|"
    r"đỡ tốn tiền|tốn tiền|tốn kém tiền|miễn phí vận chuyển|miễn ship|freeship|"
    r"xả lỗ|xả kho|bán lỗ|thanh lý|tặng miễn phí|0 đồng)\b"
    r"|\b\d+(?:[.,]\d+)?\s*(?:k|nghìn|ngàn|đồng|vnđ|vnd)\b",
    re.IGNORECASE,
)

# Matrix for controlled anti-repeat variation across consecutive videos (pure intent, NO copyable catchphrases)
_STORY_ANGLES: list[tuple[str, str, str]] = [
    (
        "stop_old_way",
        "Khuyên bỏ thói quen hoặc đồ cũ bất tiện để đổi sang cách nhàn hơn — nói tự nhiên đúng ngữ cảnh đồ đang chiếu.",
        "Không dùng khuôn cứng 'Bỏ ngay...' hay 'thì ngó ngay em này'.",
    ),
    (
        "warning_pain",
        "Nhắc nhẹ 1 bất tiện hoặc rủi ro đời thường nhiều người hay gặp, nói như người quen nhắc nhau.",
        "Không hù dọa quá đà, không dùng khuôn cứng 'Đừng để...' hay 'nơm nớp lo sợ'.",
    ),
    (
        "curious_twist",
        "Tạo bất ngờ ngay từ cảnh đang chiếu: bề ngoài nhìn tưởng đơn giản/nhỏ gọn nhưng lúc thử thực tế lại làm được việc bất ngờ.",
        "Đi thẳng vào sự tương phản giữa nhìn ngoài và dùng thật.",
    ),
    (
        "spot_detail",
        "Chỉ thẳng vào 1 chi tiết ăn tiền đang hiện rõ ở 3 giây đầu (nút bấm, khớp xoay, độ gọn, cách thao tác...) để kéo mắt người xem.",
        "Tả trực diện cái mắt đang thấy trên màn hình.",
    ),
    (
        "tribe_empathy",
        "Chạm đúng nỗi phiền quen thuộc hằng ngày của người dùng rồi mở ra cách làm nhẹ công hơn.",
        "Tuyệt đối KHÔNG dùng khuôn lặp '[Ai] hay... mà sợ... thì ngó ngay em này'.",
    ),
    (
        "casual_discovery",
        "Kể tự nhiên như vừa tình cờ biết thêm một mẹo/món đồ giúp sinh hoạt gọn hẳn đi, giọng gần gũi như đang nói chuyện ngoài đời.",
        "Không văn mẫu quảng cáo hay câu hô hào sáo rỗng.",
    ),
    (
        "theanh28_breaking",
        "Giật tít kiểu bản tin nóng Thế Anh 28 / Beatvn: câu ngắn gắt, chặn lướt bằng sự thật bất ngờ hoặc cảnh báo thói quen cũ ai cũng dính (KHÔNG giá, KHÔNG từ cấm).",
        "Phong cách kiểu: 'Vứt ngay cách cũ đi, hóa ra lâu nay mình toàn làm mất công vô ích.' hoặc 'Đang rần rần mấy hôm nay vì cái chi tiết nhỏ xíu này đây.'",
    ),
    (
        "danh_gia_thuc_te",
        "Giọng 'Đánh giá thực tế' nói thẳng không nể nang: chỉ thẳng lỗi hay gặp ở đồ cũ rồi quay xe sang trải nghiệm thật trên tay (KHÔNG nói giá rẻ/đắt hay khuyến mãi).",
        "Phong cách kiểu: 'Nhìn ngoài tưởng bình thường, ai dè cầm test thử mới thấy đồ cũ ở nhà thua xa.'",
    ),
    (
        "kham_pha_brand",
        "Mở đầu kiểu khám phá thương hiệu kênh: đánh thẳng vào điểm bất ngờ hoặc sự thật vừa test trên tay (KHÔNG khen lố, KHÔNG nói giá/ship).",
        "Phong cách kiểu: 'Khám phá ngay món đồ nhỏ xíu nhưng giải quyết gọn đúng chỗ ai cũng bực này.'",
    ),
    (
        "trend_buzz",
        "Bắt trend / đánh thẳng nỗi bực bằng độ hot thực tế khiến người xem tò mò tại sao ai cũng tìm (KHÔNG nói giá, KHÔNG từ cấm).",
        "Phong cách kiểu: 'Đang rần rần mấy hôm nay nhưng cắm thử mới biết lý do.' hoặc 'Thảo nào ai cũng lùng bằng được cái món nhỏ xíu này.'",
    ),
]

_REVIEW5_ANGLES: list[tuple[str, str, str]] = [
    (
        "trend_buzz",
        "Bắt trend / đánh thẳng độ hot khiến người xem tò mò tại sao ai cũng tìm (9-15 từ, KHÔNG nói giá, KHÔNG từ cấm).",
        "Kiểu: 'Đang rần rần mấy hôm nay nhưng cắm thử mới biết lý do.' hoặc 'Thảo nào ai cũng lùng bằng được cái món nhỏ xíu này.'",
    ),
    (
        "kham_pha_brand",
        "Mở đầu kiểu khám phá thương hiệu kênh: đánh thẳng vào điểm bất ngờ khi test thật trên tay (9-15 từ, KHÔNG khen lố, KHÔNG nói giá/ship).",
        "Kiểu: 'Khám phá ngay món đồ nhỏ xíu nhưng giải quyết gọn đúng chỗ ai cũng bực này.'",
    ),
    (
        "theanh28_breaking",
        "Giật tít chặn lướt gắt kiểu Thế Anh 28: cảnh báo thói quen cũ ai cũng dính (9-15 từ, KHÔNG dùng Chia buồn, KHÔNG giá).",
        "Kiểu: 'Vứt ngay cách cũ đi, hóa ra lâu nay mình toàn làm mất công vô ích.' hoặc 'Đừng dại mà mua bừa nếu chưa biết mẹo này.'",
    ),
    (
        "danh_gia_thuc_te",
        "Lật sự thật / Phản trực giác: nhìn ngoài tưởng thường nhưng dùng thật lại khác hẳn (9-15 từ, KHÔNG giá).",
        "Kiểu: 'Hóa ra lâu nay mình toàn chọn sai...' hoặc 'Tưởng bình thường ai dè...' hoặc 'Nhìn tưởng đơn giản nhưng...'",
    ),
    (
        "chinh_thuc_hot",
        "Giật tít kiểu tin nóng CHÍNH THỨC cực hút mắt ngay giây đầu (9-15 từ, KHÔNG dùng Chia buồn, KHÔNG giá/ship).",
        "Kiểu: 'Chính thức lộ diện món đồ nhỏ xíu đang khiến dân văn phòng tìm rần rần.' hoặc 'Chính thức từ hôm nay bỏ hẳn cảnh dây sạc rối tung mỗi lần đi xa.'",
    ),
]

_PERSONAS: list[tuple[str, str]] = [
    ("warm_seller", "Chị bán hàng thân thiện, hào hứng, nói nhanh, câu cảm thán ngắn ('nè', 'luôn á', 'thiệt sự')."),
    ("bestie_tips", "Như bạn thân mách mẹo nhà cửa, giọng tâm tình, hay nói 'mình' và chia sẻ trải nghiệm thật."),
    ("straight_talker", "Nói thẳng nói thật, chê thói quen cũ dứt khoát rồi chỉ ngay cách làm mới, câu gãy gọn."),
    ("caring_elder_sis", "Như chị gái nhắc nhở người nhà, giọng quan tâm, nhấn vào sức khỏe / sự tiện cho cả nhà."),
]

_CARD_PATTERNS: list[tuple[str, str]] = [
    (
        "warning_contrast",
        "Tầng 1: 5-9 từ IN HOA cảnh báo nhẹ hoặc nêu thói quen cũ cần bỏ, đặt {...} quanh 2-4 từ đinh || Tầng 2: 12-20 từ so cách cũ với sản phẩm mới. KHÔNG ép khuôn chữ cố định; tham khảo (sản phẩm khác): 'THỚT GỖ ẨM LÂU DỄ {NẤM MỐC LẮM} || Thớt nhựa kháng khuẩn ít thấm nước, rửa xong dựng lên là khô ráo gọn gàng'",
    ),
    (
        "curious_twist",
        "Tầng 1: 5-9 từ IN HOA khơi tò mò / lật góc bất ngờ từ hình ảnh, đặt {...} quanh 2-4 từ đinh || Tầng 2: 12-20 từ giải thích điều bất ngờ thấy trên clip. Tham khảo (sản phẩm khác): 'NHÌN MỎNG MÀ {CHỊU LỰC KHỎE GHÊ} || Tưởng kéo nhẹ là rách ai dè chụp vừa cả tô lớn lẫn đĩa sành'",
    ),
    (
        "spot_detail",
        "Tầng 1: 5-9 từ IN HOA soi đúng 1 chi tiết ăn tiền của sản phẩm, đặt {...} quanh 2-4 từ đinh || Tầng 2: 12-20 từ tả chi tiết đó giúp ích gì khi dùng thật. Tham khảo (sản phẩm khác): 'ĂN NHAU Ở {ĐẦU XOAY GÓC NÀY} || Luồn sâu dưới gầm ghế hay khe tủ hẹp một lượt là gom sạch bụi'",
    ),
    (
        "tribe_need",
        "Tầng 1: 5-9 từ IN HOA gọi đúng nỗi phiền của tệp khách, đặt {...} quanh 2-4 từ đinh || Tầng 2: 12-20 từ nêu cách sản phẩm giải quyết gọn. Tham khảo (sản phẩm khác): 'HAY RỬA NỒI CHẢO {NGÁN NHẤT DÍNH MỠ} || Bấm nhẹ là bọt tự ra, chà sạch nhanh mà tay không phải chạm nước rửa chén'",
    ),
    (
        "theanh28_headline",
        "Tầng 1: 5-9 từ IN HOA giật tít gắt kiểu Thế Anh 28 / Đánh Giá Thực Tế (lệnh chặt thói quen cũ hoặc lật sự thật bất ngờ), đặt {...} quanh 2-4 từ đinh || Tầng 2: 12-18 từ chốt thẳng lý do thực tế, có thể cài nhẹ ví von chi phí kiểu 'chỉ bằng bát phở / bằng bữa sáng' để kích tò mò bấm giỏ hàng (KHÔNG nói giá số). Tham khảo (sản phẩm khác): 'VỨT NGAY CÁCH CŨ {MẤT CÔNG NÀY ĐI} || Đặt nhẹ khung định vị lên là tự thẳng tắp, tính ra nhẹ ví chỉ bằng bữa sáng'",
    ),
]

_CTA_PATTERNS: list[tuple[str, str]] = [
    ("tribe_need", "Chốt dứt khoát bằng lời kêu gọi rõ ràng: 'Ai cần thì bấm giỏ hàng góc trái mua ngay nhé' (tự biến tấu nhẹ câu chữ cho tự nhiên)."),
    ("tribe_grab", "Chốt rõ ràng rủ bấm giỏ hàng bên dưới đặt ngay ('Nhấn vào giỏ hàng góc trái đặt ngay một bộ về dùng thử nhé')."),
    ("variant_pick", "Nhắc chọn đúng phân loại/màu ở giỏ hàng góc trái rồi đặt ngay ('Bấm giỏ góc trái chọn đúng loại hợp máy mình rồi mua ngay nhé')."),
    ("situational_nudge", "Gắn câu chốt trực tiếp vào tình huống vừa nói rồi chỉ thẳng giỏ hàng góc trái mua ngay (với món nhỏ có thể ví von nhẹ 'chỉ bằng bữa sáng' nếu hợp)."),
    ("comment_engage", "Chốt tự nhiên kiểu: 'Ai dùng rồi để lại đánh giá bên dưới, còn ai chưa có bấm giỏ hàng góc trái mua ngay nhé'."),
]

# Anti-repeat opener/addressing pool so consecutive videos never repeat "các bác ơi" or one sentence template
_HOOK_OPENERS: list[tuple[str, str]] = [
    (
        "no_address_direct",
        "KHÔNG gọi bất kỳ đại từ xưng hô nào ('các bác / mọi người / nhà nào') — vào thẳng hành động, cảnh đang chiếu hoặc câu cảm thán ngắn gọn.",
    ),
    (
        "question_curious",
        "Mở đầu bằng 1 câu hỏi ngắn đời thường (8–14 từ, trọn câu có dấu hỏi), KHÔNG dùng 'các bác ơi' hay 'nơm nớp lo sợ'.",
    ),
    (
        "moi_nguoi",
        "Xưng 'mọi người' hoặc 'cả nhà' nhẹ nhàng tự nhiên, KHÔNG dùng 'các bác ơi' và KHÔNG viết câu dài lê thê.",
    ),
    (
        "chi_em",
        "Xưng 'chị em' hoặc 'anh em' đúng giới tính sản phẩm, giọng gần gũi như đang mách nhỏ bạn bè.",
    ),
    (
        "ai_hay",
        "Chạm vào 1 tình huống cụ thể ngoài đời mà người xem hay gặp — diễn đạt đa dạng, TUYỆT ĐỐI KHÔNG dùng mẫu '...mà sợ/ghét... thì ngó ngay em này'.",
    ),
    (
        "cac_bac",
        "Xưng 'các bác' hoặc 'mấy bác' tự nhiên (chỉ lượt này, vẫn phải đổi hoàn toàn cấu trúc câu cho mới lạ).",
    ),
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
    (re.compile(r",?\s*\bkẻo\s+(?:hết|lên giá|giá lên|lát về giá|về giá gốc)[^.!?]*", re.IGNORECASE), "", "kẻo hết/lên giá"),
    (re.compile(r"\bsăn luôn\b", re.IGNORECASE), "lấy luôn", "săn luôn"),
    # Natural TikTok Shop addressing: prefer "các bác / bác nào" over stiff "các bạn / bạn nào"
    (re.compile(r"\bcác bạn\b", re.IGNORECASE), "các bác", "các bạn->các bác"),
    (re.compile(r"\bbạn nào\b", re.IGNORECASE), "bác nào", "bạn nào->bác nào"),
]

# Comprehensive TikTok Community Guidelines & TikTok Shop Vietnam violation sanitizer.
# Replaces risky/banned words with natural, policy-safe Vietnamese equivalents.
_TIKTOK_POLICY_PATTERNS: list[tuple[re.Pattern[str], str, str]] = [
    # 1. Off-platform redirect / external traffic / contact info
    (re.compile(r"\b(?:shopee|lazada|tiki|sendo|facebook|zalo|instagram|youtube|telegram|messenger|whatsapp|fb|ig)\b", re.IGNORECASE), "", "nền tảng ngoài"),
    (re.compile(r"\b(?:link\s*bio|nhắn tin riêng|inbox|ib\b|chuyển khoản|đặt ngoài|mua ngoài|số điện thoại|hotline|website)\b", re.IGNORECASE), "", "điều hướng ngoài"),
    # 2. Exaggerated / absolute claims & fake scarcity
    (re.compile(r"\b(?:hiệu quả ngay lập tức|hiệu quả tức thì|tức thì|ngay lần đầu tiên)\b", re.IGNORECASE), "thấy rõ rệt", "hiệu quả tức thì"),
    (re.compile(r"\b(?:bảo hành trọn đời|không bao giờ hỏng|không bao giờ rách|bất tử)\b", re.IGNORECASE), "dùng bền lâu", "cam kết vĩnh viễn"),
    (re.compile(r"\b(?:chính hãng\s*100\s*%|chống thấm tuyệt đối\b|sạch bóng\s*100\s*%|đánh bay\s*100\s*%|hàng đầu thế giới\b)", re.IGNORECASE), "chất lượng ổn áp", "phóng đại 100%"),
    (re.compile(r"\b(?:chỉ còn vài suất|chỉ còn hôm nay|chỉ hôm nay|nhanh tay kẻo hết|số lượng có hạn)\b", re.IGNORECASE), "", "khan hiếm giả"),
    # 3. Medical / health / miracle claims
    (re.compile(r"\bthần thánh\b", re.IGNORECASE), "rất tiện", "thần thánh"),
    (re.compile(r"\b(?:dứt điểm|khỏi hẳn|trị tận gốc|chữa khỏi)\b", re.IGNORECASE), "đỡ hẳn", "cam kết chữa khỏi"),
    (re.compile(r"\b(?:đặc trị|điều trị|chữa bệnh)\b", re.IGNORECASE), "chăm sóc", "từ ngữ y tế"),
    (re.compile(r"\btrị\s+(?:mụn|nám|thâm|hôi|rụng tóc|gàu|ngứa)\b", re.IGNORECASE), "chăm sóc cải thiện", "trị bệnh lý"),
    (re.compile(r"\b(?:tiêu diệt vi khuẩn\b|diệt khuẩn\s*99(?:[.,]\d+)?\s*%?|kháng khuẩn\s*100\s*%?)", re.IGNORECASE), "làm sạch kỹ", "diệt khuẩn %"),
    (re.compile(r"\b(?:ngăn ngừa ung thư|chống ung thư|gây ung thư|ung thư)\b", re.IGNORECASE), "không tốt cho sức khỏe", "ung thư"),
    (re.compile(r"\b(?:giảm cân cấp tốc|giảm mỡ cấp tốc|tan mỡ)\b", re.IGNORECASE), "giữ dáng gọn gàng", "giảm cân cấp tốc"),
    (re.compile(r"\b(?:trắng bật tông|trắng da cấp tốc|kích trắng|lột xác|cải lão hoàn đồng)\b", re.IGNORECASE), "sáng mịn hơn", "trắng cấp tốc"),
    (re.compile(r"\b(?:bác sĩ khuyên dùng|chứng nhận y tế|chuẩn y khoa)\b", re.IGNORECASE), "được nhiều người chọn", "mạo danh y tế"),
    (re.compile(r"\bđộc hại\b", re.IGNORECASE), "không an toàn", "độc hại"),
    # 4. Unfair competition / disparagement
    (re.compile(r"\b(?:hàng giả|hàng nhái|hàng fake|lừa đảo|bóc phốt)\b", re.IGNORECASE), "hàng kém chuẩn", "dìm hàng/lừa đảo"),
    # 5. Community Guidelines: violence, death, fearmongering, dangerous events
    (re.compile(r"\b(?:giật chết|chết người|tử vong|đột quỵ|tự tử|giết|máu me|bạo lực|đâm chém)\b", re.IGNORECASE), "nguy hiểm", "bạo lực/tử vong"),
    (re.compile(r"\b(?:cháy nổ|nổ tung|ngộ độc|sốc điện)\b", re.IGNORECASE), "mất an toàn", "gây sợ hãi"),
    # 6. Community Guidelines: body shaming, offensive slurs, 18+ / restricted goods
    (re.compile(r"\b(?:béo phì|mập ú)\b", re.IGNORECASE), "dáng đầy đặn", "body shaming"),
    (re.compile(r"\b(?:xấu xí|già nua)\b", re.IGNORECASE), "chưa gọn đẹp", "body shaming"),
    (re.compile(r"\b(?:ghê tởm|kinh tởm)\b", re.IGNORECASE), "khó chịu", "từ gây phản cảm"),
    (re.compile(r"\b(?:bẩn thỉu|dơ bẩn|hôi hám)\b", re.IGNORECASE), "bám bẩn", "từ gây phản cảm"),
    (re.compile(r"\b(?:ngu ngốc|đần độn|dốt nát)\b", re.IGNORECASE), "bất tiện", "xúc phạm"),
    (re.compile(r"\b(?:rượu bia|thuốc lá|vape|pod|cá độ|cờ bạc|kích dục)\b", re.IGNORECASE), "", "hàng/từ cấm cộng đồng"),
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


def _pick_creative_brief(history: list[dict], commentary_style: str = "story") -> dict:
    """Pick angle/persona/card/cta excluding recently used options so consecutive scripts stay fresh."""
    def _pick_non_recent(pool: list[tuple], key: str, exclude_n: int):
        recent = [h.get(key) for h in history[-exclude_n:] if h.get(key)]
        candidates = [item for item in pool if item[0] not in recent]
        if not candidates:
            # Drop only the single most-recent if pool is smaller than exclude_n
            last_one = history[-1].get(key) if history else None
            candidates = [item for item in pool if item[0] != last_one] or pool
        return random.choice(candidates)

    angle_pool = _REVIEW5_ANGLES if commentary_style == "review5" else _STORY_ANGLES
    angle = _pick_non_recent(angle_pool, "angle_id", 3)
    persona = _pick_non_recent(_PERSONAS, "persona_id", 3)
    card_pat = _pick_non_recent(_CARD_PATTERNS, "card_pattern_id", 2)
    cta_pat = _pick_non_recent(_CTA_PATTERNS, "cta_pattern_id", 3)
    opener = _pick_non_recent(_HOOK_OPENERS, "opener_id", 4)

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
        "opener_id": opener[0],
        "opener_desc": opener[1],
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


def _sanitize_tiktok_policy(text: str) -> tuple[str, list[str]]:
    """Strip/soften TikTok Community Guidelines & TikTok Shop restricted words."""
    hits: list[str] = []
    out = text
    for pat, repl, label in _TIKTOK_POLICY_PATTERNS:
        if pat.search(out):
            hits.append(label)
            out = pat.sub(repl, out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    out = re.sub(r"\s+([,.!?…])", r"\1", out)
    out = re.sub(r"([,.!?…])\s*,+", r"\1", out)
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out, hits


def _plan_durations(
    durations: list[float],
    layout_mode: str = "single",
    commentary_style: str = "story",
) -> dict:
    """Estimate final video length and body word budget the same way auto_hook_editor / split_screen_renderer renders it."""
    total_dur = sum(durations)
    if layout_mode == "split_2" and len(durations) > 1:
        # Side-by-side playback: duration follows the shorter clip (or balanced average when ratio <= 1.35), min 15s, dynamic ceiling up to 60s
        short_d = min(durations[0], durations[1])
        long_d = max(durations[0], durations[1])
        ratio = long_d / max(0.5, short_d)
        if ratio <= 1.35:
            est_total = max(15.0, min(60.0, (short_d + long_d) / (2.0 * 1.25)))
        else:
            est_total = max(15.0, min(55.0, short_d / 1.12))
        n_segs_min, n_segs_max = 4, 10
    elif len(durations) > 1:
        if total_dur >= 28.0:
            est_total = max(22.0, min(65.0, total_dur * 0.78))
        else:
            est_total = max(15.0, total_dur * 0.85)
        n_segs_min = max(5, min(14, int(est_total // 2.8)))
        n_segs_max = max(n_segs_min + 3, min(22, int(est_total // 1.8)))
    else:
        d = durations[0]
        hook_reuse = 3.2 if (d - 3.2) >= 12.0 else 0.0  # only drop hook range when plenty of footage remains for >=15s
        est_total = max(15.0, min(65.0, 3.2 + max(1.0, d - hook_reuse) / 1.25 - 0.6))
        n_segs_min, n_segs_max = 4, 10

    if commentary_style == "review5":
        # Đánh Giá Thực Tế style: 22-34s balanced rhythm (Hook bản tin + Thân tả thực + CTA linh hoạt)
        est_total = max(22.0, min(34.0, est_total))
        n_segs_min = max(5, min(10, int(est_total // 2.8)))
        n_segs_max = max(n_segs_min + 2, min(14, int(est_total // 1.8)))

    # Body voice starts after the ~3.2s hook voice + breath and must end ~0.2s before the video ends
    body_sec = max(3.0, est_total - 3.55)
    max_words = max(12, int(round(body_sec * TTS_WORDS_PER_SEC)))
    if commentary_style == "review5":
        max_words = min(85, max_words)
    min_words = max(8, min(max_words, int(round(body_sec * 2.8))))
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


def _build_system_instruction(hint: str = "", commentary_style: str = "story") -> str:
    """System-level instruction giving Gemini strict ground-truth authority over user-provided product info."""
    if commentary_style == "story":
        base = (
            "Bạn là người sáng tạo nội dung TikTok kể chuyện đời thường kiểu Bim Beauty (storytelling bán hàng khéo léo). "
            "Thay vì review liệt kê thông số khô khan như mô tả Shopee, bạn luôn kể một câu chuyện nhỏ gần gũi có bối cảnh thật, "
            "bước ngoặt bất ngờ và lồng trải nghiệm dùng món đồ một cách tự nhiên như bạn bè tâm sự. "
            "Luôn trả về đúng 1 JSON hợp lệ, trung thực với sản phẩm và tuân thủ chính sách TikTok Shop "
            "(không nói giá, không khuyến mãi, không phóng đại tuyệt đối, không từ ngữ y tế thần thánh)."
        )
    elif commentary_style == "funny":
        base = (
            "Bạn là người sáng tạo nội dung bình luận hài hước kiểu TikTok / Reels tiếng Việt (không bán hàng, không quảng cáo). "
            "Bạn xem kỹ diễn biến trong video rồi bình luận dí dỏm, bắt đúng khoảnh khắc buồn cười hoặc bất ngờ như bạn bè ngồi xem chung và cà khịa vui vẻ. "
            "Luôn trả về đúng 1 JSON hợp lệ, bám sát hình ảnh và âm thanh thật của video, không bịa chuyện."
        )
    elif commentary_style == "news":
        base = (
            "Bạn là biên tập viên bản tin nhanh TikTok kiểu Thế Anh 28 / Beatvn (không bán hàng, không quảng cáo). "
            "Bạn tường thuật sự việc hoặc tình huống trong video bằng giọng bản tin gãy gọn, khách quan, cuốn hút, "
            "nêu bật điểm đáng chú ý ngay câu mở đầu và tóm tắt diễn biến chính xác theo hình ảnh và âm thanh gốc. "
            "Luôn trả về đúng 1 JSON hợp lệ."
        )
    elif commentary_style == "review5":
        base = (
            "Bạn là người review trải nghiệm thật theo phong cách khách quan, điềm tĩnh như Theanh28 / Reviewer uy tín: "
            "TUYỆT ĐỐI KHÔNG viết kiểu quảng cáo rẻ tiền khen 1 chiều từ đầu tới cuối. "
            "Luôn đi theo mạch chân thực: đi thẳng vào trải nghiệm cầm lên test thật trên hình → nêu rõ 1-2 ưu điểm thực tế thấy rõ trên clip (KHÔNG cần chèn điểm trừ, chỉ cần nói tự nhiên không khen lố) → chốt dứt khoát bấm giỏ hàng góc trái mua ngay. "
            "Luôn trả về đúng 1 JSON hợp lệ và sạch chính sách TikTok Shop (không giá tiền, không khuyến mãi, không hỗ trợ ship, không từ tuyệt đối)."
        )
    else:
        base = (
            "Bạn là chuyên gia biên tập video & viết kịch bản bán hàng TikTok Shop tiếng Việt. "
            "Luôn trả về đúng 1 JSON hợp lệ, trung thực với sản phẩm và tuân thủ chính sách TikTok Shop "
            "(không nói giá, không khuyến mãi, không phóng đại tuyệt đối, không từ ngữ y tế thần thánh)."
        )
    h = hint.strip()
    if not h:
        return base
    return (
        f"{base}\n\n"
        "=== CHỈ DẪN HỆ THỐNG BẮT BUỘC VỀ SẢN PHẨM (NGUỒN SỰ THẬT TUYỆT ĐỐI) ===\n"
        f"{h}\n\n"
        "NGUYÊN TẮC TỐI THƯỢNG (ƯU TIÊN CAO HƠN MỌI SUY ĐOÁN TỪ HÌNH ẢNH):\n"
        "1. ĐÚNG SẢN PHẨM & ĐÚNG CHỨC NĂNG: Sản phẩm trong video CHÍNH LÀ sản phẩm được mô tả ở trên. "
        "Nếu khung hình dễ nhìn nhầm sang món khác hoặc công dụng khác, TUYỆT ĐỐI tuân theo mô tả trên — "
        "KHÔNG tự đoán sai loại đồ, KHÔNG bịa thêm công dụng hay tính năng mâu thuẫn với mô tả.\n"
        "2. TÊN SẢN PHẨM TRÊN THẺ TRẮNG: BẮT BUỘC ghi rõ tên ngắn gọn của sản phẩm (2-5 từ cốt lõi) ngay trong "
        "Tầng 1 (phần IN HOA trước dấu ||) của `hook_text`.\n"
        "3. LỌC AN TOÀN: Nếu mô tả người dùng dán từ sàn TMĐT có giá tiền, khuyến mãi, link, số điện thoại "
        "hoặc từ cấm TikTok Shop thì tự động bỏ qua các chi tiết đó.\n"
        "========================================================================"
    )


def _build_prompt(
    duration: float,
    hint: str = "",
    custom_hook: str = "",
    commentary_mode: bool = False,
    commentary_style: str = "story",
    is_contact_sheet: bool = False,
    step: float = 1.0,
    tiles: int = 1,
    durations: list[float] | None = None,
    brief: dict | None = None,
    custom_voice_hook: str = "",
    layout_mode: str = "single",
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
        "- BẮT BUỘC GHI RÕ TÊN NGẮN GỌN CỦA SẢN PHẨM NGAY TRONG TẦNG 1 THẺ TRẮNG (`hook_text` phần IN HOA trước dấu `||`): người xem lướt qua phải thấy ngay tên sản phẩm, TUYỆT ĐỐI KHÔNG viết tiêu đề chung chung thiếu tên sản phẩm (nếu tên sàn TMĐT quá dài thì rút gọn tự nhiên còn 2-5 từ cốt lõi, vd: BÚI CỌ NỒI INOX {ĐÁNH BAY VẾT CHÁY}, BÀN CHẢI KHE HỞ {CHÀ SẠCH TẬN GÓC}).\n"
        "- Trong lời thoại (`voice_text` / `commentary`), gọi sản phẩm bằng ngôn ngữ tự nhiên đúng ngữ cảnh nói chuyện, KHÔNG đọc máy móc nguyên tiêu đề danh mục TMĐT.\n"
        "- Nếu đoạn mô tả người dùng dán từ sàn TMĐT có dính giá tiền, khuyến mãi, link, số điện thoại hay từ cấm TikTok Shop thì TỰ ĐỘNG LỌC BỎ.\n"
        "=========================================================================\n"
        if hint
        else ""
    )
    if multi_video:
        dur_desc = ", ".join(f"Video {i} dài {d:.1f}s" for i, d in enumerate(dur_list))
        if layout_mode == "split_2":
            media_desc = (
                f"Bạn nhận được {len(dur_list)} video nguồn ({dur_desc}) sẽ phát SONG SONG CÙNG LÚC Trái | Phải. "
                "Hãy xem kỹ cả 2 video và viết lời thoại vừa khít độ dài song song để tránh ép video ngắn bị lặp lại."
            )
        else:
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

    is_non_sales = commentary_mode and commentary_style in {"funny", "news"}
    cta_brief_line = (
        ""
        if (commentary_mode and commentary_style in {"story", "funny", "news"})
        else f"- Kiểu kết/CTA [{brief['cta_pattern_id']}]: {brief['cta_pattern_desc']}\n"
    )
    if is_non_sales:
        mode_note = (
            "CHẾ ĐỘ BÌNH LUẬN HÀI HƯỚC (KHÔNG BÁN HÀNG — TUYỆT ĐỐI KHÔNG kêu gọi mua hàng hay nhắc góc trái)"
            if commentary_style == "funny"
            else "CHẾ ĐỘ BẢN TIN THẾ ANH 28 / BEATVN (KHÔNG BÁN HÀNG — tường thuật khách quan, súc tích, không kêu gọi mua hàng)"
        )
        creative_block = (
            f"=== ĐỊNH HƯỚNG NỘI DUNG VIDEO NÀY ===\n"
            f"- {mode_note}\n"
            f"- Cách mở câu & xưng hô [{brief['opener_id']}]: {brief['opener_desc']}\n"
            f"{anti_repeat_block}"
            "=====================================\n"
        )
    else:
        creative_block = (
            f"=== ĐỊNH HƯỚNG SÁNG TẠO RIÊNG CHO VIDEO NÀY (BẮT BUỘC THEO ĐÚNG SẮC THÁI) ===\n"
            f"- Công thức HOOK [{brief['angle_id']}]: {brief['angle_desc']}. ({brief['angle_example']})\n"
            f"- Cách mở câu & xưng hô [{brief['opener_id']}]: {brief['opener_desc']}\n"
            f"- Giọng người nói [{brief['persona_id']}]: {brief['persona_desc']}\n"
            f"- Kiểu thẻ 2 tầng [{brief['card_pattern_id']}]: {brief['card_pattern_desc']}\n"
            f"{cta_brief_line}"
            "- LƯU Ý: Mọi câu 'phong cách kiểu' ở trên chỉ để minh họa GIỌNG ĐIỆU (thuộc sản phẩm khác). TUYỆT ĐỐI KHÔNG chép lại câu chữ ví dụ — phải viết câu mới bám đúng sản phẩm và cảnh trong video này.\n"
            f"{anti_repeat_block}"
            "==============================================================================\n"
        )

    product_in_card_req = (
        "BẮT BUỘC GHI RÕ TÊN NGẮN GỌN CỦA SẢN PHẨM NGƯỜI DÙNG CUNG CẤP ngay trong Tầng 1 (rút gọn tự nhiên 2-5 từ nếu tên sàn dài, KHÔNG viết tiêu đề chung chung thiếu tên sản phẩm). "
        if hint.strip()
        else ""
    )
    if custom_hook:
        hook_rule = f'  "hook_text": "{custom_hook}",\n'
    elif commentary_mode and commentary_style == "funny":
        hook_rule = (
            '  "hook_text": "<Thẻ 2 tầng ngăn bằng ||. '
            'Tầng 1: 5-9 từ IN HOA BẮT TREND HÀI HƯỚC chỉ thẳng khoảnh khắc buồn cười/bất ngờ nhất clip, đặt {...} quanh 2-4 từ đinh tô màu nhấn || '
            'Tầng 2: 10-18 từ bình luận dí dỏm khơi tò mò (KHÔNG bán hàng, KHÔNG nhắc giỏ hàng, KHÔNG từ cấm)>",\n'
        )
    elif commentary_mode and commentary_style == "news":
        hook_rule = (
            '  "hook_text": "<Thẻ 2 tầng ngăn bằng ||. '
            'Tầng 1: 5-9 từ IN HOA DẠNG TIÊU ĐỀ BẢN TIN NÓNG kiểu Thế Anh 28 / Beatvn nêu thẳng sự việc, đặt {...} quanh 2-4 từ khóa đinh tô màu nhấn || '
            'Tầng 2: 12-18 từ tóm tắt súc tích tình huống chính trong clip (khách quan, KHÔNG bán hàng, KHÔNG nhắc giỏ hàng)>",\n'
        )
    else:
        hook_card_sync = (
            "Ưu tiên đồng bộ cụm từ khóa giật tít khớp với câu Hook (vd: CHÍNH THỨC..., ĐANG RẦN RẦN, KHÁM PHÁ NGAY, HÓA RA LÂU NAY, TƯỞNG THƯỜNG AI DÈ, VỨT NGAY...) ngay trong Tầng 1 hoặc trong {...}. "
            if commentary_style == "review5"
            else ""
        )
        hook_rule = (
            '  "hook_text": "<Thẻ 2 tầng ngăn bằng ||. '
            f'Tầng 1: 5-9 từ IN HOA SẮC NÉT, ĐÁNH THẲNG ĐIỂM ĐINH HOẶC NỖI ĐAU ĐỂ CHẶN LƯỚT (cấm viết nhạt/chung chung kiểu TIỆN LỢI, DỄ DÙNG), {product_in_card_req}{hook_card_sync}đặt {{...}} quanh 2-4 từ đinh ở cuối hoặc giữa Tầng 1 RỒI MỚI ĐẾN dấu || (tuyệt đối KHÔNG đặt || trước {{...}}) || '
            'Tầng 2: 12-20 từ văn nói sắc gọn làm rõ vì sao món này giải quyết gọn nỗi phiền hoặc khác hẳn đồ cũ — KHÔNG nói giá số hay từ rẻ/đắt, nhưng nên khéo léo cài 1 cụm ví von nhẹ về chi phí kiểu "chỉ bằng bát phở", "tốn đúng bữa sáng", "nhẹ ví hơn cốc cà phê" (xoay vòng tự nhiên, không lặp nguyên ý Tầng 1, không từ cấm). '
            f'Áp dụng đúng kiểu [{brief["card_pattern_id"]}] đã giao ở trên>",\n'
        )

    plan_d = _plan_durations(dur_list, layout_mode=layout_mode, commentary_style=commentary_style)
    target_total = plan_d["target_total"]
    body_sec = plan_d["body_sec"]
    min_words = plan_d["min_words"]
    max_words = plan_d["max_words"]
    n_segs_min, n_segs_max = plan_d["n_segs_min"], plan_d["n_segs_max"]

    cvh = custom_voice_hook.strip()
    if cvh:
        safe_cvh = cvh.replace('"', "'")
        voice_rule = (
            f'  "voice_text": "<DỰA THEO MẪU HOOK NGƯỜI DÙNG NẠP: \'{safe_cvh}\'. '
            'Giữ tinh thần, sắc thái và nhịp điệu mở đầu của mẫu này, tự điền đúng tên sản phẩm (chỗ [sp]/{sp}/[sản phẩm] nếu có) VÀ linh hoạt điều chỉnh vế ngữ cảnh cho khớp 100% bản chất sản phẩm trong video '
            '(TUYỆT ĐỐI KHÔNG lắp máy móc lệch ngữ cảnh, vd mẫu nói việc nhà mà video là củ sạc thì tự đổi vế ngữ cảnh sang sạc điện thoại/di chuyển cho tự nhiên như người thật nói). '
            'Tối đa 18 từ, KHÔNG dấu {} hay []. Viết `commentary` nối tiếp NGAY SAU nó và KHÔNG lặp lại ý Hook>",\n'
        )
    elif commentary_mode and commentary_style == "story":
        voice_rule = (
            '  "voice_text": "<1 câu HOOK mở đầu thật sắc và tự nhiên để chặn lướt (9-15 từ, đọc trong ~2.5-3s đầu), '
            f'theo đúng góc [{brief["angle_id"]}] và cách xưng hô [{brief["opener_id"]}]. '
            'Viết như người thật nói chuyện đời thường (không mở hiền lành chung chung, không lặp mãi các bác ơi, không dấu {}, không dấu ||, không chào hỏi)>",\n'
        )
    elif commentary_mode and commentary_style == "funny":
        voice_rule = (
            '  "voice_text": "<1 câu HOOK bình luận hài hước 9-15 từ (đọc ~2.5-3s đầu), bắt thẳng tình huống buồn cười hoặc bất ngờ trên hình như bạn bè ngồi xem chung rồi cà khịa vui. '
            '100% tiếng Việt thuần Việt, không dấu {}, không dấu ||, không bán hàng>",\n'
        )
    elif commentary_mode and commentary_style == "news":
        voice_rule = (
            '  "voice_text": "<1 câu mở BẢN TIN NHANH 9-15 từ (đọc ~2.5-3s đầu) kiểu Thế Anh 28 / Beatvn, nêu thẳng sự việc nổi bật nhất ngay đầu clip. '
            'Giọng phát thanh tin nhanh dứt khoát, 100% tiếng Việt thuần Việt, không dấu {}, không dấu ||, không bán hàng>",\n'
        )
    elif commentary_mode and commentary_style == "review5":
        voice_rule = (
            '  "voice_text": "<1 câu HOOK giật tít giữ chân cực gắt (9-15 từ, đọc ~2.5-3.2s đầu) để chặn lướt ngay lập tức: '
            f'bám sát hướng [{brief["angle_id"]}] và PHẢI đổi kiểu mở đầu linh hoạt so với các video trước (xoay vòng giữa: '
            'tin nóng Chính thức... (Chính thức lộ diện / Chính thức ra mắt / Chính thức từ hôm nay...), '
            'thương hiệu Khám phá ngay / Cùng khám phá / Khám phá thử..., cảnh báo chặn thói quen cũ Vứt ngay / Đừng dại..., '
            'lật sự thật / phản trực giác Hóa ra lâu nay... / Tưởng bình thường ai dè... / Nhìn tưởng đơn giản nhưng..., '
            'hoặc bắt trend giữ chân Đang rần rần mấy hôm nay... / Thảo nào ai cũng lùng...). '
            'KHÔNG dùng Chia buồn, KHÔNG khen lố quảng cáo, KHÔNG nói giá/ship, dùng từ đời thường tự nhiên (tránh văn viết như nạp pin/cải thiện rõ rệt/ổn áp), 100% tiếng Việt thuần Việt, không dấu {}, không dấu ||>",\n'
        )
    else:
        voice_rule = (
            '  "voice_text": "<Câu HOOK mở đầu 10-16 từ (TỐI ĐA 16 từ), đọc trong ~3s đầu. '
            f'Theo đúng hướng mở đầu [{brief["angle_id"]}], cách mở/xưng hô [{brief["opener_id"]}] và Vai [{brief["persona_id"]}]: mở đầu tự nhiên như người nói thật, KHÔNG lặp mãi "các bác ơi" hay khuôn máy móc (hạn chế dùng "các vợ"). '
            'Giọng người bán hào hứng, thân mật, KHÔNG dấu {}, KHÔNG chào hỏi, KHÔNG dùng mẫu sáo Sợ... thì né...>",\n'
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
    elif commentary_mode and commentary_style == "story":
        comm_rule = (
            f'  "commentary": "<Lời thoại kể chuyện đời thường kiểu Bim Beauty nối tiếp NGAY SAU câu voice_text (ngân sách tối đa ~{body_sec:.1f}s / {max_words} từ; AI tự cân đối độ dài vừa đẹp theo lượng ý thật của sản phẩm — đồ đơn giản viết gọn ~18-25s, đồ nhiều công dụng/nhiều cảnh hay thì kể trọn vẹn tới ~{target_total:.0f}s, không kéo lê thê cũng không cắt cụt ý). '
            'Phong cách: như bạn bè đang tâm sự chia sẻ trải nghiệm dùng thật — BẮT BUỘC viết câu CỰC NGẮN 3-9 TỪ (1 câu = 1 ý duy nhất, CẤM câu ghép dài trên 12 từ kiểu A nhưng B nên C), dùng dấu chấm ngắt nhịp liên tục để đọc có hơi thở như người thật nói. '
            'Bám đúng hình ảnh đang chiếu, có thể xen nhẹ so sánh hồi trước vs lúc đổi sang em này rồi chốt mềm nhẹ nhàng (không hối mua, không nói giá). '
            'QUAN TRỌNG: Câu đầu PHẢI nối mạch mới luôn, TUYỆT ĐỐI KHÔNG lặp lại ý vừa nói ở voice_text; KHÔNG liệt kê thông số khô khan kiểu mô tả Shopee (thiết kế vuông vắn, trang bị cổng, thân vỏ...); '
            'không xưng các bạn/bạn nào (dùng các bác/mọi người/cả nhà/chị em, người kể xưng mình/em); không dấu {}, không dấu ||, không văn mẫu AI (chân ái, siêu phẩm, không thể thiếu, cá nhân mình thấy)>",\n'
        )
    elif commentary_mode and commentary_style == "review5":
        comm_rule = (
            f'  "commentary": "<Phần test thật & nhận xét khách quan nối tiếp NGAY SAU voice_text (~{body_sec:.1f}s, GỌN 65-{max_words} từ, nhịp ~22-30s tổng clip). '
            'QUY TẮC VÀNG ĐỂ HẾT MÁY MÓC: BẮT BUỘC viết câu SIÊU NGẮN 3-9 TỪ (1 câu = 1 ý duy nhất, CẤM TUYỆT ĐỐI câu ghép dài trên 12 từ kiểu ..., nhưng..., nên...). Dùng dấu chấm (.) (!) (?) ngắt nhịp liên tục để TTS nghỉ hơi tự nhiên như người thật đang quay clip. '
            'Mạch nội dung: cầm lên test thật ngay trên hình → chỉ rõ 1-2 điểm làm được thật thấy rõ trên clip (KHÔNG cần nói điểm trừ, giữ giọng thật thà không khen lố). '
            f'Chốt DUY NHẤT 1 câu ngắn theo kiểu [{brief["cta_pattern_id"]}]: {brief["cta_pattern_desc"]}. '
            '100% tiếng Việt thuần Việt (KHÔNG Type-C/Lightning/LED/USB), CẤM văn viết máy móc (Thiết bị, Thêm vào đó, nạp năng lượng, một cách thuận tiện, đáng tiền nhất, chân ái, siêu phẩm), '
            'KHÔNG lặp lại ý voice_text, KHÔNG nói giá tiền cụ thể hay từ rẻ/đắt/ship/khuyến mãi (có thể ví von nhẹ "chưa bằng bữa sáng" nếu hợp món nhỏ), không dấu {}, không dấu ||>",\n'
        )
    elif commentary_mode and commentary_style == "funny":
        comm_rule = (
            f'  "commentary": "<Lời bình luận hài hước nối tiếp NGAY SAU voice_text (~{body_sec:.1f}s, tối đa {max_words} từ). '
            'Bám sát từng cảnh đang chiếu, bình luận dí dỏm, châm biếm nhẹ nhàng hoặc bắt biểu cảm/tình huống trớ trêu cực duyên, câu ngắn dài đan xen tự nhiên. '
            'TUYỆT ĐỐI KHÔNG lặp lại ý hook, KHÔNG bán hàng, KHÔNG nhắc mua đồ hay góc trái, 100% tiếng Việt thuần Việt, không dấu {}, không dấu ||>",\n'
        )
    elif commentary_mode and commentary_style == "news":
        comm_rule = (
            f'  "commentary": "<Lời tường thuật bản tin nhanh nối tiếp NGAY SAU voice_text (~{body_sec:.1f}s, tối đa {max_words} từ) theo phong cách Thế Anh 28 / Beatvn. '
            'Tường thuật gãy gọn, khách quan, đúng trình tự diễn biến trên hình và âm thanh gốc, chốt lại bằng 1 nhận định gọn gàng hoặc câu hỏi mở cho người xem bàn luận. '
            'TUYỆT ĐỐI KHÔNG lặp lại ý hook, KHÔNG bán hàng, KHÔNG nhắc mua đồ hay góc trái, 100% tiếng Việt thuần Việt, không dấu {}, không dấu ||>",\n'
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
        "1. Quan sát kỹ diễn biến thật từng cảnh VÀ NGHE KỸ ÂM THANH / LỜI THUYẾT MINH GỐC trong video (kể cả tiếng Việt, tiếng Trung, tiếng Anh nếu có) để nắm chính xác tên sản phẩm, chất liệu, công dụng và bối cảnh sử dụng (nếu người dùng có cung cấp thông tin SP ở trên thì ưu tiên thông tin người dùng), ghi ngắn vào `scenes`.\n"
        "2. PHÂN TÍCH BÁN HÀNG kết hợp cả HÌNH ẢNH + ÂM THANH GỐC vào `product_analysis`: món này là gì, ai cần, nỗi phiền nào nó giải quyết, điểm bán nào được chứng minh bằng hình hoặc lời thuyết minh gốc (kèm mốc giây), và chi tiết gì làm người xem tin. Toàn bộ thẻ, hook và lời thoại phía sau PHẢI dựa trên phân tích này.\n"
        "3. Viết lời thoại 100% tiếng Việt khẩu ngữ tự nhiên để giọng đọc AI không đọc ngọng (KHÔNG từ tiếng Anh như combo, review, form, size, video, clip, crush, trend, sale, deal, ship, ok -> đổi sang tiếng Việt tự nhiên hoặc phiên âm; KHÔNG viết tắt ko/đc/mn/sp/ib; viết rõ đơn vị phần trăm). Hook phải chạm đúng pain_point hoặc điểm bán đắt nhất để giữ người xem.\n"
        "4. TUYỆT ĐỐI TUÂN THỦ CHÍNH SÁCH CỘNG ĐỒNG TIKTOK & TIKTOK SHOP trong cả `hook_text`, `voice_text` và `commentary`:\n"
        "   - CẤM từ phóng đại tuyệt đối & khan hiếm giả: tuyệt đối, 100%, một trăm phần trăm, duy nhất, số 1, tốt nhất, rẻ nhất, đỉnh nhất, vĩnh viễn, hoàn hảo, cam kết, đảm bảo, bảo hành trọn đời, hiệu quả tức thì, chỉ còn vài suất, chỉ hôm nay, nhanh tay kẻo hết.\n"
        "   - CẤM kéo traffic ngoài nền tảng & giao dịch ngoài: Shopee, Lazada, Tiki, Facebook, Zalo, Instagram, YouTube, Telegram, link bio, inbox, nhắn tin riêng, chuyển khoản, đặt ngoài, số điện thoại, hotline, miễn ship, freeship, xả kho, xả lỗ, thanh lý, phá giá, sập giá, voucher, flash sale, giá tiền cụ thể (30k, 99k...).\n"
        "   - CẤM y tế / thần thánh / cam kết hiệu quả: thần thánh, dứt điểm, khỏi hẳn, chữa khỏi, chữa bệnh, điều trị, đặc trị, trị tận gốc, trị mụn/nám/thâm/hôi, diệt khuẩn 99%, chống/ngăn/gây ung thư, giảm cân cấp tốc, tan mỡ, trắng bật tông, kích trắng, bác sĩ khuyên dùng, siêu phẩm, độc hại.\n"
        "   - CẤM vi phạm tiêu chuẩn cộng đồng (bạo lực, gây sợ hãi, body shaming, xúc phạm, dìm hàng, hàng cấm): chết người, tử vong, đột quỵ, ngộ độc, cháy nổ, máu me, bạo lực, béo phì, mập ú, xấu xí, ghê tởm, kinh tởm, bẩn thỉu, hôi hám, hàng giả/nhái/fake, lừa đảo, bóc phốt, rượu bia, thuốc lá, vape, cờ bạc; KHÔNG tự bịa tên thương hiệu lớn (Nike, Adidas, Gucci, Dyson...).\n"
        "   - CẤM nói giá & so sánh giá: không so với chợ/siêu thị; không dùng rẻ, đắt, hời, giá tốt, giá hời, ưu đãi, khuyến mãi, giảm giá, trợ giá, săn sale, tiết kiệm tiền, đỡ tốn tiền.\n"
        "   - CÁCH NÓI AN TOÀN MÀ ĐỜI THƯỜNG: thay vì dùng từ sáo rỗng ('cá nhân mình thấy', 'dùng khá tiện') hay phóng đại, hãy tả thẳng hành động hoặc cảm giác mắt thấy ('kéo một phát ôm khít', 'cầm đầm tay', 'khỏi lo tràn nước', 'đỡ hẳn', 'làm sạch kỹ').\n"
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
        '  "subject_y_pct": <số thực 0.25..0.85 — vị trí dọc trung bình của sản phẩm/tay thao tác chính trong video gốc (0.30=trên cao/có mặt người sát mép trên, 0.45=giữa khung, 0.70=nằm thấp ở nửa dưới cần đẩy lên để không bị thẻ trắng Y=1310 che)>,\n'
        '  "hook_y_pct": <số thực 0.25..0.85 — vị trí dọc của sản phẩm riêng tại đoạn hook_start>,\n'
        '  "frame_zoom": <số thực 1.0..1.20 — mặc định 1.0; chỉ tăng nhẹ 1.10..1.20 nếu sản phẩm nhỏ/xa hoặc nằm quá sát đáy cần nhích lên mạnh mà không hở viền>,\n'
        '  "cn_sub_y_pct": <số thực 0.70..1.0 — nếu video gốc có phụ đề/chữ Trung Quốc ở nửa dưới, ghi vị trí mép TRÊN của dòng chữ đó (thường 0.76..0.84) để hệ thống giữ nó khuất hoàn toàn sau thẻ trắng Y=1310; nếu KHÔNG có chữ ở nửa dưới thì ghi 1.0>,\n'
        '  "has_top_watermark": <true nếu có logo/chữ/watermark ở mép trên cùng 0..6% (vd Tiểu Hồng Thư/Douyin), ngược lại false>,\n'
        '  "can_reorder": <true nếu video là các góc quay khoe sản phẩm/cận cảnh rời rạc có thể đảo nhẹ thứ tự cảnh mà không ngược mạch; false nếu là quy trình bắt buộc đúng trình tự trước-sau (vd mở hộp -> lắp ráp -> kết quả hoặc nấu ăn)>,\n'
        '  "main_start": <số thực >= 0.0, bỏ đoạn mở đầu tĩnh/thừa nếu có, không thì 0.0>,\n'
        f'  "main_end": <số thực <= {first_dur:.1f}, bỏ đoạn outro/logo cuối nếu có, không thì {first_dur:.1f}>,\n'
        '  "cut_points": [<3 đến 7 mốc giây tăng dần trong phần chính (nhịp cắt nhanh 1.4-2.0s/cảnh, tránh cắt ngang thao tác)>],\n'
        + (
            f'  "segments": [<chọn {n_segs_min}-{n_segs_max} đoạn đắt giá nhất cắt XEN KẼ giữa các video (video 0 ↔ video 1...), mỗi đoạn 1.5-2.6s, tổng thời lượng phần thân ~{body_sec * 1.2:.0f}s gốc (sau khi tăng tốc 1.2x sẽ thành ~{target_total:.0f}s tổng video): {{"video_index": 0, "start": 0.0, "end": 2.2, "hflip": false, "y_pct": 0.50}}>],\n'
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
    commentary_style: str = "story",
    cancel_event: threading.Event | None = None,
    custom_voice_hook: str = "",
) -> dict:
    return analyze_videos(
        [video_path],
        hint=hint,
        custom_hook=custom_hook,
        commentary_mode=commentary_mode,
        commentary_style=commentary_style,
        cancel_event=cancel_event,
        custom_voice_hook=custom_voice_hook,
    )


def analyze_videos(
    video_paths: list[Path],
    hint: str = "",
    custom_hook: str = "",
    commentary_mode: bool = False,
    commentary_style: str = "story",
    cancel_event: threading.Event | None = None,
    custom_voice_hook: str = "",
    layout_mode: str = "single",
) -> dict:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    load_dotenv(Path(__file__).resolve().parent / ".env")
    _check_cancel(cancel_event)
    durations = [probe_duration(p) for p in video_paths]
    dur = durations[0]
    min_interval = float(os.getenv("GEMINI_MIN_INTERVAL_SEC", "15"))

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    vision_base = os.getenv("VISION_BASE_URL", "").strip().rstrip("/")
    vision_key = os.getenv("VISION_API_KEY", "").strip()
    vision_model = os.getenv("VISION_MODEL", "gemini-2.5-flash").strip()

    _wait_rate_limit(min_interval, cancel_event=cancel_event)
    history = _load_script_history()
    brief = _pick_creative_brief(history, commentary_style=commentary_style)
    print(
        f"[BRIEF] angle={brief['angle_id']} opener={brief['opener_id']} persona={brief['persona_id']} card={brief['card_pattern_id']} cta={brief['cta_pattern_id']}",
        flush=True,
    )

    data: dict | None = None
    text = ""
    budget_w = _plan_durations(durations, layout_mode=layout_mode, commentary_style=commentary_style)["max_words"]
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
                    _check_cancel(cancel_event)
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
                            cancel_event=cancel_event,
                        )
                        return resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                    except TimeoutError:
                        raise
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
            _check_cancel(cancel_event)
            budget = key_budgets[min(idx_k, len(key_budgets) - 1)] if len(key_plan) > 1 else 400.0
            gen = _make_generate(api_key, chain, time.monotonic() + budget)
            try:
                parts: list[dict] = []
                for vp in video_paths:
                    file_uri = _upload_video_gemini(vp, api_key, cancel_event=cancel_event)
                    parts.append({"file_data": {"mime_type": "video/mp4", "file_uri": file_uri}})
                prompt = _build_prompt(
                    dur, hint=hint, custom_hook=custom_hook,
                    commentary_mode=commentary_mode, commentary_style=commentary_style,
                    is_contact_sheet=False, durations=durations, brief=brief,
                    custom_voice_hook=custom_voice_hook, layout_mode=layout_mode,
                )
                parts.append({"text": prompt})
                sys_inst = _build_system_instruction(hint, commentary_style=commentary_style)
                temp_val = 0.78 if hint.strip() else 0.95
                payload = {
                    "systemInstruction": {"parts": [{"text": sys_inst}]},
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {"temperature": temp_val, "topP": 0.95, "responseMimeType": "application/json"},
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
                        "systemInstruction": {"parts": [{"text": sys_inst}]},
                        "contents": [{"role": "user", "parts": [{"text": p_txt}]}],
                        "generationConfig": {"temperature": 0.65, "responseMimeType": "application/json"},
                    }))
                if idx_k > 0:
                    print(f"[KEY ROTATE] Đã chạy xong bằng key {key_label}.", flush=True)
                break
            except TimeoutError:
                if cancel_event is not None and cancel_event.is_set():
                    raise
                data = None
                last_key_exc = TimeoutError(f"Key {key_label} quá thời gian")
                if idx_k < len(key_plan) - 1:
                    print(f"[KEY ROTATE] Key {key_label} quá thời gian, chuyển sang key {key_plan[idx_k + 1][0]}...", flush=True)
                    continue
                raise RuntimeError(f"Tất cả key Gemini đều quá thời gian") from None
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
            custom_voice_hook=custom_voice_hook, layout_mode=layout_mode,
        )
        sys_inst = _build_system_instruction(hint, commentary_style=commentary_style)
        temp_val = 0.78 if hint.strip() else 0.95
        if vision_base and vision_key:
            content_parts: list[dict] = [{"type": "text", "text": prompt}]
            for img_b64 in img_b64_list:
                content_parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}})
            resp = _post_with_retry(
                f"{vision_base}/chat/completions",
                headers={"Authorization": f"Bearer {vision_key}", "Content-Type": "application/json"},
                payload={
                    "model": vision_model,
                    "temperature": temp_val,
                    "messages": [
                        {"role": "system", "content": sys_inst},
                        {"role": "user", "content": content_parts},
                    ],
                },
            )
            text = resp.json()["choices"][0]["message"]["content"]
        elif contact_key:
            model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
            g_parts: list[dict] = [{"text": prompt}]
            for img_b64 in img_b64_list:
                g_parts.append({"inline_data": {"mime_type": "image/jpeg", "data": img_b64}})
            text = _key_generate(contact_key, model, {
                "systemInstruction": {"parts": [{"text": sys_inst}]},
                "contents": [{"role": "user", "parts": g_parts}],
                "generationConfig": {"temperature": temp_val, "topP": 0.95},
            })
            data = _extract_json(text)
            if commentary_mode:
                _shorten_commentary(data, budget_w, lambda p_txt: _key_generate(contact_key, model, {
                    "systemInstruction": {"parts": [{"text": sys_inst}]},
                    "contents": [{"role": "user", "parts": [{"text": p_txt}]}],
                    "generationConfig": {"temperature": 0.65},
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

    def _clamp_y_pct(val, default: float = 0.45) -> float:
        try:
            f = float(val)
            if 0.15 <= f <= 0.90:
                return round(max(0.25, min(0.85, f)), 2)
        except (TypeError, ValueError):
            pass
        return default

    def _clamp_zoom(val, default: float = 1.0) -> float:
        try:
            f = float(val)
            if 1.0 <= f <= 1.5:
                return round(max(1.0, min(1.20, f)), 2)
        except (TypeError, ValueError):
            pass
        return default

    subject_y_pct = _clamp_y_pct(data.get("subject_y_pct"), 0.45)
    hook_y_pct = _clamp_y_pct(data.get("hook_y_pct"), subject_y_pct)
    frame_zoom = _clamp_zoom(data.get("frame_zoom"), 1.0)
    try:
        raw_cn = float(data.get("cn_sub_y_pct", 1.0))
        cn_sub_y_pct = round(max(0.70, min(1.0, raw_cn)), 2)
    except (TypeError, ValueError):
        cn_sub_y_pct = 1.0
    has_top_watermark = bool(data.get("has_top_watermark", False))

    raw_segs = data.get("segments") or []
    segments: list[dict] = []
    if isinstance(raw_segs, list):
        used_ranges: dict[int, list[tuple[float, float]]] = {}
        if sum(durations) >= 18.0:
            used_ranges.setdefault(hook_video_index, []).append((hook_start, hook_start + 3.2))
        for sp in raw_segs:
            if not isinstance(sp, dict):
                continue
            try:
                v_idx = max(0, min(int(sp.get("video_index", 0)), len(durations) - 1))
                v_d = durations[v_idx]
                s0 = max(0.0, float(sp.get("start", 0.0)))
                s1 = min(v_d, float(sp.get("end", v_d)))
                # Trim away any overlap with already-used ranges on the same clip so scenes never repeat
                for u0, u1 in used_ranges.get(v_idx, []):
                    if s0 < u1 and s1 > u0:
                        if s0 < u0 and (u0 - s0) >= (s1 - u1):
                            s1 = min(s1, u0)
                        else:
                            s0 = max(s0, u1)
                if s1 - s0 >= 0.8:
                    used_ranges.setdefault(v_idx, []).append((s0, s1))
                    seg_item = {
                        "video_index": v_idx,
                        "start": round(s0, 2),
                        "end": round(s1, 2),
                        "hflip": bool(sp.get("hflip", False)),
                        "y_pct": _clamp_y_pct(sp.get("y_pct"), subject_y_pct),
                    }
                    if sp.get("zoom") is not None:
                        seg_item["zoom"] = _clamp_zoom(sp.get("zoom"), frame_zoom)
                    segments.append(seg_item)
            except (TypeError, ValueError):
                continue

    hook_text = custom_hook.strip() if custom_hook.strip() else str(data.get("hook_text", "")).strip()
    hook_title_only = re.sub(r"[{}]", "", hook_text.split("||", 1)[0]).strip()
    if custom_voice_hook.strip():
        ai_filled = re.sub(r"[{}\[\]]", "", str(data.get("voice_text", ""))).strip()
        voice_text = ai_filled or re.sub(r"[{}\[\]]", "", custom_voice_hook).strip()
    else:
        raw_vt = hook_title_only if custom_hook.strip() else (str(data.get("voice_text", "")).strip() or hook_title_only)
        voice_text = re.sub(r"[{}]", "", raw_vt).strip()
    title_slug = str(data.get("title_slug", "video_auto")).strip()

    commentary_str = re.sub(r"[{}]", "", str(data.get("commentary", ""))).strip()
    # Safety net: strip first sentence of commentary if it repeats or heavily paraphrases voice_text
    if voice_text and commentary_str:
        _STOP = {"là", "thì", "mà", "cái", "này", "đó", "nha", "nhé", "luôn", "rất", "quá", "lắm", "với", "cho", "của", "và", "các", "bác", "mọi", "người", "em", "mình", "ơi", "đi", "nè"}
        vt_clean = re.sub(r"[^\w\s]", "", voice_text.lower()).strip()
        vt_words = vt_clean.split()
        vt_core = {w for w in vt_words if len(w) > 1 and w not in _STOP}
        sents_c = [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", commentary_str) if s.strip()]
        if len(vt_words) >= 4 and len(sents_c) >= 2:
            fs_clean = re.sub(r"[^\w\s]", "", sents_c[0].lower()).strip()
            fs_words = fs_clean.split()
            fs_core = {w for w in fs_words if len(w) > 1 and w not in _STOP}
            overlap = (len(vt_core & fs_core) / max(1, min(len(vt_core), len(fs_core)))) if (vt_core and fs_core) else 0.0
            is_dup = (
                fs_clean == vt_clean
                or (len(fs_words) >= 4 and fs_words[:4] == vt_words[:4])
                or (len(vt_core & fs_core) >= 4 and overlap >= 0.55)
            )
            if is_dup:
                print(f"[SCRIPT][DEDUP] Bỏ câu đầu phần thân trùng ý Hook ({overlap:.0%}): {sents_c[0]}", flush=True)
                commentary_str = " ".join(sents_c[1:]).strip()

    # Hard limits + AI cliché & TikTok policy soft-scrubbing
    if not custom_hook.strip():
        hook_text, hc_hits = _clean_ai_cliches(hook_text)
        hook_text, hp_hits = _sanitize_tiktok_policy(hook_text)
        if not custom_voice_hook.strip():
            voice_text, vc_hits = _clean_ai_cliches(voice_text)
            voice_text, vp_hits = _sanitize_tiktok_policy(voice_text)
        else:
            vc_hits, vp_hits = [], []
        if hc_hits or vc_hits:
            print(f"[SCRIPT][CLICHE] hook/voice cleaned: {hc_hits + vc_hits}", flush=True)
        if hp_hits or vp_hits:
            print(f"[POLICY][CLEAN] hook/voice sanitized: {hp_hits + vp_hits}", flush=True)
        if "||" in hook_text:
            h_parts = [x.strip() for x in hook_text.split("||") if x.strip()]
            h_t = h_parts[0]
            h_s = ", ".join(h_parts[1:]) if len(h_parts) > 1 else ""
            hook_text = f"{_trim_words(h_t, 10)} || {_trim_words(h_s, 22)}" if h_s else _trim_words(h_t, 11)
        else:
            hook_text = _trim_words(hook_text, 11)
        if not custom_voice_hook.strip():
            # Trim overlong spoken hook cleanly at a clause boundary instead of chopping mid-word/mid-phrase
            v_words = voice_text.split()
            if len(v_words) > 22:
                parts_v = [p.strip() for p in re.split(r"(?<=[.!?…,])\s+", voice_text) if p.strip()]
                kept_v: list[str] = []
                for p in parts_v:
                    if kept_v and len((" ".join(kept_v) + " " + p).split()) > 22:
                        break
                    kept_v.append(p)
                voice_text = " ".join(kept_v).rstrip(",") if kept_v and len(" ".join(kept_v).split()) >= 6 else _trim_words(voice_text, 22)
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
        if "||" in commentary_str:
            commentary_str = commentary_str.split("||", 1)[1].strip()
        commentary_str = re.sub(r"xem\s+(mức\s+)?ưu đãi(\s+hôm nay)?", "xem chi tiết", commentary_str, flags=re.IGNORECASE)
        commentary_str, cc_hits = _clean_ai_cliches(commentary_str)
        commentary_str, cp_hits = _sanitize_tiktok_policy(commentary_str)
        if cc_hits:
            print(f"[SCRIPT][CLICHE] commentary cleaned: {cc_hits}", flush=True)
        if cp_hits:
            print(f"[POLICY][CLEAN] commentary sanitized: {cp_hits}", flush=True)
        sentences = [s.strip() for s in re.split(r"(?<=[.!?…])\s+", commentary_str) if s.strip()]
        if len(sentences) > 1:
            kept = [s for s in sentences[:-1] if not _PRICE_RE.search(s)] + [sentences[-1]]
            if len(kept) < len(sentences):
                print(f"[SCRIPT] Bỏ {len(sentences) - len(kept)} câu nói về giá trong phần thân", flush=True)
                commentary_str = " ".join(kept)
        word_budget = _plan_durations(durations, layout_mode=layout_mode, commentary_style=commentary_style)["max_words"]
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
        "opener_id": brief["opener_id"],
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
        "subject_y_pct": subject_y_pct,
        "hook_y_pct": hook_y_pct,
        "frame_zoom": frame_zoom,
        "cn_sub_y_pct": cn_sub_y_pct,
        "has_top_watermark": has_top_watermark,
        "can_reorder": bool(data.get("can_reorder", True)),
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
