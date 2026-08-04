"""settings.py — Gestión segura de la API key de OpenAI para TraductorLive.

Orden de resolución de la key (NUNCA se guarda en archivos del proyecto):
  1. keyring (servicio "TraductorLive", usuario "openai_api_key")
  2. variable de entorno OPENAI_API_KEY
  3. diálogo de primer arranque (first_run_dialog)

App: TraductorLive — Sypnose. Licencia MIT.
"""

import os
import sys
import threading
import urllib.error
import urllib.request
import webbrowser

try:
    import keyring
except ImportError:  # pragma: no cover — en el bundle siempre está (requirements.txt)
    keyring = None

# ── Constantes configurables ─────────────────────────────────────────────────
KEYRING_SERVICE = "TraductorLive"
KEYRING_USER = "openai_api_key"
OPENAI_MODELS_URL = "https://api.openai.com/v1/models"
OPENAI_KEYS_PAGE = "https://platform.openai.com/api-keys"
VALIDATE_TIMEOUT_S = 10

BILLING_NOTICE = (
    "El consumo se factura a TU cuenta de OpenAI: ~US$0.034/min "
    "≈ US$1 por reunión de 30 min. / Usage is billed to YOUR OpenAI account."
)


# ── API key: leer / guardar / validar ────────────────────────────────────────

def get_api_key() -> str:
    """Devuelve la API key: 1º keyring, 2º OPENAI_API_KEY, 3º cadena vacía."""
    if keyring is not None:
        try:
            k = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
            if k and k.strip():
                return k.strip()
        except Exception:
            pass  # backend de keyring no disponible → seguimos con el entorno
    return os.environ.get("OPENAI_API_KEY", "").strip()


def save_api_key(k: str) -> None:
    """Guarda la key en el almacén de credenciales del sistema (keyring)."""
    k = (k or "").strip()
    if keyring is None:
        raise RuntimeError(
            "keyring no disponible / keyring not available — pip install keyring"
        )
    keyring.set_password(KEYRING_SERVICE, KEYRING_USER, k)


def validate_api_key(k: str) -> tuple[bool, str]:
    """Valida la key contra la API de OpenAI. Devuelve (ok, mensaje)."""
    k = (k or "").strip()
    if not (k.startswith("sk-") or k.startswith("sk-proj-")):
        return False, "Formato inválido: debe empezar por sk- o sk-proj-"
    req = urllib.request.Request(
        OPENAI_MODELS_URL,
        headers={"Authorization": f"Bearer {k}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=VALIDATE_TIMEOUT_S) as resp:
            if resp.status == 200:
                return True, "Key válida"
            return False, f"HTTP {resp.status}"
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return False, "Key inválida o revocada"
        if e.code == 429:
            return False, "Key válida pero sin saldo/cuota"
        return False, f"HTTP {e.code}"
    except urllib.error.URLError as e:
        return False, f"Sin conexión / No connection: {e.reason}"
    except Exception as e:  # timeout raro, SSL, etc.
        return False, f"Error: {e}"


# ── Diálogo de primer arranque ───────────────────────────────────────────────

def first_run_dialog() -> None:
    """Ventana modal tkinter para pedir, probar y guardar la API key.

    Se cierra sola cuando la key valida y se guarda. Si el usuario cierra la
    ventana sin guardar, get_api_key() seguirá vacía y el launcher saldrá.
    """
    import tkinter as tk

    root = tk.Tk()
    root.title("TraductorLive — Configuración / Setup")
    root.resizable(False, False)
    root.attributes("-topmost", True)

    frame = tk.Frame(root, padx=20, pady=16)
    frame.pack(fill="both", expand=True)

    tk.Label(
        frame,
        justify="left",
        anchor="w",
        text=(
            "TraductorLive necesita tu API key de OpenAI para traducir en vivo.\n"
            "Se guarda cifrada en el almacén de credenciales de tu equipo (keyring)."
        ),
    ).pack(fill="x", pady=(0, 10))

    # Campo de la key + botón 👁 para mostrar/ocultar
    row = tk.Frame(frame)
    row.pack(fill="x")
    entry = tk.Entry(row, show="*", width=52)
    entry.pack(side="left", fill="x", expand=True)
    entry.focus_set()

    def toggle_show() -> None:
        entry.config(show="" if entry.cget("show") == "*" else "*")

    tk.Button(row, text="\U0001f441", width=3, command=toggle_show).pack(
        side="left", padx=(6, 0)
    )

    status = tk.Label(frame, text="", fg="red", justify="left", anchor="w",
                      wraplength=420)
    status.pack(fill="x", pady=(8, 0))

    # Link clickable a la página de API keys de OpenAI
    link = tk.Label(
        frame,
        text="Consigue tu key aquí / Get your key: " + OPENAI_KEYS_PAGE,
        fg="#1a6fd4",
        cursor="hand2",
    )
    link.pack(fill="x", pady=(8, 0))
    link.bind("<Button-1>", lambda _e: webbrowser.open(OPENAI_KEYS_PAGE))

    tk.Label(frame, text=BILLING_NOTICE, justify="left", anchor="w",
             wraplength=420, fg="#555555").pack(fill="x", pady=(8, 0))

    result: list = []  # canal thread → UI (el hilo NO toca widgets)

    btn = tk.Button(frame, text="Probar y guardar / Test & save")
    btn.pack(pady=(12, 0))

    def poll_result() -> None:
        if not result:
            root.after(100, poll_result)
            return
        ok, msg = result.pop()
        if ok:
            try:
                save_api_key(entry.get())
            except Exception as e:
                btn.config(state="normal")
                status.config(text=f"Key válida pero no se pudo guardar: {e}")
                return
            root.destroy()
        else:
            btn.config(state="normal")
            status.config(text=msg)

    def on_test_and_save() -> None:
        key = entry.get().strip()
        btn.config(state="disabled")
        status.config(text="Probando… / Testing…", fg="red")
        threading.Thread(
            target=lambda: result.append(validate_api_key(key)), daemon=True
        ).start()
        root.after(100, poll_result)

    btn.config(command=on_test_and_save)
    entry.bind("<Return>", lambda _e: on_test_and_save())

    # Centrar y bloquear como modal
    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    x = (root.winfo_screenwidth() - w) // 2
    y = (root.winfo_screenheight() - h) // 3
    root.geometry(f"+{x}+{y}")
    root.grab_set()
    root.mainloop()


if __name__ == "__main__":
    if not get_api_key():
        first_run_dialog()
    print("API key configurada:", "sí" if get_api_key() else "no")
