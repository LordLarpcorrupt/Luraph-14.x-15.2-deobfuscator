#!/usr/bin/env python3
"""Small desktop front end for the Luraph engine. Tkinter only, nothing to install.

    python gui.py [script.lua]

Load a script, press deobfuscate. The engine runs in the background; the log, the lifted source and
the behaviour trace each have a tab."""
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

TITLE = "nexus / luraph 14.x-15.2"
SETTINGS_FILE = os.path.join(HERE, "gui-settings.json")
DEFAULTS = {"pypy": False, "attempts": 3, "minutes": 20, "executor": "Wave", "details": True, "clear_log": False}
VERSION_RE = re.compile(rb"Luraph Obfuscator v(\d+\.\d+)", re.I)
KEY_RE = re.compile(rb"luarmor\.net|jnkie\.com|flowauth|getgenv\(\)\.script_key|script_key\s*=", re.I)
SPIN = "▖▘▝▗"
STEPS = ("reading the file", "running the script", "lifting the functions", "cleaning up")

BG, PANEL, FIELD, EDGE = "#121212", "#1a1a1a", "#0e0e0e", "#2f2f2f"
BTN, BTN_HOT, BTN_DOWN = "#2a2a2a", "#363636", "#202020"
TEXT, DIM, FAINT = "#d6d6d6", "#808080", "#4a4a4a"
ACCENT, GOOD, WARN, BAD = "#7aa2f7", "#6fbf73", "#d9a441", "#d9625f"
SYN = {"kw": "#c586c0", "str": "#d4a373", "com": "#5f8a5a", "num": "#9cc7a8"}
KEYWORDS = ("and break do else elseif end false for function goto if in local nil not or repeat "
            "return then true until while continue").split()
TOKEN_RE = re.compile(
    r"(?P<com>--\[(?P<eq>=*)\[.*?\](?P=eq)\]|--[^\n]*)"
    r"|(?P<str>\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'|\[(?P<seq>=*)\[.*?\](?P=seq)\])"
    r"|(?P<num>\b0[xX][0-9a-fA-F]+\b|\b\d+\.?\d*(?:[eE][+-]?\d+)?\b)"
    r"|(?P<kw>\b(?:%s)\b)" % "|".join(KEYWORDS), re.S)


def load_settings():
    data = dict(DEFAULTS)
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            data.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
    except (OSError, ValueError):
        pass
    return data


def save_settings(data):
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass


def luau_ready():
    return os.path.isfile(os.path.join(HERE, "bin", "luau.exe" if os.name == "nt" else "luau"))


def fmt_size(n):
    return "%d B" % n if n < 1024 else ("%.0f KB" % (n / 1024) if n < 1 << 20 else "%.1f MB" % (n / (1 << 20)))


def fmt_time(s):
    s = int(s)
    return "%d:%02d" % (s // 60, s % 60)


def dark_titlebar(root):
    """Windows 10/11: ask for the dark title bar. Does nothing elsewhere."""
    try:
        import ctypes
        root.update()
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        value = ctypes.c_int(1)
        for attribute in (20, 19):
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), 4) == 0:
                break
    except Exception:       # noqa: BLE001
        pass


class Btn(tk.Label):
    """Flat button: a label with a 1 px edge that lights up under the mouse."""

    def __init__(self, parent, text, command, width=None, accent=False, **kw):
        super().__init__(parent, text=text, bg=BTN, fg=TEXT, padx=12, pady=4, cursor="hand2",
                         highlightthickness=1, highlightbackground=ACCENT if accent else EDGE,
                         width=width, **kw)
        self.command, self.enabled, self.accent = command, True, accent
        self.bind("<Enter>", lambda e: self.enabled and self.config(bg=BTN_HOT))
        self.bind("<Leave>", lambda e: self.enabled and self.config(bg=BTN))
        self.bind("<ButtonPress-1>", lambda e: self.enabled and self.config(bg=BTN_DOWN))
        self.bind("<ButtonRelease-1>", self._release)

    def _release(self, event):
        if not self.enabled:
            return
        self.config(bg=BTN_HOT)
        if 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height():
            self.command()

    def set_enabled(self, on):
        self.enabled = on
        self.config(fg=TEXT if on else FAINT, bg=BTN, cursor="hand2" if on else "arrow")


