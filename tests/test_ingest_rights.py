import os
import shutil
import stat

import pytest

from factory.ingest import ingest_paths, verify_originals
from factory.media import sha256_file
from factory.rights import RightsError, check_sources


def test_ingest_new_duplicate_and_protect(cfg, db, media, tmp_path):
    src = tmp_path / "own.mp4"
    shutil.copy(media / "own.mp4", src)
    before = sha256_file(src)
    r = ingest_paths(cfg, db, [src], "own", "own")[0]
    assert r.status == "new"
    row = db.one("SELECT * FROM sources WHERE id=?", (r.source_id,))
    assert row["width"] == 640 and row["has_audio"] == 1
    assert os.path.exists(row["proxy_path"]) and os.path.exists(row["audio_path"])
    assert not (src.stat().st_mode & stat.S_IWUSR), "el original debe quedar de solo lectura"
    assert sha256_file(src) == before, "el original no se modifica"
    assert ingest_paths(cfg, db, [src], "own", "own")[0].status == "duplicate"
    assert verify_originals(db) == []


def test_rights_declarations(cfg, db, media):
    with pytest.raises(RightsError):
        ingest_paths(cfg, db, [media / "own.mp4"], "own", None)
    with pytest.raises(RightsError):
        ingest_paths(cfg, db, [media / "music.wav"], "asset_music", "licensed")  # sin nota
    with pytest.raises(RightsError):
        ingest_paths(cfg, db, [media / "music.wav"], "asset_music", "licensed", note="bajado de tiktok.com/x")
    with pytest.raises(RightsError):
        ingest_paths(cfg, db, [media / "own.mp4"], "own", "catalog")  # licencia que no corresponde


def test_reference_never_producible(cfg, db, media):
    r = ingest_paths(cfg, db, [media / "catalog_b.mp4"], "reference", None, make_proxies=False)[0]
    assert r.status == "new"
    chk = check_sources(db, [r.source_id])
    assert not chk.ok and "referencia" in chk.problems[0]
