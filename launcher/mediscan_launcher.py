"""MediScan AI Launcher — one window to set up, start, monitor and stop the app.

Double-click "Launch MediScan.bat" in the project root (or run this file with Python 3.12+).
Uses only the standard library (tkinter), so it works before the backend venv exists.

  * Run setup  -> creates backend/.venv, installs Python + npm packages, generates the
                  synthetic sample files and trains the Random Forest (only missing steps run)
  * Start      -> starts the FastAPI backend (port 8000) and the Vite frontend (port 5173),
                  then opens the browser once both answer
  * Stop       -> stops only the processes this launcher started (whole process tree)
"""

from __future__ import annotations

import json
import os
import queue
import re
import socket
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

def _fix_tcl_paths() -> None:
    """Python inside a venv on Windows often can't find Tcl/Tk; point it at the base install."""
    tcl_root = Path(sys.base_prefix) / "tcl"
    for var, sub in (("TCL_LIBRARY", "tcl8.6"), ("TK_LIBRARY", "tk8.6")):
        if not os.environ.get(var) and (tcl_root / sub / ("init.tcl" if sub.startswith("tcl") else "tk.tcl")).exists():
            os.environ[var] = str(tcl_root / sub)


_fix_tcl_paths()

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
IS_WIN = os.name == "nt"
VENV_PY = BACKEND / ".venv" / ("Scripts/python.exe" if IS_WIN else "bin/python")
NPM = "npm.cmd" if IS_WIN else "npm"
BACKEND_PORT, FRONTEND_PORT = 8000, 5173
APP_URL = f"http://localhost:{FRONTEND_PORT}"
DOCS_URL = f"http://localhost:{BACKEND_PORT}/docs"
HEALTH_URL = f"http://127.0.0.1:{BACKEND_PORT}/api/health"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if IS_WIN else 0
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

BRAND, BRAND_2, PAGE, INK, INK_2 = "#0f4c5c", "#16697a", "#f5f7f8", "#191919", "#666666"
DOT = {"running": "#0aac23", "starting": "#d28e05", "stopped": "#b8c0c5", "external": "#257de0"}


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.4)
        return s.connect_ex(("127.0.0.1", port)) == 0


def http_ok(url: str, timeout: float = 1.5) -> tuple[bool, dict | None]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            body = r.read()
            try:
                return r.status == 200, json.loads(body)
            except ValueError:
                return r.status == 200, None
    except Exception:
        return False, None


def listening_pids(port: int) -> set[int]:
    """PIDs listening on a local TCP port (Windows netstat; empty set elsewhere)."""
    if not IS_WIN:
        return set()
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                             creationflags=NO_WINDOW).stdout
    except OSError:
        return set()
    pids = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[3] == "LISTENING" and parts[1].rsplit(":", 1)[-1] == str(port):
            pids.add(int(parts[4]))
    return pids


def child_env() -> dict:
    env = dict(os.environ)
    env.update(PYTHONUNBUFFERED="1", NO_COLOR="1", FORCE_COLOR="0", PYTHONIOENCODING="utf-8")
    return env


