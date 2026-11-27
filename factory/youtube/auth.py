"""OAuth 2.0 (aplicación de escritorio) para YouTube Data API y YouTube Analytics API."""
from __future__ import annotations

from pathlib import Path

SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]


class AuthMissing(RuntimeError):
    pass


def client_secret_path(cfg) -> Path:
    return cfg.secrets_dir / "client_secret.json"


def token_path(cfg) -> Path:
    return cfg.secrets_dir / "token.json"


def get_credentials(cfg, interactive: bool = False):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    tp = token_path(cfg)
    creds = None
    if tp.exists():
        creds = Credentials.from_authorized_user_file(str(tp), SCOPES)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        tp.write_text(creds.to_json(), encoding="utf-8")
        return creds
    if not interactive:
        raise AuthMissing("No hay autorización OAuth. Ejecuta: factory auth")
    cs = client_secret_path(cfg)
    if not cs.exists():
        raise AuthMissing(f"Falta {cs}. Sigue docs/GOOGLE_CLOUD.md para descargarlo.")
    from google_auth_oauthlib.flow import InstalledAppFlow
    flow = InstalledAppFlow.from_client_secrets_file(str(cs), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")
    tp.parent.mkdir(parents=True, exist_ok=True)
    tp.write_text(creds.to_json(), encoding="utf-8")
    tp.chmod(0o600)
    return creds


def services(cfg, interactive: bool = False):
    from googleapiclient.discovery import build
    creds = get_credentials(cfg, interactive)
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    yta = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
    return yt, yta
