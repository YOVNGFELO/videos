"""Panel de control local (http://127.0.0.1:8765). Solo librería estándar.

Muestra tendencias, 20 ideas, 10 seleccionadas, producción, revisión (con reproductor y
botones aprobar/rechazar), publicados, estadísticas, aprendizaje y errores.
"""
from __future__ import annotations

import html
import json
import secrets
import urllib.parse
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .db import DB, loads
from .learning import weights

CSS = """
body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;margin:0;background:#0f1115;color:#e8e8ea}
header{padding:16px 24px;background:#171a21;display:flex;gap:24px;align-items:center;position:sticky;top:0}
header h1{font-size:18px;margin:0}header a{color:#9ab;text-decoration:none;font-size:14px}
main{padding:20px 24px;max-width:1400px}section{margin-bottom:36px}
h2{font-size:16px;border-bottom:1px solid #2a2f3a;padding-bottom:6px}
.kpis{display:flex;gap:12px;flex-wrap:wrap}.kpi{background:#171a21;border-radius:10px;padding:12px 16px;min-width:120px}
.kpi b{display:block;font-size:24px}.kpi span{font-size:12px;color:#9aa}
table{border-collapse:collapse;width:100%;font-size:13px}td,th{padding:6px 8px;border-bottom:1px solid #222733;text-align:left;vertical-align:top}
th{color:#9aa;font-weight:600}a{color:#7cc4ff}.sel{color:#ffd54a}.bad{color:#ff6b6b}.ok{color:#5bd68a}
.cards{display:flex;flex-wrap:wrap;gap:16px}.card{background:#171a21;border-radius:12px;padding:12px;width:300px}
.card video{width:100%;border-radius:8px;background:#000;aspect-ratio:9/16}
.card form{display:inline}button{border:0;border-radius:6px;padding:6px 12px;cursor:pointer;font-weight:600}
.ap{background:#2e7d32;color:#fff}.rj{background:#8e2424;color:#fff}input[type=text]{width:95%;background:#0f1115;color:#eee;border:1px solid #333;border-radius:4px;padding:4px}
.bar{height:8px;background:#222;border-radius:4px;overflow:hidden}.bar i{display:block;height:100%;background:#5bd68a}
small{color:#9aa}
"""

STATUS_LABEL = {"planned": "planificado", "rendering": "renderizando", "rendered": "renderizado",
                "in_review": "pendiente de aprobación", "approved": "aprobado", "rejected": "rechazado",
                "scheduled": "programado", "published": "publicado", "error": "error"}


def e(x) -> str:
    return html.escape("" if x is None else str(x))


