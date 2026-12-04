#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Create 1080x1920 hook overlays (News Card layout & Banner layout)."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parent
FONT_TITLE = ROOT / "assets" / "fonts" / "Anton-Regular.ttf"
FONT_BOLD = ROOT / "assets" / "fonts" / "BeVietnamPro-Bold.ttf"
TEMPLATES_DIR = ROOT / "assets" / "templates"
DEFAULT_TEMPLATE = "mau_1_xanh"
DEFAULT_MAP_BG = TEMPLATES_DIR / DEFAULT_TEMPLATE / "bg_overlay.png"


THEMES = {
    "green": {
        "bg_template": DEFAULT_MAP_BG,
        "accent_fill": (12, 168, 102, 255),
        "highlight_text": (6, 128, 76, 255),
        "text_color": (17, 17, 17, 255),
        "border_color": (15, 15, 15, 255),
    },
    "red": {
        "bg_template": DEFAULT_MAP_BG,
        "accent_fill": (229, 37, 33, 255),
        "highlight_text": (205, 24, 24, 255),
        "text_color": (17, 17, 17, 255),
        "border_color": (15, 15, 15, 255),
    },
    "black": {
        "bg_template": DEFAULT_MAP_BG,
        "accent_fill": (42, 42, 47, 255),
        "highlight_text": (205, 24, 24, 255),
        "text_color": (17, 17, 17, 255),
        "border_color": (15, 15, 15, 255),
    },
}


def font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def parse_highlight_tokens(text: str) -> list[tuple[str, bool]]:
    """Split text into (word, is_highlighted) tokens. Words inside {...} are highlighted."""
    tokens: list[tuple[str, bool]] = []
    parts = re.split(r"(\{[^}]*\})", text.strip())
    for part in parts:
        if not part:
            continue
        is_hl = part.startswith("{") and part.endswith("}")
        clean = part[1:-1] if is_hl else part
        for word in clean.split():
            tokens.append((word, is_hl))
    return tokens


def wrap_tokens(
    draw: ImageDraw.ImageDraw,
    tokens: list[tuple[str, bool]],
    fnt: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[list[tuple[str, bool]]]:
    """Wrap (word, is_highlighted) tokens into lines fitting max_width."""
    lines: list[list[tuple[str, bool]]] = []
    current: list[tuple[str, bool]] = []

    for word, is_hl in tokens:
        candidate = current + [(word, is_hl)]
        candidate_str = " ".join(w for w, _ in candidate)
        box = draw.textbbox((0, 0), candidate_str, font=fnt)
        if box[2] - box[0] <= max_width or not current:
            current = candidate
        else:
            lines.append(current)
            current = [(word, is_hl)]

    if current:
        lines.append(current)
    return lines


def resolve_template_config(template: str | None, theme: str) -> dict:
    """Load template config from assets/templates/<template>/config.json, or fallback to THEMES[theme]."""
    if template:
        tpl_dir = TEMPLATES_DIR / template
        cfg_path = tpl_dir / "config.json"
        if cfg_path.exists():
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            return {
                "bg_template": tpl_dir / data.get("bg_overlay", "bg_overlay.png"),
                "accent_fill": tuple(data.get("accent_fill", [12, 168, 102, 255])),
                "highlight_text": tuple(data.get("highlight_text", [6, 128, 76, 255])),
                "text_color": tuple(data.get("text_color", [17, 17, 17, 255])),
                "border_color": tuple(data.get("border_color", [15, 15, 15, 255])),
                "card_top": int(data.get("card_top", 1040)),
                "card_left": int(data.get("card_left", 68)),
                "card_right": int(data.get("card_right", 1012)),
                "card_bottom_max": int(data.get("card_bottom_max", 1920)),
            }
    cfg = dict(THEMES[theme])
    cfg["card_top"] = 1040
    cfg["card_left"], cfg["card_right"], cfg["card_bottom_max"] = 68, 1012, 1920
    return cfg


def make_card_overlay(
    output: Path,
    text: str,
    theme: str = "green",
    bg_path: Path | None = None,
    card_top: int | None = None,
    template: str | None = DEFAULT_TEMPLATE,
) -> None:
    """Create 1080x1920 overlay with map gradient background and 3D-shadow white news card."""
    width, height = 1080, 1920
    cfg = resolve_template_config(template, theme)
    template_path = bg_path if bg_path is not None else cfg["bg_template"]
    top_y = card_top if card_top is not None else cfg["card_top"]

    if template_path.exists():
        image = Image.open(template_path).convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
    else:
        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    draw = ImageDraw.Draw(image)

    # Card width comes from the template so it can stay clear of TikTok's right-side buttons
    card_left, card_right = cfg["card_left"], cfg["card_right"]
    pad_x = 54
    max_text_width = (card_right - card_left) - pad_x * 2

    tokens = parse_highlight_tokens(text)
    font_size = 48
    fnt = font(FONT_BOLD, font_size)
    lines = wrap_tokens(draw, tokens, fnt, max_text_width)

    # Slightly tighten font if text wraps to 4+ lines so the card stays compact
    if len(lines) >= 4:
        font_size = 42
        fnt = font(FONT_BOLD, font_size)
        lines = wrap_tokens(draw, tokens, fnt, max_text_width)

    line_height = int(font_size * 1.38)
    line_count = len(lines) if lines else 4
    radius = 32
    shadow_dx, shadow_dy = 16, 18

    # Keep the card above TikTok's caption/username area: move it up if a long title would run too low
    card_h = 84 + line_count * line_height + 46
    if top_y + card_h + shadow_dy > cfg["card_bottom_max"]:
        top_y = max(900, cfg["card_bottom_max"] - card_h - shadow_dy)
    text_start_y = top_y + 84
    card_bottom = top_y + card_h

    # 1. Offset 3D accent shadow card behind the main white card
    draw.rounded_rectangle(
        (card_left + shadow_dx, top_y + shadow_dy, card_right + shadow_dx, card_bottom + shadow_dy),
        radius=radius,
        fill=cfg["accent_fill"],
        outline=cfg["border_color"],
        width=4,
    )

    # 2. Main white rounded card
    draw.rounded_rectangle(
        (card_left, top_y, card_right, card_bottom),
        radius=radius,
        fill=(255, 255, 255, 255),
        outline=cfg["border_color"],
        width=4,
    )

    # 3. Top-right accent bar inside the card
    bar_w, bar_h = 136, 16
    bar_right = card_right - 46
    bar_left = bar_right - bar_w
    bar_top = top_y + 28
    draw.rectangle(
        (bar_left, bar_top, bar_right, bar_top + bar_h),
        fill=cfg["accent_fill"],
        outline=cfg["border_color"],
        width=3,
    )

    # 4. Left-aligned bold text with inline highlight spans
    space_w = draw.textbbox((0, 0), " ", font=fnt)[2]
    for idx, line in enumerate(lines):
        x = card_left + pad_x
        y = text_start_y + idx * line_height
        for word, is_hl in line:
            color = cfg["highlight_text"] if is_hl else cfg["text_color"]
            draw.text((x, y), word, font=fnt, fill=color)
            word_w = draw.textbbox((0, 0), word, font=fnt)[2]
            x += word_w + space_w

    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)


