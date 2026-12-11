# DILARA dependency and runtime matrix

This file maps third-party Python packages to the bundled tools that use them. It is intentionally split into install groups: the core desktop shell should not require every optional sub-application.

## Core shell

Install:

```powershell
py -3 -m pip install -r requirements.txt
```

| Package | Used by | Purpose |
|---|---|---|
| `cryptography` | `services/vault_manager.py`, `KOD8_ENC/kod8_stream.py` | AES-GCM vault encryption and the KOD8 stream implementation |
| `Pillow` | `main.py`, bundled Chess applications | Image loading/display, wallpaper formats, and chess-piece assets |

The desktop shell otherwise relies on Python's standard library, including Tkinter, subprocess, threading, JSON, and filesystem APIs. Tkinter must be present in the Python installation. On Linux distributions it may be packaged separately (commonly as `python3-tk`); Windows users should install Python with Tcl/Tk support.

## Optional application groups

| Manifest | Packages | Bundled consumers | Notes |
|---|---|---|---|
| `browser/requirements.txt` | PyQt6, PyQt6-WebEngine | `browser/browser_app.py` | Browser child process and Qt WebEngine. Native-window hosting is Windows-specific and still needs target-machine validation. |
| `requirements-arcade.txt` | Pygame, PyOpenGL | Tetris, Pygame Maze variants, 3D Lightcycle | Pygame handles game windows/input/rendering; PyOpenGL is used by the 3D Lightcycle project. A working system OpenGL driver is also required for that game. |
| `requirements-llm-voice.txt` | pyttsx3, Vosk, sounddevice | Preserved `legacy_modules/DilaraLLM_demo-main/dilara_core.py` local voice features | Vosk model files must be downloaded separately. Vosk wheels may not be available for every Python version. |
| `requirements-llm-speech-fallback.txt` | SpeechRecognition, PyAudio | Preserved `dilara_core.py` microphone fallback | SpeechRecognition may use Google's online recognition service. PyAudio is platform-sensitive and may not have a wheel for every Python version. |
| `requirements-llm-google.txt` | google-genai | Preserved `DilaraLLM_V4.3.py` Gemini API variant | Requires network access and a separately configured API key. This is API-backed, not local/offline inference. |

Install an optional group only when using that tool:

```powershell
py -3 -m pip install -r browser/requirements.txt
py -3 -m pip install -r requirements-arcade.txt
py -3 -m pip install -r requirements-llm-voice.txt
py -3 -m pip install -r requirements-llm-speech-fallback.txt
py -3 -m pip install -r requirements-llm-google.txt
```

## Modules without additional pip dependencies

The current shell implementations of DSPACE, CYBERSTORM, EYE, CHAOS, Files, Notepad, Stack, app registration, local authentication, and the no-network utility fallback use Python standard-library functionality. KOD8's stream path uses the core `cryptography` dependency. Some resource-opening features also depend on Windows file associations, installed handlers, PowerShell, and the target machine's configuration rather than Python packages.

## Scope and caveats

- These manifests describe dependencies observed in the checked-in source, not a guarantee that every legacy application is fully integrated or currently runnable.
- The D-LLM sources are preserved variants. The manifests do not install model weights, Vosk model data, Ollama, CUDA, or other model-serving infrastructure.
- The online SpeechRecognition fallback and Gemini API variant require network access. The Vosk path can perform local speech recognition when its model assets and audio input are configured. The SpeechRecognition microphone path also requires PyAudio, which is intentionally isolated in its own optional manifest because its installation is platform- and Python-version-sensitive.
- Python package compatibility varies by Python version and platform, especially for PyAudio, Vosk, Qt WebEngine, and OpenGL. Validate optional groups in the target environment before treating them as supported.
- No dependency manifest can supply OS-level components such as Tcl/Tk, audio devices/drivers, OpenGL drivers, PowerShell, or Windows native window-management APIs.
- Root `requirements.txt` is the minimum supported install set for the core shell. Do not install every optional group by default.
