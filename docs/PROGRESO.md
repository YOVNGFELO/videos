# Progreso: YOVNGFELO Shorts Factory

## Estado (2026-11-27)

| Etapa | Módulo | Estado | Probado |
|---|---|---|---|
| Diagnóstico del canal | `config/channel_profile.yaml` | ✅ hecho (datos de vidIQ) | — |
| Estructura y configuración | `config/`, `factory/config.py`, `db.py`, `log.py` | ✅ | ✅ |
| Ingesta sin modificar originales | `ingest.py`, `rights.py` | ✅ hashes, solo lectura, licencias, proxies | ✅ |
| Análisis | `analyze.py` | ✅ Whisper, escenas, energía, beats, caras | ✅ (Whisper simulado en las pruebas) |
| Fragmentos interesantes | `highlights.py` | ✅ | ✅ |
| Edición 9:16 | `edit.py`, `subtitles.py` | ✅ reencuadre, zooms, transiciones, subtítulos karaoke, música con ducking, −14 LUFS | ✅ |
| Metadatos y controles | `package.py`, `dedup.py` | ✅ | ✅ |
| Investigación diaria | `research.py`, `config/sources.yaml` | ✅ Google News RSS, búsqueda en YouTube, 12 competidores | ✅ con datos de ejemplo (sin red aquí) |
| 20 ideas → 10 | `ideas.py` | ✅ diversidad, exploración, sin repetir, brief para Claude | ✅ |
| Guiones (Claude Code) | `prompts/guiones_diarios.md`, `scripts/run_daily.sh` | ✅ | ⏳ se probará en tu Mac |
| Producción por lotes | `produce.py` | ✅ 2 en paralelo, reintentos | ✅ de extremo a extremo |
| Aprendizaje | `learning.py` | ✅ | ✅ |
| Publicación (OAuth) | `youtube/`, `publish.py` | ✅ privado + programado, cuota, sin duplicados | ✅ con YouTube simulado · ⏳ real con tus credenciales |
| Panel de control | `dashboard.py` | ✅ | ✅ |
| Copias de los 245 vídeos | `backups.py` | ✅ escaneo del Mac + archive.org | ✅ escaneo · ⏳ archive.org en tu Mac |
| Automatización diaria | `scripts/install_launchd.sh` | ✅ | ⏳ en tu Mac |

## Pendiente de ti
1. Compartir la carpeta `Escritorio/claude` (Remote Control) **o** clonar el repo allí y ejecutar `bash scripts/setup_mac.sh`.
2. Google Cloud: [GOOGLE_CLOUD.md](GOOGLE_CLOUD.md) → `config/secrets/client_secret.json` → `factory auth`.
3. Copiar el catálogo musical y el material propio y ejecutar `factory ingest` (ver README).
4. Decidir la voz de las noticias: tu voz grabada (`media/voice/<id>.m4a`), ElevenLabs (consume créditos de tu plan) o solo texto animado (opción por defecto, sin coste).
5. Pedir ampliación de cuota a Google para llegar a 10 subidas al día.

## Decisiones tomadas
- Las noticias sobre Jay Wheeler y otros artistas se hacen con comentario original y fondo del catálogo, sin imágenes de terceros.
- Guiones: una sesión diaria de Claude Code con tu plan (opción B).
- Las noticias **siempre** requieren revisión humana, incluso con la publicación automática activada.
