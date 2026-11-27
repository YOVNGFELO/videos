"""CLI de la fábrica: `factory --help`."""
from __future__ import annotations

import json
import platform
import shutil
import sys
from datetime import date
from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.table import Table

from .config import load_config
from .db import DB, loads
from .log import setup_logging

app = typer.Typer(add_completion=False, help="YOVNGFELO Shorts Factory", no_args_is_help=True)
scripts_app = typer.Typer(help="Guiones escritos por la sesión de Claude Code")
review_app = typer.Typer(help="Revisión humana")
publish_app = typer.Typer(help="Cola de publicación en YouTube")
channel_app = typer.Typer(help="Datos del canal")
backups_app = typer.Typer(help="Búsqueda de copias de vídeos eliminados (solo lectura)")
app.add_typer(scripts_app, name="scripts")
app.add_typer(review_app, name="review")
app.add_typer(publish_app, name="publish")
app.add_typer(channel_app, name="channel")
app.add_typer(backups_app, name="backups")
con = Console()


def ctx():
    cfg = load_config()
    cfg.ensure_dirs()
    setup_logging(cfg.logs_dir)
    return cfg, DB(cfg.db_path)


def today() -> str:
    return date.today().isoformat()


@app.command()
def init():
    """Crea carpetas y base de datos."""
    cfg, db = ctx()
    con.print(f"[green]Listo.[/] Medios: {cfg.media}\nBase de datos: {cfg.db_path}")


@app.command()
def doctor():
    """Comprueba dependencias, codificador, credenciales y estado."""
    cfg, db = ctx()
    from .media import available_encoders, video_encoder_args
    t = Table("comprobación", "estado")
    t.add_row("Sistema", f"{platform.system()} {platform.machine()} · Python {sys.version.split()[0]}")
    t.add_row("ffmpeg", shutil.which("ffmpeg") or "[red]FALTA (brew install ffmpeg)")
    t.add_row("Codificador", " ".join(video_encoder_args(cfg)[:2]))
    t.add_row("VideoToolbox", "sí" if "h264_videotoolbox" in available_encoders() else "no")
    for mod in ("faster_whisper", "cv2", "librosa", "imagehash", "googleapiclient", "google_auth_oauthlib"):
        try:
            __import__(mod)
            t.add_row(mod, "[green]ok")
        except Exception as e:
            t.add_row(mod, f"[red]{type(e).__name__}")
    from .youtube.auth import client_secret_path, token_path
    t.add_row("client_secret.json", "[green]ok" if client_secret_path(cfg).exists() else "[yellow]falta (docs/GOOGLE_CLOUD.md)")
    t.add_row("Autorización OAuth", "[green]ok" if token_path(cfg).exists() else "[yellow]pendiente (factory auth)")
    t.add_row("Publicación", f"aprobación={'obligatoria' if cfg.get('publish.require_approval') else 'no'} · auto={cfg.get('publish.auto_publish')}")
    for k in ("own", "catalog", "asset_music", "voice"):
        n = db.one("SELECT COUNT(*) c FROM sources WHERE kind=?", (k,))["c"]
        t.add_row(f"fuentes {k}", str(n))
    con.print(t)


@app.command()
def auth():
    """Autoriza la fábrica en tu cuenta de YouTube (abre el navegador)."""
    cfg, db = ctx()
    from .youtube.auth import services
    yt, _ = services(cfg, interactive=True)
    ch = yt.channels().list(part="snippet", mine=True).execute()
    name = ch["items"][0]["snippet"]["title"] if ch.get("items") else "?"
    con.print(f"[green]Autorizado[/] para el canal: {name}")


@app.command()
def ingest(paths: List[Path], kind: str = typer.Option(..., help="own | catalog | reference | asset_music | asset_sfx | asset_image | voice"),
           license: Optional[str] = typer.Option(None, "--license", help="own | catalog | licensed | cc0 | cc-by | youtube-audio-library ..."),
           note: Optional[str] = typer.Option(None, help="Prueba/atribución de la licencia"),
           artist: Optional[str] = typer.Option(None), no_proxy: bool = False):
    """Registra archivos (sin modificarlos)."""
    cfg, db = ctx()
    from .ingest import ingest_paths
    from .rights import RightsError
    try:
        res = ingest_paths(cfg, db, paths, kind, license, note, artist, make_proxies=not no_proxy)
    except RightsError as e:
        con.print(f"[red]Bloqueado:[/] {e}")
        raise typer.Exit(1)
    t = Table("archivo", "estado", "id", "detalle")
    for r in res:
        t.add_row(r.path.name, r.status, str(r.source_id or ""), r.message)
    con.print(t)


