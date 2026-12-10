#!/usr/bin/env python3
"""Dedicated renderer for Split-Screen 2-Video Side-by-Side mode (540x1310 Left | 540x1310 Right)."""

from __future__ import annotations

from pathlib import Path


def _panel_filter(
    panel_w: int,
    panel_h: int,
    color_filter: str,
    do_hflip: bool = False,
    y_pct: float = 0.48,
    cn_sub_y_pct: float = 1.0,
    has_top_watermark: bool = False,
    frame_zoom: float = 1.0,
) -> str:
    """Build FFmpeg filter chain for one 540x1310 side-by-side panel with Smart Reframe & CN hiding."""
    z = max(1.0, min(1.22, float(frame_zoom)))
    yp = max(0.25, min(0.85, float(y_pct)))
    cn_y = float(cn_sub_y_pct)
    # 540x1310 has aspect 0.412 (taller than 9:16 = 0.5625), so scaling height to >= 1310*z gives plenty of width to crop 540px
    # If CN subtitles sit at cn_y (e.g. 0.78), scale taller so crop_h=1310 drops everything below cn_y
    if cn_y < 0.96:
        z_cn = max(z, 1460.0 / max(900.0, 1350.0 * cn_y))
        z = min(1.42, z_cn)
    scale_h = int(round(1350 * z))
    if scale_h % 2:
        scale_h += 1
    # Source is usually 9:16 -> scaled width = scale_h * 9 / 16 (at 1350, w=759; at 1750, w=984)
    # Use force_original_aspect_ratio=increase on 540:scale_h so both width >= 540 and height >= scale_h
    amp_x = 10
    amp_y = 10
    min_y = max(amp_y, int(round(0.06 * scale_h)) if has_top_watermark else amp_y)
    max_y = max(min_y, scale_h - panel_h - amp_y)
    max_cn = int(round(cn_y * scale_h - panel_h)) if cn_y < 0.96 else max_y
    upper_y = max(min_y, min(max_y, max_cn))
    shift_y = int(round(max(min_y, min(upper_y, yp * scale_h - (panel_h * 0.5)))))
    flip_part = "hflip," if do_hflip else ""
    return (
        f"scale={panel_w + 40}:{scale_h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={panel_w}:1310:x='(iw-{panel_w})/2+{amp_x}*sin(t*1.0)':y='{shift_y}+{amp_y}*cos(t*0.8)',"
        f"{flip_part}{color_filter},unsharp=lx=3:ly=3:la=0.50,vignette=PI/12"
    )


