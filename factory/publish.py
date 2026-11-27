"""Revisión humana, cola diaria de publicación y subida/programación en YouTube.

Puertas de seguridad (todas obligatorias):
  1. La producción pasó TODOS los controles (derechos, formato, duplicados, metadatos).
  2. Estado 'approved' (lo pone una persona) — salvo auto_publish con reglas cumplidas.
  3. No existe publicación previa ni título equivalente en el canal.
  4. Hay cuota de API suficiente hoy.
  5. Nunca se publica como 'public' inmediato: se sube privado + publishAt (programado).
"""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .db import DB, loads, now_iso
from .dedup import norm_title, similar_titles
from .log import get_logger

log = get_logger("publish")


class PublishBlocked(RuntimeError):
    pass


# ---------------- revisión ----------------
def approve(db: DB, prod_id: int, note: str | None = None) -> None:
    p = db.one("SELECT status, checks_json FROM productions WHERE id=?", (prod_id,))
    if p is None:
        raise ValueError("no existe")
    if p["status"] != "in_review":
        raise PublishBlocked(f"solo se aprueba lo que está en revisión (estado actual: {p['status']})")
    if not (loads(p["checks_json"], {}) or {}).get("_ok"):
        raise PublishBlocked("no pasó los controles")
    db.update("productions", "id", prod_id, {"status": "approved", "review_note": note})
    db.event("info", "review", "aprobado", ref=str(prod_id), detail=note)


def reject(cfg, db: DB, prod_id: int, note: str | None = None) -> None:
    p = db.one("SELECT output_path FROM productions WHERE id=?", (prod_id,))
    db.update("productions", "id", prod_id, {"status": "rejected", "review_note": note})
    if p and p["output_path"] and Path(p["output_path"]).exists():
        dst = cfg.media_dir("rejected") / Path(p["output_path"]).name
        shutil.move(p["output_path"], dst)
        db.update("productions", "id", prod_id, {"output_path": str(dst)})
    db.event("info", "review", "rechazado", ref=str(prod_id), detail=note)


def edit_metadata(db: DB, prod_id: int, title: str | None = None, description: str | None = None) -> None:
    f = {}
    if title:
        f["title"] = title
    if description:
        f["description"] = description
    if f:
        db.update("productions", "id", prod_id, f)


# ---------------- programación ----------------
def _tz(cfg):
    from zoneinfo import ZoneInfo
    return ZoneInfo(cfg.get("timezone", "America/Bogota"))


def taken_slots(db: DB) -> set[str]:
    return {r["publish_at"] for r in db.q("SELECT publish_at FROM publications WHERE publish_at IS NOT NULL")}


def next_slots(cfg, db: DB, n: int, start: datetime | None = None) -> list[str]:
    tz = _tz(cfg)
    now = (start or datetime.now(tz)).astimezone(tz)
    slots = cfg.get("publish.slots", [])
    taken = taken_slots(db)
    out, d = [], now.date()
    while len(out) < n and d < now.date() + timedelta(days=30):
        for s in slots:
            hh, mm = map(int, s.split(":"))
            dt = datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)
            iso = dt.isoformat()
            if dt > now + timedelta(minutes=30) and iso not in taken:
                out.append(iso)
                if len(out) >= n:
                    break
        d += timedelta(days=1)
    return out


def eligible(cfg, db: DB) -> list[dict]:
    if cfg.get("publish.auto_publish", False) and not cfg.get("publish.require_approval", True):
        rows = db.q("SELECT * FROM productions WHERE status IN ('approved','in_review') ORDER BY day, id")
        rows = [r for r in rows if r["status"] == "approved" or auto_rules_ok(cfg, r)]
    else:
        rows = db.q("SELECT * FROM productions WHERE status='approved' ORDER BY day, id")
    return [dict(r) for r in rows]


def auto_rules_ok(cfg, prod) -> bool:
    """Reglas para publicar SIN revisión (solo cuando el usuario active auto_publish)."""
    rules = cfg.get("publish.auto_rules", {}) or {}
    fmts = rules.get("formats")
    if fmts and prod["format"] not in fmts:
        return False
    if rules.get("exclude_news", True) and prod["format"] in ("urban_news", "industry_story"):
        return False
    return bool((loads(prod["checks_json"], {}) or {}).get("_ok"))


