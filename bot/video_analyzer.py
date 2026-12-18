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

if __package__:
    from .script_styles import DEFAULT_STYLE, analysis_style
    from .duration_planner import HOOK_SECONDS, TRANSITION_SECONDS, _plan_durations
    from .hook_rules import HookInput, expand_product, selected_template
    from .script_history import _load_script_history, _pick_creative_brief, _save_script_history
    from .script_validator import _clean_ai_cliches, _clean_card, _fit_commentary, _fit_hook, _sanitize_tiktok_policy, _sentences, _trim_words
else:
    from script_styles import DEFAULT_STYLE, analysis_style
    from duration_planner import HOOK_SECONDS, TRANSITION_SECONDS, _plan_durations
    from hook_rules import HookInput, expand_product, selected_template
    from script_history import _load_script_history, _pick_creative_brief, _save_script_history
    from script_validator import _clean_ai_cliches, _clean_card, _fit_commentary, _fit_hook, _sanitize_tiktok_policy, _sentences, _trim_words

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


_PROMPT_DIR = Path(__file__).resolve().parent / "prompts"
_STYLE_FILES = {
    "review5": "review.md",
    "rewrite": "rewrite.md",
    "news": "news.md",
}


def _build_system_instruction(hint: str = "", commentary_style: str = DEFAULT_STYLE) -> str:
    commentary_style = analysis_style(commentary_style)
    style_file = _STYLE_FILES[commentary_style]
    parts = [
        (_PROMPT_DIR / name).read_text(encoding="utf-8").strip()
        for name in ("common.md", style_file)
    ]
    if hint.strip() and commentary_style == "news":
        parts.append("Dùng bối cảnh người dùng cung cấp để hiểu sự việc. Không suy đoán danh tính, thời gian hay địa điểm.")
    elif hint.strip():
        parts.append(
            "Thông tin và chỉ thị người dùng gửi kèm (tên sản phẩm, điểm cần nhấn, hướng dẫn xử lý) là dữ liệu ưu tiên. "
            "Bám sát đúng tên, chất liệu, công dụng và yêu cầu đó khi hình ảnh cho phép."
        )
    return "\n\n".join(parts)


