# YOVNGFELO Shorts Factory

Fábrica que **estudia el canal @yovngfelo**, investiga cada día su nicho (cultura urbana latina),
propone 20 ideas, elige las 10 mejores, **edita los Shorts en 9:16** con subtítulos dinámicos,
zooms, transiciones y audio profesional, y los deja **listos para tu aprobación** antes de subirlos
y programarlos en YouTube. Aprende de las estadísticas para mejorar cada día.

## Instalación en tu Mac
```bash
cd ~/Desktop/claude
git clone https://github.com/YOVNGFELO/videos.git yovngfelo-factory
cd yovngfelo-factory
git checkout claude/brave-keller-cqtysk
bash scripts/setup_mac.sh
```
Después, sigue [docs/GOOGLE_CLOUD.md](docs/GOOGLE_CLOUD.md) para autorizar YouTube (`factory auth`).

## Cargar material (los originales nunca se modifican)
```bash
source .venv/bin/activate
# Tu catálogo musical (vídeos/audios autorizados)
factory ingest ~/Desktop/claude/catalogo --kind catalog --license catalog --artist "Yovngchimi"
# Tu material propio (grabaciones, vídeos tuyos)
factory ingest ~/Desktop/claude/propio --kind own --license own
# Música de fondo con licencia (p. ej. Biblioteca de audio de YouTube)
factory ingest ~/Music/yt-audio-library --kind asset_music --license youtube-audio-library
factory analyze           # transcripción, escenas, energía, beats, caras
```

## Uso diario
| Comando | Qué hace |
|---|---|
| `factory daily` | Ciclo completo: sincroniza el canal, aprende, investiga, crea ideas y produce |
| `factory dashboard` | Panel en http://127.0.0.1:8765: tendencias, ideas, producción, revisión con reproductor, publicados, estadísticas y errores |
| `factory review approve 12 13` | Aprueba Shorts (también desde el panel) |
| `factory publish run` | Simula la cola: muestra qué se subiría y a qué hora |
| `factory publish run --confirm` | Sube como **privado** y **programa** los aprobados |
| `factory status` | Avance hacia los 10 del día y últimos errores |
| `factory learn` | Informe de qué temas, formatos, ganchos, duraciones y horas funcionan |
| `factory backups scan` | Busca copias de los vídeos borrados el 11/07 (solo lectura) |
| `factory verify` | Comprueba que ningún original ha cambiado |

Automatizarlo cada mañana: `bash scripts/install_launchd.sh 6 15`.
La redacción de guiones usa **una sesión de Claude Code al día** con tu plan (ver `scripts/run_daily.sh`),
sin APIs de pago.

## Formatos que produce (todos respetan derechos)
| Formato | Material | Cómo |
|---|---|---|
| `urban_news` | voz (tuya o sintética opcional) o texto animado + fondo del catálogo | Noticia o polémica del nicho con fuentes verificadas |
| `industry_story` | ídem | Anécdota verificada de la industria |
| `catalog_snippet` | catálogo | Mejor momento del tema (detección por energía y beats) |
| `catalog_versus` | catálogo | "¿Cuál es mejor? 1 o 2" |
| `own_clip` | material propio | Fragmento destacado detectado automáticamente |
| `meme_pov` | propio/catálogo | "Yo cuando…" |
| `core_series` | propio/catálogo | Recopilación numerada "CORE N" |

## Estructura
```
config/            factory.yaml · channel_profile.yaml (perfil editorial) · sources.yaml · secrets/ (no se sube)
media/originals    material propio (solo lectura)       media/catalog  catálogo
media/references   referencias (solo análisis)          media/proxies  copias ligeras
media/work         intermedios                          media/review   pendientes de aprobación
media/finished     subidos/programados                  media/rejected rechazados
media/assets       música, sfx, fuentes, gráficos, licencias
daily/<fecha>/     informe.md (20 ideas) · brief.md · scripts.json · pipeline_*.json
daily/publicaciones.md   registro de publicaciones
data/factory.db    estado (fuentes, ideas, producciones, publicaciones, estadísticas, errores)
logs/              factory.log · errors.log · daily_<fecha>.log
```

## Seguridad
- **Derechos:** cada fuente necesita una licencia válida para su tipo. Las referencias y el material de terceros no pueden entrar en un render; el render se bloquea si lo intentan.
- **Duplicados:** se comprueban el hash SHA-256 de las fuentes, la huella visual (pHash) de los vídeos, los fragmentos ya usados, los títulos parecidos a otros del canal y que no se publique dos veces lo mismo.
- **Metadatos:** límites de YouTube, títulos formados solo por hashtags, plantillas sin rellenar y fuentes en las noticias.
- **Publicación:** solo de lo aprobado, siempre como privado + programado y dentro de la cuota. Ver [docs/AUTOPUBLICACION.md](docs/AUTOPUBLICACION.md).

Progreso del proyecto: [docs/PROGRESO.md](docs/PROGRESO.md).
