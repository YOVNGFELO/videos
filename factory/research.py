"""Investigación diaria dentro del nicho del canal (noticias, YouTube, competidores).

Regla: un elemento sin ninguna entidad o palabra clave del perfil se DESCARTA.
Cada elemento guarda su URL de origen: nada se inventa.
"""
from __future__ import annotations

import html
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import yaml

from .db import DB
from .learning import _all_entities, _norm, entities_in, multiplier, weights
from .log import get_logger

log = get_logger("research")
UA = "Mozilla/5.0 (compatible; ShortsFactory/0.2)"


def load_sources(cfg) -> dict:
    p = cfg.root / "config" / "sources.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}


def fetch(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def parse_rss(xml_bytes: bytes) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_bytes)
    out = []
    for it in root.iter("item"):
        title = html.unescape((it.findtext("title") or "").strip())
        link = (it.findtext("link") or "").strip()
        desc = re.sub(r"<[^>]+>", " ", html.unescape(it.findtext("description") or ""))
        pub = it.findtext("pubDate")
        try:
            pub_iso = parsedate_to_datetime(pub).astimezone(timezone.utc).isoformat() if pub else None
        except (TypeError, ValueError):
            pub_iso = None
        src = it.find("source")
        out.append({"title": title, "url": link, "summary": re.sub(r"\s+", " ", desc).strip()[:400],
                    "published_at": pub_iso, "outlet": src.text if src is not None else None})
    return out


def relevance(cfg, item: dict, w: dict) -> tuple[float, list[str]]:
    profile = cfg.profile or {}
    ents_cfg = profile.get("entities", {}) or {}
    text = f"{item.get('title', '')} {item.get('summary', '')}"
    ents = entities_in(text, _all_entities(profile))
    if not ents:
        kws = [k for k in ents_cfg.get("keywords", []) if _norm(k) in _norm(text)]
        if len(kws) < 2:
            return 0.0, []
        base = 0.25
    else:
        core = set(ents_cfg.get("core_artists", [])) | set(ents_cfg.get("catalog_artists", []))
        base = 0.6 + 0.2 * min(len(ents), 2) + (0.2 if any(e in core for e in ents) else 0)
    # frescura
    rec = 1.0
    if item.get("published_at"):
        age_h = (datetime.now(timezone.utc) - datetime.fromisoformat(item["published_at"])).total_seconds() / 3600
        rec = max(0.3, 1.2 - age_h / 72)
    # tracción (solo YouTube)
    vph = (item.get("metrics") or {}).get("vph")
    trac = 1.0 + (min(1.0, (vph or 0) / 20000) if vph else 0)
    learned = max((multiplier(w, "entity", e) for e in ents), default=1.0)
    return round(base * rec * trac * learned, 4), ents


def store(cfg, db: DB, items: list[dict], source: str, day: str, w: dict) -> int:
    n = 0
    for it in items:
        if not it.get("url") or not it.get("title"):
            continue
        rel, ents = relevance(cfg, it, w)
        if rel <= 0:
            continue
        before = db.conn.total_changes
        db.insert("research_items", {
            "day": day, "source": source, "url": it["url"], "title": it["title"][:300],
            "summary": it.get("summary"), "published_at": it.get("published_at"),
            "entities_json": ents, "metrics_json": it.get("metrics") or {"outlet": it.get("outlet")},
            "relevance": rel}, or_ignore=True)
        n += db.conn.total_changes - before
    return n


def run_research(cfg, db: DB, day: str | None = None, yt=None, offline_items: dict | None = None) -> dict[str, int]:
    """Ejecuta todas las fuentes. offline_items permite pruebas sin red."""
    day = day or date.today().isoformat()
    src = load_sources(cfg)
    w = weights(db)
    stats: dict[str, int] = {}
    maxn = int(cfg.get("research.max_items_per_source", 25))
    lookback = int(cfg.get("research.lookback_hours", 48))
    cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback)

    def fresh(items):
        return [i for i in items if not i.get("published_at")
                or datetime.fromisoformat(i["published_at"]) >= cutoff]

    if offline_items is not None:
        for source, items in offline_items.items():
            stats[source] = store(cfg, db, fresh(items), source, day, w)
        return stats

    # 1) noticias
    tmpl = src.get("news_rss_template")
    total = 0
    for q in src.get("news_queries", []) if tmpl else []:
        url = tmpl.format(q=urllib.parse.quote(q))
        try:
            total += store(cfg, db, fresh(parse_rss(fetch(url))[:maxn]), "news", day, w)
        except Exception as e:
            db.event("warning", "research", f"RSS falló '{q}': {e}"[:300])
    for feed in src.get("rss_feeds", []) or []:
        try:
            total += store(cfg, db, fresh(parse_rss(fetch(feed))[:maxn]), "rss", day, w)
        except Exception as e:
            db.event("warning", "research", f"feed falló {feed}: {e}"[:300])
    stats["news"] = total

    # 2) YouTube (requiere OAuth)
    if yt is not None:
        from .youtube.api import search_recent
        t = 0
        for q in src.get("youtube_queries", []):
            try:
                t += store(cfg, db, search_recent(cfg, db, yt, q, hours=lookback), "youtube_search", day, w)
            except Exception as e:
                db.event("warning", "research", f"búsqueda YouTube falló '{q}': {e}"[:300])
        stats["youtube_search"] = t
        stats["competitor"] = competitor_uploads(cfg, db, yt, src.get("competitors", []), day, w, cutoff)
    db.event("info", "research", f"investigación {day}: {stats}")
    return stats


def competitor_uploads(cfg, db: DB, yt, competitors: list[dict], day: str, w: dict,
                       cutoff: datetime) -> int:
    from .youtube.api import UNITS, iso_duration_s
    ids_meta = []
    for c in competitors:
        try:
            upl = "UU" + c["id"][2:]
            resp = yt.playlistItems().list(part="contentDetails", playlistId=upl, maxResults=15).execute()
            db.add_usage(day, "youtube", UNITS["list"])
            ids_meta += [(it["contentDetails"]["videoId"], c["name"]) for it in resp.get("items", [])]
        except Exception as e:
            db.event("warning", "research", f"competidor {c.get('name')}: {e}"[:300])
    items = []
    for i in range(0, len(ids_meta), 50):
        batch = ids_meta[i:i + 50]
        resp = yt.videos().list(part="snippet,statistics,contentDetails",
                                id=",".join(v for v, _ in batch)).execute()
        db.add_usage(day, "youtube", UNITS["list"])
        for v in resp.get("items", []):
            pub = datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))
            if pub < cutoff:
                continue
            hrs = max(1.0, (datetime.now(timezone.utc) - pub).total_seconds() / 3600)
            views = int(v.get("statistics", {}).get("viewCount", 0))
            items.append({"url": f"https://www.youtube.com/watch?v={v['id']}", "title": v["snippet"]["title"],
                          "summary": f"[{v['snippet'].get('channelTitle')}] " + v["snippet"].get("description", "")[:250],
                          "published_at": pub.isoformat(),
                          "metrics": {"views": views, "vph": round(views / hrs, 1),
                                      "duration_s": iso_duration_s(v["contentDetails"].get("duration"))}})
    return store(cfg, db, items, "competitor", day, w)
