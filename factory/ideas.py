"""Ideas diarias: 20 candidatas → 10 seleccionadas, con diversidad y sin repeticiones.

Las ideas salen de tres fuentes reales:
  * research_items (noticias / YouTube / competidores) → urban_news, industry_story
  * catálogo musical autorizado (sources.kind='catalog') → catalog_snippet, catalog_versus
  * material propio (sources.kind='own') → own_clip, meme_pov, core_series
"""
from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .db import DB, loads, now_iso
from .learning import _norm, multiplier, weights

NEWS_FORMATS = ("urban_news", "industry_story")


def fingerprint(fmt: str, topic: str, extra: str = "") -> str:
    return hashlib.sha1(f"{fmt}|{_norm(topic)[:80]}|{extra}".encode()).hexdigest()[:20]


def _recent_fps(db: DB, days: int = 45) -> set[str]:
    since = (date.today() - timedelta(days=days)).isoformat()
    return {r["fingerprint"] for r in db.q("SELECT fingerprint FROM ideas WHERE day>=? AND selected=1", (since,))}


def _used_sources(db: DB, days: int = 14) -> Counter:
    since = (date.today() - timedelta(days=days)).isoformat()
    c: Counter = Counter()
    for r in db.q("SELECT source_ids_json FROM productions WHERE day>=? AND status NOT IN ('rejected','error')", (since,)):
        for sid in loads(r["source_ids_json"], []) or []:
            c[sid] += 1
    return c


def candidates(cfg, db: DB, day: str) -> list[dict[str, Any]]:
    w = weights(db)
    out: list[dict[str, Any]] = []
    fmt_cfg = (cfg.profile or {}).get("formats", {})

    # --- desde investigación ---
    since = (date.fromisoformat(day) - timedelta(days=2)).isoformat()
    for r in db.q("SELECT * FROM research_items WHERE day>=? ORDER BY relevance DESC LIMIT 60", (since,)):
        ents = loads(r["entities_json"], []) or []
        title = r["title"]
        fmt = "industry_story" if any(k in _norm(title) for k in ("historia", "anecdota", "antes de", "cuenta", "recuerda", "revela")) else "urban_news"
        out.append({
            "format": fmt, "topic": title, "entities": ents,
            "angle": f"Comentario original sobre: {title}",
            "hook": f"{(ents[0].upper() if ents else 'ATENCIÓN')}: {title[:60]}",
            "source_urls": [r["url"]], "material": fmt_cfg.get(fmt, {}).get("material", ["voice"]),
            "base": float(r["relevance"] or 0), "ref": f"research:{r['id']}",
        })

    used = _used_sources(db)
    # --- desde catálogo ---
    cat = db.q("SELECT id, title, artist, duration_s FROM sources WHERE kind='catalog' AND media_type IN ('video','audio')")
    for r in cat:
        name = r["title"] or f"tema {r['id']}"
        artist = r["artist"] or ""
        fatigue = 0.6 ** used.get(r["id"], 0)
        out.append({"format": "catalog_snippet", "topic": f"{artist} – {name}".strip(" –"),
                    "entities": [artist] if artist else [], "angle": "El mejor momento del tema",
                    "hook": "", "source_urls": [], "material": ["catalog"], "source_ids": [r["id"]],
                    "base": 0.55 * fatigue, "ref": f"catalog:{r['id']}"})
    if len(cat) >= 2:
        rnd = random.Random(day)
        pairs = [(a, b) for i, a in enumerate(cat) for b in cat[i + 1:]]
        rnd.shuffle(pairs)
        for a, b in pairs[:4]:
            out.append({"format": "catalog_versus",
                        "topic": f"¿Cuál es mejor? {a['title']} vs {b['title']}",
                        "entities": [x for x in (a["artist"], b["artist"]) if x],
                        "angle": "Enfrentar dos temas del catálogo", "hook": "¿CUÁL ES MEJOR? 1 o 2",
                        "source_urls": [], "material": ["catalog"], "source_ids": [a["id"], b["id"]],
                        "base": 0.5 * 0.7 ** (used.get(a["id"], 0) + used.get(b["id"], 0)),
                        "ref": f"versus:{a['id']}-{b['id']}"})

    # --- desde material propio ---
    own = db.q("SELECT id, title, duration_s FROM sources WHERE kind='own' AND media_type='video' AND status='analyzed'")
    for r in own:
        fatigue = 0.7 ** used.get(r["id"], 0)
        for fmt, base in (("own_clip", 0.6), ("meme_pov", 0.45)):
            out.append({"format": fmt, "topic": f"Momento de '{r['title']}'", "entities": [],
                        "angle": "Fragmento destacado detectado automáticamente", "hook": "",
                        "source_urls": [], "material": ["own"], "source_ids": [r["id"]],
                        "base": base * fatigue, "ref": f"own:{r['id']}:{fmt}"})
    if len(own) + len(cat) >= 3:
        n = 1 + db.one("SELECT COUNT(*) c FROM productions WHERE format='core_series'")["c"]
        out.append({"format": "core_series", "topic": f"YOVNGFELO CORE {n}", "entities": [],
                    "angle": "Recopilación rápida de los mejores momentos propios/catálogo",
                    "hook": f"CORE {n}", "source_urls": [], "material": ["own", "catalog"],
                    "source_ids": [r["id"] for r in (own + cat)][:8], "base": 0.55, "ref": f"core:{n}"})

    # puntuación con lo aprendido
    for c in out:
        m_fmt = multiplier(w, "format", c["format"])
        m_ent = max((multiplier(w, "entity", e) for e in c["entities"]), default=1.0)
        c["score"] = round(c["base"] * m_fmt * m_ent, 4)
        c["score_detail"] = {"base": round(c["base"], 3), "formato": round(m_fmt, 2), "entidad": round(m_ent, 2)}
        c["fingerprint"] = fingerprint(c["format"], c["topic"], c["ref"].split(":")[0])
    return out


