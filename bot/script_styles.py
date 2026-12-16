"""Public writing styles. Rewriting supplied narration is a separate editing operation."""

DEFAULT_STYLE = "review5"
SCRIPT_STYLE_NAMES = {DEFAULT_STYLE: "Review sản phẩm", "news": "Tin tức"}


def content_style(value: str | None) -> str:
    # Old non-sales presets must not acquire a shopping CTA.
    return "news" if value in ("news", "funny") else DEFAULT_STYLE


def analysis_style(value: str | None) -> str:
    return "rewrite" if value == "rewrite" else content_style(value)
