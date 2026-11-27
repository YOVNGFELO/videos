"""Ingesta: registra archivos sin modificarlos, evita duplicados y crea proxies."""
from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from .db import DB, now_iso
from .log import get_logger
from .media import MediaError, extract_analysis_audio, ffprobe, make_proxy, sha256_file
from .rights import validate_declaration

log = get_logger("ingest")

KIND_DIR = {"own": "originals", "catalog": "catalog", "reference": "references"}


@dataclass
class IngestResult:
    path: Path
    status: str          # new | duplicate | skipped | error
    source_id: int | None = None
    message: str = ""


def _media_type(cfg, path: Path) -> str | None:
    ext = path.suffix.lower()
    if ext in cfg.get("ingest.video_extensions", []):
        return "video"
    if ext in cfg.get("ingest.audio_extensions", []):
        return "audio"
    if ext in cfg.get("ingest.image_extensions", []):
        return "image"
    return None


def iter_files(paths: list[Path]):
    for p in paths:
        p = Path(p).expanduser()
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not f.name.startswith("."):
                    yield f
        elif p.is_file():
            yield p


def protect(path: Path) -> None:
    """Quita permisos de escritura (no modifica el contenido)."""
    mode = path.stat().st_mode
    os.chmod(path, mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))


def ingest_paths(cfg, db: DB, paths: list[Path], kind: str, license_: str | None,
                 note: str | None = None, artist: str | None = None,
                 make_proxies: bool = True) -> list[IngestResult]:
    validate_declaration(cfg, kind, license_, note)
    results: list[IngestResult] = []
    for f in iter_files(paths):
        mtype = _media_type(cfg, f)
        if not mtype:
            results.append(IngestResult(f, "skipped", message="extensión no soportada"))
            continue
        try:
            results.append(_ingest_one(cfg, db, f, kind, mtype, license_, note, artist, make_proxies))
        except Exception as e:  # registrar y seguir con el lote
            log.exception("Error ingiriendo %s", f)
            db.event("error", "ingest", str(e)[:500], ref=str(f))
            results.append(IngestResult(f, "error", message=str(e)[:300]))
    return results


def _ingest_one(cfg, db: DB, f: Path, kind: str, mtype: str, license_: str | None,
                note: str | None, artist: str | None, make_proxies: bool) -> IngestResult:
    digest = sha256_file(f)
    dup = db.one("SELECT id, path FROM sources WHERE sha256=?", (digest,))
    if dup:
        return IngestResult(f, "duplicate", dup["id"], f"ya registrado como {dup['path']}")

    meta = ffprobe(f) if mtype in ("video", "audio") else {}
    if mtype == "image":
        try:
            from PIL import Image
            with Image.open(f) as im:
                meta = {"width": im.width, "height": im.height}
        except Exception as e:  # pragma: no cover
            raise MediaError(f"Imagen ilegible: {e}") from e

    proxy_path = audio_path = None
    short = digest[:16]
    if make_proxies and mtype == "video":
        proxy_path = make_proxy(f, cfg.media_dir("proxies") / f"{short}.mp4",
                                cfg.get("ingest.proxy_height", 480))
    if make_proxies and mtype in ("video", "audio") and meta.get("has_audio"):
        audio_path = extract_analysis_audio(f, cfg.media_dir("proxies") / f"{short}.wav",
                                            cfg.get("ingest.analysis_audio_rate", 16000))

    sid = db.insert("sources", {
        "sha256": digest, "path": str(f.resolve()), "kind": kind, "media_type": mtype,
        "license": license_ or "none", "license_note": note, "artist": artist,
        "title": f.stem,
        "duration_s": meta.get("duration_s"), "width": meta.get("width"),
        "height": meta.get("height"), "fps": meta.get("fps"),
        "has_audio": int(bool(meta.get("has_audio"))),
        "proxy_path": str(proxy_path) if proxy_path else None,
        "audio_path": str(audio_path) if audio_path else None,
        "status": "ingested", "ingested_at": now_iso(),
    })
    if cfg.get("ingest.protect_originals", True) and kind in ("own", "catalog"):
        try:
            protect(f)
        except PermissionError:
            log.warning("No se pudieron quitar permisos de escritura a %s", f)
    db.event("info", "ingest", f"registrado {kind}/{mtype}", ref=str(sid))
    return IngestResult(f, "new", sid)


def verify_originals(db: DB) -> list[tuple[int, str, str]]:
    """Comprueba que ningún original haya cambiado o desaparecido."""
    problems = []
    for r in db.q("SELECT id, path, sha256 FROM sources WHERE kind IN ('own','catalog')"):
        p = Path(r["path"])
        if not p.exists():
            problems.append((r["id"], r["path"], "no existe"))
        elif sha256_file(p) != r["sha256"]:
            problems.append((r["id"], r["path"], "contenido modificado"))
    return problems
