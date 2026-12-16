"""Deterministic checks for generated Vietnamese cards and narration."""
from __future__ import annotations

import re

# Price / promo talk that TikTok Shop flags (do NOT match non-money phrases like "tiết kiệm diện tích" or "đỡ tốn công")
_PRICE_RE = re.compile(
    r"\b(rẻ|đắt|hời|ưu đãi|giảm giá|khuyến mãi|trợ giá|săn sale|flash sale|deal hời|voucher|mã giảm giá|"
    r"giá tốt|giá hời|giá rẻ|siêu rẻ|giá sốc|giá hủy diệt|giá gốc|phá giá|sập giá|rẻ vô địch|rẻ nhất|"
    r"tiết kiệm tiền|tiết kiệm chi phí|tiết kiệm được khối tiền|"
    r"đỡ tốn tiền|tốn tiền|tốn kém tiền|miễn phí vận chuyển|miễn ship|freeship|"
    r"xả lỗ|xả kho|bán lỗ|thanh lý|tặng miễn phí|0 đồng)\b"
    r"|\b\d+(?:[.,]\d+)*\s*(?:nghìn|ngàn|đồng|vnđ|vnd|đ)\b"
    r"|\b(?:giá|chỉ|còn|mua|bán|giảm)\s+(?:2|4|8|16)k\b"
    r"|\b(?!(?:2|4|8|16)k\b)\d+(?:[.,]\d+)*\s*k\b"
    r"|\b\d{1,3}(?:[.,]\d{3})+\b(?!\s*(?:mAh|W|Wh|ml|g|kg|mm|cm|m|GB|MB|vòng)\b)"
    r"|\b\d[\d.,]*\s*₫",
    re.IGNORECASE,
)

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


_ACTION = re.compile(r"\b(kéo|cắm|ấn|bấm|gài|mở|đóng|đẩy|xoay|gấp|lau|xịt|thử|đổ|lắp|gắn|tháo|đặt|bật|tắt|quét|rút|vặn)\b", re.I)
_CTA = re.compile(r"\b(giỏ hàng|giỏ góc|góc trái|mua ngay|đặt ngay|tham khảo|bấm giỏ)\b", re.I)
_SALES = re.compile(r"\b(giỏ hàng|giỏ góc|mua ngay|đặt ngay|bấm giỏ|chốt đơn|bấm vào giỏ|bấm (?:vào )?góc trái)\b", re.I)


def validate_hook(card: str, voice: str = "") -> None:
    """Reject problematic manual text without silently rewriting the author's copy."""
    for text in (card, voice):
        if _PRICE_RE.search(text):
            raise ValueError("Thẻ hoặc câu mở có giá hay khuyến mãi. Hãy bỏ cụm đó rồi gửi lại.")
        _, hits = _sanitize_tiktok_policy(text)
        if hits:
            raise ValueError("Kiểm tra lại thẻ hoặc câu mở. Nội dung cần sửa gồm " + ", ".join(hits))


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", text) if s.strip()]


def _opening_words(text: str) -> list[str]:
    # Keep word order, questions and negation so a real answer survives.
    return [w for w in re.findall(r"\w+", text.casefold()) if w not in {"ủa", "nha", "nhé", "nè", "ơi"}]


def _fit_commentary(text: str, max_words: int, style: str = "review5", *,
                    opening: str = "", key_sentence: str = "", allow_cart: bool = False) -> str:
    sentences = [s for s in _sentences(text) if not _PRICE_RE.search(s)]
    if opening and sentences and _opening_words(opening) == _opening_words(sentences[0]):
        sentences.pop(0)
    if style == "news":
        sentences = [s for s in sentences if not _SALES.search(s)]
    if max_words <= 0 or not sentences:
        return ""
    # A reference to the spoken sentence, never a second source of narration.
    takeaway = ""
    if key_sentence:
        key, _ = _clean_ai_cliches(key_sentence)
        key, _ = _sanitize_tiktok_policy(key)
        key = key.strip().casefold().rstrip(".!?…")
        takeaway = next((s for s in sentences if s.casefold().rstrip(".!?…") == key), "")
    closing = ""
    if style == "review5":
        # Preserve the actual ending. Never append a stock invitation after a punchline.
        tail = sentences[-1]
        sentences = [s for s in sentences if not _SALES.search(s)]
        if not sentences:
            return ""
        if (allow_cart and _SALES.search(tail) and "giỏ" in tail.lower()
                and not re.search(r"\b(mua ngay|đặt ngay|chốt đơn|bấm chọn ngay sản phẩm)\b", tail, re.I)):
            sentences.append(tail)
        if len(sentences) > 1 and sentences[-1] != takeaway:
            reserve = len(takeaway.split()) if takeaway in sentences else min(len(s.split()) for s in sentences[:-1])
            if len(sentences[-1].split()) + reserve <= max_words:
                closing = sentences.pop()
            elif _SALES.search(sentences[-1]):
                sentences.pop()
    elif style == "rewrite" and len(sentences) > 1:
        if len(sentences[-1].split()) + min(len(s.split()) for s in sentences[:-1]) <= max_words:
            closing = sentences.pop()
    body = _select_body(sentences, max_words - len(closing.split()), takeaway)
    return " ".join(part for part in (body, closing) if part)


def _select_body(sentences: list[str], max_words: int, takeaway: str = "") -> str:
    """Prefer the demo and its result. Emit selected sentences in source order."""
    if not sentences:
        return ""
    if sum(len(s.split()) for s in sentences) <= max_words:
        return " ".join(sentences)
    actions = [i for i, s in enumerate(sentences) if _ACTION.search(s) and not _CTA.search(s)]
    priority = []
    if takeaway in sentences:
        idx = sentences.index(takeaway)
        priority.append(idx)
        if idx:
            priority.append(idx - 1)
    priority += actions + [i + 1 for i in actions if i + 1 < len(sentences)] + [0, len(sentences) - 1]
    chosen = set()
    for i in dict.fromkeys(priority + list(range(len(sentences)))):
        count = len(sentences[i].split())
        if count <= max_words:
            chosen.add(i)
            max_words -= count
    if not chosen:
        return _trim_words(sentences[priority[0]], max_words)
    return " ".join(s for i, s in enumerate(sentences) if i in chosen)


def _clean_card(text: str) -> str:
    parts = []
    for part in text.split("||", 1):
        cleaned = _PRICE_RE.sub("", part).strip(" ,.-")
        cleaned = re.sub(r"\{\s*\}", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if cleaned:
            parts.append(cleaned)
    return " || ".join(parts)


def _fit_hook(text: str, card: str) -> str:
    candidates = []
    for raw in [text, *card.split("||")]:
        clean = re.sub(r"[{}\[\]]", "", raw).strip()
        if not clean or _PRICE_RE.search(clean):
            continue
        first = _sentences(clean)[0]
        if len(first.split()) <= 13:
            if raw == text and len(first.split()) >= 4:
                return first
            candidates.append(first)
    for candidate in candidates:
        if 9 <= len(candidate.split()) <= 13:
            return candidate
    if candidates:
        return candidates[0]
    raise ValueError("Cần một câu mở trọn ý tối đa 13 từ, không có giá.")