def make_banner_overlay(output: Path, theme: str = "green", fade_height: int = 190) -> None:
    """Legacy lower-third gradient banner overlay."""
    width, height = 1080, 1920
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pixels = image.load()

    fade_start = 900
    solid_start = fade_start + max(40, fade_height)
    if theme == "black":
        start_rgb, end_rgb = (42, 42, 47), (18, 18, 22)
        title_stroke = (0, 0, 0, 255)
        divider_color = (220, 224, 230, 235)
    else:
        start_rgb, end_rgb = (27, 119, 65), (17, 84, 43)
        title_stroke = (8, 22, 14, 255)
        divider_color = (214, 245, 223, 230)

    for y in range(fade_start, height):
        ratio = min(1.0, max(0.0, (y - fade_start) / (solid_start - fade_start)))
        r = int(start_rgb[0] + (end_rgb[0] - start_rgb[0]) * ratio)
        g = int(start_rgb[1] + (end_rgb[1] - start_rgb[1]) * ratio)
        b = int(start_rgb[2] + (end_rgb[2] - start_rgb[2]) * ratio)
        alpha = int(255 * ratio)
        for x in range(width):
            pixels[x, y] = (r, g, b, alpha)

    draw = ImageDraw.Draw(image)
    title = font(FONT_TITLE, 72)
    desc = font(FONT_BOLD, 28)

    draw.text((64, 1260), "HÍ HỬNG LÈ LƯỠI", font=title, fill=(255, 255, 255, 255), stroke_width=3, stroke_fill=title_stroke)
    draw.text((64, 1350), "CÁI KẾT KHÓC THÉT", font=title, fill=(255, 238, 88, 255), stroke_width=3, stroke_fill=title_stroke)
    draw.rounded_rectangle((64, 1455, 1016, 1459), radius=2, fill=divider_color)
    draw.text((64, 1495), "Vừa trêu mẹ xong, cô bé nhận ra", font=desc, fill=(244, 250, 246, 255))
    draw.text((64, 1540), "mình bị bỏ lại và khóc thét vì bất ngờ!", font=desc, fill=(244, 250, 246, 255))

    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--template", default=DEFAULT_TEMPLATE, help="Tên thư mục mẫu trong assets/templates/ (mặc định: mau_1_xanh)")
    parser.add_argument("--layout", choices=("card", "banner"), default="card")
    parser.add_argument("--theme", choices=("green", "red", "black"), default="green")
    parser.add_argument(
        "--text",
        default="Công ty may Trung Quốc {bất ngờ đóng cửa trước Tết,} công nhân Việt Nam vẫn chưa nhận được lương",
        help="Nội dung thẻ tin tức; đặt cụm từ nhấn mạnh trong cặp ngoặc {như thế này}.",
    )
    parser.add_argument("--bg", type=Path, default=None, help="Đường dẫn ảnh nền overlay tùy chọn")
    parser.add_argument("--card-top", type=int, default=None, help="Vị trí Y mép trên của thẻ trắng")
    parser.add_argument("--fade-height", type=int, default=190, help="Chiều cao vùng chuyển mờ (layout banner)")
    args = parser.parse_args()

    if args.layout == "card":
        make_card_overlay(Path(args.output), args.text, args.theme, args.bg, args.card_top, args.template)
    else:
        make_banner_overlay(Path(args.output), args.theme, args.fade_height)
