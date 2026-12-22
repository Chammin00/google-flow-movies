#!/usr/bin/env python3
"""
Assemble-HellsParadiseToad.py

MAPPA-style 2D anime sakuga mastering pipeline for:
  HELL'S PARADISE: SHINOBI OF THE BLOOMING CAP (地獄楽：キノコ忍法帖)

Features:
  - Builds a 2x4 storyboard_sheet.png from canonical keyframes.
  - Processes all 8 Google Flow 2D anime clips with tight trimming, kinetic speed-ramping,
    1080p ink-preserving sharpening, 2-4 frame hit-stops, MAPPA B&W / crimson ink impact
    frames, chromatic flash, and damped camera shake.
  - Synthesizes a 148 BPM Hirajoshi-scale Taiko + Shamisen + Shakuhachi + Sub-Bass anime
    combat score synced to exact shot impact timestamps, plus edge-tts Japanese shinobi
    dialogue with automatic BGM ducking.
  - Exports two-pass EBU R128 mastered (-14.0 LUFS, -1.0 dBTP) deliverables:
      * masters/HELLS_PARADISE_TOAD_JP_SUB.mp4
      * masters/HELLS_PARADISE_TOAD_CLEAN.mp4
      * publish/shorts/HELLS_PARADISE_TOAD_SHORT_9x16.mp4
      * publish/THUMBNAIL.png
      * publish/PUBLISH_MANIFEST.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRAMES_DIR = PROJECT_ROOT / "frames"
VIDEOS_DIR = PROJECT_ROOT / "videos"
AUDIO_DIR = PROJECT_ROOT / "audio"
MASTERS_DIR = PROJECT_ROOT / "masters"
PUBLISH_DIR = PROJECT_ROOT / "publish"
SHORTS_DIR = PUBLISH_DIR / "shorts"
SHOTS_PATH = PROJECT_ROOT / "shots.json"

WIDTH, HEIGHT = 1920, 1080
FPS = 24
SR = 48000
TARGET_LUFS = -14.0
TARGET_TP = -1.0

FONT_IMPACT = r"C:\Windows\Fonts\impact.ttf"
FONT_JP_BOLD = r"C:\Windows\Fonts\YuGothB.ttc"
FONT_DISPLAY = r"C:\Windows\Fonts\bahnschrift.ttf"


def load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    if Path(path).is_file():
        return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def run_cmd(cmd: List[str], desc: str) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed ({desc}):\n{' '.join(cmd)}\n{proc.stderr}")
    return proc


def probe_media(path: Path) -> Dict[str, Any]:
    pr = run_cmd(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        f"ffprobe {path.name}",
    )
    info = json.loads(pr.stdout)
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), {})
    ln = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
            "-af", f"loudnorm=I={TARGET_LUFS:.1f}:TP={TARGET_TP:.1f}:LRA=11:print_format=json",
            "-f", "null", os.devnull,
        ],
        capture_output=True, text=True, check=False,
    )
    m = re.search(r'\{\s*"input_i"\s*:.*?\}', ln.stderr, flags=re.DOTALL)
    ld = json.loads(m.group(0)) if m else {}
    return {
        "path": str(path),
        "duration_sec": round(float(info["format"]["duration"]), 3),
        "width": int(v.get("width", 0)),
        "height": int(v.get("height", 0)),
        "fps": v.get("r_frame_rate", ""),
        "pix_fmt": v.get("pix_fmt", ""),
        "sample_rate": int(a.get("sample_rate", 0)) if a else 0,
        "channels": int(a.get("channels", 0)) if a else 0,
        "integrated_lufs": float(ld["input_i"]) if "input_i" in ld else None,
        "true_peak_dbtp": float(ld["input_tp"]) if "input_tp" in ld else None,
        "size_bytes": path.stat().st_size,
    }


def build_storyboard_sheet(shots: List[Dict[str, Any]], out_path: Path) -> None:
    cols, rows = 4, 2
    tile_w, tile_h = 640, 360
    pad = 16
    header_h = 70
    canvas_w = cols * tile_w + (cols + 1) * pad
    canvas_h = header_h + rows * (tile_h + 36) + (rows + 1) * pad
    canvas = Image.new("RGB", (canvas_w, canvas_h), (14, 12, 16))
    draw = ImageDraw.Draw(canvas)
    f_title = load_font(FONT_JP_BOLD, 30)
    f_lbl = load_font(FONT_DISPLAY, 20)
    draw.text((pad, 18), "HELL'S PARADISE: SHINOBI OF THE BLOOMING CAP  //  地獄楽：キノコ忍法帖", fill=(245, 225, 195), font=f_title)

    for idx, sh in enumerate(shots[:8]):
        r, c = divmod(idx, cols)
        x = pad + c * (tile_w + pad)
        y = header_h + pad + r * (tile_h + 36 + pad)
        kf = PROJECT_ROOT / sh["keyframe"]
        if kf.is_file():
            im = Image.open(kf).convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
            canvas.paste(im, (x, y))
        draw.rectangle([x, y, x + tile_w, y + tile_h], outline=(190, 55, 55), width=2)
        draw.text((x + 6, y + tile_h + 6), f"{sh['id'].upper()} — {sh['title']}", fill=(235, 225, 210), font=f_lbl)

    canvas.save(out_path)


def build_thumbnail(shots: List[Dict[str, Any]], out_path: Path) -> None:
    src = PROJECT_ROOT / shots[7]["keyframe"]
    if not src.is_file():
        src = PROJECT_ROOT / shots[0]["keyframe"]
    im = Image.open(src).convert("RGBA").resize((1920, 1080), Image.Resampling.LANCZOS)
    overlay = Image.new("RGBA", im.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for y in range(740, 1080):
        a = int(215 * ((y - 740) / 340.0) ** 1.2)
        od.line([(0, y), (1920, y)], fill=(12, 6, 10, a))
    im = Image.alpha_composite(im, overlay).convert("RGB")
    draw = ImageDraw.Draw(im)
    f_main = load_font(FONT_IMPACT, 108)
    f_jp = load_font(FONT_JP_BOLD, 46)
    txt = "HELL'S PARADISE: TOAD & TOADETTE"
    draw.text((84, 836), txt, fill=(10, 5, 8), font=f_main)
    draw.text((78, 830), txt, fill=(255, 240, 215), font=f_main)
    sub = "地獄楽：キノコ忍法帖  //  MAPPA SAKUGA EDITION"
    draw.text((84, 962), sub, fill=(10, 5, 8), font=f_jp)
    draw.text((80, 958), sub, fill=(245, 92, 68), font=f_jp)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.save(out_path)


def sharpen_anime_frame(bgr: np.ndarray) -> np.ndarray:
    """Crisp ink-preserving unsharp mask + subtle MAPPA warm-crimson contrast."""
    blur = cv2.GaussianBlur(bgr, (0, 0), 1.2)
    sharp = cv2.addWeighted(bgr, 1.38, blur, -0.38, 0)
    # Gentle S-curve contrast pop
    f = sharp.astype(np.float32) / 255.0
    f = np.clip((f - 0.5) * 1.07 + 0.5, 0.0, 1.0)
    # Subtle warm highlight tint
    f[:, :, 2] = np.clip(f[:, :, 2] * 1.03, 0.0, 1.0)
    return (f * 255.0).astype(np.uint8)


def make_impact_frame(bgr: np.ndarray, mode: str, invert: bool = False) -> np.ndarray:
    """Create stylized MAPPA B&W or crimson-ink sakuga impact frame."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 70, 170)
    _, thresh = cv2.threshold(gray, 128, 255, cv2.THRESH_BINARY)
    if invert:
        thresh = 255 - thresh
    ink = cv2.bitwise_and(thresh, 255 - cv2.dilate(edges, np.ones((2, 2), np.uint8)))
    if mode == "crimson":
        out = np.zeros_like(bgr)
        # Black ink lines + vivid crimson highlights + white hot core
        out[:, :, 2] = np.where(ink > 128, 245, 18)
        out[:, :, 1] = np.where(ink > 220, 48, 8)
        out[:, :, 0] = np.where(ink > 220, 42, 12)
        if invert:
            out[:, :, 2] = np.where(ink > 128, 255, 190)
            out[:, :, 1] = np.where(ink > 128, 245, 20)
            out[:, :, 0] = np.where(ink > 128, 230, 20)
        return out
    # High-contrast B&W ink impact frame
    out = cv2.cvtColor(ink, cv2.COLOR_GRAY2BGR)
    return out