class Launcher(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("MediScan AI Launcher")
        self.geometry("820x640")
        self.minsize(700, 520)
        self.configure(bg=PAGE)
        self.log_q: queue.Queue[str] = queue.Queue()
        self.procs: dict[str, subprocess.Popen] = {}
        self.busy = False
        self.opened_browser = False
        self.want_browser = False
        self.srv_state = {"backend": "stopped", "frontend": "stopped"}
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self._drain_log)
        self.after(300, self._initial_check)
        threading.Thread(target=self._poll_loop, daemon=True).start()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TFrame", background=PAGE)
        style.configure("Card.TFrame", background="white", relief="solid", borderwidth=1)
        style.configure("TLabel", background="white", foreground=INK, font=("Segoe UI", 10))
        style.configure("Muted.TLabel", foreground=INK_2, font=("Segoe UI", 9))
        style.configure("Head.TLabel", font=("Segoe UI Semibold", 10))
        style.configure("TButton", font=("Segoe UI Semibold", 10), padding=(14, 7))
        style.configure("Primary.TButton", background=BRAND, foreground="white", bordercolor=BRAND)
        style.map("Primary.TButton", background=[("disabled", "#9bb5bb"), ("active", BRAND_2)],
                  foreground=[("disabled", "#eef3f4")])

        header = tk.Frame(self, bg=BRAND, padx=18, pady=12)
        header.pack(fill="x")
        logo = tk.Canvas(header, width=30, height=30, bg=BRAND, highlightthickness=0)
        logo.create_rectangle(2, 2, 28, 28, outline="white", width=2)
        logo.create_line(6, 17, 11, 17, 13, 10, 17, 23, 20, 14, 22, 17, 25, 17, fill="white", width=2.2)
        logo.pack(side="left", padx=(0, 10))
        tk.Label(header, text="MediScan AI Launcher", bg=BRAND, fg="white",
                 font=("Segoe UI Semibold", 15)).pack(side="left")
        tk.Label(header, text="Safety-first liver health information · local demo server", bg=BRAND,
                 fg="#cfe3e7", font=("Segoe UI", 9)).pack(side="left", padx=12, pady=(5, 0))

        body = ttk.Frame(self, padding=14)
        body.pack(fill="both", expand=True)

        status = ttk.Frame(body, style="Card.TFrame", padding=12)
        status.pack(fill="x")
        self.dots, self.state_labels = {}, {}
        for row, (key, label, port) in enumerate([("backend", "Backend API (FastAPI)", BACKEND_PORT),
                                                  ("frontend", "Web app (React / Vite)", FRONTEND_PORT)]):
            dot = tk.Canvas(status, width=14, height=14, bg="white", highlightthickness=0)
            dot.grid(row=row, column=0, padx=(0, 8), pady=4)
            self.dots[key] = (dot, dot.create_oval(2, 2, 12, 12, fill=DOT["stopped"], outline=""))
            ttk.Label(status, text=label, style="Head.TLabel").grid(row=row, column=1, sticky="w")
            ttk.Label(status, text=f"localhost:{port}", style="Muted.TLabel").grid(row=row, column=2, sticky="w", padx=12)
            self.state_labels[key] = ttk.Label(status, text="Stopped", style="Muted.TLabel")
            self.state_labels[key].grid(row=row, column=3, sticky="w")
        status.columnconfigure(3, weight=1)
        self.components = ttk.Label(status, text="Components: start the backend to see status.",
                                    style="Muted.TLabel", wraplength=740, justify="left")
        self.components.grid(row=2, column=0, columnspan=4, sticky="w", pady=(8, 0))

        buttons = ttk.Frame(body, padding=(0, 12))
        buttons.pack(fill="x")
        self.btn_start = ttk.Button(buttons, text="▶  Start", style="Primary.TButton", command=self.start)
        self.btn_stop = ttk.Button(buttons, text="■  Stop", command=self.stop)
        self.btn_open = ttk.Button(buttons, text="Open app", command=lambda: webbrowser.open(APP_URL))
        self.btn_docs = ttk.Button(buttons, text="API docs", command=lambda: webbrowser.open(DOCS_URL))
        self.btn_setup = ttk.Button(buttons, text="Run setup", command=lambda: self.run_setup(force=True))
        for b in (self.btn_start, self.btn_stop, self.btn_open, self.btn_docs):
            b.pack(side="left", padx=(0, 8))
        self.btn_setup.pack(side="right")

        self.log = ScrolledText(body, height=18, bg="#0f1a1d", fg="#d7e3e6", insertbackground="white",
                                font=("Consolas", 9), relief="flat", padx=10, pady=8, state="disabled")
        self.log.pack(fill="both", expand=True)
        for tag, color in (("ok", "#53c556"), ("warn", "#fbb315"), ("err", "#f28b8b"), ("info", "#8fc9d6")):
            self.log.tag_configure(tag, foreground=color)

        tk.Label(self, text="Informational tool only — not a diagnostic system. Consult a qualified healthcare "
                 "professional about results.", bg=PAGE, fg=INK_2, font=("Segoe UI", 8)).pack(pady=(0, 8))
        self._refresh_buttons()

    def write(self, text: str, tag: str | None = None) -> None:
        self.log_q.put((ANSI.sub("", text.rstrip()), tag))

    def _drain_log(self) -> None:
        lines = []
        try:
            while len(lines) < 300:
                lines.append(self.log_q.get_nowait())
        except queue.Empty:
            pass
        if lines:
            self.log.configure(state="normal")
            for text, tag in lines:
                if tag is None:
                    low = text.lower()
                    tag = "err" if ("error" in low or "traceback" in low) else (
                        "warn" if "warn" in low else None)
                self.log.insert("end", text + "\n", tag)
            if int(self.log.index("end-1c").split(".")[0]) > 3000:
                self.log.delete("1.0", "1000.0")
            self.log.see("end")
            self.log.configure(state="disabled")
        self.after(120, self._drain_log)

    def _refresh_buttons(self) -> None:
        any_ours = any(p.poll() is None for p in self.procs.values())
        both_up = all(s in ("running", "external") for s in self.srv_state.values())
        self.btn_start.state(["disabled"] if self.busy or both_up or any_ours else ["!disabled"])
        self.btn_stop.state(["!disabled"] if any_ours and not self.busy else ["disabled"])
        self.btn_setup.state(["disabled"] if self.busy or any_ours else ["!disabled"])
        self.btn_open.state(["!disabled"] if self.srv_state["frontend"] in ("running", "external") else ["disabled"])
        self.btn_docs.state(["!disabled"] if self.srv_state["backend"] in ("running", "external") else ["disabled"])

    def _set_state(self, key: str, state: str, health: dict | None = None) -> None:
        self.srv_state[key] = state
        dot, oval = self.dots[key]
        dot.itemconfigure(oval, fill=DOT[state])
        text = {"running": "Running", "starting": "Starting…", "stopped": "Stopped",
                "external": "Running (started outside this launcher)"}[state]
        self.state_labels[key].configure(text=text)
        if key == "backend" and health:
            ocr = ", ".join(health.get("ocr_engines") or []) or "none (digital PDFs only)"
            img = ", ".join(f"{k}: {'trained' if v == 'trained' else 'demo'}"
                            for k, v in (health.get("imaging_models") or {}).items())
            rf = health.get("random_forest", {})
            rf_txt = ("synthetic-data model" if "SYNTHETIC" in str(rf.get("trained_on", "")) else "trained") \
                if rf.get("available") else "not trained"
            db = health.get("database", {})
            self.components.configure(text=(
                f"Database: {db.get('backend')}  ·  OCR: {ocr}  ·  Gemini: "
                f"{'configured' if health.get('gemini_configured') else 'template fallback'}  ·  "
                f"Imaging: {img}  ·  Random Forest: {rf_txt}"))
        self._refresh_buttons()

    # ------------------------------------------------------------------ status polling
    def _poll_loop(self) -> None:
        while True:
            b_ok, health = http_ok(HEALTH_URL)
            f_ok, _ = http_ok(APP_URL)
            self.after(0, self._apply_poll, b_ok, health, f_ok)
            time.sleep(1.5)

    def _apply_poll(self, b_ok: bool, health: dict | None, f_ok: bool) -> None:
        for key, ok in (("backend", b_ok), ("frontend", f_ok)):
            proc = self.procs.get(key)
            ours = proc is not None and proc.poll() is None
            if ok:
                new = "running" if ours else "external"
            elif ours:
                new = "starting"
            else:
                new = "stopped"
                if proc is not None and proc.poll() is not None and self.srv_state[key] != "stopped":
                    self.write(f"[{key}] process exited with code {proc.returncode}", "err")
                    self.procs.pop(key, None)
            if new != self.srv_state[key] or (key == "backend" and health):
                self._set_state(key, new, health if key == "backend" else None)
        if self.want_browser and not self.opened_browser and all(
                s in ("running", "external") for s in self.srv_state.values()):
            self.opened_browser = True
            self.want_browser = False
            self.write(f"MediScan AI is ready -> {APP_URL}", "ok")
            webbrowser.open(APP_URL)

    # ------------------------------------------------------------------ setup
    def missing_setup(self) -> list[str]:
        missing = []
        if not VENV_PY.exists():
            missing.append("venv")
        else:
            r = subprocess.run([str(VENV_PY), "-c", "import fastapi, uvicorn, pymupdf, cv2, sklearn, reportlab"],
                               capture_output=True, creationflags=NO_WINDOW)
            if r.returncode:
                missing.append("python packages")
        if not (FRONTEND / "node_modules").exists():
            missing.append("npm packages")
        if not (ROOT / "sample_data" / "lft_report.pdf").exists():
            missing.append("sample files")
        if not (ROOT / "ml_pipelines" / "artifacts" / "rf_model.joblib").exists():
            missing.append("Random Forest model")
        return missing

    def _initial_check(self) -> None:
        self.write(f"Project: {ROOT}", "info")
        def check():
            missing = self.missing_setup()
            if missing:
                self.write("Setup needed: " + ", ".join(missing) + ". Click 'Run setup' (or Start, which runs it).",
                           "warn")
            else:
                self.write("Setup complete. Click Start to launch MediScan AI.", "ok")
        threading.Thread(target=check, daemon=True).start()

    def _run(self, cmd: list[str], cwd: Path, label: str) -> bool:
        self.write(f"$ {' '.join(cmd)}", "info")
        try:
            p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 env=child_env(), creationflags=NO_WINDOW)
        except FileNotFoundError:
            self.write(f"{label}: '{cmd[0]}' was not found. Is it installed and on PATH?", "err")
            return False
        for raw in p.stdout:
            self.write(raw.decode("utf-8", "replace"))
        ok = p.wait() == 0
        self.write(f"{label}: {'done' if ok else f'FAILED (exit {p.returncode})'}", "ok" if ok else "err")
        return ok

    def _setup_steps(self, force: bool) -> bool:
        missing = self.missing_setup()
        if not missing and not force:
            return True
        self.write("Running setup: " + (", ".join(missing) if missing else "re-checking everything"), "info")
        if "venv" in missing and sys.version_info < (3, 12):
            self.write(f"Python 3.12 or newer is needed, but this is {sys.version.split()[0]}. "
                       "Install it from https://www.python.org/downloads/ and start the launcher again.", "err")
            return False
        rf_dir = ROOT / "ml_pipelines" / "random_forest"
        fixtures = ROOT / "ml_pipelines" / "fixtures" / "generate_fixtures.py"
        steps = [  # (needed?, command, folder, name shown in the log)
            ("venv" in missing, [sys.executable, "-m", "venv", str(BACKEND / ".venv")], BACKEND,
             "Create virtual environment"),
            (force or bool({"venv", "python packages"} & set(missing)),
             [str(VENV_PY), "-m", "pip", "install", "-r", "requirements.txt"], BACKEND, "Python packages"),
            (force or "npm packages" in missing, [NPM, "install", "--no-fund", "--no-audit"], FRONTEND, "npm packages"),
            ("sample files" in missing, [str(VENV_PY), str(fixtures)], ROOT, "Synthetic sample files"),
            ("Random Forest model" in missing, [str(VENV_PY), "train_rf.py"], rf_dir, "Random Forest training"),
        ]
        if not all(self._run(cmd, cwd, label) for needed, cmd, cwd, label in steps if needed):
            return False
        self.write("Setup complete.", "ok")
        return True

    def run_setup(self, force: bool = False, then_start: bool = False) -> None:
        if self.busy:
            return
        self.busy = True
        self._refresh_buttons()

        def work():
            ok = self._setup_steps(force)
            self.after(0, self._setup_done, ok, then_start)
        threading.Thread(target=work, daemon=True).start()

    def _setup_done(self, ok: bool, then_start: bool) -> None:
        self.busy = False
        self._refresh_buttons()
        if not ok:
            messagebox.showerror("Setup failed", "Setup did not finish. See the log for details.")
        elif then_start:
            self._launch()

    # ------------------------------------------------------------------ start / stop
    def start(self) -> None:
        if self.busy or any(p.poll() is None for p in self.procs.values()):
            return
        self.want_browser = True
        self.opened_browser = False
        self.run_setup(force=False, then_start=True)

    def _pipe(self, key: str, proc: subprocess.Popen) -> None:
        for raw in proc.stdout:
            self.write(f"[{key}] " + raw.decode("utf-8", "replace"))

    def _spawn(self, key: str, cmd: list[str], cwd: Path, port: int) -> None:
        if port_open(port):
            self.write(f"[{key}] port {port} is already in use — using the server that is already running.", "warn")
            return
        self.write(f"[{key}] starting: {' '.join(cmd)}", "info")
        try:
            proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    env=child_env(), creationflags=NO_WINDOW)
        except FileNotFoundError:
            self.write(f"[{key}] '{cmd[0]}' not found. Install it and try again.", "err")
            return
        self.procs[key] = proc
        self._set_state(key, "starting")
        threading.Thread(target=self._pipe, args=(key, proc), daemon=True).start()

    def _launch(self) -> None:
        self._spawn("backend", [str(VENV_PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                                "--port", str(BACKEND_PORT)], BACKEND, BACKEND_PORT)
        self._spawn("frontend", [NPM, "run", "dev", "--", "--port", str(FRONTEND_PORT), "--strictPort"],
                    FRONTEND, FRONTEND_PORT)
        self._refresh_buttons()

    def _kill(self, key: str) -> None:
        proc = self.procs.pop(key, None)
        if proc is None:
            return
        port = BACKEND_PORT if key == "backend" else FRONTEND_PORT
        self.write(f"[{key}] stopping (pid {proc.pid})", "info")
        if IS_WIN:
            # npm -> node -> vite and the venv python redirector -> python spawn children; kill the
            # whole tree, then any process still listening on the port THIS launcher started it on.
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True,
                           creationflags=NO_WINDOW)
            for pid in listening_pids(port) - {os.getpid()}:
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True,
                               creationflags=NO_WINDOW)
        else:
            proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
        self._set_state(key, "stopped")

    def stop(self) -> None:
        self.want_browser = False
        for key in ("frontend", "backend"):
            self._kill(key)
        self.write("Stopped the servers started by this launcher.", "ok")
        self._refresh_buttons()

    def on_close(self) -> None:
        if any(p.poll() is None for p in self.procs.values()):
            if not messagebox.askyesno("Quit MediScan Launcher", "Stop the MediScan servers and close the launcher?"):
                return
            self.stop()
        self.destroy()


if __name__ == "__main__":
    if IS_WIN:
        try:  # crisp text on high-DPI screens
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    Launcher().mainloop()