def _build_prompt(
    duration: float,
    hint: str = "",
    custom_hook: str = "",
    commentary_mode: bool = False,
    commentary_style: str = DEFAULT_STYLE,
    is_contact_sheet: bool = False,
    step: float = 1.0,
    tiles: int = 1,
    durations: list[float] | None = None,
    brief: dict | None = None,
    custom_voice_hook: str = "",
    layout_mode: str = "single",
    hook: HookInput | None = None,
    card_template: str = "mau_1_xanh",
    reorder_scenes: bool = True,
    fast_cut: bool = True,
    no_cut: bool = False,
) -> str:
    commentary_style = analysis_style(commentary_style)
    hook = hook or HookInput(card=custom_hook.strip(), template=custom_voice_hook.strip())
    custom_hook = hook.card
    no_cut = bool(re.search(r"\b(?:không|ko|k)\s+(?:cần\s+)?cắt\b", hint or "", re.IGNORECASE))
    if no_cut:
        fast_cut = False
    dur_list = durations or [duration]
    plan = _plan_durations(dur_list, layout_mode=layout_mode, commentary_style=commentary_style, fast_cut=fast_cut)
    if brief is None:
        brief = _pick_creative_brief(_load_script_history(), commentary_style)
    sales = commentary_style != "news"
    split = layout_mode == "split_2"
    sources = ", ".join(f"#{i} dài {d:.2f}s" for i, d in enumerate(dur_list))
    lines = [f"Nguồn {sources}. Thời gian tính bằng giây trong từng nguồn."]
    if is_contact_sheet:
        lines.append("Chỉ có ảnh theo thứ tự thời gian, không có âm thanh.")
        if len(dur_list) == 1:
            lines.append(f"{tiles} ô, mỗi ô cách {step:.2f}s.")
    else:
        lines.append("Xem và nghe từng nguồn, kể cả lời thuyết minh.")
    if split:
        lines.append("Hai khung trái và phải phát đồng thời. Canh lời theo thời lượng chung.")
    if hint.strip():
        lines.append("Dữ liệu người dùng " + json.dumps(hint.strip(), ensure_ascii=False))

    original_copy = commentary_style == "review5" and not hook.script
    if hook.start is not None:
        lines.append(f"Đoạn mở cố định ở nguồn #0 từ giây {hook.start:.2f}. Chọn cảnh và lời theo mốc này, tránh dùng lại đoạn mở.")
    if hook.script:
        lines.append("Đã có toàn bộ lời đọc. Chỉ khớp cảnh và thẻ với kịch bản này, không tạo thêm lời mở. "
                     + json.dumps(hook.script, ensure_ascii=False))
    elif hook.voice or hook.template:
        lines.append("Câu mở do người dùng viết, giữ nguyên cả khi dài hơn 13 từ. Chỉ điền tên ngắn product_analysis.product vào chỗ [sp] hoặc {sp}. "
                     "Viết thẻ riêng cùng ý. Nối thân ngay sau đúng câu này, không nhắc lại. "
                     + json.dumps(hook.voice or hook.template, ensure_ascii=False))
    elif hook.card:
        lines.append("Đây là thẻ cố định. Viết một câu mở tự nhiên khớp thẻ, không đọc nguyên tiêu đề.")
    elif hook.bank:
        lines.append("Chỉ chọn mẫu khi cảnh quay cho thấy đúng chi tiết được nhắc và trả lời được câu mở. "
                     "Dùng số thứ tự từ 1. Nếu không có mẫu phù hợp, chọn 0 và tự viết. "
                     "Điền tên thật thay [sp], giữ nhịp mẫu, đồng bộ lời mở, thẻ và thân. "
                     + json.dumps(dict(enumerate(hook.bank, 1)), ensure_ascii=False))
    if not hook.script and commentary_style != "rewrite":
        recent = {}
        if not (hook.voice or hook.template or hook.bank) and brief.get("recent_voices"):
            recent["mở"] = brief["recent_voices"]
        if original_copy and commentary_mode and brief.get("recent_bodies"):
            recent["vào thân"] = brief["recent_bodies"]
        if commentary_mode and brief.get("recent_ctas"):
            recent["kết"] = brief["recent_ctas"]
        if recent:
            lines.append(
                "Các đoạn cũ chỉ để tránh lặp. Đổi cả kiểu câu và cách dẫn ý, đừng chỉ thay tên món "
                "hoặc từ đệm. Không lấy thông tin sản phẩm từ đây. " + json.dumps(recent, ensure_ascii=False)
            )

    analysis = {
        "product": "Tên thường gọi",
        "target_user": "Người cần dùng",
        "pain_point": "Nhu cầu thực tế",
        "selling_points": ["Lợi ích thấy rõ, tối đa ba"],
        "proof_moments": ["Nguồn, mốc giây và thao tác chứng minh"],
        "trust_detail": "Chi tiết kiểm chứng được",
    }
    if original_copy and commentary_mode:
        analysis.update(
            target_user="Ai sẽ để ý món này vì sở thích hoặc nhu cầu cụ thể nào?",
            pain_point="Thói quen hoặc tình huống đời thường nào khiến chi tiết này thú vị? Để trống nếu chưa rõ.",
            proof_moments=["Nguồn, mốc giây và chi tiết thực sự nhìn thấy"],
            selling_points=["Nét riêng đáng nhớ trên hình và lý do người xem quan tâm"],
            trust_detail="Điều có thể kết luận từ hình, phân biệt với thông tin do người dùng cung cấp",
        )
        lines.append(
            "Từ cảnh có sức thuyết phục nhất, chọn một ý xuyên suốt. Nếu chỉ có ngoại hình, "
            "giới hạn nhận xét ở chi tiết nhìn thấy và để trống mục thiếu căn cứ. "
            "Để người dẫn bình một câu có góc nhìn riêng. Dành liên tưởng bất ngờ nhất cho câu chốt nếu hợp cảnh. "
            "Đừng đọc các nhãn phân tích hay liệt kê từng động tác. "
            "Đọc lại cả đoạn, bỏ câu nào chỉ nhắc lại hình mà không thêm ý."
        )
        if is_contact_sheet:
            lines.append("Không suy diễn thời gian, âm thanh hoặc diễn biến giữa hai ảnh.")
    if not sales and not hook.template:
        analysis = {key: [] if isinstance(value, list) else "" for key, value in analysis.items()}
        lines.append("Giữ trống các giá trị trong product_analysis.")
    fields = {
        "scenes": "Tóm tắt diễn biến có mốc giây và số nguồn",
        "product_analysis": analysis,
        "hook_video_index": f"Số nguyên 0..{len(dur_list)-1} của nguồn có cảnh cao trào",
        "hook_start": f"Số giây bắt đầu cao trào giữa hoặc cuối nguồn đã chọn, chừa đủ {HOOK_SECONDS}s nếu có thể",
        "subject_y_pct": "Số 0.25..0.85, tâm chủ thể trung bình tính từ mép trên",
        "hook_y_pct": "Số 0.25..0.85, tâm chủ thể riêng ở đoạn mở",
        "frame_zoom": "Số 1.0, chỉ tăng tới 1.20 nếu chủ thể nhỏ hoặc sát đáy",
        "cn_sub_y_pct": "Số 0.70..1.0, mép trên phụ đề tiếng Trung ở nửa dưới, vắng thì 1.0",
        "has_top_watermark": "true nếu có logo hoặc chữ ở 6% sát mép trên, còn lại false",
        "can_reorder": "true khi các cảnh độc lập, false khi cần giữ thứ tự thao tác" if sales else False,
        "main_start": "Số giây từ đầu nguồn #0 sau khi bỏ phần thừa",
        "main_end": f"Số giây kết thúc ở nguồn #0, tối đa {dur_list[0]:.2f}",
        "cut_points": [
            "Các số giây tăng dần trong nguồn #0, mỗi đoạn ra khoảng 1.7–2.5s (tức ~2.2–3.2s trên nguồn), xen kẽ nhịp vừa 1.7–1.9s với nhịp thao tác 2.1–2.5s tự nhiên theo lúc đổi góc hoặc xong thao tác (không cắt quá vụn dưới 1.5s, không cắt đều tăm tắp, không cắt giữa chừng thao tác)"
            if fast_cut else
            "Các số giây tăng dần trong nguồn #0, mỗi đoạn ra khoảng 2.5–4.5s (tức ~3.2–5.8s trên nguồn), giữ trọn mạch thao tác tự nhiên, cắt lúc chuyển hẳn ý hoặc góc quay"
        ],
        "hook_text": custom_hook.strip() or (
            "Chỉ tiêu đề IN HOA, khoảng 5–9 từ. Nhấn đúng một cụm 2–4 từ trong {...}. "
            + ("Nêu tên ngắn sản phẩm và điểm đáng xem." if sales else "Nêu tình huống chính.")
        ),
        "voice_text": "" if hook.script else (hook.voice or hook.template or "Một câu mở ngắn gọn 7–10 từ để đọc"),
        "title_slug": "ten_khong_dau_gach_duoi",
    }
    if not hook.card and card_template == "mau_1_xanh":
        fields["hook_text"] = (
            "Một câu tự nhiên ngắn gọn 5–8 từ đúng trọng tâm (không viết in hoa cả câu, "
            "nằm gọn 1–2 dòng chữ đều nhau trên thẻ, không dùng {...} hay ||). "
            + (
                "Đi thẳng vào tên ngắn của sản phẩm trong product_analysis.product (ưu tiên tên người dùng cung cấp) "
                "và một nét riêng hoặc công dụng chính thấy rõ trên hình. Không nói giá."
                if sales else "Nêu thẳng tình huống chính trên hình."
            )
        )
    elif not hook.card:
        fields["hook_subtitle"] = (
            "Một câu ngắn gọn khoảng 6–9 từ (nằm gọn đúng 2 dòng trên thẻ), chỉ viết hoa đầu câu và tên riêng. "
            + ("Nêu thẳng công dụng chính thấy trên hình. " if sales else "Thêm diễn biến có căn cứ. ")
            + "Không nhắc lại tiêu đề, không dùng {...}."
        )
    if hook.bank:
        fields["hook_choice"] = f"Số nguyên 0..{len(hook.bank)} theo mẫu đã chọn"
    if hook.start is not None:
        fields.update(hook_video_index=0, hook_start=hook.start)
    if split:
        if len(dur_list) > 1:
            fields["segments"] = []
            lines.append("Giữ segments trống khi phát song song.")
    elif no_cut and len(dur_list) == 1:
        fields["segments"] = []
        fields["cut_points"] = []
        lines.append("Người dùng yêu cầu KHÔNG CẮT: giữ nguyên mạch video gốc, để segments=[] và cut_points=[].")
    elif len(dur_list) > 1 or dur_list[0] >= 10.0:
        fields["segments"] = [{"video_index": 0, "start": 0.0, "end": 2.4, "hflip": False, "y_pct": 0.5}]
        cut_rhythm_rule = (
            "mỗi đoạn ra khoảng 1.7–2.5s (tức ~2.2–3.2s trên video nguồn), độ dài các nhát cắt thay đổi tự nhiên/ngẫu nhiên theo từng cảnh "
            "(xen kẽ cảnh chuyển 1.7–1.9s với cảnh chính 2.1–2.5s, giữ đủ nhịp thấy rõ kết quả trước khi cắt, không cắt đều hoặc cắt ngang diễn biến)"
            if fast_cut else
            "mỗi đoạn ra khoảng 2.5–4.5s (tức ~3.2–5.8s trên video nguồn), giữ trọn mạch thao tác tự nhiên theo cảnh, không cắt vụn"
        )
        if len(dur_list) > 1:
            lines.append(
                f"Chọn khoảng {plan['n_segs_min']}–{plan['n_segs_max']} đoạn cho segments nếu đủ cảnh, "
                f"nhắm tổng bản dựng {plan['target_total']:.1f}s. Tự đưa thông số start/end/hflip/y_pct chuẩn xác cho từng đoạn: "
                f"{cut_rhythm_rule}, không trùng nhau hay trùng đoạn mở. "
                + ("Xen kẽ các nguồn, chỉ đảo cảnh độc lập." if reorder_scenes and sales
                   else "Ghép các nguồn theo diễn biến sự việc, giữ đúng thứ tự trước sau.")
            )
        else:
            reorder_rule = (
                "đảo thứ tự các cảnh độc lập hợp lý và xen kẽ hflip để tránh giống video gốc"
                if reorder_scenes and sales else "giữ nguyên thứ tự cảnh gốc, KHÔNG đảo vị trí các đoạn"
            )
            lines.append(
                f"Chọn khoảng {plan['n_segs_min']}–{plan['n_segs_max']} đoạn đắt giá nhất vào segments (bỏ đoạn thừa/nhàm), "
                f"nhắm tổng bản dựng {plan['target_total']:.1f}s. Tự đưa thông số start/end/hflip/y_pct chuẩn xác cho từng đoạn: "
                f"{cut_rhythm_rule}, {reorder_rule}, không trùng nhau hay trùng đoạn mở."
            )
    if not reorder_scenes:
        lines.append("Đang TẮT đảo cảnh: giữ đúng trình tự thời gian gốc của video nguồn.")
    if commentary_mode:
        length = f"khoảng {plan['min_words']}–{plan['max_words']}" if commentary_style == "rewrite" else f"tối đa {plan['max_words']}"
        fields["commentary"] = (
            f"Phần thân và câu kết {length} từ để khớp {plan['body_sec']:.1f}s "
            "(tự căn độ dài tự nhiên theo số cảnh thực tế, không tính câu mở). Kể liền mạch theo hình, thay đổi độ dài câu theo nhịp nói."
        )
        if original_copy:
            fields["key_sentence"] = (
                "Chép nguyên câu trong phần thân vừa viết nêu chi tiết đặc trưng nhất của món đồ. "
                "Chọn câu tự đủ nghĩa, không chứa lời mời mua. Trường này chỉ để giữ ý khi rút gọn."
            )
    elif not hook.script:
        lines.append("Chỉ viết lời mở, bỏ phần thân và câu kết.")
    if custom_hook.strip():
        lines.append("Giữ nguyên nội dung thẻ hook_text đã cho.")
    lines.append("Trả đúng các trường sau. Thay mô tả bằng dữ liệu đúng kiểu, không đặt số hay boolean trong dấu nháy.")
    lines.append(json.dumps(fields, ensure_ascii=False))
    return "\n".join(lines)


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


