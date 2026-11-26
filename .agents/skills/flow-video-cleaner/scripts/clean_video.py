#!/usr/bin/env python3
"""
Flow Video Cleaner & AI Un-labeler Script
- Strips C2PA and file metadata (-map_metadata -1)
- Micro-transforms video/audio to disrupt SynthID / visual hash matching
- Removes visible watermarks using FFmpeg delogo or crop
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

def run_cmd(cmd):
    """Run a shell command and return stdout/stderr."""
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=True)
    if result.returncode != 0:
        print(f"[ERROR] Command failed:\n{cmd}\n{result.stderr}", file=sys.stderr)
        return False, result.stderr
    return True, result.stdout

def probe_video(video_path):
    """Retrieve video dimensions, duration, and stream info using ffprobe."""
    cmd = f'ffprobe -v quiet -print_format json -show_streams -show_format "{video_path}"'
    success, out = run_cmd(cmd)
    if not success or not out:
        return None
    try:
        data = json.loads(out)
        v_stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
        if not v_stream:
            return None
        width = int(v_stream.get("width", 0))
        height = int(v_stream.get("height", 0))
        return {
            "width": width,
            "height": height,
            "duration": float(data.get("format", {}).get("duration", 0)),
            "streams": data.get("streams", [])
        }
    except Exception as e:
        print(f"[WARN] Failed to parse ffprobe json: {e}", file=sys.stderr)
        return None

def calculate_delogo_box(width, height, position="bottom-right"):
    """
    Compute estimated bounding box for Google Flow / Veo watermark based on resolution and corner.
    Typically watermarks take up ~8-12% of width and ~4-6% of height near corners.
    """
    w_box = max(60, int(width * 0.12))
    h_box = max(40, int(height * 0.05))
    margin_x = int(width * 0.02)
    margin_y = int(height * 0.02)

    if position == "bottom-right":
        x = width - w_box - margin_x
        y = height - h_box - margin_y
    elif position == "bottom-left":
        x = margin_x
        y = height - h_box - margin_y
    elif position == "top-right":
        x = width - w_box - margin_x
        y = margin_y
    elif position == "top-left":
        x = margin_x
        y = margin_y
    else:
        x = width - w_box - margin_x
        y = height - h_box - margin_y

    return x, y, w_box, h_box

def clean_video(
    input_file: str,
    output_file: str,
    mode: str = "bypass-ai",
    delogo_pos: str = "bottom-right",
    custom_delogo: str = None,
    speed: float = 1.02,
    zoom: float = 1.02
):
    """
    Main cleaning routine.
    modes:
      - 'strip-only': Only strip metadata (-map_metadata -1) without heavy filter.
      - 'delogo': Remove visible corner watermark with FFmpeg delogo filter + strip metadata.
      - 'bypass-ai': Micro-transform (slight zoom, speed, color shift) to disrupt SynthID and strip metadata.
      - 'full': delogo + bypass-ai combined.
    """
    in_path = Path(input_file).resolve()
    out_path = Path(output_file).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    info = probe_video(str(in_path))
    if not info:
        print(f"[ERROR] Could not probe video: {in_path}")
        return False

    width = info["width"]
    height = info["height"]
    has_audio = any(s.get("codec_type") == "audio" for s in info["streams"])

    vfilters = []
    afilters = []

    # 1. Delogo Filter
    if mode in ("delogo", "full"):
        if custom_delogo:
            # format expected: x:y:w:h
            try:
                dx, dy, dw, dh = map(int, custom_delogo.split(":"))
                vfilters.append(f"delogo=x={dx}:y={dy}:w={dw}:h={dh}")
            except ValueError:
                print(f"[WARN] Invalid custom delogo '{custom_delogo}', falling back to auto position.")
                dx, dy, dw, dh = calculate_delogo_box(width, height, delogo_pos)
                vfilters.append(f"delogo=x={dx}:y={dy}:w={dw}:h={dh}")
        else:
            dx, dy, dw, dh = calculate_delogo_box(width, height, delogo_pos)
            vfilters.append(f"delogo=x={dx}:y={dy}:w={dw}:h={dh}")

    # 2. AI Detection Bypass Filters (SynthID disruption)
    if mode in ("bypass-ai", "full"):
        # Micro zoom & center crop to shift pixel grid
        scaled_w = int(width * zoom)
        scaled_h = int(height * zoom)
        # Ensure even numbers
        scaled_w = scaled_w if scaled_w % 2 == 0 else scaled_w + 1
        scaled_h = scaled_h if scaled_h % 2 == 0 else scaled_h + 1

        vfilters.append(f"scale={scaled_w}:{scaled_h}")
        vfilters.append(f"crop={width}:{height}")
        
        # Subtle color adjustment (contrast +1%, brightness +0.5%)
        vfilters.append("eq=contrast=1.01:brightness=0.005")

        # Subtle speed shift (1.02x)
        pts_factor = round(1.0 / speed, 4)
        vfilters.append(f"setpts={pts_factor}*PTS")
        
        if has_audio:
            afilters.append(f"atempo={speed}")

    # Build ffmpeg command
    cmd_parts = [
        'ffmpeg -y',
        f'-i "{in_path}"',
        '-map_metadata -1',
        '-map_chapters -1'
    ]

    if vfilters:
        vf_str = ",".join(vfilters)
        cmd_parts.append(f'-vf "{vf_str}"')
        cmd_parts.append('-c:v libx264 -crf 18 -preset fast')
    else:
        # If strip-only, fast re-encode to drop bitstream metadata & tags
        cmd_parts.append('-c:v libx264 -crf 18 -preset fast')

    if has_audio:
        if afilters:
            af_str = ",".join(afilters)
            cmd_parts.append(f'-af "{af_str}"')
            cmd_parts.append('-c:a aac -b:a 192k')
        else:
            cmd_parts.append('-c:a aac -b:a 192k')
    else:
        cmd_parts.append('-an')

    cmd_parts.append(f'"{out_path}"')
    full_cmd = " ".join(cmd_parts)

    print(f"[INFO] Executing cleaning mode '{mode}' on: {in_path.name}")
    success, err = run_cmd(full_cmd)
    if success and out_path.exists() and out_path.stat().st_size > 0:
        print(f"[SUCCESS] Cleaned video saved to: {out_path}")
        return True
    else:
        print(f"[FAIL] Failed to process video: {err}")
        return False

def main():
    parser = argparse.ArgumentParser(description="Flow Video Cleaner & AI Watermark Remover")
    parser.add_argument("-i", "--input", required=True, help="Input video file or directory")
    parser.add_argument("-o", "--output", help="Output video file or directory")
    parser.add_argument(
        "-m", "--mode",
        choices=["bypass-ai", "delogo", "full", "strip-only"],
        default="bypass-ai",
        help="Cleaning mode: bypass-ai (default), delogo, full, or strip-only"
    )
    parser.add_argument(
        "-p", "--position",
        choices=["bottom-right", "bottom-left", "top-right", "top-left"],
        default="bottom-right",
        help="Watermark position for delogo filter (default: bottom-right)"
    )
    parser.add_argument(
        "--delogo-box",
        help="Custom delogo bounding box 'x:y:w:h' (e.g. 900:1800:150:80)"
    )
    parser.add_argument("--speed", type=float, default=1.02, help="Speed multiplier (default: 1.02)")
    parser.add_argument("--zoom", type=float, default=1.02, help="Zoom multiplier (default: 1.02)")

    args = parser.parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        print(f"[ERROR] Input not found: {input_path}")
        sys.exit(1)

    if input_path.is_file():
        out_file = args.output
        if not out_file:
            out_file = input_path.parent / f"{input_path.stem}_cleaned{input_path.suffix}"
        clean_video(
            str(input_path),
            str(out_file),
            mode=args.mode,
            delogo_pos=args.position,
            custom_delogo=args.delogo_box,
            speed=args.speed,
            zoom=args.zoom
        )
    elif input_path.is_dir():
        out_dir = Path(args.output) if args.output else input_path / "cleaned"
        out_dir.mkdir(parents=True, exist_ok=True)
        video_exts = {".mp4", ".mov", ".mkv", ".webm"}
        files = [f for f in input_path.iterdir() if f.is_file() and f.suffix.lower() in video_exts]
        print(f"[INFO] Found {len(files)} video(s) in {input_path}")
        for f in files:
            out_f = out_dir / f"{f.stem}_cleaned{f.suffix}"
            clean_video(
                str(f),
                str(out_f),
                mode=args.mode,
                delogo_pos=args.position,
                custom_delogo=args.delogo_box,
                speed=args.speed,
                zoom=args.zoom
            )

if __name__ == "__main__":
    main()
