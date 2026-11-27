import subprocess

import pytest

from factory.analyze import analyze_source
from factory.edit import render_plan
from factory.highlights import find_highlights
from factory.ingest import ingest_paths
from factory.media import ffprobe
from factory.subtitles import build_ass

from .conftest import fake_transcriber


def test_highlights_find_loud_part(cfg, db, media):
    sid = ingest_paths(cfg, db, [media / "own.mp4"], "own", "own")[0].source_id
    a = analyze_source(cfg, db, sid, transcriber=fake_transcriber)
    assert a["energy"]["db"] and "transcript" in a
    hs = find_highlights(a, 24.0, 5, 8, top_k=3, entities=["Jay Wheeler"])
    assert hs
    for i, h in enumerate(hs):
        for o in hs[i + 1:]:
            assert h.end <= o.start or h.start >= o.end, "sin solapes"
    # la parte con más volumen (8-14 s) debe ser la mejor
    assert 3 <= hs[0].start <= 13


def test_ass_karaoke(cfg, tmp_path):
    words = [{"w": "hola", "start": 0, "end": 0.4}, {"w": "mundo", "start": 0.4, "end": 0.9},
             {"w": "{raro}", "start": 0.9, "end": 1.3}]
    p = build_ass(cfg, words, tmp_path / "s.ass", hook_text="GANCHO", overlays=[{"text": "1", "start": 0, "end": 1, "style": "Badge"}])
    txt = p.read_text()
    assert txt.count("Dialogue: 0,") == 3 and "GANCHO" in txt and "{raro}" not in txt


def _lufs(path):
    p = subprocess.run(["ffmpeg", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    lines = [l for l in p.stderr.splitlines() if l.strip().startswith("I:")]
    return float(lines[-1].split()[1])


def test_render_plan_vertical_hq(cfg, db, media):
    own = ingest_paths(cfg, db, [media / "own.mp4"], "own", "own")[0].source_id
    mus = ingest_paths(cfg, db, [media / "music.wav"], "asset_music", "youtube-audio-library")[0].source_id
    analyze_source(cfg, db, own, transcriber=fake_transcriber)
    plan = {"segments": [{"source_id": own, "start": 1, "end": 5, "crop": "face", "zooms": [{"at": 1, "dur": 1}]},
                         {"source_id": own, "start": 9, "end": 13, "crop": "fit_blur"},
                         {"color": "0x111111", "dur": 2}],
            "transition": {"type": "fade", "dur": 0.2}, "music": {"source_id": mus},
            "hook_text": "No lo vas a creer", "captions": "auto"}
    out = cfg.media_dir("review") / "t.mp4"
    res = render_plan(cfg, db, plan, cfg.media_dir("work") / "j", out)
    m = ffprobe(out)
    assert (m["width"], m["height"]) == (1080, 1920)
    assert m["video_codec"] == "h264" and m["audio_codec"] == "aac" and m["audio_rate"] == 48000
    assert 9.0 <= m["duration_s"] <= 10.2
    assert res["captions"] > 0
    assert abs(_lufs(out) - (-14)) < 1.5


def test_render_blocks_reference(cfg, db, media):
    ref = ingest_paths(cfg, db, [media / "catalog_b.mp4"], "reference", None)[0].source_id
    with pytest.raises(PermissionError):
        render_plan(cfg, db, {"segments": [{"source_id": ref, "start": 0, "end": 3}]},
                    cfg.media_dir("work") / "x", cfg.media_dir("review") / "x.mp4")