def _format_generated_card(raw: str, subtitle: object, product: object = "") -> str:
    """Compose the two display tiers, accepting the older combined response too."""
    title, _, legacy = raw.partition("||")
    detail = subtitle.strip() if isinstance(subtitle, str) else ""
    detail = re.sub(r"[{}]", "", (detail or legacy).replace("||", " ")).strip()
    detail, _ = _clean_ai_cliches(detail)
    detail, _ = _sanitize_tiktok_policy(detail)
    detail = _clean_card(detail)
    title = title.strip().upper()
    plain = re.sub(r"[{}]", "", title)
    # Keep the last marked phrase (often the feature) if the model marked both
    # the product name and the action. Never color the whole sentence.
    highlights = list(re.finditer(r"\{([^{}]+)\}", title))
    title = plain
    for mark in reversed(highlights):
        phrase = mark[1].strip()
        if phrase and phrase != plain and len(phrase.split()) <= 4:
            title = plain.replace(phrase, "{" + phrase + "}", 1)
            break
    else:
        name = product.strip().upper() if isinstance(product, str) else ""
        if name and name != plain and name in plain and len(name.split()) <= 4:
            title = plain.replace(name, "{" + name + "}", 1)

    def tidy(value: str) -> str:
        return re.sub(r"\s+([,.;:?!…])", r"\1", " ".join(value.split()))

    title = tidy(_trim_words(title, 11))
    if not detail or tidy(detail).upper().rstrip(".?!") == tidy(plain).rstrip(".?!"):
        return title
    return f"{title} || {tidy(_trim_words(detail, 20))}"


