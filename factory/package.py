"""Títulos, descripciones, hashtags, etiquetas y controles de calidad previos a revisión."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from .db import DB, loads
from .dedup import find_visual_duplicate, segment_overlaps, similar_titles, video_phash
from .edit import plan_source_ids
from .media import ffprobe
from .rights import check_sources

EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F2FF]")
FORBIDDEN_TITLE_CHARS = "<>"
MAX_TITLE = 100
MAX_DESC = 5000
MAX_TAGS_CHARS = 450
MAX_HASHTAGS = 8


def _slug_tag(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return "#" + re.sub(r"[^a-z0-9ñ]", "", s)


def build_metadata(cfg, idea: dict, script: dict) -> dict[str, Any]:
    profile = cfg.profile or {}
    entities = idea.get("entities") or []
    title = (script.get("title") or idea.get("topic") or "").strip()
    hashtags: list[str] = []
    for h in script.get("hashtags", []) or []:
        h = h if h.startswith("#") else "#" + h
        hashtags.append(h)
    for e in entities[:3]:
        hashtags.append(_slug_tag(e))
    hashtags += profile.get("patterns", {}).get("hashtags_base", ["#shorts"])
    seen, uniq = set(), []
    for h in hashtags:
        k = h.lower()
        if k not in seen and len(h) > 1:
            seen.add(k)
            uniq.append(h)
    if "#shorts" not in seen:
        uniq.insert(0, "#shorts")
    hashtags = uniq[:MAX_HASHTAGS]

    desc_lines = [script.get("description") or idea.get("angle") or title, ""]
    sources = idea.get("source_urls") or []
    if sources:
        desc_lines.append("Fuentes:")
        desc_lines += [f"• {u}" for u in sources[:5]]
        desc_lines.append("")
    for credit in script.get("credits", []) or []:
        desc_lines.append(credit)
    desc_lines.append(" ".join(hashtags))
    description = "\n".join(desc_lines).strip()

    tags = []
    for t in (script.get("tags") or []) + entities + profile.get("entities", {}).get("keywords", [])[:6]:
        if t and t not in tags and sum(len(x) + 1 for x in tags) + len(t) < MAX_TAGS_CHARS:
            tags.append(t)
    return {"title": title, "description": description, "tags": tags, "hashtags": hashtags}


def check_metadata(meta: dict) -> list[str]:
    problems = []
    t = meta.get("title", "")
    if not t:
        problems.append("título vacío")
    if len(t) > MAX_TITLE:
        problems.append(f"título de {len(t)} caracteres (máx {MAX_TITLE})")
    if any(c in t for c in FORBIDDEN_TITLE_CHARS):
        problems.append("el título contiene < o > (YouTube lo rechaza)")
    if t and re.fullmatch(r"(\s*#\S+\s*)+", t):
        problems.append("título formado solo por hashtags")
    if len(EMOJI_RE.findall(t)) > 3:
        problems.append("demasiados emojis en el título")
    if re.search(r"\{[^}]*\}|TODO|lorem", t + meta.get("description", ""), re.I):
        problems.append("plantilla sin rellenar en título/descripción")
    if len(meta.get("description", "")) > MAX_DESC:
        problems.append("descripción demasiado larga")
    if len(meta.get("hashtags", [])) > 15:
        problems.append("más de 15 hashtags (YouTube los ignoraría)")
    return problems


def run_checks(cfg, db: DB, production_id: int) -> dict[str, Any]:
    """Ejecuta todos los controles y guarda el resultado en la producción."""
    p = db.one("SELECT * FROM productions WHERE id=?", (production_id,))
    plan = loads(p["plan_json"], {}) or {}
    checks: dict[str, Any] = {}

    rc = check_sources(db, plan_source_ids(plan))
    checks["derechos"] = {"ok": rc.ok, "detalle": rc.problems}

    out = Path(p["output_path"]) if p["output_path"] else None
    if out and out.exists():
        m = ffprobe(out)
        okfmt = m["width"] == cfg.get("output.width") and m["height"] == cfg.get("output.height")
        dmin, dmax = cfg.get("output.min_duration_s", 8), cfg.get("output.max_duration_s", 59)
        okdur = m["duration_s"] is not None and dmin <= m["duration_s"] <= dmax + 0.5
        checks["formato"] = {"ok": okfmt and m["has_audio"],
                             "detalle": f"{m['width']}x{m['height']} audio={m['has_audio']}"}
        checks["duracion"] = {"ok": okdur, "detalle": f"{m['duration_s']:.1f}s (rango {dmin}-{dmax})"}
        ph = p["phash"] or video_phash(out)
        db.update("productions", "id", production_id, {"phash": ph})
        dup = find_visual_duplicate(db, ph, exclude_id=production_id)
        checks["duplicado_visual"] = {"ok": dup is None,
                                      "detalle": f"parecido a producción {dup}" if dup else ""}
    else:
        checks["formato"] = {"ok": False, "detalle": "sin archivo renderizado"}

    ov = segment_overlaps(db, plan, exclude_id=production_id)
    checks["fragmento_repetido"] = {"ok": not ov, "detalle": ov}

    meta = {"title": p["title"] or "", "description": p["description"] or "",
            "hashtags": loads(p["hashtags_json"], [])}
    mp = check_metadata(meta)
    checks["metadatos"] = {"ok": not mp, "detalle": mp}
    st = similar_titles(db, meta["title"], exclude_production=production_id)
    checks["titulo_repetido"] = {"ok": not st, "detalle": st[:3]}

    pub = db.one("SELECT video_id FROM publications WHERE production_id=?", (production_id,))
    checks["ya_publicado"] = {"ok": pub is None, "detalle": pub["video_id"] if pub else ""}

    checks["_ok"] = all(v["ok"] for k, v in checks.items() if not k.startswith("_"))
    db.update("productions", "id", production_id, {"checks_json": checks})
    return checks
