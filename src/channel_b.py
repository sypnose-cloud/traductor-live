"""
TraductorLive — Canal B: Subtítulos de la otra persona (EN→ES).

Camino PRIMARIO:
  Meet ALTAVOZ = dispositivo de la fuente seleccionada → loopback WASAPI
  → OpenAI → subtítulos.

Características:
  - Reconexión automática del WebSocket con aviso visual (verde/ámbar/rojo).
  - La captura NUNCA se detiene: ring buffer que se reenvía al reconectar
    (no se pierde lo que la otra persona dijo durante un microcorte).
  - Renovación preventiva de sesión esperando un silencio
    (las sesiones Realtime tienen límite de duración).
  - Keep-alive: silencio continuo por el dispositivo de la fuente seleccionada
    para que el stream de render no se duerma (causa histórica de fragmentos
    perdidos en el loopback).
  - VU-meter + selector de fuente en vivo (si instalas otro cable, aparece aquí).
  - AGC suavizado (sin bombeo de ruido en pausas).
  - Watchdog: hay señal pero no llegan transcripts → reconecta solo.

Ejecutar (dev):
  cd C:\\sypnose-traductor-live
  python src\\channel_b.py
"""
import sys
import json
import base64
import threading
import queue
import time
import collections

try:
    from settings import get_api_key
except ImportError:
    from src.settings import get_api_key

import tkinter as tk
from tkinter import ttk
import numpy as np
import sounddevice as sd

# Modelo por defecto — constante configurable (cambia aquí el endpoint/modelo).
WS_URL = "wss://api.openai.com/v1/realtime/translations?model=gpt-realtime-translate"
# Configs por nivel: la 0 transcribe el ingles de la otra persona con
# gpt-live-transcribe (API 28-jul-2026: mejor WER que whisper — 9.60% vs 11.65% —
# y mas robusto con acentos y terminos tecnicos). Verificado 3-ago contra la API
# real: /translations acepta el modelo nuevo pero NO sus campos de contexto
# (prompt/keywords/languages/delay solo existen en el endpoint de transcripcion
# puro). Si el server rechazara una config, _recv baja de nivel y reconecta solo.
SESSION_CONFIGS = [
    {"type": "session.update", "session": {"audio": {
        "input": {"transcription": {"model": "gpt-live-transcribe"}},
        "output": {"language": "es"},
    }}},
    {"type": "session.update", "session": {"audio": {
        "input": {"transcription": {"model": "gpt-realtime-whisper"}},
        "output": {"language": "es"},
    }}},
]

CHUNK_S = 0.04          # bloques de 40 ms
PREROLL_S = 10.0        # ventana de audio retenida para reenviar tras reconectar
CLOSE_DRAIN_S = 6.0     # espera máx. a session.closed (el server tarda ~5s en drenar)
# Límite oficial de sesión: 60 min (ago-2026). Una entrevista de 25-45 min cabe
# en UNA sesión fresca; la renovación queda solo como salvavidas.
RENEW_AFTER_S = 45 * 60 # renovar sesión pasados 45 min (esperando silencio)
RENEW_HARD_S = 50 * 60  # a los 50 min renovar SÍ o SÍ
WATCHDOG_S = 12         # voz entrando sin transcripts durante N s → reconectar
PING_EVERY_S = 15       # keepalive del websocket
BACKOFF_S = [0.5, 1.0, 2.0, 3.0, 5.0]
AGC_TARGET = 0.35
AGC_MAX_GAIN = 8.0
NOISE_FLOOR = 0.008     # por debajo de esto no se amplifica (ruido)
VOICE_LEVEL = 0.03      # por encima de esto se considera voz (para watchdog/silencio)


# ---------------------------------------------------------------- fuentes

