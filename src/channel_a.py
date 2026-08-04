"""
TraductorLive — Canal A PRO: Tu voz español → inglés → VB-Cable → reunión (Meet).

Características (código probado en producción — NO refactorizar):
  - Reconexión automática del WebSocket con aviso visual gigante
    (verde EN VIVO / rojo RECONECTANDO). Antes moría en silencio.
  - La captura del micro NUNca se detiene: ring buffer de 1s que se reenvía
    al reconectar (no se pierde el final de tu frase en un microcorte).
  - Renovación preventiva de sesión cada ~20 min esperando a que calles
    (las sesiones Realtime tienen límite de duración).
  - VU-meter del micro: ves que tu voz entra.
  - AGC suavizado (sin bombeo de ruido en pausas).
  - Watchdog: hablas pero OpenAI calla → reconecta solo.
  - Salida a VB-Cable persistente con latencia baja.

Ejecutar (dev):
  cd C:\\sypnose-traductor-live
  python src\\channel_a.py
"""
import sys
import json
import base64
import threading
import queue
import time
import collections

# API key: NUNCA de .env ni hardcodeada. Siempre via settings.get_api_key()
# (keyring "TraductorLive"/"openai_api_key" → env OPENAI_API_KEY → diálogo).
try:
    from settings import get_api_key
except ImportError:
    from src.settings import get_api_key

import tkinter as tk
from tkinter import ttk, messagebox
import numpy as np
import sounddevice as sd

# URL del WebSocket Realtime. Modelo por defecto: gpt-realtime-translate.
# Fallback si el modelo por defecto no está disponible en tu cuenta:
#   wss://api.openai.com/v1/realtime/translations?model=gpt-realtime-2.1-mini
WS_URL = "wss://api.openai.com/v1/realtime/translations?model=gpt-realtime-translate"
# noise_reduction near_field: filtro del servidor para micro cercano —
# descarta fuga de auriculares/fondo antes de traducir (doc oficial OpenAI).
# Configs por nivel: la 0 añade transcripción del español ("Lo que dices")
# con gpt-live-transcribe (API 28-jul-2026, mejor WER y acentos que whisper);
# la 1 usa la transcripción clásica del brief; la 2 es la config probada el
# 2-jul (sin transcripción de entrada). Verificado 3-ago contra la API real:
# /translations acepta el modelo nuevo pero NO sus campos de contexto
# (prompt/keywords/languages/delay solo existen en el endpoint de transcripcion
# puro). Si el server rechaza una config, _recv baja de nivel y reconecta solo.
SESSION_CONFIGS = [
    {"type": "session.update", "session": {"audio": {
        "input": {"noise_reduction": {"type": "near_field"},
                  "transcription": {"model": "gpt-live-transcribe"}},
        "output": {"language": "en"}}}},
    {"type": "session.update", "session": {"audio": {
        "input": {"noise_reduction": {"type": "near_field"},
                  "transcription": {"model": "gpt-realtime-whisper"}},
        "output": {"language": "en"}}}},
    {"type": "session.update", "session": {"audio": {
        "input": {"noise_reduction": {"type": "near_field"}},
        "output": {"language": "en"}}}},
]

CHUNK_S = 0.04
PREROLL_S = 10.0        # ventana de audio retenida para reenviar tras reconectar
CLOSE_DRAIN_S = 6.0     # espera máx. a session.closed (el server tarda ~5s en drenar)
# Límite oficial de sesión: 60 min (ago-2026). Una reunión de 25-45 min cabe
# entera en UNA sesión arrancada fresca antes de entrar al Meet; la renovación
# queda solo como salvavidas para sesiones larguísimas (renovar a mitad de
# reunión abría un hueco de hasta ~8 s).
RENEW_AFTER_S = 45 * 60
RENEW_HARD_S = 50 * 60
# Gobernador de backlog de salida: si OpenAI ráfaga audio más rápido que tiempo
# real (respuestas largas), el retraso hacia Meet crecería sin límite hasta el
# próximo silencio. Por encima de MAX se recorta lo MÁS VIEJO hasta TRIM.
BACKLOG_MAX_MS = 1800
BACKLOG_TRIM_MS = 500
WATCHDOG_S = 12
PING_EVERY_S = 15
BACKOFF_S = [0.5, 1.0, 2.0, 3.0, 5.0]
AGC_TARGET = 0.3
AGC_MAX_GAIN = 8.0
NOISE_FLOOR = 0.01
VOICE_LEVEL = 0.04


