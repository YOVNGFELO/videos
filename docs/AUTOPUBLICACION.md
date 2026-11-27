# Habilitar la publicación automática (cuando tú lo decidas)

Por defecto (fase de pruebas):
```yaml
publish:
  require_approval: true   # cada Short necesita tu aprobación
  auto_publish: false      # nada se sube sin que ejecutes `factory publish run --confirm`
```

## Criterios propuestos antes de activarla
1. Al menos **2 semanas** produciendo, con **≥ 90 % de Shorts aprobados** sin cambios.
2. **Cero** avisos de derechos y cero reclamaciones de Content ID en ese periodo.
3. Proyecto de Google auditado (los vídeos dejan de quedar bloqueados como privados) y cuota suficiente.

## Activación por niveles (en `config/factory.local.yaml`)
**Nivel 1: subida automática de lo que tú apruebas.**
```yaml
publish: {require_approval: true, auto_publish: true}
```
Apruebas en el panel y el ciclo diario sube y programa solo.

**Nivel 2: sin revisión para formatos de bajo riesgo.**
```yaml
publish:
  require_approval: false
  auto_publish: true
  auto_rules:
    formats: [catalog_snippet, catalog_versus, own_clip, core_series, meme_pov]
    exclude_news: true      # noticias y polémicas SIEMPRE con revisión humana
```

Aunque actives la autopublicación, se mantienen siempre estas protecciones:
- controles de derechos y duplicados;
- subida privada con publicación programada, nunca pública al momento;
- límite de cuota diaria;
- registro de cada publicación en `daily/publicaciones.md` y en el panel.

Para desactivarla en cualquier momento, vuelve a poner `auto_publish: false`.
