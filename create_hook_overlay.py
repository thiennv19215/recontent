#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Create 1080x1920 hook overlays (News Card layout & Banner layout)."""

from __future__ import annotations

import argparse
import json
import random
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont


ROOT = Path(__file__).resolve().parent
FONT_TITLE = ROOT / "assets" / "fonts" / "Anton-Regular.ttf"
FONT_BOLD = ROOT / "assets" / "fonts" / "BeVietnamPro-Bold.ttf"
TEMPLATES_DIR = ROOT / "assets" / "templates"
DEFAULT_TEMPLATE = "mau_1_xanh"
CARD_TOP = 1160
FADE_START_Y = 925
CARD_HEIGHT = 430
CARD_BOTTOM = CARD_TOP + CARD_HEIGHT
DEFAULT_MAP_BG = TEMPLATES_DIR / DEFAULT_TEMPLATE / "bg_overlay.png"


THEMES = {
    "green": {
        "bg_template": DEFAULT_MAP_BG,
        "accent_fill": (12, 168, 102, 255),
        "highlight_text": (6, 128, 76, 255),
        "text_color": (17, 17, 17, 255),
        "border_color": (15, 15, 15, 255),
    },
}


def font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def parse_highlight_tokens(text: str) -> list[tuple[str, bool]]:
    """Keep punctuation attached even when it follows a closing highlight brace."""
    tokens = []
    for match in re.finditer(r"\{([^{}]+)\}|[^{}\s]+", text):
        highlighted = match[1] is not None
        for word in (match[1] or match[0]).split():
            if tokens and re.fullmatch(r"[,.;:?!%…»”)\]]+", word):
                prev, color = tokens[-1]
                tokens[-1] = (prev + word, color)
            else:
                tokens.append((word, highlighted))
    return tokens


def _break_cost(left: tuple[str, bool], right: tuple[str, bool]) -> float:
    """Penalties are fractions of the squared available line width."""
    a, b = left[0].lower(), right[0].lower()
    if left[1] and right[1]:
        return 1.5
    if (a, b) in {("giữ", "nhiệt"), ("nắp", "bật"), ("một", "tay"), ("ngón", "cái"),
                  ("củ", "sạc"), ("dự", "phòng"), ("điện", "thoại"), ("thông", "minh")}:
        return 0.9
    if a[-1].isdigit() and b.rstrip(".,?!") in {"w", "ml", "mah", "cm", "mm", "kg", "l", "gb"}:
        return 1.5
    if a in {"và", "với", "của", "mà", "chỉ", "để", "cho", "khi", "không", "bằng", "một"}:
        return 0.35
    if left[1] != right[1] or a.endswith((",", ":", "!", "?")):
        return -0.055
    return 0.0


def wrap_tokens_balanced(draw, tokens, fnt, max_width):
    """Use the same word advances as drawing. Prefer intact phrases and even lines."""
    if not tokens:
        return []
    spaces = draw.textlength(" ", font=fnt)
    ends = [0.0]
    for word, _ in tokens:
        ends.append(ends[-1] + draw.textlength(word, font=fnt) + spaces)

    def width(i, j):
        return ends[j] - ends[i] - spaces

    n = len(tokens)
    # Minimum line count, including an oversized word to be handled by font fitting.
    k, start = 1, 0
    for i in range(1, n):
        if width(start, i + 1) > max_width:
            k += 1
            start = i
    if k == 1:
        return [tokens]
    target = width(0, n) / k
    states = {0: (0.0, [])}
    for row in range(k):
        following = {}
        for i, (score, lines) in states.items():
            for j in range(i + 1, n - (k - row - 1) + 1):
                w = width(i, j)
                if w > max_width and j > i + 1:
                    break
                cost = score + ((w - target) / max_width) ** 2
                if j < n:
                    cost += _break_cost(tokens[j - 1], tokens[j])
                if j == i + 1 and w < target * 0.7:
                    cost += 0.55
                if j not in following or cost < following[j][0]:
                    following[j] = cost, lines + [tokens[i:j]]
        states = following
    return states[n][1]


