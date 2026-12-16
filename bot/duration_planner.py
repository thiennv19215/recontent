"""Timing shared by script planning and rendering. No I/O."""
from __future__ import annotations

import math

HOOK_SECONDS = 3.2
TRANSITION_SECONDS = 0.60
VIDEO_TEMPO = 1.30
TTS_WORDS_PER_SEC = 4.1


def hook_tempo(recorded_seconds: float, window: float) -> float:
    """The TTS recording already includes its requested rate."""
    if window <= 0.5:
        return 1.0
    return min(1.35, max(1.0, recorded_seconds / window))


def body_target(source_seconds: float, hook: float, transition: float) -> float:
    """Aim for 15s when possible. Keep short sources at their natural length."""
    available = max(0.0, source_seconds)
    return min(available, max(available / VIDEO_TEMPO, 15.0 - hook + transition))


def split_target(left: float, right: float, tempo: float = VIDEO_TEMPO) -> float:
    short, long = sorted((left, right))
    span = (short + long) / 2 if long <= 1.35 * short else short
    return min(short / 0.95, max(15.0, span / tempo))


def _plan_durations(durations: list[float], layout_mode: str = "single",
                    commentary_style: str = "review5", fast_cut: bool = True) -> dict:
    if layout_mode == "split_2":
        panels = durations[:2] if len(durations) > 1 else [durations[0] / 2] * 2
        est_total = split_target(*panels)
    else:
        available = max(0.0, sum(durations) - HOOK_SECONDS)
        est_total = HOOK_SECONDS + body_target(available, HOOK_SECONDS, TRANSITION_SECONDS) - TRANSITION_SECONDS
    est_total = min(30.0 if commentary_style == "review5" else 65.0, est_total)
    return _budget_for_total(est_total, commentary_style, fast_cut=fast_cut)


def _budget_for_total(est_total: float, commentary_style: str, fast_cut: bool = True) -> dict:
    body_sec = max(0.0, est_total - HOOK_SECONDS - 0.35)
    max_words = int(body_sec * TTS_WORDS_PER_SEC)
    if commentary_style == "review5":
        max_words = min(85, max_words)
    min_words = min(max_words, int(body_sec * 2.8))
    if fast_cut:
        n_segs_min = max(1, min(22, int(math.ceil(body_sec / 2.6)))) if body_sec > 0 else 1
        n_segs_max = min(30, max(n_segs_min + 1, int(body_sec / 1.7)))
    else:
        n_segs_min = max(1, min(12, int(body_sec / 4.5)))
        n_segs_max = min(20, max(n_segs_min + 1, int(body_sec / 2.5)))
    return {
        "target_total": est_total,
        "body_sec": body_sec,
        "min_words": min_words,
        "max_words": max_words,
        "n_segs_min": n_segs_min,
        "n_segs_max": n_segs_max,
    }