def apply_chromatic_and_shake(bgr: np.ndarray, dx: int, dy: int, chroma: int = 0) -> np.ndarray:
    h, w = bgr.shape[:2]
    if chroma > 0:
        b, g, r = cv2.split(bgr)
        r_s = np.roll(r, chroma, axis=1)
        b_s = np.roll(b, -chroma, axis=1)
        bgr = cv2.merge([b_s, g, r_s])
    if dx != 0 or dy != 0:
        M = np.float32([[1, 0, dx], [0, 1, dy]])
        bgr = cv2.warpAffine(bgr, M, (w, h), borderMode=cv2.BORDER_REFLECT_101)
    return bgr


def draw_title_overlay(bgr: np.ndarray, alpha: float) -> np.ndarray:
    if alpha <= 0.01:
        return bgr
    pil = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).convert("RGBA")
    ov = Image.new("RGBA", pil.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    f_main = load_font(FONT_IMPACT, 86)
    f_jp = load_font(FONT_JP_BOLD, 42)
    a_int = int(255 * alpha)
    title = "HELL'S PARADISE: SHINOBI OF THE BLOOMING CAP"
    sub = "地獄楽：キノコ忍法帖"
    tw = d.textlength(title, font=f_main)
    sw = d.textlength(sub, font=f_jp)
    cx = WIDTH // 2
    d.rectangle([0, 425, WIDTH, 635], fill=(10, 6, 10, int(155 * alpha)))
    d.text((cx - tw / 2 + 4, 454), title, fill=(0, 0, 0, a_int), font=f_main)
    d.text((cx - tw / 2, 450), title, fill=(255, 240, 215, a_int), font=f_main)
    d.text((cx - sw / 2 + 3, 558), sub, fill=(0, 0, 0, a_int), font=f_jp)
    d.text((cx - sw / 2, 555), sub, fill=(245, 88, 64, a_int), font=f_jp)
    out = Image.alpha_composite(pil, ov).convert("RGB")
    return cv2.cvtColor(np.array(out), cv2.COLOR_RGB2BGR)


def draw_subtitle(bgr: np.ndarray, speaker: str, text: str) -> np.ndarray:
    pil = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)).convert("RGBA")
    ov = Image.new("RGBA", pil.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    f_sub = load_font(FONT_DISPLAY, 44)
    f_spk = load_font(FONT_JP_BOLD, 28)
    line = f"{text}"
    tw = d.textlength(line, font=f_sub)
    sw = d.textlength(speaker.upper(), font=f_spk)
    pad_x = 34
    box_w = max(tw, sw) + pad_x * 2
    x0 = int((WIDTH - box_w) / 2)
    y0 = 918
    d.rounded_rectangle([x0, y0, x0 + box_w, y0 + 114], radius=12, fill=(10, 8, 12, 185), outline=(235, 85, 65, 210), width=2)
    d.text((WIDTH / 2 - sw / 2, y0 + 12), speaker.upper(), fill=(248, 168, 92, 255), font=f_spk)
    d.text((WIDTH / 2 - tw / 2 + 2, y0 + 50), line, fill=(0, 0, 0, 255), font=f_sub)
    d.text((WIDTH / 2 - tw / 2, y0 + 48), line, fill=(255, 250, 242, 255), font=f_sub)
    out = Image.alpha_composite(pil, ov).convert("RGB")
    return cv2.cvtColor(np.array(out), cv2.COLOR_RGB2BGR)


def render_shot_frames(
    shot: Dict[str, Any],
    shot_idx: int,
    burn_subs: bool,
    rng: np.random.Generator,
) -> Tuple[List[np.ndarray], Optional[float], List[Tuple[float, float, str, str]]]:
    vid_path = VIDEOS_DIR / f"{shot['id']}.mp4"
    cap = cv2.VideoCapture(str(vid_path))
    if not cap.isOpened():
        raise RuntimeError(f"Could not open video {vid_path}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    raw_frames: List[np.ndarray] = []
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        raw_frames.append(frame)
    cap.release()

    t_start = float(shot.get("trim_start", 0.0))
    t_end = float(shot.get("trim_end", len(raw_frames) / src_fps))
    i0 = max(0, min(len(raw_frames) - 1, int(round(t_start * src_fps))))
    i1 = max(i0 + 1, min(len(raw_frames), int(round(t_end * src_fps))))
    trimmed = raw_frames[i0:i1]

    speed = float(shot.get("playback_speed", 1.0))
    out_count = max(12, int(round((len(trimmed) / src_fps) / speed * FPS)))
    sampled: List[np.ndarray] = []
    for k in range(out_count):
        src_i = min(len(trimmed) - 1, int(round(k * (len(trimmed) - 1) / max(1, out_count - 1))))
        fr = cv2.resize(trimmed[src_i], (WIDTH, HEIGHT), interpolation=cv2.INTER_CUBIC)
        sampled.append(sharpen_anime_frame(fr))

    # Insert MAPPA impact frames + hit-stop + damped recoil shake
    impact_rel = shot.get("impact_time_rel")
    impact_style = shot.get("impact_style")
    hit_stop = int(shot.get("hit_stop_frames", 0))
    impact_actual_sec: Optional[float] = None

    final_frames: List[np.ndarray] = []
    impact_idx = -1
    if impact_rel is not None and impact_style:
        impact_idx = max(6, min(len(sampled) - 8, int(round(float(impact_rel) * FPS))))
        impact_actual_sec = impact_idx / float(FPS)

    for idx, fr in enumerate(sampled):
        if idx == impact_idx:
            if impact_style == "bw_double":
                final_frames.append(make_impact_frame(fr, "crimson", invert=False))
                final_frames.append(make_impact_frame(fr, "bw", invert=True))
                final_frames.append(make_impact_frame(fr, "bw", invert=False))
            else:
                final_frames.append(make_impact_frame(fr, impact_style, invert=False))
                final_frames.append(make_impact_frame(fr, impact_style, invert=True))
            for h in range(hit_stop):
                jx = int(rng.integers(-14, 15))
                jy = int(rng.integers(-10, 11))
                final_frames.append(apply_chromatic_and_shake(fr, jx, jy, chroma=10))
            continue

        # Damped recoil shake for 8 frames after impact
        if impact_idx >= 0 and 0 < (idx - impact_idx) <= 8:
            decay = 1.0 - (idx - impact_idx) / 9.0
            amp = max(2, int(22 * decay))
            dx = int(rng.integers(-amp, amp + 1))
            dy = int(rng.integers(-amp // 2 - 1, amp // 2 + 2))
            fr = apply_chromatic_and_shake(fr, dx, dy, chroma=int(8 * decay))
        final_frames.append(fr)

    # Apply subtle anime title card on shot_01 (first 2.4s)
    if shot_idx == 0:
        for i in range(min(len(final_frames), int(2.6 * FPS))):
            t = i / float(FPS)
            if t < 0.35:
                alpha = t / 0.35
            elif t < 1.95:
                alpha = 1.0
            else:
                alpha = max(0.0, 1.0 - (t - 1.95) / 0.65)
            final_frames[i] = draw_title_overlay(final_frames[i], alpha)

    # Subtle fade-out on final 0.8s of shot_08
    if shot_idx == 7:
        fade_n = int(0.8 * FPS)
        for k in range(fade_n):
            idx_f = len(final_frames) - fade_n + k
            if idx_f >= 0:
                fac = max(0.0, 1.0 - (k + 1) / float(fade_n))
                final_frames[idx_f] = (final_frames[idx_f].astype(np.float32) * fac).astype(np.uint8)

    # Subtitles
    sub_events: List[Tuple[float, float, str, str]] = []
    if burn_subs and shot.get("subtitles"):
        for sub in shot["subtitles"]:
            s0, s1 = float(sub["start_rel"]), float(sub["end_rel"])
            sub_events.append((s0, s1, sub["speaker"], sub["text"]))
            for i in range(len(final_frames)):
                t = i / float(FPS)
                if s0 <= t <= s1:
                    final_frames[i] = draw_subtitle(final_frames[i], sub["speaker"], sub["text"])

    return final_frames, impact_actual_sec, sub_events


def synthesize_sakuga_score(
    total_sec: float,
    impact_times: List[float],
    speech_windows: List[Tuple[float, float]],
    out_wav: Path,
) -> None:
    """Synthesize a 148 BPM Hirajoshi-scale Taiko + Shamisen + Sub-Bass anime score."""
    n_samples = int(math.ceil(total_sec * SR))
    t = np.arange(n_samples, dtype=np.float32) / float(SR)
    rng = np.random.default_rng(42)

    left = np.zeros(n_samples, dtype=np.float32)
    right = np.zeros(n_samples, dtype=np.float32)

    bpm = 148.0
    beat_sec = 60.0 / bpm
    step_sec = beat_sec / 2.0  # 8th notes

    # D Hirajoshi pentatonic frequencies (D, E, F, A, Bb)
    hirajoshi = [146.83, 164.81, 174.61, 220.00, 233.08, 293.66, 329.63, 349.23, 440.00, 466.16, 587.33]
    riff_pattern = [5, 7, 8, 7, 9, 8, 5, 3, 5, 8, 10, 9, 8, 7, 5, 4]

    # 1. Driving Taiko drums + rim clacks
    n_steps = int(total_sec / step_sec)
    for st in range(n_steps):
        start_i = int(st * step_sec * SR)
        if start_i >= n_samples:
            break
        beat_in_bar = st % 8
        # Heavy Taiko kick on 0, 3, 4, 6
        if beat_in_bar in (0, 3, 4, 6):
            dur = int(0.28 * SR)
            end_i = min(n_samples, start_i + dur)
            seg_t = np.arange(end_i - start_i, dtype=np.float32) / SR
            f0 = 108.0 if beat_in_bar in (0, 4) else 88.0
            freq = 44.0 + (f0 - 44.0) * np.exp(-seg_t * 22.0)
            phase = 2.0 * np.pi * np.cumsum(freq) / SR
            env = np.exp(-seg_t * 11.5)
            hit = (np.sin(phase) + 0.25 * np.sin(2.0 * phase)) * env * (0.48 if beat_in_bar == 0 else 0.36)
            left[start_i:end_i] += hit
            right[start_i:end_i] += hit
        # Sharp Japanese hyoshigi / wooden rim on 2, 5, 7
        if beat_in_bar in (2, 5, 7):
            dur = int(0.06 * SR)
            end_i = min(n_samples, start_i + dur)
            seg_t = np.arange(end_i - start_i, dtype=np.float32) / SR
            clack = (np.sin(2 * np.pi * 1420 * seg_t) * 0.5 + np.sin(2 * np.pi * 2180 * seg_t) * 0.35 + rng.normal(0, 0.2, len(seg_t))) * np.exp(-seg_t * 65.0) * 0.18
            pan = 0.65 if beat_in_bar == 2 else 0.35
            left[start_i:end_i] += clack * pan
            right[start_i:end_i] += clack * (1.0 - pan)

        # Shamisen aggressive pluck on every 8th note
        freq_s = hirajoshi[riff_pattern[st % len(riff_pattern)]]
        dur_s = int(0.22 * SR)
        end_i = min(n_samples, start_i + dur_s)
        seg_t = np.arange(end_i - start_i, dtype=np.float32) / SR
        # Sawari buzz + sharp metallic string decay
        pluck = (
            np.sin(2 * np.pi * freq_s * seg_t)
            + 0.6 * np.sin(2 * np.pi * freq_s * 2.0 * seg_t)
            + 0.35 * np.sin(2 * np.pi * freq_s * 3.0 * seg_t)
            + 0.18 * np.sin(2 * np.pi * freq_s * 5.0 * seg_t)
        ) * np.exp(-seg_t * 16.0) * 0.14
        pan_l = 0.42 + 0.16 * math.sin(st * 0.7)
        left[start_i:end_i] += pluck * pan_l
        right[start_i:end_i] += pluck * (1.0 - pan_l)

    # 2. Dark tense drone + eerie Shakuhachi breath overtone
    drone = (0.12 * np.sin(2 * np.pi * 73.42 * t) + 0.06 * np.sin(2 * np.pi * 110.0 * t)) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.35 * t))
    left += drone
    right += drone

    # 3. Impact-synced anime sub-bass booms + steel clash rings
    for imp_t in impact_times:
        s_i = max(0, int((imp_t - 0.08) * SR))
        # Pre-impact whoosh + sub-drop
        dur = int(0.85 * SR)
        e_i = min(n_samples, s_i + dur)
        seg_t = np.arange(e_i - s_i, dtype=np.float32) / SR
        boom_freq = 32.0 + 135.0 * np.exp(-seg_t * 14.0)
        boom = np.sin(2 * np.pi * np.cumsum(boom_freq) / SR) * np.exp(-seg_t * 4.2) * 0.82
        # Metallic anime slash shing
        shing = (
            np.sin(2 * np.pi * 2450 * seg_t) * 0.45
            + np.sin(2 * np.pi * 3890 * seg_t) * 0.35
            + rng.normal(0, 0.25, len(seg_t))
        ) * np.exp(-seg_t * 18.0) * 0.32
        left[s_i:e_i] += boom + shing * 0.9
        right[s_i:e_i] += boom + shing * 1.1

    # 4. Duck BGM smoothly during JP dialogue windows (-9 dB)
    duck = np.ones(n_samples, dtype=np.float32)
    for w0, w1 in speech_windows:
        a = max(0, int((w0 - 0.15) * SR))
        b = min(n_samples, int((w1 + 0.20) * SR))
        duck[a:b] = np.minimum(duck[a:b], 0.35)
    # Smooth duck envelope
    kernel = np.ones(int(0.08 * SR), dtype=np.float32) / int(0.08 * SR)
    duck = np.convolve(duck, kernel, mode="same")
    left *= duck
    right *= duck

    # Soft clip & normalize
    stereo = np.stack([left, right], axis=1)
    peak = float(np.max(np.abs(stereo))) + 1e-6
    stereo = np.tanh(stereo / peak * 1.25) * 0.85
    pcm = (np.clip(stereo, -1.0, 1.0) * 32767.0).astype(np.int16)

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


async def synth_jp_line(text: str, voice: str, out_mp3: Path) -> None:
    comm = edge_tts.Communicate(text=text, voice=voice, rate="+8%", pitch="+2Hz")
    await comm.save(str(out_mp3))


def build_voice_track(
    shots: List[Dict[str, Any]],
    shot_starts: List[float],
    total_sec: float,
    out_wav: Path,
) -> List[Tuple[float, float]]:
    """Synthesize Japanese shinobi voice lines and place them on a stereo timeline."""
    n_samples = int(math.ceil(total_sec * SR))
    buf = np.zeros((n_samples, 2), dtype=np.float32)
    speech_windows: List[Tuple[float, float]] = []

    jp_lines: List[Tuple[float, str, str]] = [
        # (shot_index, rel_offset, voice, jp_text)
    ]
    for idx, sh in enumerate(shots):
        dlg = sh.get("dialogue_jp")
        if not dlg:
            continue
        parts = [p.strip() for p in dlg.split("/") if p.strip()]
        subs = sh.get("subtitles", [])
        for p_i, p_txt in enumerate(parts):
            rel_t = float(subs[p_i]["start_rel"]) if p_i < len(subs) else (0.2 + p_i * 2.2)
            spk = subs[p_i]["speaker"].lower() if p_i < len(subs) else ("toadette" if p_i == 1 else "toad")
            voice = "ja-JP-NanamiNeural" if "toadette" in spk else "ja-JP-KeitaNeural"
            jp_lines.append((shot_starts[idx] + rel_t, voice, p_txt))

    with tempfile.TemporaryDirectory() as td:
        for k, (abs_t, voice, txt) in enumerate(jp_lines):
            mp3_p = Path(td) / f"line_{k}.mp3"
            wav_p = Path(td) / f"line_{k}.wav"
            asyncio.run(synth_jp_line(txt, voice, mp3_p))
            run_cmd(
                ["ffmpeg", "-y", "-i", str(mp3_p), "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(wav_p)],
                f"decode tts {k}",
            )
            with wave.open(str(wav_p), "rb") as wf:
                raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
                arr = raw.reshape(-1, 2)
            s_i = max(0, int(abs_t * SR))
            e_i = min(n_samples, s_i + len(arr))
            if e_i > s_i:
                buf[s_i:e_i] += arr[: e_i - s_i] * 1.15
                speech_windows.append((abs_t, abs_t + (e_i - s_i) / float(SR)))

    pcm = (np.clip(buf, -1.0, 1.0) * 32767.0).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())
    return speech_windows


def mux_and_master(video_raw: Path, score_wav: Path, voice_wav: Path, out_mp4: Path) -> None:
    """Mix score + JP voices and apply two-pass EBU R128 loudness normalization (-14 LUFS)."""
    with tempfile.TemporaryDirectory() as td:
        mix_wav = Path(td) / "mix.wav"
        run_cmd(
            [
                "ffmpeg", "-y",
                "-i", str(score_wav),
                "-i", str(voice_wav),
                "-filter_complex", "[0:a]volume=0.88[bgm];[1:a]volume=1.25[vox];[bgm][vox]amix=inputs=2:duration=first:dropout_transition=0,alimiter=limit=0.95[out]",
                "-map", "[out]", "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(mix_wav),
            ],
            "mix score + voice",
        )
        # Pass 1 measure
        p1 = subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-nostats", "-i", str(mix_wav),
                "-af", f"loudnorm=I={TARGET_LUFS:.1f}:TP={TARGET_TP:.1f}:LRA=11:print_format=json",
                "-f", "null", os.devnull,
            ],
            capture_output=True, text=True, check=False,
        )
        m = re.search(r'\{\s*"input_i"\s*:.*?\}', p1.stderr, flags=re.DOTALL)
        ld = json.loads(m.group(0)) if m else {}
        ln_filter = (
            f"loudnorm=I={TARGET_LUFS:.1f}:TP={TARGET_TP:.1f}:LRA=11:linear=true:"
            f"measured_I={ld.get('input_i', -16)}:measured_TP={ld.get('input_tp', -1.5)}:"
            f"measured_LRA={ld.get('input_lra', 8)}:measured_thresh={ld.get('input_thresh', -26)}:"
            f"offset={ld.get('target_offset', 0)}"
        )
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        run_cmd(
            [
                "ffmpeg", "-y",
                "-i", str(video_raw),
                "-i", str(mix_wav),
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "256k", "-ar", str(SR), "-ac", "2",
                "-af", ln_filter,
                "-shortest", "-movflags", "+faststart",
                str(out_mp4),
            ],
            f"master {out_mp4.name}",
        )


