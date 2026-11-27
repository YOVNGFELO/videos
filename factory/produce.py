"""Producción: idea + guion → plan de edición → render → controles → revisión."""
from __future__ import annotations

import json
import os
import random
import shutil
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from .db import DB, loads, now_iso
from .edit import plan_source_ids, render_plan
from .highlights import find_highlights
from .ideas import NEWS_FORMATS
from .log import get_logger
from .package import build_metadata, run_checks
from .subtitles import words_from_text

log = get_logger("produce")

WPS = 2.6  # palabras por segundo para texto en pantalla / voz estimada


class NeedsInput(RuntimeError):
    """Falta algo que la fábrica no puede generar sola (p. ej. una voz)."""


def _src(db: DB, sid: int):
    return db.one("SELECT * FROM sources WHERE id=?", (sid,))


def _best(db: DB, cfg, sid: int, min_len: float, max_len: float, mode: str, k: int = 1,
          rnd: random.Random | None = None):
    r = _src(db, sid)
    analysis = loads(r["analysis_json"], {}) or {}
    ents = (cfg.profile or {}).get("entities", {})
    names = (ents.get("core_artists") or []) + (ents.get("urban_artists") or []) + (ents.get("catalog_artists") or [])
    hs = find_highlights(analysis, r["duration_s"], min_len, max_len, top_k=max(k, 3),
                         entities=names, mode=mode)
    if rnd and len(hs) > k:
        # varía entre los mejores para no repetir siempre el mismo fragmento
        hs = sorted(hs[:k + 2], key=lambda _: rnd.random())
    return r, hs[:k], analysis


def _peaks(analysis: dict, start: float, end: float, n: int = 2) -> list[dict]:
    """Momentos de mayor energía dentro del fragmento → zooms."""
    hop = analysis.get("energy", {}).get("hop_s", 0.5)
    db_ = analysis.get("energy", {}).get("db", [])
    a, b = int(start / hop), int(end / hop)
    seg = list(enumerate(db_[a:b]))
    seg.sort(key=lambda x: x[1], reverse=True)
    out, used = [], []
    for i, _ in seg:
        t = i * hop
        if t < 1.0 or any(abs(t - u) < 3 for u in used):
            continue
        used.append(t)
        out.append({"at": round(t, 2), "dur": 1.1})
        if len(out) >= n:
            break
    return out


def _music_bed(db: DB, exclude: set[int]) -> dict | None:
    r = db.one("SELECT id FROM sources WHERE kind IN ('asset_music','catalog') AND has_audio=1 "
               "AND id NOT IN (%s) ORDER BY RANDOM() LIMIT 1" % (",".join(map(str, exclude)) or "0"))
    return {"source_id": r["id"], "start": 20.0} if r else None


def _background(db: DB, dur: float, rnd: random.Random) -> list[dict]:
    rows = db.q("SELECT id, duration_s FROM sources WHERE kind IN ('catalog','own') AND media_type='video'")
    if rows:
        r = rnd.choice(rows)
        start = rnd.uniform(0, max(0.0, (r["duration_s"] or dur) - dur))
        return [{"source_id": r["id"], "start": round(start, 2), "end": round(start + dur, 2),
                 "crop": "face", "volume": 0.0}]
    imgs = db.q("SELECT id FROM sources WHERE kind='asset_image'")
    if imgs:
        per = dur / min(len(imgs), 4)
        return [{"image_source_id": i["id"], "dur": per} for i in rnd.sample(list(imgs), min(len(imgs), 4))]
    return [{"color": "0x0E0E12", "dur": dur}]


def _voice_for(cfg, db: DB, prod_id: int, script: dict) -> dict | None:
    # 1) grabación propia: media/voice/<id>.(wav|m4a|mp3) ingerida como kind=voice
    for ext in (".wav", ".m4a", ".mp3", ".aiff"):
        p = cfg.media_dir("voice") / f"{prod_id}{ext}"
        if p.exists():
            from .ingest import ingest_paths
            from .analyze import analyze_source
            res = ingest_paths(cfg, db, [p], "voice", "own")[0]
            sid = res.source_id
            r = _src(db, sid)
            if r["status"] != "analyzed":
                analyze_source(cfg, db, sid)
            return {"source_id": sid}
    # 2) voz sintética (solo si está habilitada explícitamente)
    if cfg.get("voice.provider", "none") == "elevenlabs" and script.get("voiceover"):
        from .tts import elevenlabs_tts
        path, words = elevenlabs_tts(cfg, script["voiceover"], cfg.media_dir("voice") / f"{prod_id}_tts.mp3")
        from .ingest import ingest_paths
        res = ingest_paths(cfg, db, [path], "voice", "licensed", note="ElevenLabs (plan del usuario)")
        return {"source_id": res[0].source_id, "words": words, "synthetic": True}
    return None


