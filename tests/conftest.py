import subprocess
from pathlib import Path

import pytest

from factory.config import load_config
from factory.db import DB


def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


@pytest.fixture
def cfg(tmp_path):
    c = load_config(overrides={
        "paths": {"media_root": str(tmp_path / "media"), "db": str(tmp_path / "f.db"),
                  "logs": str(tmp_path / "logs"), "daily": str(tmp_path / "daily"),
                  "secrets": str(tmp_path / "secrets")},
        "encoder": {"video": "libx264", "x264_preset": "ultrafast"},
        "performance": {"render_workers": 2},
    })
    c.ensure_dirs()
    return c


@pytest.fixture
def db(cfg):
    d = DB(cfg.db_path)
    yield d
    d.close()


@pytest.fixture(scope="session")
def media(tmp_path_factory):
    d = tmp_path_factory.mktemp("src")
    ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=24", "-f", "lavfi",
       "-i", "sine=f=330:d=24,volume='if(between(t,8,14),1,0.2)':eval=frame",
       "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(d / "own.mp4"))
    ff("-f", "lavfi", "-i", "smptebars=s=640x360:r=30:d=30", "-f", "lavfi",
       "-i", "sine=f=220:d=30,volume='if(between(t,12,22),1,0.15)':eval=frame",
       "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(d / "catalog_a.mp4"))
    ff("-f", "lavfi", "-i", "mandelbrot=s=640x360:r=30", "-f", "lavfi", "-i", "sine=f=440:d=30",
       "-t", "30", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(d / "catalog_b.mp4"))
    ff("-f", "lavfi", "-i", "sine=f=110:d=60", "-c:a", "pcm_s16le", str(d / "music.wav"))
    ff("-f", "lavfi", "-i", "sine=f=500:d=6", "-c:a", "pcm_s16le", str(d / "voice.wav"))
    return d


def fake_transcriber(_audio):
    words = "mira esto no puede ser jaja Jay Wheeler brutal de verdad hermano escucha".split()
    return {"language": "es", "segments": [],
            "words": [{"w": w, "start": round(i * 0.55, 2), "end": round(i * 0.55 + 0.5, 2)}
                      for i, w in enumerate(words * 3)]}