@app.command()
def analyze(source_id: Optional[int] = typer.Argument(None), all_pending: bool = typer.Option(True, "--all/--one")):
    """Analiza fuentes (transcripción, escenas, energía, beats, caras)."""
    cfg, db = ctx()
    from .analyze import analyze_source
    from .pipeline import analyze_pending
    if source_id:
        analyze_source(cfg, db, source_id)
        con.print(f"[green]Analizada fuente {source_id}")
    else:
        con.print(f"Analizadas: {analyze_pending(cfg, db)}")


@app.command()
def highlights(source_id: int, top: int = 5):
    """Muestra los fragmentos más interesantes de una fuente."""
    cfg, db = ctx()
    from .highlights import find_highlights
    r = db.one("SELECT * FROM sources WHERE id=?", (source_id,))
    mode = "music" if r["kind"] == "catalog" else "speech"
    for h in find_highlights(loads(r["analysis_json"], {}) or {}, r["duration_s"], top_k=top, mode=mode):
        con.print(f"{h.start:7.1f}s → {h.end:7.1f}s  score={h.score:.2f}  {', '.join(h.reasons)}")


@app.command()
def verify():
    """Comprueba que ningún original haya sido modificado."""
    cfg, db = ctx()
    from .ingest import verify_originals
    probs = verify_originals(db)
    if not probs:
        con.print("[green]Todos los originales intactos.")
    for p in probs:
        con.print(f"[red]{p}")


@channel_app.command("sync")
def channel_sync():
    """Sincroniza vídeos y estadísticas de tu canal (YouTube Data + Analytics API)."""
    cfg, db = ctx()
    from .youtube.api import fetch_analytics, sync_channel
    from .youtube.auth import services
    yt, yta = services(cfg)
    con.print(sync_channel(cfg, db, yt))
    con.print(f"analytics: {fetch_analytics(cfg, db, yta)} vídeos")


@app.command()
def learn():
    """Recalcula qué funciona en el canal y muestra el informe."""
    cfg, db = ctx()
    from .learning import learn as _learn, report
    _learn(cfg, db)
    txt = report(db)
    (cfg.daily_dir / "aprendizaje.md").write_text(txt, encoding="utf-8")
    con.print(txt)


@app.command()
def research(day: str = typer.Option(None)):
    """Investigación diaria del nicho (noticias + YouTube + competidores)."""
    cfg, db = ctx()
    from .research import run_research
    yt = None
    try:
        from .youtube.auth import services
        yt, _ = services(cfg)
    except Exception as e:
        con.print(f"[yellow]Sin YouTube API ({e}); solo noticias.")
    con.print(run_research(cfg, db, day or today(), yt=yt))


@app.command()
def ideas(day: str = typer.Option(None)):
    """Genera 20 ideas, selecciona 10 y escribe informe + encargo de guiones."""
    cfg, db = ctx()
    from .ideas import generate
    res = generate(cfg, db, day or today())
    con.print(res)
    con.print(f"Informe: {cfg.daily_dir / res['day'] / 'informe.md'}")


@scripts_app.command("import")
def scripts_import(day: str = typer.Argument(None), path: Optional[Path] = None):
    """Valida e importa daily/<día>/scripts.json."""
    cfg, db = ctx()
    from .ideas import import_scripts
    con.print(import_scripts(cfg, db, day or today(), path))


@app.command()
def produce(day: str = typer.Option(None), workers: int = typer.Option(None), retry: bool = False):
    """Produce los Shorts del día (2 en paralelo en tu Mac)."""
    cfg, db = ctx()
    from .produce import produce_day
    for r in produce_day(cfg, db, day or today(), workers, retry_errors=retry):
        color = {"in_review": "green", "error": "red"}.get(r["status"], "yellow")
        con.print(f"[{color}]#{r['id']} {r['status']}[/] {r.get('path') or ''} {r.get('error') or ''}")


@review_app.command("list")
def review_list():
    cfg, db = ctx()
    t = Table("id", "día", "formato", "dur", "título", "archivo")
    for r in db.q("SELECT * FROM productions WHERE status='in_review' ORDER BY day, id"):
        t.add_row(str(r["id"]), r["day"], r["format"], f"{r['duration_s'] or 0:.1f}", r["title"] or "", r["output_path"] or "")
    con.print(t)


