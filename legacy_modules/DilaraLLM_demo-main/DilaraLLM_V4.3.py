import os
import json
import threading
import tkinter as tk
from tkinter import scrolledtext, simpledialog, messagebox, ttk
from pathlib import Path
from datetime import datetime
import random
import re
import webbrowser

try:
    from google import genai
    from google.genai import types
    GENAI_OK = True
except ImportError:
    GENAI_OK = False
    print("[WARN] google-genai package is missing.")

try:
    import pyttsx3
    TTS_OK = True
except ImportError as e:
    TTS_OK = False
    print(f"[WARN] pyttsx3 unavailable: {e}")

# ─────────────────────────────────────────────
#  1. DIALOG ROUTER
# ─────────────────────────────────────────────
class DialogBase:
    """Keyword-intent router for D.I.L.A.R.A."""
    def __init__(self, username="Fatih"):
        self.username = username
        self.greetings = [
            f"Rise and shine, {username}! The universe isn't gonna debug itself.",
            "Remember: in a sea of algorithms, stay curious.",
            "Ah, another day in the simulation. Let's make it glitch beautifully.",
            f"Welcome back, {username}. Systems nominal. Coffee optional.",
            "The network is buzzing. Let's see what we can break... I.. I mean, fix today."
        ]
        self.responses = {
            ("hi", "hello", "greetings", "howdy", "hey"): {
                "text": [
                    "Signal received. What do you need?",
                    "Hey! Somebody finally remembers I exist.",
                    "Oh hey. Took you long enough."
                ]
            },
            ("what time", "current time", "what's the time"): {
                "text": ["__TIME__"], "intent": "time"
            },
            ("what day", "today's date", "what date", "current date"): {
                "text": ["__DATE__"]
            },
            ("who is admin", "admin", "who am i"): {
                "text": [f"Admin is {self.username}"]
            },
            ("exit", "quit", "bye", "shutdown", "close"): {
                "text": [
                    "Powering down. Don't be a stranger.",
                    "Signing off. Stay safe out there."
                ],
                "intent": "exit"
            },
        }

    def greet(self):
        return random.choice(self.greetings)

    def reply(self, user_input):
        q = (user_input or "").lower().strip()
        for keys, payload in self.responses.items():
            key_list = keys if isinstance(keys, tuple) else (keys,)
            if any(k in q for k in key_list):
                text = random.choice(payload["text"])
                text = text.replace("__TIME__", datetime.now().strftime("%H:%M:%S"))
                text = text.replace("__DATE__", datetime.now().strftime("%A, %d %B %Y"))
                return {"text": text, "intent": payload.get("intent"), "matched": True}
        return {"text": None, "intent": None, "matched": False}