class Check(tk.Frame):
    """A square you can fill. Reads and writes a BooleanVar."""

    def __init__(self, parent, text, var, bg=BG):
        super().__init__(parent, bg=bg, cursor="hand2")
        self.var = var
        self.box = tk.Canvas(self, width=14, height=14, bg=bg, highlightthickness=0)
        self.box.pack(side="left")
        self.label = tk.Label(self, text=text, bg=bg, fg=TEXT)
        self.label.pack(side="left", padx=(6, 0))
        for w in (self, self.box, self.label):
            w.bind("<Button-1>", lambda e: self.var.set(not self.var.get()))
        var.trace_add("write", lambda *a: self.draw())
        self.draw()

    def draw(self):
        self.box.delete("all")
        self.box.create_rectangle(1, 1, 13, 13, outline=DIM, fill=FIELD)
        if self.var.get():
            self.box.create_rectangle(4, 4, 11, 11, outline="", fill=ACCENT)


class Pane(tk.Frame):
    """A read-only text box with a gutter (optional), a dark scrollbar and a 1 px edge."""

    def __init__(self, parent, font, gutter=False, rows=8):
        super().__init__(parent, bg=FIELD, highlightthickness=1, highlightbackground=EDGE)
        self.gutter = None
        if gutter:
            self.gutter = tk.Text(self, width=5, bg=PANEL, fg=FAINT, bd=0, highlightthickness=0, font=font,
                                  padx=6, pady=6, state="disabled", cursor="arrow", wrap="none", height=rows)
            self.gutter.pack(side="left", fill="y")
            self.gutter.tag_configure("n", justify="right")
        self.text = tk.Text(self, bg=FIELD, fg=TEXT, bd=0, highlightthickness=0, font=font, wrap="none", height=rows, width=40,
                            insertbackground=TEXT, selectbackground="#2b3f6b", padx=8, pady=6, undo=False)
        bar = ttk.Scrollbar(self, orient="vertical", style="Dark.Vertical.TScrollbar", command=self._yview)
        self.text.configure(yscrollcommand=lambda a, b: (bar.set(a, b), self._sync()))
        bar.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        for tag, colour in SYN.items():
            self.text.tag_configure(tag, foreground=colour)
        self.text.tag_configure("good", foreground=GOOD)
        self.text.tag_configure("warn", foreground=WARN)
        self.text.tag_configure("bad", foreground=BAD)
        self.text.tag_configure("dim", foreground=DIM)
        self.text.bind("<Key>", self._block_edit)

    @staticmethod
    def _block_edit(event):
        if event.state & 0x4 or event.keysym in ("Left", "Right", "Up", "Down", "Prior", "Next", "Home", "End"):
            return None                       # copy, select all and moving around still work
        return "break"

    def _yview(self, *args):
        self.text.yview(*args)
        self._sync()

    def _sync(self):
        if self.gutter is not None:
            self.gutter.yview_moveto(self.text.yview()[0])

    def set(self, content, highlight=False, numbers=False):
        t = self.text
        t.delete("1.0", "end")
        t.insert("1.0", content)
        for tag in SYN:
            t.tag_remove(tag, "1.0", "end")
        if highlight:
            for m in TOKEN_RE.finditer(content[:150_000]):
                tag = m.lastgroup if m.lastgroup in SYN else ("str" if m.group("str") else "com" if m.group("com") else None)
                if m.group("com"):
                    tag = "com"
                elif m.group("str"):
                    tag = "str"
                elif m.group("num"):
                    tag = "num"
                else:
                    tag = "kw"
                t.tag_add(tag, "1.0+%dc" % m.start(), "1.0+%dc" % m.end())
        if self.gutter is not None:
            g = self.gutter
            g.configure(state="normal")
            g.delete("1.0", "end")
            lines = int(t.index("end-1c").split(".")[0])
            if numbers:
                g.insert("1.0", "\n".join(str(i) for i in range(1, lines + 1)), "n")
            g.configure(state="disabled")
        t.yview_moveto(0)
        self._sync()


