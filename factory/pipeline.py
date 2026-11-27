"""Orquestador diario. Cada paso es independiente: si uno falla, se registra y se sigue."""
from __future__ import annotations

import traceback
from datetime import date
from typing import Any, Callable

from .db import DB
from .log import get_logger

log = get_logger("pipeline")


def _step(db: DB, name: str, fn: Callable[[], Any], report: dict) -> Any:
    try:
        res = fn()
        report[name] = {"ok": True, "result": res}
        return res
    except Exception as e:
        log.exception("Paso %s falló", name)
        db.event("error", "pipeline", f"{name}: {e}"[:500], detail=traceback.format_exc()[-2000:])
        report[name] = {"ok": False, "error": str(e)[:300]}
        return None


def daily(cfg, db: DB, day: str | None = None, phase: str = "all", online: bool = True) -> dict:
    """phase: 'prepare' (análisis+investigación+ideas+brief) | 'produce' | 'all'."""
    from . import ideas as ideas_mod
    from .learning import learn
    from .produce import produce_day
    from .publish import run_queue
    from .research import run_research

    day = day or date.today().isoformat()
    report: dict[str, Any] = {"day": day}
    yt = yta = None
    if online:
        try:
            from .youtube.auth import services
            yt, yta = services(cfg)
        except Exception as e:
            report["youtube"] = {"ok": False, "error": str(e)[:200]}

    if phase in ("prepare", "all"):
        if yt is not None:
            from .youtube.api import fetch_analytics, sync_channel
            _step(db, "sync_canal", lambda: sync_channel(cfg, db, yt), report)
            _step(db, "analytics", lambda: fetch_analytics(cfg, db, yta), report)
        _step(db, "analizar_fuentes", lambda: analyze_pending(cfg, db), report)
        _step(db, "aprendizaje", lambda: {k: v[:3] for k, v in learn(cfg, db).items()}, report)
        if online:
            _step(db, "investigacion", lambda: run_research(cfg, db, day, yt=yt), report)
        _step(db, "ideas", lambda: ideas_mod.generate(cfg, db, day), report)

    if phase in ("produce", "all"):
        sp = ideas_mod.day_dir(cfg, day) / "scripts.json"
        if sp.exists():
            _step(db, "importar_guiones", lambda: ideas_mod.import_scripts(cfg, db, day), report)
        _step(db, "produccion", lambda: summarize(produce_day(cfg, db, day)), report)
        if cfg.get("publish.auto_publish", False):
            _step(db, "publicacion", lambda: run_queue(cfg, db, yt, confirm=True), report)

    db.event("info", "pipeline", f"daily {day} {phase}: " + ", ".join(
        f"{k}={'ok' if v.get('ok') else 'FALLO'}" for k, v in report.items() if isinstance(v, dict)))
    return report


def analyze_pending(cfg, db: DB) -> int:
    from .analyze import analyze_source
    n = 0
    for r in db.q("SELECT id FROM sources WHERE status='ingested' AND kind IN ('own','catalog','asset_music','voice')"):
        try:
            analyze_source(cfg, db, r["id"])
            n += 1
        except Exception as e:
            db.event("error", "analyze", str(e)[:300], ref=str(r["id"]))
    return n


def summarize(results: list[dict]) -> dict:
    out: dict[str, int] = {}
    for r in results:
        out[r["status"]] = out.get(r["status"], 0) + 1
    return out
