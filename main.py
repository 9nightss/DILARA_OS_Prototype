from __future__ import annotations
import json
import math
import queue
import threading
import os
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox, ttk, filedialog, colorchooser, simpledialog
from pathlib import Path

from services.activity_log import ActivityLogger, ActivityLogError
from services.kod8_adapter import Kod8Adapter
from services.auth import UserStore, AuthError
from services.vault_manager import VaultManager, VaultError
from services.app_registry import AppRegistry
from services.app_folders import AppFolderStore, AppFolderError, classify_path
from services.offline_assistant import respond as offline_respond
from browser.browser_adapter import BrowserAdapter

APP_DIR = Path(__file__).resolve().parent


def _resolve_data_root() -> Path:
    """Where vaults, runtime workspaces, accounts and logs live (outside the repo and OneDrive).
    Override with the DILARA_DATA_ROOT environment variable."""
    override = os.environ.get("DILARA_DATA_ROOT")
    if override:
        return Path(override).expanduser()
    if sys.platform == "win32" and Path("D:/").exists():
        return Path("D:/DILARA")
    print("[DILARA] D:\\ not found; falling back to the application folder.", file=sys.stderr)
    return APP_DIR


DATA_ROOT = _resolve_data_root()
CONFIG_DIR = DATA_ROOT / "config"
STATE_FILE = CONFIG_DIR / "desktop_state.json"
USER_STORE_FILE = CONFIG_DIR / "users.json"


BG = "#0C0C0C"
PANEL = "#12282D"
PANEL_2 = "#183238"
BORDER = "#3A4649"
TEXT = "#CEE2D9"
MUTED = "#7F9296"
ACCENT = "#58B2C3"
ACCENT_2 = "#A7C7C4"
WARN = "#D6A56F"
HEADER = "#10191B"
SIDEBAR = "#0E1719"


def _format_file_size(size: int) -> str:
    units = ("B", "KB", "MB", "GB", "TB")
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{int(value)} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024

MODULES = [
    ("DSPACE LIST", "Network atlas", "Country-based resource and site directory."),
    ("FTP LIST", "FTP / remote resources", "Country-based FTP and remote-resource directory."),
    ("THE EYE", "Camera matrix", "Camera registry and multi-feed workspace."),
    ("D-ARCADE", "Game library", "Chess, Lightcycle, Tetris, Maze and Tic-tac-toe."),
    ("D-LLM", "Language model", "Local/custom assistant and model services."),
    ("BROWSER", "DILARA Browser", "Custom Chromium-based browser with a dedicated local profile."),
    ("D-TERMINAL", "PowerShell console", "Standard and administrator PowerShell instances; elevation always requires a UAC prompt."),
    ("FILES", "Virtual file system", "Per-user directory tree stored in an encrypted single-file vault."),
    ("NOTEPAD", "Text editor", "A lightweight editor for notes and text files."),
    ("STACK", "Stacked workspace", "Combine compatible modules in a tabbed class workspace."),
    ("KOD8", "Cryptographic workspace", "Preserved CL1–CL8 cryptographic workspace and .kod8 tooling."),
]

# DSPACE, FTP and THE EYE are native resource directories, not batch-launched applications.
RESOURCE_KEYS = {"DSPACE LIST", "FTP LIST", "THE EYE"}
MODULE_DISPLAY_NAMES = {"DSPACE LIST": "DSPACE", "FTP LIST": "FTP"}

# Container classes: modules that hold an editable list of side-app buttons ("app folders").
# The lists are stored per user inside the vault. These defaults are added once, on first use,
# and are removable and reorderable afterwards like any other entry.
CONTAINER_KEYS = ("D-ARCADE", "D-LLM")
_ARC = "legacy_modules/D-ARCADE CLASS"
FOLDER_SEEDS = {
    "D-ARCADE": [
        ("Chess 1", "python", f"{_ARC}/D-ARCADE-CHESS-main/chess_gui.py", "pillow"),
        ("Chess 2", "python", f"{_ARC}/D-ARCADE-CHESS-main/chess_gui_v2.py", "pillow"),
        ("Tetris", "python", f"{_ARC}/D-ARCADE-TETRIS-main/D-ARCADE-TETRIS.py", "pygame"),
        ("Lightcycle", "python", f"{_ARC}/D-ARCADE-Trolightcycle-main/D-ARCADE-Tron-Lightcycle.py", "pygame"),
        ("Maze 1", "python", f"{_ARC}/D-ARCADE-MAZE-DEMO/D-ARCADE_MAZEGPT.py", "tkinter / source-dependent"),
        ("Maze 2", "python", f"{_ARC}/D-ARCADE-MAZE-DEMO/D-ARCADE_MAZEGEM\u0130N\u0130.py", "tkinter / source-dependent"),
        ("Maze 3", "python", f"{_ARC}/D-ARCADE-MAZE-DEMO/D-ARCADE_MAZEGEM\u0130N\u01302.py", "tkinter / source-dependent"),
        ("Tic-tac-toe 1", "python", f"{_ARC}/magenta-tictactoe-main/magenta-tic-tac-toe.py", "console"),
        ("Tic-tac-toe 2", "python", f"{_ARC}/magenta-tictactoe-main/tic_tac_toe_v2.py", "console"),
    ],
    "D-LLM": [],
}
# Ready-made sidebar folders, created once per user (name, title, module keys). They are ordinary
# folders afterwards: rename, reorder or delete them, and the modules return to the main list.
DEFAULT_SIDEBAR_FOLDERS = [
    ("sidebar-core-v2", "CORE", ("DSPACE LIST", "FTP LIST", "THE EYE", "D-ARCADE")),
]
FOLDER_KIND_LABEL = {"python": "Python app", "batch": "Batch launcher", "exe": "Program", "url": "Web link",
                     "folder": "Folder", "module": "DILARA module", "registry": "Added app"}