# ─────────────────────────────────────────────
#  2. EVALUATION ENGINE (AWARD ENGINE)
# ─────────────────────────────────────────────
class AwardEngine:
    DEPTH_MARKERS = [
        "because", "therefore", "however", "implies", "given that",
        "follows from", "proof", "theorem", "axiom", "conjecture",
        "hypothesis", "consider", "assume", "derive",
        "compose", "specialize", "quantify", "prove",
        "[theorem]", "[conjecture]", "[compose]", "[specialize]",
        "[quantify]", "[prove]", "theorem:", "conjecture:",
    ]
    
    GROUND_RX = re.compile(
        r'\d+(\.\d+)?\s*(mpa|kg|mm|cm|rpm|v\b|hz|ghz|ms|kb|mb|gb)?'
        r'|unece|r100|al-60|fea|lidar|raspberry|catia|peano'
        r'|gguf|ollama|cuda|llama|tensor',
        re.IGNORECASE
    )
    
    ACTION_WORDS = [
        "compose", "specialize", "quantify", "prove",
        "[compose]", "[specialize]", "[quantify]", "[prove]",
    ]

    def __init__(self, weights=None):
        self.weights = weights or {
            "novelty": 10.0, "parsimony": 0.5,
            "depth": 5.0, "grounding": 8.0, "action": 3.0,
        }
        self.seen_topics   = set()
        self.theorems      = []
        self.conjectures   = []
        self.score_history = []

    def _topics(self, text):
        words = re.findall(
            r'\b[A-Z][a-zA-Z]{3,}\b'
            r'|\b(theorem|proof|axiom|logic|chassis|safety|carrier|'
            r'encryption|llm|catia|bursa|unece|lidar|ollama|llama)\b',
            text, re.IGNORECASE
        )
        return {(w[0] if w[0] else w).lower() for w in words if (w[0] if w[0] else w)}

    def evaluate(self, user_prompt, ai_response):
        resp_lower = ai_response.lower()
        words      = ai_response.split()
        score      = 0.0
        breakdown  = []

        new = self._topics(user_prompt + " " + ai_response) - self.seen_topics
        if new:
            nov = self.weights["novelty"] * min(len(new), 3)
            score += nov
            self.seen_topics |= new
            breakdown.append((f"NOVELTY +{nov:.1f}", "pos"))
        else:
            score -= 3
            breakdown.append(("DUPLICATE -3", "neg"))

        steps = max(0, len(words) // 80 - 1)
        if steps > 0:
            pen = steps * self.weights["parsimony"]
            score -= pen
            breakdown.append((f"VERBOSE -{pen:.1f}", "neg"))
        else:
            score += 2
            breakdown.append(("CONCISE +2", "pos"))

        hits = sum(1 for m in self.DEPTH_MARKERS if m in resp_lower)
        if hits >= 4:
            score += self.weights["depth"]
            breakdown.append((f"DEPTH +{self.weights['depth']:.0f}", "pos"))
        elif hits >= 2:
            d = round(self.weights["depth"] / 2, 1)
            score += d
            breakdown.append((f"DEPTH +{d}", "neu"))
        elif hits == 0:
            score -= 2
            breakdown.append(("NO DEPTH -2", "neg"))

        gh = len(self.GROUND_RX.findall(ai_response))
        if gh >= 4:
            score += self.weights["grounding"]
            breakdown.append((f"GROUNDED +{self.weights['grounding']:.0f}", "pos"))
        elif gh >= 1:
            g = round(self.weights["grounding"] / 3, 1)
            score += g
            breakdown.append((f"PARTIAL GND +{g}", "neu"))

        ah = sum(1 for a in self.ACTION_WORDS if a in resp_lower)
        if ah > 0:
            a = ah * self.weights["action"]
            score += a
            breakdown.append((f"ACTIONS×{ah} +{a:.0f}", "pos"))

        if "[theorem]" in resp_lower or "theorem:" in resp_lower:
            score += 5; breakdown.append(("THEOREM TAG +5", "pos"))
        if "[conjecture]" in resp_lower or "conjecture:" in resp_lower:
            score += 3; breakdown.append(("CONJECTURE TAG +3", "neu"))

        score = round(score, 1)
        self.score_history.append(score)

        snip = ai_response[:100].replace("\n", " ") + ("…" if len(ai_response) > 100 else "")
        promotion = None
        ts = datetime.now().strftime("%H:%M:%S")
        
        if score >= 15:
            entry = {"type": "THEOREM",    "text": snip, "score": score, "ts": ts}
            self.theorems.append(entry);    promotion = entry
        elif score >= 5:
            entry = {"type": "CONJECTURE", "text": snip, "score": score, "ts": ts}
            self.conjectures.append(entry); promotion = entry

        return {"score": score, "breakdown": breakdown, "promotion": promotion}


# ─────────────────────────────────────────────
#  3. VOICE MANAGER (TTS)
# ─────────────────────────────────────────────
class VoiceManager:
    def __init__(self, voices_dir="./voices"):
        self.voices_dir      = Path(voices_dir)
        self.custom_sets     = {}
        self.engine          = None
        self.installed_voices= []
        self.available_names = []
        self.active_name     = None
        self.active_rate     = None
        self.active_volume   = None

        if not TTS_OK:
            return
        
        self.engine = pyttsx3.init()
        self._load_installed()
        self._load_custom_sets()
        self._compose_names()
        self._set_default()

    def _load_installed(self):
        try:
            self.installed_voices = self.engine.getProperty("voices") or []
        except Exception as e:
            print("[VoiceManager]", e)

    def _load_custom_sets(self):
        if not self.voices_dir.exists():
            return
        for child in self.voices_dir.iterdir():
            if child.is_dir():
                meta_path = child / "voice.json"
                if meta_path.exists():
                    try:
                        data = json.loads(meta_path.read_text(encoding="utf-8"))
                        self.custom_sets[data.get("name") or child.name] = data
                    except Exception as e:
                        print(f"[VoiceManager] {meta_path}: {e}")

    def _compose_names(self):
        names = list(self.custom_sets.keys())
        for v in self.installed_voices:
            names.append(f"OS::{getattr(v,'name',None) or getattr(v,'id','Unknown')}")
        self.available_names = names

    def _set_default(self):
        if self.available_names:
            self.set_voice(self.available_names[0])

    def set_voice(self, display_name):
        if not TTS_OK or not self.engine:
            return
        self.active_name = display_name
        if display_name in self.custom_sets:
            meta = self.custom_sets[display_name]
            target = (meta.get("match_name_contains") or "").lower()
            if target:
                for v in self.installed_voices:
                    nm = (getattr(v, "name", "") or getattr(v, "id", "")).lower()
                    if target in nm:
                        try: self.engine.setProperty("voice", v.id)
                        except: pass
                        break
            if meta.get("rate"):     self.set_rate(int(meta["rate"]))
            if meta.get("volume") is not None: self.set_volume(float(meta["volume"]))
            return
        
        if display_name.startswith("OS::"):
            vname = display_name[4:]
            for v in self.installed_voices:
                nm = getattr(v, "name", None) or getattr(v, "id", "")
                if nm == vname:
                    try: self.engine.setProperty("voice", v.id)
                    except: pass
                    break

    def set_rate(self, rate):
        self.active_rate = rate
        if TTS_OK and self.engine:
            try: self.engine.setProperty("rate", rate)
            except: pass

    def set_volume(self, vol):
        self.active_volume = vol
        if TTS_OK and self.engine:
            try: self.engine.setProperty("volume", vol)
            except: pass

    def speak_async(self, text):
        if not TTS_OK or not self.engine:
            return
        clean_text = text.replace("*", "").replace("#", "")
        def _run():
            try:
                self.engine.say(clean_text)
                self.engine.runAndWait()
            except Exception as e:
                print("[VoiceManager] TTS:", e)
        threading.Thread(target=_run, daemon=True).start()


# ─────────────────────────────────────────────
#  4. GEMINI AI CLIENT & GROUNDING HELPERS
# ─────────────────────────────────────────────
class GeminiAIClient:
    def __init__(self, model="gemini-3.8-flash", api_key=None, enable_grounding=True):
#   def __init__(self, model="gemini-2.5-flash", api_key=None, enable_grounding=True):
# fix: model issues... 
        self.model = model
        self.enable_grounding = enable_grounding
        try:
            if not GENAI_OK:
                raise ImportError("google-genai not installed")
            self.client = genai.Client(api_key=api_key)
            self.available = True
        except Exception as e:
            self.available = False
            print(f"[WARN] Failed to initialize Gemini Client: {e}")

    def chat(self, messages, system="", temperature=0.7, stream_callback=None) -> tuple:
        if not self.available:
            raise RuntimeError("google-genai library not installed.")

        formatted_contents = []
        for msg in messages:
            role = "user" if msg.get("role") == "user" else "model"
            formatted_contents.append(
                types.Content(
                    role=role,
                    parts=[types.Part.from_text(text=msg.get("content", ""))]
                )
            )

        tools = [{"google_search": {}}] if self.enable_grounding else None
        config = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=system if system else None,
            tools=tools,
        )

        full_text = []
        last_response = None
        
        try:
            if stream_callback:
                response_stream = self.client.models.generate_content_stream(
                    model=self.model,
                    contents=formatted_contents,
                    config=config
                )
                for chunk in response_stream:
                    if chunk.text:
                        full_text.append(chunk.text)
                        stream_callback(chunk.text)
                    last_response = chunk
            else:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=formatted_contents,
                    config=config
                )
                if response.text:
                    full_text.append(response.text)
                last_response = response
        except Exception as e:
            raise RuntimeError(f"Gemini API Error: {str(e)}")

        raw_text = "".join(full_text)
        metadata = last_response.candidates[0].grounding_metadata if (last_response and last_response.candidates) else None
        
        return raw_text, metadata

