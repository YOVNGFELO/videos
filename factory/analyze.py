"""Análisis de fuentes: transcripción, escenas, energía de audio, beats y caras."""
from __future__ import annotations

import json
import re
import wave
from pathlib import Path
from typing import Any

import numpy as np

from .db import DB, loads
from .log import get_logger
from .media import run

log = get_logger("analyze")


# ---------------- audio ----------------
def load_wav_mono(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        n = w.getnframes()
        ch = w.getnchannels()
        raw = w.readframes(n)
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, sr


def energy_curve(samples: np.ndarray, sr: int, hop_s: float = 0.5) -> list[float]:
    hop = max(1, int(sr * hop_s))
    n = len(samples) // hop
    if n == 0:
        return []
    frames = samples[: n * hop].reshape(n, hop)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)
    return [round(float(x), 2) for x in db]


def silences(curve: list[float], hop_s: float = 0.5, thresh_db: float = -42,
             min_len_s: float = 0.8) -> list[tuple[float, float]]:
    out, start = [], None
    for i, v in enumerate(curve + [0.0]):
        if v < thresh_db and start is None:
            start = i
        elif v >= thresh_db and start is not None:
            if (i - start) * hop_s >= min_len_s:
                out.append((start * hop_s, i * hop_s))
            start = None
    return out


def beats(path: Path) -> dict[str, Any]:
    try:
        import librosa
    except ImportError:
        return {"tempo": None, "beats": []}
    y, sr = librosa.load(str(path), sr=22050, mono=True)
    tempo, frames = librosa.beat.beat_track(y=y, sr=sr)
    times = librosa.frames_to_time(frames, sr=sr)
    tempo_v = float(np.atleast_1d(tempo)[0]) if tempo is not None else None
    return {"tempo": round(tempo_v, 1) if tempo_v else None,
            "beats": [round(float(t), 3) for t in times]}


# ---------------- vídeo ----------------
def scene_changes(video: Path, threshold: float = 0.32) -> list[float]:
    p = run(["ffmpeg", "-hide_banner", "-i", str(video), "-vf",
             f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"])
    return [round(float(m), 3) for m in re.findall(r"pts_time:([\d.]+)", p.stderr)]


def face_track(video: Path, every_s: float = 0.5, max_samples: int = 2000) -> list[dict]:
    """Centro horizontal (0-1) de la cara principal a lo largo del tiempo."""
    try:
        import cv2
    except ImportError:
        return []
    if not hasattr(cv2, "CascadeClassifier") or not hasattr(cv2, "data"):
        log.warning("OpenCV sin CascadeClassifier (¿OpenCV 5?): reencuadre centrado")
        return []
    cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    if not cascade_path.exists():
        return []
    cascade = cv2.CascadeClassifier(str(cascade_path))
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, int(round(fps * every_s)))
    out, idx = [], 0
    while len(out) < max_samples:
        ok = cap.grab()
        if not ok:
            break
        if idx % step == 0:
            ok, frame = cap.retrieve()
            if not ok:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = cascade.detectMultiScale(gray, 1.15, 5, minSize=(40, 40))
            if len(faces):
                x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
                out.append({"t": round(idx / fps, 2), "cx": round((x + w / 2) / frame.shape[1], 3),
                            "size": round(w / frame.shape[1], 3)})
        idx += 1
    cap.release()
    return out


# ---------------- transcripción ----------------
_WHISPER = {}


def transcribe(audio: Path, model_name: str = "small", compute_type: str = "int8",
               language: str = "es") -> dict[str, Any]:
    from faster_whisper import WhisperModel
    key = (model_name, compute_type)
    if key not in _WHISPER:
        _WHISPER[key] = WhisperModel(model_name, device="cpu", compute_type=compute_type)
    segs, info = _WHISPER[key].transcribe(str(audio), language=language, word_timestamps=True,
                                          vad_filter=True)
    words, segments = [], []
    for s in segs:
        segments.append({"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()})
        for w in s.words or []:
            words.append({"w": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3)})
    return {"language": info.language, "segments": segments, "words": words}


# ---------------- orquestación ----------------
def analyze_source(cfg, db: DB, source_id: int, do_transcribe: bool = True,
                   transcriber=None) -> dict[str, Any]:
    r = db.one("SELECT * FROM sources WHERE id=?", (source_id,))
    if r is None:
        raise ValueError(f"Fuente {source_id} no existe")
    result: dict[str, Any] = loads(r["analysis_json"], {}) or {}
    video = Path(r["proxy_path"]) if r["proxy_path"] else (Path(r["path"]) if r["media_type"] == "video" else None)
    audio = Path(r["audio_path"]) if r["audio_path"] else None
    try:
        if audio and audio.exists():
            s, sr = load_wav_mono(audio)
            curve = energy_curve(s, sr)
            result["energy"] = {"hop_s": 0.5, "db": curve}
            result["silences"] = silences(curve)
            if r["kind"] in ("catalog", "asset_music"):
                result["beats"] = beats(audio)
            if do_transcribe and r["kind"] in ("own", "catalog", "voice"):
                fn = transcriber or (lambda a: transcribe(
                    a, cfg.get("performance.whisper_model", "small"),
                    cfg.get("performance.whisper_compute_type", "int8"), cfg.get("language", "es")))
                result["transcript"] = fn(audio)
        if video and video.exists():
            result["scenes"] = scene_changes(video)
            result["faces"] = face_track(video)
        db.update("sources", "id", source_id, {"analysis_json": json.dumps(result),
                                               "status": "analyzed"})
        db.event("info", "analyze", "análisis completo", ref=str(source_id))
    except Exception as e:
        log.exception("Error analizando %s", source_id)
        db.update("sources", "id", source_id, {"status": "error"})
        db.event("error", "analyze", str(e)[:500], ref=str(source_id))
        raise
    return result