def build_vertical_short(jp_sub_master: Path, out_short: Path) -> None:
    """Create a punchy ~24s 9:16 vertical sakuga YouTube Short from the action peak."""
    out_short.parent.mkdir(parents=True, exist_ok=True)
    # Use a crisp center-crop + blurred atmospheric letterbox hybrid or dynamic 9:16 crop with top/bottom anime title framing
    vf = (
        "split=2[bg][fg];"
        "[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=24:6,eq=brightness=-0.16:saturation=1.2[bgb];"
        "[fg]crop=1080:1080:(iw-1080)/2:0,scale=1080:1080[fgc];"
        "[bgb][fgc]overlay=0:420"
    )
    # Grab high-action span from ~9s to ~33s (24s)
    run_cmd(
        [
            "ffmpeg", "-y",
            "-ss", "8.5", "-t", "24.5",
            "-i", str(jp_sub_master),
            "-vf", vf,
            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "256k", "-ar", str(SR), "-ac", "2",
            "-movflags", "+faststart",
            str(out_short),
        ],
        "build 9:16 vertical short",
    )


def write_frames_to_mp4(frames: List[np.ndarray], out_path: Path) -> None:
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{WIDTH}x{HEIGHT}", "-pix_fmt", "bgr24", "-r", str(FPS),
        "-i", "-",
        "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-pix_fmt", "yuv420p",
        str(out_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    for fr in frames:
        proc.stdin.write(fr.tobytes())
    proc.stdin.close()
    err = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
    rc = proc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg rawvideo encode failed:\n{err}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--storyboard-only", action="store_true")
    args = parser.parse_args()

    manifest = json.loads(SHOTS_PATH.read_text(encoding="utf-8"))
    shots = manifest["shots"]

    build_storyboard_sheet(shots, PROJECT_ROOT / "storyboard_sheet.png")
    build_thumbnail(shots, PUBLISH_DIR / "THUMBNAIL.png")
    if args.storyboard_only:
        print("Built storyboard_sheet.png and publish/THUMBNAIL.png")
        return

    rng = np.random.default_rng(2026)
    all_frames_sub: List[np.ndarray] = []
    all_frames_clean: List[np.ndarray] = []
    shot_starts: List[float] = []
    impact_times: List[float] = []

    for idx, sh in enumerate(shots):
        shot_starts.append(len(all_frames_sub) / float(FPS))
        rng_sub = np.random.default_rng(1000 + idx)
        rng_cln = np.random.default_rng(1000 + idx)
        fr_sub, imp_rel, _ = render_shot_frames(sh, idx, burn_subs=True, rng=rng_sub)
        fr_cln, _, _ = render_shot_frames(sh, idx, burn_subs=False, rng=rng_cln)
        if imp_rel is not None:
            impact_times.append(shot_starts[-1] + imp_rel)
        all_frames_sub.extend(fr_sub)
        all_frames_clean.extend(fr_cln)

    total_sec = len(all_frames_sub) / float(FPS)
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    voice_wav = AUDIO_DIR / "jp_voices.wav"
    score_wav = AUDIO_DIR / "hells_paradise_score.wav"
    speech_windows = build_voice_track(shots, shot_starts, total_sec, voice_wav)
    synthesize_sakuga_score(total_sec, impact_times, speech_windows, score_wav)

    with tempfile.TemporaryDirectory() as td:
        raw_sub = Path(td) / "raw_sub.mp4"
        raw_cln = Path(td) / "raw_cln.mp4"
        write_frames_to_mp4(all_frames_sub, raw_sub)
        write_frames_to_mp4(all_frames_clean, raw_cln)

        jp_sub_mp4 = MASTERS_DIR / "HELLS_PARADISE_TOAD_JP_SUB.mp4"
        clean_mp4 = MASTERS_DIR / "HELLS_PARADISE_TOAD_CLEAN.mp4"
        short_mp4 = SHORTS_DIR / "HELLS_PARADISE_TOAD_SHORT_9x16.mp4"

        mux_and_master(raw_sub, score_wav, voice_wav, jp_sub_mp4)
        mux_and_master(raw_cln, score_wav, voice_wav, clean_mp4)
        build_vertical_short(jp_sub_mp4, short_mp4)

    summary = {
        "title": manifest["title"],
        "subtitle_jp": manifest["subtitle_jp"],
        "impact_timestamps_sec": [round(x, 3) for x in impact_times],
        "deliverables": {
            "jp_sub": probe_media(jp_sub_mp4),
            "clean": probe_media(clean_mp4),
            "short_9x16": probe_media(short_mp4),
            "storyboard": str(PROJECT_ROOT / "storyboard_sheet.png"),
            "thumbnail": str(PUBLISH_DIR / "THUMBNAIL.png"),
            "score": str(score_wav),
        },
    }
    (PUBLISH_DIR / "PUBLISH_MANIFEST.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
