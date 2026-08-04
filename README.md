# TraductorLive

**Real-time voice translator for meetings and interviews — Spanish ⇄ English.**

Speak Spanish into your microphone and the meeting hears you in **English (voice)**. When the other person speaks English, you see **live English subtitles plus a Spanish translation** on screen. Works with Google Meet, Microsoft Teams, Zoom, or any app that lets you pick a microphone.

Powered by the [OpenAI Realtime API](https://platform.openai.com/docs/guides/realtime) (`gpt-realtime-translate`).

> 🇪🇸 ¿Prefieres leerlo en español? [Salta a la sección en español](#-traductorlive-español).

---

## How it works

```
┌─────────────────────────────────────────────────────────────────┐
│  Channel A — Your voice                                         │
│  Your mic (ES) → OpenAI Realtime → English voice → VB-CABLE →   │
│  the meeting app hears "CABLE Output" as its microphone         │
├─────────────────────────────────────────────────────────────────┤
│  Channel B — The other person                                   │
│  Meeting audio (EN, via loopback) → OpenAI Realtime →           │
│  English subtitles + Spanish translation on your screen         │
└─────────────────────────────────────────────────────────────────┘
```

Two small windows, one button each. Press **EMPEZAR / START** and a green **EN VIVO / LIVE** banner confirms you are on air.

## Requirements

| Requirement | Notes |
|---|---|
| **Windows 10 / 11** | 64-bit |
| **VB-CABLE** | Free virtual audio cable by [VB-Audio](https://vb-audio.com/Cable/) (donationware — please consider supporting them). The installer offers to set it up for you. |
| **Your own OpenAI API key** | Create one at [platform.openai.com/api-keys](https://platform.openai.com/api-keys). Usage is billed to **your** OpenAI account. |

### Cost

Translation audio is billed by OpenAI to your own account. Approximate rates:

| Duration | Approx. cost |
|---|---|
| 1 minute | $0.034 |
| 30 minutes | ≈ $1.00 |
| 60 minutes | ≈ $2.00 |

*(Rates depend on OpenAI's current pricing for the Realtime translation model; check your OpenAI dashboard for exact billing.)*

## Installation

1. Download the latest installer from [**Releases**](../../releases).
2. Run it and click through — the installer includes an optional **VB-CABLE** setup step.
3. On first launch, the app asks for your OpenAI API key (get one at [platform.openai.com/api-keys](https://platform.openai.com/api-keys)). It is stored securely in Windows Credential Manager — never in a plain file. See [SECURITY.md](SECURITY.md).

## Meeting app configuration

Configure your meeting app (Meet, Teams, Zoom…) like this:

| Setting | Value |
|---|---|
| **Microphone** (in the meeting app) | `CABLE Output (VB-Audio Virtual Cable)` |
| **Speaker** (in the meeting app) | Your headphones |
| **Channel B → Fuente / Source** | The **loopback** of that same speaker device (your headphones) |

That's it: the meeting hears your translated English voice through the virtual cable, and Channel B listens to what comes out of your headphones to build the subtitles.

## Usage

1. Launch **TraductorLive** — two windows open: **Channel A** (your voice) and **Channel B** (subtitles).
2. Press **EMPEZAR / START** in each window.
3. Wait for the green **EN VIVO / LIVE** banner in both.
4. Talk.

**Tips for best results**

- Speak in turns of **15–20 seconds** and pause — the translator uses pauses to close each phrase.
- A delay of **3–5 seconds** is normal. That is within the range of a professional human interpreter.
- Use headphones (never laptop speakers) so Channel B doesn't pick up your own translated voice.

## Build from source

```powershell
git clone https://github.com/sypnose-cloud/traductor-live.git
cd traductor-live
.\build.ps1     # creates a clean venv, installs deps, runs PyInstaller (onedir)
```

Requires **Python 3.13** and PowerShell. The build produces `dist\TraductorLive\` with three executables (`TraductorLive.exe`, `ChannelA.exe`, `ChannelB.exe`) sharing one folder. The Inno Setup script lives in `installer/setup.iss`.

## Contributing

PRs are welcome. Please keep changes small and focused, and describe how you tested them.

## Disclaimer

- This is an **independent project**, not affiliated with, endorsed by, or sponsored by **OpenAI** or **VB-Audio**.
- Your API key never leaves your machine except to authenticate directly against `api.openai.com`. See [SECURITY.md](SECURITY.md).
- API usage costs are billed by OpenAI to your account. You are responsible for monitoring your own usage.

## License

[MIT](LICENSE) — Copyright 2026 Sypnose.

---

---

# 🇪🇸 TraductorLive (Español)

**Traductor de voz en tiempo real para reuniones y entrevistas — Español ⇄ Inglés.**

Hablas en español por tu micrófono y la reunión te oye en **inglés (voz)**. Cuando la otra persona habla en inglés, ves en pantalla **subtítulos en inglés más su traducción al español**. Funciona con Google Meet, Microsoft Teams, Zoom o cualquier app que permita elegir micrófono.

Basado en la [OpenAI Realtime API](https://platform.openai.com/docs/guides/realtime) (`gpt-realtime-translate`).

## Cómo funciona

```
┌─────────────────────────────────────────────────────────────────┐
│  Canal A — Tu voz                                               │
│  Tu micrófono (ES) → OpenAI Realtime → voz en inglés →          │
│  VB-CABLE → la app de reuniones usa "CABLE Output" como micro   │
├─────────────────────────────────────────────────────────────────┤
│  Canal B — La otra persona                                      │
│  Audio de la reunión (EN, por loopback) → OpenAI Realtime →     │
│  subtítulos EN + traducción ES en tu pantalla                   │
└─────────────────────────────────────────────────────────────────┘
```

Dos ventanas pequeñas, un botón cada una. Pulsas **EMPEZAR / START** y un banner verde **EN VIVO / LIVE** confirma que estás en el aire.

## Requisitos

| Requisito | Notas |
|---|---|
| **Windows 10 / 11** | 64 bits |
| **VB-CABLE** | Cable de audio virtual gratuito de [VB-Audio](https://vb-audio.com/Cable/) (donationware — considera apoyarles). El instalador ofrece instalarlo por ti. |
| **Tu propia API key de OpenAI** | Créala en [platform.openai.com/api-keys](https://platform.openai.com/api-keys). El uso se factura a **tu** cuenta de OpenAI. |

### Coste

El audio de traducción lo factura OpenAI a tu propia cuenta. Tarifas aproximadas:

| Duración | Coste aprox. |
|---|---|
| 1 minuto | $0.034 |
| 30 minutos | ≈ $1.00 |
| 60 minutos | ≈ $2.00 |

*(Las tarifas dependen del precio vigente de OpenAI para el modelo de traducción Realtime; consulta tu panel de OpenAI para la facturación exacta.)*

## Instalación

1. Descarga el instalador más reciente desde [**Releases**](../../releases).
2. Ejecútalo y dale a siguiente-siguiente — el instalador incluye un paso opcional para instalar **VB-CABLE**.
3. En el primer arranque, la app te pide tu API key de OpenAI (consíguela en [platform.openai.com/api-keys](https://platform.openai.com/api-keys)). Se guarda de forma segura en el Administrador de Credenciales de Windows — nunca en un archivo plano. Ver [SECURITY.md](SECURITY.md).

## Configuración de la app de reuniones

Configura tu app de reuniones (Meet, Teams, Zoom…) así:

| Ajuste | Valor |
|---|---|
| **Micrófono** (en la app de reuniones) | `CABLE Output (VB-Audio Virtual Cable)` |
| **Altavoz** (en la app de reuniones) | Tus auriculares |
| **Canal B → Fuente / Source** | El **loopback** de ese mismo dispositivo de altavoz (tus auriculares) |

Y ya está: la reunión oye tu voz traducida al inglés a través del cable virtual, y el Canal B escucha lo que sale por tus auriculares para generar los subtítulos.

## Uso

1. Abre **TraductorLive** — se abren dos ventanas: **Canal A** (tu voz) y **Canal B** (subtítulos).
2. Pulsa **EMPEZAR / START** en cada ventana.
3. Espera el banner verde **EN VIVO / LIVE** en las dos.
4. Habla.

**Consejos para mejores resultados**

- Habla en turnos de **15–20 segundos** y haz pausas — el traductor usa las pausas para cerrar cada frase.
- Un retraso de **3–5 segundos** es normal. Está dentro del rango de un intérprete humano profesional.
- Usa auriculares (nunca los altavoces del portátil) para que el Canal B no capte tu propia voz traducida.

## Compilar desde el código fuente

```powershell
git clone https://github.com/sypnose-cloud/traductor-live.git
cd traductor-live
.\build.ps1     # crea un venv limpio, instala dependencias, ejecuta PyInstaller (onedir)
```

Requiere **Python 3.13** y PowerShell. El build genera `dist\TraductorLive\` con tres ejecutables (`TraductorLive.exe`, `ChannelA.exe`, `ChannelB.exe`) que comparten una sola carpeta. El script de Inno Setup está en `installer/setup.iss`.

## Contribuir

Los PRs son bienvenidos. Mantén los cambios pequeños y enfocados, y describe cómo los probaste.

## Aviso legal

- Este es un **proyecto independiente**, no afiliado, respaldado ni patrocinado por **OpenAI** ni por **VB-Audio**.
- Tu API key nunca sale de tu máquina salvo para autenticarse directamente contra `api.openai.com`. Ver [SECURITY.md](SECURITY.md).
- Los costes de uso de la API los factura OpenAI a tu cuenta. Eres responsable de vigilar tu propio consumo.

## Licencia

[MIT](LICENSE) — Copyright 2026 Sypnose.
