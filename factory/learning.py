"""Aprendizaje: qué temas, formatos, ganchos, duraciones y horas rinden mejor.

Método (simple, robusto y explicable):
1. Cada Short del canal recibe un *rendimiento relativo*: log(vistas / mediana de vistas de
   Shorts de edad parecida). 0 = normal, >0 mejor que la media, <0 peor.
2. Para cada dimensión (formato, entidad, gancho, duración, hora) se calcula una media
   bayesiana con prior 0 (encoge los grupos con pocos datos).
3. Esos pesos ajustan la puntuación de ideas. Unas plazas se reservan para exploración.
"""
from __future__ import annotations

import math
import re
import statistics
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from .db import DB, loads, now_iso


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def classify_hook(title: str) -> str:
    t = _norm(title)
    stripped = re.sub(r"#\S+", "", t).strip(" \t:-")
    if not re.sub(r"[^a-z0-9ñ]", "", stripped):
        return "solo_hashtags"
    if re.search(r"\bcore\b|sin contexto|out of context", t):
        return "core_series"
    if re.match(r"\s*(yo|cuando|pov)\b", stripped):
        return "pov_meme"
    if "?" in title or re.search(r"que opinas|cual es mejor", t):
        return "pregunta"
    if re.search(r"antes de|historia|el dia que|nunca|por que|asi fue", t):
        return "historia"
    words = re.findall(r"[A-ZÁÉÍÓÚÑ]{3,}", title)
    if len(words) >= 2:
        return "artista_mayusculas"
    return "otro"


def classify_format(title: str, duration_s: float | None) -> str:
    t = _norm(title)
    if duration_s and duration_s > 180:
        if re.search(r"visual|audio|lyrics|video oficial|unrele|unreal|remix|leaked|concept", t):
            return "catalog_long"
        return "long_other"
    if re.search(r"\bcore\b|sin contexto|out of context", t):
        return "core_series"
    if re.search(r"\(\d{4}\)|pelicula|movie|cine|cinema", t):
        return "movie_quote"
    if re.search(r"historia|antes de|el dia que|anecdota|cuenta", t):
        return "industry_story"
    if re.match(r"\s*(yo|cuando|pov)\b", re.sub(r"#\S+", "", t).strip()):
        return "meme_pov"
    return "artist_moment"


def duration_bucket(d: float | None) -> str:
    if d is None:
        return "?"
    for lim, name in ((12, "0-12"), (22, "12-22"), (35, "22-35"), (60, "35-60"), (180, "60-180")):
        if d <= lim:
            return name
    return "180+"


def hour_bucket(iso: str | None, tz: str = "America/Bogota") -> str:
    if not iso:
        return "?"
    try:
        from zoneinfo import ZoneInfo
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(ZoneInfo(tz))
    except Exception:
        return "?"
    h = dt.hour
    return f"{(h // 3) * 3:02d}-{(h // 3) * 3 + 3:02d}h"


_ALIASES: dict[str, list[str]] = {}


def set_aliases(profile: dict) -> None:
    _ALIASES.clear()
    for k, v in ((profile or {}).get("entities", {}).get("aliases", {}) or {}).items():
        _ALIASES[k] = list(v)


def entities_in(text: str, entities: list[str]) -> list[str]:
    t = _norm(text).replace(" ", "")
    out = []
    for e in entities:
        keys = [e] + _ALIASES.get(e, [])
        if any(_norm(k).replace(" ", "") in t for k in keys):
            out.append(e)
    return out


def _all_entities(profile: dict) -> list[str]:
    set_aliases(profile)
    ents = profile.get("entities", {}) or {}
    return list(dict.fromkeys((ents.get("core_artists") or []) + (ents.get("urban_artists") or [])
                              + (ents.get("catalog_artists") or [])))


