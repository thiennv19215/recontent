#!/usr/bin/env python3
"""
Auto Hook Video Editor (Chuẩn Hook 3.2s Vàng & Mẫu 1 Màu Xanh)
- Đọc video từ input_videos/ (tự động ghép nếu có nhiều clip)
- Tạo lớp phủ Mẫu 1 Màu Xanh (create_hook_overlay.py --template mau_1_xanh)
- Tạo giọng đọc AI Nam Bản Tin (tts_service.py --voice the_anh_28)
- Render FFmpeg 1 bước: Hook 3.2s tắt tiếng gốc + Video chính sạch 100% + Lách Content ID
- Hỗ trợ cắt đoạn thừa đầu/cuối (--main-start / --main-end)
- Xuất ra output_videos/<YYYY-MM-DD>/<tên_video>/ kèm thumbnail.jpg tại 1.8s
"""

from __future__ import annotations

import argparse
import json
import math
import random
import re
import subprocess
import sys
import tempfile
import unicodedata
from datetime import datetime
from pathlib import Path

from bot.duration_planner import HOOK_SECONDS, TRANSITION_SECONDS, body_target, hook_tempo
from create_hook_overlay import CARD_TOP, DEFAULT_TEMPLATE, make_card_overlay
from tts_service import generate_speech

if sys.platform == "win32":
    import io
    if hasattr(sys.stdout, "buffer"):
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "buffer"):
        sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent
COMMERCIAL_MUSIC_PATH = ROOT / "assets" / "music" / "commercial_upbeat.mp3"
LOFI_PATH = COMMERCIAL_MUSIC_PATH if COMMERCIAL_MUSIC_PATH.exists() else (ROOT / "assets" / "music" / "lofi_chill.mp3")


def _pick_bg_music() -> Path:
    """Pick a random MP3 from assets/music/ when available."""
    music_dir = ROOT / "assets" / "music"
    pool = sorted(music_dir.glob("*.mp3")) if music_dir.exists() else []
    return random.choice(pool) if pool else LOFI_PATH
VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}