class DesktopWindow:
    def __init__(self, app: "DilaraApp", module: tuple[str, str, str], x: int, y: int, w: int = 560, h: int = 360, stack_keys=None, restoring=False):
        self.app, self.module = app, module
        self.key, self.subtitle, self.description = module
        self.x, self.y, self.w, self.h = x, y, w, h
        self.stack_keys = list(stack_keys or [])
        self.restoring = restoring
        self.maximized = False
        self.restore_geometry = (x, y, w, h)
        self.minimized = False
        self.frame = tk.Frame(app.desktop, bg=PANEL, highlightbackground=BORDER, highlightthickness=1)
        self.titlebar = tk.Frame(self.frame, bg=PANEL_2, height=36)
        self.titlebar.pack(fill="x")
        self.titlebar.pack_propagate(False)
        tk.Label(self.titlebar, text="  ◈", bg=PANEL_2, fg=ACCENT, font=("Segoe UI", 11, "bold")).pack(side="left")
        display_name = MODULE_DISPLAY_NAMES.get(self.key, self.key)
        self.title_label = tk.Label(self.titlebar, text=f" {display_name}  /  {self.subtitle}", bg=PANEL_2, fg=TEXT, font=("Segoe UI Semibold", 9))
        self.title_label.pack(side="left", fill="y")
        controls = tk.Frame(self.titlebar, bg=PANEL_2)
        controls.pack(side="right", padx=5)
        self._control(controls, "—", self.minimize, MUTED).pack(side="left", padx=2)
        self._control(controls, "□", self.toggle_maximize, ACCENT).pack(side="left", padx=2)
        self._control(controls, "×", self.close, "#ff7585").pack(side="left", padx=2)
        self.body = tk.Frame(self.frame, bg=PANEL, padx=20, pady=18)
        self.body.pack(fill="both", expand=True)
        self._build_content()
        self.grip = tk.Label(self.frame, text="◢", bg=PANEL, fg=MUTED, cursor="size_nw_se")
        self.grip.place(relx=1, rely=1, anchor="se")
        self.grip.bind("<ButtonPress-1>", self._resize_start)
        self.grip.bind("<B1-Motion>", self._resize_motion)
        for widget in (self.titlebar, self.title_label):
            widget.bind("<ButtonPress-1>", self._drag_start)
            widget.bind("<B1-Motion>", self._drag_motion)
            widget.bind("<Double-Button-1>", lambda _e: self.toggle_maximize())
        self.frame.bind("<Button-1>", lambda _e: self.focus(), add="+")
        self.frame.bind("<Configure>", lambda _e: self.app.refresh_taskbar(), add="+")
        self.frame.place(x=x, y=y, width=w, height=h)
        self.focus()

    def _control(self, parent, label, command, color):
        return tk.Button(parent, text=label, command=command, bg=PANEL_2, fg=color, activebackground=BORDER,
                         activeforeground=TEXT, relief="flat", bd=0, width=3, font=("Segoe UI", 10), cursor="hand2")

    def _build_content(self):
        if self.key == "STACK":
            self.app.build_stacked_workspace(self)
            return
        if self.key in RESOURCE_KEYS | {"D-ARCADE", "D-LLM", "D-TERMINAL", "BROWSER", "FILES", "NOTEPAD"}:
            self.app.build_workspace(self)
            return
        tk.Label(self.body, text=self.key, bg=PANEL, fg=ACCENT, font=("Segoe UI", 22, "bold")).pack(anchor="w")
        tk.Label(self.body, text=self.subtitle.upper(), bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(1, 13))
        tk.Label(self.body, text=self.description, bg=PANEL, fg=TEXT, font=("Segoe UI", 11), wraplength=480, justify="left").pack(anchor="w")
        tk.Frame(self.body, bg=BORDER, height=1).pack(fill="x", pady=17)
        tk.Label(self.body, text="INTEGRATION STATUS", bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w")
        status = "Status:Online"
        tk.Label(self.body, text=status, bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=480, justify="left").pack(anchor="w")
        tk.Button(self.body, text="Launch the App", command=self.app.launch_kod8_side_app,
                  bg=ACCENT, fg="#071014", activebackground="#7ce7dc", relief="flat",
                  padx=14, pady=8, font=("Segoe UI Semibold", 9), cursor="hand2").pack(anchor="w", pady=(16, 0))
        tk.Label(self.body, text="All activities will be encrypted by kod8 on backend",
                 bg=PANEL, fg=WARN, font=("Segoe UI", 9), wraplength=480, justify="left").pack(anchor="w", pady=(10, 0))

    def _drag_start(self, event):
        self.focus()
        if self.maximized: return
        self._drag_offset = (event.x_root - self.x, event.y_root - self.y)

    def _drag_motion(self, event):
        if self.maximized or not hasattr(self, "_drag_offset"): return
        self.x = max(0, event.x_root - self._drag_offset[0])
        self.y = max(0, event.y_root - self._drag_offset[1])
        self.frame.place_configure(x=self.x, y=self.y)

    def _resize_start(self, event):
        self.focus()
        self._resize_origin = (event.x_root, event.y_root, self.w, self.h)

    def _resize_motion(self, event):
        if self.maximized or not hasattr(self, "_resize_origin"): return
        sx, sy, sw, sh = self._resize_origin
        self.w = max(340, sw + event.x_root - sx)
        self.h = max(220, sh + event.y_root - sy)
        self.frame.place_configure(width=self.w, height=self.h)

    def focus(self):
        if self.minimized: return
        self.frame.lift()
        self.app.active = self
        self.app.refresh_taskbar()

    def minimize(self):
        self.minimized = True
        self.frame.place_forget()
        if self.app.active is self: self.app.active = None
        self.app.refresh_taskbar()

    def restore(self):
        if self.minimized:
            self.minimized = False
            self.frame.place(x=self.x, y=self.y, width=self.w, height=self.h)
        self.focus()

    def toggle_maximize(self):
        if self.minimized: self.restore()
        if not self.maximized:
            self.restore_geometry = (self.x, self.y, self.w, self.h)
            self.maximized = True
            self.x, self.y = 12, 12
            self.w = max(360, self.app.desktop.winfo_width() - 24)
            self.h = max(240, self.app.desktop.winfo_height() - 24)
        else:
            self.maximized = False
            self.x, self.y, self.w, self.h = self.restore_geometry
        self.frame.place(x=self.x, y=self.y, width=self.w, height=self.h)
        self.focus()

    def confirm_unsaved(self):
        """Offer to save unsaved Notepad text in this window and its stacked tabs. False = cancelled."""
        for target in [self, *getattr(self, "_stack_proxies", [])]:
            hook = getattr(target, "_maybe_save", None)
            if hook:
                if self.minimized:
                    self.restore()
                if not hook():
                    return False
        return True

    def close(self):
        if not self.confirm_unsaved():
            return
        try:
            self.app._dispose_window(self)
        except Exception as exc:        # cleanup trouble must never keep the window on screen
            print(f"[DILARA close] {exc}", file=sys.stderr)
        self.app._record_activity("module_closed", self.key)
        self.frame.destroy()
        self.app.windows.pop(self.key, None)
        if self.app.active is self: self.app.active = None
        self.app.refresh_taskbar()


class DilaraApp:
    def __init__(self, root: tk.Tk, user: dict, vault: VaultManager):
        self.root = root
        self.user = user
        self.vault = vault
        if not self.vault.is_open or self.vault.root is None:
            raise VaultError("Cannot start the desktop without an unlocked user vault.")
        # User-owned state lives inside the unlocked root so it is sealed with the vault.
        self.user_dir = self.vault.root / "Applications" / "DILARA"
        self.user_dir.mkdir(parents=True, exist_ok=True)
        self.state_file = self.user_dir / "desktop_state.json"
        self.app_registry = AppRegistry(self.vault.root / "Applications" / "Registry")
        # Browser data is separated by DILARA application user; URLs are never activity-logged.
        self.browser_adapter = BrowserAdapter(self.vault.root / "Applications" / "Browser")
        self.root.title("DILARA // Desktop Environment")
        self.root.geometry("1440x900")
        self.root.minsize(980, 620)
        self.root.configure(bg=BG)
        self.windows: dict[str, DesktopWindow] = {}
        self.active: DesktopWindow | None = None
        self.wallpaper_color = BG
        self.wallpaper_path = None
        self._wallpaper_pil = None
        self._wallpaper_frames = []
        self._wallpaper_frame_index = 0
        self._wallpaper_after_id = None
        self.terminal_sessions = {}
        self._terminal_owner = {}
        self.browser_owner = None
        self._embedded_browser_hwnd = None
        self._embedded_browser_host = None
        self.activity_logger = ActivityLogger(DATA_ROOT / "data" / "activity.kod8log", Kod8Adapter())
        self._record_activity("session_started", "SYSTEM")
        self._load_state()
        self._build_shell()
        self.root.protocol("WM_DELETE_WINDOW", self.shutdown)
        self.root.after(250, self._restore_layout)

    def _build_shell(self):
        header = tk.Frame(self.root, bg=HEADER, height=54)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(header, text="DILARA", bg="#0c131c", fg=TEXT, font=("Segoe UI", 17, "bold")).pack(side="left", padx=(20, 8))
        tk.Label(header, text="DESKTOP ENVIRONMENT  /  5.0", bg="#0c131c", fg=ACCENT, font=("Consolas", 9)).pack(side="left", pady=(5, 0))
        tk.Label(header, text=f"USER  {self.user['username'].upper()}  /  {self.user['role'].upper()}", bg="#0c131c", fg=MUTED, font=("Consolas", 8)).pack(side="left", padx=20, pady=(5, 0))
        self.clock = tk.Label(header, text="LOCAL SESSION", bg="#0c131c", fg=MUTED, font=("Consolas", 9))
        self.clock.pack(side="right", padx=20)
        self.root.after(1000, self._tick_clock)
        main = tk.Frame(self.root, bg=BG)
        main.pack(fill="both", expand=True)
        self.sidebar = tk.Frame(main, bg=SIDEBAR, width=205)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        tk.Label(self.sidebar, text="WORKSPACES", bg="#0d141d", fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=16, pady=(20, 10))
        session = tk.Frame(self.sidebar, bg="#0d141d")
        session.pack(side="bottom", fill="x")
        tk.Frame(session, bg=BORDER, height=1).pack(fill="x", padx=14, pady=(10, 12))
        tk.Label(session, text="SESSION", bg="#0d141d", fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=16, pady=(0, 6))
        for label, command, color in (("\u25a7  Wallpaper", self.open_wallpaper_menu, ACCENT_2),
                                      ("\u25a4  Stack workspace", self.open_stacked_workspace, ACCENT),
                                      ("\u25a3  Save layout", self.save_state, ACCENT),
                                      ("\u24d8  About / status", self.about, TEXT),
                                      ("\u21e5  Sign out", self.sign_out, TEXT)):
            tk.Button(session, text=label, command=command, bg="#0d141d", fg=color, activebackground=PANEL_2,
                      relief="flat", anchor="w", padx=16, pady=6, font=("Segoe UI", 9)).pack(fill="x", padx=6)
        tree_holder = tk.Frame(self.sidebar, bg="#0d141d")
        tree_holder.pack(fill="both", expand=True)
        tree_canvas = tk.Canvas(tree_holder, bg="#0d141d", highlightthickness=0, width=170)
        tree_bar = ttk.Scrollbar(tree_holder, orient="vertical", command=tree_canvas.yview)
        self.sidebar_inner = tk.Frame(tree_canvas, bg="#0d141d")
        self.sidebar_inner.bind("<Configure>", lambda _e: tree_canvas.configure(scrollregion=tree_canvas.bbox("all")))
        tree_window = tree_canvas.create_window((0, 0), window=self.sidebar_inner, anchor="nw")
        tree_canvas.bind("<Configure>", lambda e: tree_canvas.itemconfigure(tree_window, width=e.width))
        tree_canvas.configure(yscrollcommand=tree_bar.set)
        tree_canvas.pack(side="left", fill="both", expand=True)
        tree_bar.pack(side="right", fill="y")
        self._sidebar_canvas = tree_canvas
        self._render_sidebar_tree()
        self.workspace = tk.Frame(main, bg=BG)
        self.workspace.pack(side="left", fill="both", expand=True)
        self.desktop = tk.Frame(self.workspace, bg=BG)
        self.desktop.pack(fill="both", expand=True)
        self.desktop.bind("<Configure>", self._desktop_resize)
        self._create_wallpaper_surface()
        self._apply_saved_wallpaper()
        self._build_hub_overview()
        self.taskbar = tk.Frame(self.workspace, bg="#0c131c", height=43)
        self.taskbar.pack(fill="x", side="bottom")
        self.taskbar.pack_propagate(False)
        tk.Label(self.taskbar, text="  D  ", bg="#0c131c", fg=ACCENT, font=("Segoe UI", 12, "bold")).pack(side="left")
        self.task_buttons = tk.Frame(self.taskbar, bg="#0c131c")
        self.task_buttons.pack(side="left", fill="y")
        tk.Label(self.taskbar, text="LOCAL-FIRST  •  NO AUTO-ELEVATION", bg="#0c131c", fg=MUTED, font=("Consolas", 8)).pack(side="right", padx=15)


    def _open_resource_url(self, url, key):
        """Open a saved directory entry without changing its stored URL."""
        if key == "THE EYE" and url.lower().startswith(("rtsp://", "rtmp://")) and sys.platform == "win32":
            try:
                subprocess.Popen(["cmd", "/c", "start", "", url], shell=False)
            except OSError as exc:
                messagebox.showerror(key, str(exc), parent=self.root)
                return
            self._record_activity("camera_stream_opened", key)
            return
        import webbrowser
        webbrowser.open(url)
        self._record_activity("resource_opened", key)

    def _refresh_hub_overview(self):
        frame = self.__dict__.get("hub_overview")
        if frame is not None and frame.winfo_exists():
            frame.destroy()
        self._build_hub_overview()
        for window in self.windows.values():
            if not window.minimized:
                window.frame.lift()

    def _build_hub_overview(self):
        """Atlas-inspired hub: radial module selector, contextual detail rail and command strip."""
        frame = tk.Frame(self.desktop, bg=BG)
        frame.place(relx=0.025, rely=0.035, relwidth=0.95, relheight=0.93)
        self.hub_overview = frame

        header = tk.Frame(frame, bg=BG)
        header.pack(fill="x", pady=(3, 12))
        tk.Label(header, text="DILARA", bg=BG, fg=TEXT,
                 font=("Segoe UI Semibold", 22)).pack(side="left")
        tk.Label(header, text="  /  DESKTOP ENVIRONMENT 5.0", bg=BG, fg=ACCENT,
                 font=("Consolas", 9)).pack(side="left", pady=(8, 0))
        tk.Label(header, text="LOCAL SESSION  •  NO AUTO-ELEVATION", bg=BG, fg=MUTED,
                 font=("Consolas", 8)).pack(side="right", pady=(8, 0))

        body = tk.Frame(frame, bg=BG)
        body.pack(fill="both", expand=True)
        selector_panel = tk.Frame(body, bg=BG)
        selector_panel.pack(side="left", fill="both", expand=True)
        tk.Label(selector_panel, text="MODULE ATLAS", bg=BG, fg=MUTED,
                 font=("Consolas", 8, "bold")).pack(anchor="w", pady=(0, 5))
        self.hub_canvas = tk.Canvas(selector_panel, bg=BG, highlightthickness=0, bd=0)
        self.hub_canvas.pack(fill="both", expand=True)
        self.hub_canvas.bind("<Configure>", lambda _e: self._draw_hub_selector())

        detail = tk.Frame(body, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, width=285)
        detail.pack(side="right", fill="y", padx=(12, 0))
        detail.pack_propagate(False)
        tk.Label(detail, text="SELECTED WORKSPACE", bg=PANEL, fg=MUTED,
                 font=("Consolas", 8, "bold")).pack(anchor="w", padx=17, pady=(18, 10))
        self.hub_detail_name = tk.Label(detail, text="CORE", bg=PANEL, fg=ACCENT,
                                        font=("Segoe UI Semibold", 21), wraplength=245, justify="left")
        self.hub_detail_name.pack(anchor="w", padx=17)
        self.hub_detail_subtitle = tk.Label(detail, text="DESKTOP ENVIRONMENT", bg=PANEL, fg=MUTED,
                                            font=("Consolas", 8), wraplength=245, justify="left")
        self.hub_detail_subtitle.pack(anchor="w", padx=17, pady=(4, 14))
        tk.Frame(detail, bg=BORDER, height=1).pack(fill="x", padx=17, pady=(0, 14))
        self.hub_detail_description = tk.Label(detail, text="Choose a module from the atlas to inspect its workspace.",
                                               bg=PANEL, fg=TEXT, font=("Segoe UI", 10),
                                               wraplength=245, justify="left", anchor="nw")
        self.hub_detail_description.pack(fill="both", expand=True, padx=17)
        self.hub_open_button = tk.Button(detail, text="OPEN WORKSPACE  ↗",
                                          command=lambda: self.open_module(getattr(self, "_hub_selected", "DSPACE LIST")),
                                          bg=ACCENT, fg="#071014", activebackground="#83CAD4",
                                          relief="flat", bd=0, padx=12, pady=10,
                                          font=("Consolas", 8, "bold"), cursor="hand2")
        self.hub_open_button.pack(fill="x", padx=17, pady=17)

        resources = tk.Frame(frame, bg=BG)
        resources.pack(fill="x", pady=(10, 8))
        self._hub_resource_labels = {}
        for key, title, filename in (
            ("DSPACE LIST", "DSPACE", "dspace_resources.json"),
            ("FTP LIST", "FTP", "ftp_resources.json"),
            ("THE EYE", "THE EYE", "cameras.json"),
        ):
            card = tk.Frame(resources, bg=PANEL, highlightbackground=BORDER, highlightthickness=1, padx=10, pady=7)
            card.pack(side="left", fill="x", expand=True, padx=(0, 7))
            tk.Label(card, text=title, bg=PANEL, fg=ACCENT, font=("Consolas", 8, "bold")).pack(anchor="w")
            count = self._hub_resource_count(filename)
            label = tk.Label(card, text=f"{count:02d} REGISTERED  /  OPEN DIRECTORY ↗",
                             bg=PANEL, fg=MUTED, font=("Consolas", 7), cursor="hand2")
            label.pack(anchor="w", pady=(3, 0))
            label.bind("<Button-1>", lambda _e, k=key: self.open_module(k))
            self._hub_resource_labels[key] = (label, filename)

        command = tk.Frame(frame, bg=HEADER, highlightbackground=BORDER, highlightthickness=1)
        command.pack(fill="x")
        tk.Label(command, text="dilara >", bg=HEADER, fg=ACCENT,
                 font=("Consolas", 9, "bold")).pack(side="left", padx=(12, 5), pady=8)
        self.hub_command_var = tk.StringVar()
        command_entry = tk.Entry(command, textvariable=self.hub_command_var, bg=HEADER, fg=TEXT,
                                 insertbackground=ACCENT, relief="flat", bd=0,
                                 font=("Consolas", 9))
        command_entry.pack(side="left", fill="x", expand=True, pady=8)
        command_entry.bind("<Return>", self._hub_command)
        tk.Label(command, text="ENTER  /  OPEN MODULE", bg=HEADER, fg=MUTED,
                 font=("Consolas", 7)).pack(side="right", padx=12)
        self._select_hub_module("DSPACE LIST")

    @staticmethod
    def _hub_resource_count(filename):
        try:
            path = self.user_dir / "resources" / filename
            data = json.loads(path.read_text(encoding="utf-8"))
            return len(data) if isinstance(data, list) else 0
        except (OSError, json.JSONDecodeError):
            return 0

    def _select_hub_module(self, key):
        module = next((m for m in MODULES if m[0] == key), None)
        if module is None:
            return
        self._hub_selected = key
        if hasattr(self, "hub_detail_name") and self.hub_detail_name.winfo_exists():
            self.hub_detail_name.configure(text=MODULE_DISPLAY_NAMES.get(key, key))
            self.hub_detail_subtitle.configure(text=module[1].upper())
            self.hub_detail_description.configure(text=module[2])
            self.hub_open_button.configure(command=lambda k=key: self.open_module(k))
        self._draw_hub_selector()

    def _draw_hub_selector(self):
        canvas = self.__dict__.get("hub_canvas")
        if canvas is None or not canvas.winfo_exists():
            return
        canvas.delete("all")
        width, height = max(420, canvas.winfo_width()), max(340, canvas.winfo_height())
        cx, cy = width * 0.48, height * 0.49
        radius = min(width * 0.34, height * 0.36, 220)
        for factor, color, line in ((1.0, BORDER, 1), (0.76, "#28383B", 1), (0.48, "#24383B", 1)):
            r = radius * factor
            canvas.create_oval(cx-r, cy-r, cx+r, cy+r, outline=color, width=line)
        canvas.create_oval(cx-49, cy-49, cx+49, cy+49, fill=PANEL, outline=ACCENT, width=2)
        canvas.create_text(cx, cy-7, text="DILARA", fill=TEXT, font=("Segoe UI Semibold", 12))
        canvas.create_text(cx, cy+13, text="CORE HUB", fill=MUTED, font=("Consolas", 7))
        modules = [m for m in MODULES if m[0] not in {"STACK", "FILES"}]
        for index, module in enumerate(modules):
            angle = (-math.pi / 2) + (2 * math.pi * index / len(modules))
            x, y = cx + math.cos(angle) * radius, cy + math.sin(angle) * radius
            key = module[0]
            selected = key == getattr(self, "_hub_selected", None)
            node_r = 34 if selected else 29
            color = ACCENT if selected else BORDER
            fill = "#18363C" if selected else PANEL
            canvas.create_oval(x-node_r, y-node_r, x+node_r, y+node_r,
                               fill=fill, outline=color, width=2 if selected else 1,
                               tags=(f"module:{key}",))
            label = MODULE_DISPLAY_NAMES.get(key, key)
            canvas.create_text(x, y, text=label, fill=TEXT if selected else MUTED,
                               font=("Consolas", 7 if len(label) > 9 else 8, "bold" if selected else "normal"),
                               width=76, tags=(f"module:{key}",))
            canvas.tag_bind(f"module:{key}", "<Button-1>",
                            lambda _e, k=key: self._select_hub_module(k))
        canvas.create_text(12, height-12, text="SELECT A NODE  •  RIGHT-CLICK SIDEBAR ITEMS FOR ACTIONS",
                           anchor="sw", fill=MUTED, font=("Consolas", 7))

    def _hub_command(self, _event=None):
        raw = self.hub_command_var.get().strip()
        self.hub_command_var.set("")
        parts = raw.split()
        if not parts:
            return "break"
        if parts[0].lower() not in {"open", "launch"} or len(parts) < 2:
            messagebox.showinfo("DILARA command", "Use: open <module name>", parent=self.root)
            return "break"
        requested = " ".join(parts[1:]).casefold()
        module = next((m for m in MODULES if m[0].casefold() == requested
                       or MODULE_DISPLAY_NAMES.get(m[0], m[0]).casefold() == requested), None)
        if module is None:
            messagebox.showwarning("DILARA command", f"Unknown workspace: {requested}", parent=self.root)
        else:
            self.open_module(module[0])
        return "break"

    def _refresh_hub_overview(self):
        frame = self.__dict__.get("hub_overview")
        if frame is not None and frame.winfo_exists():
            frame.destroy()
        self._build_hub_overview()
        for window in self.windows.values():
            if not window.minimized:
                window.frame.lift()

    def _create_wallpaper_surface(self):
        """Create a static blank-color desktop surface; animation is opt-in via a chosen GIF."""
        self.wallpaper_label = tk.Label(self.desktop, bg=self.wallpaper_color, bd=0, highlightthickness=0)
        self.wallpaper_label.place(relx=0, rely=0, relwidth=1, relheight=1)
        self.wallpaper_label.lower()
        self.desktop.bind("<Configure>", self._resize_wallpaper, add="+")

    def open_wallpaper_menu(self):
        menu = tk.Menu(self.root, tearoff=False, bg=PANEL_2, fg=TEXT, activebackground=BORDER,
                       activeforeground=ACCENT)
        menu.add_command(label="Solid color…", command=self.choose_wallpaper_color)
        menu.add_command(label="Picture or GIF…", command=self.choose_wallpaper_image)
        menu.add_command(label="Reset to default", command=self.reset_wallpaper)
        try:
            menu.tk_popup(self.root.winfo_pointerx(), self.root.winfo_pointery())
        finally:
            menu.grab_release()

    def choose_wallpaper_color(self):
        chosen = colorchooser.askcolor(color=self.wallpaper_color, title="DILARA desktop color", parent=self.root)
        if chosen and chosen[1]:
            self.wallpaper_color = chosen[1]
            self.wallpaper_path = None
            self._stop_wallpaper_animation()
            self._render_wallpaper()
            self._persist_wallpaper()

    def choose_wallpaper_image(self):
        path = filedialog.askopenfilename(parent=self.root, title="Choose desktop wallpaper",
            filetypes=[("Pictures and GIFs", "*.png *.gif *.jpg *.jpeg *.bmp *.webp"), ("All files", "*.*")])
        if not path:
            return
        try:
            self.wallpaper_path = str(Path(path).resolve())
            self._render_wallpaper()
            self._persist_wallpaper()
        except Exception as exc:
            self.wallpaper_path = None
            self._stop_wallpaper_animation()
            messagebox.showerror("Wallpaper", f"Could not load this image. For JPEG/WebP, install Pillow.\n\n{exc}", parent=self.root)
            self._render_wallpaper()

    def reset_wallpaper(self):
        self.wallpaper_color = BG
        self.wallpaper_path = None
        self._stop_wallpaper_animation()
        self._render_wallpaper()
        self._persist_wallpaper()

    def _persist_wallpaper(self):
        self.saved_state["wallpaper"] = {"color": self.wallpaper_color, "path": self.wallpaper_path}
        self._write_state_silently()

    def _apply_saved_wallpaper(self):
        wallpaper = self.saved_state.get("wallpaper", {}) if isinstance(self.saved_state, dict) else {}
        if isinstance(wallpaper, dict):
            self.wallpaper_color = wallpaper.get("color") or BG
            candidate = wallpaper.get("path")
            self.wallpaper_path = candidate if candidate and Path(candidate).is_file() else None
        self._render_wallpaper()

    def _stop_wallpaper_animation(self):
        if self._wallpaper_after_id is not None:
            try: self.root.after_cancel(self._wallpaper_after_id)
            except tk.TclError: pass
            self._wallpaper_after_id = None
        self._wallpaper_frames = []
        self._wallpaper_frame_index = 0
        self._wallpaper_pil = None

    def _resize_wallpaper(self, _event=None):
        if self.wallpaper_path and self._wallpaper_pil:
            if self._wallpaper_after_id is not None:
                try: self.root.after_cancel(self._wallpaper_after_id)
                except tk.TclError: pass
                self._wallpaper_after_id = None
            self._show_wallpaper_frame(self._wallpaper_frame_index)

    def _render_wallpaper(self, keep_animation=False):
        if not hasattr(self, "wallpaper_label") or not self.wallpaper_label.winfo_exists():
            return
        if not keep_animation:
            self._stop_wallpaper_animation()
        self.wallpaper_label.configure(bg=self.wallpaper_color, image="")
        self.wallpaper_label.image = None
        if not self.wallpaper_path:
            self.wallpaper_label.lower()
            return
        path = Path(self.wallpaper_path)
        try:
            from PIL import Image, ImageSequence, ImageTk
            image = Image.open(path)
            frames = [frame.copy().convert("RGB") for frame in ImageSequence.Iterator(image)] if path.suffix.lower() == ".gif" else [image.convert("RGB")]
            self._wallpaper_pil = frames
            self._wallpaper_frames = frames if len(frames) > 1 else []
            self._show_wallpaper_frame(0)
        except ImportError:
            # Tk can render GIF/PNG without Pillow; JPEG/WebP need Pillow.
            if path.suffix.lower() not in {".gif", ".png", ".ppm", ".pgm"}:
                raise RuntimeError("Pillow is required for this image format. Install it with: py -m pip install Pillow")
            photo = tk.PhotoImage(file=str(path))
            self.wallpaper_label.configure(image=photo)
            self.wallpaper_label.image = photo
            self.wallpaper_label.lower()
        except Exception:
            raise

    def _show_wallpaper_frame(self, index):
        if not self._wallpaper_pil:
            return
        try:
            from PIL import Image, ImageTk
            frame = self._wallpaper_pil[index % len(self._wallpaper_pil)]
            w, h = max(1, self.desktop.winfo_width()), max(1, self.desktop.winfo_height())
            # Fill the desktop while preserving aspect ratio, then crop center.
            scale = max(w / frame.width, h / frame.height)
            resized = frame.resize((max(1, int(frame.width * scale)), max(1, int(frame.height * scale))), Image.Resampling.LANCZOS)
            left, top = (resized.width - w) // 2, (resized.height - h) // 2
            resized = resized.crop((left, top, left + w, top + h))
            photo = ImageTk.PhotoImage(resized)
            self.wallpaper_label.configure(image=photo)
            self.wallpaper_label.image = photo
            self.wallpaper_label.lower()
            self._wallpaper_frame_index = index % len(self._wallpaper_pil)
            if self._wallpaper_frames and self.root.winfo_exists():
                duration = 100
                try:
                    from PIL import Image
                    duration = max(40, int(self._wallpaper_pil[index % len(self._wallpaper_pil)].info.get("duration", 100)))
                except Exception: pass
                self._wallpaper_after_id = self.root.after(duration, lambda: self._show_wallpaper_frame(index + 1))
        except tk.TclError:
            return

    def _desktop_resize(self, _event=None):
        for win in self.windows.values():
            if win.maximized and not win.minimized:
                win.w = max(360, self.desktop.winfo_width()-24)
                win.h = max(240, self.desktop.winfo_height()-24)
                win.frame.place_configure(width=win.w, height=win.h)

    def open_module(self, key: str, restoring=False):
        module = next(m for m in MODULES if m[0] == key)
        if key in self.windows:
            self.windows[key].restore()
            return
        count = len(self.windows)
        x = 50 + (count * 34) % max(100, self.desktop.winfo_width() - 650)
        y = 35 + (count * 28) % max(80, self.desktop.winfo_height() - 430)
        default_w, default_h = (650, 700) if key == "D-LLM" else (760, 520) if key in {"D-TERMINAL", "NOTEPAD", "STACK"} else (560, 480) if key == "D-ARCADE" else (560, 360)
        default_w = min(default_w, max(420, self.desktop.winfo_width() - 30))
        default_h = min(default_h, max(300, self.desktop.winfo_height() - 30))
        self.windows[key] = DesktopWindow(self, module, x, y, default_w, default_h, restoring=restoring)
        self._record_activity("module_opened", key)
        self.refresh_taskbar()

    def _record_activity(self, event: str, module: str):
        try:
            self.activity_logger.record(event, module)
        except ActivityLogError as exc:
            # Never fall back to plaintext activity logging. Keep the shell usable.
            print(f"[DILARA activity log] {exc}", file=sys.stderr)

    def build_workspace(self, win: DesktopWindow):
        """Build functional first-pass workspaces while keeping the shell window manager shared."""
        key = win.key
        body = win.body
        tk.Label(body, text=MODULE_DISPLAY_NAMES.get(key, key), bg=PANEL, fg=ACCENT, font=("Segoe UI", 22, "bold")).pack(anchor="w")
        tk.Label(body, text=win.subtitle.upper(), bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(1, 10))
        if key in RESOURCE_KEYS:
            self._build_resource_workspace(win)
        elif key == "D-ARCADE":
            self._build_arcade_workspace(win)
        elif key == "D-LLM":
            self._build_llm_workspace(win)
        elif key == "D-TERMINAL":
            self._build_terminal_workspace(win)
        elif key == "BROWSER":
            self._build_browser_workspace(win)
        elif key == "FILES":
            self._build_files_workspace(win)
        elif key == "NOTEPAD":
            self._build_notepad_workspace(win)
        elif key == "KOD8":
            self._build_kod8_workspace(win)

    def _build_browser_workspace(self, win):
        body = win.body
        tk.Label(body, text="DILARA BROWSER // EMBEDDED WEB WORKSPACE", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(body, text="The Chromium-based PyQt browser is hosted inside this DILARA workspace on Windows. D-LLM and D-ARCADE remain separate class applications.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=650, justify="left").pack(anchor="w", pady=(4, 8))
        status = tk.Label(body, text="STATUS  •  Preparing embedded browser…", bg=PANEL, fg=MUTED,
                          font=("Consolas", 8), anchor="w")
        status.pack(fill="x", pady=(0, 6))
        host = tk.Frame(body, bg="#080D0F", highlightbackground=BORDER, highlightthickness=1)
        host.pack(fill="both", expand=True)
        host.bind("<Configure>", lambda _e: self._resize_embedded_browser(host), add="+")

        def launch():
            if self.browser_adapter.is_running():
                status.configure(text="STATUS  •  Reattaching existing browser window…", fg=WARN)
                self._embed_browser_window(host, self.browser_adapter.process, status, attempts=0)
                return
            try:
                process = self.browser_adapter.launch(None)
                self.browser_owner = getattr(win, "_stack_parent", win)
                status.configure(text="STATUS  •  Starting browser engine…", fg=WARN)
                self._record_activity("browser_launched", "BROWSER")
                if sys.platform == "win32":
                    self.root.after(180, lambda: self._embed_browser_window(host, process, status, attempts=0))
                else:
                    status.configure(text="STATUS  •  Browser launched as a separate process (native embedding requires Windows).", fg=WARN)
            except (OSError, FileNotFoundError, RuntimeError) as exc:
                status.configure(text=f"STATUS  •  Launch failed: {exc}", fg=WARN)
                messagebox.showerror("DILARA Browser", f"Could not launch the browser:\n{exc}", parent=win.frame)

        controls = tk.Frame(body, bg=PANEL); controls.pack(fill="x", pady=(0, 6))
        tk.Button(controls, text="Start / Reattach Browser", command=launch, bg=PANEL_2,
                  fg=ACCENT, activebackground=BORDER, relief="flat", padx=10, pady=5,
                  font=("Segoe UI Semibold", 9), cursor="hand2").pack(anchor="w")
        tk.Label(body, text="Downloads remain blocked and browser profile/history data stays separate per DILARA user. Closing this workspace closes its browser process.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 8), wraplength=650, justify="left").pack(anchor="w", pady=(6, 0))
        if not getattr(win, "restoring", False):
            self.root.after(250, launch)

    def _embed_browser_window(self, host, process, status, attempts=0):
        if not host.winfo_exists() or process is None or process.poll() is not None:
            if host.winfo_exists(): status.configure(text="STATUS  •  Browser process exited before embedding", fg=WARN)
            return
        if sys.platform != "win32":
            return
        try:
            import ctypes
            from ctypes import wintypes
            user32 = ctypes.windll.user32
            user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
            user32.SetParent.restype = wintypes.HWND
            user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
            user32.SetWindowLongW.restype = ctypes.c_long
            user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            user32.SetWindowPos.restype = wintypes.BOOL
            target = {"hwnd": None}
            enum_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def enum_callback(hwnd, _lparam):
                pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value == process.pid and user32.IsWindowVisible(hwnd) and user32.GetWindow(hwnd, 4) == 0:
                    target["hwnd"] = hwnd
                    return False
                return True
            user32.EnumWindows(enum_type(enum_callback), 0)
            hwnd = target["hwnd"]
            if not hwnd:
                if attempts < 60:
                    self.root.after(150, lambda: self._embed_browser_window(host, process, status, attempts + 1))
                else:
                    status.configure(text="STATUS  •  Browser opened but its native window could not be embedded", fg=WARN)
                return
            GWL_STYLE = -16
            WS_CHILD, WS_VISIBLE = 0x40000000, 0x10000000
            WS_POPUP, WS_CAPTION, WS_THICKFRAME = 0x80000000, 0x00C00000, 0x00040000
            WS_MINIMIZEBOX, WS_MAXIMIZEBOX, WS_SYSMENU = 0x00020000, 0x00010000, 0x00080000
            style = user32.GetWindowLongW(hwnd, GWL_STYLE)
            style = (style & ~(WS_POPUP | WS_CAPTION | WS_THICKFRAME | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_SYSMENU)) | WS_CHILD | WS_VISIBLE
            user32.SetParent(hwnd, host.winfo_id())
            user32.SetWindowLongW(hwnd, GWL_STYLE, style)
            self._embedded_browser_hwnd = hwnd
            self._embedded_browser_host = host
            self._resize_embedded_browser(host)
            status.configure(text="STATUS  •  Browser embedded and ready", fg=ACCENT)
        except Exception as exc:
            status.configure(text=f"STATUS  •  Native embedding failed: {exc}", fg=WARN)

    def _resize_embedded_browser(self, host):
        hwnd = getattr(self, "_embedded_browser_hwnd", None)
        if not hwnd or not host.winfo_exists() or sys.platform != "win32":
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            from ctypes import wintypes
            user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
            user32.SetWindowPos.restype = wintypes.BOOL
            user32.SetWindowPos(hwnd, 0, 0, 0, max(1, host.winfo_width()), max(1, host.winfo_height()),
                                0x0004 | 0x0010 | 0x0020)  # NOZORDER | NOACTIVATE | FRAMECHANGED
        except Exception:
            pass

    def _build_kod8_workspace(self, win):
        body = win.body
        tk.Label(body, text="KOD8 // CRYPTOGRAPHIC WORKSPACE", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(body, text="The original CL1–CL8 source and standalone UI are preserved. This tab is a launcher/status surface; the existing KOD8 UI remains a separate process.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=650, justify="left").pack(anchor="w", pady=(6, 12))
        tk.Button(body, text="Launch the App", command=self.launch_kod8_side_app,
                  bg=ACCENT, fg="#071014", relief="flat", padx=12, pady=7).pack(anchor="w")
        tk.Label(body, text="Security note: the current experimental transforms do not provide authenticated encryption or tamper detection.",
                 bg=PANEL, fg=WARN, font=("Segoe UI", 8), wraplength=650, justify="left").pack(anchor="w", pady=(10, 0))

    def _build_notepad_workspace(self, win):
        body = win.body
        top = tk.Frame(body, bg=PANEL); top.pack(fill="x")
        current = {"path": None, "dirty": False}
        path_label = tk.Label(top, text="Untitled.txt", bg=PANEL, fg=ACCENT, font=("Consolas", 9), anchor="w")
        path_label.pack(side="left", fill="x", expand=True)
        editor = tk.Text(body, bg="#070c12", fg=TEXT, insertbackground=TEXT, selectbackground="#24434a",
                         undo=True, wrap="word", relief="flat", font=("Consolas", 10), padx=10, pady=10)
        editor.pack(fill="both", expand=True, pady=(8, 0))

        def mark_dirty(_event=None):
            current["dirty"] = True
            name = Path(current["path"]).name if current["path"] else "Untitled.txt"
            path_label.configure(text=f"● {name}")
        editor.bind("<<Modified>>", lambda _e: (editor.edit_modified(False), mark_dirty()) if editor.edit_modified() else None)

        def maybe_save():
            if not current["dirty"]: return True
            answer = messagebox.askyesnocancel("Notepad", "Save changes before continuing?", parent=win.frame)
            if answer is None: return False
            if answer: return save_as_or_current()
            return True

        win._maybe_save = maybe_save   # lets the window's close button / sign-out ask about unsaved text

        def load_path(path):
            try: content = Path(path).read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                messagebox.showwarning("Notepad", "This file is not UTF-8 text.", parent=win.frame); return
            except OSError as exc:
                messagebox.showerror("Notepad", f"Could not open file: {exc}", parent=win.frame); return
            editor.delete("1.0", "end"); editor.insert("1.0", content)
            current["path"] = str(Path(path).resolve()); current["dirty"] = False
            path_label.configure(text=Path(path).name); editor.edit_modified(False)

        def new_file():
            if not maybe_save(): return
            editor.delete("1.0", "end"); current.update(path=None, dirty=False)
            path_label.configure(text="Untitled.txt"); editor.edit_modified(False)

        def open_file():
            if not maybe_save(): return
            path = filedialog.askopenfilename(parent=win.frame, title="Open text file", filetypes=[("Text files", "*.txt *.md *.log *.json *.py *.ps1 *.ini *.csv"), ("All files", "*.*")])
            if path: load_path(path)

        def save_as_or_current(force_dialog=False):
            path = current["path"]
            if force_dialog or not path:
                path = filedialog.asksaveasfilename(parent=win.frame, title="Save text file", defaultextension=".txt",
                    filetypes=[("Text files", "*.txt"), ("All files", "*.*")], initialfile=Path(path).name if path else "Untitled.txt")
                if not path: return False
            try:
                target = Path(path)
                target.parent.mkdir(parents=True, exist_ok=True)
                temp = target.with_name(target.name + ".tmp")
                temp.write_text(editor.get("1.0", "end-1c"), encoding="utf-8", newline="")
                os.replace(temp, target)
                current["path"] = str(target.resolve()); current["dirty"] = False
                path_label.configure(text=target.name); editor.edit_modified(False)
                return True
            except OSError as exc:
                messagebox.showerror("Notepad", f"Save failed: {exc}", parent=win.frame); return False

        for label, callback in (("New", new_file), ("Open…", open_file), ("Save", lambda: save_as_or_current()), ("Save as…", lambda: save_as_or_current(True))):
            tk.Button(top, text=label, command=callback, bg=PANEL_2, fg=TEXT, activebackground=BORDER,
                      relief="flat", padx=8, pady=4).pack(side="left", padx=(4, 0))
        editor.focus_set()

    def open_stacked_workspace(self):
        # LLM and Arcade remain class workspaces because their legacy applications are separate processes.
        compatible = [m for m in MODULES if m[0] not in {"STACK", "D-LLM", "D-ARCADE"}]
        dialog = tk.Toplevel(self.root); dialog.title("Create stacked workspace"); dialog.geometry("390x540")
        dialog.configure(bg=BG); dialog.transient(self.root)
        tk.Label(dialog, text="STACKED WORKSPACE", bg=BG, fg=ACCENT, font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=16, pady=(16, 5))
        tk.Label(dialog, text="Choose compatible modules to combine as tabs in one desktop window. D-LLM and D-ARCADE remain separate class applications; KOD8 opens its preserved side UI from a tab.",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=350, justify="left").pack(anchor="w", padx=16, pady=(0, 10))
        checks = {}
        container = tk.Frame(dialog, bg=BG); container.pack(fill="both", expand=True, padx=14)
        for key, subtitle, desc in compatible:
            value = tk.BooleanVar(value=key in {"NOTEPAD", "D-TERMINAL"})
            checks[key] = value
            tk.Checkbutton(container, text=f"{key}  —  {subtitle}", variable=value, bg=BG, fg=TEXT,
                selectcolor=PANEL_2, activebackground=BG, activeforeground=ACCENT, anchor="w").pack(fill="x", pady=2)
        def create():
            keys = [key for key, var in checks.items() if var.get()]
            if not keys:
                messagebox.showinfo("Stacked workspace", "Select at least one module.", parent=dialog); return
            dialog.destroy()
            self._create_stacked_window(keys)
        tk.Button(dialog, text="Create workspace", command=create, bg=ACCENT, fg="#071014", relief="flat", padx=14, pady=8).pack(anchor="e", padx=16, pady=14)

    def _create_stacked_window(self, keys, restoring=False):
        title = " + ".join(keys[:3]) + (f" +{len(keys)-3}" if len(keys) > 3 else "")
        module = ("STACK", title, "Tabbed class workspace")
        if "STACK" in self.windows:
            self.windows["STACK"].close()
        w = min(920, max(620, self.desktop.winfo_width() - 30))
        h = min(700, max(400, self.desktop.winfo_height() - 30))
        win = DesktopWindow(self, module, 24, 20, w, h, stack_keys=keys, restoring=restoring)
        self.windows["STACK"] = win
        self._record_activity("stacked_workspace_opened", "STACK")
        self.refresh_taskbar()

    def build_stacked_workspace(self, win):
        tabs = ttk.Notebook(win.body)
        tabs.pack(fill="both", expand=True)
        win._stack_proxies = []
        for key in win.stack_keys:
            module = next((item for item in MODULES if item[0] == key), None)
            if not module or key in {"STACK", "D-LLM", "D-ARCADE"}:
                continue
            tab = tk.Frame(tabs, bg=PANEL, padx=12, pady=10)
            tabs.add(tab, text=key)
            proxy = type("WorkspaceProxy", (), {})()
            proxy.app = self; proxy.module = module; proxy.key = key; proxy.subtitle = module[1]
            proxy.description = module[2]; proxy.body = tab; proxy.frame = win.frame; proxy._stack_parent = win; proxy.restoring = win.restoring
            win._stack_proxies.append(proxy)
            self.build_workspace(proxy)
        if not win._stack_proxies:
            tk.Label(win.body, text="No compatible modules selected.", bg=PANEL, fg=MUTED).pack()

    def _build_files_workspace(self, win):
        """Small tree-based UI backed by the currently unlocked per-user vault."""
        from tkinter import simpledialog
        body = win.body
        root_path = self.vault.root
        if root_path is None:
            tk.Label(body, text="VAULT IS LOCKED", bg=PANEL, fg=WARN).pack(anchor="w")
            return
        tk.Label(body, text="VIRTUAL ROOT  /  ENCRYPTED USER VAULT", bg=PANEL, fg=MUTED,
                 font=("Consolas", 8)).pack(anchor="w", pady=(0, 8))
        path_label = tk.Label(body, text="/", bg=PANEL, fg=ACCENT, font=("Consolas", 9), anchor="w")
        path_label.pack(fill="x", pady=(0, 7))
        tree_frame = tk.Frame(body, bg=PANEL)
        tree_frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(tree_frame, columns=("kind", "size"), show="tree headings", selectmode="browse")
        tree.heading("#0", text="Name", anchor="w")
        tree.heading("kind", text="Type", anchor="w")
        tree.heading("size", text="Size", anchor="e")
        tree.column("#0", width=270, stretch=True)
        tree.column("kind", width=90, stretch=False)
        tree.column("size", width=80, stretch=False, anchor="e")
        scroll = ttk.Scrollbar(tree_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        paths = {}

        def safe_inside(path):
            resolved = Path(path).resolve()
            if not resolved.is_relative_to(root_path.resolve()):
                raise ValueError("That path is outside the current user's virtual root.")
            return resolved

        def refresh(select_path=None):
            for item in tree.get_children():
                tree.delete(item)
            paths.clear()
            path_label.configure(text="/  (user root)")
            def add_directory(folder, parent_iid=""):
                try:
                    children = sorted(folder.iterdir(), key=lambda item: (not item.is_dir(), item.name.casefold()))
                except OSError:
                    return
                for child in children:
                    if child.is_symlink():
                        continue
                    try:
                        child = safe_inside(child)
                    except ValueError:
                        continue
                    is_dir = child.is_dir()
                    size = "—" if is_dir else _format_file_size(child.stat().st_size)
                    iid = f"node{len(paths)}"
                    paths[iid] = child
                    tree.insert(parent_iid, "end", iid=iid, text=("▸  " if is_dir else "   ") + child.name,
                                values=("Folder" if is_dir else child.suffix.lower() or "File", size),
                                open=(parent_iid == ""))
                    if is_dir:
                        add_directory(child, iid)
            add_directory(root_path)
            if select_path:
                for iid, path in paths.items():
                    if path == select_path:
                        tree.selection_set(iid); tree.see(iid); break

        def selected_path():
            selected = tree.selection()
            if not selected:
                return root_path
            return paths.get(selected[0], root_path)

        def target_directory():
            path = selected_path()
            return path if path.is_dir() else path.parent

        def new_folder():
            parent = target_directory()
            name = simpledialog.askstring("Create folder", "Folder name:", parent=win.frame)
            if not name:
                return
            if name in {".", ".."} or "/" in name or "\\" in name or Path(name).name != name:
                messagebox.showwarning("Files", "Enter a single folder name, not a path.", parent=win.frame); return
            try:
                destination = safe_inside(parent / name)
                destination.mkdir()
                refresh(destination)
            except FileExistsError:
                messagebox.showwarning("Files", "An item with that name already exists.", parent=win.frame)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Files", str(exc), parent=win.frame)

        def edit_file(path, initial_text=None):
            try:
                path = safe_inside(path)
                content = path.read_text(encoding="utf-8") if initial_text is None else initial_text
            except UnicodeDecodeError:
                messagebox.showwarning("Files", "This file is not UTF-8 text and cannot be opened in the built-in editor.", parent=win.frame); return
            except OSError as exc:
                messagebox.showerror("Files", f"Could not open file: {exc}", parent=win.frame); return
            editor = tk.Toplevel(self.root)
            editor.title(f"DILARA Notepad // {path.name}")
            editor.geometry("760x560")
            editor.configure(bg=BG)
            editor.transient(self.root)
            header = tk.Frame(editor, bg=PANEL_2, padx=12, pady=8); header.pack(fill="x")
            tk.Label(header, text=str(path.relative_to(root_path)).replace("\\", "/"), bg=PANEL_2, fg=ACCENT,
                     font=("Consolas", 9)).pack(side="left")
            text_widget = tk.Text(editor, bg="#080d13", fg=TEXT, insertbackground=TEXT, wrap="none",
                                  undo=True, relief="flat", font=("Consolas", 10))
            text_widget.pack(fill="both", expand=True, padx=8, pady=8)
            text_widget.insert("1.0", content)
            def save():
                try:
                    checked = safe_inside(path)
                    temp = checked.with_name(checked.name + ".tmp")
                    temp.write_text(text_widget.get("1.0", "end-1c"), encoding="utf-8")
                    os.replace(temp, checked)
                    refresh(checked)
                    messagebox.showinfo("Notepad", "Saved to the unlocked user vault workspace.", parent=editor)
                except (OSError, ValueError) as exc:
                    messagebox.showerror("Notepad", f"Save failed: {exc}", parent=editor)
            tk.Button(header, text="Save", command=save, bg=ACCENT, fg="#071014", relief="flat", padx=12).pack(side="right")
            editor.grab_set()
            editor.focus_set()

        def new_text():
            parent = target_directory()
            name = simpledialog.askstring("New text file", "File name (extension optional):", parent=win.frame)
            if not name:
                return
            if name in {".", ".."} or "/" in name or "\\" in name or Path(name).name != name:
                messagebox.showwarning("Files", "Enter a single file name, not a path.", parent=win.frame); return
            if not Path(name).suffix:
                name += ".txt"
            try:
                destination = safe_inside(parent / name)
                with destination.open("x", encoding="utf-8") as handle:
                    handle.write("")
                refresh(destination)
                edit_file(destination, "")
            except FileExistsError:
                messagebox.showwarning("Files", "An item with that name already exists.", parent=win.frame)
            except (OSError, ValueError) as exc:
                messagebox.showerror("Files", str(exc), parent=win.frame)

        def open_selected(_event=None):
            path = selected_path()
            if path.is_dir():
                try:
                    path_label.configure(text="/" + path.relative_to(root_path).as_posix().strip("."))
                except ValueError:
                    path_label.configure(text="/")
                return
            edit_file(path)

        actions = tk.Frame(body, bg=PANEL); actions.pack(fill="x", pady=(8, 0))
        for label, command in (("New folder", new_folder), ("New text file", new_text), ("Open / edit", open_selected), ("Refresh", lambda: refresh())):
            tk.Button(actions, text=label, command=command, bg=PANEL_2, fg=TEXT, activebackground=BORDER,
                      relief="flat", padx=9, pady=6, font=("Segoe UI", 8), cursor="hand2").pack(side="left", padx=(0, 5))
        tree.bind("<Double-1>", open_selected)
        refresh()
        tk.Label(body, text="Files are staged in the active session and encrypted into the user's .dvault container when signing out. Do not force-close DILARA while files are being saved.",
                 bg=PANEL, fg=WARN, font=("Segoe UI", 8), wraplength=500, justify="left").pack(anchor="w", pady=(8, 0))

    def launch_admin_powershell(self, status_label=None):
        """Open an elevated PowerShell in its own console after an explicit confirmation.
        Windows shows the UAC prompt; DILARA never elevates silently. Elevated windows cannot be
        embedded (UIPI) and their output cannot be piped back, so this is a separate window."""
        def say(text, color):
            if status_label is not None and status_label.winfo_exists():
                status_label.configure(text=text, fg=color)
        if sys.platform != "win32":
            say("WINDOWS ONLY", WARN)
            return
        if not messagebox.askyesno("Administrator PowerShell",
                                   "Open PowerShell as Administrator?\n\nWindows will ask for approval (UAC). "
                                   "Commands in that window run with full system privileges."):
            return
        try:
            import ctypes
            shell32 = ctypes.windll.shell32
            shell32.ShellExecuteW.restype = ctypes.c_void_p
            rc = int(shell32.ShellExecuteW(None, "runas", "powershell.exe", "-NoLogo -NoExit",
                                           str(APP_DIR), 1) or 0)
        except Exception as exc:
            say(f"LAUNCH FAILED \u00b7 {exc}", WARN)
            return
        if rc > 32:
            say("ADMIN SESSION OPENED \u00b7 separate window", ACCENT)
            self._record_activity("admin_terminal_launched", "D-TERMINAL")
        else:
            say("NOT STARTED \u00b7 UAC declined or failed", WARN)
        
    def _build_resource_workspace(self, win):
        key = win.key
        body = win.body
        tk.Label(body, text=win.description, bg=PANEL, fg=TEXT, font=("Segoe UI", 9), wraplength=490, justify="left").pack(anchor="w", pady=(0, 8))
        toolbar = tk.Frame(body, bg=PANEL); toolbar.pack(fill="x", pady=(0, 8))
        tk.Label(toolbar, text="Country / region", bg=PANEL, fg=MUTED).pack(side="left")
        country = tk.Entry(toolbar, bg="#0a1119", fg=TEXT, insertbackground=TEXT, relief="flat", width=18)
        country.pack(side="left", padx=6)
        country.insert(0, "Global")
        tk.Label(toolbar, text="Label", bg=PANEL, fg=MUTED).pack(side="left", padx=(6, 0))
        label = tk.Entry(toolbar, bg="#0a1119", fg=TEXT, insertbackground=TEXT, relief="flat", width=18)
        label.pack(side="left", padx=6)
        field_label = "Camera stream URL" if key == "THE EYE" else ("FTP URL" if key == "FTP LIST" else "URL")
        tk.Label(body, text=field_label, bg=PANEL, fg=MUTED).pack(anchor="w")
        url = tk.Entry(body, bg="#0a1119", fg=TEXT, insertbackground=TEXT, relief="flat")
        url.pack(fill="x", pady=(3, 8), ipady=5)
        list_frame = tk.Frame(body, bg=PANEL); list_frame.pack(fill="both", expand=True)
        columns = ("label", "url")
        tree = ttk.Treeview(list_frame, columns=columns, show="tree headings", height=7)
        tree.heading("#0", text="COUNTRY / REGION"); tree.column("#0", width=125, anchor="w")
        for col, title, width in [("label", "LOCATION / NAME", 170), ("url", "ADDRESS", 250)]:
            tree.heading(col, text=title); tree.column(col, width=width, anchor="w")
        tree.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=tree.yview); scrollbar.pack(side="right", fill="y")
        tree.configure(yscrollcommand=scrollbar.set)
        resource_file = {"THE EYE": "cameras.json", "FTP LIST": "ftp_resources.json"}.get(key, "dspace_resources.json")
        store_path = self.user_dir / "resources" / resource_file
        def read_items():
            try:
                raw = json.loads(store_path.read_text(encoding="utf-8"))
                return raw if isinstance(raw, list) else []
            except (OSError, json.JSONDecodeError): return []
        items = read_items()
        def refresh():
            tree.delete(*tree.get_children())
            country_nodes = {}
            for i, item in enumerate(items):
                country = (item.get("country") or "Global").strip() or "Global"
                if country not in country_nodes:
                    node_id = f"country-{len(country_nodes)}"
                    country_nodes[country] = node_id
                    tree.insert("", "end", iid=node_id, text=country.upper(), values=("", ""), open=True)
                tree.insert(country_nodes[country], "end", iid=f"entry-{i}", text="",
                            values=(item.get("label", ""), item.get("url", "")))
        def save():
            store_path.parent.mkdir(parents=True, exist_ok=True)
            store_path.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")
        def add_item():
            c, l, u = country.get().strip(), label.get().strip(), url.get().strip()
            if not c or not l or not u.startswith(("http://", "https://", "ftp://", "ftps://", "rtsp://")):
                messagebox.showwarning(key, "Enter a country, a label, and a URL beginning with http://, https://, ftp://, ftps://, or rtsp://.")
                return
            items.append({"country": c, "label": l, "url": u}); save(); refresh(); self._refresh_hub_overview()
            label.delete(0, "end"); url.delete(0, "end")
            self._record_activity("resource_added", key)
        def remove_item():
            selected = tree.selection()
            if not selected: return
            iid = selected[0]
            if not iid.startswith("entry-"): return
            idx = int(iid.split("-", 1)[1])
            if 0 <= idx < len(items): items.pop(idx); save(); refresh(); self._refresh_hub_overview()
        actions = tk.Frame(body, bg=PANEL); actions.pack(fill="x", pady=(8, 0))
        tk.Button(actions, text="Add entry", command=add_item, bg=ACCENT, fg="#071014", relief="flat", padx=10).pack(side="left")
        tk.Button(actions, text="Remove selected", command=remove_item, bg=PANEL_2, fg=TEXT, relief="flat", padx=10).pack(side="left", padx=6)
        def open_selected(_event=None):
            sel = tree.selection()
            if not sel or not sel[0].startswith("entry-"): return
            item = items[int(sel[0].split("-", 1)[1])]
            self._open_resource_url(item["url"], key)
        tree.bind("<Double-1>", open_selected)
        tk.Label(body, text="Double-click an entry to open it. EYE launches streams in the system handler; this first pass does not decode/embed video.", bg=PANEL, fg=MUTED, font=("Segoe UI", 8), wraplength=490, justify="left").pack(anchor="w", pady=(5, 0))
        refresh()

    def _build_arcade_workspace(self, win):
        body=win.body
        tk.Label(body, text="GAME LIBRARY", bg=PANEL, fg=TEXT, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(body, text="Be wary.. Couple games might have different variations", bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=490, justify="left").pack(anchor="w", pady=(4, 12))
        tk.Label(body,text="Legacy dependencies (Pillow / Pygame) must be installed in the Python environment you use to launch DILARA. The maze and console game require additional compatibility testing.",bg=PANEL,fg=WARN,font=("Segoe UI",8),wraplength=490,justify="left").pack(side="bottom", anchor="w", pady=(10,0))
        self._build_app_folder(win, "D-ARCADE")

    # ------------------------------------------------------------------ app folders
    def _folder_store(self):
        store = getattr(self, "_app_folder_store", None)
        if store is None:
            store = AppFolderStore(self.user_dir / "app_folders.json", APP_DIR, vault_root=self.vault.root)
            for container, defaults in FOLDER_SEEDS.items():
                try:
                    store.seed_once(container, defaults)
                except AppFolderError as exc:
                    print(f"[DILARA app folders] could not seed {container}: {exc}", file=sys.stderr)
            # Earlier versions seeded D-LLM with a shortcut to every module. Those exact defaults
            # (name == module key, note == its subtitle) are removed once; anything you added or
            # edited yourself is left alone.
            subtitles = {key: subtitle for key, subtitle, _desc in MODULES}
            try:
                store.prune_once("dllm-default-modules-v1", "D-LLM",
                                 lambda e: e.get("kind") == "module" and e.get("name") == e.get("target")
                                 and e.get("note") == subtitles.get(e.get("target")))
            except AppFolderError as exc:
                print(f"[DILARA app folders] cleanup skipped: {exc}", file=sys.stderr)
            subtitle_of = {key: subtitle for key, subtitle, _desc in MODULES}
            for name, title, module_keys in DEFAULT_SIDEBAR_FOLDERS:
                visible = [k for k in subtitle_of if k != "STACK" and k not in module_keys]
                try:
                    store.seed_folder_once(name, title, [(k, subtitle_of[k]) for k in module_keys],
                                           reserved=set(subtitle_of), top_of=visible)
                except AppFolderError as exc:
                    print(f"[DILARA app folders] could not create {title}: {exc}", file=sys.stderr)
            # Migrate the earlier default "Libraries" group into the new CORE group.
            folders = store.folders()
            core = next((f for f in folders if f["title"].casefold() == "core"), None)
            old_libraries = next((f for f in folders if f["title"].casefold() == "libraries"), None)
            if core is None and old_libraries is not None:
                try:
                    store.rename_folder(old_libraries["key"], "CORE", reserved=set(subtitle_of))
                    core = {"key": old_libraries["key"], "title": "CORE"}
                except AppFolderError as exc:
                    print(f"[DILARA app folders] CORE migration skipped: {exc}", file=sys.stderr)
            if core is not None and not any(e.get("kind") == "module" and e.get("target") == "D-ARCADE"
                                            for e in store.entries(core["key"])):
                try:
                    store.add(core["key"], "D-ARCADE", "module", "D-ARCADE", "Game library")
                except AppFolderError as exc:
                    print(f"[DILARA app folders] D-ARCADE migration skipped: {exc}", file=sys.stderr)
            self._app_folder_store = store
        return store

    def _build_app_folder(self, win, container):
        """Scrollable list of side-app buttons for a container module, with add / reorder / remove."""
        body = win.body
        store = self._folder_store()
        head = tk.Frame(body, bg=PANEL); head.pack(fill="x", pady=(12, 5))
        title = tk.Label(head, text="APPS IN THIS FOLDER", bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "bold"))
        title.pack(side="left")
        holder = tk.Frame(body, bg=PANEL); holder.pack(fill="both", expand=True)
        canvas = tk.Canvas(holder, bg=PANEL, highlightthickness=0, height=140)
        bar = ttk.Scrollbar(holder, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg=PANEL)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window_id, width=e.width))
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left", fill="both", expand=True); bar.pack(side="right", fill="y")

        def on_wheel(event):
            canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        def bind_wheel(widget):
            widget.bind("<MouseWheel>", on_wheel, add="+")
            for child in widget.winfo_children():
                bind_wheel(child)

        def refresh():
            for child in inner.winfo_children():
                child.destroy()
            entries = store.entries(container)
            title.configure(text=f"APPS IN THIS FOLDER  \u00b7  {len(entries)}")
            if not entries:
                tk.Label(inner, text="This folder is empty. Use \u201c+ Add app\u201d to put a program, link, folder or "
                                     "DILARA module here.", bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                         wraplength=440, justify="left").pack(anchor="w", pady=8)
            for entry in entries:
                row = tk.Frame(inner, bg=PANEL_2, padx=10, pady=7); row.pack(fill="x", pady=3, padx=(0, 4))
                tk.Button(row, text="Launch", command=lambda e=entry: self.launch_folder_entry(container, e),
                          bg=ACCENT, fg="#071014", relief="flat", padx=12).pack(side="right")
                for glyph, delta in (("\u2715", None), ("\u25bc", 1), ("\u25b2", -1)):
                    def act(e=entry, d=delta):
                        if d is None:
                            if messagebox.askyesno("Remove app", f"Remove \u201c{e['name']}\u201d from {container}?\n\n"
                                                   "Only the button is removed; the app itself is not touched."):
                                store.remove(container, e["id"])
                                self._record_activity("app_folder_entry_removed", container)
                            else:
                                return
                        else:
                            store.move(container, e["id"], d)
                        self._notify_folders_changed()
                    tk.Button(row, text=glyph, command=act, bg=PANEL_2, fg=MUTED, activebackground=BORDER,
                              relief="flat", bd=0, width=2, cursor="hand2").pack(side="right", padx=(0, 2))
                info = tk.Frame(row, bg=PANEL_2); info.pack(side="left", fill="x", expand=True)
                tk.Label(info, text=entry["name"], bg=PANEL_2, fg=TEXT, font=("Segoe UI", 10, "bold"), anchor="w").pack(anchor="w")
                detail = FOLDER_KIND_LABEL.get(entry["kind"], entry["kind"]) + (f"  \u00b7  {entry['note']}" if entry.get("note") else "")
                missing = store.status(entry) == "missing"
                if missing:
                    detail += "  \u00b7  \u26a0 not found"
                tk.Label(info, text=detail, bg=PANEL_2, fg=WARN if missing else MUTED, font=("Segoe UI", 8), anchor="w").pack(anchor="w")
            bind_wheel(inner)

        tk.Button(head, text="Refresh", command=refresh, bg=PANEL_2, fg=TEXT, relief="flat", padx=8, pady=2).pack(side="right")
        tk.Button(head, text="+ Add app", command=lambda: self._open_add_app_dialog(container, self._notify_folders_changed),
                  bg=ACCENT, fg="#071014", relief="flat", padx=10, pady=2).pack(side="right", padx=(0, 6))
        canvas.bind("<MouseWheel>", on_wheel)
        self.__dict__.setdefault("_folder_views", []).append((container, refresh))
        refresh()

    def _open_add_app_dialog(self, container, on_added, title=None):
        store = self._folder_store()
        top = tk.Toplevel(self.root); top.title(f"Add app to {title or container}"); top.geometry("540x420")
        top.configure(bg=BG); top.transient(self.root)
        tk.Label(top, text=f"ADD TO {(title or container).upper()}", bg=BG, fg=ACCENT, font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=16, pady=(14, 8))
        types = {"Program or script (.py, .bat, .exe)": "file", "Web link": "url", "Folder": "folder",
                 "DILARA module": "module", "Added app (from Apps / Users)": "registry"}
        type_var = tk.StringVar(value=next(iter(types)))
        ttk.Combobox(top, textvariable=type_var, values=list(types), state="readonly", width=44).pack(anchor="w", padx=16)
        target_var, name_var, note_var = tk.StringVar(), tk.StringVar(), tk.StringVar()
        area = tk.Frame(top, bg=BG); area.pack(fill="x", padx=16, pady=10)
        registry_ids = {}

        def entry_row(label, var, width=46):
            tk.Label(top, text=label, bg=BG, fg=MUTED, font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=16, pady=(6, 0))
            tk.Entry(top, textvariable=var, bg=PANEL_2, fg=TEXT, insertbackground=TEXT, relief="flat", width=width).pack(anchor="w", padx=16, ipady=5)

        def autoname(text):
            if not name_var.get().strip():
                name_var.set(text)

        def rebuild(*_):
            for child in area.winfo_children(): child.destroy()
            target_var.set("")
            kind = types[type_var.get()]
            if kind in ("file", "folder"):
                tk.Entry(area, textvariable=target_var, bg=PANEL_2, fg=TEXT, insertbackground=TEXT, relief="flat", width=48).pack(side="left", ipady=5)
                def browse():
                    if kind == "file":
                        chosen = filedialog.askopenfilename(parent=top, title="Select program or script", initialdir=str(APP_DIR),
                                                            filetypes=[("Programs and scripts", "*.py *.pyw *.bat *.cmd *.exe"), ("All files", "*.*")])
                    else:
                        chosen = filedialog.askdirectory(parent=top, title="Select folder", initialdir=str(APP_DIR))
                    if chosen:
                        target_var.set(chosen); autoname(Path(chosen).stem.replace("_", " ").replace("-", " "))
                tk.Button(area, text="Browse\u2026", command=browse, bg=PANEL_2, fg=TEXT, relief="flat", padx=8).pack(side="left", padx=6)
            elif kind == "url":
                tk.Entry(area, textvariable=target_var, bg=PANEL_2, fg=TEXT, insertbackground=TEXT, relief="flat", width=56).pack(side="left", ipady=5)
                tk.Label(area, text="https://\u2026", bg=BG, fg=MUTED, font=("Segoe UI", 8)).pack(side="left", padx=6)
            elif kind == "module":
                keys = [k for k, _s, _d in MODULES if k not in {"STACK", container}]
                box = ttk.Combobox(area, textvariable=target_var, values=keys, state="readonly", width=30); box.pack(side="left")
                box.bind("<<ComboboxSelected>>", lambda _e: autoname(target_var.get()))
            else:
                registry_ids.clear()
                for app in self.app_registry.list_apps():
                    registry_ids[f"{app.get('name')}  ({app.get('id')})"] = app.get("id")
                box = ttk.Combobox(area, textvariable=target_var, values=list(registry_ids), state="readonly", width=48); box.pack(side="left")
                box.bind("<<ComboboxSelected>>", lambda _e: autoname(target_var.get().rsplit("  (", 1)[0]))
                if not registry_ids:
                    tk.Label(area, text="No added apps yet (see Apps / Users).", bg=BG, fg=WARN, font=("Segoe UI", 8)).pack(side="left", padx=6)
        type_var.trace_add("write", rebuild)
        rebuild()
        entry_row("NAME", name_var)
        entry_row("NOTE (OPTIONAL)", note_var)

        def add():
            kind = types[type_var.get()]
            target = target_var.get().strip()
            try:
                if kind == "file":
                    kind = classify_path(target)
                    if not messagebox.askyesno("Add program", f"Add this program to {container}?\n\n{target}\n\nDILARA will run it with "
                                               "your user permissions. Only add programs you trust.", parent=top):
                        return
                if kind in ("python", "batch", "exe", "folder") and target:
                    target = store.to_portable(target)
                elif kind == "registry":
                    target = registry_ids.get(target, "")
                store.add(container, name_var.get(), kind, target, note_var.get())
            except AppFolderError as exc:
                messagebox.showerror("Add app", str(exc), parent=top); return
            self._record_activity("app_folder_entry_added", container)
            top.destroy(); on_added()
        buttons = tk.Frame(top, bg=BG); buttons.pack(side="bottom", fill="x", padx=16, pady=14)
        tk.Button(buttons, text="Add", command=add, bg=ACCENT, fg="#071014", relief="flat", padx=16, pady=6).pack(side="right")
        tk.Button(buttons, text="Cancel", command=top.destroy, bg=PANEL_2, fg=TEXT, relief="flat", padx=12, pady=6).pack(side="right", padx=8)

    def launch_folder_entry(self, container, entry):
        store = self._folder_store()
        kind = entry.get("kind")
        try:
            if kind == "module":
                if not any(m[0] == entry["target"] for m in MODULES):
                    raise AppFolderError(f"Unknown module: {entry['target']}")
                self.open_module(entry["target"])
            elif kind == "url":
                import webbrowser
                webbrowser.open(entry["target"])
            elif kind == "folder":
                path = store.resolve_path(entry)
                if not path.is_dir():
                    raise AppFolderError(f"Folder not found:\n{path}")
                self.open_path(path)
            elif kind == "registry":
                app = next((a for a in self.app_registry.list_apps() if a.get("id") == entry["target"]), None)
                if app is None:
                    raise AppFolderError("That added app was removed from the registry.")
                self.launch_registered_app(app)
            else:
                spec = store.build_launch(entry, sys.executable, sys.platform)
                flags = subprocess.CREATE_NEW_CONSOLE if spec["new_console"] else 0
                proc = subprocess.Popen(spec["argv"], cwd=spec["cwd"], creationflags=flags)
                self._track_side_process(proc, spec["cwd"])
                self._record_activity("side_process_started", container)
                if container == "D-ARCADE":
                    self._record_activity("game_launched", container)
        except (AppFolderError, OSError, ValueError) as exc:
            messagebox.showerror(container, f"Could not start \u201c{entry.get('name')}\u201d:\n{exc}")
            return
        self._record_activity("app_folder_launch", container)

    # ------------------------------------------------------------------ sidebar folders
    def _notify_folders_changed(self):
        """Refresh every open container window and the sidebar after a folder change."""
        views = self.__dict__.setdefault("_folder_views", [])
        for item in list(views):
            try:
                item[1]()
            except tk.TclError:          # that window was closed
                views.remove(item)
        self._render_sidebar_tree()

    def _sidebar_layout(self):
        """(user folders by key, default top-level key order). Modules inside a user folder leave the top level."""
        store = self._folder_store()
        folders = {f["key"]: f for f in store.folders()}
        hidden = store.hidden_modules()
        default = [k for k, _s, _d in MODULES if k not in {"STACK", "FILES"} and k not in hidden] + [
            key for key, folder in folders.items() if folder.get("parent") is None]
        return folders, default

    def _popup_menu(self, items, event):
        menu = tk.Menu(self.root, tearoff=0, bg=PANEL_2, fg=TEXT, activebackground=BORDER, activeforeground=ACCENT)
        for label, command in items:
            if label is None:
                menu.add_separator()
            else:
                menu.add_command(label=label, command=command)
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _render_sidebar_tree(self):
        inner = self.__dict__.get("sidebar_inner")
        if inner is None:
            return
        bg = SIDEBAR
        store = self._folder_store()
        folders, default = self._sidebar_layout()
        for child in inner.winfo_children():
            child.destroy()

        def clip(value, limit=20):
            return value if len(value) <= limit else value[:limit - 1] + "…"

        def toggle(key, expanded):
            store.set_expanded(key, not expanded)
            self._render_sidebar_tree()

        def render_container(key, title, depth=0, is_user=False):
            expanded = store.is_expanded(key, default=is_user)
            head = tk.Frame(inner, bg=bg)
            head.pack(fill="x", padx=(6 + depth * 13, 6), pady=1)
            header = tk.Button(
                head, text=f"{'▾' if expanded else '▸'}  ◈  {clip(title, 18)}",
                command=lambda k=key, x=expanded: toggle(k, x), bg=bg,
                fg=ACCENT if expanded else TEXT, activebackground=PANEL_2,
                activeforeground=ACCENT, relief="flat", bd=0, anchor="w",
                padx=9, pady=7, font=("Segoe UI", 9), cursor="hand2")
            header.pack(side="left", fill="x", expand=True)
            header.bind("<Button-3>", lambda ev, k=key: self._sidebar_folder_menu(k, ev))
            if not is_user:
                tk.Button(head, text="↗", command=lambda k=key: self.open_module(k), bg=bg,
                          fg=MUTED, activebackground=PANEL_2, activeforeground=ACCENT,
                          relief="flat", bd=0, width=2, cursor="hand2").pack(side="right")
            if not expanded:
                return

            for entry in store.entries(key):
                missing = store.status(entry) == "missing"
                row = tk.Frame(inner, bg=bg)
                row.pack(fill="x", padx=(22 + depth * 13, 6))
                entry_name = MODULE_DISPLAY_NAMES.get(entry.get("target"), entry["name"]) if entry.get("kind") == "module" else entry["name"]
                item = tk.Button(
                    row, text=("⚠ " if missing else "· ") + clip(entry_name),
                    command=lambda k=key, e=entry: self.launch_folder_entry(k, e), bg=bg,
                    fg=WARN if missing else MUTED, activebackground=PANEL_2,
                    activeforeground=ACCENT, relief="flat", bd=0, anchor="w",
                    padx=8, pady=4, font=("Segoe UI", 9), cursor="hand2")
                item.pack(fill="x")
                item.bind("<Button-3>", lambda ev, k=key, e=entry: self._sidebar_entry_menu(k, e, ev))

            for child_folder in store.child_folders(key):
                child_key = child_folder["key"]
                render_container(child_key, child_folder["title"], depth + 1, True)

            add_row = tk.Frame(inner, bg=bg)
            add_row.pack(fill="x", padx=(22 + depth * 13, 6))
            tk.Button(add_row, text="+  Add app", command=lambda k=key, t=title: self._open_add_app_dialog(k, self._notify_folders_changed, t),
                      bg=bg, fg=MUTED, activebackground=PANEL_2, activeforeground=ACCENT,
                      relief="flat", bd=0, anchor="w", padx=8, pady=4,
                      font=("Segoe UI", 8), cursor="hand2").pack(fill="x")
            if is_user:
                tk.Button(add_row, text="+  New subfolder", command=lambda k=key: self._new_sidebar_folder(parent=k),
                          bg=bg, fg=ACCENT, activebackground=PANEL_2, activeforeground=ACCENT,
                          relief="flat", bd=0, anchor="w", padx=8, pady=4,
                          font=("Segoe UI", 8), cursor="hand2").pack(fill="x")

        hub_entries = store.entries("HUB")
        if hub_entries:
            tk.Label(inner, text="HUB SHORTCUTS", bg=bg, fg=MUTED, font=("Segoe UI", 7, "bold")).pack(anchor="w", padx=16, pady=(3, 4))
            for entry in hub_entries:
                row = tk.Frame(inner, bg=bg); row.pack(fill="x", padx=6)
                item = tk.Button(row, text="·  " + clip(entry["name"]), command=lambda e=entry: self.launch_folder_entry("HUB", e),
                                 bg=bg, fg=TEXT, activebackground=PANEL_2, activeforeground=ACCENT,
                                 relief="flat", bd=0, anchor="w", padx=12, pady=5, font=("Segoe UI", 9), cursor="hand2")
                item.pack(fill="x"); item.bind("<Button-3>", lambda ev, e=entry: self._sidebar_entry_menu("HUB", e, ev))
        tk.Button(inner, text="+  Add app to hub", command=lambda: self._open_add_app_dialog("HUB", self._notify_folders_changed, "HUB"),
                  bg=bg, fg=ACCENT, activebackground=PANEL_2, activeforeground=ACCENT,
                  relief="flat", bd=0, anchor="w", padx=16, pady=6, font=("Segoe UI", 8), cursor="hand2").pack(fill="x", padx=6, pady=(2, 6))

        for key in store.order(default):
            if key in folders:
                render_container(key, folders[key]["title"], 0, True)
            elif key in CONTAINER_KEYS:
                render_container(key, key, 0, False)
            else:
                button = tk.Button(inner, text=f"◈  {MODULE_DISPLAY_NAMES.get(key, key)}",
                                   command=lambda k=key: self.open_module(k), bg=bg, fg=TEXT,
                                   activebackground=PANEL_2, activeforeground=ACCENT,
                                   relief="flat", bd=0, anchor="w", padx=16, pady=7,
                                   font=("Segoe UI", 9), cursor="hand2")
                button.pack(fill="x", padx=6, pady=1)
                button.bind("<Button-3>", lambda ev, k=key: self._sidebar_module_menu(k, ev))

        if self.user.get("role") == "admin":
            tk.Button(inner, text="◈  APPS & USERS", command=self.open_apps_users, bg=bg, fg=ACCENT_2,
                      activebackground=PANEL_2, activeforeground=ACCENT, relief="flat", bd=0,
                      anchor="w", padx=16, pady=8, font=("Segoe UI", 9), cursor="hand2").pack(
                          fill="x", padx=6, pady=(10, 1))
        tk.Button(inner, text="+  New folder", command=self._new_sidebar_folder, bg=bg, fg=MUTED,
                  activebackground=PANEL_2, activeforeground=ACCENT, relief="flat", bd=0,
                  anchor="w", padx=16, pady=8, font=("Segoe UI", 8), cursor="hand2").pack(
                      fill="x", padx=6, pady=(8, 0))

        canvas = self.__dict__.get("_sidebar_canvas")
        if canvas is not None:
            def on_wheel(event):
                canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
            def bind_wheel(widget):
                widget.bind("<MouseWheel>", on_wheel, add="+")
                for child in widget.winfo_children():
                    bind_wheel(child)
            bind_wheel(inner)
            canvas.bind("<MouseWheel>", on_wheel)

    def _sidebar_move(self, key, delta, parent=None):
        _folders, default = self._sidebar_layout()
        siblings = [f["key"] for f in self._folder_store().child_folders(parent)] if parent else default
        if parent is not None:
            siblings += [e["id"] for e in self._folder_store().entries(parent)]
        self._folder_store().move_in_order(key, delta, siblings, parent=parent)
        self._render_sidebar_tree()

    def _sidebar_module_menu(self, key, event):
        folders, _default = self._sidebar_layout()
        items = [("Move up", lambda: self._sidebar_move(key, -1)), ("Move down", lambda: self._sidebar_move(key, 1))]
        if folders:
            items.append((None, None))
            items += [(f"Move into “{f['title']}”", lambda fk=fk: self._move_module_into_folder(key, fk))
                      for fk, f in folders.items()]
        self._popup_menu(items, event)

    def _move_module_into_folder(self, module_key, folder_key):
        subtitle = next((s for k, s, _d in MODULES if k == module_key), "")
        try:
            self._folder_store().add(folder_key, module_key, "module", module_key, subtitle)
        except AppFolderError as exc:
            messagebox.showerror("Folders", str(exc)); return
        self._record_activity("sidebar_module_moved", "SYSTEM")
        self._notify_folders_changed()

    def _sidebar_folder_menu(self, key, event):
        folders, _default = self._sidebar_layout()
        title = folders[key]["title"] if key in folders else key
        items = []
        if key not in folders:
            items.append(("Open window", lambda: self.open_module(key)))
        items.append(("Add app…", lambda: self._open_add_app_dialog(key, self._notify_folders_changed, title)))
        if key in folders:
            items.append(("New subfolder…", lambda: self._new_sidebar_folder(parent=key)))
        if key in folders:
            items.append(("Rename…", lambda: self._rename_sidebar_folder(key)))
        parent = folders[key].get("parent") if key in folders else None
        items += [(None, None), ("Move up", lambda: self._sidebar_move(key, -1, parent)), ("Move down", lambda: self._sidebar_move(key, 1, parent))]
        if key in folders:
            items += [(None, None), ("Delete folder…", lambda: self._delete_sidebar_folder(key))]
        self._popup_menu(items, event)

    def _sidebar_entry_menu(self, container, entry, event):
        store = self._folder_store()
        def remove():
            store.remove(container, entry["id"])
            self._record_activity("app_folder_entry_removed", container)
            self._notify_folders_changed()
        def move(delta):
            store.move(container, entry["id"], delta)
            self._notify_folders_changed()
        self._popup_menu([("Launch", lambda: self.launch_folder_entry(container, entry)), (None, None),
                          ("Move up", lambda: move(-1)), ("Move down", lambda: move(1)), (None, None),
                          ("Remove from folder", remove)], event)

    def _reserved_folder_names(self):
        return {k for k, _s, _d in MODULES}

    def _new_sidebar_folder(self, parent=None):
        folders, _default = self._sidebar_layout()
        parent_title = folders[parent]["title"] if parent in folders else "HUB"
        title = simpledialog.askstring("New folder", f"Folder name inside {parent_title}:", parent=self.root)
        if title is None:
            return
        try:
            self._folder_store().create_folder(title, self._reserved_folder_names(), parent=parent)
        except AppFolderError as exc:
            messagebox.showerror("New folder", str(exc), parent=self.root); return
        self._record_activity("sidebar_folder_created", "SYSTEM")
        self._notify_folders_changed()

    def _rename_sidebar_folder(self, key):
        folders, _default = self._sidebar_layout()
        title = simpledialog.askstring("Rename folder", "New name:", initialvalue=folders[key]["title"], parent=self.root)
        if title is None:
            return
        try:
            self._folder_store().rename_folder(key, title, self._reserved_folder_names())
        except AppFolderError as exc:
            messagebox.showerror("Rename folder", str(exc), parent=self.root); return
        self._render_sidebar_tree()

    def _delete_sidebar_folder(self, key):
        folders, _default = self._sidebar_layout()
        count = len(self._folder_store().entries(key))
        if not messagebox.askyesno("Delete folder", f"Delete the folder “{folders[key]['title']}”?\n\n"
                                   f"Its {count} shortcut(s) are removed; the apps themselves are not touched and "
                                   "modules return to the main list."):
            return
        try:
            self._folder_store().delete_folder(key)
        except AppFolderError as exc:
            messagebox.showerror("Delete folder", str(exc)); return
        self._record_activity("sidebar_folder_deleted", "SYSTEM")
        self._notify_folders_changed()

    def _track_side_process(self, proc, cwd):
        procs = self.__dict__.setdefault("_side_procs", [])
        procs[:] = [(p, c) for p, c in procs if p.poll() is None]
        procs.append((proc, Path(cwd)))

    def _stop_vault_side_processes(self):
        """Side apps started from inside the vault would keep its files open and block sealing."""
        root = self.vault.root
        if root is None:
            return
        for proc, cwd in list(self.__dict__.get("_side_procs", [])):
            try:
                if proc.poll() is None and cwd.resolve().is_relative_to(Path(root).resolve()):
                    self._stop_process_tree(proc)
            except OSError:
                pass

    def _build_llm_workspace(self, win):
        body = win.body
        tk.Label(body, text="D-LLM // CUSTOM CHATBOT WORKSPACE", bg=PANEL, fg=TEXT, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(body, text="D-LLM is the in-house chatbot/rough LLM project under active development. It does not require Ollama, a pulled model, GGUF weights, or a separate inference runtime. The legacy v2 Ollama experiment is preserved for reference only and is not offered as the D-LLM launch path.", bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=490, justify="left").pack(anchor="w", pady=(5, 10))
        custom = tk.Frame(body, bg=PANEL_2, padx=12, pady=10); custom.pack(fill="x", pady=4)
        tk.Label(custom, text="01  DILARA CORE // WORK IN PROGRESS", bg=PANEL_2, fg=ACCENT, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(custom, text="Launch the original dilara_core.py chatbot UI. This is the unfinished custom implementation, not the separate Ollama-based v2 branch. Optional voice features have different network behavior: Vosk can work offline when its local model is installed; SpeechRecognition's Google fallback uses the network.", bg=PANEL_2, fg=TEXT, font=("Segoe UI", 9), wraplength=440, justify="left").pack(anchor="w", pady=4)
        tk.Button(custom, text="Launch Custom D-LLM", command=self.launch_custom_dllm, bg=ACCENT, fg="#071014", relief="flat", padx=12, pady=6).pack(anchor="w", pady=(4, 0))
        fallback = tk.Frame(body, bg=PANEL_2, padx=12, pady=10); fallback.pack(fill="x", pady=4)
        tk.Label(fallback, text="02  BUILT-IN UTILITY FALLBACK", bg=PANEL_2, fg=ACCENT_2, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(fallback, text="A minimal no-network helper for DILARA help and basic calculations. It is not a generative language model; use it when you need a lightweight fallback.", bg=PANEL_2, fg=TEXT, font=("Segoe UI", 9), wraplength=440, justify="left").pack(anchor="w", pady=4)
        tk.Button(fallback, text="Open utility fallback", command=self.open_offline_chat, bg="#2b3544", fg=TEXT, relief="flat", padx=10, pady=6).pack(anchor="w", pady=(4, 0))
        self._build_app_folder(win, "D-LLM")

    def launch_custom_dllm(self):
        core = APP_DIR / "legacy_modules" / "DilaraLLM_demo-main" / "dilara_core.py"
        if not core.is_file():
            messagebox.showerror("D-LLM", f"Custom D-LLM source not found:\n{core}")
            return
        if not messagebox.askyesno("Launch Custom D-LLM", "Launch the original in-progress dilara_core.py chatbot as a separate process?\n\nThe core UI is preserved as-is. Optional speech recognition may use Google's online service if the local Vosk path is unavailable."):
            return
        try:
            subprocess.Popen([sys.executable, str(core)], cwd=str(core.parent))
            self._record_activity("custom_dllm_launched", "D-LLM")
        except OSError as exc:
            messagebox.showerror("D-LLM", f"Could not launch custom D-LLM:\n{exc}")

    def open_offline_chat(self):
        top = tk.Toplevel(self.root); top.title("D-LLM // Offline Assistant"); top.geometry("650x520"); top.configure(bg=BG)
        tk.Label(top, text="D-LLM / OFFLINE ASSISTANT", bg=BG, fg=ACCENT, font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=16, pady=(14, 5))
        tk.Label(top, text="No network calls. This built-in utility assistant does not include generative model weights.", bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", padx=16, pady=(0, 8))
        transcript = tk.Text(top, bg="#0a1119", fg=TEXT, insertbackground=TEXT, wrap="word", relief="flat", padx=10, pady=10, state="disabled")
        transcript.pack(fill="both", expand=True, padx=16, pady=4)
        entryrow = tk.Frame(top, bg=BG); entryrow.pack(fill="x", padx=16, pady=(8, 14))
        entry = tk.Entry(entryrow, bg=PANEL_2, fg=TEXT, insertbackground=TEXT, relief="flat"); entry.pack(side="left", fill="x", expand=True, ipady=8)
        def send(_event=None):
            prompt = entry.get().strip()
            if not prompt: return
            answer = offline_respond(prompt)
            transcript.configure(state="normal"); transcript.insert("end", f"\nYOU  › {prompt}\nD-LLM › {answer}\n"); transcript.see("end"); transcript.configure(state="disabled")
            entry.delete(0, "end"); self._record_activity("offline_assistant_message", "D-LLM")
        tk.Button(entryrow, text="Send", command=send, bg=ACCENT, fg="#071014", relief="flat", padx=14).pack(side="left", padx=(8, 0))
        entry.bind("<Return>", send); entry.focus_set()
        transcript.configure(state="normal"); transcript.insert("end", "D-LLM offline mode ready. Type /help to begin.\n"); transcript.configure(state="disabled")

    def _build_terminal_workspace(self, win):
        outer = win.body
        tabs = ttk.Notebook(outer)
        tabs.pack(fill="both", expand=True)
        body = tk.Frame(tabs, bg=PANEL, padx=8, pady=8)       # STANDARD tab (name kept so old code works)
        admin_tab = tk.Frame(tabs, bg=PANEL, padx=12, pady=12)
        tabs.add(body, text="STANDARD")
        tabs.add(admin_tab, text="ADMINISTRATOR")

        # ---------------- ADMINISTRATOR tab ----------------
        tk.Label(admin_tab, text="POWERSHELL // ADMINISTRATOR", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(admin_tab, text="Opens an elevated PowerShell in its own window. Windows will show a UAC prompt each time; "
                                 "DILARA never elevates on its own. Elevated windows cannot be embedded here, so this "
                                 "instance lives outside the workspace and is closed from its own window.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=650, justify="left").pack(anchor="w", pady=(4, 10))
        admin_status = tk.Label(admin_tab, text="NO ADMIN SESSION", bg=PANEL, fg=WARN, font=("Consolas", 8))
        admin_status.pack(anchor="w", pady=(0, 8))
        tk.Button(admin_tab, text="Open Administrator PowerShell",
                  command=lambda: self.launch_admin_powershell(admin_status),
                  bg=ACCENT_2, fg="#071014", relief="flat", padx=12, pady=7,
                  font=("Segoe UI Semibold", 9), cursor="hand2").pack(anchor="w")

        # ---------------- STANDARD tab (previous implementation) ----------------
        tk.Label(body, text="POWERSHELL // STANDARD SESSION", bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(body, text="A dedicated standard-user PowerShell process is attached to this tab. Commands execute locally without elevation.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9), wraplength=650, justify="left").pack(anchor="w", pady=(4, 8))
        toolbar = tk.Frame(body, bg=PANEL); toolbar.pack(fill="x", pady=(0, 6))
        status = tk.Label(toolbar, text="SESSION NOT STARTED", bg=PANEL, fg=WARN, font=("Consolas", 8))
        status.pack(side="left")
        output = tk.Text(body, bg="#060a0f", fg="#c8f7e9", insertbackground=TEXT, relief="flat",
                         font=("Consolas", 9), wrap="word", undo=False, state="disabled")
        output.pack(fill="both", expand=True)
        entry_row = tk.Frame(body, bg=PANEL); entry_row.pack(fill="x", pady=(7, 0))
        tk.Label(entry_row, text="PS>", bg=PANEL, fg=ACCENT, font=("Consolas", 10, "bold")).pack(side="left", padx=(0, 7))
        command = tk.Entry(entry_row, bg="#0a1119", fg=TEXT, insertbackground=TEXT, relief="flat", font=("Consolas", 10))
        command.pack(side="left", fill="x", expand=True, ipady=7)
        session_key = id(win)
        self.terminal_sessions[session_key] = {"process": None, "queue": queue.Queue(), "output": output, "status": status, "owner": win}
        self._terminal_owner[session_key] = getattr(win, "_stack_parent", win)

        def append(text):
            if not output.winfo_exists(): return
            output.configure(state="normal"); output.insert("end", text); output.see("end"); output.configure(state="disabled")

        def start_session():
            session = self.terminal_sessions[session_key]
            if session["process"] and session["process"].poll() is None:
                status.configure(text="SESSION ACTIVE", fg=ACCENT); command.focus_set(); return
            if sys.platform != "win32":
                status.configure(text="WINDOWS ONLY", fg=WARN)
                append("D-TERMINAL requires Windows PowerShell or PowerShell 7.\n")
                return
            exe = "powershell.exe"
            try:
                proc = subprocess.Popen([exe, "-NoLogo", "-NoProfile", "-Command", "-"], cwd=str(APP_DIR),
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace", bufsize=1, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                session["process"] = proc
                status.configure(text=f"SESSION ACTIVE · PID {proc.pid} · STANDARD USER", fg=ACCENT)
                append("DILARA PowerShell session started. Full-screen interactive terminal apps are not supported in this embedded console.\n")
                def reader():
                    try:
                        for line in proc.stdout:
                            session["queue"].put(line)
                    except (OSError, ValueError) as exc:
                        session["queue"].put(f"[reader] {exc}\n")
                    finally:
                        session["queue"].put(None)
                threading.Thread(target=reader, daemon=True).start()
                self._record_activity("terminal_launched", "D-TERMINAL")
            except OSError as exc:
                status.configure(text="LAUNCH FAILED", fg=WARN); append(f"Could not start PowerShell: {exc}\n")

        def poll_output():
            if not output.winfo_exists(): return
            session = self.terminal_sessions.get(session_key)
            if not session: return
            try:
                while True:
                    item = session["queue"].get_nowait()
                    if item is None:
                        proc = session.get("process")
                        if proc and proc.poll() is not None:
                            status.configure(text=f"SESSION EXITED · CODE {proc.returncode}", fg=WARN)
                        break
                    append(item)
            except queue.Empty: pass
            try: self.root.after(70, poll_output)
            except tk.TclError: pass

        def send_command(_event=None):
            text = command.get()
            if not text.strip(): return "break"
            session = self.terminal_sessions.get(session_key)
            proc = session.get("process") if session else None
            if not proc or proc.poll() is not None:
                start_session(); proc = session.get("process") if session else None
            if proc and proc.poll() is None and proc.stdin:
                try:
                    append(f"PS> {text}\n")
                    proc.stdin.write(text + "\n"); proc.stdin.flush()
                except (OSError, BrokenPipeError) as exc: append(f"Input failed: {exc}\n")
            command.delete(0, "end")
            return "break"

        tk.Button(toolbar, text="Start / Restart", command=start_session, bg=PANEL_2, fg=ACCENT, relief="flat", padx=9).pack(side="right", padx=(4, 0))
        tk.Button(toolbar, text="Stop session", command=lambda: self.close_terminal_session(win, terminate=True), bg=PANEL_2, fg=WARN, relief="flat", padx=9).pack(side="right")
        tk.Button(entry_row, text="Run", command=send_command, bg=ACCENT, fg="#071014", relief="flat", padx=12).pack(side="left", padx=(7, 0))
        command.bind("<Return>", send_command)
        command.focus_set()
        # Start a fresh standard-user process for an explicit workspace launch, but never on restore.
        if not getattr(win, "restoring", False):
            start_session()
        poll_output()

    def launch_powershell(self):
        # Kept as a compatibility entry point; the workspace now hosts the process itself.
        self.open_module("D-TERMINAL")

    def close_terminal_session(self, win, terminate=False):
        session = self.terminal_sessions.get(id(win))
        if not session:
            return
        proc = session.get("process")
        if proc and proc.poll() is None:
            try:
                if terminate: proc.terminate()
                elif proc.stdin: proc.stdin.write("exit\n"); proc.stdin.flush()
            except (OSError, BrokenPipeError):
                try: proc.terminate()
                except OSError: pass
        session["process"] = None if terminate else proc

    def _dispose_window(self, win):
        if self.browser_owner is win:
            self._close_browser()

        # Close sessions owned by this window (including terminals hosted in stack tabs).
        for session_key, owner in list(self._terminal_owner.items()):
            if owner is win:
                session = self.terminal_sessions.pop(session_key, None)
                self._terminal_owner.pop(session_key, None)
                if session:
                    proc = session.get("process")
                    if proc and proc.poll() is None:
                        try: proc.terminate()
                        except OSError: pass
        for proxy in getattr(win, "_stack_proxies", []):
            self.close_terminal_session(proxy, terminate=True)

    def open_apps_users(self):
        if self.user.get("role") != "admin":
            messagebox.showwarning("Apps & Users", "This workspace is available to administrators only.", parent=self.root)
            return
        top = tk.Toplevel(self.root); top.title("DILARA // Apps & Users"); top.geometry("760x620"); top.configure(bg=BG)
        tk.Label(top, text="APPS & USERS", bg=BG, fg=ACCENT, font=("Segoe UI", 15, "bold")).pack(anchor="w", padx=18, pady=(16, 3))
        tk.Label(top, text="DILARA can discover added apps from apps/<folder>/app.json or register them here. Registration never executes the app automatically.", bg=BG, fg=MUTED, font=("Segoe UI", 9), wraplength=700, justify="left").pack(anchor="w", padx=18, pady=(0, 12))
        listbox = tk.Listbox(top, bg="#0a1119", fg=TEXT, selectbackground="#244a50", relief="flat", height=8)
        listbox.pack(fill="x", padx=18, pady=4)
        def refresh_apps():
            listbox.delete(0, "end")
            for a in self.app_registry.list_apps(): listbox.insert("end", f"{a.get('name')}  [{a.get('kind','python')}]  —  {a.get('description','')}")
        refresh_apps()
        form = tk.Frame(top, bg=BG); form.pack(fill="x", padx=18, pady=8)
        entries = {}
        for i, (key, label_text, width) in enumerate([("id", "App ID", 20), ("name", "Display name", 28), ("description", "Description", 36), ("entrypoint", "Script path, folder, or URL", 50)]):
            tk.Label(form, text=label_text, bg=BG, fg=MUTED, font=("Segoe UI", 8)).grid(row=i, column=0, sticky="w", pady=3)
            e = tk.Entry(form, bg=PANEL_2, fg=TEXT, insertbackground=TEXT, relief="flat", width=width)
            e.grid(row=i, column=1, sticky="ew", padx=8, pady=3, ipady=4); entries[key] = e
        tk.Label(form, text="Type", bg=BG, fg=MUTED).grid(row=4, column=0, sticky="w", pady=3)
        kind = tk.StringVar(value="python")
        kind_box = ttk.Combobox(form, textvariable=kind, values=("python", "url", "folder"), state="readonly", width=15)
        kind_box.grid(row=4, column=1, sticky="w", padx=8, pady=3)
        browse_btn = tk.Button(form, text="Browse…", bg=PANEL_2, fg=TEXT, relief="flat", padx=10)
        browse_btn.grid(row=3, column=2, sticky="w", padx=(0, 4), pady=3)
        form.columnconfigure(1, weight=1)

        def browse_entrypoint():
            selected_kind = kind.get()
            if selected_kind == "python":
                chosen = filedialog.askopenfilename(parent=top, title="Select Python app entry point", filetypes=[("Python files", "*.py"), ("All files", "*.*")], initialdir=str(APP_DIR))
            elif selected_kind == "folder":
                chosen = filedialog.askdirectory(parent=top, title="Select application folder", initialdir=str(APP_DIR))
            else:
                messagebox.showinfo("Apps & Users", "For URL apps, enter an http:// or https:// address in the entry-point field.", parent=top)
                entries["entrypoint"].focus_set()
                return
            if chosen:
                entries["entrypoint"].delete(0, "end")
                entries["entrypoint"].insert(0, chosen)
                if not entries["id"].get().strip():
                    import re
                    auto_id = re.sub(r"[^a-zA-Z0-9_.-]+", "-", Path(chosen).stem if selected_kind == "python" else Path(chosen).name).strip("-.")
                    auto_id = (auto_id or "new-app")[:48]
                    if len(auto_id) < 2: auto_id = "app-" + auto_id
                    entries["id"].insert(0, auto_id)
                if not entries["name"].get().strip():
                    entries["name"].insert(0, Path(chosen).stem if selected_kind == "python" else Path(chosen).name)

        browse_btn.configure(command=browse_entrypoint)
        def update_browse_label(*_):
            browse_btn.configure(state=("normal" if kind.get() != "url" else "disabled"))
        kind.trace_add("write", update_browse_label)
        def add_app():
            try:
                self.app_registry.add_app(entries["id"].get().strip(), entries["name"].get().strip(), entries["description"].get().strip(), entries["entrypoint"].get().strip(), kind.get())
                refresh_apps(); messagebox.showinfo("Apps & Users", "App registered. It will appear in D-LLM's app list; no code was executed during registration.", parent=top)
            except (ValueError, OSError, json.JSONDecodeError) as exc: messagebox.showerror("Apps & Users", str(exc), parent=top)
        buttons = tk.Frame(top, bg=BG); buttons.pack(fill="x", padx=18, pady=4)
        tk.Button(buttons, text="Register app", command=add_app, bg=ACCENT, fg="#071014", relief="flat", padx=12, pady=6).pack(side="left")
        tk.Button(buttons, text="Open apps folder", command=lambda: self.open_path(self.app_registry.apps_dir), bg=PANEL_2, fg=TEXT, relief="flat", padx=12, pady=6).pack(side="left", padx=8)
        tk.Label(top, text="USER ACCOUNTS", bg=BG, fg=ACCENT, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=18, pady=(16, 5))
        users = UserStore(USER_STORE_FILE)
        user_list = tk.Listbox(top, bg="#0a1119", fg=TEXT, selectbackground="#244a50", relief="flat", height=4)
        user_list.pack(fill="x", padx=18)
        def refresh_users():
            user_list.delete(0, "end")
            for uname, info in users.users().items(): user_list.insert("end", f"{uname}  |  {info.get('role','user')}  |  {'enabled' if info.get('enabled', True) else 'disabled'}")
        refresh_users()
        userform = tk.Frame(top, bg=BG); userform.pack(fill="x", padx=18, pady=8)
        uname = tk.Entry(userform, bg=PANEL_2, fg=TEXT, insertbackground=TEXT, relief="flat", width=18); uname.pack(side="left", ipady=5)
        password = tk.Entry(userform, show="•", bg=PANEL_2, fg=TEXT, insertbackground=TEXT, relief="flat", width=22); password.pack(side="left", padx=6, ipady=5)
        role = tk.StringVar(value="user"); ttk.Combobox(userform, textvariable=role, values=("user", "admin"), state="readonly", width=8).pack(side="left", padx=4)
        def add_user():
            if self.user.get("role") != "admin": messagebox.showwarning("Users", "Only an administrator can create users.", parent=top); return
            try:
                users.create_user(uname.get().strip(), password.get(), role.get()); refresh_users(); uname.delete(0, "end"); password.delete(0, "end")
                messagebox.showinfo("Users", "Account created. The password verifier is stored locally; the password itself is not saved.", parent=top)
            except (AuthError, OSError) as exc: messagebox.showerror("Users", str(exc), parent=top)
        tk.Button(userform, text="Create user", command=add_user, bg=ACCENT, fg="#071014", relief="flat", padx=10).pack(side="left", padx=5)
        if self.user.get("role") != "admin":
            tk.Label(top, text="User creation is administrator-only. App registration is available to the current user in this prototype.", bg=BG, fg=WARN, font=("Segoe UI", 8)).pack(anchor="w", padx=18, pady=4)

    def launch_registered_app(self, app):
        if not app.get("enabled", True): return
        kind = app.get("kind", "python"); entry = app.get("entrypoint", "")
        try:
            if kind == "url":
                import webbrowser; webbrowser.open(entry)
            elif kind == "folder":
                path = Path(entry)
                if not path.exists(): raise FileNotFoundError(path)
                self.open_path(path)
            elif kind == "python":
                path = Path(entry)
                if not path.is_absolute(): path = (APP_DIR / path).resolve()
                if not path.is_file(): raise FileNotFoundError(path)
                if not messagebox.askyesno("Launch added app", f"Launch registered app '{app.get('name')}'?\n\n{path}\n\nOnly register scripts you trust."): return
                subprocess.Popen([sys.executable, str(path)], cwd=str(path.parent))
            else: raise ValueError("Unsupported app type")
            self._record_activity("registered_app_launched", "APP_REGISTRY")
        except (OSError, ValueError) as exc: messagebox.showerror("App registry", str(exc))

    def _log_close_error(self, exc):
        """Append the full error to DATA_ROOT/data/close_errors.log so failures can be diagnosed."""
        import datetime, traceback
        try:
            log = DATA_ROOT / "data" / "close_errors.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a", encoding="utf-8") as handle:
                handle.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {exc!r}\n")
                handle.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)) + "\n")
        except OSError:
            pass

    def _seal_vault(self):
        """Encrypt and close the vault. True = closed (saved, or deliberately abandoned).
        False = the user chose to keep DILARA open. A failed save can never trap the user."""
        while True:
            try:
                clean = self.vault.seal()
                break
            except (VaultError, OSError) as exc:
                self._log_close_error(exc)
                workspace = getattr(self.vault, "_session_dir", None)
                choice = messagebox.askyesnocancel(
                    "Vault could not be saved",
                    f"{exc}\n\n"
                    "YES  \u2013 try again\n"
                    "NO   \u2013 close anyway. This session's changes are NOT encrypted into the vault; "
                    f"they stay as plain files in:\n{workspace}\n"
                    "CANCEL \u2013 keep DILARA open")
                if choice is True:
                    continue
                if choice is None:
                    return False
                abandon = getattr(self.vault, "abandon", None)
                if abandon:
                    abandon()
                return True
        if clean is False:
            messagebox.showwarning("Vault", "Your vault was saved and encrypted.\n\nA few temporary files are still "
                                            "locked by another program (often a cloud-sync client or antivirus). "
                                            "They will be removed automatically the next time DILARA starts.")
        return True

    def sign_out(self):
        if not messagebox.askyesno("Sign out", f"Save and encrypt {self.user['username']}'s vault, then return to the login page?"):
            return
        if not self._prepare_close() or not self._seal_vault():
            return
        self._record_activity("user_signed_out", "SYSTEM")
        self._stop_wallpaper_animation()
        self.windows.clear()
        self.active = None
        self.root.protocol("WM_DELETE_WINDOW", self.root.destroy)   # the old desktop no longer owns the window
        for child in self.root.winfo_children(): child.destroy()
        AuthGate(self.root, self._enter_user)

    def _enter_user(self, user, password):
        vault = VaultManager(DATA_ROOT, user["username"], user.get("vault_id"))
        vault.unlock(password)
        for child in self.root.winfo_children(): child.destroy()
        DilaraApp(self.root, user, vault)

    def open_path(self, path):
        try:
            if sys.platform == "win32": os_start=["explorer.exe", str(path)]
            elif sys.platform == "darwin": os_start=["open", str(path)]
            else: os_start=["xdg-open", str(path)]
            subprocess.Popen(os_start)
        except OSError as exc: messagebox.showerror("DILARA", str(exc))

    def launch_kod8_side_app(self):
        ui_path = APP_DIR / "KOD8_ENC" / "kod8.py"
        if not ui_path.is_file():
            messagebox.showerror("KOD8", f"KOD8 side app not found:\n{ui_path}")
            return
        try:
            subprocess.Popen([sys.executable, str(ui_path)], cwd=str(ui_path.parent))
            self._record_activity("side_app_launched", "KOD8")
        except OSError as exc:
            messagebox.showerror("KOD8", f"Could not launch KOD8 side app:\n{exc}")

    def refresh_taskbar(self):
        if not hasattr(self, "task_buttons"): return
        for child in self.task_buttons.winfo_children(): child.destroy()
        for key, win in self.windows.items():
            color = ACCENT if win is self.active and not win.minimized else TEXT
            btn = tk.Button(self.task_buttons, text=key, command=win.restore, bg="#0c131c", fg=color,
                            activebackground=PANEL_2, activeforeground=ACCENT, relief="flat", bd=0,
                            padx=10, font=("Consolas", 8), cursor="hand2")
            btn.pack(side="left", fill="y", padx=1)

    def _load_state(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        try: self.saved_state = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError): self.saved_state = {}
        if not isinstance(self.saved_state, dict): self.saved_state = {}
   
    def _write_state_silently(self):
        if not self.vault.is_open:
            return   
        state = {"version": 2, "windows": {k: [w.x, w.y, w.w, w.h] for k, w in self.windows.items() if not w.minimized},
                 "wallpaper": {"color": self.wallpaper_color, "path": self.wallpaper_path},
                 "stack_keys": getattr(self.windows.get("STACK"), "stack_keys", [])}
        self.saved_state = state
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
        except OSError as exc:
            print(f"[DILARA state] {exc}", file=sys.stderr)

    def _restore_layout(self):
        # Only restore window geometry; never auto-launch operations or privileged sessions.
        for key, geo in self.saved_state.get("windows", {}).items():
            if key not in {m[0] for m in MODULES}: continue
            try:
                if key == "STACK":
                    keys = [k for k in self.saved_state.get("stack_keys", []) if k in {m[0] for m in MODULES} and k not in {"STACK", "D-LLM", "D-ARCADE"}]
                    if not keys: continue
                    self._create_stacked_window(keys, restoring=True)
                else:
                    self.open_module(key, restoring=True)
                win = self.windows[key]
                win.x, win.y = max(0, int(geo[0])), max(0, int(geo[1]))
                win.w, win.h = max(340, int(geo[2])), max(220, int(geo[3]))
                win.frame.place_configure(x=win.x, y=win.y, width=win.w, height=win.h)
            except (ValueError, TypeError, IndexError):
                pass

    def save_state(self):
        state = {"version": 2, "windows": {k: [w.x, w.y, w.w, w.h] for k, w in self.windows.items() if not w.minimized},
                 "wallpaper": {"color": self.wallpaper_color, "path": self.wallpaper_path},
                 "stack_keys": getattr(self.windows.get("STACK"), "stack_keys", [])}
        try:
            self.state_file.parent.mkdir(parents=True, exist_ok=True)
            self.state_file.write_text(json.dumps(state, indent=2), encoding="utf-8")
            messagebox.showinfo("DILARA", "Desktop layout saved. No module operations or privileged sessions are resumed automatically.")
        except OSError as exc:
            messagebox.showerror("DILARA", f"Could not save layout:\n{exc}")

    def about(self):
        messagebox.showinfo("DILARA // Status", "DILARA desktop environment\n\n• Local multi-user sign-in with PBKDF2 password verifiers\n• Per-user desktop layouts and resource registries\n• Discoverable app registry for future modules\n• Custom in-progress D-LLM core and no-network utility fallback\n• No boot animation and no automatic elevation\n\nPrototype limitation: local accounts are application-level, not Windows security principals.")

    def _tick_clock(self):
        import datetime
        self.clock.configure(text=datetime.datetime.now().strftime("%Y-%m-%d  %H:%M:%S"))
        self.root.after(1000, self._tick_clock)
    @staticmethod
    def _stop_process_tree(proc, timeout=6.0):
        """Stop a child process and everything it spawned, then wait until it is really gone."""
        if proc is None or proc.poll() is not None:
            return
        try:
            if sys.platform == "win32":
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                               timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                proc.terminate()
        except (OSError, subprocess.SubprocessError):
            try: proc.kill()
            except OSError: pass
        try: proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired: pass

    def _prepare_close(self):
        """Everything that has to happen before the vault is sealed. False = the user cancelled."""
        for win in list(self.windows.values()):
            if not win.confirm_unsaved():
                return False
        self._write_state_silently()   # layout and wallpaper are saved into the vault first
        self._stop_all_children()      # nothing may still hold files inside the vault
        return True

    def _stop_all_children(self):
        try:
            self._close_browser()
        except Exception as exc:
            self._log_close_error(exc)
        try:
            self._stop_vault_side_processes()
        except Exception as exc:
            self._log_close_error(exc)
        for session in list(self.terminal_sessions.values()):
            try:
                proc = session.get("process")
                if proc is not None:
                    self._stop_process_tree(proc)
            except Exception as exc:
                self._log_close_error(exc)
            session["process"] = None

    def _close_browser(self, grace=5.0):
        """Close DILARA Browser gently so it can flush its profile, then force-stop any leftovers."""
        import time
        proc = self.browser_adapter.process
        hwnd = self._embedded_browser_hwnd
        if proc is not None and proc.poll() is None:
            if hwnd and sys.platform == "win32":
                try:
                    import ctypes
                    from ctypes import wintypes
                    post = ctypes.windll.user32.PostMessageW
                    post.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                    post.restype = wintypes.BOOL
                    post(hwnd, 0x0010, 0, 0)          # WM_CLOSE
                    proc.wait(timeout=grace)
                except Exception:
                    pass
            self._stop_process_tree(proc)             # browser engine child processes included
            if sys.platform == "win32":
                time.sleep(0.3)                       # let Windows release the profile files
        self.browser_owner = None
        self._embedded_browser_hwnd = None
        self._embedded_browser_host = None

    def shutdown(self):
        if not messagebox.askyesno("DILARA", "Save your work, encrypt the user vault, then close DILARA?"):
            return
        if not self._prepare_close() or not self._seal_vault():
            return
        self._record_activity("session_ended", "SYSTEM")
        self._stop_wallpaper_animation()
        self.root.destroy()
class AuthGate:
    def __init__(self, root, on_success):
        self.root, self.on_success = root, on_success
        self.store = UserStore(USER_STORE_FILE)
        self.root.title("DILARA // Sign in")
        self.root.geometry("560x500"); self.root.minsize(480, 440); self.root.configure(bg=BG)
        self._build_setup() if not self.store.has_users() else self._build_login()

    def _clear(self):
        for child in self.root.winfo_children(): child.destroy()

    def _base(self, subtitle):
        self._clear()
        outer = tk.Frame(self.root, bg=BG, padx=42, pady=32); outer.pack(fill="both", expand=True)
        tk.Label(outer, text="DILARA", bg=BG, fg=TEXT, font=("Segoe UI", 28, "bold")).pack(anchor="w")
        tk.Label(outer, text="LOCAL DESKTOP ENVIRONMENT  /  5.0", bg=BG, fg=ACCENT, font=("Consolas", 9)).pack(anchor="w", pady=(0, 24))
        tk.Label(outer, text=subtitle, bg=BG, fg=MUTED, font=("Segoe UI", 10)).pack(anchor="w", pady=(0, 12))
        return outer

    def _field(self, parent, label, secret=False):
        tk.Label(parent, text=label, bg=BG, fg=MUTED, font=("Segoe UI", 9)).pack(anchor="w", pady=(8, 3))
        field = tk.Entry(parent, show="•" if secret else "", bg=PANEL_2, fg=TEXT, insertbackground=TEXT, relief="flat", font=("Segoe UI", 11))
        field.pack(fill="x", ipady=8); return field

    def _build_setup(self):
        outer = self._base("FIRST RUN  /  CREATE THE LOCAL ADMINISTRATOR")
        tk.Label(outer, text="No accounts exist yet. Create the first administrator account to initialize DILARA.", bg=BG, fg=TEXT, font=("Segoe UI", 9), wraplength=440, justify="left").pack(anchor="w")
        self.username = self._field(outer, "Administrator username")
        self.password = self._field(outer, "Password (minimum 10 characters)", True)
        self.confirm = self._field(outer, "Confirm password", True)
        self.error = tk.Label(outer, text="", bg=BG, fg="#ff7585", font=("Segoe UI", 9)); self.error.pack(anchor="w", pady=6)
        tk.Button(outer, text="Create administrator & enter DILARA", command=self._create_admin, bg=ACCENT, fg="#071014", relief="flat", padx=14, pady=10, font=("Segoe UI", 10, "bold")).pack(fill="x", pady=(6, 0))

    def _create_admin(self):
        if self.password.get() != self.confirm.get(): self.error.configure(text="Passwords do not match."); return
        try:
            user = self.store.create_user(self.username.get().strip(), self.password.get(), "admin")
            self.on_success(user, self.password.get())
        except (AuthError, VaultError, OSError) as exc: self.error.configure(text=str(exc))

    def _build_login(self):
        outer = self._base("SIGN IN  /  SELECT YOUR LOCAL USER ACCOUNT")
        self.username = self._field(outer, "Username")
        self.password = self._field(outer, "Password", True)
        self.error = tk.Label(outer, text="", bg=BG, fg="#ff7585", font=("Segoe UI", 9)); self.error.pack(anchor="w", pady=8)
        tk.Button(outer, text="Sign in", command=self._login, bg=ACCENT, fg="#071014", relief="flat", padx=14, pady=10, font=("Segoe UI", 10, "bold")).pack(fill="x")
        tk.Label(outer, text="Local application accounts · each user has separate layout and resource data", bg=BG, fg=MUTED, font=("Segoe UI", 8), wraplength=430).pack(anchor="w", pady=(16, 0))
        self.username.bind("<Return>", lambda _e: self.password.focus_set()); self.password.bind("<Return>", lambda _e: self._login()); self.username.focus_set()

    def _login(self):
        try: user = self.store.authenticate(self.username.get().strip(), self.password.get())
        except AuthError as exc: self.error.configure(text=str(exc)); return
        if not user: self.error.configure(text="Invalid username or password, or account disabled."); return
        try:
            self.on_success(user, self.password.get())
        except (VaultError, OSError) as exc:
            self.error.configure(text=str(exc))

def launch_application():
    root = tk.Tk()
    def enter(user, password):
        vault = VaultManager(DATA_ROOT, user["username"], user.get("vault_id"))
        vault.unlock(password)
        for child in root.winfo_children(): child.destroy()
        # The password is used to derive a session key, then is not retained by
        # the desktop object or written to configuration/container files.
        DilaraApp(root, user, vault)
    AuthGate(root, enter)
    root.mainloop()

def main(): launch_application()

if __name__ == "__main__":
    main()