def render_page(cfg, db: DB, day: str, token: str) -> str:
    target = int(cfg.get("daily_target", 10))
    st = {r["status"]: r["c"] for r in db.q("SELECT status, COUNT(*) c FROM productions WHERE day=? GROUP BY status", (day,))}
    done = sum(st.get(s, 0) for s in ("in_review", "approved", "scheduled", "published"))
    pct = min(100, int(100 * done / max(1, target)))
    errs_today = db.one("SELECT COUNT(*) c FROM events WHERE level='error' AND at>=?", (day,))["c"]

    P = [f"<!doctype html><meta charset=utf-8><title>YOVNGFELO Factory · {e(day)}</title><style>{CSS}</style>",
         "<header><h1>YOVNGFELO Shorts Factory</h1>",
         *[f"<a href='#{a}'>{t}</a>" for a, t in (("tendencias", "Tendencias"), ("ideas", "Ideas"),
           ("produccion", "Producción"), ("revision", "Revisión"), ("publicados", "Publicados"),
           ("aprendizaje", "Aprendizaje"), ("errores", "Errores"))],
         f"<form style='margin-left:auto'><input type=date name=day value='{e(day)}' onchange='this.form.submit()'></form></header><main>",
         "<section><div class=kpis>",
         f"<div class=kpi><b>{done}/{target}</b><span>Shorts listos hoy</span><div class=bar><i style='width:{pct}%'></i></div></div>"]
    for s in ("planned", "rendering", "in_review", "approved", "scheduled", "error"):
        P.append(f"<div class=kpi><b>{st.get(s, 0)}</b><span>{STATUS_LABEL[s]}</span></div>")
    P.append(f"<div class=kpi><b class={'bad' if errs_today else 'ok'}>{errs_today}</b><span>errores hoy</span></div>")
    P.append(f"<div class=kpi><b>{db.usage(day, 'youtube')}</b><span>cuota YouTube usada</span></div></div></section>")

    # tendencias
    P.append("<section id=tendencias><h2>Tendencias y noticias del nicho</h2><table><tr><th>relevancia</th><th>título</th><th>entidades</th><th>fuente</th><th>métricas</th></tr>")
    for r in db.q("SELECT * FROM research_items WHERE day=? ORDER BY relevance DESC LIMIT 40", (day,)):
        m = loads(r["metrics_json"], {}) or {}
        met = f"{m.get('views', '')} vistas · {m.get('vph', '')} v/h" if m.get("views") is not None else e(m.get("outlet", ""))
        P.append(f"<tr><td>{r['relevance']:.2f}</td><td>{e(r['title'])}</td><td>{e(', '.join(loads(r['entities_json'], [])))}</td>"
                 f"<td><a href='{e(r['url'])}' target=_blank>{e(r['source'])}</a></td><td>{met}</td></tr>")
    P.append("</table></section>")

    # ideas
    P.append("<section id=ideas><h2>Ideas del día (★ seleccionadas)</h2><table><tr><th></th><th>formato</th><th>tema</th><th>puntuación</th><th>estado</th><th>fuentes</th></tr>")
    for r in db.q("SELECT * FROM ideas WHERE day=? ORDER BY selected DESC, score DESC", (day,)):
        mat = loads(r["material_json"], {}) or {}
        star = "<span class=sel>★</span>" if r["selected"] else ""
        star += " 🧪" if mat.get("explore") else ""
        srcs = " ".join(f"<a href='{e(u)}' target=_blank>[{i + 1}]</a>" for i, u in enumerate(loads(r["source_urls_json"], [])))
        P.append(f"<tr><td>{star}</td><td>{e(r['format'])}</td><td>{e(r['topic'])}</td><td title='{e(r['score_detail_json'])}'>{r['score']:.3f}</td><td>{e(r['status'])}</td><td>{srcs}</td></tr>")
    P.append("</table></section>")

    # producción
    P.append("<section id=produccion><h2>Producción</h2><table><tr><th>id</th><th>formato</th><th>título</th><th>estado</th><th>duración</th><th>detalle</th></tr>")
    for r in db.q("SELECT * FROM productions WHERE day=? ORDER BY id", (day,)):
        cls = "bad" if r["status"] == "error" else ""
        P.append(f"<tr><td>{r['id']}</td><td>{e(r['format'])}</td><td>{e(r['title'])}</td><td class={cls}>{e(STATUS_LABEL.get(r['status'], r['status']))}</td>"
                 f"<td>{(r['duration_s'] or 0):.1f}s</td><td><small>{e(r['error'] or '')}</small></td></tr>")
    P.append("</table></section>")

    # revisión
    P.append("<section id=revision><h2>Pendientes de aprobación</h2><div class=cards>")
    for r in db.q("SELECT * FROM productions WHERE status='in_review' ORDER BY day, id"):
        checks = loads(r["checks_json"], {}) or {}
        chk = " ".join(f"<span class={'ok' if v['ok'] else 'bad'}>{'✔' if v['ok'] else '✘'} {e(k)}</span>"
                       for k, v in checks.items() if not k.startswith("_"))
        P.append(f"<div class=card><video src='/video/{r['id']}' controls preload=metadata playsinline></video>"
                 f"<form method=post action='/approve/{r['id']}'><input type=hidden name=t value='{token}'>"
                 f"<p><b>#{r['id']}</b> · {e(r['format'])} · {(r['duration_s'] or 0):.1f}s</p>"
                 f"<p>Título:<br><input type=text name=title value='{e(r['title'])}'></p>"
                 f"<p><small>{e(r['description'] or '')[:300]}</small></p><p><small>{chk}</small></p>"
                 f"<button class=ap>Aprobar</button></form> "
                 f"<form method=post action='/reject/{r['id']}'><input type=hidden name=t value='{token}'>"
                 f"<button class=rj>Rechazar</button></form></div>")
    P.append("</div></section>")

    # publicados
    P.append("<section id=publicados><h2>Programados y publicados</h2><table><tr><th>programado</th><th>vídeo</th><th>título</th><th>vistas</th><th>retención</th><th>subs</th></tr>")
    for r in db.q("SELECT pub.*, p.title FROM publications pub JOIN productions p ON p.id=pub.production_id ORDER BY pub.publish_at DESC LIMIT 100"):
        s = db.one("SELECT * FROM video_stats WHERE video_id=? ORDER BY taken_at DESC LIMIT 1", (r["video_id"],))
        P.append(f"<tr><td>{e(r['publish_at'])}</td><td><a href='https://youtu.be/{e(r['video_id'])}' target=_blank>{e(r['video_id'])}</a></td>"
                 f"<td>{e(r['title'])}</td><td>{s['views'] if s else ''}</td><td>{(s['avg_view_pct'] or '') if s else ''}</td><td>{(s['subs_gained'] or '') if s else ''}</td></tr>")
    P.append("</table></section>")

    # aprendizaje
    w = weights(db)
    P.append("<section id=aprendizaje><h2>Qué funciona (aprendizaje)</h2><div class=cards>")
    for dim, label in (("format", "Formato"), ("hook", "Gancho"), ("duration", "Duración"), ("hour", "Hora"), ("entity", "Artista/tema")):
        vals = sorted(w.get(dim, {}).items(), key=lambda kv: kv[1]["score"], reverse=True)[:10]
        rows = "".join(f"<tr><td>{e(v)}</td><td>{d['n']}</td><td class={'ok' if d['score'] > 0 else 'bad'}>{d['score']:+.2f}</td></tr>" for v, d in vals)
        P.append(f"<div class=card><b>{label}</b><table><tr><th>valor</th><th>n</th><th>peso</th></tr>{rows}</table></div>")
    P.append("</div></section>")

    # errores
    P.append("<section id=errores><h2>Errores y avisos recientes</h2><table><tr><th>cuándo</th><th>nivel</th><th>módulo</th><th>ref</th><th>mensaje</th></tr>")
    for r in db.q("SELECT * FROM events WHERE level IN ('error','warning') ORDER BY id DESC LIMIT 60"):
        P.append(f"<tr><td>{e(r['at'])}</td><td class={'bad' if r['level'] == 'error' else ''}>{e(r['level'])}</td><td>{e(r['module'])}</td><td>{e(r['ref'])}</td><td>{e(r['message'])}</td></tr>")
    P.append("</table></section></main>")
    return "".join(P)


