import os
import sys
import time
import threading
import subprocess
import webbrowser
import tkinter as tk
from tkinter import scrolledtext
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
VENV_DIR = BASE_DIR / ".venv"
VENV_PYTHON = VENV_DIR / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQ_FILE = BASE_DIR / "requirements.txt"

API_HOST = "127.0.0.1"
API_PORT = "8000"
SWAGGER_URL = f"http://{API_HOST}:{API_PORT}/docs"


class SmartBricksLauncher:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SmartBricks - KI & OneDrive Launcher")
        self.root.geometry("760x520")
        self.root.configure(bg="#1e1e1e")

        self.api_process = None
        self.bridge_process = None
        self.is_running = False

        self._build_ui()
        self.log(f"Arbeitsverzeichnis: {BASE_DIR}")
        self.log(f"Aktiver System-Interpreter: {sys.executable}")
        self.log("Bereit. Klicke auf 'ALLES STARTEN'.")
        self.log("-" * 70)

    def _build_ui(self):
        header = tk.Frame(self.root, bg="#1e1e1e")
        header.pack(fill=tk.X, padx=15, pady=(12, 8))

        title_lbl = tk.Label(
            header,
            text="SmartBricks Control Center (YOLOv11m + FastAPI + OneDrive)",
            font=("Segoe UI", 12, "bold"),
            fg="#ffffff",
            bg="#1e1e1e",
        )
        title_lbl.pack(side=tk.LEFT)

        btn_frame = tk.Frame(self.root, bg="#1e1e1e")
        btn_frame.pack(fill=tk.X, padx=15, pady=6)

        self.start_btn = tk.Button(
            btn_frame,
            text="ALLES STARTEN",
            command=self.start_all_thread,
            bg="#28a745",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            padx=16,
            pady=6,
            relief=tk.FLAT,
            cursor="hand2",
        )
        self.start_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.stop_btn = tk.Button(
            btn_frame,
            text="ALLES STOPPEN",
            command=self.stop_all,
            bg="#dc3545",
            fg="white",
            font=("Segoe UI", 10, "bold"),
            padx=16,
            pady=6,
            relief=tk.FLAT,
            state=tk.DISABLED,
            cursor="hand2",
        )
        self.stop_btn.pack(side=tk.LEFT, padx=(0, 10))

        self.docs_btn = tk.Button(
            btn_frame,
            text="Swagger UI öffnen (/docs)",
            command=lambda: webbrowser.open(SWAGGER_URL),
            bg="#007bff",
            fg="white",
            font=("Segoe UI", 10),
            padx=14,
            pady=6,
            relief=tk.FLAT,
            cursor="hand2",
        )
        self.docs_btn.pack(side=tk.RIGHT)

        self.log_box = scrolledtext.ScrolledText(
            self.root,
            wrap=tk.WORD,
            font=("Consolas", 9),
            bg="#121212",
            fg="#e0e0e0",
            insertbackground="white",
            relief=tk.FLAT,
        )
        self.log_box.pack(fill=tk.BOTH, expand=True, padx=15, pady=(6, 15))

    def log(self, message: str):
        def _append():
            self.log_box.insert(tk.END, message + "\n")
            self.log_box.see(tk.END)

        self.root.after(0, _append)

    def ensure_venv(self) -> str:
        """Prüft auf lokale .venv und richtet sie bei Bedarf inkl. requirements.txt automatisch ein."""
        if VENV_PYTHON.exists():
            self.log(f"[SYSTEM] Lokale .venv gefunden: {VENV_PYTHON}")
            return str(VENV_PYTHON)

        self.log("[SETUP] Keine lokale .venv gefunden. Erstelle virtuelle Umgebung (einmalig)...")
        subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], cwd=str(BASE_DIR), check=True)

        if REQ_FILE.exists():
            self.log("[SETUP] Installiere Pakete aus requirements.txt (bitte ca. 1–2 Min. warten)...")
            subprocess.run(
                [str(VENV_PYTHON), "-m", "pip", "install", "--upgrade", "pip"],
                cwd=str(BASE_DIR),
                check=True,
            )
            req_proc = subprocess.Popen(
                [str(VENV_PYTHON), "-m", "pip", "install", "-r", str(REQ_FILE)],
                cwd=str(BASE_DIR),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            for line in req_proc.stdout:
                clean = line.strip()
                if clean:
                    self.log(f"[PIP] {clean}")
            req_proc.wait()
            if req_proc.returncode != 0:
                raise RuntimeError("Installation der requirements.txt fehlgeschlagen.")

        self.log("[SETUP] Virtuelle Umgebung erfolgreich eingerichtet!")
        return str(VENV_PYTHON)

    def _stream_output(self, proc: subprocess.Popen, prefix: str):
        try:
            for line in proc.stdout:
                clean = line.strip()
                if clean:
                    self.log(f"[{prefix}] {clean}")
        except Exception as exc:
            self.log(f"[{prefix}] Stream beendet: {exc}")

    def start_all_thread(self):
        if self.is_running:
            return
        self.start_btn.config(state=tk.DISABLED)
        threading.Thread(target=self._start_services, daemon=True).start()

    def _start_services(self):
        try:
            python_exe = self.ensure_venv()
            self.is_running = True
            self.root.after(0, lambda: self.stop_btn.config(state=tk.NORMAL))

            # UTF-8 erzwingen, damit Umlaute aus Subprozessen sauber im Log erscheinen
            sub_env = os.environ.copy()
            sub_env["PYTHONUTF8"] = "1"

            # 1. FastAPI + YOLOv11m Backend starten
            self.log("[SYSTEM] Starte FastAPI & lade YOLOv11m-Modell...")
            self.api_process = subprocess.Popen(
                [python_exe, "-m", "uvicorn", "backend.main:app", "--host", API_HOST, "--port", API_PORT],
                cwd=str(BASE_DIR),
                env=sub_env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            threading.Thread(target=self._stream_output, args=(self.api_process, "API"), daemon=True).start()

            time.sleep(2.5)

            # 2. OneDrive / SharePoint Bridge starten (-u für sofortige Live-Logs ohne Pufferung)
            worker_path = BASE_DIR / "backend" / "onedrive_worker.py"
            if worker_path.exists():
                self.log("[SYSTEM] Starte OneDrive/SharePoint-Bridge...")
                self.bridge_process = subprocess.Popen(
                    [python_exe, "-u", str(worker_path)],
                    cwd=str(BASE_DIR),
                    env=sub_env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
                threading.Thread(
                    target=self._stream_output, args=(self.bridge_process, "BRIDGE"), daemon=True
                ).start()
            else:
                self.log("[WARNUNG] backend/onedrive_worker.py nicht gefunden.")

        except Exception as exc:
            self.log(f"[FEHLER] Start fehlgeschlagen: {exc}")
            self.is_running = False
            self.root.after(0, lambda: self.start_btn.config(state=tk.NORMAL))
            self.root.after(0, lambda: self.stop_btn.config(state=tk.DISABLED))

    def stop_all(self):
        self.log("[SYSTEM] Stoppe laufende Dienste...")
        for name, proc in [("API", self.api_process), ("BRIDGE", self.bridge_process)]:
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=4)
                    self.log(f"[{name}] Sauber beendet.")
                except Exception:
                    proc.kill()
                    self.log(f"[{name}] Beendet (kill).")

        self.api_process = None
        self.bridge_process = None
        self.is_running = False
        self.start_btn.config(state=tk.NORMAL)
        self.stop_btn.config(state=tk.DISABLED)

    def on_close(self):
        self.stop_all()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = SmartBricksLauncher(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()