def extract_grounding_sources(metadata) -> dict:
    sources = []
    queries = []
    if not metadata:
        return {"queries": queries, "sources": sources}
    
    try:
        if hasattr(metadata, "web_search_queries") and metadata.web_search_queries:
            queries = metadata.web_search_queries
            
        if hasattr(metadata, "grounding_chunks") and metadata.grounding_chunks:
            for chunk in metadata.grounding_chunks:
                if hasattr(chunk, "web") and chunk.web:
                    title = getattr(chunk.web, "title", "Web Source")
                    uri = getattr(chunk.web, "uri", "#")
                    if uri and uri not in [s["uri"] for s in sources]:
                        sources.append({"title": title, "uri": uri})
    except Exception as e:
        print(f"[Parsing Error]: {e}")
        
    return {"queries": queries, "sources": sources}

def inject_inline_citations(text: str, metadata) -> str:
    if not metadata or not hasattr(metadata, "grounding_supports") or not metadata.grounding_supports:
        return text

    supports = metadata.grounding_supports
    insertions = []

    for support in supports:
        if hasattr(support, "segment") and hasattr(support, "grounding_chunk_indices"):
            seg = support.segment
            chunk_indices = support.grounding_chunk_indices
            
            if seg and hasattr(seg, "end_index") and chunk_indices:
                cite_nums = [str(idx + 1) for idx in chunk_indices]
                cite_str = "".join([f"[{n}]" for n in cite_nums])
                insertions.append((seg.end_index, cite_str))

    if not insertions:
        return text

    insertions.sort(key=lambda x: x[0], reverse=True)
    text_chars = list(text)
    
    for end_idx, cite_str in insertions:
        if end_idx <= len(text_chars):
            text_chars.insert(end_idx, f" {cite_str}")

    return "".join(text_chars)


