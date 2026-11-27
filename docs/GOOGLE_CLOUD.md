# Configurar Google Cloud, YouTube Data API y YouTube Analytics API

Todo esto es **gratis**. No hace falta tarjeta para el uso que hará la fábrica. Tardas unos 15 minutos.
Hazlo con la **misma cuenta de Google que administra el canal @yovngfelo**.

## 1. Crear el proyecto
1. Entra en https://console.cloud.google.com/ y acepta las condiciones si te lo pide.
2. Arriba a la izquierda, en el selector de proyectos, pulsa **Proyecto nuevo**.
3. Nombre: `yovngfelo-shorts-factory`. Pulsa **Crear** y selecciónalo.

## 2. Activar las dos APIs
1. Menú ☰ → **APIs y servicios** → **Biblioteca**.
2. Busca **YouTube Data API v3** y pulsa **Habilitar**.
3. Vuelve a la biblioteca, busca **YouTube Analytics API** y pulsa **Habilitar**.

## 3. Pantalla de consentimiento OAuth
1. **APIs y servicios** → **Pantalla de consentimiento de OAuth** (o "Google Auth Platform").
2. Tipo de usuario: **Externo**. Pulsa **Crear**.
3. Nombre de la app: `YOVNGFELO Factory`. Correo de asistencia y de contacto: el tuyo.
4. **Permisos (scopes):** no hace falta añadirlos aquí; los pide la fábrica.
5. **Usuarios de prueba:** añade **tu correo de Google** (el del canal). Es obligatorio
   mientras la app está en modo "Prueba".
6. Guarda.

> **Nota:** en modo "Prueba", Google caduca la autorización cada **7 días**. Cuando pase, vuelve a
> ejecutar `factory auth`. Para evitarlo, pulsa **Publicar app**: verás un aviso de "app no
> verificada" que puedes aceptar porque la app es tuya.

## 4. Crear las credenciales
1. **APIs y servicios** → **Credenciales** → **Crear credenciales** → **ID de cliente de OAuth**.
2. Tipo de aplicación: **App de escritorio**. Nombre: `factory-mac`.
3. Pulsa **Crear** y luego **Descargar JSON**.
4. Renombra el archivo a `client_secret.json` y muévelo a la carpeta del proyecto:
   ```
   config/secrets/client_secret.json
   ```
   Esta carpeta está excluida de git: tus credenciales **nunca** se suben a GitHub.

## 5. Autorizar la fábrica
```bash
source .venv/bin/activate
factory auth
```
Se abre el navegador. Elige tu cuenta y el canal YOVNGFELO. Si aparece "Google no ha verificado
esta app", pulsa **Avanzado → Ir a YOVNGFELO Factory**. Acepta los permisos:
- ver tu cuenta de YouTube (lectura),
- subir vídeos,
- ver los informes de YouTube Analytics.

Comprueba que todo funciona:
```bash
factory doctor           # "Autorización OAuth: ok"
factory channel sync     # descarga la lista de vídeos y las estadísticas del canal
factory learn            # primer informe de qué funciona
```

## 6. Cuota y verificación (importante para llegar a 10 al día)
- Cuota diaria gratuita: **10.000 unidades**.
- Cada subida consume la cantidad configurada en `publish.quota_units_per_upload` (1.600 por
  defecto). Con 10.000 unidades caben unas **6 subidas al día**.
- La fábrica nunca supera la cuota: lo que no cabe queda en cola para el día siguiente.
- **Para 10 subidas al día** hay que pedir más cuota: menú ☰ → **IAM y administración** →
  **Cuotas**, o el formulario "YouTube API Services – Audit and Quota Extension". Es gratis y
  Google suele tardar días o semanas.
- **Vídeos privados hasta la auditoría:** Google bloquea como privados los vídeos subidos por
  proyectos de API no auditados. Mientras tanto, la fábrica sube y programa como privado, y tú
  puedes cambiarlos a público desde YouTube Studio. El mismo formulario de auditoría levanta
  esta restricción.

## ¿Qué permisos pide la fábrica y por qué?
| Permiso | Para qué |
|---|---|
| `youtube.readonly` | Leer tus vídeos, títulos, estadísticas; investigar canales similares |
| `youtube.upload` | Subir y programar Shorts (solo tras tu aprobación) |
| `yt-analytics.readonly` | Retención, duración media vista, suscriptores ganados por vídeo |

No pide permisos para borrar ni editar vídeos ya publicados.