def make_handler(cfg, db_path: Path, token: str):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):  # silencioso
            pass

        def _db(self) -> DB:
            return DB(db_path)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            if u.path == "/":
                day = urllib.parse.parse_qs(u.query).get("day", [date.today().isoformat()])[0]
                db = self._db()
                try:
                    body = render_page(cfg, db, day, token).encode()
                finally:
                    db.close()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if u.path.startswith("/video/"):
                return self._video(u.path.rsplit("/", 1)[-1])
            self.send_error(404)

        def _video(self, pid: str):
            db = self._db()
            try:
                r = db.one("SELECT output_path FROM productions WHERE id=?", (int(pid),)) if pid.isdigit() else None
            finally:
                db.close()
            if not r or not r["output_path"] or not Path(r["output_path"]).exists():
                return self.send_error(404)
            p = Path(r["output_path"])
            size = p.stat().st_size
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            if rng and rng.startswith("bytes="):
                a, _, b = rng[6:].partition("-")
                start = int(a) if a else 0
                end = int(b) if b else size - 1
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            with open(p, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    left -= len(chunk)

        def do_POST(self):
            from .publish import PublishBlocked, approve, edit_metadata, reject
            n = int(self.headers.get("Content-Length", 0))
            form = urllib.parse.parse_qs(self.rfile.read(n).decode())
            if form.get("t", [""])[0] != token:
                return self.send_error(403)
            parts = self.path.strip("/").split("/")
            if len(parts) != 2 or not parts[1].isdigit():
                return self.send_error(404)
            action, pid = parts[0], int(parts[1])
            db = self._db()
            try:
                if action == "approve":
                    t = form.get("title", [""])[0].strip()
                    if t:
                        edit_metadata(db, pid, title=t)
                        from .package import run_checks
                        run_checks(cfg, db, pid)
                    approve(db, pid, note="panel")
                elif action == "reject":
                    reject(cfg, db, pid, note="panel")
            except PublishBlocked as ex:
                db.event("warning", "review", str(ex), ref=str(pid))
            finally:
                db.close()
            self.send_response(303)
            self.send_header("Location", "/#revision")
            self.end_headers()
    return H


def serve(cfg, host: str = "127.0.0.1", port: int = 8765) -> None:
    token = secrets.token_urlsafe(16)
    srv = ThreadingHTTPServer((host, port), make_handler(cfg, cfg.db_path, token))
    print(f"Panel en http://{host}:{port}  (Ctrl+C para salir)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
