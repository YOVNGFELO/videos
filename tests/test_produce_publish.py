import os
import time
import urllib.request
from datetime import date, datetime, timedelta, timezone

import pytest

from factory.backups import extract_video_titles, scan
from factory.dashboard import render_page
from factory.ideas import generate
from factory.ingest import ingest_paths
from factory.package import check_metadata
from factory.pipeline import analyze_pending
from factory.produce import produce_day
from factory.publish import PublishBlocked, approve, next_slots, run_queue
import factory.analyze as an

from .conftest import fake_transcriber


@pytest.fixture
def produced(cfg, db, media, monkeypatch):
    monkeypatch.setattr(an, "transcribe", lambda *a, **k: fake_transcriber(a[0]))
    ingest_paths(cfg, db, [media / "own.mp4"], "own", "own")
    ingest_paths(cfg, db, [media / "catalog_a.mp4"], "catalog", "catalog", artist="Yovngchimi")
    ingest_paths(cfg, db, [media / "catalog_b.mp4"], "catalog", "catalog", artist="Cdobleta")
    ingest_paths(cfg, db, [media / "music.wav"], "asset_music", "youtube-audio-library")
    assert analyze_pending(cfg, db) == 4
    day = date.today().isoformat()
    generate(cfg, db, day, n_ideas=10, n_select=4)
    results = produce_day(cfg, db, day, workers=2)
    return day, results


def test_end_to_end_production(cfg, db, produced):
    day, results = produced
    ok = [r for r in results if r["status"] == "in_review"]
    assert len(ok) >= 3, results
    for r in ok:
        p = db.one("SELECT * FROM productions WHERE id=?", (r["id"],))
        assert os.path.exists(p["output_path"]) and p["title"] and "#shorts" in p["description"]
        assert p["phash"]
    html = render_page(cfg, db, day, "tok")
    for sec in ("tendencias", "ideas", "produccion", "revision", "publicados", "aprendizaje", "errores"):
        assert f"id={sec}" in html


class FakeYT:
    def __init__(self):
        self.uploads = []

    def videos(self):
        return self

    def insert(self, part, body, media_body):
        self.uploads.append(body)
        n = len(self.uploads)

        class Req:
            def next_chunk(self_inner):
                return None, {"id": f"VID{n:08d}xx"}
        return Req()


def test_publish_requires_approval_and_no_duplicates(cfg, db, produced):
    day, results = produced
    ids = [r["id"] for r in results if r["status"] == "in_review"]
    yt = FakeYT()
    assert run_queue(cfg, db, yt, confirm=True) == [], "nada sin aprobación"
    approve(db, ids[0])
    with pytest.raises(PublishBlocked):
        approve(db, ids[0])  # ya no está en revisión
    dry = run_queue(cfg, db, None, confirm=False)
    assert dry[0]["status"] == "dry_run" and not yt.uploads
    res = run_queue(cfg, db, yt, confirm=True)
    assert res[0]["status"] == "scheduled"
    body = yt.uploads[0]
    assert body["status"]["privacyStatus"] == "private" and body["status"]["publishAt"]
    assert run_queue(cfg, db, yt, confirm=True) == [] and len(yt.uploads) == 1, "no se repite"
    assert db.one("SELECT COUNT(*) c FROM publications")["c"] == 1


def test_slots_and_metadata(cfg, db):
    s = next_slots(cfg, db, 12)
    assert len(s) == 12 and len(set(s)) == 12
    assert check_metadata({"title": "#a #b", "description": "", "hashtags": []})
    assert check_metadata({"title": "Hola <script>", "description": "", "hashtags": []})
    assert not check_metadata({"title": "ANUEL responde 😳", "description": "ok", "hashtags": ["#shorts"]})


def test_backups_scan_readonly(cfg, db, media, tmp_path):
    d = tmp_path / "old"
    d.mkdir()
    f = d / "viejo.mp4"
    f.write_bytes((media / "own.mp4").read_bytes())
    old = datetime(2026, 5, 1, tzinfo=timezone.utc).timestamp()
    os.utime(f, (old, old))
    before = f.stat().st_mtime
    res = scan(db, [str(d)], tmp_path / "rep", before="2026-07-11")
    assert res["candidates"] == 1 and f.exists() and f.stat().st_mtime == before
    html = '{"videoId":"abcdefghijk","thumbnail":{},"title":{"runs":[{"text":"Hola mundo"}]}}'
    assert extract_video_titles(html) == {"abcdefghijk": "Hola mundo"}
