import json
from datetime import date, datetime, timedelta, timezone

from factory.ideas import generate, import_scripts
from factory.ingest import ingest_paths
from factory.learning import classify_format, classify_hook, learn, weights
from factory.research import parse_rss, relevance, run_research

RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Jay Wheeler anuncia nuevo album con Zhamira</title><link>https://ejemplo.com/a</link>
<description>El artista Jay Wheeler revela detalles</description><pubDate>%s</pubDate><source>Medio</source></item>
<item><title>Receta de arepas faciles</title><link>https://ejemplo.com/b</link><description>cocina</description>
<pubDate>%s</pubDate></item>
</channel></rss>"""


def _now_rfc():
    return datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S +0000").encode()


def test_classifiers():
    assert classify_hook("#jaywheeler #zhamira #foryou") == "solo_hashtags"
    assert classify_hook("JAY WHEELER CORE 6:") == "core_series"
    assert classify_hook("Yo con mi novia: #jaywheeler") == "pov_meme"
    assert classify_hook("¿Qué opinas? 👀 #arcangel") == "pregunta"
    assert classify_format("NNNANDOOO - ENEMIGOS (VIDEO OFICIAL)", 200) == "catalog_long"
    assert classify_format("Notorious (2009) | Big le dio una lección", 59) == "movie_quote"


def test_learning_weights(cfg, db):
    pub = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    rows = [("a1", "ANUEL CASI SE VA A LOS PUÑOS", 900000), ("a2", "ANUEL se cae", 800000),
            ("h1", "#jaywheeler #shorts", 3000), ("h2", "#zhamira #parati", 2000),
            ("c1", "JAY WHEELER CORE 2:", 60000), ("c2", "AIUNII CORE", 50000)]
    for vid, t, v in rows:
        db.insert("channel_videos", {"video_id": vid, "title": t, "published_at": pub, "duration_s": 15,
                                     "is_short": 1, "views": v, "format": classify_format(t, 15)})
    learn(cfg, db)
    w = weights(db)
    assert w["entity"]["Anuel AA"]["score"] > 0
    assert w["hook"]["solo_hashtags"]["score"] < 0


def test_research_relevance_and_store(cfg, db):
    items = parse_rss(RSS % (_now_rfc(), _now_rfc()))
    assert len(items) == 2
    rel_in, ents = relevance(cfg, items[0], {})
    rel_out, _ = relevance(cfg, items[1], {})
    assert rel_in > 0 and "Jay Wheeler" in ents
    assert rel_out == 0, "lo que no es del nicho se descarta"
    st = run_research(cfg, db, offline_items={"news": items})
    assert st["news"] == 1
    assert run_research(cfg, db, offline_items={"news": items})["news"] == 0, "sin duplicados"


def test_ideas_generate_and_scripts(cfg, db, media):
    day = date.today().isoformat()
    now = datetime.now(timezone.utc).isoformat()
    for i, (t, e) in enumerate([("Anuel AA responde a la polémica", "Anuel AA"),
                                ("Arcángel revela historia con Bad Bunny", "Arcángel"),
                                ("Jay Wheeler y Zhamira anuncian gira", "Jay Wheeler"),
                                ("Nicky Jam cuenta anécdota con Daddy Yankee", "Nicky Jam")]):
        db.insert("research_items", {"day": day, "source": "news", "url": f"https://n.com/{i}", "title": t,
                                     "published_at": now, "entities_json": [e], "relevance": 1.0 - i * 0.1})
    ingest_paths(cfg, db, [media / "catalog_a.mp4"], "catalog", "catalog", artist="Yovngchimi", make_proxies=False)
    ingest_paths(cfg, db, [media / "catalog_b.mp4"], "catalog", "catalog", artist="Cdobleta", make_proxies=False)
    res = generate(cfg, db, day, n_ideas=12, n_select=6)
    assert res["selected"] == 6
    sel = db.q("SELECT * FROM ideas WHERE day=? AND selected=1", (day,))
    assert len({r["format"] for r in sel}) >= 2, "selección diversa"
    assert (cfg.daily_dir / day / "brief.md").exists() and (cfg.daily_dir / day / "informe.md").exists()

    news = [r for r in sel if r["format"] in ("urban_news", "industry_story")]
    scripts = [{"idea_id": news[0]["id"], "title": "ANUEL responde 😳", "voiceover": "texto",
                "facts": [{"claim": "x", "source_url": "https://n.com/0"}]},
               {"idea_id": news[1]["id"], "title": "Sin fuentes", "voiceover": "texto"}]
    p = cfg.daily_dir / day / "scripts.json"
    p.write_text(json.dumps(scripts), encoding="utf-8")
    out = import_scripts(cfg, db, day)
    assert out["imported"] == 1 and str(news[1]["id"]) in out["rejected"]

    # al día siguiente no se repiten las ideas ya seleccionadas
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    generate(cfg, db, tomorrow, n_ideas=12, n_select=6)
    fps_today = {r["fingerprint"] for r in sel}
    fps_tomorrow = {r["fingerprint"] for r in db.q("SELECT fingerprint FROM ideas WHERE day=? AND selected=1", (tomorrow,))}
    assert not (fps_today & fps_tomorrow)