def list_sources():
    """Candidatos para capturar la voz de la otra persona: loopbacks WASAPI + cables virtuales."""
    sources = []
    try:
        import pyaudiowpatch as pyaudio
        p = pyaudio.PyAudio()
        for i in range(p.get_device_count()):
            dev = p.get_device_info_by_index(i)
            if dev.get("isLoopbackDevice", False) and dev["maxInputChannels"] > 0:
                sources.append({
                    "kind": "loopback", "index": dev["index"],
                    "name": dev["name"],
                    "rate": int(dev["defaultSampleRate"]),
                    "channels": max(1, int(dev["maxInputChannels"])),
                    "label": f"Loopback: {dev['name']}",
                })
        p.terminate()
    except Exception as e:
        print(f"AVISO pyaudiowpatch: {e}")
    for i, d in enumerate(sd.query_devices()):
        name_l = d["name"].lower()
        if d["max_input_channels"] > 0 and ("cable output" in name_l or "hi-fi" in name_l):
            sources.append({
                "kind": "input", "index": i,
                "name": d["name"],
                "rate": int(d["default_samplerate"]),
                "channels": 1,
                "label": f"Cable: {d['name']}",
            })
    return sources


def default_source(sources):
    """Prioridad: loopback NVIDIA/Realtek > Hi-Fi > primera fuente disponible."""
    for want in ("nvidia", "realtek"):
        for s in sources:
            if s["kind"] == "loopback" and want in s["name"].lower():
                return s
    for s in sources:
        if "hi-fi" in s["name"].lower():
            return s
    return sources[0] if sources else None


def find_render_device(name_part):
    """Dispositivo de SALIDA sounddevice cuyo nombre contenga name_part (para keep-alive)."""
    for i, d in enumerate(sd.query_devices()):
        if name_part.lower() in d["name"].lower() and d["max_output_channels"] > 0:
            return i
    return None


# ---------------------------------------------------------------- app