def render_split_screen_video(
    *,
    clips: list[Path],
    overlay_png: Path,
    voice_mp3: Path,
    output_mp4: Path,
    color_preset: str = "natural_warm",
    overlay_mode: str = "full",
    commentary_mp3: Path | None = None,
    commentary_orig_vol: float = 0.0,
    mute_original: bool = True,
    use_lofi: bool = False,
    hook_start: float = 0.0,
    hook_dur: float = 3.2,
    skip_hook_voice: bool = False,
    subject_y_pct: float = 0.48,
    cn_sub_y_pct: float = 1.0,
    has_top_watermark: bool = False,
    frame_zoom: float = 1.0,
) -> bool:
    """Render 1080x1920 video with 2 simultaneous side-by-side panels (Y=0..1310) above the fixed card."""
    import auto_hook_editor as ahe

    if not clips:
        raise ValueError("Cần ít nhất 1 video đầu vào cho chế độ 2 video song song.")

    color_filter = ahe.COLOR_PRESETS.get(color_preset, ahe.COLOR_PRESETS["natural_warm"])
    left_clip = clips[0]
    right_clip = clips[1] if len(clips) > 1 else clips[0]
    left_info = ahe.probe_media(left_clip)
    right_info = ahe.probe_media(right_clip)
    if not left_info or not right_info:
        raise RuntimeError("Không đọc được thông tin video đầu vào.")

    left_dur = left_info["duration"]
    right_dur = right_info["duration"]
    v_tempo = 1.30 if (commentary_mp3 and commentary_mp3.exists()) else 1.20

    c_dur = 0.0
    if commentary_mp3 and commentary_mp3.exists():
        c_info = ahe.probe_media(commentary_mp3)
        c_dur = c_info["duration"] if c_info else 0.0

    v_info = ahe.probe_media(voice_mp3)
    v_dur = (v_info["duration"] / v_tempo) if v_info else 2.2
    actual_hook_dur = min(hook_dur, max(1.5, left_dur * 0.4))

    if len(clips) > 1:
        left_start = 0.0
        left_span = left_dur
        short_d = min(left_dur, right_dur)
        long_d = max(left_dur, right_dur)
        ratio = long_d / max(0.5, short_d)
        if ratio <= 1.35:
            # Close lengths: play both from 0.0 and smoothly balance speed so both end together
            right_start = 0.0
            right_span = right_dur
            base_out_dur = (left_span + right_span) / (2.0 * v_tempo)
        else:
            # Big length gap: anchor to the shorter clip; start the longer clip near its best climax
            if right_dur > left_dur:
                right_start = max(0.0, min(hook_start if hook_start > 0.5 else (right_dur - left_dur) * 0.4, max(0.0, right_dur - left_dur)))
                right_span = max(2.0, right_dur - right_start)
            else:
                left_start = max(0.0, min(hook_start if hook_start > 0.5 else (left_dur - right_dur) * 0.4, max(0.0, left_dur - right_dur)))
                left_span = max(2.0, left_dur - left_start)
                right_start = 0.0
                right_span = right_dur
            base_out_dur = min(left_span, right_span) / v_tempo
    else:
        # Single clip: Left plays first half, Right plays second half (climax) with hflip
        mid = max(2.0, left_dur * 0.48)
        left_start = 0.0
        left_span = mid
        right_start = max(0.0, min(mid, left_dur - 2.0))
        right_span = max(2.0, left_dur - right_start)
        base_out_dur = max(left_span, right_span) / v_tempo

    # Ensure video covers spoken audio cleanly without cutting speech off
    if skip_hook_voice and c_dur > 0:
        min_audio_out = (c_dur / v_tempo) + 0.35
    elif c_dur > 0:
        min_audio_out = v_dur + 0.18 + (c_dur / v_tempo) + 0.35
    else:
        min_audio_out = max(actual_hook_dur + 1.0, v_dur + 0.5)

    # Commercial video minimum floor (>=15s) while covering spoken audio cleanly (dynamic ceiling up to 65s)
    out_dur = max(15.0, base_out_dur, min_audio_out)
    out_dur = min(out_dur, 65.0)

    # Smart per-panel tempo: keep within natural [0.95x..1.55x] so unequal clips finish together without looping
    def _panel_tempo(span: float) -> tuple[float, bool]:
        if span <= 0.5:
            return v_tempo, True
        ideal = span / out_dur
        if 0.95 <= ideal <= 1.55:
            return ideal, False  # fits out_dur cleanly with zero loop!
        if ideal > 1.55:
            return min(1.45, v_tempo), False  # longer clip: play at normal tempo and trim cleanly at out_dur
        # Shorter clip still needs extra seconds: run slightly slower (1.0x) and mirror-flip the overflow pass
        return 1.0, True

    left_tempo, left_needs_mirror = _panel_tempo(left_span)
    right_tempo, right_needs_mirror = _panel_tempo(right_span)
    print(
        f"  [SPLIT_2] Trái={left_span:.1f}s (x{left_tempo:.2f}{', mirror' if left_needs_mirror else ''}) | "
        f"Phải={right_span:.1f}s (x{right_tempo:.2f}{', mirror' if right_needs_mirror else ''}) -> {out_dur:.1f}s",
        flush=True,
    )

    left_vf = _panel_filter(
        539, 1310, color_filter,
        do_hflip=False, y_pct=subject_y_pct, cn_sub_y_pct=cn_sub_y_pct,
        has_top_watermark=has_top_watermark, frame_zoom=frame_zoom,
    )
    right_vf = _panel_filter(
        539, 1310, color_filter,
        do_hflip=(len(clips) == 1), y_pct=subject_y_pct, cn_sub_y_pct=cn_sub_y_pct,
        has_top_watermark=has_top_watermark, frame_zoom=frame_zoom,
    )

    cmd = ["ffmpeg", "-y"]
    if left_needs_mirror:
        cmd.extend(["-ss", f"{left_start:.3f}", "-i", str(left_clip)])
    else:
        cmd.extend(["-stream_loop", "-1", "-ss", f"{left_start:.3f}", "-i", str(left_clip)])
    if right_needs_mirror:
        cmd.extend(["-ss", f"{right_start:.3f}", "-i", str(right_clip)])
    else:
        cmd.extend(["-stream_loop", "-1", "-ss", f"{right_start:.3f}", "-i", str(right_clip)])
    cmd.extend([
        "-i", str(voice_mp3),
        "-loop", "1", "-i", str(overlay_png),
    ])
    next_idx = 4
    comm_idx = None
    lofi_idx = None
    if commentary_mp3 and commentary_mp3.exists():
        cmd.extend(["-i", str(commentary_mp3)])
        comm_idx = next_idx
        next_idx += 1
    if use_lofi and ahe.LOFI_PATH.exists():
        cmd.extend(["-stream_loop", "-1", "-i", str(ahe.LOFI_PATH)])
        lofi_idx = next_idx
        next_idx += 1

    # 2px dark divider between Left (539px) and Right (539px) -> 1080x1310, then pad to 1080x1920
    filters: list[str] = []
    def _add_panel_filter(in_idx: int, tempo: float, vf: str, needs_mirror: bool, span: float, out_tag: str) -> None:
        base = f"[{in_idx}:v]setpts=(PTS-STARTPTS)/{tempo:.4f},fps=30,{vf},noise=alls=4:allf=t+u,setsar=1,format=yuv420p"
        if not needs_mirror:
            filters.append(f"{base}[{out_tag}];")
            return
        # Alternate normal & horizontally flipped passes so overflow seconds show a fresh mirrored angle (zero freeze!)
        pass_dur = max(1.0, span / tempo)
        n_passes = max(2, min(10, int((out_dur + 1.0) / pass_dur) + 1))
        split_tags = "".join(f"[{out_tag}_p{i}]" for i in range(n_passes))
        filters.append(f"{base},split={n_passes}{split_tags};")
        cat_tags = []
        for i in range(n_passes):
            if i % 2 == 1:
                filters.append(f"[{out_tag}_p{i}]hflip[{out_tag}_f{i}];")
                cat_tags.append(f"[{out_tag}_f{i}]")
            else:
                cat_tags.append(f"[{out_tag}_p{i}]")
        filters.append(f"{''.join(cat_tags)}concat=n={n_passes}:v=1:a=0,setpts=PTS-STARTPTS[{out_tag}];")

    _add_panel_filter(0, left_tempo, left_vf, left_needs_mirror, left_span, "vl")
    _add_panel_filter(1, right_tempo, right_vf, right_needs_mirror, right_span, "vr")
    filters.extend([
        "[vl]pad=541:1310:0:0:color=#0B0E14[vlp];",
        "[vlp][vr]hstack=inputs=2:shortest=1,pad=1080:1920:0:0:color=#0B0E14,format=yuv420p,settb=AVTB[vbase];",
    ])

    if overlay_mode == "off":
        filters.append("[vbase]copy[vout];")
    else:
        filters.append("[3:v]fps=30,format=rgba,settb=AVTB[ov];")
        if overlay_mode == "full":
            filters.append("[vbase][ov]overlay=0:0:eof_action=repeat:shortest=1,format=yuv420p[vout];")
        else:
            fade_start = max(0.1, actual_hook_dur - 0.5)
            filters.append(f"[ov]fade=t=out:st={fade_start:.2f}:d=0.5:alpha=1[ovf];")
            filters.append(f"[vbase][ovf]overlay=0:0:enable='lte(t,{actual_hook_dur:.2f})',format=yuv420p[vout];")

    # Audio mix: mute original 100%, 1.3x speed + +4.5% pitch shift + clear phone-speaker limiter
    audio_inputs: list[str] = []
    if skip_hook_voice and comm_idx is not None:
        filters.append(
            f"[{comm_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,"
            f"atempo={v_tempo:.2f},rubberband=pitch=1.045,volume=1.35,apad[acomm];"
        )
        audio_inputs.append("[acomm]")
    else:
        filters.append(
            f"[2:a]aformat=sample_rates=44100:channel_layouts=stereo,"
            f"atempo={v_tempo:.2f},rubberband=pitch=1.045,volume=1.35,apad[avoice];"
        )
        audio_inputs.append("[avoice]")
        if comm_idx is not None:
            delay_ms = max(200, int(round((v_dur + 0.18) * 1000)))
            filters.append(
                f"[{comm_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,"
                f"atempo={v_tempo:.2f},rubberband=pitch=1.045,"
                f"adelay={delay_ms}|{delay_ms},volume=1.35,apad[acomm];"
            )
            audio_inputs.append("[acomm]")

    if lofi_idx is not None:
        filters.append(
            f"[{lofi_idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=0.12[alofi];"
        )
        audio_inputs.append("[alofi]")

    if len(audio_inputs) == 1:
        filters.append(f"{audio_inputs[0]}alimiter=limit=0.92:level=disabled[aout]")
    else:
        filters.append(
            f"{''.join(audio_inputs)}amix=inputs={len(audio_inputs)}:duration=longest:normalize=0,"
            "alimiter=limit=0.92:level=disabled[aout]"
        )

    cmd.extend([
        "-filter_complex", "".join(filters),
        "-map", "[vout]", "-map", "[aout]",
        "-t", f"{out_dur:.3f}",
        "-r", "30",
        "-map_metadata", "-1",
        "-map_chapters", "-1",
        "-fflags", "+bitexact", "-flags:v", "+bitexact", "-flags:a", "+bitexact",
        "-c:v", "libx264", "-crf", "21", "-preset", "fast",
        "-maxrate", "6000k", "-bufsize", "12000k",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        str(output_mp4),
    ])

    ok, _ = ahe.run_cmd(cmd)
    return ok and output_mp4.exists()