def resolve_template_config(template: str | None, theme: str) -> dict:
    """Load template config from assets/templates/<template>/config.json, or fallback to THEMES[theme]."""
    if template:
        tpl_dir = TEMPLATES_DIR / template
        cfg_path = tpl_dir / "config.json"
        if cfg_path.exists():
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            variants = data.get("bg_variants")
            if isinstance(variants, list) and variants:
                valid = [v for v in variants if isinstance(v, dict) and v.get("bg_overlay") and (tpl_dir / v["bg_overlay"]).exists()]
                if valid:
                    data = {**data, **random.choice(valid)}
            return {
                "bg_template": tpl_dir / data.get("bg_overlay", "bg_overlay.png"),
                "background_gradient": data.get("background_gradient"),
                "accent_fill": tuple(data.get("accent_fill", [12, 168, 102, 255])),
                "highlight_text": tuple(data.get("highlight_text", [6, 128, 76, 255])),
                "text_color": tuple(data.get("text_color", [17, 17, 17, 255])),
                "border_color": tuple(data.get("border_color", [15, 15, 15, 255])),
                "card_top": int(data.get("card_top", CARD_TOP)),
                "card_height": int(data.get("card_height", CARD_HEIGHT)),
                "card_left": int(data.get("card_left", 68)),
                "card_right": int(data.get("card_right", 1012)),
                "card_bottom_max": int(data.get("card_bottom_max", CARD_BOTTOM)),
                "text_align": str(data.get("text_align", "center_2tier")),
                "prebuilt_card": bool(data.get("prebuilt_card", False)),
                "font_file": str(data.get("font_file", "")).strip(),
                "title_font_file": str(data.get("title_font_file", "")).strip(),
                "title_size": int(data.get("title_size", 50)),
                "sub_size": int(data.get("sub_size", 34)),
                "title_max": int(data.get("title_max", data.get("title_size", 50))),
                "sub_max": int(data.get("sub_max", data.get("sub_size", 34))),
                "badge_text": str(data.get("badge_text", "")).strip(),
                "badge_bg": tuple(data.get("badge_bg", [253, 224, 71, 255])),
                "badge_text_color": tuple(data.get("badge_text_color", [15, 15, 15, 255])),
                "card_bg": tuple(data.get("card_bg", [255, 255, 255, 255])),
                "chibi_left": (tpl_dir / data["chibi_left"]) if data.get("chibi_left") else None,
                "chibi_right": (tpl_dir / data["chibi_right"]) if data.get("chibi_right") else None,
            }
    cfg = dict(THEMES[theme])
    cfg["card_top"] = CARD_TOP
    cfg["card_height"] = CARD_HEIGHT
    cfg["card_left"], cfg["card_right"], cfg["card_bottom_max"] = 68, 1012, CARD_BOTTOM
    cfg["text_align"] = "center_2tier"
    cfg["prebuilt_card"] = False
    cfg["font_file"] = ""
    cfg["title_font_file"] = ""
    cfg["title_size"] = 50
    cfg["sub_size"] = 34
    cfg["badge_text"] = ""
    cfg["badge_bg"] = (253, 224, 71, 255)
    cfg["badge_text_color"] = (15, 15, 15, 255)
    cfg["card_bg"] = (255, 255, 255, 255)
    cfg["chibi_left"] = None
    cfg["chibi_right"] = None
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


@dataclass
class _Row:
    fnt: ImageFont.FreeTypeFont
    # Offsets include spaces, so accented letters and punctuation share a baseline.
    words: list[tuple[float, str, bool]]
    bounds: tuple[int, int, int, int]
    gap: int
    title: bool

    @property
    def height(self):
        return self.bounds[3] - self.bounds[1]


def _measure_rows(draw, tokens, fnt, width, title=False):
    rows = []
    space = draw.textlength(" ", font=fnt)
    for line in wrap_tokens_balanced(draw, tokens, fnt, width - 4):
        x = 0.0
        words, boxes = [], []
        for word, highlight in line:
            words.append((x, word, highlight))
            boxes.append(draw.textbbox((round(x), 0), word, font=fnt))
            x += draw.textlength(word, font=fnt) + space
        bounds = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                  max(b[2] for b in boxes), max(b[3] for b in boxes))
        if bounds[2] - bounds[0] > width:
            return []
        gap = round(fnt.size * (0.14 if title else 0.22)) if rows else 0
        rows.append(_Row(fnt, words, bounds, gap, title))
    return rows