class App:
    def __init__(self):
        self.api_key = get_api_key() or ""
        self.running = False
        self.ws = None
        self._ws_lock = threading.Lock()
        self._ws_ok = threading.Event()     # la conexión está viva y configurada
        self._conn_dead = threading.Event() # algún hilo detectó la conexión muerta
        self._session_closed = threading.Event()  # el server confirmó session.closed
        self._gen = 0                       # generación de conexión (mata hilos viejos)
        self._level = 0.0                   # nivel actual (VU / detección de voz)
        self._agc_env = 0.0
        self._last_event_t = time.time()    # último evento recibido de OpenAI
        self._voice_since = None            # cuánto lleva entrando voz sin respuesta
        self._session_start = None
        self._ring = collections.deque()    # pre-roll: (timestamp, bytes PCM16 24k)
        self._ring_bytes = 0
        self._ring_max = int(PREROLL_S * 24000) * 2
        self._resend_since = 0.0            # reenviar solo lo capturado tras este instante
        self._ui_q = queue.Queue()
        self._source = None
        self._sources = []
        self._src_gen = 0
        self._epoch = 0   # generación de sesión: PARAR/EMPEZAR invalida hilos viejos
        self._cfg_idx = 0       # nivel de SESSION_CONFIGS en uso (sube si el server rechaza)
        self._cfg_sent_t = 0.0

        self.root = tk.Tk()
        self.root.title("TraductorLive — Lo que dicen (EN→ES)")
        self.root.geometry("940x560")
        self.root.configure(bg="#0a0a1a")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.attributes("-topmost", True)

        # Banner de estado: el COLOR DE FONDO es el semáforo
        self.estado = tk.StringVar(value="● Pulsa EMPEZAR / Press START")
        self.lbl_estado = tk.Label(self.root, textvariable=self.estado, bg="#333344",
                                   fg="white", font=("Segoe UI", 20, "bold"), pady=10)
        self.lbl_estado.pack(fill=tk.X)

        fila = tk.Frame(self.root, bg="#0a0a1a")
        fila.pack(fill=tk.X, padx=10, pady=(6, 2))
        self.btn = tk.Button(fila, text="▶  EMPEZAR", command=self._toggle,
                             bg="#0066cc", fg="white", font=("Segoe UI", 13, "bold"),
                             relief="flat", padx=18, pady=6, cursor="hand2")
        self.btn.pack(side=tk.LEFT)

        tk.Label(fila, text="Fuente:", bg="#0a0a1a", fg="#8888aa",
                 font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(14, 4))
        self.cmb_src = ttk.Combobox(fila, state="readonly", width=52, font=("Segoe UI", 9))
        self.cmb_src.pack(side=tk.LEFT)
        self.cmb_src.bind("<<ComboboxSelected>>", self._on_source_change)
        tk.Button(fila, text="↻", command=self._refresh_sources, bg="#222233",
                  fg="white", relief="flat", padx=8, cursor="hand2").pack(side=tk.LEFT, padx=4)

        # VU meter + cronómetro de sesión
        fila2 = tk.Frame(self.root, bg="#0a0a1a")
        fila2.pack(fill=tk.X, padx=10, pady=(2, 4))
        tk.Label(fila2, text="Señal:", bg="#0a0a1a", fg="#8888aa",
                 font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(0, 4))
        self.vu = tk.Canvas(fila2, width=260, height=14, bg="#111122",
                            highlightthickness=0)
        self.vu.pack(side=tk.LEFT)
        self._vu_bar = self.vu.create_rectangle(0, 0, 0, 14, fill="#00ff88", width=0)
        self.lbl_sesion = tk.Label(fila2, text="", bg="#0a0a1a", fg="#666688",
                                   font=("Segoe UI", 10))
        self.lbl_sesion.pack(side=tk.RIGHT)

        f1 = tk.LabelFrame(self.root, text=" La otra persona / The other side (English original) ",
                           bg="#0a0a1a", fg="#ffaa00", font=("Segoe UI", 11, "bold"),
                           padx=10, pady=4)
        f1.pack(fill=tk.BOTH, expand=True, padx=10, pady=(4, 2))
        self.txt_en = tk.Text(f1, bg="#0a0a1a", fg="#aaaaaa", font=("Segoe UI", 13),
                              wrap=tk.WORD, state=tk.DISABLED, height=5,
                              borderwidth=0, highlightthickness=0)
        self.txt_en.pack(fill=tk.BOTH, expand=True)

        f2 = tk.LabelFrame(self.root, text=" Traducción (Español) / Translation ", bg="#0a0a1a",
                           fg="#00ccff", font=("Segoe UI", 12, "bold"), padx=10, pady=6)
        f2.pack(fill=tk.BOTH, expand=True, padx=10, pady=(2, 8))
        self.txt_es = tk.Text(f2, bg="#0a0a1a", fg="#00ff88", font=("Segoe UI", 19, "bold"),
                              wrap=tk.WORD, state=tk.DISABLED, height=5,
                              borderwidth=0, highlightthickness=0)
        self.txt_es.pack(fill=tk.BOTH, expand=True)

        self._refresh_sources()
        self.root.after(60, self._ui_tick)

    # ------------------------------------------------------------ fuentes UI

    def _refresh_sources(self):
        prev = self._source["name"] if self._source else None
        self._sources = list_sources()
        labels = [s["label"] for s in self._sources]
        self.cmb_src["values"] = labels
        # conservar la fuente elegida si sigue existiendo; si no, el default
        pick = None
        if prev:
            for s in self._sources:
                if s["name"] == prev:
                    pick = s
                    break
        if pick is None:
            pick = default_source(self._sources)
        if pick:
            self.cmb_src.current(self._sources.index(pick))
            if self._source is None or pick["name"] != self._source["name"] \
                    or pick["index"] != self._source["index"]:
                self._source = pick
                self._src_gen += 1
            else:
                self._source = pick

    def _on_source_change(self, _evt=None):
        idx = self.cmb_src.current()
        if 0 <= idx < len(self._sources):
            self._source = self._sources[idx]
            # el hilo de captura detecta el cambio por generación de fuente
            self._src_gen += 1
            self._ui("estado", ("Fuente: " + self._source["name"][:46], "#333344"))

    # ------------------------------------------------------------ UI helpers

    def _ui(self, kind, payload):
        self._ui_q.put((kind, payload))

    def _ui_tick(self):
        try:
            while True:
                kind, payload = self._ui_q.get_nowait()
                if kind == "en":
                    self._append(self.txt_en, payload)
                elif kind == "es":
                    self._append(self.txt_es, payload)
                elif kind == "estado":
                    txt, color = payload
                    self.estado.set(txt)
                    self.lbl_estado.config(bg=color)
        except queue.Empty:
            pass
        # VU
        w = int(min(1.0, self._level / 0.5) * 260)
        color = "#00ff88" if self._level > VOICE_LEVEL else "#446655"
        self.vu.coords(self._vu_bar, 0, 0, w, 14)
        self.vu.itemconfig(self._vu_bar, fill=color)
        # cronómetro de sesión
        if self._session_start and self.running:
            mins = int((time.time() - self._session_start) / 60)
            self.lbl_sesion.config(text=f"sesión: {mins} min")
        self._after_id = self.root.after(60, self._ui_tick)

    def _append(self, widget, text):
        widget.config(state=tk.NORMAL)
        widget.insert(tk.END, text)
        # limitar historial para que nunca se vuelva pesado
        lines = int(widget.index("end-1c").split(".")[0])
        if lines > 400:
            widget.delete("1.0", f"{lines - 400}.0")
        widget.see(tk.END)
        widget.config(state=tk.DISABLED)

    # ------------------------------------------------------------ start/stop

    def _toggle(self):
        self._start() if not self.running else self._stop()

    def _start(self):
        if not self.api_key:
            self._ui("estado", ("Falta la API key de OpenAI", "#cc2222"))
            return
        if not self._source:
            self._ui("estado", ("No hay fuente de audio", "#cc2222"))
            return
        self.running = True
        self._epoch += 1
        ep = self._epoch
        self.btn.config(text="■  PARAR", bg="#cc3333")
        for w in (self.txt_en, self.txt_es):
            w.config(state=tk.NORMAL)
            w.delete("1.0", tk.END)
            w.config(state=tk.DISABLED)
        self._ring.clear()
        self._ring_bytes = 0
        self._resend_since = time.time()
        threading.Thread(target=self._capture_forever, args=(ep,), daemon=True).start()
        threading.Thread(target=self._supervisor, args=(ep,), daemon=True).start()
        threading.Thread(target=self._keepalive_render, args=(ep,), daemon=True).start()

    def _stop(self):
        self.running = False
        self._epoch += 1   # invalida cualquier hilo dormido de esta sesión
        self._ws_ok.clear()
        self.btn.config(text="▶  EMPEZAR", bg="#0066cc")
        self._ui("estado", ("Detenido", "#333344"))
        with self._ws_lock:
            if self.ws:
                try:
                    self.ws.close()
                except Exception:
                    pass
                self.ws = None

    # ------------------------------------------------------------ conexión

    def _supervisor(self, ep):
        """Mantiene viva la conexión: conecta, vigila, renueva, reconecta."""
        attempt = 0
        while self.running and ep == self._epoch:
            try:
                self._ui("estado", ("Conectando a OpenAI...", "#886600"))
                from websocket import create_connection
                ws = create_connection(WS_URL,
                    header=[f"Authorization: Bearer {self.api_key}"], timeout=15)
                if not self.running or ep != self._epoch:
                    # PARAR llegó mientras conectábamos: no revivir nada
                    try:
                        ws.close()
                    except Exception:
                        pass
                    return
                cfg = SESSION_CONFIGS[min(self._cfg_idx, len(SESSION_CONFIGS) - 1)]
                ws.send(json.dumps(cfg))
                self._cfg_sent_t = time.time()
                with self._ws_lock:
                    self.ws = ws
                self._gen += 1
                gen = self._gen
                self._conn_dead.clear()
                self._session_closed.clear()
                self._session_start = time.time()
                self._last_event_t = time.time()
                attempt = 0
                threading.Thread(target=self._recv, args=(ws, gen), daemon=True).start()
                threading.Thread(target=self._pinger, args=(ws, gen), daemon=True).start()
                self._send_preroll()
                self._ws_ok.set()
                self._ui("estado", ("● EN VIVO — escuchando a la otra persona", "#116633"))

                # vigilar hasta muerte o renovación
                renew_at = self._session_start + RENEW_AFTER_S
                hard_renew_at = self._session_start + RENEW_HARD_S
                renewing = False
                while self.running and ep == self._epoch and not self._conn_dead.is_set():
                    time.sleep(0.25)
                    now = time.time()
                    # watchdog: entra voz pero OpenAI calla demasiado
                    if self._level > VOICE_LEVEL:
                        if self._voice_since is None:
                            self._voice_since = now
                    else:
                        self._voice_since = None
                    if (self._voice_since and now - self._voice_since > 4
                            and now - self._last_event_t > WATCHDOG_S):
                        self._ui("estado", ("Sin respuesta — reconectando...", "#aa3300"))
                        break
                    # renovación forzada: nunca llegar al límite del server
                    if now > hard_renew_at:
                        self._ui("estado", ("Renovando sesión...", "#886600"))
                        renewing = True
                        break
                    # renovación preventiva: esperar un hueco de silencio
                    if now > renew_at and self._level < VOICE_LEVEL:
                        time.sleep(1.2)
                        if self._level < VOICE_LEVEL:
                            self._ui("estado", ("Renovando sesión...", "#886600"))
                            renewing = True
                            break

                self._ws_ok.clear()
                if renewing and self.running:
                    # cierre limpio: drenar las últimas frases antes de cortar
                    try:
                        ws.send(json.dumps({"type": "session.close"}))
                        self._session_closed.wait(CLOSE_DRAIN_S)
                    except Exception:
                        pass
                    # lo drenado ya está transcrito: reenviar solo lo posterior
                    self._resend_since = time.time() - 0.25
                else:
                    # caída sucia: reenviar desde justo antes de detectarla
                    self._resend_since = time.time() - 1.5
                with self._ws_lock:
                    try:
                        ws.close()
                    except Exception:
                        pass
                    self.ws = None
            except Exception as e:
                self._ws_ok.clear()
                self._ui("estado", (f"Error: {str(e)[:48]} — reintentando", "#aa3300"))
            if self.running and ep == self._epoch:
                time.sleep(BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)])
                attempt += 1

    def _send_preroll(self):
        """Reenvía lo capturado desde que se perdió la conexión (nada más:
        reenviar audio ya transcrito duplicaría texto en pantalla)."""
        since = self._resend_since
        data = b"".join(b for (t, b) in list(self._ring) if t >= since)
        if not data:
            return
        step = 24000  # 0.5 s por mensaje
        for i in range(0, len(data), step):
            self._ws_send_pcm(data[i:i + step])

    def _ws_send_pcm(self, pcm16):
        with self._ws_lock:
            ws = self.ws
        if ws is None:
            return False
        try:
            ws.send(json.dumps({
                "type": "session.input_audio_buffer.append",
                "audio": base64.b64encode(pcm16).decode(),
            }))
            return True
        except Exception:
            self._conn_dead.set()
            return False

    def _pinger(self, ws, gen):
        while self.running and gen == self._gen:
            # dormir en pasos de 1s para reaccionar rápido a reconexiones
            for _ in range(PING_EVERY_S):
                if not self.running or gen != self._gen:
                    return
                time.sleep(1)
            if gen != self._gen:
                return
            try:
                ws.ping()
            except Exception:
                if gen == self._gen:
                    self._conn_dead.set()
                return

    # ------------------------------------------------------------ captura

    def _process_block(self, audio, src_rate):
        """mono float32 → AGC suave → resample 24k → PCM16. Actualiza VU y ring.

        _level es SIEMPRE el pico PRE-ganancia: el watchdog y la detección de
        silencio deben ver la señal real, no el ruido amplificado por el AGC."""
        peak = float(np.abs(audio).max()) if len(audio) else 0.0
        self._agc_env = max(peak, self._agc_env * 0.995)
        self._level = peak
        if self._agc_env > NOISE_FLOOR:
            gain = min(AGC_TARGET / self._agc_env, AGC_MAX_GAIN)
            if gain > 1.0:
                audio = np.clip(audio * gain, -1.0, 1.0).astype(np.float32)
        if src_rate != 24000:
            n = int(len(audio) * 24000 / src_rate)
            audio = np.interp(np.linspace(0, len(audio) - 1, n),
                              np.arange(len(audio)), audio).astype(np.float32)
        pcm16 = (np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes()
        self._ring.append((time.time(), pcm16))
        self._ring_bytes += len(pcm16)
        while self._ring_bytes > self._ring_max and self._ring:
            self._ring_bytes -= len(self._ring.popleft()[1])
        return pcm16

    def _capture_forever(self, ep):
        """Captura SIEMPRE (independiente de la conexión). Cambia de fuente en caliente."""
        while self.running and ep == self._epoch:
            src = self._source
            src_gen = self._src_gen
            try:
                if src["kind"] == "loopback":
                    self._capture_loopback(src, src_gen, ep)
                else:
                    self._capture_input(src, src_gen, ep)
            except Exception as e:
                self._ui("estado", (f"Error captura: {str(e)[:40]}", "#aa3300"))
                time.sleep(1.0)

    def _capture_loopback(self, src, src_gen, ep):
        # El hilo lector SOLO lee del stream (nunca se bloquea con red/base64):
        # bloquear la lectura del loopback es lo que históricamente comía frames.
        import pyaudiowpatch as pyaudio
        p = pyaudio.PyAudio()
        rate, ch = src["rate"], src["channels"]
        chunk = int(rate * CHUNK_S)
        q = queue.Queue(maxsize=250)
        dead = threading.Event()
        stream = p.open(format=pyaudio.paFloat32, channels=ch, rate=rate,
                        input=True, input_device_index=src["index"],
                        frames_per_buffer=chunk)

        def reader():
            io_errors = 0
            while self.running and src_gen == self._src_gen and ep == self._epoch:
                try:
                    raw = stream.read(chunk, exception_on_overflow=False)
                    io_errors = 0
                except IOError:
                    io_errors += 1
                    if io_errors > 100:   # ~4 s de fallos: el dispositivo murió
                        dead.set()
                        return
                    continue
                except Exception:
                    dead.set()
                    return
                try:
                    q.put_nowait(raw)
                except queue.Full:
                    pass

        rt = threading.Thread(target=reader, daemon=True)
        rt.start()
        try:
            while self.running and src_gen == self._src_gen and ep == self._epoch:
                if dead.is_set():
                    # dejar que _capture_forever reabra el dispositivo
                    self._ui("estado", ("Reabriendo captura...", "#aa3300"))
                    time.sleep(0.5)
                    return
                try:
                    raw = q.get(timeout=0.1)
                except queue.Empty:
                    continue
                audio = np.frombuffer(raw, dtype=np.float32)
                if ch > 1:
                    audio = audio.reshape(-1, ch).mean(axis=1)
                pcm16 = self._process_block(audio, rate)
                if self._ws_ok.is_set():
                    self._ws_send_pcm(pcm16)
        finally:
            rt.join(timeout=1)
            stream.stop_stream()
            stream.close()
            p.terminate()

    def _capture_input(self, src, src_gen, ep):
        rate = src["rate"]
        q = queue.Queue()

        def cb(indata, frames, ti, st):
            if self.running:
                q.put(indata[:, 0].copy())

        with sd.InputStream(device=src["index"], samplerate=rate, channels=1,
                            dtype="float32", blocksize=int(rate * CHUNK_S), callback=cb):
            while self.running and src_gen == self._src_gen and ep == self._epoch:
                try:
                    audio = q.get(timeout=0.1)
                except queue.Empty:
                    continue
                pcm16 = self._process_block(audio, rate)
                if self._ws_ok.is_set():
                    self._ws_send_pcm(pcm16)

    def _keepalive_render(self, ep):
        """Silencio continuo por el dispositivo del loopback: el render stream
        se mantiene ACTIVO y el loopback WASAPI nunca deja de entregar frames
        (causa raíz documentada del entrecortado histórico: PortAudio #935).
        Sigue a la fuente si se cambia en caliente."""
        while self.running and ep == self._epoch:
            src = self._source
            if not src or src["kind"] != "loopback":
                time.sleep(1.0)
                continue
            # genérico: buscar el dispositivo de render de la fuente seleccionada
            name_key = src["name"].split(" (")[0]
            dev = find_render_device(name_key)
            if dev is None:
                time.sleep(2.0)
                continue
            cur_gen = self._src_gen
            try:
                rate = int(sd.query_devices(dev)["default_samplerate"])
                silence = np.zeros(int(rate * 0.1), dtype=np.float32)
                with sd.OutputStream(device=dev, samplerate=rate, channels=1,
                                     dtype="float32") as out:
                    while self.running and cur_gen == self._src_gen and ep == self._epoch:
                        out.write(silence)
            except Exception as e:
                print(f"keep-alive no disponible: {e}")
                time.sleep(2.0)

    # ------------------------------------------------------------ recepción

    def _recv(self, ws, gen):
        from websocket import WebSocketTimeoutException
        ws.settimeout(1)
        while self.running and gen == self._gen:
            try:
                msg = ws.recv()
            except WebSocketTimeoutException:
                continue
            except Exception:
                # socket muerto de verdad — no girar en bucle sobre él
                if gen == self._gen:
                    self._conn_dead.set()
                return
            if not msg:
                continue
            try:
                evt = json.loads(msg)
            except Exception:
                continue
            self._last_event_t = time.time()
            t = evt.get("type", "")
            if t == "session.output_transcript.delta":
                self._ui("es", evt.get("delta", ""))
            elif t == "session.input_transcript.delta":
                self._ui("en", evt.get("delta", ""))
            elif t == "session.output_transcript.done":
                self._ui("es", "\n")
            elif t == "session.input_transcript.done":
                self._ui("en", "\n")
            elif t == "session.closed":
                self._session_closed.set()
                return
            elif t == "error":
                err = evt.get("error", {}).get("message", str(evt))[:60]
                if (self._cfg_idx < len(SESSION_CONFIGS) - 1
                        and time.time() - self._cfg_sent_t < 8):
                    # el server rechazó la config nueva: bajar de nivel y reconectar
                    self._cfg_idx += 1
                    self._ui("estado", ("Config nueva rechazada — usando la estándar...", "#886600"))
                else:
                    self._ui("estado", (f"Error API: {err}", "#aa3300"))
                if gen == self._gen:
                    self._conn_dead.set()
                return

    # ------------------------------------------------------------ cierre

    def _on_close(self):
        self.running = False
        try:
            self.root.after_cancel(self._after_id)
        except Exception:
            pass
        with self._ws_lock:
            if self.ws:
                try:
                    self.ws.close()
                except Exception:
                    pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    if not get_api_key():
        print("ERROR: falta la API key de OpenAI "
              "(keyring 'TraductorLive'/'openai_api_key', variable OPENAI_API_KEY, "
              "o el diálogo de primer arranque del launcher)")
        sys.exit(1)
    print("Canal B — Subtítulos de la otra persona / The other side")
    srcs = list_sources()
    for s in srcs:
        print(f"  [{s['index']}] {s['label']}")
    pick = default_source(srcs)
    if pick:
        print(f"FUENTE POR DEFECTO: {pick['label']}")
        if pick["kind"] == "loopback":
            print(">> Meet ALTAVOZ = el dispositivo de esa fuente")
    else:
        print("AVISO: no se encontró ninguna fuente de captura")
    App().run()
