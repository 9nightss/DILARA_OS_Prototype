# DILARA // Desktop Environment 5.0

**A local-first, Windows-oriented desktop shell prototype built with Python and Tkinter.**

DILARA brings a collection of specialized workspaces into one persistent shell. It combines a windowed desktop, local application accounts, a per-user encrypted file vault, configurable app registration, and first-pass integrations for the DILARA toolset.

> **Project status:** Prototype. DILARA is not an operating system, a Windows replacement, or a hardened security product. Some integrations are functional first passes; others remain experimental or require runtime validation.

---

## Overview

DILARA is designed around a persistent desktop shell rather than a collection of disconnected utilities. The shell provides overlapping windows, navigation, a taskbar, user-specific desktop state, and a shared application registry. Specialized tools can run inside a DILARA workspace, in a tabbed Stack workspace, or as separate processes when their existing interfaces are better preserved.

The current implementation is Windows-oriented. It uses Python/Tkinter for the shell, with a separate PyQt6/Qt WebEngine process for DILARA Browser.

### Project characteristics

- **Local-first:** Core shell functionality and local account handling do not require a hosted service.
- **Multi-user application environment:** DILARA maintains its own local users and roles; these are not Windows accounts.
- **Persistent desktop:** Window geometry, selected wallpaper, and user-specific workspace data can be restored.
- **Extensible:** Python applications, HTTP(S) links, and local folders can be registered through Apps & Users or an app manifest.
- **Explicit privilege boundaries:** The shell does not silently elevate. Administrator PowerShell requires separate confirmation and Windows UAC approval.
- **Legacy-aware:** Selected earlier DILARA tools are preserved and launched as separate applications while their integration evolves.

---

## Current workspaces

The table describes the current prototype, not a promise that every planned feature is complete.

| Workspace | Purpose | Current implementation |
|---|---|---|
| **DSPACE** | Country/region-based network and resource directory | Local JSON registry; add, remove, and open saved URLs |
| **FTP** | FTP and remote-resource directory | Separate local registry and external-handler launch; not a full FTP client |
| **EYE** | Camera and stream registry | Stores labeled camera URLs and opens them through system handlers; in-shell multi-feed decoding is future work |
| **KOD8** | Cryptographic workspace | Preserved standalone CL1–CL8 application, launched separately; also connected to the activity-log interface through an adapter |
| **D-ARCADE** | Game library | Launches preserved Chess, Lightcycle, Tetris, Maze, and Tic-tac-toe projects as separate processes |
| **D-LLM** | Local/custom assistant workspace | Launches the in-house chatbot work in progress; includes a separate no-network utility fallback |
| **D-TERMINAL** | PowerShell workspace | Embedded standard-user console; administrator PowerShell opens separately after confirmation and UAC |
| **BROWSER** | DILARA Browser | Custom PyQt6/Qt WebEngine browser with a dedicated profile; Windows native-window embedding requires target-machine validation |
| **FILES** | Per-user file workspace | Browse the unlocked virtual root, create folders and UTF-8 text files, and edit/save documents |
| **NOTEPAD** | Text editor | In-shell UTF-8 text editor |
| **STACK** | Combined workspace | Groups compatible in-shell modules into tabs; standalone applications remain separate |

### Desktop shell

The shell currently includes:

- The hub uses the atlas palette (#0C0C0C, #58B2C3, #CEE2D9, #7F9296) and technical HUD typography. The atlas boot/login and CHAOS concepts are not activated: the project retains its existing login flow and the agreed no-boot-sequence direction, and CHAOS remains removed.

- A CORE navigation folder containing DSPACE, FTP, THE EYE, and D-ARCADE.
- A persistent hub overview with snippets from the three country-based resource registries and direct-open buttons.
- Country/region-grouped DSPACE, FTP, and THE EYE directory trees. These are native DILARA workspaces, not temporary batch launchers.
- A design-atlas-inspired three-zone hub: persistent navigation tree, radial module selector, contextual workspace panel, live resource summaries, and a compact `dilara>` launcher prompt.
- User-created nested folders, plus shortcut entries directly on the hub or inside folders. Removing a shortcut never deletes its target.
- Non-admin users can add links, folders, and DILARA module shortcuts; executable/script registration and Apps & Users remain administrator-only.
- Administrator-only Apps & Users navigation and access.
- KOD8 retained at the bottom of the module list. Its existing CL1–CL8 processline and activity-log adapter are unchanged by this navigation work.
- Overlapping, movable, resizable windows.
- Window focus, minimize, maximize/restore, and taskbar controls.
- Persistent per-user window geometry and wallpaper selection.
- Static-color, still-image, and animated-GIF wallpaper options.
- Sidebar navigation and a tabbed Stack workspace.
- Apps & Users for local account administration and application registration.

The shell and its integrations still need broader runtime testing on the target Windows environment.

---

## Installation

### Requirements

- Windows 10 or later is the primary target.
- Python 3.10 or later, with Tkinter/Tcl support included in the Python installation.
- pip.
- A working system OpenGL driver for the 3D Lightcycle application.
- Audio input/output devices and their operating-system drivers for voice features.

The repository uses one consolidated Python dependency manifest. It includes packages for the core shell and the bundled Browser, D-ARCADE, and preserved D-LLM implementations. Installing it prepares the Python environment for the complete checked-in package set; it does not mean every optional feature is enabled, configured, or fully integrated.

### Install the complete dependency set

Clone the repository:

~~~powershell
git clone https://github.com/9nightss/DILARA_OS_Prototype.git
cd DILARA_OS_Prototype
~~~

Install all Python dependencies and launch the shell:

~~~powershell
py -3 -m pip install -r requirements.txt
py -3 main.py
~~~

Alternatively, run:

~~~text
run_dilara.bat
~~~

The root requirements.txt is the single source of truth for third-party Python packages. It covers:

| Component | Included packages |
|---|---|
| Core shell, vault, and image handling | cryptography, Pillow |
| DILARA Browser | PyQt6, PyQt6-WebEngine |
| D-ARCADE | pygame-ce, PyOpenGL |
| D-LLM local voice features | pyttsx3, vosk, sounddevice |
| D-LLM microphone fallback | SpeechRecognition; PyAudio on Python below 3.14 |
| D-LLM Gemini API variant | google-genai |

### Runtime assets and platform prerequisites

Some requirements are not Python packages and therefore are not installed by pip:

- **Tkinter/Tcl:** Must be present in the Python installation. On some Linux distributions it is packaged separately, commonly as python3-tk.
- **OpenGL driver:** The 3D Lightcycle application needs a working system OpenGL implementation and graphics driver.
- **Vosk model:** Local speech recognition requires a compatible Vosk model directory downloaded separately.
- **Audio hardware and drivers:** Microphone and speaker access depend on the host operating system and device configuration.
- **Ollama/model infrastructure:** The dependency manifest does not install Ollama, model weights, CUDA, or another model-serving runtime.
- **External services and credentials:** The Gemini API variant requires network access and a configured API key. The preserved SpeechRecognition fallback may send audio to Google's online recognition service.

### Compatibility note

The manifest describes the package set identified in the checked-in source, with interpreter markers where a dependency does not publish a compatible wheel. D-ARCADE uses pygame-ce instead of the original pygame distribution. pygame-ce exposes the same pygame import namespace and publishes Windows wheels for Python 3.14. The original pygame 2.6.1 release does not publish a CPython 3.14 Windows wheel, so pip attempts a source build that may fail on a standard Python 3.14 installation. PyAudio 0.2.14 currently publishes Windows wheels through CPython 3.13, so its requirement is conditionally skipped on Python 3.14 and later. Consequently, the legacy SpeechRecognition microphone path that depends on PyAudio is not provisioned by this manifest on Python 3.14+. Vosk publishes a generic Python-tagged Windows x86-64 wheel, but its native runtime and model still require validation. Qt WebEngine and PyOpenGL also depend on the host environment.

The D-LLM sources are preserved implementations, not a mandatory model runtime. They may need individual runtime validation, and a successful package installation does not prove that every legacy entry point or feature is currently wired into the shell.

### Run the tests

From the repository root:

~~~powershell
py -3 -m unittest discover -s tests -v
~~~

The current unit tests cover local authentication and app-registry behavior, the no-network utility assistant, browser process-adapter behavior, and KOD8 CL1–CL8 round-trip / activity-envelope integration. Passing unit tests do not establish cryptographic security or replace GUI and platform runtime testing.

---

## Accounts, vaults, and local data

### DILARA accounts

On first launch, DILARA prompts for creation of the first administrator account. Administrators can add further local DILARA users through **Apps & Users**.

Account passwords are stored as PBKDF2-HMAC-SHA256 verifiers with random salts. These are application-level accounts: they do not create or authenticate Windows users and do not isolate project files from another Windows account or a local administrator.

### Per-user encrypted vault

Each DILARA user has a .dvault container associated with a random account identifier. The current vault implementation:

- Uses a reversible binary-to-DNA/hexadecimal representation as password preprocessing. This representation is an encoding, not encryption.
- Derives a 256-bit key using PBKDF2-HMAC-SHA256 with a per-vault random salt and 600,000 iterations.
- Encrypts the archived virtual root with AES-256-GCM.
- Uses a fresh nonce for each container write and authenticated associated data.
- Replaces the sealed container atomically after a successful commit.

The virtual root is unlocked into a plaintext staging directory while a user session is active. This is a prototype compromise, not a virtual filesystem. An abrupt crash or power loss can leave plaintext staging data under runtime/active_vaults/ and may lose changes since the last successful seal. Crash recovery and stale-session cleanup are not implemented.

**Do not force-terminate DILARA while it is sealing a vault.** After an unexpected crash, inspect and secure the active staging directory before using the application again.

More detail: [Per-user vault documentation](docs/DILARA_VAULT.md).

### Data location

DILARA resolves its writable data root separately from the source files:

- If the DILARA_DATA_ROOT environment variable is set, that path is used.
- On Windows, D:\DILARA is used when the D: drive exists.
- Otherwise, the application directory is used as a fallback.

The data root contains local configuration, account records, vaults, runtime workspaces, and other application data. Choose and protect this location accordingly.

---

## Application extensibility

Apps & Users can register applications without modifying the shell's source code.

The current first-pass registry supports:

- **Python applications** launched as child processes.
- **HTTP(S) URLs** opened through the system handler.
- **Local folders** opened through the operating system.

Applications can also be discovered from manifests placed under apps/<folder>/app.json.

Registry discovery does not execute application code. Python app launches require explicit confirmation. This is not yet a deeply embedded plugin API: versioned interfaces, capability declarations, and a granular permission model remain future work.

See [Apps documentation](apps/README.md).

---

## Security notes and limitations

DILARA is a prototype and has not undergone an independent security audit. The following limitations are important.

### Local account boundaries

DILARA authentication is separate from Windows authentication. It does not prevent another Windows user or administrator with filesystem access from reading or modifying project data. Use Windows accounts and filesystem ACLs for operating-system-level isolation.

### Vault session staging

The vault is encrypted at rest after a successful seal, but its working directory is plaintext during an active session. Unexpected termination can leave staged files behind. There is no implemented crash-recovery or stale-session detection workflow yet.

### KOD8 activity logging

The existing KOD8 CL1–CL8 implementation is preserved as-is for its standalone UI and the current activity-log adapter. The activity logger records operational metadata and does not silently fall back to plaintext if encryption or writing fails.

The current KOD8 engine uses a hardcoded key and reversible transformations; some operations have names that resemble established cryptographic algorithms but are not implementations of those algorithms. It does **not** provide authenticated encryption, integrity verification, or tamper evidence. The activity log is experimental obfuscation/encoding, not a security boundary or a tamper-proof audit system. Do not put passwords, tokens, command contents, or other secrets in activity-event details.

The KOD8 activity-log design and limitations are documented in [KOD8 activity logging](docs/KOD8_ACTIVITY_LOGGING.md).

### Browser

DILARA Browser has a persistent profile, cookies, cache, and local history. It is not an incognito environment and has not undergone a browser security audit. Its site permissions and download behavior are deliberately restricted in this prototype, but it should not be treated as a hardened replacement for a maintained mainstream browser in high-risk scenarios.

### Other boundaries

- EYE currently stores and opens stream URLs; it does not decode a camera matrix inside DILARA.
- FTP is a resource registry, not a complete FTP session manager.
- D-LLM is a work in progress. Its optional SpeechRecognition fallback uses Google's online recognition service; Vosk can be used locally when a compatible model is installed.
- The administrator terminal is a separate elevated PowerShell window and always requires explicit confirmation and UAC approval.
- Legacy utilities with destructive system or storage effects are not integrated into default shell actions.

---

## Repository layout

~~~text
DILARA_OS_Prototype/
├── main.py                    # Tkinter desktop shell and workspace orchestration
├── run_dilara.bat              # Windows launcher
├── requirements.txt            # Complete Python dependency set
├── browser/
│   ├── browser_app.py          # PyQt6 / Qt WebEngine browser
│   ├── browser_adapter.py      # Browser process and profile adapter
├── services/
│   ├── auth.py                 # Local DILARA account store
│   ├── vault_manager.py        # Per-user encrypted vault
│   ├── app_registry.py         # Extensible app registry
│   ├── activity_log.py         # Activity-log interface
│   └── kod8_adapter.py         # Adapter to preserved KOD8 engine
├── apps/                       # App manifests and guidance
├── KOD8_ENC/                   # Preserved standalone KOD8 source and assets
├── legacy_modules/             # Preserved earlier DILARA tools and games
├── config/                     # Repository configuration defaults
├── docs/                       # Architecture, integration, and limitation notes
└── tests/                      # Current automated unit tests
~~~

---

## Documentation

- [Integration plan and current status](docs/INTEGRATION_PLAN.md)
- [Vault design, behavior, and recovery limitations](docs/DILARA_VAULT.md)
- [KOD8 activity logging and security limitations](docs/KOD8_ACTIVITY_LOGGING.md)
- [DILARA Browser integration](docs/DILARA_BROWSER.md)
- [Multi-user accounts, D-LLM, and app extensibility](docs/MULTIUSER_AND_LLM.md)
- [Archive audit and legacy-module inventory](docs/ARCHIVE_AUDIT.md)
- [Dependency and runtime notes](docs/DEPENDENCIES.md)
- [Adding applications](apps/README.md)

---

## Development priorities

The next engineering priorities include:

- Validate the complete desktop shell and browser embedding on the target Windows environment.
- Implement an actual EYE multi-feed/stream lifecycle.
- Improve child-process tracking and coordinated shutdown.
- Add vault crash recovery and stale-session handling before treating the vault as dependable user storage.
- Harden app registration with a versioned integration and permission model.
- Continue reviewing preserved legacy utilities before exposing them through the shell.
- Expand automated tests and add platform-level integration testing.

---

## License

DILARA is distributed under the [MIT License](LICENSE).
