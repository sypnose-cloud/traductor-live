"""launcher.py — Entry point de TraductorLive (Sypnose).

Sin ventana propia: si falta la API key abre el diálogo de primer arranque,
luego lanza los dos canales (espaciados 2 s) y termina.

  Canal A — tu voz ES→EN → VB-Cable → Meet   (channel_a.py / ChannelA.exe)
  Canal B — voz de la otra persona → subtítulos EN+ES (channel_b.py / ChannelB.exe)

En frozen (PyInstaller onedir) lanza ChannelA.exe / ChannelB.exe que viven
junto a TraductorLive.exe; en desarrollo lanza sys.executable + src/channel_X.py.
"""

import os
import subprocess
import sys
import time

# En dev, garantizar que src/ está en sys.path para importar settings
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from settings import first_run_dialog, get_api_key  # noqa: E402

LAUNCH_GAP_S = 2  # segundos entre el arranque de Canal A y Canal B


def _channel_commands() -> list[list[str]]:
    """Comandos para lanzar ambos canales según el modo (frozen o dev)."""
    if getattr(sys, "frozen", False):
        exe_dir = os.path.dirname(sys.executable)
        return [
            [os.path.join(exe_dir, "ChannelA.exe")],
            [os.path.join(exe_dir, "ChannelB.exe")],
        ]
    return [
        [sys.executable, os.path.join(_HERE, "channel_a.py")],
        [sys.executable, os.path.join(_HERE, "channel_b.py")],
    ]


def main() -> int:
    # 1) API key: keyring → env → diálogo de primer arranque
    if not get_api_key():
        first_run_dialog()
    if not get_api_key():
        # El usuario cerró el diálogo sin guardar una key válida
        return 1

    # 2) Lanzar ambos canales, espaciados LAUNCH_GAP_S segundos
    commands = _channel_commands()
    cwd = os.path.dirname(commands[0][0]) if getattr(sys, "frozen", False) else _HERE
    for i, cmd in enumerate(commands):
        subprocess.Popen(cmd, cwd=cwd)
        if i < len(commands) - 1:
            time.sleep(LAUNCH_GAP_S)

    # 3) Sin ventana propia: el launcher termina tras lanzar los canales
    return 0


if __name__ == "__main__":
    sys.exit(main())
