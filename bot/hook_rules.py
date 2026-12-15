"""Telegram hook inputs. Keep spoken copy, card text and optional templates distinct."""
from __future__ import annotations

import re
from dataclasses import dataclass

_SLOT = re.compile(r"\[\s*(?:sp|sản phẩm)\s*\]|\{\s*(?:sp|sản phẩm)\s*\}", re.I)
_SCRIPT = re.compile(r"^(?:thoại|thoai|script|kịch\s*bản|kich\s*ban)\s*:\s*(.+)$", re.I | re.S)
_PRODUCT = re.compile(r"^(?:sp|san\s*pham|sản\s*phẩm|mo\s*ta|mô\s*tả|info)\s*:\s*(.+)$", re.I | re.S)
_TIME = re.compile(r"^(\d+(?:[.,]\d+)?)\s*\|(?!\|)\s*(.+)$", re.S)


def extract_exact_script(text: str) -> str:
    match = _SCRIPT.match(text.strip())
    return match[1].strip() if match else ""


def parse_caption(caption: str, pending_hook: str = "", is_forwarded: bool = False) -> tuple[str, str, float | None]:
    text = caption.strip()
    pending = pending_hook.strip()
    if extract_exact_script(text):
        return text, "", None
    # Allow a product description and a hook on separate caption lines.
    lines = text.splitlines()
    if len(lines) > 1 and _PRODUCT.match(lines[0]):
        for i, line in enumerate(lines[1:], 1):
            if re.match(r"^(?:hook|tieude|tiêu đề)\s*:", line, re.I):
                hint = _PRODUCT.match("\n".join(lines[:i]))[1].strip()
                _, raw, start = parse_caption("\n".join(lines[i:]))
                return hint, raw, start
    product = _PRODUCT.match(text)
    hint = product[1].strip() if product else ""
    if product:
        text = pending
    elif not re.match(r"^(?:hook|tieude|tiêu đề)\s*:", text, re.I):
        if is_forwarded:
            text = pending
        elif not (_TIME.match(text) or "||" in text or ("{" in text and "}" in text)):
            hint = text
            text = pending
    text = re.sub(r"^hook\s*:\s*", "", text, flags=re.I)
    timed = _TIME.match(text)
    if timed:
        return hint, re.sub(r"^hook\s*:\s*", "", timed[2].strip(), flags=re.I), float(timed[1].replace(",", "."))
    return hint, text, None


@dataclass(frozen=True)
class HookInput:
    voice: str = ""
    card: str = ""
    template: str = ""
    bank: tuple[str, ...] = ()
    start: float | None = None
    script: str = ""


def resolve_hook(raw: str, start: float | None = None, script: str = "",
                 bank: tuple[str, ...] = ()) -> HookInput:
    text = raw.strip()
    if script:
        return HookInput(start=start, script=script)
    if text:
        title = re.match(r"^(?:tieude|tiêu đề)\s*:\s*(.+)$", text, re.I | re.S)
        if title:
            text = title[1].strip()
        if title or "||" in text or re.search(r"\{[^{}]+\}", _SLOT.sub("", text)):
            return HookInput(card=text, start=start)
        if _SLOT.search(text):
            return HookInput(template=text, start=start)
        return HookInput(voice=text, start=start)
    return HookInput(bank=bank, start=start)


def expand_product(text: str, product: str) -> str:
    if not _SLOT.search(text):
        return text
    if not product.strip() or _SLOT.search(product):
        raise ValueError("Chưa xác định được tên sản phẩm. Hãy thêm mô tả bằng sp: khi gửi video.")
    return _SLOT.sub(lambda _: product.strip(), text)


def bank_candidates(lines: list[str], recent: list[str]) -> tuple[str, ...]:
    # Keep the whole pool available when there is only one template.
    muted = set(recent[:min(3, max(0, len(lines) - 1))])
    return tuple(line for line in lines if line not in muted)


def selected_template(bank: tuple[str, ...], index: object) -> str:
    if isinstance(index, int) and not isinstance(index, bool) and 1 <= index <= len(bank):
        return bank[index - 1]
    return ""