# ─────────────────────────────────────────────
#  5. UI COMPONENTS (Tooltips, Sidebar)
# ─────────────────────────────────────────────
class CitationToolTip:
    def __init__(self, text_widget, tip_text):
        self.text_widget = text_widget
        self.tip_text = tip_text
        self.tip_window = None

    def show(self, event):
        if self.tip_window:
            return
        x = event.x_root + 15
        y = event.y_root + 10
        
        self.tip_window = tw = tk.Toplevel(self.text_widget)
        tw.wm_overrideredirect(True)
        tw.wm_geometry(f"+{x}+{y}")
        
        label = tk.Label(
            tw, text=self.tip_text, background="#0c1218", foreground="#66FFCC", 
            relief="solid", borderwidth=1, font=("Courier New", 9),
            padx=8, pady=6, justify="left", wraplength=350
        )
        label.pack(side="top", fill="both", expand=True)

    def hide(self, event):
        if self.tip_window:
            self.tip_window.destroy()
            self.tip_window = None

def insert_text_with_tooltips_and_links(text_widget, text, sources):
    pattern = re.compile(r"\[(\d+(?:,\s*\d+)*)\]")
    last_idx = 0
    
    for match in pattern.finditer(text):
        start, end = match.span()
        if start > last_idx:
            text_widget.insert(tk.END, text[last_idx:start])
            
        cite_start_pos = text_widget.index(tk.INSERT)
        cite_text = match.group(0)
        text_widget.insert(tk.END, cite_text)
        cite_end_pos = text_widget.index(tk.INSERT)
        
        cite_content = match.group(1)
        nums = [n.strip() for n in cite_content.split(",")]
        
        for num_str in nums:
            try:
                chunk_index = int(num_str) - 1
                if 0 <= chunk_index < len(sources):
                    src_item = sources[chunk_index]
                    target_url = src_item["uri"]
                    src_title = src_item["title"]
                    
                    tag_name = f"cite_link_{id(text_widget)}_{start}_{num_str}"
                    text_widget.tag_add(tag_name, f"{cite_start_pos} + 1c", f"{cite_end_pos} - 1c")
                    text_widget.tag_config(tag_name, foreground="#00b4ff", underline=True)
                    
                    tip_msg = f"Source [{num_str}]: {src_title}\n{target_url}"
                    tooltip = CitationToolTip(text_widget, tip_msg)
                    
                    text_widget.tag_bind(tag_name, "<Enter>", lambda e, tp=tooltip: (tp.show(e), text_widget.config(cursor="hand2")))
                    text_widget.tag_bind(tag_name, "<Leave>", lambda e, tp=tooltip: (tp.hide(e), text_widget.config(cursor="")))
                    text_widget.tag_bind(tag_name, "<Button-1>", lambda e, u=target_url: webbrowser.open(u))
            except ValueError:
                pass
        last_idx = end
        
    if last_idx < len(text):
        text_widget.insert(tk.END, text[last_idx:])
    text_widget.insert(tk.END, "\n")
    text_widget.see(tk.END)