def _wasapi_index():
    """Índice del hostapi WASAPI. PortAudio enumera primero los duplicados MME,
    que añaden ~100-150 ms medidos de latencia; WASAPI es la ruta rápida."""
    try:
        for i, ha in enumerate(sd.query_hostapis()):
            if "wasapi" in ha["name"].lower():
                return i
    except Exception:
        pass
    return None


def list_mics():
    was = _wasapi_index()
    mics, fallback = [], []
    for i, d in enumerate(sd.query_devices()):
        if d["max_input_channels"] > 0 and "cable" not in d["name"].lower():
            item = {"index": i, "name": d["name"],
                    "rate": int(d["default_samplerate"]),
                    "label": f"[{i}] {d['name']}"}
            if was is not None and d["hostapi"] == was:
                mics.append(item)
            else:
                fallback.append(item)
    # WASAPI primero (rapidos); MME despues como alternativa si WASAPI falla
    return mics + fallback


def default_mic(mics):
    for want in ("realtek", "usb pnp"):
        for m in mics:
            if want in m["name"].lower():
                return m
    return mics[0] if mics else None


def find_vb_cable():
    was = _wasapi_index()
    best = None
    for i, d in enumerate(sd.query_devices()):
        name_l = d["name"].lower()
        if "cable input" in name_l and "point" not in name_l and d["max_output_channels"] > 0:
            if was is not None and d["hostapi"] == was:
                return i
            if best is None:
                best = i
    return best


