import os
import sys
import subprocess
import threading
import tkinter as tk
from tkinter import scrolledtext


class SmartBricksLauncher:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("SmartBricks KI-Server Steuerung")
        self.root.geometry("760x500")
        self.root.configure(bg="#1e1e1e")

        # Arbeitsverzeichnis sicher auf den Projekt-Hauptordner setzen
        current_dir = os.path.dirname(os.path.abspath(__file__))
        if os.path.basename(current_dir).lower() == "backend":
            self.project_dir = os.path.dirname(current_dir)
        else:
            self.project_dir = current_dir
        os.chdir(self.project_dir)

        self.process: subprocess.Popen | None = None
        self.tunnel_url: str | None = None

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    def _build_ui(self):
        # --- Kopfzeile & Status ---
        header_frame = tk.Frame(self.root, bg="#1e1e1e", pady=12, padx=15)
        header_frame.pack(fill="x")

        title_label = tk.Label(
            header_frame,
            text="SmartBricks API & KI-Server",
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
            text="▶  KI-Server STARTEN",
            font=("Segoe UI", 11, "bold"),
            bg="#2e7d32",
            fg="#ffffff",
            activebackground="#1b5e20",
            activeforeground="#ffffff",
            relief="flat",
            padx=18,
            pady=8,
            cursor="hand2",
            command=self.start_server,
        )
        self.start_btn.pack(side="left", padx=(0, 10))

        self.stop_btn = tk.Button(
            btn_frame,
            text="■  KI-Server STOPPEN",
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
            command=self.stop_server,
        )
        self.stop_btn.pack(side="left", padx=(0, 10))

        # ngrok-Tunnel über pyngrok standardmäßig aktivieren
        self.use_ngrok_var = tk.BooleanVar(value=True)
        self.ngrok_check = tk.Checkbutton(
            btn_frame,
            text="ngrok Tunnel (Port 8000) mitstarten",
            variable=self.use_ngrok_var,
            font=("Segoe UI", 10),
            fg="#cccccc",
            bg="#1e1e1e",
            selectcolor="#333333",
            activebackground="#1e1e1e",
            activeforeground="#ffffff",
        )
        self.ngrok_check.pack(side="right")

        # --- URL-Leiste für schnelles Kopieren in Power Automate ---
        url_frame = tk.Frame(self.root, bg="#252526", pady=6, padx=15)
        url_frame.pack(fill="x", padx=15, pady=(6, 0))

        tk.Label(
            url_frame,
            text="Power Automate URL:",
            font=("Segoe UI", 9, "bold"),
            fg="#aaaaaa",
            bg="#252526",
        ).pack(side="left")

        self.url_var = tk.StringVar(value="Noch nicht gestartet")
        self.url_entry = tk.Entry(
            url_frame,
            textvariable=self.url_var,
            font=("Consolas", 10),
            fg="#4fc3f7",
            bg="#121212",
            readonlybackground="#121212",
            relief="flat",
            state="readonly",
        )
        self.url_entry.pack(side="left", fill="x", expand=True, padx=10)

        self.copy_btn = tk.Button(
            url_frame,
            text="URL kopieren",
            font=("Segoe UI", 9),
            bg="#0277bd",
            fg="#ffffff",
            activebackground="#01579b",
            activeforeground="#ffffff",
            relief="flat",
            padx=10,
            pady=2,
            state="disabled",
            cursor="hand2",
            command=self.copy_url,
        )
        self.copy_btn.pack(side="right")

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
        self.append_log("Bereit. Klicke auf 'KI-Server STARTEN'.\n" + "-" * 70 + "\n")

    def copy_url(self):
        if self.tunnel_url:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.tunnel_url)
            self.append_log(f"[SYSTEM] URL in Zwischenablage kopiert: {self.tunnel_url}\n")

    def append_log(self, text: str):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text)
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _stream_output(self, pipe):
        try:
            for line in iter(pipe.readline, ""):
                if line:
                    self.root.after(0, self.append_log, line)
        except Exception:
            pass
        finally:
            pipe.close()

    def _set_url_ui(self, url: str):
        self.url_var.set(url)
        self.copy_btn.configure(state="normal")

    def _start_pyngrok(self):
        try:
            from pyngrok import ngrok

            tunnel = ngrok.connect(8000, "http")
            self.tunnel_url = tunnel.public_url
            self.root.after(0, self._set_url_ui, self.tunnel_url)
            self.root.after(
                0,
                self.append_log,
                f"\n[NGROK] Tunnel aktiv: {self.tunnel_url}\n"
                f"        (Web-Interface: http://127.0.0.1:4040)\n\n",
            )
        except ImportError:
            self.root.after(
                0,
                self.append_log,
                "[FEHLER] 'pyngrok' nicht installiert. Bitte 'pip install pyngrok' ausführen.\n",
            )
        except Exception as exc:
            self.root.after(
                0,
                self.append_log,
                f"[FEHLER] ngrok konnte nicht gestartet werden: {exc}\n",
            )

    def start_server(self):
        if self.process is not None and self.process.poll() is None:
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
            self.process = subprocess.Popen(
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
            target=self._stream_output, args=(self.process.stdout,), daemon=True
        ).start()

        if self.use_ngrok_var.get():
            self.url_var.set("Baue Tunnel auf...")
            self.append_log("[SYSTEM] Baue ngrok Tunnel auf Port 8000 auf...\n")
            threading.Thread(target=self._start_pyngrok, daemon=True).start()
        else:
            self.url_var.set("Nur lokal (http://127.0.0.1:8000)")

        self.status_label.configure(text="● LÄUFT (Port 8000)", fg="#4caf50")
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.ngrok_check.configure(state="disabled")

    def stop_server(self):
        self.append_log("\n[SYSTEM] Stoppe Server...\n")

        if self.tunnel_url:
            try:
                from pyngrok import ngrok

                ngrok.disconnect(self.tunnel_url)
                ngrok.kill()
                self.append_log("[SYSTEM] ngrok Tunnel beendet.\n")
            except Exception:
                pass
            self.tunnel_url = None

        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
            self.process = None

        self.url_var.set("Gestoppt")
        self.copy_btn.configure(state="disabled")
        self.status_label.configure(text="● GESTOPPT", fg="#f44336")
        self.start_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.ngrok_check.configure(state="normal")
        self.append_log("[SYSTEM] KI-Server wurde sauber beendet.\n" + "-" * 70 + "\n")

    def on_close(self):
        self.stop_server()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = SmartBricksLauncher(root)
    root.mainloop()