def _height(rows):
    return sum(row.height + row.gap for row in rows)


def _uniform_rows(draw, text, cfg, path, width, height):
    # Older Telegram drafts may carry two tiers and accent braces. Keep the words only.
    words = [(word, False) for word, _ in parse_highlight_tokens(text.replace("||", " ").upper())]
    if not words or len(words) > 120:
        raise ValueError("Thẻ cần một câu ngắn để hiển thị.")
    for size in range(cfg["title_size"], 25, -2):
        rows = _measure_rows(draw, words, font(path, size), width)
        if not rows or len(rows) > 4:
            continue
        # Equal baseline pitch even when a line contains stacked Vietnamese accents.
        pitch = round(size * 1.60)
        for prev, row in zip(rows, rows[1:]):
            row.gap = pitch + row.bounds[1] - prev.bounds[3]
        if _height(rows) <= height and all(row.gap >= 0 for row in rows):
            return rows
    raise ValueError("Thẻ quá dài. Hãy rút gọn thành một câu khoảng 12–18 từ.")


def _fit_card(draw, text, cfg, title_path, body_path, width, height):
    if cfg["text_align"] == "uniform_block":
        return _uniform_rows(draw, text, cfg, body_path, width, height)
    title, sub = split_card_tiers(text)
    compact = cfg["text_align"] == "compact_2line"
    two_tier = cfg["text_align"] == "center_2tier"
    single = cfg["text_align"] == "single_block"
    if compact:
        # Keep Kênh 1 concise: 1-2 lines max, single headline with optional {highlight}
        if sub and len(title.split()) <= 5 and len((title + " " + sub).split()) <= 12:
            title = f"{title} {sub}".strip()
        sub = ""
        heading = parse_highlight_tokens(title)
        detail = []
    elif single:
        title, sub = sub or title, ""
        heading = parse_highlight_tokens(title)
        detail = []
    elif not two_tier:
        title, sub = text, ""
        heading = parse_highlight_tokens(title)
        detail = []
    else:
        heading = parse_highlight_tokens(title.upper())
        detail = parse_highlight_tokens(sub)
    if not heading and not detail:
        raise ValueError("Thẻ hook chưa có nội dung.")
    if len(heading) + len(detail) > 120:
        raise ValueError("Nội dung thẻ quá dài. Hãy rút gọn tiêu đề và mô tả.")
    # Keep bottom-corner artwork clear while giving enough width for 2 clean lines.
    if single:
        width = max(width, 760)
    peak = cfg.get("title_max", cfg["title_size"])
    detail_peak = cfg.get("sub_max", cfg["sub_size"])
    best, best_score = None, float("-inf")
    sub_options = [([], 0)]
    if detail:
        sub_options = []
        for size in range(detail_peak, 21, -2):
            rows = _measure_rows(draw, detail, font(body_path, size), width)
            if rows and len(rows) <= 4:
                sub_options.append((rows, size))

    if not detail and two_tier:
        peak += 8
    for size in range(peak, 27, -2):
        if size + (1.25 * detail_peak if detail else 0) <= best_score:
            break
        main = _measure_rows(draw, heading, font(title_path, size), width, title=True)
        if heading and not main:
            continue
        if len(main) > (3 if (compact or detail) else 5):
            continue
        for sub_rows, sub_size in sub_options:
            if main and sub_rows and size < 1.32 * sub_size:
                continue
            gap = min(28, max(22, round(size * 0.34))) if main and sub_rows else 0
            if _height(main) + gap + _height(sub_rows) > height:
                continue
            # Grow short copy, but avoid adding a line just for a tiny size gain.
            score = size + 1.25 * sub_size - 8 * max(0, len(main) - 1)
            if compact or single:
                score -= 40 * max(0, len(main) - 2)
            score -= 6 * max(0, len(sub_rows) - 1)
            score -= 24 * max(0, len(main) - (2 if detail else 4))
            score -= 16 * max(0, len(sub_rows) - 2)
            if score > best_score:
                best_score = score
                best = (main, sub_rows, gap)
    if best is None:
        raise ValueError("Chữ vượt khung thẻ. Hãy rút ngắn nội dung hoặc tách từ quá dài.")
    main, sub_rows, gap = best
    if sub_rows:
        sub_rows[0].gap = gap
    return main + sub_rows


