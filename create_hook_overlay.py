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


def wrap_tokens_balanced(
    draw: ImageDraw.ImageDraw,
    tokens: list[tuple[str, bool]],
    fnt: ImageFont.FreeTypeFont,
    max_width: int,
) -> list[list[tuple[str, bool]]]:
    """Wrap tokens into the minimum number of lines while balancing line widths evenly."""
    greedy = wrap_tokens(draw, tokens, fnt, max_width)
    k = len(greedy)
    n = len(tokens)
    if k <= 1 or n <= 2:
        return greedy

    # Precompute pixel width of every candidate span tokens[i:j]
    def span_width(i: int, j: int) -> float:
        return draw.textlength(" ".join(w for w, _ in tokens[i:j]), font=fnt)

    widths: dict[tuple[int, int], float] = {}
    for i in range(n):
        for j in range(i + 1, n + 1):
            w = span_width(i, j)
            if w <= max_width or j == i + 1:
                widths[(i, j)] = w
            else:
                break

    total_w = span_width(0, n)
    target_w = total_w / k

    # DP over (line_idx, start_token_idx) minimizing sum of squared deviations from target_w
    INF = float("inf")
    dp = [[INF] * (n + 1) for _ in range(k + 1)]
    nxt = [[-1] * (n + 1) for _ in range(k + 1)]
    dp[k][n] = 0.0

    for line_idx in range(k - 1, -1, -1):
        for i in range(n):
            best_cost = INF
            best_j = -1
            for j in range(i + 1, n + 1):
                w = widths.get((i, j))
                if w is None:
                    break
                if dp[line_idx + 1][j] == INF:
                    continue
                diff = w - target_w
                # Slightly penalize a very short last line (widow/orphan)
                penalty = diff * diff + (target_w * 0.35) ** 2 if (line_idx == k - 1 and w < target_w * 0.65) else diff * diff
                cost = penalty + dp[line_idx + 1][j]
                if cost < best_cost:
                    best_cost = cost
                    best_j = j
            dp[line_idx][i] = best_cost
            nxt[line_idx][i] = best_j

    if dp[0][0] == INF:
        return greedy

    balanced: list[list[tuple[str, bool]]] = []
    pos = 0
    for line_idx in range(k):
        j = nxt[line_idx][pos]
        if j == -1:
            return greedy
        balanced.append(tokens[pos:j])
        pos = j
    return balanced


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
                "card_top": int(data.get("card_top", 1310)),
                "card_height": int(data.get("card_height", 380)),
                "card_left": int(data.get("card_left", 68)),
                "card_right": int(data.get("card_right", 1012)),
                "card_bottom_max": int(data.get("card_bottom_max", 1730)),
                "text_align": str(data.get("text_align", "center_2tier")),
                "prebuilt_card": bool(data.get("prebuilt_card", False)),
                "font_file": str(data.get("font_file", "")).strip(),
                "title_font_file": str(data.get("title_font_file", "")).strip(),
                "title_size": int(data.get("title_size", 50)),
                "sub_size": int(data.get("sub_size", 34)),
                "badge_text": str(data.get("badge_text", "")).strip(),
                "badge_bg": tuple(data.get("badge_bg", [253, 224, 71, 255])),
                "badge_text_color": tuple(data.get("badge_text_color", [15, 15, 15, 255])),
            }
    cfg = dict(THEMES[theme])
    cfg["card_top"] = 1310
    cfg["card_height"] = 380
    cfg["card_left"], cfg["card_right"], cfg["card_bottom_max"] = 68, 1012, 1730
    cfg["text_align"] = "center_2tier"
    cfg["prebuilt_card"] = False
    cfg["font_file"] = ""
    cfg["title_font_file"] = ""
    cfg["title_size"] = 50
    cfg["sub_size"] = 34
    cfg["badge_text"] = ""
    cfg["badge_bg"] = (253, 224, 71, 255)
    cfg["badge_text_color"] = (15, 15, 15, 255)
    return cfg


def split_card_tiers(text: str) -> tuple[str, str]:
    """Split hook text into (title, subtitle) using '||' or newline."""
    raw = text.strip()
    if "||" in raw:
        title, sub = raw.split("||", 1)
        return title.strip(), sub.strip()
    if "\n" in raw:
        parts = [p.strip() for p in raw.splitlines() if p.strip()]
        if len(parts) >= 2:
            return parts[0], " ".join(parts[1:])
    return raw, ""


