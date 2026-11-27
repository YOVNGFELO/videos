"""Voz sintética opcional con ElevenLabs (DESACTIVADA por defecto: consume créditos de tu plan).

Activar en config/factory.local.yaml:
  voice: {provider: elevenlabs, voice_id: "<id de una voz tuya o de la biblioteca>"}
y la clave en config/.env: ELEVENLABS_API_KEY=...
Nunca se clona la voz de terceros (artistas, periodistas, etc.).
"""
from __future__ import annotations

import base64
import json
import os
import urllib.request
from pathlib import Path


def elevenlabs_tts(cfg, text: str, out: Path) -> tuple[Path, list[dict]]:
    key = os.environ.get("ELEVENLABS_API_KEY")
    voice_id = cfg.get("voice.voice_id")
    if not key or not voice_id:
        raise RuntimeError("ElevenLabs no configurado (ELEVENLABS_API_KEY y voice.voice_id)")
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps"
    body = json.dumps({"text": text, "model_id": cfg.get("voice.model_id", "eleven_multilingual_v2"),
                       "voice_settings": {"stability": 0.45, "similarity_boost": 0.8, "style": 0.35}}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "xi-api-key": key, "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = json.loads(r.read())
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(base64.b64decode(data["audio_base64"]))
    return out, alignment_to_words(data.get("alignment") or {})


def alignment_to_words(al: dict) -> list[dict]:
    chars = al.get("characters", [])
    starts = al.get("character_start_times_seconds", [])
    ends = al.get("character_end_times_seconds", [])
    words, cur, ws, we = [], "", None, None
    for c, s, e in zip(chars, starts, ends):
        if c.isspace():
            if cur:
                words.append({"w": cur, "start": round(ws, 3), "end": round(we, 3)})
            cur, ws = "", None
            continue
        if ws is None:
            ws = s
        cur += c
        we = e
    if cur:
        words.append({"w": cur, "start": round(ws, 3), "end": round(we, 3)})
    return words
