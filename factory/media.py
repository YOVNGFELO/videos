"""Utilidades FFmpeg/ffprobe, hashing y selección de codificador."""
from __future__ import annotations

import hashlib
import json
import platform
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

from .log import get_logger

log = get_logger("media")


class MediaError(RuntimeError):
    pass


def require_binaries() -> None:
    for b in ("ffmpeg", "ffprobe"):
        if not shutil.which(b):
            raise MediaError(f"No se encontró '{b}'. En Mac: brew install ffmpeg")


def sha256_file(path: Path, chunk: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def run(cmd: list[str], timeout: int | None = None,
        cwd: Path | str | None = None) -> subprocess.CompletedProcess:
    log.debug("RUN %s", " ".join(cmd))
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    if p.returncode != 0:
        tail = (p.stderr or "")[-2000:]
        raise MediaError(f"Falló {' '.join(cmd[:3])}…\n{tail}")
    return p


def ffprobe(path: Path) -> dict[str, Any]:
    p = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format",
             "-show_streams", str(path)])
    data = json.loads(p.stdout)
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"
              and s.get("disposition", {}).get("attached_pic", 0) == 0), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    fps = None
    if v and v.get("avg_frame_rate") and v["avg_frame_rate"] != "0/0":
        n, d = v["avg_frame_rate"].split("/")
        fps = round(float(n) / float(d), 3) if float(d) else None
    dur = data.get("format", {}).get("duration")
    width, height = (v.get("width"), v.get("height")) if v else (None, None)
    rot = 0
    if v:
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rot = int(sd["rotation"])
        rot = int(v.get("tags", {}).get("rotate", rot))
        if abs(rot) in (90, 270):
            width, height = height, width
    return {
        "duration_s": float(dur) if dur else None,
        "width": width, "height": height, "fps": fps,
        "has_audio": a is not None,
        "video_codec": v.get("codec_name") if v else None,
        "audio_codec": a.get("codec_name") if a else None,
        "audio_rate": int(a["sample_rate"]) if a and a.get("sample_rate") else None,
        "format": data.get("format", {}).get("format_name"),
    }


@lru_cache(maxsize=1)
def available_encoders() -> set[str]:
    p = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True)
    out = set()
    for line in p.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("V"):
            out.add(parts[1])
    return out


def video_encoder_args(cfg) -> list[str]:
    """Argumentos de codificación de vídeo de alta calidad según la máquina."""
    choice = cfg.get("encoder.video", "auto")
    if choice == "auto":
        if platform.system() == "Darwin" and "h264_videotoolbox" in available_encoders():
            choice = "h264_videotoolbox"
        else:
            choice = "libx264"
    if choice == "h264_videotoolbox":
        br = cfg.get("encoder.videotoolbox_bitrate", "14M")
        return ["-c:v", "h264_videotoolbox", "-b:v", br, "-maxrate", br,
                "-profile:v", "high", "-pix_fmt", "yuv420p", "-allow_sw", "1"]
    return ["-c:v", "libx264", "-preset", cfg.get("encoder.x264_preset", "medium"),
            "-crf", str(cfg.get("encoder.x264_crf", 18)), "-profile:v", "high",
            "-pix_fmt", "yuv420p"]


def audio_encoder_args(cfg) -> list[str]:
    return ["-c:a", "aac", "-b:a", cfg.get("output.audio_bitrate", "320k"),
            "-ar", str(cfg.get("output.audio_rate", 48000)), "-ac", "2"]


def make_proxy(src: Path, dst: Path, height: int = 480) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", f"scale=-2:{height}",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
         "-c:a", "aac", "-b:a", "96k", "-ac", "1", str(dst)])
    return dst


def extract_analysis_audio(src: Path, dst: Path, rate: int = 16000) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vn", "-ac", "1",
         "-ar", str(rate), "-c:a", "pcm_s16le", str(dst)])
    return dst


def extract_frame(src: Path, t: float, dst: Path, width: int | None = None) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    vf = ["-vf", f"scale={width}:-2"] if width else []
    run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t:.3f}", "-i", str(src),
         "-frames:v", "1", *vf, str(dst)])
    return dst


def find_font(cfg) -> tuple[str, Path | None]:
    """Devuelve (nombre de familia, carpeta de fuentes) para libass."""
    fonts_dir = cfg.media_dir("assets/fonts")
    wanted = cfg.get("style.font", "Montserrat-ExtraBold")
    if fonts_dir.exists():
        for f in fonts_dir.iterdir():
            if f.suffix.lower() in (".ttf", ".otf") and wanted.split("-")[0].lower() in f.name.lower():
                return wanted.split("-")[0], fonts_dir
    return cfg.get("style.font_fallback", "DejaVu Sans"), (fonts_dir if fonts_dir.exists() else None)
