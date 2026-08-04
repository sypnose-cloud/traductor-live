# Security Policy / Política de Seguridad

## API key storage (English)

TraductorLive requires an OpenAI API key that **you** provide. How it is handled:

- The key is stored in the **Windows Credential Manager** via the Python
  [`keyring`](https://pypi.org/project/keyring/) library (service `"TraductorLive"`,
  username `"openai_api_key"`). On Windows this uses **DPAPI**, so the secret is
  encrypted at rest and tied to your Windows user account.
- The key is **never written to disk in plain text** — not in config files, not in
  logs, not in the installation folder, and it is never committed to this repository.
- Alternatively, the app reads the `OPENAI_API_KEY` environment variable if you
  prefer to manage the key yourself.
- The key leaves your machine **only** to authenticate directly against
  `api.openai.com` over TLS (WebSocket `wss://`). It is never sent to any other
  server, telemetry endpoint, or third party — this project has no backend.

To remove the stored key, delete the `TraductorLive` entry in
**Control Panel → Credential Manager → Windows Credentials**, or run:

```powershell
python -c "import keyring; keyring.delete_password('TraductorLive', 'openai_api_key')"
```

## Reporting a vulnerability

If you find a security issue, please open an issue on GitHub:
[github.com/sypnose-cloud/traductor-live/issues](https://github.com/sypnose-cloud/traductor-live/issues)

For sensitive reports, avoid posting exploit details publicly — open a minimal
issue stating you found a security problem and we will follow up. We aim to
respond within 7 days.

Please **never** include your own API key (or any `sk-...` string) in an issue,
log attachment, or screenshot.

---

## Almacenamiento de la API key (Español)

TraductorLive requiere una API key de OpenAI que aportas **tú**. Cómo se maneja:

- La key se guarda en el **Administrador de Credenciales de Windows** mediante la
  librería de Python [`keyring`](https://pypi.org/project/keyring/) (servicio
  `"TraductorLive"`, usuario `"openai_api_key"`). En Windows esto usa **DPAPI**:
  el secreto queda cifrado en reposo y ligado a tu cuenta de usuario de Windows.
- La key **nunca se escribe en disco en texto plano** — ni en archivos de
  configuración, ni en logs, ni en la carpeta de instalación, y nunca se sube a
  este repositorio.
- Alternativamente, la app lee la variable de entorno `OPENAI_API_KEY` si
  prefieres gestionar la key tú mismo.
- La key sale de tu máquina **solo** para autenticarse directamente contra
  `api.openai.com` por TLS (WebSocket `wss://`). Nunca se envía a ningún otro
  servidor, telemetría ni tercero — este proyecto no tiene backend.

Para eliminar la key guardada, borra la entrada `TraductorLive` en
**Panel de control → Administrador de credenciales → Credenciales de Windows**, o ejecuta:

```powershell
python -c "import keyring; keyring.delete_password('TraductorLive', 'openai_api_key')"
```

## Reportar una vulnerabilidad

Si encuentras un problema de seguridad, abre un issue en GitHub:
[github.com/sypnose-cloud/traductor-live/issues](https://github.com/sypnose-cloud/traductor-live/issues)

Para reportes sensibles, evita publicar detalles del exploit: abre un issue
mínimo indicando que encontraste un problema de seguridad y haremos seguimiento.
Intentamos responder en un plazo de 7 días.

Por favor, **nunca** incluyas tu propia API key (ni ninguna cadena `sk-...`) en
un issue, log adjunto o captura de pantalla.
