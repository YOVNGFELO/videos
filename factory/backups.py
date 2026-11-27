"""Búsqueda de copias de los 245 vídeos eliminados el 2026-07-11.

SOLO LECTURA: localiza e informa. Nunca restaura, mueve, copia ni publica nada.

Dos vías:
  1. `scan`: recorre carpetas del Mac/discos externos buscando vídeos cortos/verticales
     creados antes de la fecha de borrado y que no estén ya en el catálogo de la fábrica.
  2. `wayback`: consulta capturas públicas de tu canal en archive.org para reconstruir
     la lista (ID + título) de vídeos que existían antes y ya no están en el canal.
"""
from __future__ import annotations

import csv
import json
import re
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import DB
from .dedup import norm_title
from .media import ffprobe, sha256_file

DELETION_DATE = "2026-07-11"
DEFAULT_MAC_PATHS = ["~/Movies", "~/Desktop", "~/Downloads", "~/Documents", "~/Pictures",
                     "~/Library/Mobile Documents/com~apple~CloudDocs",  # iCloud Drive
                     "~/Movies/CapCut", "/Volumes"]
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"}


def scan(db: DB, paths: list[str], out_dir: Path, before: str = DELETION_DATE,
         max_duration: float = 185, with_hash: bool = False) -> dict[str, Any]:
    cutoff = datetime.fromisoformat(before).replace(tzinfo=timezone.utc).timestamp()
    known = {r["sha256"] for r in db.q("SELECT sha256 FROM sources")}
    rows, scanned = [], 0
    for base in paths:
        b = Path(base).expanduser()
        if not b.exists():
            continue
        for f in b.rglob("*"):
            try:
                if not f.is_file() or f.suffix.lower() not in VIDEO_EXT or f.name.startswith("."):
                    continue
                if "Photos Library.photoslibrary" in str(f) and "/originals/" not in str(f):
                    continue
                scanned += 1
                st = f.stat()
                born = getattr(st, "st_birthtime", st.st_mtime)
                if born > cutoff:
                    continue
                m = ffprobe(f)
                if not m["duration_s"] or m["duration_s"] > max_duration:
                    continue
                vertical = bool(m["width"] and m["height"] and m["height"] > m["width"])
                digest = sha256_file(f) if with_hash else None
                rows.append({"path": str(f), "duration_s": round(m["duration_s"], 1),
                             "resolution": f"{m['width']}x{m['height']}", "vertical": vertical,
                             "created": datetime.fromtimestamp(born).isoformat(timespec="seconds"),
                             "size_mb": round(st.st_size / 1e6, 1),
                             "already_in_factory": bool(digest and digest in known)})
            except (PermissionError, OSError):
                continue
            except Exception:
                continue
    rows.sort(key=lambda r: (not r["vertical"], r["created"]), reverse=False)
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_p = out_dir / "copias_candidatas.csv"
    with open(csv_p, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else ["path"])
        w.writeheader()
        w.writerows(rows)
    md = out_dir / "copias_candidatas.md"
    L = [f"# Copias candidatas de vídeos anteriores al {before}", "",
         f"Archivos de vídeo revisados: {scanned} · candidatos (≤{max_duration:.0f}s, anteriores a la fecha): {len(rows)} · "
         f"verticales: {sum(r['vertical'] for r in rows)}", "",
         "No se ha restaurado ni publicado nada. Revisa la lista y decide.", "",
         "| creado | duración | resolución | vertical | ruta |", "|---|---|---|---|---|"]
    for r in rows[:500]:
        L.append(f"| {r['created']} | {r['duration_s']}s | {r['resolution']} | {'sí' if r['vertical'] else 'no'} | `{r['path']}` |")
    md.write_text("\n".join(L) + "\n", encoding="utf-8")
    return {"scanned": scanned, "candidates": len(rows), "report": str(md), "csv": str(csv_p)}


def wayback_ids(channel_handle: str, before: str = DELETION_DATE, fetch=None, max_snapshots: int = 12) -> dict[str, str]:
    """Extrae {video_id: título} de capturas de archive.org del canal anteriores a la fecha."""
    from .research import fetch as _fetch
    fetch = fetch or _fetch
    to = before.replace("-", "")
    found: dict[str, str] = {}
    for page in ("shorts", "videos", ""):
        target = f"youtube.com/{channel_handle}/{page}".rstrip("/")
        cdx = ("https://web.archive.org/cdx/search/cdx?url=" + urllib.parse.quote(target)
               + f"&to={to}&output=json&filter=statuscode:200&collapse=timestamp:8&limit=-{max_snapshots}")
        try:
            data = json.loads(fetch(cdx) or b"[]")
        except Exception:
            continue
        for row in data[1:]:
            ts, orig = row[1], row[2]
            try:
                html = fetch(f"https://web.archive.org/web/{ts}id_/{orig}").decode("utf-8", "ignore")
            except Exception:
                continue
            found.update(extract_video_titles(html))
    return found


def extract_video_titles(html: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in re.finditer(r'"videoId":"([\w-]{11})".{0,1500}?"(?:title|headline)":\{"(?:runs":\[\{"text|simpleText)":"((?:[^"\\]|\\.)*)"', html):
        vid, title = m.group(1), m.group(2)
        out.setdefault(vid, bytes(title, "utf-8").decode("unicode_escape", "ignore"))
    for m in re.finditer(r'"reelWatchEndpoint":\{"videoId":"([\w-]{11})"', html):
        out.setdefault(m.group(1), "")
    return out


def missing_from_channel(db: DB, archived: dict[str, str]) -> list[dict[str, str]]:
    current = {r["video_id"] for r in db.q("SELECT video_id FROM channel_videos")}
    return [{"video_id": v, "title": t} for v, t in archived.items() if v not in current]


def write_missing_report(out_dir: Path, missing: list[dict[str, str]]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / "videos_eliminados_wayback.md"
    L = ["# Vídeos que existían antes del 2026-07-11 y ya no están en el canal (archive.org)", "",
         f"Total: {len(missing)}. Sirve para buscar sus archivos originales por título. No se restaura nada.", "",
         "| id | título |", "|---|---|"]
    L += [f"| {m['video_id']} | {m['title']} |" for m in missing]
    p.write_text("\n".join(L) + "\n", encoding="utf-8")
    return p
