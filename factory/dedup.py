"""Detección de duplicados: huella visual (pHash), solapes de fuente y títulos."""
from __future__ import annotations

import difflib
import re
import tempfile
import unicodedata
from pathlib import Path

from .db import DB, loads
from .media import extract_frame, ffprobe

PHASH_POINTS = (0.15, 0.35, 0.55, 0.75, 0.92)


def video_phash(path: Path) -> str:
    import imagehash
    from PIL import Image
    dur = ffprobe(path)["duration_s"] or 1
    hashes = []
    with tempfile.TemporaryDirectory() as td:
        for i, p in enumerate(PHASH_POINTS):
            fp = extract_frame(path, dur * p, Path(td) / f"{i}.png", width=256)
            with Image.open(fp) as im:
                hashes.append(str(imagehash.phash(im)))
    return "-".join(hashes)


def phash_distance(a: str, b: str) -> int:
    import imagehash
    pa, pb = a.split("-"), b.split("-")
    if len(pa) != len(pb):
        return 10 ** 6
    return sum(imagehash.hex_to_hash(x) - imagehash.hex_to_hash(y) for x, y in zip(pa, pb))


def find_visual_duplicate(db: DB, phash: str, exclude_id: int | None = None,
                          threshold: int = 40) -> int | None:
    for r in db.q("SELECT id, phash FROM productions WHERE phash IS NOT NULL "
                  "AND status NOT IN ('rejected','error')"):
        if r["id"] == exclude_id:
            continue
        if phash_distance(phash, r["phash"]) <= threshold:
            return r["id"]
    return None


def segment_overlaps(db: DB, plan: dict, exclude_id: int | None = None,
                     min_overlap: float = 0.5) -> list[str]:
    """Detecta si los mismos segundos de una fuente ya se usaron en otra producción."""
    mine = [(s["source_id"], float(s["start"]), float(s["end"])) for s in plan.get("segments", [])
            if "source_id" in s]
    if not mine:
        return []
    out = []
    for r in db.q("SELECT id, plan_json FROM productions WHERE plan_json IS NOT NULL "
                  "AND status NOT IN ('rejected','error')"):
        if r["id"] == exclude_id:
            continue
        for s in (loads(r["plan_json"], {}) or {}).get("segments", []):
            if "source_id" not in s:
                continue
            for sid, a, b in mine:
                if s["source_id"] != sid:
                    continue
                inter = max(0.0, min(b, float(s["end"])) - max(a, float(s["start"])))
                if inter / max(0.1, b - a) >= min_overlap:
                    out.append(f"fuente {sid} {a:.0f}-{b:.0f}s ya usada en producción {r['id']}")
    return out


def norm_title(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"#\S+", " ", t)
    t = re.sub(r"[^a-z0-9ñ ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def similar_titles(db: DB, title: str, threshold: float = 0.88,
                   exclude_production: int | None = None) -> list[str]:
    nt = norm_title(title)
    if not nt:
        return []
    hits = []
    rows = [(r["title"], "canal") for r in db.q("SELECT title FROM channel_videos WHERE title IS NOT NULL")]
    rows += [(r["title"], f"producción {r['id']}") for r in db.q(
        "SELECT id, title FROM productions WHERE title IS NOT NULL AND status NOT IN ('rejected','error')")
        if r["id"] != exclude_production]
    for t, where in rows:
        if difflib.SequenceMatcher(None, nt, norm_title(t)).ratio() >= threshold:
            hits.append(f"'{t}' ({where})")
    return hits
