# dilara_core_v2.py
import tkinter as tk
from tkinter import scrolledtext
import threading

# Import our modular components
from dilara_ai import GeminiAIClient, extract_grounding_sources, inject_inline_citations
from dilara_ui import GroundingSidebar, insert_text_with_tooltips_and_links
from dilara_eval import AwardEngine  # <-- New Import

class DilaraApp:
    def __init__(self, root):
        self.root = root
        self.root.title("D.I.L.A.R.A. Core v2.0 - Gemini Grounding Workbench")
        self.root.geometry("1280x800")
        self.root.configure(bg="#080c10")

        self.ai_client = GeminiAIClient(model="gemini-2.5-flash", enable_grounding=True)
        self.award_engine = AwardEngine()  # <-- Initialize Award Engine

        self._build_ui()
        self._configure_tags()

    def _configure_tags(self):
        # Setup color tags for the AwardEngine HUD output
        self.chat_area.tag_config("score_hud", foreground="#4a7060", font=("Courier New", 9))
        self.chat_area.tag_config("score_pos", foreground="#39ff14", font=("Courier New", 9, "bold"))
        self.chat_area.tag_config("score_neg", foreground="#ff4455", font=("Courier New", 9, "bold"))
        self.chat_area.tag_config("score_neu", foreground="#00b4ff", font=("Courier New", 9))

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
        self.chat_area.insert(tk.END, f"\nFatih: {text}\n")
        self.chat_area.see(tk.END)

        self.sidebar.reset_panel(status_msg="⚡ Querying Google Search grounding engine...")
        threading.Thread(target=self._process_ai_response, args=(text,), daemon=True).start()

    def _process_ai_response(self, prompt: str):
        try:
            raw_text, metadata = self.ai_client.chat(
                messages=[{"role": "user", "content": prompt}],
                system="You are D.I.L.A.R.A. — dry wit, precise, engineering-focused.",
                temperature=0.7
            )

            # 1. Run the heuristic evaluation on the raw response
            eval_result = self.award_engine.evaluate(prompt, raw_text)

            # 2. Inject grounding citations
            final_text = inject_inline_citations(raw_text, metadata)
            grounding_data = extract_grounding_sources(metadata)
            sources = grounding_data.get("sources", [])

            # 3. Push to UI
            self.root.after(0, self._update_ui_success, final_text, sources, grounding_data, eval_result)

        except Exception as e:
            self.root.after(0, self._update_ui_error, str(e))

    def _update_ui_success(self, final_text: str, sources: list, grounding_data: dict, eval_result: dict):
        # Render AI text and citations
        self.chat_area.insert(tk.END, "D.I.L.A.R.A.: ")
        insert_text_with_tooltips_and_links(self.chat_area, final_text, sources)
        
        # Render Grounding Sidebar
        self.sidebar.render_grounding_data(grounding_data)

        # Inject the AwardEngine HUD at the bottom of the response
        self._render_award_hud(eval_result)

    def _render_award_hud(self, eval_result: dict):
        self.chat_area.insert(tk.END, "\n[SYS_EVAL] ", "score_hud")
        self.chat_area.insert(tk.END, f"SCORE: {eval_result['score']} | ", "score_hud")
        
        for idx, (reason, polarity) in enumerate(eval_result["breakdown"]):
            tag = f"score_{polarity}"
            self.chat_area.insert(tk.END, f"[{reason}] ", tag)
            
        if eval_result.get("promotion"):
            promo_type = eval_result["promotion"]["type"]
            self.chat_area.insert(tk.END, f" >> {promo_type} LOGGED", "score_pos")
            
        self.chat_area.insert(tk.END, "\n")
        self.chat_area.see(tk.END)

    def _update_ui_error(self, err_msg: str):
        self.chat_area.insert(tk.END, f"[SYSTEM ERROR]: {err_msg}\n")
        self.sidebar.reset_panel(status_msg="⚠️ Grounding failed due to API error.")

if __name__ == "__main__":
    root = tk.Tk()
    app = DilaraApp(root)
    root.mainloop()