def preflight(cfg, db: DB, prod: dict) -> list[str]:
    problems = []
    if not (loads(prod["checks_json"], {}) or {}).get("_ok"):
        problems.append("controles no superados")
    if db.one("SELECT 1 FROM publications WHERE production_id=?", (prod["id"],)):
        problems.append("ya publicada")
    tn = norm_title(prod["title"] or "")
    if db.one("SELECT 1 FROM publications WHERE title_norm=?", (tn,)):
        problems.append("ya existe una publicación con ese título")
    if similar_titles(db, prod["title"] or "", exclude_production=prod["id"]):
        problems.append("título muy parecido a otro del canal")
    if not prod["output_path"] or not Path(prod["output_path"]).exists():
        problems.append("archivo no encontrado")
    return problems


def run_queue(cfg, db: DB, yt=None, confirm: bool = False, limit: int | None = None) -> list[dict[str, Any]]:
    """Sube y programa las producciones elegibles. Sin confirm=True solo simula."""
    limit = limit or int(cfg.get("daily_target", 10))
    items = eligible(cfg, db)[:limit]
    slots = next_slots(cfg, db, len(items))
    today = date.today().isoformat()
    per = int(cfg.get("publish.quota_units_per_upload", 1600))
    cap = int(cfg.get("publish.daily_quota_units", 10000))
    results = []
    for prod, slot in zip(items, slots):
        problems = preflight(cfg, db, prod)
        if db.usage(today, "youtube") + per > cap:
            problems.append("cuota diaria de YouTube agotada")
        if problems:
            results.append({"id": prod["id"], "status": "blocked", "problems": problems})
            db.event("warning", "publish", "; ".join(problems), ref=str(prod["id"]))
            continue
        if not confirm or yt is None:
            results.append({"id": prod["id"], "status": "dry_run", "publish_at": slot, "title": prod["title"]})
            continue
        try:
            from .youtube.api import upload_video
            synthetic = bool((loads(prod["plan_json"], {}) or {}).get("voice", {}).get("synthetic"))
            resp = upload_video(cfg, db, yt, prod["output_path"], prod["title"], prod["description"] or "",
                                loads(prod["tags_json"], []) or [], privacy="private", publish_at=slot,
                                synthetic=synthetic)
            db.insert("publications", {"production_id": prod["id"], "video_id": resp["id"],
                                       "privacy": "private", "publish_at": slot,
                                       "title_norm": norm_title(prod["title"]), "uploaded_at": now_iso(),
                                       "quota_units": per, "response_json": resp})
            db.update("productions", "id", prod["id"], {"status": "scheduled"})
            fin = cfg.media_dir("finished") / prod["day"]
            fin.mkdir(parents=True, exist_ok=True)
            dst = fin / Path(prod["output_path"]).name
            shutil.move(prod["output_path"], dst)
            db.update("productions", "id", prod["id"], {"output_path": str(dst)})
            db.event("info", "publish", f"programado {resp['id']} para {slot}", ref=str(prod["id"]))
            results.append({"id": prod["id"], "status": "scheduled", "video_id": resp["id"], "publish_at": slot})
        except Exception as e:
            log.exception("Fallo subiendo %s", prod["id"])
            db.event("error", "publish", str(e)[:500], ref=str(prod["id"]))
            results.append({"id": prod["id"], "status": "error", "error": str(e)[:300]})
    write_log(cfg, db)
    return results


def write_log(cfg, db: DB) -> Path:
    """Registro legible de publicaciones (además de la tabla publications)."""
    rows = db.q("SELECT pub.*, p.title, p.format, p.day FROM publications pub "
                "JOIN productions p ON p.id=pub.production_id ORDER BY pub.publish_at DESC")
    L = ["# Registro de publicaciones", "", "| programado | vídeo | formato | título |", "|---|---|---|---|"]
    for r in rows:
        L.append(f"| {r['publish_at']} | https://youtu.be/{r['video_id']} | {r['format']} | {r['title']} |")
    p = cfg.daily_dir / "publicaciones.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(L) + "\n", encoding="utf-8")
    return p