class App:
    def __init__(self):
        self.api_key = get_api_key()
        self.running = False
        self.ws = None
        self._ws_lock = threading.Lock()
        self._ws_ok = threading.Event()
        self._conn_dead = threading.Event()
        self._session_closed = threading.Event()
        self._gen = 0
        self._src_gen = 0
        self._epoch = 0   # generación de sesión: PARAR/EMPEZAR invalida hilos viejos
        self._cfg_idx = 0       # nivel de SESSION_CONFIGS en uso (sube si el server rechaza)
        self._cfg_sent_t = 0.0
        self._level = 0.0
        self._agc_env = 0.0
        self._last_event_t = time.time()
        self._voice_since = None
        self._session_start = None
        self._ring = collections.deque()    # (timestamp, bytes PCM16 24k)
        self._ring_bytes = 0
        self._ring_max = int(PREROLL_S * 24000) * 2
        self._resend_since = 0.0
        self._audio_out = queue.Queue(maxsize=400)   # ~16 s de audio máx.
        self._out_bytes = 0                # bytes PCM pendientes de reproducir
        self._out_lock = threading.Lock()
        self._backlog_warn_t = 0.0
        self._ui_q = queue.Queue()
        self._mics = []
        self._mic = None
        self.vb_index = find_vb_cable()

        self.root = tk.Tk()
        self.root.title("TraductorLive — Tu voz → reunión (ES→EN)")
        self.root.geometry("980x640")
        self.root.configure(bg="#0f0f1a")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.estado = tk.StringVar(value="● Pulsa EMPEZAR / Press START")
        self.lbl_estado = tk.Label(self.root, textvariable=self.estado, bg="#333344",
                                   fg="white", font=("Segoe UI", 22, "bold"), pady=12)
        self.lbl_estado.pack(fill=tk.X)

        fila = tk.Frame(self.root, bg="#0f0f1a")
        fila.pack(fill=tk.X, padx=10, pady=(8, 2))
        self.btn = tk.Button(fila, text="▶  EMPEZAR", command=self._toggle,
                             bg="#00cc66", fg="white", font=("Segoe UI", 14, "bold"),
                             relief="flat", padx=24, pady=8, cursor="hand2")
        self.btn.pack(side=tk.LEFT)

        tk.Label(fila, text="Micro:", bg="#0f0f1a", fg="#8888aa",
                 font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(14, 4))
        self.cmb_mic = ttk.Combobox(fila, state="readonly", width=44, font=("Segoe UI", 9))
        self.cmb_mic.pack(side=tk.LEFT)
        self.cmb_mic.bind("<<ComboboxSelected>>", self._on_mic_change)

        fila2 = tk.Frame(self.root, bg="#0f0f1a")
        fila2.pack(fill=tk.X, padx=10, pady=(2, 4))
        tk.Label(fila2, text="Tu voz:", bg="#0f0f1a", fg="#8888aa",
                 font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=(0, 4))
        self.vu = tk.Canvas(fila2, width=260, height=14, bg="#111122", highlightthickness=0)
        self.vu.pack(side=tk.LEFT)
        self._vu_bar = self.vu.create_rectangle(0, 0, 0, 14, fill="#00ff88", width=0)
        self.lbl_sesion = tk.Label(fila2, text="", bg="#0f0f1a", fg="#666688",
                                   font=("Segoe UI", 10))
        self.lbl_sesion.pack(side=tk.RIGHT)

        f1 = tk.LabelFrame(self.root, text=" Lo que dices (Español) ", bg="#0f0f1a",
                           fg="#00d4ff", font=("Segoe UI", 12, "bold"), padx=12, pady=8)
        f1.pack(fill=tk.BOTH, expand=True, padx=12, pady=6)
        self.txt_es = tk.Text(f1, bg="#0f0f1a", fg="#cccccc", font=("Segoe UI", 14),
                              wrap=tk.WORD, state=tk.DISABLED, height=4,
                              borderwidth=0, highlightthickness=0)
        self.txt_es.pack(fill=tk.BOTH, expand=True)

        f2 = tk.LabelFrame(self.root,
                           text=" Lo que la otra persona oye / What the other side hears (English) ",
                           bg="#0f0f1a",
                           fg="#00ff88", font=("Segoe UI", 12, "bold"), padx=12, pady=8)
        f2.pack(fill=tk.BOTH, expand=True, padx=12, pady=6)
        self.txt_en = tk.Text(f2, bg="#0f0f1a", fg="#00ff88", font=("Segoe UI", 20, "bold"),
                              wrap=tk.WORD, state=tk.DISABLED, height=5,
                              borderwidth=0, highlightthickness=0)
        self.txt_en.pack(fill=tk.BOTH, expand=True)

        vb_name = sd.query_devices(self.vb_index)["name"] if self.vb_index is not None else "NO ENCONTRADO"
        tk.Label(self.root, text=f"Salida → VB-CABLE: {vb_name}  →  MEET (micro = CABLE Output)",
                 bg="#000", fg="#888", font=("Segoe UI", 9), anchor="w",
                 padx=10, pady=3).pack(fill=tk.X, side=tk.BOTTOM)

        self._refresh_mics()
        self.root.after(60, self._ui_tick)

    # ------------------------------------------------------------ micro UI

    def _refresh_mics(self):
        self._mics = list_mics()
        self.cmb_mic["values"] = [m["label"] for m in self._mics]
        pick = default_mic(self._mics)
        if pick:
            self.cmb_mic.current(self._mics.index(pick))
            self._mic = pick

    def _on_mic_change(self, _evt=None):
        idx = self.cmb_mic.current()
        if 0 <= idx < len(self._mics):
            self._mic = self._mics[idx]
            self._src_gen += 1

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
        w = int(min(1.0, self._level / 0.5) * 260)
        color = "#00ff88" if self._level > VOICE_LEVEL else "#446655"
        self.vu.coords(self._vu_bar, 0, 0, w, 14)
        self.vu.itemconfig(self._vu_bar, fill=color)
        if self._session_start and self.running:
            mins = int((time.time() - self._session_start) / 60)
            self.lbl_sesion.config(text=f"sesión: {mins} min")
        self._after_id = self.root.after(60, self._ui_tick)

    def _append(self, widget, text):
        widget.config(state=tk.NORMAL)
        widget.insert(tk.END, text)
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
            self._ui("estado", ("Falta API key — configúrala en el launcher", "#cc2222"))
            return
        if self._mic is None:
            self._ui("estado", ("Micro no encontrado", "#cc2222"))
            return
        if self.vb_index is None:
            self._ui("estado", ("VB-Cable no encontrado", "#cc2222"))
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
        # vaciar audio pendiente de la sesión anterior (no reproducir voz vieja)
        try:
            while True:
                self._audio_out.get_nowait()
        except queue.Empty:
            pass
        with self._out_lock:
            self._out_bytes = 0
        threading.Thread(target=self._capture_forever, args=(ep,), daemon=True).start()
        threading.Thread(target=self._supervisor, args=(ep,), daemon=True).start()
        threading.Thread(target=self._play_vb, args=(ep,), daemon=True).start()

    def _stop(self):
        self.running = False
        self._epoch += 1   # invalida cualquier hilo dormido de esta sesión
        self._ws_ok.clear()
        self.btn.config(text="▶  EMPEZAR", bg="#00cc66")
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
                self._ui("estado", ("● EN VIVO — HABLA en español", "#116633"))

                renew_at = self._session_start + RENEW_AFTER_S
                hard_renew_at = self._session_start + RENEW_HARD_S
                renewing = False
                while self.running and ep == self._epoch and not self._conn_dead.is_set():
                    time.sleep(0.25)
                    now = time.time()
                    if self._level > VOICE_LEVEL:
                        if self._voice_since is None:
                            self._voice_since = now
                    else:
                        self._voice_since = None
                    if (self._voice_since and now - self._voice_since > 4
                            and now - self._last_event_t > WATCHDOG_S):
                        self._ui("estado", ("Sin respuesta — reconectando...", "#aa3300"))
                        break
                    if now > hard_renew_at:
                        self._ui("estado", ("Renovando sesión...", "#886600"))
                        renewing = True
                        break
                    if now > renew_at and self._level < VOICE_LEVEL:
                        time.sleep(1.2)
                        if self._level < VOICE_LEVEL:
                            self._ui("estado", ("Renovando sesión...", "#886600"))
                            renewing = True
                            break

                self._ws_ok.clear()
                if renewing and self.running:
                    # cierre limpio: drenar el último audio/subtítulos antes de cortar
                    try:
                        ws.send(json.dumps({"type": "session.close"}))
                        self._session_closed.wait(CLOSE_DRAIN_S)
                    except Exception:
                        pass
                    # lo drenado ya está traducido: reenviar solo lo posterior
                    self._resend_since = time.time() - 0.25
                else:
                    # caída sucia: reenviar solo un pelín de contexto — con 1.5 s
                    # la otra persona oía FRASES DUPLICADAS tras reconectar
                    self._resend_since = time.time() - 0.4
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
        # reenviar SOLO lo capturado desde que se perdió la conexión:
        # reenviar audio ya traducido haría que la otra persona oyera frases repetidas
        since = self._resend_since
        data = b"".join(b for (t, b) in list(self._ring) if t >= since)
        if not data:
            return
        step = 24000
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
        # _level SIEMPRE con el pico PRE-ganancia: el watchdog y la detección
        # de silencio deben ver la señal real, no el ruido amplificado.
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

    def _open_input(self, mic, cb):
        """Abre el micro con cascada de robustez: WASAPI low-latency con
        auto_convert -> solo auto_convert -> apertura simple (MME/otros).
        auto_convert evita el 'Invalid sample rate'/'Error starting stream'
        cuando el mix format del endpoint no coincide con su default rate."""
        intentos = (
            {"latency": "low", "extra_settings": sd.WasapiSettings(auto_convert=True)},
            {"extra_settings": sd.WasapiSettings(auto_convert=True)},
            {},
        )
        for kw in intentos:
            try:
                s = sd.InputStream(device=mic["index"], samplerate=mic["rate"],
                                   channels=1, dtype="float32",
                                   blocksize=int(mic["rate"] * CHUNK_S),
                                   callback=cb, **kw)
                s.start()
                return s
            except Exception:
                continue
        return None

    def _capture_forever(self, ep):
        while self.running and ep == self._epoch:
            mic = self._mic
            src_gen = self._src_gen
            try:
                q = queue.Queue()

                def cb(indata, frames, ti, st):
                    if self.running:
                        q.put(indata[:, 0].copy())

                # cascada: el micro elegido y, si no abre, el resto de la lista
                stream, activo = None, None
                for cand in [mic] + [m for m in self._mics
                                     if m["index"] != mic["index"]]:
                    stream = self._open_input(cand, cb)
                    if stream is not None:
                        activo = cand
                        if cand["index"] != mic["index"]:
                            self._ui("estado",
                                     (f"Micro alternativo: {cand['name'][:34]}",
                                      "#886600"))
                        break
                if stream is None:
                    raise RuntimeError("ningun micro se pudo abrir")
                rate = activo["rate"]
                try:
                    while self.running and src_gen == self._src_gen and ep == self._epoch:
                        try:
                            audio = q.get(timeout=0.1)
                        except queue.Empty:
                            continue
                        pcm16 = self._process_block(audio, rate)
                        if self._ws_ok.is_set():
                            self._ws_send_pcm(pcm16)
                finally:
                    try:
                        stream.stop()
                        stream.close()
                    except Exception:
                        pass
            except Exception as e:
                self._ui("estado", (f"Error micro: {str(e)[:40]}", "#aa3300"))
                time.sleep(1.0)

    # ------------------------------------------------------------ salida

    def _out_enqueue(self, pcm):
        """Encola audio traducido con salto de silencio + gobernador de backlog.

        SALTO DE SILENCIO (mejora 3-ago): ~50% del stream del server es relleno
        silencioso (medido en benchmark_raw.json). Si vamos retrasados >0.5 s,
        los deltas de silencio NO se encolan: la siguiente frase con voz llega
        antes al oído de la otra persona SIN perder ninguna palabra.
        GOBERNADOR (red de seguridad): si aun así el pendiente supera
        BACKLOG_MAX_MS se recorta lo más viejo hasta BACKLOG_TRIM_MS."""
        a = np.frombuffer(pcm, dtype=np.int16)
        if len(a):
            rms = float(np.sqrt(np.mean((a.astype(np.float32) / 32768.0) ** 2)))
        else:
            rms = 0.0
        with self._out_lock:
            backlog_ms = self._out_bytes // 48
        if rms < 0.004 and backlog_ms > 500:
            return   # relleno silencioso con retraso: saltarlo acerca la voz
        with self._out_lock:
            self._out_bytes += len(pcm)
            backlog_ms = self._out_bytes // 48   # PCM16 mono 24 kHz = 48 bytes/ms
        try:
            self._audio_out.put_nowait(pcm)
        except queue.Full:
            try:
                old = self._audio_out.get_nowait()
                with self._out_lock:
                    self._out_bytes -= len(old)
                self._audio_out.put_nowait(pcm)
            except Exception:
                pass
        if backlog_ms > BACKLOG_MAX_MS:
            drained = 0
            while (backlog_ms - drained // 48) > BACKLOG_TRIM_MS:
                try:
                    old = self._audio_out.get_nowait()
                except queue.Empty:
                    break
                drained += len(old)
            if drained:
                with self._out_lock:
                    self._out_bytes = max(0, self._out_bytes - drained)
                now = time.time()
                if now - self._backlog_warn_t > 5:
                    self._backlog_warn_t = now
                    self._ui("estado", ("Recortando retraso acumulado...", "#886600"))

    def _open_vb(self):
        """Abre el VB-Cable. WASAPI compartido EXIGE el rate nativo del cable
        (44.1/48k) y nosotros emitimos 24k: auto_convert deja que el mixer
        remuestree (bug cazado por _diag_e2e_voz_real: sin esto, WASAPI da
        'Invalid sample rate' y la voz hacia Meet no sale). Fallbacks: abrir
        directo (hostapis no-WASAPI) o al rate nativo remuestreando nosotros."""
        dev = self.vb_index
        try:
            s = sd.OutputStream(device=dev, samplerate=24000, channels=1,
                                dtype="int16", latency="low",
                                extra_settings=sd.WasapiSettings(auto_convert=True))
            s.start()
            return s, 24000
        except Exception:
            pass
        try:
            s = sd.OutputStream(device=dev, samplerate=24000, channels=1,
                                dtype="int16")
            s.start()
            return s, 24000
        except Exception:
            pass
        rate = int(sd.query_devices(dev)["default_samplerate"])
        s = sd.OutputStream(device=dev, samplerate=rate, channels=1, dtype="int16")
        s.start()
        return s, rate

    def _play_vb(self, ep):
        """Reproduce la voz inglesa en VB-Cable. Persistente entre reconexiones.
        Si el stream falla, se reabre solo: la voz hacia Meet nunca muere."""
        while self.running and ep == self._epoch:
            s = None
            try:
                s, out_rate = self._open_vb()
                # Colchon anti-cortes: los deltas llegan a trompicones por la
                # red; escribir delta a delta mete micro-huecos a mitad de
                # palabra (oido en pruebas 3-ago). Coalescer en trozos de
                # ~200 ms y, si un delta se retrasa <250 ms, esperar y pegar.
                pend = b""
                last_rx = time.time()
                while self.running and ep == self._epoch:
                    try:
                        while True:
                            pcm = self._audio_out.get_nowait()
                            with self._out_lock:
                                self._out_bytes = max(0, self._out_bytes - len(pcm))
                            pend += pcm
                            last_rx = time.time()
                    except queue.Empty:
                        pass
                    if len(pend) >= 4800 or (pend and time.time() - last_rx > 0.25):
                        trozo, pend = pend[:9600], pend[9600:]
                        a = np.frombuffer(trozo, dtype=np.int16)
                        if out_rate != 24000:
                            f = a.astype(np.float32)
                            n = int(len(f) * out_rate / 24000)
                            a = np.interp(np.linspace(0, len(f) - 1, n),
                                          np.arange(len(f)), f).astype(np.int16)
                        s.write(a)   # write bloqueante = reloj de reproduccion
                    else:
                        time.sleep(0.01)
            except Exception as e:
                self._ui("estado", (f"VB-Cable: {str(e)[:40]} — reabriendo", "#aa3300"))
                time.sleep(1.0)
            finally:
                if s is not None:
                    try:
                        s.stop()
                        s.close()
                    except Exception:
                        pass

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
            if t == "session.output_audio.delta":
                self._out_enqueue(base64.b64decode(evt["delta"]))
            elif t == "session.output_transcript.delta":
                self._ui("en", evt.get("delta", ""))
            elif t == "session.input_transcript.delta":
                self._ui("es", evt.get("delta", ""))
            elif t == "session.output_transcript.done":
                self._ui("en", "\n")
            elif t == "session.input_transcript.done":
                self._ui("es", "\n")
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
        _r = tk.Tk()
        _r.withdraw()
        messagebox.showerror(
            "TraductorLive — Canal A",
            "No hay API key de OpenAI configurada.\n\n"
            "Abre TraductorLive (launcher) para configurar tu API key.\n"
            "Open TraductorLive (launcher) to set up your API key.")
        _r.destroy()
        sys.exit(1)
    App().run()
