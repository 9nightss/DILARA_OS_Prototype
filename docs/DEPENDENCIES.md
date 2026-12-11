# DILARA dependency and runtime notes

## Single source of truth

The repository uses one consolidated Python dependency manifest: the root requirements.txt. It contains the complete third-party package set identified in the checked-in source for the current repository state, including core shell, Browser, D-ARCADE, and preserved D-LLM dependencies.

Install the complete set from the repository root:

~~~powershell
py -3 -m pip install -r requirements.txt
~~~

Do not create separate per-module requirements files. When a bundled tool adds or removes a third-party Python import, update the root manifest and this document in the same change.

## Package-to-component mapping

| Package | Component / source | Purpose |
|---|---|---|
| cryptography | Core vault, KOD8 stream | Vault encryption and KOD8 stream implementation |
| Pillow | Core shell, bundled Chess applications | Image loading/display, wallpaper formats, chess-piece assets |
| PyQt6 | DILARA Browser | Browser application UI |
| PyQt6-WebEngine | DILARA Browser | Embedded web engine |
| pygame | D-ARCADE | Pygame-based Tetris, Maze, and Lightcycle applications |
| PyOpenGL | 3D Lightcycle | OpenGL rendering |
| pyttsx3 | Preserved D-LLM voice implementation | Local text-to-speech |
| vosk | Preserved D-LLM voice implementation | Local speech recognition |
| sounddevice | Preserved D-LLM voice implementation | Microphone audio input |
| SpeechRecognition | Preserved D-LLM microphone fallback | Speech-recognition interface; configured path may use Google's online service |
| PyAudio | Preserved D-LLM microphone fallback | Microphone capture backend |
| google-genai | Preserved Gemini API variant | Gemini API client; requires network access and an API key |

## Non-pip prerequisites and assets

A Python requirements file cannot install or configure operating-system components and model assets. These remain separate prerequisites:

- Python and Tkinter/Tcl: the primary target is Windows 10 or later. Install Python with Tcl/Tk support. On some Linux distributions, Tkinter is packaged separately, commonly as python3-tk.
- OpenGL driver: 3D Lightcycle requires a working system OpenGL implementation and graphics driver.
- Audio devices and drivers: voice input/output depends on host audio hardware, permissions, and drivers.
- Vosk model assets: download a compatible Vosk model separately and configure the preserved voice application to use it.
- Ollama and model infrastructure: not installed by pip or provisioned by this manifest. Model weights, CUDA, and model-serving infrastructure remain separate.
- External credentials/services: the Gemini API variant requires a configured API key and network access. The SpeechRecognition fallback may transmit audio to Google's online recognition service.

## Compatibility and scope

- The manifest records dependencies observed in the repository source; it is not a guarantee that every preserved application is fully integrated or runnable.
- PyAudio and Vosk can be sensitive to Python version and platform, and compatible wheels may not be available for every environment. Qt WebEngine and PyOpenGL also depend on the host platform and graphics stack.
- If an optional package fails to install on a newer Python version, validate that package's supported Python versions and use a compatible interpreter where necessary.
- Installing all packages does not enable every optional feature, download model assets, supply API credentials, or prove runtime compatibility.
- Modules that use only Python standard-library functionality do not need additional entries in requirements.txt.
- The no-network utility fallback is distinct from the preserved Gemini API client and online SpeechRecognition fallback.