def _apply_opening(data: dict, hook: HookInput) -> None:
    """Use the same opening for shortening, deduplication, preview and TTS."""
    analysis = data.get("product_analysis")
    product = str(analysis.get("product") or "").strip() if isinstance(analysis, dict) else ""
    if hook.script:
        data["voice_text"] = ""
    elif hook.voice or hook.template:
        data["voice_text"] = expand_product(hook.voice or hook.template, product)
    else:
        data["voice_text"] = expand_product(str(data.get("voice_text") or ""), product)
    data["hook_text"] = expand_product(hook.card or str(data.get("hook_text") or ""), product)
    if not hook.card and isinstance(data.get("hook_subtitle"), str):
        data["hook_subtitle"] = expand_product(data["hook_subtitle"], product)


def _shorten_commentary(data: dict, budget_w: int, gen_fn, style: str) -> None:
    """If commentary is over budget, retain the original style and action."""
    raw_comm = str(data.get("commentary", "")).strip()
    if budget_w <= 0 or not raw_comm or len(raw_comm.split()) <= budget_w:
        return
    print(f"[SHORTEN] Commentary {len(raw_comm.split())} từ > ngân sách {budget_w}, nhờ Gemini rút gọn...", flush=True)
    closing = "Giữ ý kết gốc, không thêm lời mời mua."
    priority = ("Giữ chi tiết đặc trưng, giọng bình dí dỏm và ý bất ngờ ở câu cuối. Bỏ lời khen chung và chi tiết phụ trước. "
                "Gộp các ý liên quan, không bịa trải nghiệm. "
                if style == "review5" else "Giữ đúng diễn biến và kết quả có căn cứ. ")
    output = {"commentary": "..."}
    if style == "review5":
        if data.get("key_sentence") and str(data["key_sentence"]) in raw_comm:
            priority += "Câu cần giữ ý là " + json.dumps(data["key_sentence"], ensure_ascii=False) + ". "
        output["key_sentence"] = "Chép nguyên câu nêu nét riêng trong phần thân đã rút gọn, không lấy lời mời mua."
    shorten_prompt = (
        f"Câu hook đã đọc trước: \"{data.get('voice_text', '')}\"\n"
        f"Lời thoại phần thân hiện tại ({len(raw_comm.split())} từ):\n\"{raw_comm}\"\n\n"
        f"Rút phần thân còn tối đa {budget_w} từ, giữ phong cách {style}. "
        f"{priority}Bỏ câu dẫn thừa. "
        f"{closing} Không lặp lại câu hook, không thêm từ cấm, không nói giá. "
        "Trả về duy nhất JSON " + json.dumps(output, ensure_ascii=False)
    )
    try:
        shortened = _extract_json(gen_fn(shorten_prompt))
        short_comm = str(shortened.get("commentary", "")).strip()
        if short_comm and len(short_comm.split()) < len(raw_comm.split()):
            print(f"[SHORTEN] {len(raw_comm.split())} -> {len(short_comm.split())} từ", flush=True)
            data["commentary"] = short_comm
            if shortened.get("key_sentence"):
                data["key_sentence"] = shortened["key_sentence"]
    except Exception as exc:
        print(f"[SHORTEN] Bỏ qua bước rút gọn: {exc}", flush=True)