class App:
    def __init__(self, root, preload=None):
        self.root = root
        self.settings = load_settings()
        self.path = None
        self.payload = b""
        self.running = False
        self.cancel = threading.Event()
        self.q = queue.Queue()
        self.buffers = {"result": "", "trace": "", "log": ""}
        self.view = "result"
        self.step = 0
        self.attempt = (1, 1)
        self.t0 = 0.0
        self.tick = 0
        self.state = ("idle", DIM)
        self.workdir = None

        families = set(tkfont.families())
        mono = next((f for f in ("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Menlo", "Courier New") if f in families), "TkFixedFont")
        self.font = (mono, 10)
        self.ui_font = (mono, 9)
        root.title(TITLE)
        root.configure(bg=BG)
        root.geometry("820x700")
        root.minsize(680, 560)
        root.option_add("*Font", self.ui_font)
        self._logo()
        self._style()
        self._build()
        self.root.after(60, lambda: dark_titlebar(root))
        self.root.after(100, self._pump)
        self.say("idle", "pick a script and press deobfuscate", DIM)
        self.log_line(">> nexus luraph deobfuscator ready", "dim")
        if not luau_ready():
            self.say("idle", "luau is not built yet: settings > build luau", WARN)
        if preload:
            self.load(preload)

    # ---- window furniture -------------------------------------------------------------------
    def _logo(self):
        self.logo_px = self.logo_icon = None
        try:
            self.logo_px = tk.PhotoImage(file=os.path.join(HERE, "assets", "nexus-mark-px.png"))
            self.logo_icon = tk.PhotoImage(file=os.path.join(HERE, "assets", "nexus-mark.png"))
            self.root.iconphoto(True, self.logo_icon)
        except tk.TclError:
            pass

    def _style(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Dark.Vertical.TScrollbar", background="#2c2c2c", troughcolor=FIELD, bordercolor=FIELD,
                        lightcolor="#2c2c2c", darkcolor="#2c2c2c", arrowcolor=DIM, relief="flat", width=11)
        style.map("Dark.Vertical.TScrollbar", background=[("active", "#3c3c3c")])

    def _build(self):
        r = self.root
        outer = tk.Frame(r, bg=BG, padx=16, pady=10)
        outer.pack(fill="both", expand=True)

        status = tk.Frame(outer, bg=BG)
        status.pack(side="bottom", fill="x", pady=(2, 0))
        self.dot = tk.Label(status, text="■", bg=BG, fg=DIM)
        self.dot.pack(side="left")
        self.status = tk.Label(status, text="", bg=BG, fg=TEXT, anchor="w")
        self.status.pack(side="left", padx=(6, 0))
        self.pos = tk.Label(status, text="ln 1, col 1", bg=BG, fg=DIM)
        self.pos.pack(side="right")


        head = tk.Frame(outer, bg=BG)
        head.pack(fill="x", pady=(0, 10))
        if self.logo_px:
            tk.Label(head, image=self.logo_px, bg=BG).pack(side="left", padx=(0, 10))
        tk.Label(head, text="luraph 14.7 - 15.2", bg=BG, fg=TEXT, font=(self.font[0], 11, "bold")).pack(side="left")
        tk.Label(head, text="deobfuscator", bg=BG, fg=DIM, font=(self.font[0], 11)).pack(side="left", padx=(6, 0))

        row = tk.Frame(outer, bg=BG)
        row.pack(fill="x")
        tk.Label(row, text="script", bg=BG, fg=TEXT).pack(side="left")
        tk.Label(row, text="|", bg=BG, fg=FAINT).pack(side="left", padx=8)
        self.name = tk.Label(row, text="nothing loaded", bg=BG, fg=DIM, anchor="w")
        self.name.pack(side="left", fill="x", expand=True)
        for text, cmd in (("clear", self.clear_script), ("load file...", self.pick), ("settings", self.open_settings)):
            Btn(row, text, cmd).pack(side="right", padx=(8, 0))

        self.preview = Pane(outer, self.font, gutter=True, rows=7)
        self.preview.pack(fill="both", expand=True, pady=(8, 10))

        opts = tk.Frame(outer, bg=BG)
        opts.pack(fill="x", pady=(0, 10))
        self.v_details = tk.BooleanVar(value=self.settings["details"])
        self.v_clear = tk.BooleanVar(value=self.settings["clear_log"])
        Check(opts, "show details", self.v_details).pack(side="left")
        Check(opts, "clear log first", self.v_clear).pack(side="left", padx=(18, 0))
        self.go = Btn(opts, "deobfuscate", self.toggle_run, width=14, accent=True)
        self.go.pack(side="right")

        bar = tk.Frame(outer, bg=BG)
        bar.pack(fill="x")
        tk.Label(bar, text="output", bg=BG, fg=TEXT).pack(side="left")
        self.tabs = {}
        for key in ("result", "trace", "log"):
            tab = tk.Label(bar, text=key, bg=BG, fg=DIM, padx=8, cursor="hand2")
            tab.pack(side="left", padx=(10 if key == "result" else 0, 0))
            tab.bind("<Button-1>", lambda e, k=key: self.show(k))
            self.tabs[key] = tab
        for text, cmd in (("clear output", self.clear_output), ("save file...", self.save), ("copy", self.copy)):
            btn = Btn(bar, text, cmd)
            btn.pack(side="right", padx=(8, 0))
            if text == "copy":
                self.copy_btn = btn

        self.out = Pane(outer, self.font, rows=12)
        self.out.pack(fill="both", expand=True, pady=(8, 10))

        for pane in (self.preview, self.out):
            for ev in ("<KeyRelease>", "<ButtonRelease-1>", "<FocusIn>"):
                pane.text.bind(ev, lambda e, p=pane: self._cursor(p), add="+")
        r.bind("<Control-o>", lambda e: self.pick())
        r.bind("<Control-s>", lambda e: self.save())
        r.bind("<Control-Return>", lambda e: self.toggle_run())
        r.protocol("WM_DELETE_WINDOW", self.close)
        self.show("result")

    def _cursor(self, pane):
        line, col = pane.text.index("insert").split(".")
        self.pos.config(text="ln %s, col %d" % (line, int(col) + 1))

    # ---- status line ------------------------------------------------------------------------
    def say(self, kind, text, colour):
        self.state = (kind, colour)
        self.dot.config(fg=colour)
        self.status.config(text=text)

    # ---- the script -------------------------------------------------------------------------
    def pick(self):
        path = filedialog.askopenfilename(title="load a Luraph script", filetypes=[
            ("Lua scripts", "*.lua *.luau *.txt"), ("all files", "*.*")])
        if path:
            self.load(path)

    def load(self, path):
        try:
            with open(path, "rb") as f:
                data = f.read(64 << 20)
        except OSError as exc:
            self.say("idle", "couldn't read that file: %s" % exc.strerror, BAD)
            return
        self.path, self.payload = path, data
        version = VERSION_RE.search(data[:65536])
        self.name.config(text="%s (preview)" % os.path.basename(path), fg=TEXT)
        self.preview.set(self._preview_text(data), highlight=True, numbers=True)
        tag = "Luraph v%s" % version.group(1).decode() if version else "no Luraph header found"
        self.say("idle", "loaded %s . %s . %s" % (os.path.basename(path), fmt_size(len(data)), tag), GOOD if version else WARN)

    @staticmethod
    def _preview_text(data):
        text = data[:200_000].decode("utf-8", "replace")
        lines = text.split("\n")[:400]
        shown = []
        for line in lines:
            line = line.rstrip("\r")
            shown.append(line if len(line) <= 300 else line[:300] + " ... +%d chars" % (len(line) - 300))
        if len(data) > 200_000 or len(lines) >= 400:
            shown.append("-- (preview stops here, the whole file is used)")
        return "\n".join(shown)

    def clear_script(self):
        if self.running:
            return
        self.path, self.payload = None, b""
        self.name.config(text="nothing loaded", fg=DIM)
        self.preview.set("")
        self.say("idle", "pick a script and press deobfuscate", DIM)

    # ---- output -----------------------------------------------------------------------------
    def show(self, view):
        self.view = view
        for key, tab in self.tabs.items():
            tab.config(fg=ACCENT if key == view else DIM, font=(self.font[0], 9, "underline") if key == view else self.ui_font)
        self.copy_btn.config(text="copy log" if view == "log" else "copy")
        self._fill()

    def _fill(self):
        text = self.buffers[self.view]
        if self.view == "log":
            self.out.set(text)
            self._color_log()
            self.out.text.see("end")
        else:
            self.out.set(text[:3_000_000] + ("\n-- (cut here, save file has all of it)" if len(text) > 3_000_000 else ""),
                         highlight=bool(text))

    def _color_log(self):
        t = self.out.text
        for i, line in enumerate(self.buffers["log"].split("\n"), 1):
            tag = "bad" if line.startswith("[!]") else "good" if line.startswith(("[+]", "===")) else "dim" if line.startswith(">>") else None
            if tag:
                t.tag_add(tag, "%d.0" % i, "%d.end" % i)

    def log_line(self, line, tag=None):
        self.buffers["log"] += line + "\n"
        if self.view == "log":
            t = self.out.text
            at_end = t.yview()[1] > 0.98
            t.insert("end", line + "\n")
            if tag or line.startswith(("[!]", "[+]", "===")):
                tag = tag or ("bad" if line.startswith("[!]") else "good")
                n = int(t.index("end-1c").split(".")[0]) - 1
                t.tag_add(tag, "%d.0" % n, "%d.end" % n)
            if at_end:
                t.see("end")

    def clear_output(self):
        self.buffers[self.view] = ""
        self._fill()

    def copy(self):
        text = self.buffers[self.view]
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            self.say(self.state[0], "copied %s" % self.view, self.state[1])

    def save(self):
        key = "result" if self.view != "trace" else "trace"
        text = self.buffers[key]
        if not text:
            self.say(self.state[0], "nothing to save in %s" % key, WARN)
            return
        stem = os.path.splitext(os.path.basename(self.path or "script"))[0]
        path = filedialog.asksaveasfilename(title="save", defaultextension=".lua",
                                            initialfile="%s.%s.lua" % (stem, "trace" if key == "trace" else "deobf"),
                                            filetypes=[("Lua", "*.lua"), ("all files", "*.*")])
        if path:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            self.say(self.state[0], "saved %s" % os.path.basename(path), GOOD)

    # ---- running ----------------------------------------------------------------------------
    def toggle_run(self):
        if self.running:
            self.cancel.set()
            self.say("run", "stopping...", WARN)
            return
        if not self.payload:
            self.say("idle", "load a script first", WARN)
            return
        if not luau_ready():
            self.say("idle", "luau is not built yet: settings > build luau", WARN)
            return
        if self.v_clear.get():
            self.buffers["log"] = ""
        else:
            self.log_line("---- %s" % os.path.basename(self.path), "dim")
        self.buffers["result"] = self.buffers["trace"] = ""
        self.running = True
        self.cancel = threading.Event()
        self.step, self.attempt, self.t0 = 0, (1, 1), time.monotonic()
        self.go.config(text="stop")
        self.show("log" if self.v_details.get() else "result")
        threading.Thread(target=self._work, args=(self.path, self.payload), daemon=True).start()

    def _work(self, path, payload):
        out = tempfile.mkdtemp(prefix="lph-gui-")
        try:
            from app import engine
            s = self.settings
            result = engine.deobfuscate(
                path, os.path.join(out, "output"),
                opts={"max_attempts": int(s["attempts"]), "attempt_timeout": int(s["minutes"]) * 60,
                      "time_limit": int(s["minutes"]) * 120,
                      "base_args": {"devirt_budget": 900, **({} if s["pypy"] else {"no_pypy": True}),
                                    **({"executor": s["executor"]} if s["executor"] else {})}},
                log=lambda line: self.q.put(("log", line)), cancel=self.cancel)
            res = self._read(result, out, path, payload)
        except Exception as exc:       # noqa: BLE001
            res = {"level": "fail", "text": "not deobfuscated . %s" % exc, "result": "", "trace": ""}
        finally:
            shutil.rmtree(out, ignore_errors=True)
        self.q.put(("done", res))

    @staticmethod
    def _read(result, out, path, payload):
        best = result.get("best") or {}
        report = best.get("report") or {}
        attempts = result.get("attempts") or []
        text = trace = ""
        target = result.get("result")
        if target and os.path.isfile(target):
            with open(target, encoding="utf-8", errors="replace") as f:
                text = f.read()
        stem = re.sub(r"\.(luau?|txt)$", "", os.path.basename(path), flags=re.I)
        tpath = os.path.join(out, "output", stem + ".trace.luau")
        if os.path.isfile(tpath):
            with open(tpath, encoding="utf-8", errors="replace") as f:
                trace = f.read()
        timed_out = any(a.get("timed_out") for a in attempts)
        keyed = bool(KEY_RE.search(payload[:300000]))
        ids = len(re.findall(r"ErrorID", text))
        level, line = "fail", "not deobfuscated . the source couldn't be recovered"
        if best.get("rc") == 3 or (not best.get("devirt") and any(a.get("rc") == 3 for a in attempts)):
            text = trace = ""
            line = "not deobfuscated . the script's protection stopped it before the real code was recovered"
        elif best.get("devirt") and text:
            why = []
            status = str(report.get("runtime_status") or "")
            if status and not status.startswith("finished"):
                why.append("the run ended with an error")
            if best.get("unlifted"):
                why.append("%s blocks not recovered" % best["unlifted"])
            if report.get("disabled_trap_functions"):
                why.append("anti-tamper switched off")
            if why and "handlers[0](handlers)" in text[-400:]:
                why.append("this is only the VM's tables")
            if why:
                level, line = "partial", "partial . " + ", ".join(why)
            else:
                level, line = "ok", "deobfuscation complete . %s functions" % (best.get("functions") or 0)
            if ids:
                line += " . %d error ids in the output" % ids
        elif text:
            level = "partial"
            line = "partial . %s; this is only a log of what the script did" % ("time limit" if timed_out else "no lift")
            trace, text = text, ""
        if level != "ok" and keyed:
            level, line = "blocked", "not supported . locked by a key system (Luarmor, JNKIE, FlowAuth or similar)"
        return {"level": level, "text": line, "result": text, "trace": trace, "attempts": len(attempts)}

    def _pump(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self.log_line(data)
                    self._step_from(data)
                elif kind == "done":
                    self._finished(data)
                elif kind == "built":
                    self.running = False
                    self.go.set_enabled(True)
                    ok = luau_ready()
                    self.say("idle", "luau built" if ok else "luau build failed, see the log", GOOD if ok else BAD)
        except queue.Empty:
            pass
        if self.running:
            self.tick += 1
            if self.state[0] == "run":
                name = STEPS[self.step]
                if self.attempt[0] > 1:
                    name += " (attempt %d/%d)" % self.attempt
                self.status.config(text="%s step %d/4 . %s . %s" % (SPIN[self.tick % 4], self.step + 1, name,
                                                                    fmt_time(time.monotonic() - self.t0)))
        self.root.after(150, self._pump)

    def _step_from(self, line):
        m = re.match(r"=== attempt (\d+)/(\d+)", line)
        if m:
            self.attempt = (int(m.group(1)), int(m.group(2)))
        step = 1 if "[*] tracing " in line else 2 if ("devirtualiz" in line or "live harness" in line) else \
            3 if ("[+] result: " in line and "(attempt" in line) or "no usable output" in line else None
        if step is not None and step > self.step:
            self.step = step
        if self.state[0] != "run" and self.running:
            self.say("run", "", ACCENT)

    def _finished(self, res):
        self.running = False
        self.go.config(text="deobfuscate")
        if self.cancel.is_set() and res["level"] != "ok":
            res = {"level": "cancelled", "text": "stopped", "result": "", "trace": ""}
        self.buffers["result"], self.buffers["trace"] = res["result"], res["trace"]
        colour = {"ok": GOOD, "partial": WARN, "fail": BAD, "blocked": DIM, "cancelled": DIM}[res["level"]]
        self.say("idle", "%s . %s" % (res["text"], fmt_time(time.monotonic() - self.t0)), colour)
        self.show("result" if res["result"] else "trace" if res["trace"] else "log")

    def _run_idle(self):
        self.running = False

    # ---- settings ---------------------------------------------------------------------------
    def open_settings(self):
        if self.running:
            return
        win = tk.Toplevel(self.root, bg=BG, padx=18, pady=14)
        win.title("settings")
        win.transient(self.root)
        win.resizable(False, False)
        win.after(60, lambda: dark_titlebar(win))
        s = self.settings
        v_pypy = tk.BooleanVar(value=s["pypy"])
        Check(win, "use PyPy when it is installed (faster, uses more memory)", v_pypy).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 10))

        def field(row, label, value, lo, hi):
            tk.Label(win, text=label, bg=BG, fg=TEXT).grid(row=row, column=0, sticky="w", pady=3)
            box = tk.Spinbox(win, from_=lo, to=hi, width=6, bg=FIELD, fg=TEXT, bd=0, highlightthickness=1,
                             highlightbackground=EDGE, buttonbackground=BTN, insertbackground=TEXT)
            box.delete(0, "end")
            box.insert(0, value)
            box.grid(row=row, column=1, sticky="e", padx=(18, 0))
            return box

        attempts = field(1, "attempts per script", s["attempts"], 1, 6)
        minutes = field(2, "time limit per attempt (minutes)", s["minutes"], 1, 120)
        tk.Label(win, text="identifyexecutor() says", bg=BG, fg=TEXT).grid(row=3, column=0, sticky="w", pady=3)
        executor = tk.Entry(win, width=12, bg=FIELD, fg=TEXT, bd=0, highlightthickness=1, highlightbackground=EDGE, insertbackground=TEXT)
        executor.insert(0, s["executor"])
        executor.grid(row=3, column=1, sticky="e", padx=(18, 0))
        luau = tk.Label(win, bg=BG, anchor="w")
        luau.grid(row=4, column=0, columnspan=2, sticky="w", pady=(12, 4))

        def refresh():
            luau.config(text="luau: built" if luau_ready() else "luau: not built yet", fg=GOOD if luau_ready() else WARN)
        refresh()
        buttons = tk.Frame(win, bg=BG)
        buttons.grid(row=5, column=0, columnspan=2, sticky="e", pady=(10, 0))

        def build():
            win.destroy()
            self.build_luau()

        def apply():
            def num(box, key, lo, hi):
                try:
                    return max(lo, min(hi, int(box.get())))
                except ValueError:
                    return DEFAULTS[key]
            s.update(pypy=v_pypy.get(), attempts=num(attempts, "attempts", 1, 6), minutes=num(minutes, "minutes", 1, 120),
                     executor=executor.get().strip() or DEFAULTS["executor"],
                     details=self.v_details.get(), clear_log=self.v_clear.get())
            save_settings(s)
            win.destroy()
        Btn(buttons, "build luau", build).pack(side="left", padx=(0, 8))
        Btn(buttons, "cancel", win.destroy).pack(side="left", padx=(0, 8))
        Btn(buttons, "save", apply, accent=True).pack(side="left")

    def build_luau(self):
        """build_luau.py needs git, cmake and a C++ compiler; its output goes to the log tab."""
        self.running = True
        self.go.set_enabled(False)
        self.say("run", "building luau ...", ACCENT)
        self.show("log")
        self.log_line(">> building luau (this takes a few minutes)", "dim")

        def work():
            try:
                proc = subprocess.Popen(
                    [sys.executable, os.path.join(HERE, "build_luau.py"), "--narrow-cstack", "--narrow-ci",
                     "--low-memory", "--jobs", "2"], cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, creationflags=0x08000000 if os.name == "nt" else 0)
                for raw in iter(proc.stdout.readline, b""):
                    self.q.put(("log", raw.decode("utf-8", "replace").rstrip()))
                proc.wait()
            except OSError as exc:
                self.q.put(("log", "[!] %s" % exc))
            self.q.put(("built", None))
        threading.Thread(target=work, daemon=True).start()

    def close(self):
        self.cancel.set()
        self.settings.update(details=self.v_details.get(), clear_log=self.v_clear.get())
        save_settings(self.settings)
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root, sys.argv[1] if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]) else None)
    root.mainloop()


if __name__ == "__main__":
    main()