def slugify(text: str) -> str:
    """Convert Vietnamese text into a clean ASCII folder/file slug."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("utf-8")
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    text = re.sub(r"[-\s]+", "_", text)
    return text or "video_output"


def strip_highlight_braces(text: str) -> str:
    """Remove {...} highlight markers so TTS reads clean natural Vietnamese."""
    return re.sub(r"[{}]", "", text).strip()


def run_cmd(cmd: list[str]) -> tuple[bool, str]:
    """Run a subprocess command safely without shell injection."""
    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode != 0:
        print(f"[ERROR] Command failed: {' '.join(cmd)}\n{result.stderr}", file=sys.stderr)
        return False, result.stderr
    return True, result.stdout


def _run_ffmpeg_with_progress(cmd: list[str], total_dur: float) -> bool:
    """Run ffmpeg with `-progress pipe:1` and emit `[PROGRESS]` lines every >= 5%."""
    prog_cmd = [cmd[0], "-loglevel", "error", "-progress", "pipe:1", "-nostats"] + cmd[1:]
    proc = subprocess.Popen(
        prog_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    last_pct = -5
    err_lines: list[str] = []
    if proc.stdout:
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
                val = line.split("=", 1)[1].strip()
                if val.isdigit() and total_dur > 0.1:
                    cur_s = int(val) / 1_000_000.0
                    pct = max(0, min(99, int(round((cur_s / total_dur) * 100))))
                    if pct >= last_pct + 5:
                        last_pct = pct
                        print(f"[PROGRESS] {pct}% ({cur_s:.1f}s / {total_dur:.1f}s)", flush=True)
            elif line == "progress=end":
                print(f"[PROGRESS] 100% ({total_dur:.1f}s / {total_dur:.1f}s)", flush=True)
            elif line and "=" not in line:
                err_lines.append(line)
    rc = proc.wait()
    if rc != 0:
        print(f"[ERROR] Command failed: {' '.join(cmd)}\n" + "\n".join(err_lines[-20:]), file=sys.stderr)
        return False
    return True


def probe_media(file_path: Path) -> dict | None:
    """Probe video/audio metadata via ffprobe."""
    ok, out = run_cmd([
        "ffprobe", "-v", "quiet", "-print_format", "json",
        "-show_streams", "-show_format", str(file_path),
    ])
    if not ok or not out:
        return None
    data = json.loads(out)
    v_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    duration = float(data.get("format", {}).get("duration", 0))
    return {
        "width": int(v_stream.get("width", 1080)) if v_stream else 0,
        "height": int(v_stream.get("height", 1920)) if v_stream else 0,
        "duration": duration,
        "has_audio": a_stream is not None,
    }


def detect_scene_changes(video_path: Path, threshold: float = 0.22) -> list[float]:
    """Detect real visual scene cuts in the source video using FFmpeg scene-change score."""
    cmd = [
        "ffmpeg", "-hide_banner", "-i", str(video_path),
        "-vf", f"select='gt(scene,{threshold:.2f})',showinfo",
        "-f", "null", "-",
    ]
    try:
        res = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=25,
        )
    except Exception:
        return []
    cuts: list[float] = []
    for m in re.finditer(r"pts_time:(\d+(?:\.\d+)?)", res.stderr or ""):
        t = float(m.group(1))
        if t > 0.4 and (not cuts or t - cuts[-1] >= 0.6):
            cuts.append(round(t, 2))
    return cuts


def collect_clips(input_path: Path) -> list[Path]:
    """Collect and sort video clips from a file or directory."""
    if input_path.is_file():
        return [input_path] if input_path.suffix.lower() in VIDEO_EXTS else []
    if not input_path.is_dir():
        return []
    clips = [p for p in input_path.rglob("*") if p.is_file() and p.suffix.lower() in VIDEO_EXTS]
    clips.sort(key=lambda f: f.name.lower())
    return clips


def concatenate_clips(clips: list[Path], out_path: Path) -> Path:
    """Normalize and concatenate multiple input clips into 1080x1920 30fps."""
    if len(clips) == 1:
        return clips[0]

    cmd = ["ffmpeg", "-y"]
    filter_parts = []
    for i, clip in enumerate(clips):
        cmd.extend(["-i", str(clip)])
        info = probe_media(clip)
        filter_parts.append(
            f"[{i}:v]setpts=PTS-STARTPTS,scale=1080:1920:force_original_aspect_ratio=increase,"
            f"crop=1080:1920,setsar=1,fps=30,format=yuv420p[v{i}];"
        )
        if info and info["has_audio"]:
            filter_parts.append(f"[{i}:a]aformat=sample_rates=44100:channel_layouts=stereo[a{i}];")
        else:
            dur = info["duration"] if info and info["duration"] > 0 else 5.0
            filter_parts.append(f"anullsrc=channel_layout=stereo:sample_rate=44100,atrim=0:{dur:.3f}[a{i}];")

    v_tags = "".join(f"[v{i}]" for i in range(len(clips)))
    a_tags = "".join(f"[a{i}]" for i in range(len(clips)))
    filter_parts.append(f"{v_tags}concat=n={len(clips)}:v=1:a=0[outv];")
    filter_parts.append(f"{a_tags}concat=n={len(clips)}:v=0:a=1[outa]")

    cmd.extend([
        "-filter_complex", "".join(filter_parts),
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-c:a", "aac", "-b:a", "192k", str(out_path),
    ])
    ok, _ = run_cmd(cmd)
    if not ok or not out_path.exists():
        raise RuntimeError("Không thể ghép các clip đầu vào.")
    return out_path


COLOR_PRESETS = {
    "natural_warm": (
        "eq=contrast=1.04:brightness=0.032:saturation=0.72:gamma=1.02,"
        "colorbalance=rs=-0.025:gs=0.004:bs=0.028:rm=-0.018:gm=0.002:bm=0.020"
    ),
    "dark_matte": (
        "eq=contrast=1.08:brightness=-0.03:saturation=0.92:gamma=0.94,"
        "colorbalance=rs=-0.02:gs=-0.02:bs=0.01:rm=-0.02:gm=-0.02:bm=0.01,"
        "drawbox=x=0:y=0:w=iw:h=ih:color=#0B0E14@0.05:t=fill"
    ),
}


BODY_CUT_MIN_SHOT_SECONDS = 1.2
MAX_BODY_CUTS = 14
HOOK_TRANSITION_DURATION = TRANSITION_SECONDS
BODY_TRANSITION_DURATION = 0.0


def select_smooth_cut_points(
    cut_points: list[float],
    start: float,
    end: float,
    min_shot_seconds: float = BODY_CUT_MIN_SHOT_SECONDS,
    max_cuts: int = MAX_BODY_CUTS,
) -> list[float]:
    """Keep body shots long enough to feel deliberate and avoid rapid-fire cuts."""
    start = float(start)
    end = float(end)
    min_shot_seconds = float(min_shot_seconds)
    duration = end - start
    if min_shot_seconds <= 0 or duration < 2 * min_shot_seconds:
        return []

    duration_limit = max(0, int(duration / min_shot_seconds) - 1)
    cut_limit = min(max(0, int(max_cuts)), duration_limit)
    if cut_limit == 0:
        return []

    selected: list[float] = []
    last = start
    for raw in sorted(cut_points):
        try:
            cut = float(raw)
        except (TypeError, ValueError):
            continue
        if cut >= last + min_shot_seconds and cut <= end - min_shot_seconds:
            selected.append(round(cut, 2))
            last = cut
            if len(selected) >= cut_limit:
                break
    return selected


def build_body_xfade_timeline(
    segment_durations: list[float],
    transition_seconds: float = BODY_TRANSITION_DURATION,
) -> tuple[list[float], float, float]:
    """Build ordered FFmpeg xfade offsets and report the resulting body duration."""
    durations = [max(0.0, float(d)) for d in segment_durations]
    if not durations:
        return [], 0.0, 0.0
    if len(durations) == 1:
        return [], durations[0], 0.0

    fade = min(max(0.0, float(transition_seconds)), min(durations) / 2.0)
    if fade <= 0.0:
        return [], sum(durations), 0.0

    offsets: list[float] = []
    elapsed = durations[0]
    for duration in durations[1:]:
        offsets.append(round(elapsed - fade, 3))
        elapsed += duration - fade
    return offsets, round(elapsed, 3), round(fade, 3)


def _flip_filter(flip_mode: str, is_hook: bool = False) -> str:
    """Return horizontal flip filter segment without altering story/audio order."""
    if flip_mode == "hflip":
        return "hflip,"
    if flip_mode == "split_flip":
        return "hflip," if is_hook else "hflip=enable='gte(mod(t,8),4)',"
    return ""


def render_clean_reup_video(
    src_video: Path,
    output_mp4: Path,
    main_start: float = 0.0,
    main_end: float = 0.0,
    use_lofi: bool = False,
    color_preset: str = "natural_warm",
    commentary_mp3: Path | None = None,
    commentary_orig_vol: float = 0.18,
    mute_original: bool = False,
    flip_mode: str = "off",
) -> bool:
    """Render full video with color grading & anti-detection (optional full-length commentary)."""
    info = probe_media(src_video)
    if not info or info["duration"] <= 0:
        raise RuntimeError(f"Không đọc được thông tin video: {src_video}")

    src_dur = info["duration"]
    main_start = max(0.0, min(main_start, max(0.0, src_dur - 0.5)))
    effective_end = min(src_dur, main_end) if (main_end > main_start + 0.5) else src_dur
    main_src_dur = max(0.5, effective_end - main_start)

    v_tempo = 1.04
    c_dur = 0.0
    if commentary_mp3 and commentary_mp3.exists():
        c_info = probe_media(commentary_mp3)
        c_dur = c_info["duration"] if c_info else 0.0
        if c_dur > (main_src_dur / 1.04):
            # Sync video tempo to fit user's voice naturally at 1.0x speed
            v_tempo = max(0.60, main_src_dur / c_dur)

    total_out_dur = main_src_dur / v_tempo

    color_filter = COLOR_PRESETS.get(color_preset, COLOR_PRESETS["natural_warm"])
    if flip_mode == "random":
        flip_mode = random.choice(["off", "hflip", "split_flip"])
        print(f"  [RANDOM] Đổi góc quay: {flip_mode}", flush=True)
    flip_f = _flip_filter(flip_mode, is_hook=False)
    visual_grade = (
        "scale=1134:2016:force_original_aspect_ratio=increase:flags=lanczos,crop=1134:2016,"
        f"crop=1080:1920:x='27+24*sin(t*0.8)':y='48+38*cos(t*0.6)',{flip_f}"
        f"{color_filter},"
        "unsharp=lx=3:ly=3:la=0.50,vignette=PI/12"
    )

    cmd = ["ffmpeg", "-y", "-ss", f"{main_start:.3f}", "-t", f"{main_src_dur:.3f}", "-i", str(src_video)]
    next_idx = 1
    lofi_idx = None
    comm_idx = None
    bg_music_path = _pick_bg_music()
    if use_lofi and bg_music_path.exists():
        cmd.extend(["-stream_loop", "-1", "-i", str(bg_music_path)])
        lofi_idx = next_idx
        next_idx += 1
    if commentary_mp3 and commentary_mp3.exists():
        cmd.extend(["-i", str(commentary_mp3)])
        comm_idx = next_idx
        next_idx += 1

    orig_vol = 0.0 if mute_original else (commentary_orig_vol if comm_idx is not None else 1.0)
    filters = [f"[0:v]setpts=(PTS-STARTPTS)/{v_tempo:.4f},fps=30,{visual_grade},noise=alls=4:allf=t+u,setsar=1,format=yuv420p[vout];"]
    if info["has_audio"]:
        rb_tempo = max(0.5, min(2.0, v_tempo))
        filters.append(f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,rubberband=pitch=1.045:tempo={rb_tempo:.4f},volume={orig_vol:.2f}[aorig];")
    else:
        filters.append(f"anullsrc=channel_layout=stereo:sample_rate=44100,atrim=0:{total_out_dur:.3f}[aorig];")

    mix_tags = ["[aorig]"]
    if lofi_idx is not None:
        lofi_vol = 0.20
        filters.append(f"[{lofi_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={lofi_vol:.2f}[alofi];")
        mix_tags.append("[alofi]")
    if comm_idx is not None:
        c_tempo = min(1.28, c_dur / total_out_dur) if (c_dur > total_out_dur + 0.2 and total_out_dur > 1.0) else 1.0
        c_tf = f"atempo={c_tempo:.3f}," if c_tempo > 1.01 else ""
        filters.append(f"[{comm_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,{c_tf}volume=1.35,apad[acomm];")
        mix_tags.append("[acomm]")

    if len(mix_tags) > 1:
        filters.append(f"{''.join(mix_tags)}amix=inputs={len(mix_tags)}:duration=first:dropout_transition=0.5:normalize=0,alimiter=limit=0.92:level=disabled[aout]")
    else:
        filters.append("[aorig]acopy[aout]")

    cmd.extend([
        "-threads", "2",
        "-filter_complex", "".join(filters),
        "-map", "[vout]", "-map", "[aout]",
        "-t", f"{total_out_dur:.3f}",
        "-map_metadata", "-1", "-map_chapters", "-1",
        "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
        "-c:v", "libx264", "-crf", "21", "-preset", "veryfast",
        "-maxrate", "6000k", "-bufsize", "12000k",
        "-c:a", "aac", "-b:a", "192k",
        str(output_mp4),
    ])
    print(f"[*] Rendering clean reup {output_mp4.name} ({total_out_dur:.2f}s)...", flush=True)
    ok = _run_ffmpeg_with_progress(cmd, total_out_dur)
    return ok and output_mp4.exists()


def _trim_voice_silence(src: Path, *, shorten_pauses: bool = False) -> Path | None:
    """Strip leading/trailing silence from a TTS/voice file so hook and body join without a gap."""
    fd, tmp_name = tempfile.mkstemp(suffix=".mp3", prefix="voice_trim_")
    import os as _os
    _os.close(fd)
    dst = Path(tmp_name)
    trim = "silenceremove=start_periods=1:start_silence=0.05:start_threshold=-45dB"
    filters = f"{trim},areverse,{trim},areverse"
    if shorten_pauses:
        # Leave natural breaths alone, shorten long gaps at TTS chunk joins.
        filters += (",silenceremove=stop_periods=-1:stop_duration=0.20:"
                    "stop_silence=0.16:stop_threshold=-40dB")
    ok, _ = run_cmd([
        "ffmpeg", "-y", "-i", str(src),
        "-af", filters,
        "-c:a", "libmp3lame", "-b:a", "192k", str(dst),
    ])
    info = probe_media(dst) if ok and dst.exists() else None
    if not info or info["duration"] < 0.3:
        dst.unlink(missing_ok=True)
        return None
    return dst


def render_hook_video(**kwargs) -> bool:
    """Trim silence from the voice files, render, then clean the temporary voice copies."""
    tmp_files: list[Path] = []
    try:
        for key in ("voice_mp3", "commentary_mp3"):
            if key == "voice_mp3" and kwargs.get("skip_hook_voice"):
                continue
            p = kwargs.get(key)
            if p and Path(p).exists():
                trimmed = _trim_voice_silence(
                    Path(p), shorten_pauses=key == "commentary_mp3" and not kwargs.get("skip_hook_voice")
                )
                if trimmed:
                    kwargs[key] = trimmed
                    tmp_files.append(trimmed)
        return _render_hook_video_impl(**kwargs)
    finally:
        for t in tmp_files:
            t.unlink(missing_ok=True)


def _render_hook_video_impl(
    src_video: Path,
    overlay_png: Path,
    voice_mp3: Path,
    output_mp4: Path,
    hook_start: float = 0.0,
    hook_dur: float = HOOK_SECONDS,
    main_start: float = 0.0,
    main_end: float = 0.0,
    use_lofi: bool = False,
    color_preset: str = "natural_warm",
    overlay_mode: str = "hook_3s",
    commentary_mp3: Path | None = None,
    commentary_orig_vol: float = 0.18,
    mute_original: bool = False,
    flip_mode: str = "off",
    transition: str = "zoomin",
    remix: bool = False,
    cut_points: list[float] | None = None,
    source_clips: list[Path] | None = None,
    hook_video_index: int = 0,
    segments_spec: list[dict] | None = None,
    skip_hook_voice: bool = False,
    subject_y_pct: float = 0.45,
    hook_y_pct: float | None = None,
    frame_zoom: float = 1.0,
    cn_sub_y_pct: float = 1.0,
    has_top_watermark: bool = False,
    reorder_scenes: bool = True,
    fast_cut: bool = True,
) -> bool:
    """Render final 1080x1920 video with 3.2s Hook + transition + AI-cut/remixed main video."""
    is_random_trans = (transition == "random")
    if flip_mode == "random":
        flip_mode = random.choice(["off", "hflip", "split_flip"])
        print(f"  [RANDOM] Đổi góc quay: {flip_mode}", flush=True)
    if is_random_trans:
        transition = random.choice(["zoomin", "fade", "smoothleft", "none"])
        print(f"  [RANDOM] Chuyển cảnh {hook_dur:.1f}s: {transition}", flush=True)
    clips_list = source_clips if source_clips else [src_video]
    hook_clip = clips_list[max(0, min(hook_video_index, len(clips_list) - 1))]
    hook_info = probe_media(hook_clip)
    info = probe_media(src_video)
    if not info or info["duration"] <= 0 or not hook_info or hook_info["duration"] <= 0:
        raise RuntimeError(f"Không đọc được thông tin video: {src_video}")

    src_dur = info["duration"]
    hook_src_dur = hook_info["duration"]
    hook_start = max(0.0, min(hook_start, max(0.0, hook_src_dur - 1.0)))
    actual_hook_dur = min(hook_dur, hook_src_dur - hook_start)
    main_start = max(0.0, min(main_start, max(0.0, src_dur - 0.5)))
    effective_end = min(src_dur, main_end) if (main_end > main_start + 0.5) else src_dur
    main_src_dur = max(0.5, effective_end - main_start)

    valid_cuts = (
        select_smooth_cut_points(cut_points, main_start, effective_end)
        if transition != "none" and cut_points
        else []
    )

    c_dur = 0.0
    if commentary_mp3 and commentary_mp3.exists():
        c_info = probe_media(commentary_mp3)
        c_dur = c_info["duration"] if c_info else 0.0

    # Single clip: drop the hook range from the main part when enough footage remains (avoid repeated scenes)
    hook_end_src = hook_start + actual_hook_dur
    exclude_hook = False
    hook_overlap = 0.0
    if not segments_spec and Path(hook_clip).resolve() == Path(src_video).resolve():
        hook_overlap = max(0.0, min(effective_end, hook_end_src) - max(main_start, hook_start))
        if hook_overlap > 0 and main_src_dur - hook_overlap >= 1.2:
            exclude_hook = True

    if segments_spec:
        spec_src_dur = sum(max(0.6, float(s.get("end", 0)) - float(s.get("start", 0))) for s in segments_spec)
    else:
        spec_src_dur = main_src_dur - (hook_overlap if exclude_hook else 0.0)

    # Hook voice timing is needed before planning the body
    voice_info = probe_media(voice_mp3)
    voice_dur = voice_info["duration"] if voice_info else actual_hook_dur
    voice_tempo = hook_tempo(voice_dur, actual_hook_dur)
    hook_voice_out = 0.0 if skip_hook_voice else voice_dur / voice_tempo
    # Body voice starts only after the hook voice has finished (short breath, no overlap)
    comm_delay = 0.0 if skip_hook_voice else hook_voice_out + 0.15
    trans_planned = HOOK_TRANSITION_DURATION if (transition != "none" and actual_hook_dur > 1.2) else 0.0
    # TTS already uses --rate. Only accelerate speech if the recording overruns.
    max_comm_tempo = 1.10 if skip_hook_voice else 1.28
    main_out_dur = (body_target(spec_src_dur, actual_hook_dur, trans_planned)
                    if commentary_mp3 or remix else spec_src_dur / 1.20)
    if c_dur > 0:
        needed = comm_delay + c_dur / max_comm_tempo + 0.25
        main_out_dur = max(main_out_dur, needed - actual_hook_dur + trans_planned)
    main_out_dur = max(0.5, main_out_dur)
    v_tempo = spec_src_dur / main_out_dur
    use_xfade = trans_planned > 0 and main_out_dur > 1.0
    trans_dur = trans_planned if use_xfade else 0.0
    trans_offset = max(0.1, actual_hook_dur - trans_dur)
    total_out_dur = actual_hook_dur + main_out_dur - trans_dur
    comm_tempo = 1.0
    if c_dur > 0:
        avail = max(0.1, total_out_dur - comm_delay - 0.2)
        comm_tempo = max(1.0, min(max_comm_tempo, c_dur / avail))
        comm_end = comm_delay + c_dur / comm_tempo
        min_floor = (
            min(total_out_dur, max(15.0, round(total_out_dur * 0.78, 2)))
            if (spec_src_dur + actual_hook_dur - trans_dur) >= 15.0
            else (actual_hook_dur + 1.0)
        )
        if total_out_dur - comm_end > 1.8:
            total_out_dur = max(min_floor, comm_end + 1.2)
            main_out_dur = total_out_dur - actual_hook_dur + trans_dur
    fade_start = max(0.1, actual_hook_dur - 0.5)

    color_filter = COLOR_PRESETS.get(color_preset, COLOR_PRESETS["natural_warm"])
    hook_flip = _flip_filter(flip_mode, is_hook=True)
    main_flip = _flip_filter(flip_mode, is_hook=False)
    base_y_pct = max(0.25, min(0.85, float(subject_y_pct)))
    eff_hook_y = max(0.25, min(0.85, float(hook_y_pct if hook_y_pct is not None else base_y_pct)))
    base_zoom = max(1.08, min(1.20, float(frame_zoom)))

    def _build_shifted_crop(y_pct: float, zoom: float, t_offset: float = 0.0, seg_idx: int = 0) -> str:
        """Smart Reframe: center subject around Y=600, offset X/Y per scene to break pixel alignment, hide CN subs."""
        z = max(1.08, min(1.22, float(zoom)))
        yp = max(0.25, min(0.85, float(y_pct)))
        cn_y = max(0.70, min(1.0, float(cn_sub_y_pct)))
        # Keep the subject centered above the card and allow for vertical motion.
        target_y = CARD_TOP / 2 + 20
        amp_y = 15
        subtitle_floor = CARD_TOP + 60 + amp_y
        for _ in range(8):
            scale_h = int(round(1991 * z))
            desired_shift = yp * scale_h - target_y
            max_border = scale_h - 1300 - amp_y
            max_cn = int(round(cn_y * scale_h - subtitle_floor)) if cn_y < 0.96 else max_border
            if desired_shift <= min(max_border, max_cn) or z >= 1.22:
                break
            z = min(1.22, z + 0.04)
        scale_w = int(round(1120 * z))
        scale_h = int(round(1991 * z))
        if scale_w % 2:
            scale_w += 1
        if scale_h % 2:
            scale_h += 1
        margin_x = max(2, (scale_w - 1080) // 2)
        amp_x = min(22, max(0, margin_x - 30))
        max_x_bias = max(0, margin_x - amp_x - 2)
        x_bias = min(28, max_x_bias) * (1 if (seg_idx % 2 == 1) else -1)
        base_x = margin_x + x_bias
        min_y = max(amp_y, int(round(0.06 * scale_h)) if has_top_watermark else amp_y)
        max_border = max(min_y, scale_h - 1300 - amp_y)
        max_cn = int(round(cn_y * scale_h - subtitle_floor)) if cn_y < 0.96 else max_border
        upper_y = max(min_y, min(max_border, max_cn))
        y_bias = 12 if (seg_idx % 2 == 1) else -12
        shift_y = int(round(max(min_y, min(upper_y, yp * scale_h - target_y + y_bias))))
        t_expr = f"(t+{t_offset:.3f})" if t_offset > 0.0 else "t"
        return (
            f"scale={scale_w}:{scale_h}:force_original_aspect_ratio=increase:flags=lanczos,crop={scale_w}:{scale_h},"
            f"crop=1080:1300:x='{base_x}+{amp_x}*sin({t_expr}*1.1)':y='{shift_y}+{amp_y}*cos({t_expr}*0.9)',pad=1080:1920:0:0,"
        )

    noise_lvl = random.choice((3, 4, 5))
    vig_div = random.choice((11, 12, 13))
    unsharp_la = random.choice(("0.45", "0.50", "0.55"))

    visual_grade_full = (
        "scale=1166:2074:force_original_aspect_ratio=increase:flags=lanczos,crop=1166:2074,"
        f"crop=1080:1920:x='43+24*sin(t*0.8)':y='77+38*cos(t*0.6)',{main_flip}"
        f"{color_filter},"
        f"unsharp=lx=3:ly=3:la={unsharp_la},vignette=PI/{vig_div}"
    )
    # Center the subject above the shared review card.
    visual_grade_shifted = (
        f"{_build_shifted_crop(eff_hook_y, base_zoom)}{hook_flip}"
        f"{color_filter},"
        f"unsharp=lx=3:ly=3:la={unsharp_la},vignette=PI/{vig_div}"
    )
    visual_grade_shifted_main = (
        f"{_build_shifted_crop(base_y_pct, base_zoom, seg_idx=1)}{main_flip}"
        f"{color_filter},"
        f"unsharp=lx=3:ly=3:la={unsharp_la},vignette=PI/{vig_div}"
    )

    # Two-step frame-accurate seek for hook stream so VFR/sparse-keyframe clips never drop hook duration below trans_offset
    hook_coarse = max(0.0, hook_start - 1.5)
    hook_fine = max(0.0, hook_start - hook_coarse)
    hook_read_cap = hook_fine + actual_hook_dur + 0.5
    cmd = [
        "ffmpeg", "-y",
        "-ss", f"{hook_coarse:.3f}", "-t", f"{hook_read_cap:.3f}", "-i", str(hook_clip),
        "-ss", f"{main_start:.3f}", "-t", f"{main_src_dur:.3f}", "-i", str(src_video),
        "-i", str(voice_mp3),
        "-loop", "1", "-i", str(overlay_png),
    ]

    bg_music_path = _pick_bg_music()
    lofi_active = use_lofi and bg_music_path.exists()
    next_idx = 4
    lofi_idx = None
    comm_idx = None
    if lofi_active:
        cmd.extend(["-stream_loop", "-1", "-ss", str(random.randint(0, 25)), "-i", str(bg_music_path)])
        lofi_idx = next_idx
        next_idx += 1
    if commentary_mp3 and commentary_mp3.exists():
        cmd.extend(["-i", str(commentary_mp3)])
        comm_idx = next_idx
        next_idx += 1
    with tempfile.TemporaryDirectory() as seg_tmp_dir:
        seg_tmp_path = Path(seg_tmp_dir)
        seg_input_indices: list[int] = []
        segs: list[tuple[Path, float, float, float, bool, float, float]] = []

        # Adaptive scene-aware cutting for single-video input (when fast_cut=True):
        # - Videos that already cut frequently (shots <= 2.2s output) keep their natural cuts.
        # - Static/long shots (> 2.2s output) are subdivided into <= 2.2s pieces with gentle +8% punch-in.
        # - When >= 4 distinct real scenes exist and reorder_scenes=True (showcase/B-roll clip),
        #   gently reorder atomic shot groups to break TikTok temporal fingerprint without breaking motion.
        adaptive_pieces: list[tuple[float, float, float]] = []  # (s0, s1, zoom)
        has_static_cuts = False
        reordered_shots = False
        if not segments_spec and fast_cut:
            real_scenes = detect_scene_changes(src_video)
            real_in_main = [t for t in real_scenes if main_start + 0.6 <= t <= effective_end - 0.6]
            shot_bounds = [main_start] + real_in_main + [effective_end]
            if exclude_hook:
                shot_bounds += [hook_start, hook_end_src]
            shot_bounds = sorted({round(b, 3) for b in shot_bounds if main_start <= b <= effective_end})
            max_static_out = 2.2
            target_sub_out = 1.7
            punch_zoom = min(1.22, round(base_zoom + 0.08, 3))
            shot_groups: list[list[tuple[float, float, float]]] = []
            for idx_b in range(len(shot_bounds) - 1):
                s0, s1 = shot_bounds[idx_b], shot_bounds[idx_b + 1]
                if exclude_hook and s0 >= hook_start - 0.01 and s1 <= hook_end_src + 0.01:
                    continue
                span_src = s1 - s0
                if span_src < 0.6:
                    continue
                span_out = span_src / v_tempo
                if span_out <= max_static_out:
                    # Source already has a fast cut here — keep natural framing without extra zoom
                    shot_groups.append([(s0, s1, base_zoom)])
                else:
                    # Static/long shot (> 3.0s output) -> subdivide <= 2.8s with alternating +8% punch-in
                    has_static_cuts = True
                    inner_ai = [cp for cp in valid_cuts if s0 + 1.2 * v_tempo <= cp <= s1 - 1.0 * v_tempo]
                    sub_edges = [s0] + inner_ai + [s1]
                    final_subs: list[tuple[float, float]] = []
                    for j in range(len(sub_edges) - 1):
                        a, b = sub_edges[j], sub_edges[j + 1]
                        sub_out = (b - a) / v_tempo
                        if sub_out <= max_static_out:
                            final_subs.append((a, b))
                        else:
                            n_parts = max(2, int(math.ceil(sub_out / target_sub_out)))
                            step_src = (b - a) / n_parts
                            for k in range(n_parts):
                                final_subs.append((a + k * step_src, a + (k + 1) * step_src))
                    grp: list[tuple[float, float, float]] = []
                    for sub_idx, (a, b) in enumerate(final_subs):
                        if b - a >= 0.6:
                            z = punch_zoom if (sub_idx % 2 == 1) else base_zoom
                            grp.append((round(a, 3), round(b, 3), z))
                    if grp:
                        shot_groups.append(grp)

            # Smart scene reordering: when >= 4 distinct real shots exist & clip is not chronological
            if reorder_scenes and len(shot_groups) >= 4:
                # Gently swap adjacent pairs (G0<->G1, G2<->G3, ...) so temporal order changes
                # cleanly without breaking any continuous shot's internal motion
                reordered: list[list[tuple[float, float, float]]] = []
                i_g = 0
                while i_g < len(shot_groups):
                    if i_g + 1 < len(shot_groups):
                        reordered.append(shot_groups[i_g + 1])
                        reordered.append(shot_groups[i_g])
                        i_g += 2
                    else:
                        reordered.append(shot_groups[i_g])
                        i_g += 1
                shot_groups = reordered
                reordered_shots = True

            for grp in shot_groups:
                adaptive_pieces.extend(grp)

            if reordered_shots:
                print(
                    f"  [SMART REORDER] Đã đảo nhẹ thứ tự {len(shot_groups)} cảnh rời nhau để phá chuỗi gốc ({len(adaptive_pieces)} đoạn)",
                    flush=True,
                )
            if has_static_cuts:
                print(
                    f"  [ADAPTIVE CUT] Cảnh gốc: {len(real_in_main)} mốc chuyển -> chia {len(adaptive_pieces)} đoạn (<=2.2s/cảnh, punch-in nhẹ +{int(round((punch_zoom - base_zoom) * 100))}%)",
                    flush=True,
                )
            else:
                print(
                    f"  [ADAPTIVE CUT] Video gốc đã chuyển cảnh nhanh ({len(real_in_main)} mốc) -> giữ nhịp tự nhiên ({len(adaptive_pieces)} đoạn)",
                    flush=True,
                )

        if segments_spec or valid_cuts or exclude_hook or has_static_cuts or reordered_shots:
            def _seg_grade(do_flip: bool, shifted: bool, y_pct: float = base_y_pct, zoom: float = base_zoom, t_offset: float = 0.0, seg_idx: int = 0) -> str:
                flip_part = "hflip," if (do_flip or flip_mode == "hflip") else ""
                if shifted:
                    return (
                        f"{_build_shifted_crop(y_pct, zoom, t_offset=t_offset, seg_idx=seg_idx)}{flip_part}"
                        f"{color_filter},unsharp=lx=3:ly=3:la={unsharp_la},vignette=PI/{vig_div}"
                    )
                t_expr = f"(t+{t_offset:.3f})" if t_offset > 0.0 else "t"
                xb = 18 if (seg_idx % 2 == 1) else -18
                yb = 14 if (seg_idx % 2 == 1) else -14
                return (
                    "scale=1166:2074:force_original_aspect_ratio=increase:flags=lanczos,crop=1166:2074,"
                    f"crop=1080:1920:x='{43 + xb}+22*sin({t_expr}*0.8)':y='{77 + yb}+34*cos({t_expr}*0.6)',{flip_part}"
                    f"{color_filter},unsharp=lx=3:ly=3:la={unsharp_la},vignette=PI/{vig_div}"
                )

            if segments_spec:
                for idx_sp, sp in enumerate(segments_spec):
                    v_idx = int(sp.get("video_index", 0))
                    c_path = clips_list[max(0, min(v_idx, len(clips_list) - 1))]
                    c_info_sp = probe_media(c_path)
                    c_dur_sp = c_info_sp["duration"] if c_info_sp else src_dur
                    s0 = max(0.0, float(sp.get("start", 0.0)))
                    s1 = min(c_dur_sp, float(sp.get("end", c_dur_sp)))
                    if s1 - s0 >= 0.6:
                        if flip_mode == "off":
                            do_f = False
                        elif flip_mode == "hflip":
                            do_f = True
                        else:
                            do_f = (idx_sp % 2 == 1)
                        seg_yp = float(sp.get("y_pct", base_y_pct))
                        seg_zm = float(sp.get("zoom", base_zoom))
                        segs.append((c_path, s0, s1 - s0, v_tempo, do_f, seg_yp, seg_zm))
            elif adaptive_pieces:
                for piece_idx, (s0, s1, seg_zm) in enumerate(adaptive_pieces):
                    do_f = False if flip_mode == "off" else (True if flip_mode == "hflip" else (piece_idx % 2 == 1))
                    segs.append((src_video, s0, s1 - s0, v_tempo, do_f, base_y_pct, seg_zm))
            else:
                raw_bounds = [main_start] + valid_cuts + [effective_end]
                if exclude_hook:
                    raw_bounds += [hook_start, hook_end_src]
                bounds = sorted({round(b, 3) for b in raw_bounds if main_start <= b <= effective_end})
                piece_idx = 0
                for idx_b in range(len(bounds) - 1):
                    s0, s1 = bounds[idx_b], bounds[idx_b + 1]
                    if exclude_hook and s0 >= hook_start - 0.01 and s1 <= hook_end_src + 0.01:
                        continue  # already shown in the hook
                    if s1 - s0 >= 0.6:
                        do_f = False if flip_mode == "off" else (True if flip_mode == "hflip" else (piece_idx % 2 == 1))
                        segs.append((src_video, s0, s1 - s0, v_tempo, do_f, base_y_pct, base_zoom))
                        piece_idx += 1

            if not segs:
                segs.append((src_video, main_start, main_src_dur, v_tempo, False, base_y_pct, base_zoom))
            # Spread any timing shortfall over the selected shots, without replaying them.
            covered = sum(length / tempo for _, _, length, tempo, _, _, _ in segs)
            if 0 < covered < main_out_dur:
                factor = covered / main_out_dur
                segs = [(path, start, length, max(1.0, tempo * factor), flip, y, zoom)
                        for path, start, length, tempo, flip, y, zoom in segs]

            is_shifted_main = (overlay_mode == "full")
            seg_actual_durs: list[float] = []
            cum_out_t = 0.0
            for idx_s, (s_clip, s_start, s_len, s_tempo, do_flip, seg_yp, seg_zm) in enumerate(segs):
                print(f"[PROGRESS] Chuẩn bị cảnh {idx_s + 1}/{len(segs)}...", flush=True)
                seg_file = seg_tmp_path / f"seg_{idx_s}.mp4"
                grade = _seg_grade(do_flip, is_shifted_main, y_pct=seg_yp, zoom=seg_zm, t_offset=cum_out_t, seg_idx=idx_s)
                # CRITICAL: trim in SOURCE timestamps BEFORE setpts scales time!
                # (Output -t after setpts=PTS/tempo would read s_len*tempo of source video and repeat ~0.7s at every cut!)
                coarse_ss = max(0.0, s_start - 1.5)
                fine_ss = max(0.0, s_start - coarse_ss)
                read_cap = fine_ss + s_len + 0.5
                seg_cmd = [
                    "ffmpeg", "-y", "-threads", "2",
                    "-ss", f"{coarse_ss:.3f}", "-t", f"{read_cap:.3f}", "-i", str(s_clip),
                    "-vf", f"trim=start={fine_ss:.3f}:duration={s_len:.3f},setpts=(PTS-STARTPTS)/{s_tempo:.4f},fps=30,{grade},noise=alls={noise_lvl}:allf=t+u,setsar=1,format=yuv420p",
                    "-avoid_negative_ts", "make_zero",
                    "-an", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18",
                    str(seg_file),
                ]
                ok_seg, _ = run_cmd(seg_cmd)
                if not ok_seg or not seg_file.exists():
                    raise RuntimeError(f"Lỗi tạo phân đoạn {idx_s}")
                s_probe = probe_media(seg_file)
                actual_d = float(s_probe["duration"]) if (s_probe and s_probe.get("duration", 0) > 0.1) else (s_len / s_tempo)
                seg_actual_durs.append(actual_d)
                cum_out_t += actual_d
                cmd.extend(["-i", str(seg_file)])
                seg_input_indices.append(next_idx)
                next_idx += 1

        def _build_main_vm_filters(base_grade: str) -> list[str]:
            if not seg_input_indices:
                return [
                    f"[1:v]setpts=(PTS-STARTPTS)/{v_tempo:.4f},fps=30,{base_grade},noise=alls={noise_lvl}:allf=t+u,setsar=1,format=yuv420p,settb=AVTB[vm];"
                ]

            vm_filters: list[str] = []
            for idx_s, in_idx in enumerate(seg_input_indices):
                vm_filters.append(f"[{in_idx}:v]setpts=PTS-STARTPTS,fps=30,format=yuv420p,settb=AVTB[vm{idx_s}];")

            # Clean Hard Cut (0s) between body shots by default (body_fade=0.0); optional xfade if > 0.
            body_offsets, cum_dur, body_fade = build_body_xfade_timeline(seg_actual_durs)
            if len(segs) == 1:
                cur_tag = "[vm0]"
            elif body_fade <= 0.0:
                cat_in = "".join(f"[vm{i}]" for i in range(len(segs)))
                vm_filters.append(f"{cat_in}concat=n={len(segs)}:v=1:a=0,settb=AVTB[vm_cat];")
                cur_tag = "[vm_cat]"
            else:
                cur_tag = "[vm0]"
                for idx_s, offset in enumerate(body_offsets, start=1):
                    out_tag = f"[vm_xf{idx_s}]"
                    vm_filters.append(
                        f"{cur_tag}[vm{idx_s}]xfade=transition=fade:duration={body_fade:.3f}:"
                        f"offset={offset:.3f},settb=AVTB{out_tag};"
                    )
                    cur_tag = out_tag

            nonlocal total_out_dur
            eff_main_trim = min(main_out_dur, max(1.0, cum_dur - 0.04))
            if eff_main_trim < main_out_dur - 0.05:
                total_out_dur = actual_hook_dur + eff_main_trim - trans_dur
            vm_filters.append(
                f"{cur_tag}trim=0:{eff_main_trim:.3f},setpts=PTS-STARTPTS,fps=30,format=yuv420p,settb=AVTB[vm];"
            )
            return vm_filters

        hook_trim_v = f"trim=start={hook_fine:.3f}:duration={actual_hook_dur:.3f},setpts=PTS-STARTPTS,fps=30"
        if overlay_mode == "full":
            filters = [
                f"[0:v]{hook_trim_v},{visual_grade_shifted},noise=alls={noise_lvl}:allf=t+u,setsar=1,format=yuv420p,settb=AVTB[vh_raw];",
            ] + _build_main_vm_filters(visual_grade_shifted_main)
            if use_xfade:
                filters.append(f"[vh_raw][vm]xfade=transition={transition}:duration={trans_dur:.2f}:offset={trans_offset:.3f},settb=AVTB[v_concat];")
            else:
                filters.append("[vh_raw][vm]concat=n=2:v=1:a=0,settb=AVTB[v_concat];")
            filters.extend([
                "[3:v]fps=30,format=rgba,settb=AVTB[ov_full];",
                "[v_concat][ov_full]overlay=0:0:eof_action=repeat:shortest=1,format=yuv420p[vout];",
            ])
        else:
            filters = [
                f"[0:v]{hook_trim_v},{visual_grade_shifted},noise=alls={noise_lvl}:allf=t+u,setsar=1,format=yuv420p,settb=AVTB[vh_raw];",
                f"[3:v]fps=30,format=rgba,fade=t=out:st={fade_start:.2f}:d=0.50:alpha=1,settb=AVTB[ov_fade];",
                "[vh_raw][ov_fade]overlay=0:0:eof_action=repeat:shortest=1,format=yuv420p,settb=AVTB[vh];",
            ] + _build_main_vm_filters(visual_grade_full)
            if use_xfade:
                filters.append(f"[vh][vm]xfade=transition={transition}:duration={trans_dur:.2f}:offset={trans_offset:.3f},format=yuv420p[vout];")
            else:
                filters.append("[vh][vm]concat=n=2:v=1:a=0,format=yuv420p[vout];")

        orig_main_vol = 0.0 if mute_original else (commentary_orig_vol if comm_idx is not None else 1.0)
        if info["has_audio"]:
            rb_tempo = max(0.5, min(2.0, v_tempo))
            ah_dur = trans_offset if use_xfade else actual_hook_dur
            ah_trim = f",atrim=start={hook_fine:.3f}:duration={ah_dur:.3f},asetpts=PTS-STARTPTS"
            am_pad = ",apad"  # keep the base track at least as long as the video (-t trims it)
            filters.extend([
                f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.0{ah_trim}[ah];",
                f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,rubberband=pitch=1.045:tempo={rb_tempo:.4f},volume={orig_main_vol:.2f}{am_pad}[am];",
                "[ah][am]concat=n=2:v=0:a=1[aorig];",
            ])
        else:
            filters.append(f"anullsrc=channel_layout=stereo:sample_rate=44100,atrim=0:{total_out_dur:.3f}[aorig];")

        mix_tags = ["[aorig]"]
        if not skip_hook_voice:
            voice_tempo_filter = f"atempo={voice_tempo:.3f}," if voice_tempo > 1.01 else ""
            filters.append(
                f"[2:a]aformat=sample_rates=44100:channel_layouts=stereo,{voice_tempo_filter}volume=1.35,apad[avoice];"
            )
            mix_tags.append("[avoice]")

        if lofi_idx is not None:
            lofi_fade_st = max(0.0, actual_hook_dur - 0.4)
            lofi_vol = 0.20
            filters.append(
                f"[{lofi_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={lofi_vol:.2f},"
                f"afade=t=in:st={lofi_fade_st:.2f}:d=0.6[alofi];"
            )
            mix_tags.append("[alofi]")

        if comm_idx is not None:
            final_voice_window = max(1.0, total_out_dur - comm_delay - 0.2)
            if c_dur > final_voice_window:
                comm_tempo = max(comm_tempo, min(1.30, c_dur / final_voice_window))
            c_tf = f"atempo={comm_tempo:.3f}," if comm_tempo > 1.01 else ""
            delay_ms = max(0, int(round(comm_delay * 1000)))
            print(
                f"[*] Voice plan: hook_voice={hook_voice_out:.2f}s, body_start={comm_delay:.2f}s, "
                f"body_raw={c_dur:.2f}s, body_tempo={comm_tempo:.3f}x",
                flush=True,
            )
            filters.append(
                f"[{comm_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,{c_tf}"
                f"adelay={delay_ms}|{delay_ms},volume=1.35,apad[acomm];"
            )
            mix_tags.append("[acomm]")

        filters.append(f"{''.join(mix_tags)}amix=inputs={len(mix_tags)}:duration=first:dropout_transition=0.5:normalize=0,alimiter=limit=0.92:level=disabled[aout]")

        cmd.extend([
            "-threads", "2",
            "-filter_complex", "".join(filters),
            "-map", "[vout]", "-map", "[aout]",
            "-t", f"{total_out_dur:.3f}",
            "-map_metadata", "-1", "-map_chapters", "-1",
        "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
            "-c:v", "libx264", "-crf", "21", "-preset", "veryfast",
            "-maxrate", "6000k", "-bufsize", "12000k",
            "-c:a", "aac", "-b:a", "192k",
            str(output_mp4),
        ])

        print(f"[*] Rendering {output_mp4.name} ({total_out_dur:.2f}s)...", flush=True)
        ok = _run_ffmpeg_with_progress(cmd, total_out_dur)
        return ok and output_mp4.exists()


def extract_thumbnail(video_mp4: Path, thumb_jpg: Path, timestamp: float = 1.8) -> bool:
    """Extract a sharp 9:16 thumbnail at 1.8s (showing the Hook card)."""
    ok, _ = run_cmd([
        "ffmpeg", "-y", "-ss", f"{timestamp:.2f}", "-i", str(video_mp4),
        "-frames:v", "1", "-q:v", "2", str(thumb_jpg),
    ])
    return ok and thumb_jpg.exists()


def product_commentary(text: str, cta: str) -> str:
    """Append a single closing invitation before TTS and duration planning."""
    text, cta = text.strip(), cta.strip()
    if not text or not cta or text.casefold().endswith(cta.casefold()):
        return text
    if re.search(r"\b(?:giỏ\s+hàng|đặt\s+(?:mua|hàng)|mua\s+ngay|chốt\s+đơn|"
                 r"(?:bấm|nhấn|ấn|click)\s+(?:vào\s+)?(?:giỏ|link|mua))\b", text, re.I):
        return text
    separator = " " if text.endswith((".", "!", "?", "…")) else ". "
    return text.rstrip(",;:") + separator + cta


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto Hook Editor - Mẫu 1 Màu Xanh & Lách Content ID")
    parser.add_argument("-i", "--input", default="input_videos", help="Thư mục hoặc file video nguồn")
    parser.add_argument("--extra-inputs", nargs="*", default=[], help="Danh sách video nguồn bổ sung (khi gửi 2+ video)")
    parser.add_argument("--hook-video-index", type=int, default=0, help="Chỉ số video dùng làm Hook (0-based)")
    parser.add_argument("--segments-json", default="", help="JSON danh sách phân đoạn cắt ghép từ nhiều video")
    parser.add_argument("-o", "--output", default="output_videos", help="Thư mục xuất thành phẩm")
    parser.add_argument("--name", default=None, help="Tên thư mục/file video đầu ra")
    parser.add_argument("--hook-text", default="", help="Nội dung thẻ tin tức; đặt cụm nhấn mạnh trong {...}")
    parser.add_argument("--voice-text", default=None, help="Lời đọc TTS (mặc định lấy từ --hook-text)")
    parser.add_argument("--voice", default="the_anh_28", help="Giọng đọc CapCut TTS (mặc định: the_anh_28)")
    parser.add_argument("--rate", default="1.30", help="Tốc độ đọc TTS (mặc định: 1.30)")
    parser.add_argument("--template", default=DEFAULT_TEMPLATE, help="Tên mẫu overlay trong assets/templates/")
    parser.add_argument("--hook-start", type=float, default=0.0, help="Giây bắt đầu trích đoạn hook")
    parser.add_argument("--hook-duration", type=float, default=HOOK_SECONDS, help=f"Thời lượng hook (mặc định: {HOOK_SECONDS}s)")
    parser.add_argument("--subject-y-pct", type=float, default=0.45, help="Tâm dọc chủ thể 0.25..0.85 để tự căn khung trên thẻ trắng (mặc định: 0.45)")
    parser.add_argument("--hook-y-pct", type=float, default=None, help=f"Tâm dọc chủ thể riêng cho đoạn Hook {HOOK_SECONDS}s (mặc định theo --subject-y-pct)")
    parser.add_argument("--frame-zoom", type=float, default=1.0, help="Zoom nhẹ khung hình 1.0..1.22 để đẩy chủ thể thấp lên không hở viền (mặc định: 1.0)")
    parser.add_argument("--cn-sub-y-pct", type=float, default=1.0, help=f"Mép trên phụ đề chữ Trung 0.70..1.0 để giữ khuất sau thẻ trắng Y={CARD_TOP} (1.0 = không có)")
    parser.add_argument("--has-top-watermark", action="store_true", help="Cắt bỏ dải logo/watermark ở mép trên cùng 0..6%%")
    parser.add_argument("--main-start", type=float, default=0.0, help="Giây bắt đầu phần video chính")
    parser.add_argument("--main-end", type=float, default=0.0, help="Giây kết thúc phần video chính (0 = hết clip)")
    parser.add_argument(
        "--color-preset",
        choices=tuple(COLOR_PRESETS.keys()),
        default="natural_warm",
        help="Tông màu video (mặc định: natural_warm — sáng tự nhiên, trong)",
    )
    parser.add_argument("--overlay-mode", choices=("hook_3s", "full", "off"), default="hook_3s", help=f"Chế độ lớp phủ: hook_3s ({HOOK_SECONDS}s đầu) hoặc full (tới hết video)")
    parser.add_argument("--layout-mode", choices=("single", "split_2"), default="single", help="Bố cục khung hình: single (1 khung) hoặc split_2 (2 video song song Trái | Phải)")
    parser.add_argument("--flip-mode", choices=("off", "hflip", "split_flip", "random"), default="off", help="Lật trái/phải khung hình: off (giữ nguyên), hflip (lật ngang), split_flip (luân phiên), random (ngẫu nhiên)")
    parser.add_argument("--transition", choices=("smoothleft", "fade", "zoomin", "none", "random"), default="zoomin", help="Hiệu ứng chuyển cảnh từ Hook 3s sang video chính (mặc định: zoomin)")
    parser.add_argument("--remix", action="store_true", help="Canh nhịp video theo lời bình, không lặp cảnh để kéo dài")
    parser.add_argument("--cut-points", default="", help="Các mốc giây chuyển cảnh trong phần chính (cách nhau dấu phẩy, vd: 5.5,10.2,15.0)")
    parser.add_argument("--commentary", default="", help="Lời bình luận xuyên suốt từ đầu tới hết video (tùy chọn)")
    parser.add_argument("--content-mode", choices=("product", "news"), default="product",
                        help="Lời sản phẩm có CTA mặc định. Tin tức giữ nguyên lời.")
    closing = parser.add_mutually_exclusive_group()
    closing.add_argument("--cta-text", help="Câu kết riêng cho --commentary sản phẩm")
    closing.add_argument("--no-cta", action="store_true", help="Giữ nguyên lời, không tự thêm CTA")
    parser.add_argument("--commentary-audio", default="", help="Đường dẫn file thu âm / voice note bình luận riêng (bỏ qua TTS bình luận)")
    parser.add_argument("--skip-hook-voice", action="store_true", help="Bỏ qua giọng hook 3s đầu (dùng khi file audio riêng đã có sẵn tiếng từ 0.0s)")
    parser.add_argument("--commentary-orig-vol", type=float, default=0.18, help="Âm lượng tiếng gốc nền khi có bình luận (mặc định: 0.18)")
    parser.add_argument("--mute-original", action="store_true", help="Tắt 100%% âm thanh gốc của video suốt cả clip")
    parser.add_argument("--no-lofi", action="store_true", help="Tắt nhạc nền Lo-fi (mặc định đã tắt)")
    parser.add_argument("--with-lofi", action="store_true", help="Bật nhạc nền Lo-fi (mặc định tắt để người dùng tự thêm nhạc sau)")
    parser.add_argument("--no-reorder-scenes", action="store_true", help="Giữ nguyên thứ tự cảnh gốc (dùng khi video có trình tự bước làm / trước-sau)")
    parser.add_argument("--no-fast-cut", action="store_true", help="Tắt cắt nhanh <=2.2s/cảnh, giữ nhịp cảnh gốc")
    parser.add_argument("--keep-source", action="store_true", help="Giữ lại file nguồn trong input_videos/")
    args = parser.parse_args()
    can_append = (args.content_mode == "product" and args.commentary.strip()
                  and not args.commentary_audio.strip())
    if args.cta_text is not None and (not can_append or not args.cta_text.strip()):
        parser.error("--cta-text cần câu kết có nội dung và --commentary sản phẩm, không dùng với tin tức hoặc file thu sẵn.")
    if can_append and not args.no_cta:
        args.commentary = product_commentary(
            args.commentary, args.cta_text or "Sản phẩm mình để sẵn ở giỏ hàng góc trái cho mọi người tham khảo nhé."
        )

    clips = collect_clips(Path(args.input))
    for extra in (args.extra_inputs or []):
        clips.extend(collect_clips(Path(extra)))
    if not clips:
        print(f"[ERROR] Không tìm thấy video trong: {args.input}", file=sys.stderr)
        return 1

    today_str = datetime.now().strftime("%Y-%m-%d")
    video_slug = slugify(args.name or clips[0].stem)
    target_dir = Path(args.output).resolve() / today_str / video_slug
    target_dir.mkdir(parents=True, exist_ok=True)
    output_mp4 = target_dir / f"{video_slug}.mp4"
    output_audio = target_dir / f"{video_slug}_audio.mp3"
    output_thumb = target_dir / "thumbnail.jpg"

    parsed_segments = None
    if args.segments_json.strip():
        try:
            raw_segs = json.loads(args.segments_json.strip())
            if isinstance(raw_segs, list) and raw_segs:
                parsed_segments = raw_segs
        except Exception as exc:
            print(f"[WARN] Không parse được --segments-json: {exc}", file=sys.stderr)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        src_video = (clips[0] if parsed_segments or len(clips) == 1 or args.layout_mode == "split_2"
                     else concatenate_clips(clips, tmp_dir / "merged.mp4"))

        commentary_mp3 = None
        if args.commentary_audio.strip():
            ca_path = Path(args.commentary_audio.strip())
            if not ca_path.exists():
                raise FileNotFoundError(f"Không tìm thấy file âm thanh bình luận: {ca_path}")
            commentary_mp3 = ca_path
        elif args.commentary.strip():
            commentary_mp3 = tmp_dir / "commentary_voice.mp3"
            generate_speech(args.commentary.strip(), commentary_mp3, voice=args.voice, rate=args.rate)

        def prepare_hook_voice() -> Path:
            # Keep FFmpeg input indices stable without synthesizing an unused hook.
            if commentary_mp3 and (args.skip_hook_voice or args.commentary_audio.strip()):
                return commentary_mp3
            target = tmp_dir / "hook_voice.mp3"
            text = args.voice_text or strip_highlight_braces(args.hook_text.split("||", 1)[0]) or "Xem ngay nhé"
            generate_speech(text, target, voice=args.voice, rate=args.rate)
            return target

        if args.layout_mode == "split_2":
            from split_screen_renderer import render_split_screen_video

            if not args.hook_text.strip() and args.overlay_mode != "off":
                raise ValueError("--hook-text là bắt buộc khi overlay-mode là hook_3s hoặc full")
            overlay_png = tmp_dir / "hook_overlay.png"
            if args.overlay_mode != "off":
                make_card_overlay(overlay_png, args.hook_text, template=args.template)
            voice_mp3 = prepare_hook_voice()
            ok = render_split_screen_video(
                clips=clips,
                overlay_png=overlay_png,
                voice_mp3=voice_mp3,
                output_mp4=output_mp4,
                color_preset=args.color_preset,
                overlay_mode=args.overlay_mode,
                commentary_mp3=commentary_mp3,
                commentary_orig_vol=args.commentary_orig_vol,
                mute_original=args.mute_original,
                use_lofi=args.with_lofi and not args.no_lofi,
                hook_start=args.hook_start,
                hook_dur=args.hook_duration,
                skip_hook_voice=bool(args.skip_hook_voice or args.commentary_audio.strip()),
                subject_y_pct=args.subject_y_pct,
                cn_sub_y_pct=args.cn_sub_y_pct,
                has_top_watermark=args.has_top_watermark,
                frame_zoom=args.frame_zoom,
            )
        elif args.overlay_mode == "off":
            ok = render_clean_reup_video(
                src_video=src_video,
                output_mp4=output_mp4,
                main_start=args.main_start,
                main_end=args.main_end,
                use_lofi=args.with_lofi and not args.no_lofi,
                color_preset=args.color_preset,
                commentary_mp3=commentary_mp3,
                commentary_orig_vol=args.commentary_orig_vol,
                mute_original=args.mute_original,
                flip_mode=args.flip_mode,
            )
        else:
            if not args.hook_text.strip():
                raise ValueError("--hook-text là bắt buộc khi overlay-mode là hook_3s hoặc full")
            overlay_png = tmp_dir / "hook_overlay.png"
            make_card_overlay(overlay_png, args.hook_text, template=args.template)

            voice_mp3 = prepare_hook_voice()

            parsed_cuts = [
                float(x.strip()) for x in args.cut_points.split(",")
                if x.strip()
            ] if args.cut_points.strip() else None

            ok = render_hook_video(
                src_video=src_video,
                overlay_png=overlay_png,
                voice_mp3=voice_mp3,
                output_mp4=output_mp4,
                hook_start=args.hook_start,
                hook_dur=args.hook_duration,
                main_start=args.main_start,
                main_end=args.main_end,
                use_lofi=args.with_lofi and not args.no_lofi,
                color_preset=args.color_preset,
                overlay_mode=args.overlay_mode,
                commentary_mp3=commentary_mp3,
                commentary_orig_vol=args.commentary_orig_vol,
                mute_original=args.mute_original,
                flip_mode=args.flip_mode,
                transition=args.transition,
                remix=args.remix,
                cut_points=parsed_cuts,
                source_clips=clips,
                hook_video_index=args.hook_video_index,
                segments_spec=parsed_segments,
                skip_hook_voice=bool(args.skip_hook_voice or args.commentary_audio.strip()),
                subject_y_pct=args.subject_y_pct,
                hook_y_pct=args.hook_y_pct,
                frame_zoom=args.frame_zoom,
                cn_sub_y_pct=args.cn_sub_y_pct,
                has_top_watermark=args.has_top_watermark,
                reorder_scenes=not args.no_reorder_scenes,
                fast_cut=not args.no_fast_cut,
            )
        if not ok:
            print("[ERROR] Render video thất bại.", file=sys.stderr)
            return 1

    extract_thumbnail(output_mp4, output_thumb, timestamp=min(1.8, args.hook_duration * 0.55))
    run_cmd(["ffmpeg", "-y", "-i", str(output_mp4), "-vn", "-c:a", "libmp3lame", "-b:a", "192k", str(output_audio)])

    if not args.keep_source:
        for c in clips:
            c.unlink(missing_ok=True)
            print(f"[DELETED SOURCE] {c.name}")

    print(f"[DONE] {output_mp4}")
    if output_audio.exists():
        print(f"[AUDIO] {output_audio}")
    print(f"[THUMB] {output_thumb}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
