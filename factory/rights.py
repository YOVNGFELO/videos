"""Control de derechos: ningún material entra en un render sin licencia válida."""
from __future__ import annotations

from dataclasses import dataclass

from .db import DB

# kind -> licencias que se aceptan para ese tipo de fuente
KIND_LICENSES = {
    "own": {"own"},
    "catalog": {"catalog", "own", "licensed"},
    "asset_music": {"licensed", "cc0", "cc-by", "public-domain", "youtube-audio-library", "own", "catalog"},
    "asset_sfx": {"licensed", "cc0", "cc-by", "public-domain", "youtube-audio-library", "own"},
    "asset_image": {"licensed", "cc0", "cc-by", "public-domain", "own"},
    "voice": {"own", "licensed"},
    "reference": set(),        # nunca renderizable
}

PRODUCIBLE_KINDS = {k for k, v in KIND_LICENSES.items() if v}


class RightsError(ValueError):
    pass


@dataclass
class RightsCheck:
    ok: bool
    problems: list[str]


def validate_declaration(cfg, kind: str, license_: str | None, note: str | None) -> None:
    """Valida una declaración de licencia en la ingesta."""
    if kind not in KIND_LICENSES:
        raise RightsError(f"Tipo de fuente desconocido: {kind}")
    if kind == "reference":
        return  # las referencias se registran solo para análisis
    allowed_cfg = set(cfg.get("rights.allowed_licenses", []))
    if not license_:
        raise RightsError("Falta la licencia (--license). Sin licencia no se ingiere material producible.")
    if license_ not in allowed_cfg:
        raise RightsError(f"Licencia '{license_}' no permitida. Permitidas: {sorted(allowed_cfg)}")
    if license_ not in KIND_LICENSES[kind]:
        raise RightsError(f"La licencia '{license_}' no es válida para material de tipo '{kind}'.")
    if license_ in {"licensed", "cc-by"} and not note:
        raise RightsError("Las licencias 'licensed' y 'cc-by' requieren --note con la prueba/atribución.")
    blocked = [t for t in cfg.get("rights.blocked_source_terms", []) if note and t in note.lower()]
    if blocked:
        raise RightsError(f"La nota de licencia apunta a una plataforma de terceros ({blocked}). "
                          "Material descargado de terceros no se acepta.")


def check_sources(db: DB, source_ids: list[int]) -> RightsCheck:
    """Comprueba que todas las fuentes de una producción son producibles."""
    problems: list[str] = []
    for sid in source_ids:
        r = db.one("SELECT id, kind, license, path FROM sources WHERE id=?", (sid,))
        if r is None:
            problems.append(f"fuente {sid} no existe")
            continue
        if r["kind"] not in PRODUCIBLE_KINDS:
            problems.append(f"fuente {sid} ({r['kind']}) es solo de referencia")
        elif r["license"] not in KIND_LICENSES[r["kind"]]:
            problems.append(f"fuente {sid} con licencia '{r['license']}' no válida para {r['kind']}")
    return RightsCheck(ok=not problems, problems=problems)