def generate(cfg, db: DB, day: str | None = None, n_ideas: int | None = None,
             n_select: int | None = None) -> dict[str, Any]:
    day = day or date.today().isoformat()
    n_ideas = n_ideas or int(cfg.get("research.ideas_per_day", 20))
    n_select = n_select or int(cfg.get("research.selected_per_day", 10))
    explore = int(cfg.get("learning.explore_slots", 3))
    recent = _recent_fps(db)

    cands = [c for c in candidates(cfg, db, day) if c["fingerprint"] not in recent]
    # dedupe por tema dentro del día
    seen, uniq = set(), []
    for c in sorted(cands, key=lambda x: x["score"], reverse=True):
        k = (c["format"], _norm(c["topic"])[:50])
        if k not in seen:
            seen.add(k)
            uniq.append(c)
    pool = _diverse(uniq, n_ideas, per_format=6, per_entity=4)

    # selección: explotación + exploración, con límites de diversidad
    selected = _diverse(pool, n_select - explore, per_format=4, per_entity=2)
    fmt_count = Counter(c["format"] for c in selected)
    rest = [c for c in pool if c not in selected]
    rest.sort(key=lambda c: (fmt_count[c["format"]], -c["score"]))  # formatos menos usados primero
    for c in rest:
        if len(selected) >= n_select:
            break
        c["explore"] = True
        selected.append(c)
        fmt_count[c["format"]] += 1

    db.exec("DELETE FROM ideas WHERE day=? AND status IN ('proposed','selected')", (day,))
    for c in pool:
        sel = c in selected
        db.insert("ideas", {
            "day": day, "format": c["format"], "topic": c["topic"][:300], "angle": c["angle"],
            "hook": c["hook"], "entities_json": c["entities"], "source_urls_json": c["source_urls"],
            "material_json": {"kinds": c["material"], "source_ids": c.get("source_ids", []),
                              "explore": c.get("explore", False)},
            "score": c["score"], "score_detail_json": c["score_detail"], "selected": int(sel),
            "fingerprint": c["fingerprint"] + ("" if sel else f"~{day}"),
            "status": "selected" if sel else "proposed", "created_at": now_iso()}, or_ignore=True)
    write_report(cfg, db, day)
    write_brief(cfg, db, day)
    return {"day": day, "ideas": len(pool), "selected": len(selected)}


