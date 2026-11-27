"""Motor de edición 9:16: reencuadre, zooms, transiciones, subtítulos y audio.

Recibe un *plan* (EDL en JSON) y produce un MP4 1080x1920 de alta calidad.
Nunca escribe sobre las fuentes: todo se genera en media/work/<job>/.

Plan:
{
  "segments": [
     {"source_id": 3, "start": 12.0, "end": 24.5, "crop": "face|center|fit_blur",
      "zooms": [{"at": 2.0, "dur": 1.2}], "volume": 1.0},
     {"image_source_id": 7, "dur": 4.0, "kenburns": true},
     {"color": "0x101010", "dur": 5.0}
  ],
  "transition": {"type": "cut|fade|slideup|wipeleft|circleopen", "dur": 0.25},
  "voice": {"source_id": 9} | {"path": "..."},
  "music": {"source_id": 5, "start": 30.0, "gain_db": -18},
  "captions": "auto" | "voice" | "none" | [{"w","start","end"}],
  "hook_text": "ANUEL CASI ...",
  "overlays": [{"text": "1", "start": 0, "end": 5, "style": "Badge"}]
}
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from .db import DB, loads
from .log import get_logger
from .media import (MediaError, audio_encoder_args, ffprobe, find_font, run,
                    video_encoder_args)
from .rights import check_sources
from .subtitles import build_ass, words_in_range

log = get_logger("edit")

W, H = 1080, 1920
INTER = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "12", "-pix_fmt", "yuv420p",
         "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]


def _zoom_expr(zooms: list[dict], punch: float, fps: int) -> str:
    if not zooms:
        return "1"
    terms = []
    for z in zooms:
        a, d = float(z["at"]), float(z.get("dur", 1.0))
        p = float(z.get("amount", punch)) - 1
        # subida rápida (0.12 s) y mantener
        terms.append(f"{p:.4f}*between(on/{fps},{a:.3f},{a + d:.3f})*min(1,(on/{fps}-{a:.3f})/0.12)")
    return "1+" + "+".join(terms)


def _crop_filter(mode: str, sw: int, sh: int, cx: float | None) -> str:
    if sw * 16 >= sh * 9 * 0.98 and sw * 16 <= sh * 9 * 1.02:
        return f"scale={W}:{H}:flags=lanczos,setsar=1"
    if sw / sh < 9 / 16:  # más estrecho que 9:16: rellenar
        mode = "fit_blur"
    if mode == "fit_blur":
        return (f"split=2[bg][fg];[bg]scale={W}:{H}:force_original_aspect_ratio=increase,"
                f"crop={W}:{H},boxblur=28:2,eq=brightness=-0.08[bgb];"
                f"[fg]scale={W}:-2:flags=lanczos[fgs];[bgb][fgs]overlay=(W-w)/2:(H-h)/2,setsar=1")
    cw = int(sh * 9 / 16) // 2 * 2
    center = cx if (mode == "face" and cx is not None) else 0.5
    x = int(min(max(center * sw - cw / 2, 0), sw - cw))
    return f"crop={cw}:{sh}:{x}:0,scale={W}:{H}:flags=lanczos,setsar=1"


def _face_center(analysis: dict, start: float, end: float) -> float | None:
    faces = [f for f in analysis.get("faces", []) if start <= f["t"] <= end]
    if not faces:
        return None
    faces.sort(key=lambda f: f["cx"])
    return faces[len(faces) // 2]["cx"]  # mediana: estable, sin temblores


def render_segment(cfg, db: DB, seg: dict, out: Path, fps: int) -> float:
    punch = float(cfg.get("style.zoom_punch", 1.12))
    if "source_id" in seg:
        r = db.one("SELECT * FROM sources WHERE id=?", (seg["source_id"],))
        if r is None:
            raise MediaError(f"fuente {seg['source_id']} no existe")
        src = Path(r["path"])
        start, end = float(seg.get("start", 0)), float(seg.get("end", r["duration_s"] or 0))
        dur = end - start
        analysis = loads(r["analysis_json"], {}) or {}
        cx = _face_center(analysis, start, end)
        crop = _crop_filter(seg.get("crop", "face"), r["width"], r["height"], cx)
        z = _zoom_expr(seg.get("zooms", []), punch, fps)
        vf = (f"[0:v]fps={fps},{crop},zoompan=z='{z}':d=1:x='iw/2-(iw/zoom/2)':"
              f"y='ih/2-(ih/zoom/2)':s={W}x{H}:fps={fps}[v]")
        vol = float(seg.get("volume", 1.0))
        if r["has_audio"]:
            af = f"[0:a]aresample=48000,volume={vol}[a]"
            inputs = ["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src)]
        else:
            af = "[1:a]anull[a]"
            inputs = ["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(src),
                      "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", f"{vf};{af}",
             "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}", *INTER, str(out)])
        return dur
    if "image_source_id" in seg:
        r = db.one("SELECT * FROM sources WHERE id=?", (seg["image_source_id"],))
        dur = float(seg.get("dur", 4))
        frames = int(dur * fps)
        kb = "min(1+0.0009*on,1.18)" if seg.get("kenburns", True) else "1"
        vf = (f"[0:v]scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
              f"zoompan=z='{kb}':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
              f"s={W}x{H}:fps={fps},setsar=1[v]")
        run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", f"{dur:.3f}", "-i", r["path"],
             "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
             "-filter_complex", vf, "-map", "[v]", "-map", "1:a", "-t", f"{dur:.3f}",
             *INTER, str(out)])
        return dur
    if "color" in seg:
        dur = float(seg.get("dur", 3))
        run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-t", f"{dur:.3f}", "-i",
             f"color=c={seg['color']}:s={W}x{H}:r={fps}",
             "-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo",
             "-map", "0:v", "-map", "1:a", "-t", f"{dur:.3f}", *INTER, str(out)])
        return dur
    raise MediaError(f"segmento no reconocido: {seg}")


def join_segments(parts: list[Path], durs: list[float], out: Path, transition: dict) -> float:
    ttype = (transition or {}).get("type", "cut")
    if len(parts) == 1:
        shutil.copy(parts[0], out)
        return durs[0]
    if ttype == "cut":
        ins = sum((["-i", str(p)] for p in parts), [])
        n = len(parts)
        fc = "".join(f"[{i}:v][{i}:a]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]"
        run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", fc, "-map", "[v]",
             "-map", "[a]", *INTER, str(out)])
        return sum(durs)
    td = float(transition.get("dur", 0.25))
    ins = sum((["-i", str(p)] for p in parts), [])
    vchain, achain = [], []
    prev_v, prev_a = "[0:v]", "[0:a]"
    offset = 0.0
    for i in range(1, len(parts)):
        offset += durs[i - 1] - td
        vo, ao = f"[v{i}]", f"[a{i}]"
        vchain.append(f"{prev_v}[{i}:v]xfade=transition={ttype}:duration={td}:offset={offset:.3f}{vo}")
        achain.append(f"{prev_a}[{i}:a]acrossfade=d={td}{ao}")
        prev_v, prev_a = vo, ao
    fc = ";".join(vchain + achain)
    run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", fc, "-map", prev_v,
         "-map", prev_a, *INTER, str(out)])
    return sum(durs) - td * (len(parts) - 1)


def _caption_words(db: DB, plan: dict, seg_offsets: list[tuple[dict, float]],
                   voice_words: list[dict] | None) -> list[dict]:
    mode = plan.get("captions", "auto")
    if isinstance(mode, list):
        return mode
    if mode == "none":
        return []
    if mode == "voice" or (mode == "auto" and voice_words):
        return voice_words or []
    words: list[dict] = []
    for seg, off in seg_offsets:
        if "source_id" not in seg:
            continue
        r = db.one("SELECT analysis_json FROM sources WHERE id=?", (seg["source_id"],))
        tr = (loads(r["analysis_json"], {}) or {}).get("transcript") or {}
        words += words_in_range(tr.get("words", []), float(seg.get("start", 0)),
                                float(seg.get("end", 0)), off)
    return words


def measure_lufs(path: Path) -> float | None:
    import re as _re
    import subprocess
    p = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    vals = _re.findall(r"^\s*I:\s*(-?[\d.]+) LUFS", p.stderr, _re.M)
    return float(vals[-1]) if vals else None


def _fix_loudness(cfg, job_dir: Path, path: Path) -> None:
    """2º paso: mide el resultado y corrige la ganancia exacta (solo recodifica el audio)."""
    target = float(cfg.get("output.loudness_lufs", -14))
    tp = float(cfg.get("output.true_peak_db", -1.0))
    got = measure_lufs(path)
    if got is None or got < -60 or abs(got - target) <= 0.5:
        return
    gain = target - got
    fixed = path.with_name("final_fixed.mp4")
    run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-c:v", "copy",
         "-af", f"volume={gain:.2f}dB,alimiter=limit={10 ** (tp / 20):.4f}:level=disabled",
         *audio_encoder_args(cfg), "-movflags", "+faststart", str(fixed)])
    fixed.replace(path)


def plan_source_ids(plan: dict) -> list[int]:
    ids = []
    for s in plan.get("segments", []):
        for k in ("source_id", "image_source_id"):
            if k in s:
                ids.append(int(s[k]))
    for k in ("voice", "music"):
        if isinstance(plan.get(k), dict) and "source_id" in plan[k]:
            ids.append(int(plan[k]["source_id"]))
    return ids


def render_plan(cfg, db: DB, plan: dict, job_dir: Path, out_path: Path) -> dict[str, Any]:
    """Renderiza un plan completo. Devuelve metadatos del resultado."""
    ids = plan_source_ids(plan)
    rc = check_sources(db, ids)
    if not rc.ok:
        raise PermissionError("Bloqueado por derechos: " + "; ".join(rc.problems))

    fps = int(cfg.get("output.fps", 30))
    job_dir.mkdir(parents=True, exist_ok=True)
    parts, durs, seg_offsets = [], [], []
    t = 0.0
    td = float((plan.get("transition") or {}).get("dur", 0)) if (plan.get("transition") or {}).get("type", "cut") != "cut" else 0.0
    for i, seg in enumerate(plan.get("segments", [])):
        p = job_dir / f"seg_{i:02d}.mkv"
        d = render_segment(cfg, db, seg, p, fps)
        parts.append(p)
        durs.append(d)
        seg_offsets.append((seg, t))
        t += d - td
    if not parts:
        raise MediaError("El plan no tiene segmentos")
    joined = job_dir / "joined.mkv"
    total = join_segments(parts, durs, joined, plan.get("transition") or {})

    # --- audio adicional: voz y música ---
    inputs = ["-i", str(joined)]
    voice_words = None
    idx = 1
    voice_idx = music_idx = None
    voice = plan.get("voice")
    if voice:
        vpath = voice.get("path")
        if "source_id" in voice:
            vr = db.one("SELECT path, analysis_json FROM sources WHERE id=?", (voice["source_id"],))
            vpath = vr["path"]
            voice_words = ((loads(vr["analysis_json"], {}) or {}).get("transcript") or {}).get("words")
        if voice.get("words"):
            voice_words = voice["words"]
        inputs += ["-i", str(vpath)]
        voice_idx = idx
        idx += 1
    music = plan.get("music")
    if music:
        mr = db.one("SELECT path FROM sources WHERE id=?", (music["source_id"],))
        inputs += ["-ss", f"{float(music.get('start', 0)):.3f}", "-i", mr["path"]]
        music_idx = idx
        idx += 1

    words = _caption_words(db, plan, seg_offsets, voice_words)
    font, fonts_dir = find_font(cfg)
    ass = build_ass(cfg, words, job_dir / "subs.ass", plan.get("hook_text"),
                    plan.get("overlays"), font=font)
    fd = f":fontsdir={fonts_dir}" if fonts_dir else ""
    vf = f"[0:v]ass=subs.ass{fd}[v]"

    lufs = cfg.get("output.loudness_lufs", -14)
    tp = cfg.get("output.true_peak_db", -1.0)
    main_gain = float(plan.get("main_gain", 1.0 if not voice else 0.35))
    achains = [f"[0:a]volume={main_gain}[am]"]
    mix = ["[am]"]
    if voice_idx is not None:
        achains.append(f"[{voice_idx}:a]aresample=48000,highpass=f=80,"
                       f"afftdn=nf=-25,acompressor=threshold=-18dB:ratio=3:attack=5:release=120,"
                       f"asplit=2[vo][vkey]")
        mix.append("[vo]")
    if music_idx is not None:
        g = float(music.get("gain_db", cfg.get("output.music_bed_db", -18)))
        fade_out = max(0.0, total - 1.0)
        achains.append(f"[{music_idx}:a]aresample=48000,atrim=0:{total:.3f},volume={g}dB,"
                       f"afade=t=in:d=0.4,afade=t=out:st={fade_out:.3f}:d=1.0[mu]")
        if voice_idx is not None:
            achains.append("[mu][vkey]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=300[mud]")
            mix.append("[mud]")
        else:
            mix.append("[mu]")
    elif voice_idx is not None:
        achains.append("[vkey]anullsink")
    achains.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,"
                   f"loudnorm=I={lufs}:TP={tp}:LRA=11,aresample=48000[a]")
    fc = vf + ";" + ";".join(achains)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = job_dir / "final.mp4"
    run(["ffmpeg", "-y", "-v", "error", *inputs, "-filter_complex", fc,
         "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}", "-r", str(fps),
         *video_encoder_args(cfg), *audio_encoder_args(cfg),
         "-movflags", "+faststart", str(tmp_out.name)], cwd=job_dir)
    _fix_loudness(cfg, job_dir, tmp_out)
    shutil.move(str(tmp_out), out_path)
    meta = ffprobe(out_path)
    (job_dir / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"duration_s": meta["duration_s"], "width": meta["width"], "height": meta["height"],
            "captions": len(words), "path": str(out_path)}
