# YOVNGFELO Shorts Factory: reglas para Claude

Fábrica de YouTube Shorts para el canal @yovngfelo (cultura urbana latina). Código en `factory/`,
CLI `factory`, configuración en `config/`, estado en SQLite (`data/factory.db`).

## Reglas innegociables (decididas por el propietario)
- **La temática del canal es la prioridad.** Solo temas de `config/channel_profile.yaml`. Nada de contenido genérico.
- **Derechos:**
  - Jay Wheeler y otros artistas: solo investigación, noticias, comentario y análisis **originales**. No se usa material audiovisual suyo sin autorización.
  - Catálogo musical del canal: autorizado (`kind=catalog`).
  - Material propio: autorizado (`kind=own`).
  - Todo lo demás exige licencia declarada en `factory ingest --license … --note …`.
- **No inventar** estadísticas, tendencias ni hechos: cada dato de una noticia lleva su `source_url`.
- **No descargar** material protegido para republicarlo.
- **No modificar** los originales: son de solo lectura y `factory verify` lo comprueba.
- **No publicar sin autorización** mientras `publish.require_approval: true`.
- **No generar gastos** (APIs de pago, créditos) sin consultar al propietario. vidIQ tiene 150 créditos al mes: úsalo con moderación.
- Los 245 vídeos borrados el 2026-07-11 se borraron por decisión del propietario. Se pueden buscar copias (`factory backups`), pero **nunca restaurarlos ni republicarlos** sin su autorización.

## Flujo diario
`factory daily --phase prepare` → sesión de Claude escribe `daily/<día>/scripts.json` (ver `prompts/guiones_diarios.md`)
→ `factory scripts import` → `factory daily --phase produce` → revisión en `factory dashboard` → `factory publish run --confirm`.

## Desarrollo
- Ejecuta las pruebas con `python -m pytest -q`. Usan vídeos sintéticos generados con ffmpeg.
- Idioma de la interfaz, los logs y la documentación: español.