def performance_table(db: DB) -> list[dict[str, Any]]:
    """Rendimiento relativo de cada Short sincronizado."""
    rows = db.q("SELECT video_id, title, published_at, duration_s, views, format FROM channel_videos "
                "WHERE is_short=1 AND views IS NOT NULL AND published_at IS NOT NULL")
    now = datetime.now(timezone.utc)
    items = []
    for r in rows:
        age_h = (now - datetime.fromisoformat(r["published_at"].replace("Z", "+00:00"))).total_seconds() / 3600
        if age_h < 24:
            continue  # demasiado reciente para juzgar
        items.append({**dict(r), "age_h": age_h})
    if not items:
        return []
    # mediana por cohorte de edad (las vistas de un Short se estabilizan en ~1-2 semanas)
    cohorts: dict[str, list[int]] = defaultdict(list)

    def cohort(a: float) -> str:
        return "1-3d" if a < 72 else "3-7d" if a < 168 else "7-30d" if a < 720 else "30d+"
    for it in items:
        cohorts[cohort(it["age_h"])].append(it["views"])
    med = {k: max(1.0, statistics.median(v)) for k, v in cohorts.items()}
    for it in items:
        it["perf"] = round(math.log((it["views"] + 1) / med[cohort(it["age_h"])]), 4)
    return items


def learn(cfg, db: DB) -> dict[str, list[dict]]:
    profile = cfg.profile or {}
    k = float(cfg.get("learning.prior_strength", 3))
    ents = _all_entities(profile)
    tz = cfg.get("timezone", "America/Bogota")
    table = performance_table(db)

    # vídeos producidos por la fábrica: conocemos el formato real
    prod_fmt = {r["video_id"]: r["format"] for r in db.q(
        "SELECT pub.video_id, p.format FROM publications pub JOIN productions p ON p.id=pub.production_id")}

    groups: dict[tuple[str, str], list[float]] = defaultdict(list)
    for it in table:
        fmt = prod_fmt.get(it["video_id"], it["format"] or "?")
        groups[("format", fmt)].append(it["perf"])
        groups[("hook", classify_hook(it["title"]))].append(it["perf"])
        groups[("duration", duration_bucket(it["duration_s"]))].append(it["perf"])
        groups[("hour", hour_bucket(it["published_at"], tz))].append(it["perf"])
        for e in entities_in(it["title"], ents):
            groups[("entity", e)].append(it["perf"])

    out: dict[str, list[dict]] = defaultdict(list)
    for (dim, val), perfs in groups.items():
        n = len(perfs)
        mean = sum(perfs) / n
        score = sum(perfs) / (n + k)  # media bayesiana con prior 0
        db.exec("INSERT INTO learned_weights(dimension,value,n,mean,score,updated_at) VALUES (?,?,?,?,?,?) "
                "ON CONFLICT(dimension,value) DO UPDATE SET n=excluded.n, mean=excluded.mean, "
                "score=excluded.score, updated_at=excluded.updated_at",
                (dim, val, n, round(mean, 4), round(score, 4), now_iso()))
        out[dim].append({"value": val, "n": n, "mean": round(mean, 3), "score": round(score, 3)})
    for dim in out:
        out[dim].sort(key=lambda x: x["score"], reverse=True)
    db.event("info", "learning", f"pesos recalculados con {len(table)} Shorts")
    return dict(out)


def weights(db: DB) -> dict[str, dict[str, dict]]:
    w: dict[str, dict[str, dict]] = defaultdict(dict)
    for r in db.q("SELECT * FROM learned_weights"):
        w[r["dimension"]][r["value"]] = {"n": r["n"], "score": r["score"], "mean": r["mean"]}
    return w


def multiplier(w: dict, dim: str, value: str, cap: float = 0.8) -> float:
    """Convierte un peso aprendido en un multiplicador suave (0.45x - 2.2x)."""
    s = w.get(dim, {}).get(value, {}).get("score", 0.0)
    return math.exp(max(-cap, min(cap, s)))


def report(db: DB, top: int = 8) -> str:
    w = weights(db)
    lines = ["# Qué funciona en el canal (aprendizaje)", ""]
    names = {"format": "Formatos", "hook": "Tipos de gancho/título", "duration": "Duración (s)",
             "hour": "Hora de publicación (Bogotá)", "entity": "Artistas/temas"}
    for dim, title in names.items():
        vals = sorted(w.get(dim, {}).items(), key=lambda kv: kv[1]["score"], reverse=True)
        if not vals:
            continue
        lines += [f"## {title}", "", "| valor | n | rendimiento relativo |", "|---|---|---|"]
        for v, d in vals[:top]:
            lines.append(f"| {v} | {d['n']} | {math.exp(d['mean']):.2f}× mediana |")
        if len(vals) > top:
            worst = vals[-3:]
            lines.append(f"| … peores: {', '.join(v for v, _ in worst)} | | |")
        lines.append("")
    return "\n".join(lines)