def build_plan(cfg, db: DB, prod: dict, idea: dict, script: dict) -> dict[str, Any]:
    fmt = prod["format"]
    fmt_cfg = (cfg.profile or {}).get("formats", {}).get(fmt, {})
    dmin, dmax = fmt_cfg.get("duration_s", [12, 30])
    mat = loads(idea["material_json"], {}) or {}
    sids = mat.get("source_ids", [])
    rnd = random.Random(prod["id"])
    hook = script.get("hook") or idea["hook"] or None

    if fmt in NEWS_FORMATS:
        voice = _voice_for(cfg, db, prod["id"], script)
        text = script.get("voiceover") or " ".join(script.get("lines", []))
        if voice:
            vr = _src(db, voice["source_id"])
            dur = min(float(cfg.get("output.max_duration_s", 59)), (vr["duration_s"] or 20) + 0.4)
            plan = {"segments": _background(db, dur, rnd), "voice": voice, "captions": "voice",
                    "hook_text": hook, "main_gain": 0.0}
        else:
            # Sin voz: formato "texto animado + beat"
            dur = max(dmin, min(dmax, len(text.split()) / WPS + 1.0))
            words = words_from_text(text, dur - 1.0, offset=0.6)
            plan = {"segments": _background(db, dur, rnd), "captions": words, "hook_text": hook,
                    "main_gain": 0.0}
        bed = _music_bed(db, set())
        if bed:
            plan["music"] = bed if voice else {**bed, "gain_db": -6}
        return plan

    if fmt == "catalog_snippet":
        r, hs, an = _best(db, cfg, sids[0], dmin, dmax, "music", rnd=rnd)
        h = hs[0]
        if r["media_type"] == "video":
            segs = [{"source_id": r["id"], "start": h.start, "end": h.end, "crop": "face",
                     "zooms": _peaks(an, h.start, h.end, 2)}]
            plan = {"segments": segs, "captions": "auto", "main_gain": 1.0}
        else:
            bg = _background(db, h.duration, rnd)
            for b in bg:
                if "source_id" in b:
                    b["volume"] = 0.0
            plan = {"segments": bg, "music": {"source_id": r["id"], "start": h.start, "gain_db": 0},
                    "captions": "none", "main_gain": 0.0}
        plan["hook_text"] = hook
        plan["overlays"] = [{"text": f"{(r['artist'] or '').upper()} – {r['title']}".strip(" –"),
                             "start": 0.3, "end": min(4.0, h.duration), "style": "Top"}]
        return plan

    if fmt == "catalog_versus":
        segs, overlays, t = [], [], 0.0
        for i, sid in enumerate(sids[:2]):
            r, hs, an = _best(db, cfg, sid, 7, 11, "music", rnd=rnd)
            h = hs[0]
            if r["media_type"] != "video":
                raise NeedsInput("catalog_versus necesita vídeos del catálogo")
            segs.append({"source_id": r["id"], "start": h.start, "end": h.end, "crop": "face"})
            overlays.append({"text": str(i + 1), "start": t + 0.1, "end": t + h.duration - 0.2, "style": "Badge"})
            t += h.duration
        overlays.append({"text": "¿CUÁL ES MEJOR? COMENTA 1 O 2", "start": max(0, t - 3), "end": t, "style": "Center"})
        return {"segments": segs, "transition": {"type": "fade", "dur": 0.2}, "captions": "none",
                "hook_text": hook or "¿CUÁL ES MEJOR?", "overlays": overlays}

    if fmt in ("own_clip", "meme_pov"):
        r, hs, an = _best(db, cfg, sids[0], dmin, dmax, "speech", rnd=rnd)
        h = hs[0]
        plan = {"segments": [{"source_id": r["id"], "start": h.start, "end": h.end, "crop": "face",
                              "zooms": _peaks(an, h.start, h.end, 2)}], "captions": "auto"}
        if fmt == "meme_pov":
            pov = script.get("hook") or script.get("title") or "Yo cuando…"
            plan["overlays"] = [{"text": pov, "start": 0, "end": h.duration, "style": "Top"}]
            plan["captions"] = "none"
        else:
            plan["hook_text"] = hook
        return plan

    if fmt == "core_series":
        segs, total = [], 0.0
        for sid in sids:
            r = _src(db, sid)
            if r["media_type"] != "video":
                continue
            mode = "music" if r["kind"] == "catalog" else "speech"
            _, hs, an = _best(db, cfg, sid, 3, 6, mode, rnd=rnd)
            if not hs:
                continue
            h = hs[0]
            segs.append({"source_id": sid, "start": h.start, "end": h.end, "crop": "face",
                         "zooms": _peaks(an, h.start, h.end, 1)})
            total += h.duration
            if total >= dmax - 5 or len(segs) >= 8:
                break
        if len(segs) < 3:
            raise NeedsInput("CORE necesita al menos 3 fuentes de vídeo")
        title = script.get("hook") or idea["topic"]
        return {"segments": segs, "transition": {"type": "cut"}, "captions": "auto",
                "overlays": [{"text": title.upper(), "start": 0, "end": total, "style": "Top"}]}

    raise NeedsInput(f"formato sin plantilla de producción: {fmt}")


