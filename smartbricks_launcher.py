import os
import sys
import time
import urllib.request
import subprocess
import threading
import tkinter as tk
from tkinter import scrolledtext


class SmartBricksLauncher:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SmartBricks KI-Server & Bridge Steuerung")
        self.root.geometry("780x500")
        self.root.configure(bg="#1e1e1e")

        # Arbeitsverzeichnis sicher auf den Projekt-Hauptordner setzen
        current_dir = os.path.dirname(os.path.abspath(__file__))
        if os.path.basename(current_dir).lower() == "backend":
            self.project_dir = os.path.dirname(current_dir)
        else:
            self.project_dir = current_dir
        os.chdir(self.project_dir)

        self.server_process: subprocess.Popen | None = None
        self.worker_process: subprocess.Popen | None = None

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_ui(self):
        # --- Kopfzeile & Status ---
        header_frame = tk.Frame(self.root, bg="#1e1e1e", pady=12, padx=15)
        header_frame.pack(fill="x")

        title_label = tk.Label(
            header_frame,
            text="SmartBricks API & OneDrive-Bridge",
            font=("Segoe UI", 14, "bold"),
            fg="#ffffff",
            bg="#1e1e1e",
        )
        title_label.pack(side="left")

        self.status_label = tk.Label(
            header_frame,
            text="● GESTOPPT",
            font=("Segoe UI", 11, "bold"),
            fg="#f44336",
            bg="#1e1e1e",
        )
        self.status_label.pack(side="right")

        # --- Steuerungs-Buttons ---
        btn_frame = tk.Frame(self.root, bg="#1e1e1e", pady=5, padx=15)
        btn_frame.pack(fill="x")

        self.start_btn = tk.Button(
            btn_frame,
            text="▶  ALLES STARTEN (Server + Bridge)",
            font=("Segoe UI", 11, "bold"),
            bg="#2e7d32",
            fg="#ffffff",
            activebackground="#1b5e20",
            activeforeground="#ffffff",
            relief="flat",
            padx=18,
            pady=8,
            cursor="hand2",
            command=self.start_all,
        )
        self.start_btn.pack(side="left", padx=(0, 10))

        self.stop_btn = tk.Button(
            btn_frame,
            text="■  ALLES STOPPEN",
            font=("Segoe UI", 11, "bold"),
            bg="#c62828",
            fg="#ffffff",
            activebackground="#8e0000",
            activeforeground="#ffffff",
            relief="flat",
            padx=18,
            pady=8,
            cursor="hand2",
            state="disabled",
            command=self.stop_all,
        )
        self.stop_btn.pack(side="left", padx=(0, 10))

        # Checkbox für die OneDrive-Bridge standardmäßig aktiv
        self.use_worker_var = tk.BooleanVar(value=True)
        self.worker_check = tk.Checkbutton(
            btn_frame,
            text="OneDrive-Bridge (onedrive_worker.py) mitstarten",
            variable=self.use_worker_var,
            font=("Segoe UI", 10),
            fg="#cccccc",
            bg="#1e1e1e",
            selectcolor="#333333",
            activebackground="#1e1e1e",
            activeforeground="#ffffff",
        )
        self.worker_check.pack(side="right")

        # --- Terminal-Ausgabe (Live-Logs) ---
        log_frame = tk.Frame(self.root, bg="#1e1e1e", padx=15, pady=10)
        log_frame.pack(fill="both", expand=True)

        self.log_box = scrolledtext.ScrolledText(
            log_frame,
            font=("Consolas", 10),
            bg="#121212",
            fg="#d4d4d4",
            insertbackground="#ffffff",
            relief="flat",
            state="disabled",
        )
        self.log_box.pack(fill="both", expand=True)

        self.append_log(f"Arbeitsverzeichnis: {self.project_dir}\n")
        self.append_log(f"Python-Umgebung:    {sys.executable}\n")
        self.append_log("Bereit. Klicke auf 'ALLES STARTEN'.\n" + "-" * 70 + "\n")

    def append_log(self, text: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _stream_output(self, pipe, prefix: str = ""):
        try:
            for line in iter(pipe.readline, ""):
                if line:
                    self.root.after(0, self.append_log, f"{prefix}{line}")
        except Exception:
            pass
        finally:
            pipe.close()

    def _wait_and_start_worker(self):
        """Wartet, bis FastAPI auf Port 8000 antwortet, und startet dann den OneDrive-Worker."""
        worker_script = os.path.join(self.project_dir, "backend", "onedrive_worker.py")
        if not os.path.exists(worker_script):
            self.root.after(
                0,
                self.append_log,
                f"[FEHLER] Datei nicht gefunden: {worker_script}\n",
            )
            return

        # Bis zu 20 Sekunden warten, bis FastAPI bereit ist (YOLOv11m-Ladezeit)
        server_ready = False
        for _ in range(40):
            if self.server_process is None or self.server_process.poll() is not None:
                return
            try:
                with urllib.request.urlopen("http://127.0.0.1:8000/docs", timeout=1):
                    server_ready = True
                    break
            except Exception:
                time.sleep(0.5)

        if not server_ready:
            self.root.after(
                0,
                self.append_log,
                "[WARNUNG] FastAPI hat nicht rechtzeitig geantwortet – starte Bridge trotzdem...\n",
            )

        self.root.after(
            0, self.append_log, "\n[SYSTEM] Starte OneDrive-Bridge Worker...\n"
        )

        # -u erzwingt ungepufferte Ausgaben, damit Logs sofort im Fenster erscheinen
        cmd = [sys.executable, "-u", worker_script]
        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

        try:
            self.worker_process = subprocess.Popen(
                cmd,
                cwd=self.project_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                creationflags=creationflags,
            )
            threading.Thread(
                target=self._stream_output,
                args=(self.worker_process.stdout, "[BRIDGE] "),
                daemon=True,
            ).start()
        except Exception as exc:
            self.root.after(
                0,
                self.append_log,
                f"[FEHLER] OneDrive-Worker konnte nicht gestartet werden: {exc}\n",
            )

    def _kill_process_tree(self, proc: subprocess.Popen | None):
        if proc is None:
            return
        if proc.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                )
            else:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()

    def start_all(self):
        if self.server_process is not None and self.server_process.poll() is None:
            return

        self.append_log("\n[SYSTEM] Starte FastAPI & lade YOLOv11m-Modell...\n")

        cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            "0.0.0.0",
            "--port",
            "8000",
        ]

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

        try:
            self.server_process = subprocess.Popen(
                cmd,
                cwd=self.project_dir,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                creationflags=creationflags,
            )
        except Exception as exc:
            self.append_log(f"[FEHLER] Server konnte nicht gestartet werden: {exc}\n")
            return

        threading.Thread(
            target=self._stream_output,
            args=(self.server_process.stdout, "[API] "),
            daemon=True,
        ).start()

        if self.use_worker_var.get():
            threading.Thread(target=self._wait_and_start_worker, daemon=True).start()

        self.status_label.configure(text="● LÄUFT (API + Bridge)", fg="#4caf50")
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.worker_check.configure(state="disabled")

    def stop_all(self):
        self.append_log("\n[SYSTEM] Stoppe KI-Server und OneDrive-Bridge...\n")

        self._kill_process_tree(self.worker_process)
        self.worker_process = None

        self._kill_process_tree(self.server_process)
        self.server_process = None

        self.status_label.configure(text="● GESTOPPT", fg="#f44336")
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.worker_check.configure(state="normal")
        self.append_log(
            "[SYSTEM] Alle Dienste wurden sauber beendet.\n" + "-" * 70 + "\n"
        )

    def on_close(self):
        self.stop_all()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = SmartBricksLauncher(root)
    root.mainloop()