def _diverse(items: list[dict], n: int, per_format: int, per_entity: int) -> list[dict]:
    out, fc, ec = [], Counter(), Counter()
    for c in sorted(items, key=lambda x: x["score"], reverse=True):
        if len(out) >= n:
            break
        if fc[c["format"]] >= per_format:
            continue
        if any(ec[_norm(e)] >= per_entity for e in c["entities"]):
            continue
        out.append(c)
        fc[c["format"]] += 1
        for e in c["entities"]:
            ec[_norm(e)] += 1
    return out


def day_dir(cfg, day: str) -> Path:
    d = cfg.daily_dir / day
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_report(cfg, db: DB, day: str) -> Path:
    rows = db.q("SELECT * FROM ideas WHERE day=? ORDER BY selected DESC, score DESC", (day,))
    research = db.q("SELECT * FROM research_items WHERE day=? ORDER BY relevance DESC LIMIT 25", (day,))
    L = [f"# Informe diario {day}", "",
         f"Investigación: {len(research)} elementos relevantes del nicho · Ideas: {len(rows)} · "
         f"Seleccionadas: {sum(r['selected'] for r in rows)}", "",
         "## Tendencias / noticias encontradas (con fuente)", ""]
    for r in research:
        L.append(f"- **{r['title']}** — {', '.join(loads(r['entities_json'], []))} · "
                 f"relevancia {r['relevance']:.2f} · [{r['source']}]({r['url']})")
    L += ["", "## Ideas (★ = seleccionada, 🧪 = exploración)", "",
          "| # | | formato | tema | puntuación | fuentes |", "|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        mat = loads(r["material_json"], {}) or {}
        mark = "★" if r["selected"] else ""
        mark += " 🧪" if mat.get("explore") else ""
        src = ", ".join(f"[{j + 1}]({u})" for j, u in enumerate(loads(r["source_urls_json"], [])))
        L.append(f"| {i} | {mark} | {r['format']} | {r['topic'][:90]} | {r['score']:.3f} | {src} |")
    p = day_dir(cfg, day) / "informe.md"
    p.write_text("\n".join(L) + "\n", encoding="utf-8")
    return p


SCRIPT_SCHEMA_DOC = """{
  "idea_id": 123,
  "title": "ANUEL ... 😳",                 // ≤ 70 caracteres + emojis; artista en MAYÚSCULAS
  "hook": "texto en pantalla 0-2.5 s",    // gancho
  "voiceover": "texto completo narrado",  // solo formatos urban_news / industry_story
  "lines": ["frase 1", "frase 2"],        // texto en pantalla si no hay voz
  "description": "1-2 frases",
  "hashtags": ["#jaywheeler", "#reggaeton"],
  "tags": ["Jay Wheeler", "reggaeton"],
  "facts": [{"claim": "...", "source_url": "https://..."}],  // OBLIGATORIO en noticias
  "credits": ["Música: ... (licencia)"]
}"""


def write_brief(cfg, db: DB, day: str) -> Path:
    """Encargo para la sesión programada de Claude Code: escribir guiones de las 10 ideas."""
    profile = cfg.profile or {}
    sel = db.q("SELECT * FROM ideas WHERE day=? AND selected=1 ORDER BY score DESC", (day,))
    L = [f"# Encargo de guiones — {day}", "",
         "Escribe UN guion por idea en `scripts.json` (lista JSON) dentro de esta carpeta y luego ejecuta "
         "`factory scripts import " + day + "`.", "",
         "## Reglas", "",
         "- Línea editorial: " + " ".join(str(profile.get("editorial_line", "")).split()),
         "- Español latino, tono del canal: directo, urbano, con humor cuando toque.",
         "- Gancho fuerte en los 2 primeros segundos (artista + conflicto/sorpresa/pregunta).",
         "- NO inventes datos: cada afirmación de una noticia debe estar en `facts` con su `source_url` "
         "(usa solo las URLs de la idea o páginas que abras y verifiques). Si no puedes verificar, "
         "convierte la idea en pregunta/opinión o descártala con `\"discard\": true`.",
         "- Nada de material audiovisual de terceros: el vídeo se construye con catálogo, material propio y gráficos.",
         "- Voz en off: máx. ~2,6 palabras/segundo; duración objetivo según formato.",
         "- Títulos según patrones ganadores: " + "; ".join(profile.get("patterns", {}).get("title_templates", [])),
         "", "## Formato de cada elemento", "", "```json", SCRIPT_SCHEMA_DOC, "```", "", "## Ideas seleccionadas", ""]
    for r in sel:
        fmt = (profile.get("formats", {}) or {}).get(r["format"], {})
        L += [f"### idea_id {r['id']} · {r['format']} ({fmt.get('label', '')})",
              f"- Tema: {r['topic']}", f"- Ángulo: {r['angle']}",
              f"- Entidades: {', '.join(loads(r['entities_json'], []))}",
              f"- Duración objetivo: {fmt.get('duration_s', '?')} s · Gancho sugerido: {fmt.get('hook', '')}",
              f"- Fuentes: {', '.join(loads(r['source_urls_json'], [])) or '—'}", ""]
    p = day_dir(cfg, day) / "brief.md"
    p.write_text("\n".join(L) + "\n", encoding="utf-8")
    (day_dir(cfg, day) / "brief.json").write_text(json.dumps(
        [{"idea_id": r["id"], "format": r["format"], "topic": r["topic"],
          "entities": loads(r["entities_json"], []), "source_urls": loads(r["source_urls_json"], [])}
         for r in sel], ensure_ascii=False, indent=2), encoding="utf-8")
    return p


class ScriptError(ValueError):
    pass


def validate_script(cfg, db: DB, s: dict) -> list[str]:
    errs = []
    idea = db.one("SELECT * FROM ideas WHERE id=?", (s.get("idea_id"),))
    if idea is None:
        return [f"idea_id {s.get('idea_id')} no existe"]
    if s.get("discard"):
        return []
    if not s.get("title"):
        errs.append("falta title")
    if idea["format"] in NEWS_FORMATS:
        if not s.get("voiceover") and not s.get("lines"):
            errs.append("noticia sin voiceover ni lines")
        facts = s.get("facts") or []
        if not facts:
            errs.append("noticia sin facts verificables")
        for f in facts:
            if not str(f.get("source_url", "")).startswith("http"):
                errs.append(f"dato sin fuente: {f.get('claim', '')[:60]}")
    return errs


def import_scripts(cfg, db: DB, day: str, path: Path | None = None) -> dict[str, Any]:
    path = path or day_dir(cfg, day) / "scripts.json"
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("scripts", [])
    ok, bad, discarded = 0, {}, 0
    for s in data:
        errs = validate_script(cfg, db, s)
        if errs:
            bad[str(s.get("idea_id"))] = errs
            db.event("warning", "scripts", "; ".join(errs)[:400], ref=str(s.get("idea_id")))
            continue
        if s.get("discard"):
            db.update("ideas", "id", s["idea_id"], {"status": "discarded"})
            discarded += 1
            continue
        idea = db.one("SELECT * FROM ideas WHERE id=?", (s["idea_id"],))
        exists = db.one("SELECT id FROM productions WHERE idea_id=?", (s["idea_id"],))
        fields = {"script_json": s, "title": s.get("title")}
        if exists:
            db.update("productions", "id", exists["id"], fields)
        else:
            db.insert("productions", {"idea_id": s["idea_id"], "day": idea["day"], "format": idea["format"],
                                      "status": "planned", "created_at": now_iso(), "updated_at": now_iso(), **fields})
        db.update("ideas", "id", s["idea_id"], {"status": "scripted"})
        ok += 1
    return {"imported": ok, "discarded": discarded, "rejected": bad}