def auto_script(cfg, idea: dict) -> dict:
    """Guion mínimo para formatos que no necesitan redacción (catálogo/propio)."""
    ents = loads(idea["entities_json"], []) or []
    fmt = idea["format"]
    artist = ents[0].upper() if ents else "YOVNGFELO"
    titles = {
        "catalog_snippet": f"{artist} – esta parte 🔥",
        "catalog_versus": "¿Cuál es mejor? 1 o 2 👀",
        "own_clip": f"{idea['topic'][:60]} 😳",
        "meme_pov": "Yo cuando me dicen que no se puede 😂",
        "core_series": f"{idea['topic'].upper()}: 😂",
    }
    return {"idea_id": idea["id"], "title": titles.get(fmt, idea["topic"][:70]),
            "hook": idea["hook"] or "", "description": idea["angle"] or "", "auto": True}


def ensure_productions(cfg, db: DB, day: str) -> list[int]:
    """Crea producciones para ideas seleccionadas que no necesitan guion de Claude."""
    ids = []
    for idea in db.q("SELECT * FROM ideas WHERE day=? AND selected=1 AND status IN ('selected','scripted')", (day,)):
        p = db.one("SELECT id FROM productions WHERE idea_id=?", (idea["id"],))
        if p:
            ids.append(p["id"])
            continue
        if idea["format"] in NEWS_FORMATS:
            continue  # requiere guion verificado
        s = auto_script(cfg, idea)
        pid = db.insert("productions", {"idea_id": idea["id"], "day": day, "format": idea["format"],
                                        "status": "planned", "script_json": s, "title": s["title"],
                                        "created_at": now_iso(), "updated_at": now_iso()})
        ids.append(pid)
    return ids


def produce_one(cfg, db_path: Path, prod_id: int) -> dict[str, Any]:
    db = DB(db_path)  # conexión propia por hilo
    try:
        prod = db.one("SELECT * FROM productions WHERE id=?", (prod_id,))
        idea = db.one("SELECT * FROM ideas WHERE id=?", (prod["idea_id"],))
        script = loads(prod["script_json"], {}) or {}
        db.update("productions", "id", prod_id, {"status": "rendering", "attempts": (prod["attempts"] or 0) + 1,
                                                 "error": None})
        plan = build_plan(cfg, db, dict(prod), dict(idea), script)
        job = cfg.media_dir("work") / f"p{prod_id:05d}"
        safe = "".join(c for c in (script.get("title") or "short") if c.isalnum() or c in " -_")[:40].strip()
        out = cfg.media_dir("review") / prod["day"] / f"{prod_id:05d}_{safe.replace(' ', '_')}.mp4"
        res = render_plan(cfg, db, plan, job, out)
        meta = build_metadata(cfg, {"entities": loads(idea["entities_json"], []),
                                    "source_urls": loads(idea["source_urls_json"], []),
                                    "topic": idea["topic"], "angle": idea["angle"]}, script)
        if (plan.get("voice") or {}).get("synthetic"):
            meta["description"] += "\n\nVoz generada con IA."
        db.update("productions", "id", prod_id, {
            "plan_json": plan, "source_ids_json": plan_source_ids(plan), "output_path": res["path"],
            "duration_s": res["duration_s"], "title": meta["title"], "description": meta["description"],
            "tags_json": meta["tags"], "hashtags_json": meta["hashtags"], "status": "rendered"})
        checks = run_checks(cfg, db, prod_id)
        status = "in_review" if checks["_ok"] else "error"
        err = None if checks["_ok"] else "Controles fallidos: " + ", ".join(
            k for k, v in checks.items() if not k.startswith("_") and not v["ok"])
        db.update("productions", "id", prod_id, {"status": status, "error": err})
        if cfg.get("cleanup_work", True) and checks["_ok"]:
            shutil.rmtree(job, ignore_errors=True)
        db.event("info" if checks["_ok"] else "error", "produce", f"producción {prod_id}: {status}",
                 ref=str(prod_id), detail=json.dumps(checks, ensure_ascii=False)[:2000])
        return {"id": prod_id, "status": status, "path": res["path"], "error": err}
    except NeedsInput as e:
        db.update("productions", "id", prod_id, {"status": "planned", "error": f"Necesita: {e}"})
        db.event("warning", "produce", str(e), ref=str(prod_id))
        return {"id": prod_id, "status": "needs_input", "error": str(e)}
    except Exception as e:
        log.exception("Error en producción %s", prod_id)
        db.update("productions", "id", prod_id, {"status": "error", "error": str(e)[:1000]})
        db.event("error", "produce", str(e)[:500], ref=str(prod_id))
        return {"id": prod_id, "status": "error", "error": str(e)[:300]}
    finally:
        db.close()


def produce_day(cfg, db: DB, day: str, workers: int | None = None, retry_errors: bool = False) -> list[dict]:
    ensure_productions(cfg, db, day)
    states = ("planned", "error") if retry_errors else ("planned",)
    q = "SELECT id FROM productions WHERE day=? AND status IN (%s) AND COALESCE(attempts,0) < 3" % ",".join("?" * len(states))
    ids = [r["id"] for r in db.q(q, (day, *states))]
    workers = workers or int(cfg.get("performance.render_workers", 2))
    results = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        futs = [ex.submit(produce_one, cfg, db.path, i) for i in ids]
        for f in as_completed(futs):
            results.append(f.result())
    return results