def _draw_token_line(
    draw: ImageDraw.ImageDraw,
    line: list[tuple[str, bool]],
    fnt: ImageFont.FreeTypeFont,
    y: int,
    x_left: int,
    x_right: int,
    align: str,
    default_color: tuple[int, int, int, int],
    highlight_color: tuple[int, int, int, int],
) -> None:
    space_w = draw.textlength(" ", font=fnt)
    word_widths = [draw.textlength(w, font=fnt) for w, _ in line]
    line_w = sum(word_widths) + space_w * max(0, len(line) - 1)
    if align == "center":
        x = x_left + max(0.0, ((x_right - x_left) - line_w) / 2.0)
    else:
        x = float(x_left)
    for (word, is_hl), ww in zip(line, word_widths):
        color = highlight_color if is_hl else default_color
        draw.text((x, y), word, font=fnt, fill=color)
        x += ww + space_w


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

    card_left, card_right = cfg["card_left"], cfg["card_right"]
    pad_x = 54
    max_text_width = (card_right - card_left) - pad_x * 2
    radius = 32
    shadow_dx, shadow_dy = 16, 18
    text_align = cfg.get("text_align", "center_2tier")

    # Fixed card geometry: never resize or shift the white card; auto-fit & vertically center text inside it
    fixed_card_h = int(cfg.get("card_height", 380))
    card_bottom = top_y + fixed_card_h
    prebuilt_card = bool(cfg.get("prebuilt_card", False))
    inner_top = top_y + (34 if prebuilt_card else 62)   # below top-right accent bar unless card is prebuilt
    inner_bottom = card_bottom - 34
    avail_h = max(140, inner_bottom - inner_top)

    font_file_cfg = str(cfg.get("font_file", "")).strip()
    card_font_path = (ROOT / "assets" / "fonts" / font_file_cfg) if font_file_cfg else FONT_BOLD
    if not card_font_path.exists():
        card_font_path = FONT_BOLD
    title_font_cfg = str(cfg.get("title_font_file", "")).strip()
    title_font_path = (ROOT / "assets" / "fonts" / title_font_cfg) if title_font_cfg else card_font_path
    if not title_font_path.exists():
        title_font_path = card_font_path

    if text_align == "center_2tier":
        title_raw, sub_raw = split_card_tiers(text)
        title_tokens = [(w.upper(), hl) for w, hl in parse_highlight_tokens(title_raw)]
        has_title_hl = any(hl for _, hl in title_tokens)
        # If title has explicit {...}, highlight those words; otherwise render the whole uppercase title in accent green
        title_default_color = cfg["text_color"] if has_title_hl else cfg["highlight_text"]
        sub_tokens = parse_highlight_tokens(sub_raw) if sub_raw else []

        # Auto-fit typography inside the fixed card height while keeping balanced line wraps
        title_size = int(cfg.get("title_size", 50))
        sub_size = int(cfg.get("sub_size", 34))
        tier_gap = 20 if sub_tokens else 0
        for _ in range(12):
            title_fnt = font(title_font_path, title_size)
            title_lines = wrap_tokens_balanced(draw, title_tokens, title_fnt, max_text_width)
            title_lh = int(title_size * 1.36)
            sub_fnt = font(card_font_path, sub_size)
            sub_lines = wrap_tokens_balanced(draw, sub_tokens, sub_fnt, max_text_width) if sub_tokens else []
            sub_lh = int(sub_size * 1.36)
            content_h = len(title_lines) * title_lh + (tier_gap if sub_lines else 0) + len(sub_lines) * sub_lh
            # Also shrink slightly if title spills to 3+ lines while still large
            if content_h <= avail_h and not (len(title_lines) >= 3 and title_size > 44):
                break
            if title_size <= 32 and sub_size <= 22:
                break
            title_size = max(32, int(round(title_size * 0.92)))
            sub_size = max(22, int(round(sub_size * 0.92)))
            tier_gap = max(12, int(round(tier_gap * 0.92))) if sub_tokens else 0

        text_block_top = inner_top + max(0, (avail_h - content_h) // 2)
    elif text_align == "single_block":
        # Unified big chunky display block (like @Shin Review): uses natural Tier 2 sentence (or Tier 1 if no Tier 2)
        title_raw, sub_raw = split_card_tiers(text)
        block_raw = sub_raw.strip() if sub_raw.strip() else title_raw.strip()
        tokens = parse_highlight_tokens(block_raw)
        font_size = int(cfg.get("title_size", 56))
        for _ in range(12):
            fnt = font(card_font_path, font_size)
            lines = wrap_tokens_balanced(draw, tokens, fnt, max_text_width)
            line_height = int(font_size * 1.32)
            content_h = max(1, len(lines)) * line_height
            if content_h <= avail_h and len(lines) <= 4:
                break
            if font_size <= 34:
                break
            font_size = max(34, int(round(font_size * 0.92)))
        text_start_y = inner_top + max(0, (avail_h - content_h) // 2)
    elif text_align == "news_direct":
        # Direct broadcast news style on background (no white card): yellow badge + left-aligned ALL-CAPS white/yellow Anton block
        title_raw, sub_raw = split_card_tiers(text)
        combined = f"{title_raw}, {sub_raw}" if (title_raw and sub_raw) else (title_raw or sub_raw)
        raw_tokens = parse_highlight_tokens(combined)
        has_hl = any(hl for _, hl in raw_tokens)
        tokens = [
            (w.upper(), hl if has_hl else (idx_t < 2))
            for idx_t, (w, hl) in enumerate(raw_tokens)
        ]
        direct_max_w = (card_right - card_left) - 16
        font_size = int(cfg.get("title_size", 58))
        for _ in range(12):
            fnt = font(title_font_path, font_size)
            lines = wrap_tokens(draw, tokens, fnt, direct_max_w)
            line_height = int(font_size * 1.25)
            content_h = max(1, len(lines)) * line_height
            if content_h <= (fixed_card_h - 60) and len(lines) <= 4:
                break
            if font_size <= 38:
                break
            font_size = max(38, int(round(font_size * 0.92)))
        text_start_y = top_y + (76 if cfg.get("badge_text") else 10)
    else:
        tokens = parse_highlight_tokens(text)
        font_size = 48
        for _ in range(10):
            fnt = font(card_font_path, font_size)
            lines = wrap_tokens(draw, tokens, fnt, max_text_width)
            line_height = int(font_size * 1.36)
            content_h = max(1, len(lines)) * line_height
            if content_h <= avail_h or font_size <= 28:
                break
            font_size = max(28, int(round(font_size * 0.92)))
        text_start_y = inner_top + max(0, (avail_h - content_h) // 2)

    if not prebuilt_card and text_align != "news_direct":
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

        # 3. Top header row inside the white card: exact horizontal symmetry & vertical centerline alignment
        header_cy = top_y + 38
        bar_w, bar_h = 136, 16
        bar_right = card_right - 44
        bar_left = bar_right - bar_w
        bar_top = header_cy - bar_h // 2
        draw.rounded_rectangle(
            (bar_left, bar_top, bar_right, bar_top + bar_h),
            radius=6,
            fill=cfg["accent_fill"],
            outline=cfg["border_color"],
            width=3,
        )
        badge_txt = str(cfg.get("badge_text", "")).strip()
        if badge_txt:
            bfnt = font(title_font_path, 26)
            bb = draw.textbbox((0, 0), badge_txt, font=bfnt)
            tw_b, th_b = bb[2] - bb[0], bb[3] - bb[1]
            bw = tw_b + 30
            bh = 40
            bx = card_left + 44
            by = header_cy - bh // 2
            draw.rounded_rectangle(
                (bx, by, bx + bw, by + bh),
                radius=10,
                fill=cfg["badge_bg"],
                outline=cfg["border_color"],
                width=2,
            )
            tx = bx + (bw - tw_b) // 2 - bb[0]
            ty = by + (bh - th_b) // 2 - bb[1]
            draw.text((tx, ty), badge_txt, font=bfnt, fill=cfg["badge_text_color"])

    # 4. Draw text inside the card
    x_text_left = card_left + pad_x
    x_text_right = card_right - pad_x
    if text_align == "center_2tier":
        cur_y = text_block_top
        for line in title_lines:
            _draw_token_line(
                draw, line, title_fnt, cur_y, x_text_left, x_text_right,
                align="center", default_color=title_default_color, highlight_color=cfg["highlight_text"],
            )
            cur_y += title_lh
        if sub_lines:
            cur_y += tier_gap
            for line in sub_lines:
                _draw_token_line(
                    draw, line, sub_fnt, cur_y, x_text_left, x_text_right,
                    align="center", default_color=cfg["text_color"], highlight_color=cfg["highlight_text"],
                )
                cur_y += sub_lh
    elif text_align == "news_direct":
        # Left-aligned yellow badge + bold ALL-CAPS white/yellow text with subtle dark drop-shadow directly on green map
        bx = card_left
        badge_txt = str(cfg.get("badge_text", "")).strip()
        if badge_txt:
            bfnt = font(title_font_path, 38)
            bw = int(draw.textlength(badge_txt, font=bfnt)) + 28
            bh = 56
            draw.rectangle((bx, top_y, bx + bw, top_y + bh), fill=cfg["badge_bg"])
            draw.text((bx + 14, top_y + 4), badge_txt, font=bfnt, fill=cfg["badge_text_color"])
        for idx, line in enumerate(lines):
            ly = text_start_y + idx * line_height
            _draw_token_line(
                draw, line, fnt, ly + 4, bx + 3, card_right + 3,
                align="left", default_color=(5, 40, 20, 175), highlight_color=(5, 40, 20, 175),
            )
            _draw_token_line(
                draw, line, fnt, ly, bx, card_right,
                align="left", default_color=cfg["text_color"], highlight_color=cfg["highlight_text"],
            )
    else:
        align_mode = "center" if text_align == "single_block" else "left"
        for idx, line in enumerate(lines):
            _draw_token_line(
                draw, line, fnt, text_start_y + idx * line_height, x_text_left, x_text_right,
                align=align_mode, default_color=cfg["text_color"], highlight_color=cfg["highlight_text"],
            )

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
