"""Genera la narración con la voz clonada del propietario (ElevenLabs) y los tiempos por palabra.

Uso: python3 tools/make_voice.py projects/50cent-parte1/narracion.json public/audio/voice
Escribe <id>.mp3 por escena y timing.json con las palabras (texto mostrado) y sus tiempos.
Los mp3 ya existentes con el mismo texto no se vuelven a pedir (no gasta caracteres dos veces).
"""
import base64
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

API = "https://api.elevenlabs.io/v1/text-to-speech/{voice}/with-timestamps"


def tts(voice, model, settings, text):
    body = json.dumps({"text": text, "model_id": model, "voice_settings": settings}).encode()
    req = urllib.request.Request(
        API.format(voice=voice) + "?output_format=mp3_44100_192",
        data=body,
        headers={"Content-Type": "application/json", "xi-api-key": "proxy-injected"},
    )
    return json.load(urllib.request.urlopen(req, timeout=120))


def words_from_alignment(al):
    chars, st, en = al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]
    out, cur = [], None
    for c, s, e in zip(chars, st, en):
        if c.isspace():
            if cur:
                out.append(cur)
                cur = None
            continue
        if cur is None:
            cur = {"w": c, "start": s, "end": e}
        else:
            cur["w"] += c
            cur["end"] = e
    if cur:
        out.append(cur)
    return out


def main(spec_path, out_dir):
    spec = json.load(open(spec_path))
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    timing_path = out / "timing.json"
    old = json.load(open(timing_path)) if timing_path.exists() else {}
    timing, chars = {}, 0
    for sc in spec["scenes"]:
        say, show = sc["say"], sc.get("show", sc["say"])
        key = hashlib.sha1(f'{spec["voice_id"]}|{spec["model_id"]}|{json.dumps(spec["voice_settings"])}|{say}'.encode()).hexdigest()[:12]
        mp3 = out / f'{sc["id"]}.mp3'
        if old.get(sc["id"], {}).get("key") == key and mp3.exists():
            al_words = old[sc["id"]]["say_words"]
            dur = old[sc["id"]]["duration"]
        else:
            r = tts(spec["voice_id"], spec["model_id"], spec["voice_settings"], say)
            mp3.write_bytes(base64.b64decode(r["audio_base64"]))
            al_words = words_from_alignment(r["alignment"])
            dur = r["alignment"]["character_end_times_seconds"][-1]
            chars += len(say)
        shown = show.split()
        if len(shown) != len(al_words):
            sys.exit(f'{sc["id"]}: {len(shown)} palabras mostradas vs {len(al_words)} habladas')
        timing[sc["id"]] = {
            "key": key,
            "duration": dur,
            "say_words": al_words,
            "words": [{"w": w, "start": a["start"], "end": a["end"]} for w, a in zip(shown, al_words)],
        }
        print(f'{sc["id"]:10s} {dur:5.2f}s  {say}')
    json.dump(timing, open(timing_path, "w"), ensure_ascii=False, indent=1)
    print(f"caracteres gastados: {chars}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