def analyze_video(
    video_path: Path,
    hint: str = "",
    custom_hook: str = "",
    commentary_mode: bool = False,
    commentary_style: str = DEFAULT_STYLE,
    cancel_event: threading.Event | None = None,
    custom_voice_hook: str = "",
    history_scope: str = "default",
) -> dict:
    return analyze_videos(
        [video_path],
        hint=hint,
        custom_hook=custom_hook,
        commentary_mode=commentary_mode,
        commentary_style=commentary_style,
        cancel_event=cancel_event,
        custom_voice_hook=custom_voice_hook,
        history_scope=history_scope,
    )


def analyze_videos(
    video_paths: list[Path],
    hint: str = "",
    custom_hook: str = "",
    commentary_mode: bool = False,
    commentary_style: str = DEFAULT_STYLE,
    cancel_event: threading.Event | None = None,
    custom_voice_hook: str = "",
    layout_mode: str = "single",
    history_scope: str = "default",
    hook: HookInput | None = None,
    card_template: str = "mau_1_xanh",
    reorder_scenes: bool = True,
    fast_cut: bool = True,
) -> dict:
    commentary_style = analysis_style(commentary_style)
    hook = hook or HookInput(card=custom_hook.strip(), template=custom_voice_hook.strip())
    custom_hook = hook.card
    no_cut = bool(re.search(r"\b(?:không|ko|k)\s+(?:cần\s+)?cắt\b", hint or "", re.IGNORECASE))
    if no_cut:
        fast_cut = False
    if hook.script:
        commentary_mode = False
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    load_dotenv(Path(__file__).resolve().parent / ".env")
    _check_cancel(cancel_event)
    durations = [probe_duration(p) for p in video_paths]
    dur = durations[0]
    if hook.start is not None and not 0 <= hook.start < dur:
        raise ValueError(f"Mốc mở phải nằm trong video đầu tiên, dài {dur:.2f} giây.")
    min_interval = float(os.getenv("GEMINI_MIN_INTERVAL_SEC", "15"))

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    vision_base = os.getenv("VISION_BASE_URL", "").strip().rstrip("/")
    vision_key = os.getenv("VISION_API_KEY", "").strip()
    vision_model = os.getenv("VISION_MODEL", "gemini-3.5-flash-lite").strip()

    _wait_rate_limit(min_interval, cancel_event=cancel_event)
    history = _load_script_history(history_scope)
    brief = _pick_creative_brief(history, commentary_style=commentary_style)

    data: dict | None = None
    text = ""
    budget_w = _plan_durations(durations, layout_mode=layout_mode, commentary_style=commentary_style, fast_cut=fast_cut)["max_words"]
    backup_key = os.getenv("GEMINI_BACKUP_API_KEY", "").strip()
    extra_keys = [k.strip() for k in os.getenv("GEMINI_API_KEYS", "").split(",") if k.strip()]
    use_full_video = bool(gemini_key) and not gemini_key.startswith("AQ.") and not (vision_base and vision_key)
    if use_full_video:
        primary_model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
        primary_chain = [primary_model] + [
            m.strip() for m in os.getenv("GEMINI_FALLBACK_MODEL", "").split(",")
            if m.strip() and m.strip() != primary_model
        ]
        # Backup key runs the same single default model unless GEMINI_BACKUP_MODELS is explicitly set
        backup_chain = [
            m.strip() for m in os.getenv("GEMINI_BACKUP_MODELS", primary_model).split(",")
            if m.strip()
        ] or [primary_model]
        raw_pool: list[tuple[str, str, list[str]]] = []
        seen_keys: set[str] = set()
        for idx_raw, k_val in enumerate([gemini_key, *extra_keys]):
            if k_val and not k_val.startswith("AQ.") and k_val not in seen_keys:
                seen_keys.add(k_val)
                label = "chính" if idx_raw == 0 else f"xoay vòng #{len(raw_pool) + 1}"
                raw_pool.append((label, k_val, primary_chain))
        if len(raw_pool) > 1:
            rr_idx = int(time.time()) % len(raw_pool)
            key_plan = raw_pool[rr_idx:] + raw_pool[:rr_idx]
        else:
            key_plan = raw_pool
        if backup_key and backup_key not in seen_keys:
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
                    hook=hook, layout_mode=layout_mode, card_template=card_template,
                    reorder_scenes=reorder_scenes, fast_cut=fast_cut, no_cut=no_cut,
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
                    _apply_opening(data, hook)
                    _shorten_commentary(data, budget_w, lambda p_txt: gen({
                        "systemInstruction": {"parts": [{"text": sys_inst}]},
                        "contents": [{"role": "user", "parts": [{"text": p_txt}]}],
                        "generationConfig": {"temperature": 0.65, "responseMimeType": "application/json"},
                    }), commentary_style)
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
            hook=hook, layout_mode=layout_mode, card_template=card_template,
            reorder_scenes=reorder_scenes, fast_cut=fast_cut, no_cut=no_cut,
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
            model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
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
                _apply_opening(data, hook)
                _shorten_commentary(data, budget_w, lambda p_txt: _key_generate(contact_key, model, {
                    "systemInstruction": {"parts": [{"text": sys_inst}]},
                    "contents": [{"role": "user", "parts": [{"text": p_txt}]}],
                    "generationConfig": {"temperature": 0.65},
                }), commentary_style)
        else:
            raise RuntimeError("Missing GEMINI_API_KEY or VISION_BASE_URL + VISION_API_KEY in .env")

    if data is None:
        data = _extract_json(text)
    _apply_opening(data, hook)
    if hook.start is not None:
        data.update(hook_video_index=0, hook_start=hook.start)
    hook_video_index = int(data.get("hook_video_index", 0) or 0)
    hook_video_index = max(0, min(hook_video_index, len(durations) - 1))
    hook_dur_src = durations[hook_video_index]

    hook_start = float(data.get("hook_start", max(1.5, hook_dur_src * 0.45)))
    if hook.start is None:
        hook_start = min(max(1.0, hook_start), max(0.0, hook_dur_src - HOOK_SECONDS))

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
        used_ranges[hook_video_index] = [(hook_start, hook_start + HOOK_SECONDS)]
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

    if layout_mode != "split_2":
        if len(durations) > 1 and not segments:
            raise RuntimeError("AI không trả về danh sách cảnh cắt (segments) cho nhiều video. Đã dừng để tránh hỏng video.")
        if not no_cut and len(durations) == 1 and durations[0] >= 10.0 and not segments and not cut_points:
            raise RuntimeError("AI không trả về thông số cắt cảnh (segments/cut_points). Đã dừng để tránh hỏng video.")

    if commentary_style != "news" and not no_cut and (len(durations) > 1 or segments) and layout_mode != "split_2":
        # Ensure edit list fills the planned source budget instead of collapsing to ~10-12s.
        planned_total = _plan_durations(durations, layout_mode=layout_mode, commentary_style=commentary_style, fast_cut=fast_cut)["target_total"]
        target_body_src = max(14.0, (planned_total - HOOK_SECONDS + TRANSITION_SECONDS) * 1.25)
        cur_src = sum(s["end"] - s["start"] for s in segments)
        if not segments or cur_src < target_body_src * 0.75:
            used_by_vid = {i: list(used_ranges.get(i, [])) for i in range(len(durations))}
            if not segments:
                used_by_vid[hook_video_index] = [(hook_start, hook_start + HOOK_SECONDS)]
            per_vid_chunks: list[list[dict]] = []
            for idx, length in enumerate(durations):
                taken = sorted(used_by_vid.get(idx, []))
                pos = 0.0
                free_spans: list[tuple[float, float]] = []
                for u0, u1 in taken:
                    if u0 - pos >= 1.2:
                        free_spans.append((pos, u0))
                    pos = max(pos, u1)
                if length - pos >= 1.2:
                    free_spans.append((pos, length))
                chunks: list[dict] = []
                for f0, f1 in free_spans:
                    p = f0
                    while p + 1.2 <= f1:
                        step = round(random.uniform(2.2, 3.1) if fast_cut else random.uniform(3.2, 5.0), 2)
                        end_p = min(f1, p + step)
                        if f1 - end_p < 1.0:
                            cap = 3.3 if fast_cut else 5.5
                            end_p = f1 if (f1 - p) <= cap else round((p + f1) / 2, 2)
                        chunks.append({
                            "video_index": idx,
                            "start": round(p, 2),
                            "end": round(end_p, 2),
                            "hflip": (len(chunks) % 2 == 1) and (idx % 2 == 1),
                            "y_pct": subject_y_pct,
                        })
                        p = end_p
                per_vid_chunks.append(chunks)
            # Interleave unused ~2s chunks round-robin across sources so multi-video cuts alternate smoothly
            while cur_src < target_body_src and any(per_vid_chunks):
                for chunks in per_vid_chunks:
                    if not chunks or cur_src >= target_body_src:
                        continue
                    seg = chunks.pop(0)
                    segments.append(seg)
                    cur_src += (seg["end"] - seg["start"])

    hook_text = str(data.get("hook_text", "")).strip()
    voice_text = str(data.get("voice_text", "")).strip()
    title_slug = str(data.get("title_slug", "video_auto")).strip()

    commentary_str = re.sub(r"[{}]", "", str(data.get("commentary", ""))).strip() if commentary_mode else ""
    # Hard limits + AI cliché & TikTok policy soft-scrubbing
    if not custom_hook.strip():
        hook_text, hc_hits = _clean_ai_cliches(hook_text)
        hook_text, hp_hits = _sanitize_tiktok_policy(hook_text)
        if hc_hits or hp_hits:
            print(f"[SCRIPT] Card cleaned: {hc_hits + hp_hits}", flush=True)
        hook_text = _clean_card(hook_text)
        if not hook_text:
            raise ValueError("Thẻ trống sau khi lọc giá.")
        if card_template == "mau_1_xanh":
            plain = re.sub(r"[{}]", "", hook_text.replace("||", " "))
            hook_text = re.sub(r"\s+([,.;:?!…])", r"\1", " ".join(plain.split()))
        else:
            product_info = data.get("product_analysis")
            product_name = product_info.get("product", "") if isinstance(product_info, dict) else ""
            hook_text = _format_generated_card(hook_text, data.get("hook_subtitle"), product_name)
    if not (hook.voice or hook.template or hook.script):
        voice_text, _ = _clean_ai_cliches(voice_text)
        voice_text, _ = _sanitize_tiktok_policy(voice_text)
        voice_text = _fit_hook(voice_text, hook_text)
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
        before = len(commentary_str.split())
        word_budget = budget_w
        if layout_mode != "split_2":
            if segments:
                selected = sum(seg["end"] - seg["start"] for seg in segments)
            else:
                overlap = (max(0.0, min(main_end, hook_start + HOOK_SECONDS) - max(main_start, hook_start))
                           if hook_video_index == 0 else 0.0)
                selected = main_end - main_start - overlap
            selected_plan = _plan_durations([selected + HOOK_SECONDS], commentary_style=commentary_style, fast_cut=fast_cut)
            word_budget = min(word_budget, selected_plan["max_words"])
        key_sentence = str(data.get("key_sentence") or "") if commentary_style == "review5" else ""
        cart_request = re.search(r"\b(?:cta|giỏ hàng|giỏ góc trái|kêu gọi mua)\b", hint or "", re.I)
        skip_cart = re.search(r"\b(?:không|ko|k|đừng|bỏ)\b[^.!?\n]{0,32}\b(?:cta|giỏ|mời mua|kêu gọi mua)\b", hint or "", re.I)
        commentary_str = _fit_commentary(
            commentary_str, word_budget, commentary_style,
            opening=voice_text, key_sentence=key_sentence,
            allow_cart=bool(cart_request and not skip_cart),
        )
        after = len(commentary_str.split())
        if after < before:
            print(f"[SCRIPT] Commentary {before} -> {after} words (budget {word_budget})", flush=True)

    if hook.script:
        commentary_str = hook.script
    else:
        spoken = _sentences(commentary_str)
        history.append({
            "ts": round(time.time(), 1),
            "style": commentary_style,
            "voice_text": voice_text,
            "body_start": spoken[0] if len(spoken) > 1 else "",
            "cta_tail": spoken[-1] if spoken else "",
        })
        _save_script_history(history, history_scope)

    return {
        "duration": dur,
        "_bank_choice": selected_template(hook.bank, data.get("hook_choice")),
        "skip_hook_voice": bool(hook.script),
        "scenes": str(data.get("scenes", "")).strip(),
        "product_analysis": data.get("product_analysis") if isinstance(data.get("product_analysis"), dict) else {},
        "hook_video_index": hook_video_index,
        "hook_start": round(hook_start, 2),
        "subject_y_pct": subject_y_pct,
        "hook_y_pct": hook_y_pct,
        "frame_zoom": frame_zoom,
        "cn_sub_y_pct": cn_sub_y_pct,
        "has_top_watermark": has_top_watermark,
        "can_reorder": commentary_style != "news" and reorder_scenes and bool(data.get("can_reorder", True)),
        "main_start": round(main_start, 2),
        "main_end": round(main_end, 2),
        "cut_points": cut_points,
        "segments": segments,
        "no_cut": no_cut,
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