@review_app.command("approve")
def review_approve(ids: List[int], note: Optional[str] = None, title: Optional[str] = None):
    cfg, db = ctx()
    from .package import run_checks
    from .publish import PublishBlocked, approve, edit_metadata
    for i in ids:
        try:
            if title:
                edit_metadata(db, i, title=title)
                run_checks(cfg, db, i)
            approve(db, i, note)
            con.print(f"[green]#{i} aprobado")
        except PublishBlocked as e:
            con.print(f"[red]#{i}: {e}")


@review_app.command("reject")
def review_reject(ids: List[int], note: Optional[str] = None):
    cfg, db = ctx()
    from .publish import reject
    for i in ids:
        reject(cfg, db, i, note)
        con.print(f"[yellow]#{i} rechazado")


@publish_app.command("run")
def publish_run(confirm: bool = typer.Option(False, "--confirm", help="Sin esto solo simula"),
                limit: int = typer.Option(None)):
    """Sube como PRIVADO y programa (publishAt) los Shorts aprobados."""
    cfg, db = ctx()
    from .publish import run_queue
    yt = None
    if confirm:
        from .youtube.auth import services
        yt, _ = services(cfg)
    for r in run_queue(cfg, db, yt, confirm=confirm, limit=limit):
        con.print(r)


@publish_app.command("slots")
def publish_slots(n: int = 10):
    cfg, db = ctx()
    from .publish import next_slots
    for s in next_slots(cfg, db, n):
        con.print(s)


@app.command()
def daily(phase: str = typer.Option("all", help="prepare | produce | all"), day: str = typer.Option(None),
          offline: bool = False):
    """Ejecuta el ciclo diario completo."""
    cfg, db = ctx()
    from .pipeline import daily as _daily
    rep = _daily(cfg, db, day or today(), phase, online=not offline)
    (cfg.daily_dir / (day or today())).mkdir(parents=True, exist_ok=True)
    (cfg.daily_dir / (day or today()) / f"pipeline_{phase}.json").write_text(
        json.dumps(rep, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    for k, v in rep.items():
        if isinstance(v, dict):
            con.print(f"{'[green]✔' if v.get('ok') else '[red]✘'}[/] {k}: {v.get('result', v.get('error'))}")


@app.command()
def status(day: str = typer.Option(None)):
    """Resumen del día y avance hacia el objetivo."""
    cfg, db = ctx()
    d = day or today()
    target = cfg.get("daily_target", 10)
    rows = db.q("SELECT status, COUNT(*) c FROM productions WHERE day=? GROUP BY status", (d,))
    st = {r["status"]: r["c"] for r in rows}
    done = sum(st.get(s, 0) for s in ("in_review", "approved", "scheduled", "published"))
    con.print(f"[bold]{d}[/]: {done}/{target} listos · {st}")
    errs = db.q("SELECT at, module, message FROM events WHERE level='error' ORDER BY id DESC LIMIT 5")
    for e in errs:
        con.print(f"[red]{e['at']} {e['module']}: {e['message']}")


@app.command()
def dashboard(port: int = 8765):
    """Panel de control en http://127.0.0.1:8765"""
    cfg, db = ctx()
    from .dashboard import serve
    serve(cfg, port=port)


@backups_app.command("scan")
def backups_scan(paths: List[str] = typer.Argument(None), before: str = "2026-07-11", hashes: bool = False):
    """Busca en tu Mac/discos vídeos cortos anteriores al borrado (no restaura nada)."""
    cfg, db = ctx()
    from .backups import DEFAULT_MAC_PATHS, scan
    res = scan(db, paths or DEFAULT_MAC_PATHS, cfg.daily_dir / "backups", before, with_hash=hashes)
    con.print(res)


@backups_app.command("wayback")
def backups_wayback(handle: str = "@yovngfelo", before: str = "2026-07-11"):
    """Reconstruye desde archive.org la lista de vídeos que ya no están en el canal."""
    cfg, db = ctx()
    from .backups import missing_from_channel, wayback_ids, write_missing_report
    found = wayback_ids(handle, before)
    if not db.one("SELECT COUNT(*) c FROM channel_videos")["c"]:
        con.print("[yellow]Primero ejecuta `factory channel sync` para comparar con el canal actual.")
    miss = missing_from_channel(db, found)
    p = write_missing_report(cfg.daily_dir / "backups", miss)
    con.print(f"IDs archivados: {len(found)} · ya no están en el canal: {len(miss)} · informe: {p}")


if __name__ == "__main__":
    app()
