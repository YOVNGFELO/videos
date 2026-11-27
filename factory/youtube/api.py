"""Operaciones con YouTube: sincronizar canal, estadísticas, búsqueda y subida."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable

from ..db import DB, now_iso
from ..log import get_logger

log = get_logger("youtube")

UNITS = {"list": 1, "search": 100, "insert": 1600}


def iso_duration_s(d: str | None) -> float | None:
    if not d:
        return None
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d)
    if not m:
        return None
    days, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return float(days * 86400 + h * 3600 + mi * 60 + s)


def _chunks(seq: list, n: int) -> Iterable[list]:
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _today() -> str:
    return date.today().isoformat()


# ---------------- canal ----------------
def sync_channel(cfg, db: DB, yt, max_videos: int = 2000) -> dict[str, int]:
    """Sincroniza todos los vídeos públicos del canal autorizado (coste ~1 unidad/50 vídeos)."""
    ch = yt.channels().list(part="contentDetails,snippet,statistics", mine=True).execute()
    db.add_usage(_today(), "youtube", UNITS["list"])
    if not ch.get("items"):
        raise RuntimeError("La cuenta autorizada no tiene canal")
    item = ch["items"][0]
    uploads = item["contentDetails"]["relatedPlaylists"]["uploads"]
    ids: list[str] = []
    token = None
    while len(ids) < max_videos:
        resp = yt.playlistItems().list(part="contentDetails", playlistId=uploads, maxResults=50,
                                       pageToken=token).execute()
        db.add_usage(_today(), "youtube", UNITS["list"])
        ids += [it["contentDetails"]["videoId"] for it in resp.get("items", [])]
        token = resp.get("nextPageToken")
        if not token:
            break
    n = 0
    for batch in _chunks(ids, 50):
        resp = yt.videos().list(part="snippet,contentDetails,statistics", id=",".join(batch)).execute()
        db.add_usage(_today(), "youtube", UNITS["list"])
        for v in resp.get("items", []):
            upsert_video(db, v)
            n += 1
    db.event("info", "youtube", f"sincronizados {n} vídeos del canal")
    return {"videos": n, "channel_id": item["id"]}


def upsert_video(db: DB, v: dict) -> None:
    from ..learning import classify_format
    sn, st, cd = v.get("snippet", {}), v.get("statistics", {}), v.get("contentDetails", {})
    dur = iso_duration_s(cd.get("duration"))
    title = sn.get("title", "")
    row = {
        "video_id": v["id"], "title": title, "description": sn.get("description", ""),
        "tags_json": sn.get("tags", []), "published_at": sn.get("publishedAt"),
        "duration_s": dur, "is_short": int(dur is not None and dur <= 180),
        "views": int(st.get("viewCount", 0)), "likes": int(st.get("likeCount", 0)),
        "comments": int(st.get("commentCount", 0)),
        "format": classify_format(title, dur), "synced_at": now_iso(),
    }
    cols = ", ".join(row)
    ph = ", ".join("?" for _ in row)
    upd = ", ".join(f"{k}=excluded.{k}" for k in row if k != "video_id")
    import json
    vals = tuple(json.dumps(x, ensure_ascii=False) if isinstance(x, (list, dict)) else x for x in row.values())
    db.exec(f"INSERT INTO channel_videos ({cols}) VALUES ({ph}) ON CONFLICT(video_id) DO UPDATE SET {upd}", vals)
    # instantánea de estadísticas para el aprendizaje
    pub = sn.get("publishedAt")
    age = None
    if pub:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(pub.replace("Z", "+00:00"))).total_seconds() / 3600
    db.insert("video_stats", {"video_id": v["id"], "taken_at": now_iso(), "age_hours": age,
                              "views": row["views"], "likes": row["likes"], "comments": row["comments"]},
              or_ignore=True)


def fetch_analytics(cfg, db: DB, yta, days: int = 28) -> int:
    """Retención, duración media vista y suscriptores ganados por vídeo (Analytics API)."""
    end = date.today()
    start = end - timedelta(days=days)
    resp = yta.reports().query(
        ids="channel==MINE", startDate=start.isoformat(), endDate=end.isoformat(),
        metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,subscribersGained",
        dimensions="video", sort="-views", maxResults=200).execute()
    cols = [c["name"] for c in resp.get("columnHeaders", [])]
    n = 0
    for row in resp.get("rows", []) or []:
        d = dict(zip(cols, row))
        db.exec("UPDATE video_stats SET avg_view_duration_s=?, avg_view_pct=?, subs_gained=? "
                "WHERE id=(SELECT id FROM video_stats WHERE video_id=? ORDER BY taken_at DESC LIMIT 1)",
                (d.get("averageViewDuration"), d.get("averageViewPercentage"),
                 d.get("subscribersGained"), d["video"]))
        n += 1
    db.event("info", "youtube", f"analytics de {n} vídeos ({days} días)")
    return n


# ---------------- investigación ----------------
def search_recent(cfg, db: DB, yt, query: str, hours: int = 48, max_results: int = 15,
                  short_only: bool = True) -> list[dict[str, Any]]:
    budget = int(cfg.get("research.youtube_search_budget_units", 2500))
    if db.usage(_today(), "youtube_search") + UNITS["search"] > budget:
        log.info("Presupuesto de búsqueda agotado hoy; se omite '%s'", query)
        return []
    after = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    resp = yt.search().list(part="snippet", q=query, type="video", order="viewCount",
                            publishedAfter=after, relevanceLanguage="es", maxResults=max_results,
                            videoDuration="short" if short_only else "any").execute()
    db.add_usage(_today(), "youtube_search", UNITS["search"])
    db.add_usage(_today(), "youtube", UNITS["search"])
    ids = [it["id"]["videoId"] for it in resp.get("items", []) if it.get("id", {}).get("videoId")]
    if not ids:
        return []
    stats = yt.videos().list(part="statistics,contentDetails,snippet", id=",".join(ids)).execute()
    db.add_usage(_today(), "youtube", UNITS["list"])
    out = []
    for v in stats.get("items", []):
        sn, st = v["snippet"], v.get("statistics", {})
        pub = datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
        hrs = max(1.0, (datetime.now(timezone.utc) - pub).total_seconds() / 3600)
        views = int(st.get("viewCount", 0))
        out.append({"url": f"https://www.youtube.com/watch?v={v['id']}", "title": sn["title"],
                    "summary": sn.get("description", "")[:300], "published_at": sn["publishedAt"],
                    "channel": sn.get("channelTitle"),
                    "metrics": {"views": views, "vph": round(views / hrs, 1),
                                "likes": int(st.get("likeCount", 0)),
                                "duration_s": iso_duration_s(v["contentDetails"].get("duration"))}})
    return out


# ---------------- subida ----------------
def upload_video(cfg, db: DB, yt, path: str, title: str, description: str, tags: list[str],
                 privacy: str = "private", publish_at: str | None = None,
                 synthetic: bool = False) -> dict:
    from googleapiclient.http import MediaFileUpload
    body = {
        "snippet": {"title": title, "description": description, "tags": tags,
                    "categoryId": str(cfg.get("publish.category_id", "10")),
                    "defaultLanguage": cfg.get("language", "es"),
                    "defaultAudioLanguage": cfg.get("language", "es")},
        "status": {"privacyStatus": privacy,
                   "selfDeclaredMadeForKids": bool(cfg.get("publish.made_for_kids", False)),
                   "containsSyntheticMedia": bool(synthetic)},
    }
    if publish_at:
        body["status"]["privacyStatus"] = "private"   # requisito de la API para programar
        body["status"]["publishAt"] = publish_at
    media = MediaFileUpload(path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    db.add_usage(_today(), "youtube", int(cfg.get("publish.quota_units_per_upload", 1600)))
    return resp
