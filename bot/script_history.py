"""Recent creative choices, isolated by Telegram user and channel."""
from __future__ import annotations

import hashlib
import json
import random
import tempfile
from pathlib import Path

_HISTORY_MAX_ITEMS = 12


def _history_file(scope: str) -> Path:
    key = hashlib.sha256(scope.encode()).hexdigest()[:32]
    return Path(__file__).resolve().parent / ".history" / f"{key}.json"


def _load_script_history(scope: str = "default") -> list[dict]:
    try:
        data = json.loads(_history_file(scope).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [item for item in data if isinstance(item, dict)][-_HISTORY_MAX_ITEMS:] if isinstance(data, list) else []


def _save_script_history(items: list[dict], scope: str = "default") -> None:
    target = _history_file(scope)
    tmp = None
    try:
        target.parent.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as f:
            tmp = Path(f.name)
            json.dump(items[-_HISTORY_MAX_ITEMS:], f, ensure_ascii=False)
        tmp.replace(target)
    except OSError as exc:
        print(f"[HISTORY] Không lưu được lịch sử: {exc}", flush=True)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


_STORY_ANGLES = [
    ("warning_pain", "Một bất tiện cụ thể thường gặp."),
    ("curious_twist", "Câu hỏi được giải đáp ngay bằng hình."),
    ("spot_detail", "Chi tiết dễ bỏ qua trong cảnh demo."),
    ("tribe_empathy", "Tình huống quen thuộc của người dùng."),
    ("casual_discovery", "Kết quả bất ngờ nhìn thấy được."),
]
_REVIEW5_ANGLES = [
    ("danh_gia_thuc_te", "Nêu điều cần kiểm chứng rồi thử ngay."),
    ("kham_pha_brand", "Khám phá một chi tiết khác biệt có thật."),
    ("stop_old_way", "Chỉ ra một thao tác thừa và cách thay thế."),
    ("curious_twist", "Đặt câu hỏi về kết quả thử trên tay."),
]
_PERSONAS = [
    ("bestie_tips", "Bạn thân mách mẹo."),
    ("straight_talker", "Thẳng thắn, gọn lời."),
    ("caring_elder_sis", "Gần gũi như chị em."),
]
_CARD_PATTERNS = [
    ("curious_twist", "Gợi câu hỏi của hook."),
    ("spot_detail", "Nhấn chi tiết đắt giá."),
    ("tribe_need", "Nêu nhu cầu thực tế."),
]
_STORY_ENDINGS = [
    ("result", "Dừng ở kết quả demo, không mời mua."),
    ("tribe_need", "Gợi ý nhẹ cho người có nhu cầu."),
    ("variant_pick", "Nhắc chọn đúng loại nếu có thông tin phân loại."),
    ("situational_nudge", "Quay lại tình huống mở đầu bằng một nhận xét mới."),
    ("soft_cart", "Gợi xem chi tiết ở giỏ hàng, không hối mua."),
]
_REVIEW_ENDINGS = [
    ("cart", "Mời đặt ở giỏ hàng góc trái."),
    ("variant", "Gợi chọn loại phù hợp ở giỏ góc trái rồi đặt."),
    ("need", "Gọi đúng người cần và mời mua ở giỏ góc trái."),
]
_HOOK_OPENERS = [
    ("no_address_direct", "Vào thẳng hành động."),
    ("question_curious", "Hỏi ngắn, không chào."),
    ("moi_nguoi", "Gọi mọi người."),
    ("ai_hay", "Gọi người thường gặp tình huống này."),
    ("chi_em", "Gọi anh em hoặc chị em nếu hợp."),
]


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
    cta_pat = _pick_non_recent(_REVIEW_ENDINGS if commentary_style == "review5" else _STORY_ENDINGS, "cta_pattern_id", 3)
    opener = _pick_non_recent(_HOOK_OPENERS, "opener_id", 4)

    recent_voices = [str(h.get("voice_text", "")).strip() for h in history[-5:] if h.get("voice_text")]
    recent_ctas = [str(h.get("cta_tail", "")).strip() for h in history[-5:] if h.get("cta_tail")]
    return {
        "angle_id": angle[0],
        "angle_desc": angle[1],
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
