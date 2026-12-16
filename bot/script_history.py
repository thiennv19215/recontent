"""Recent creative choices, isolated by Telegram user and channel."""
from __future__ import annotations

import hashlib
import json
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


def _pick_creative_brief(history: list[dict], commentary_style: str = "review5") -> dict:
    """Keep product scripts and unlabelled legacy endings out of news prompts."""
    relevant = [h for h in history if h.get("style") == commentary_style]

    def recent(key: str, limit: int) -> list[str]:
        excerpts = [str(h[key]).strip()[:160] for h in relevant if h.get(key)]
        return excerpts[-limit:]

    return {
        "recent_voices": recent("voice_text", 5),
        "recent_bodies": recent("body_start", 3),
        "recent_ctas": recent("cta_tail", 5),
    }