class GroundingSidebar(tk.Frame):
    def __init__(self, parent, width=320, **kwargs):
        super().__init__(parent, bg="#0c1218", width=width, relief="solid", bd=1, **kwargs)
        self.pack_propagate(False)

        header_frame = tk.Frame(self, bg="#111a14", height=40)
        header_frame.pack(fill="x", side="top")
        
        lbl_title = tk.Label(header_frame, text="🌐 GROUNDING INTEL", bg="#111a14", fg="#66FFCC", font=("Courier New", 11, "bold"))
        lbl_title.pack(side="left", padx=10, pady=8)

        self.canvas = tk.Canvas(self, bg="#0c1218", highlightthickness=0, borderwidth=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        
        self.scroll_frame = tk.Frame(self.canvas, bg="#0c1218")
        self.scroll_frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        
        self.canvas.create_window((0, 0), window=self.scroll_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.reset_panel()

    def reset_panel(self, status_msg="Awaiting live search queries..."):
        for child in self.scroll_frame.winfo_children():
            child.destroy()
        placeholder = tk.Label(self.scroll_frame, text=status_msg, bg="#0c1218", fg="#4a7060", font=("Courier New", 9, "italic"), wraplength=280, justify="left")
        placeholder.pack(anchor="w", padx=12, pady=12)

    def render_grounding_data(self, grounding_data: dict):
        for child in self.scroll_frame.winfo_children():
            child.destroy()

        queries = grounding_data.get("queries", [])
        sources = grounding_data.get("sources", [])

        if queries:
            q_box = tk.Frame(self.scroll_frame, bg="#111a14", relief="flat", bd=1)
            q_box.pack(fill="x", padx=8, pady=(8, 4))
            lbl_q_head = tk.Label(q_box, text="EXECUTED QUERIES:", bg="#111a14", fg="#9ADFD0", font=("Courier New", 8, "bold"))
            lbl_q_head.pack(anchor="w", padx=6, pady=(4, 2))
            for q in queries:
                q_badge = tk.Label(q_box, text=f"🔍 {q}", bg="#1a2e28", fg="#E5FFE5", font=("Courier New", 8), anchor="w", padx=4, pady=2)
                q_badge.pack(fill="x", padx=6, pady=2)

        if not sources:
            self.reset_panel("Response generated without external web grounding.")
            return

        lbl_src_head = tk.Label(self.scroll_frame, text=f"SOURCES RETRIEVED ({len(sources)}):", bg="#0c1218", fg="#66FFCC", font=("Courier New", 9, "bold"))
        lbl_src_head.pack(anchor="w", padx=8, pady=(8, 4))

        for idx, src in enumerate(sources, start=1):
            self._create_source_card(idx, src["title"], src["uri"])

    def _create_source_card(self, index: int, title: str, uri: str):
        card = tk.Frame(self.scroll_frame, bg="#0c1218", highlightbackground="#1a2e28", highlightthickness=1)
        card.pack(fill="x", padx=8, pady=4)
        top_row = tk.Frame(card, bg="#0c1218")
        top_row.pack(fill="x", padx=6, pady=(6, 2))

        lbl_num = tk.Label(top_row, text=f"[{index}]", bg="#1a2e28", fg="#66FFCC", font=("Courier New", 8, "bold"), padx=4)
        lbl_num.pack(side="left")

        display_title = title if len(title) <= 32 else title[:29] + "..."
        lbl_title = tk.Label(top_row, text=display_title, bg="#0c1218", fg="#FFFFFF", font=("MS PGothic", 9, "bold"), anchor="w")
        lbl_title.pack(side="left", padx=6, fill="x", expand=True)

        display_uri = uri.replace("https://", "").replace("http://", "").split("/")[0]
        lbl_uri = tk.Label(card, text=f"🔗 {display_uri}", bg="#0c1218", fg="#00b4ff", font=("Courier New", 8, "underline"), cursor="hand2", anchor="w")
        lbl_uri.pack(fill="x", padx=6, pady=(0, 6))

        def open_link(e): webbrowser.open(uri)
        def on_enter(e):
            for w in (card, top_row, lbl_title, lbl_uri): w.configure(bg="#111a14")
        def on_leave(e):
            for w in (card, top_row, lbl_title, lbl_uri): w.configure(bg="#0c1218")

        for widget in (card, top_row, lbl_title, lbl_uri, lbl_num):
            widget.bind("<Button-1>", open_link)
            widget.bind("<Enter>", on_enter)
            widget.bind("<Leave>", on_leave)


# ─────────────────────────────────────────────
#  6. MAIN APPLICATION LOOP
# ─────────────────────────────────────────────
class DilaraApp:
    def __init__(self, root):
        self.root = root
        self.root.title("D.I.L.A.R.A. Core v2.0 - Gemini Grounding Workbench")
        self.root.geometry("1280x800")
        self.root.configure(bg="#080c10")
        
        self._ensure_api_key()
        self.ai_client = GeminiAIClient(model="gemini-3.8-flash", enable_grounding=True)
#       self.ai_client = GeminiAIClient(model="gemini-2.5-flash", enable_grounding=True)
# fix: model issues
        self.award_engine = AwardEngine()
        self.dialog_base = DialogBase(username="Fatih")
        self.voice_manager = VoiceManager()

        self._build_ui()
        self._configure_tags()
        self._startup_greeting()

    def _ensure_api_key(self):
        if not os.environ.get("GEMINI_API_KEY"):
            self.root.withdraw()
            api_key = simpledialog.askstring("API Key Required", "Enter your Google Gemini API Key:", show="*")
            if not api_key:
                messagebox.showerror("Initialization Failed", "An API Key is required to run D.I.L.A.R.A.")
                self.root.destroy()
                exit()
            os.environ["GEMINI_API_KEY"] = api_key.strip()
            self.root.deiconify()

    def _startup_greeting(self):
        greeting = self.dialog_base.greet()
        self.chat_area.insert(tk.END, f"D.I.L.A.R.A.: {greeting}\\n")
        self.voice_manager.speak_async(greeting)

    def _configure_tags(self):
        self.chat_area.tag_config("score_hud", foreground="#4a7060", font=("Courier New", 9))
        self.chat_area.tag_config("score_pos", foreground="#39ff14", font=("Courier New", 9, "bold"))
        self.chat_area.tag_config("score_neg", foreground="#ff4455", font=("Courier New", 9, "bold"))
        self.chat_area.tag_config("score_neu", foreground="#00b4ff", font=("Courier New", 9))
        self.chat_area.tag_config("sys_text", foreground="#9ADFD0", font=("MS PGothic", 10, "italic"))

    def _build_ui(self):
        self.sidebar = GroundingSidebar(self.root, width=320)
        self.sidebar.pack(side="right", fill="y", padx=(2, 0))

        main_frame = tk.Frame(self.root, bg="#080c10")
        main_frame.pack(side="left", fill="both", expand=True, padx=8, pady=8)

        self.chat_area = scrolledtext.ScrolledText(
            main_frame, bg="#0c1218", fg="#E5FFE5", font=("MS PGothic", 10),
            insertbackground="#66FFCC", relief="solid", bd=1
        )
        self.chat_area.pack(fill="both", expand=True, pady=(0, 8))

        entry_frame = tk.Frame(main_frame, bg="#080c10")
        entry_frame.pack(fill="x", side="bottom")

        self.user_entry = tk.Entry(
            entry_frame, bg="#111a14", fg="#FFFFFF", font=("MS PGothic", 10),
            insertbackground="#66FFCC", relief="solid", bd=1
        )
        self.user_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.user_entry.bind("<Return>", lambda e: self.send_message())

        btn_send = tk.Button(
            entry_frame, text="TRANSMIT", bg="#1a2e28", fg="#66FFCC",
            font=("Courier New", 9, "bold"), command=self.send_message, relief="flat"
        )
        btn_send.pack(side="right")

    def send_message(self):
        text = self.user_entry.get().strip()
        if not text:
            return

        self.user_entry.delete(0, tk.END)
        self.chat_area.insert(tk.END, f"\\nFatih: {text}\\n")
        self.chat_area.see(tk.END)

        dialog_res = self.dialog_base.reply(text)
        if dialog_res["matched"]:
            self.chat_area.insert(tk.END, f"D.I.L.A.R.A.: {dialog_res['text']}\\n", "sys_text")
            self.chat_area.see(tk.END)
            self.voice_manager.speak_async(dialog_res["text"])
            
            if dialog_res["intent"] == "exit":
                self.root.after(1500, self.root.destroy)
            return

        self.sidebar.reset_panel(status_msg="⚡ Querying Google Search grounding engine...")
        threading.Thread(target=self._process_ai_response, args=(text,), daemon=True).start()

    def _process_ai_response(self, prompt: str):
        try:
            raw_text, metadata = self.ai_client.chat(
                messages=[{"role": "user", "content": prompt}],
                system="You are D.I.L.A.R.A. — dry wit, precise, engineering-focused.",
                temperature=0.7
            )

            eval_result = self.award_engine.evaluate(prompt, raw_text)
            final_text = inject_inline_citations(raw_text, metadata)
            grounding_data = extract_grounding_sources(metadata)
            sources = grounding_data.get("sources", [])

            self.root.after(0, self._update_ui_success, final_text, sources, grounding_data, eval_result, raw_text)

        except Exception as e:
            self.root.after(0, self._update_ui_error, str(e))

    def _update_ui_success(self, final_text: str, sources: list, grounding_data: dict, eval_result: dict, raw_text: str):
        self.chat_area.insert(tk.END, "D.I.L.A.R.A.: ")
        insert_text_with_tooltips_and_links(self.chat_area, final_text, sources)
        self.sidebar.render_grounding_data(grounding_data)
        self._render_award_hud(eval_result)
        self.voice_manager.speak_async(raw_text)

    def _render_award_hud(self, eval_result: dict):
        self.chat_area.insert(tk.END, "\\n[SYS_EVAL] ", "score_hud")
        self.chat_area.insert(tk.END, f"SCORE: {eval_result['score']} | ", "score_hud")
        
        for idx, (reason, polarity) in enumerate(eval_result["breakdown"]):
            tag = f"score_{polarity}"
            self.chat_area.insert(tk.END, f"[{reason}] ", tag)
            
        if eval_result.get("promotion"):
            promo_type = eval_result["promotion"]["type"]
            self.chat_area.insert(tk.END, f" >> {promo_type} LOGGED", "score_pos")
            
        self.chat_area.insert(tk.END, "\\n")
        self.chat_area.see(tk.END)

    def _update_ui_error(self, err_msg: str):
        self.chat_area.insert(tk.END, f"[SYSTEM ERROR]: {err_msg}\\n")
        self.sidebar.reset_panel(status_msg="⚠️ Grounding failed due to API error.")

if __name__ == "__main__":
    root = tk.Tk()
    app = DilaraApp(root)
    root.mainloop()