def _paint_corner_watermark(draw: ImageDraw.ImageDraw, badge_txt: str, font_path: Path) -> None:
    """Draw a subtle top-right channel watermark (music-player style) like the reference layout."""
    label = badge_txt.strip()
    if not label:
        return
    fnt = font(font_path, 22)
    text_str = f"♪  {label.upper()}"
    bb = draw.textbbox((0, 0), text_str, font=fnt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    right_x = 990
    top_y = 215
    tx = right_x - tw - bb[0]
    ty = top_y - bb[1]
    # Soft drop shadow for readability on bright video backgrounds
    draw.text((tx + 1, ty + 2), text_str, font=fnt, fill=(0, 0, 0, 145))
    draw.text((tx, ty), text_str, font=fnt, fill=(255, 255, 255, 225))
    # Subtle thin progress line + tiny player dots underneath
    line_y = top_y + th + 10
    line_x0 = right_x - max(tw, 130)
    draw.line((line_x0, line_y, right_x, line_y), fill=(0, 0, 0, 110), width=3)
    draw.line((line_x0, line_y, right_x, line_y), fill=(255, 255, 255, 195), width=2)
    dot_x = line_x0 + int((right_x - line_x0) * 0.62)
    draw.ellipse((dot_x - 3, line_y - 3, dot_x + 3, line_y + 3), fill=(255, 255, 255, 235))
    # Tiny pause bars centered under the line
    cx = (line_x0 + right_x) // 2
    py = line_y + 8
    draw.rectangle((cx - 5, py, cx - 2, py + 8), fill=(255, 255, 255, 200))
    draw.rectangle((cx + 2, py, cx + 5, py + 8), fill=(255, 255, 255, 200))


def _paint_card_text(draw, rows, cfg, left, right, top, bottom):
    y = top + (bottom - top - _height(rows)) // 2
    centered = cfg["text_align"] in {"center_2tier", "single_block", "uniform_block", "compact_2line"}
    for row in rows:
        y += row.gap
        x0, y0, x1, _ = row.bounds
        x = (left + right - x0 - x1) // 2 if centered else left - x0
        for offset, word, accent in row.words:
            color = cfg["highlight_text"] if accent else cfg["text_color"]
            draw.text((x + round(offset), y - y0), word, font=row.fnt, fill=color)
        y += row.height


def build_smoothstep_fade_band(width: int, fade_height: int) -> Image.Image:
    """Build a vertical linear alpha ramp (0 -> 255) of height `fade_height`."""
    if fade_height <= 0:
        return Image.new("L", (width, 1), 255)
    col = Image.new("L", (1, fade_height))
    ramp = [int(round(255.0 * row / fade_height)) for row in range(fade_height)]
    col.putdata(ramp)
    return col.resize((width, fade_height), Image.Resampling.NEAREST)


def make_card_overlay(
    output: Path,
    text: str,
    theme: str = "green",
    bg_path: Path | None = None,
    card_top: int | None = None,
    template: str | None = DEFAULT_TEMPLATE,
) -> None:
    """Create a 1080x1920 overlay using the selected channel's layout."""
    width, height = 1080, 1920
    cfg = resolve_template_config(template, theme)
    template_path = bg_path if bg_path is not None else cfg["bg_template"]
    top_y = card_top if card_top is not None else cfg["card_top"]

    if template_path.exists():
        image = Image.open(template_path).convert("RGBA").resize((width, height), Image.Resampling.LANCZOS)
    else:
        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))

    template_id = cfg.get("id", template)
    if template_id in {"mau_1_xanh", "mau_4_vang_kem"} and 140 <= top_y <= height:
        gradient = cfg.get("background_gradient") if template_id == "mau_1_xanh" else None
        if gradient:
            fade_start, fade_end = gradient["start_y"], gradient["end_y"]
            # Extend the template's green pixels over the transparent black rows.
            band = image.crop((0, gradient["color_source_y"], width, fade_end)).convert("RGB")
            band = band.filter(ImageFilter.GaussianBlur(36))
            image.paste(band.resize((width, fade_end - fade_start)), (0, fade_start))
        else:
            fade_end = top_y
            fade_start = top_y - min(top_y, CARD_TOP - FADE_START_Y)
        fade_height = fade_end - fade_start
        alpha = image.getchannel("A")
        alpha.paste(0, (0, 0, width, fade_start))
        alpha.paste(build_smoothstep_fade_band(width, fade_height), (0, fade_start))
        alpha.paste(255, (0, fade_end, width, height))
        image.putalpha(alpha)

    draw = ImageDraw.Draw(image)

    card_left, card_right = cfg["card_left"], cfg["card_right"]
    pad_x = 54
    max_text_width = (card_right - card_left) - pad_x * 2
    radius = 32
    shadow_dx, shadow_dy = 16, 18
    text_align = cfg.get("text_align", "center_2tier")

    # Fixed card geometry: never resize or shift the white card; auto-fit & vertically center text inside it
    fixed_card_h = int(cfg.get("card_height", CARD_HEIGHT))
    card_bottom = top_y + fixed_card_h
    prebuilt_card = bool(cfg.get("prebuilt_card", False))
    inner_top = top_y + (48 if prebuilt_card else 76)
    inner_bottom = card_bottom - (34 if prebuilt_card else 38)
    avail_h = inner_bottom - inner_top

    font_file_cfg = str(cfg.get("font_file", "")).strip()
    card_font_path = (ROOT / "assets" / "fonts" / font_file_cfg) if font_file_cfg else FONT_BOLD
    if not card_font_path.exists():
        card_font_path = FONT_BOLD
    title_font_cfg = str(cfg.get("title_font_file", "")).strip()
    title_font_path = (ROOT / "assets" / "fonts" / title_font_cfg) if title_font_cfg else card_font_path
    if not title_font_path.exists():
        title_font_path = card_font_path

    rows = _fit_card(draw, text, cfg, title_font_path, card_font_path, max_text_width, avail_h)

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
            fill=cfg.get("card_bg", (255, 255, 255, 255)),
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

    _paint_card_text(draw, rows, cfg, card_left + pad_x, card_right - pad_x, inner_top, inner_bottom)
    _paint_corner_watermark(draw, str(cfg.get("badge_text", "")).strip(), FONT_BOLD)

    for key in ("chibi_left", "chibi_right"):
        c_path = cfg.get(key)
        if c_path and Path(c_path).exists():
            chibi = Image.open(c_path).convert("RGBA")
            px_x = 0 if key == "chibi_left" else (width - chibi.width)
            px_y = max(0, height - chibi.height)
            image.alpha_composite(chibi, (px_x, px_y))

    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("-o", "--output", required=True)
    parser.add_argument("--template", default=DEFAULT_TEMPLATE, help="Tên thư mục mẫu trong assets/templates/ (mặc định: mau_1_xanh)")
    parser.add_argument("--theme", default="green")
    parser.add_argument(
        "--text",
        default="NHANG ĐẬU TÀN HOA {NỞ ĐỀU ĐẸP MẮT} || Châm lửa là tàn tự uốn thành bông hoa vàng rực",
        help="Nội dung thẻ; đặt cụm từ nhấn mạnh trong cặp ngoặc {như thế này}.",
    )
    parser.add_argument("--bg", type=Path, default=None, help="Đường dẫn ảnh nền overlay tùy chọn")
    parser.add_argument("--card-top", type=int, default=None, help="Vị trí Y mép trên của thẻ")
    args = parser.parse_args()
    make_card_overlay(Path(args.output), args.text, args.theme, args.bg, args.card_top, args.template)
