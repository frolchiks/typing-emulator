"""
Typing Emulator
===============
Types text into whatever field has focus (Google Docs, a browser, an editor...)
as if a person were typing it: variable speed, thinking pauses, realistic typos
that get corrected, and timing that follows the physical keyboard layout.

Install:  pip install pynput
Run:      python typing_emulator_tk.py

How to use:
 1. Paste your text and pick a preset (or tune the sliders).
 2. Press "Start typing" and, during the countdown, click into the target
    document so the cursor is blinking there.
 3. Press Esc at any time to stop.
"""

import ctypes
import math
import random
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog
from tkinter import font as tkfont
from tkinter import ttk

from pynput import keyboard

kb = keyboard.Controller()

# ----------------------------------------------------------------------------
# Theme
# ----------------------------------------------------------------------------
BG = "#0d0f14"
CARD = "#151922"
CARD_2 = "#1d222d"
BORDER = "#262c39"
INPUT = "#10131a"
TEXT = "#e8ebf2"
MUTED = "#8a93a6"
ACCENT = "#7c6cf0"
ACCENT_HOVER = "#6b5be2"
ACCENT_DIM = "#4a3fb0"
SUCCESS = "#3ddc97"
WARN = "#f5b84b"
DANGER = "#ef5b5b"
DISABLED_BG = "#1a1e27"
DISABLED_FG = "#555d70"

UI_SCALE = 1.0


def px(n):
    return int(round(n * UI_SCALE))


# ----------------------------------------------------------------------------
# Keyboard geometry & character frequency (drives realistic timing)
# ----------------------------------------------------------------------------
# Neighbouring keys for believable typos
ROWS = [
    "qwertyuiop", "asdfghjkl", "zxcvbnm",
    "йцукенгшщзхъ", "фывапролджэ", "ячсмитьбю",
]

# (row, row offset, keys) - Latin and Cyrillic share the same physical keys
KEY_ROWS = [
    (0, 0.0, "1234567890-="),
    (1, 0.5, "qwertyuiop[]"), (1, 0.5, "йцукенгшщзхъ"),
    (2, 0.75, "asdfghjkl;'"), (2, 0.75, "фывапролджэ"),
    (3, 1.25, "zxcvbnm,./"), (3, 1.25, "ячсмитьбю."),
]
KEY_POS = {}
for _r, _off, _keys in KEY_ROWS:
    for _i, _c in enumerate(_keys):
        KEY_POS.setdefault(_c, (_off + _i, _r))
KEY_POS[" "] = (5.5, 4.0)     # space bar
KEY_POS["\n"] = (12.5, 1.5)   # Enter

SHIFT_MAP = {"!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6",
             "&": "7", "*": "8", "(": "9", ")": "0", "_": "-", "+": "=",
             ":": ";", '"': "'", "<": ",", ">": ".", "?": "/", "{": "[", "}": "]"}

# Most frequent -> least frequent
_FREQ_EN = "etaoinshrdlcumwfgypbvkjxqz"
_FREQ_RU = "оеаинтсрвлкмдпуяыьгзбчйхжшюцщэфъё"
LETTER_RARITY = {}
for _seq in (_FREQ_EN, _FREQ_RU):
    for _i, _c in enumerate(_seq):
        LETTER_RARITY[_c] = _i / (len(_seq) - 1)


def neighbor(ch):
    """Return a key next to `ch` on the keyboard, or None."""
    low = ch.lower()
    for row in ROWS:
        i = row.find(low)
        if i != -1:
            options = [row[j] for j in (i - 1, i + 1) if 0 <= j < len(row)]
            n = random.choice(options)
            return n.upper() if ch.isupper() else n
    return None


def rarity(ch):
    """0 = very common character, 1 = very rare."""
    low = ch.lower()
    if low in LETTER_RARITY:
        return LETTER_RARITY[low]
    if ch in " \n":
        return 0.0
    if ch in ".,":
        return 0.25
    if ch.isdigit():
        return 0.5
    if ch in "-'\"!?:;()":
        return 0.55
    return 0.95  # rare symbols: @ # $ % ^ & * and so on


def key_pos(ch):
    return KEY_POS.get(SHIFT_MAP.get(ch, ch.lower()))


def needs_shift(ch):
    return ch.isupper() or ch in SHIFT_MAP


def transition_multiplier(prev, cur, strength):
    """Delay multiplier before `cur` when typed right after `prev`.
    < 1 is faster (repeats, neighbouring keys); > 1 is slower (distant keys,
    rare symbols, Shift). `strength` ranges from 0 to 1."""
    if prev is None or strength <= 0:
        return 1.0
    if prev == cur:
        dist_mult = 0.55
    else:
        a, b = key_pos(prev), key_pos(cur)
        if a is None or b is None:
            dist_mult = 1.5
        else:
            d = math.hypot(a[0] - b[0], a[1] - b[1])
            dist_mult = 0.6 if d == 0 else min(1.7, 0.7 + 0.12 * d)
    raw = dist_mult * (0.8 + 0.5 * rarity(cur))
    if needs_shift(cur) and not needs_shift(prev):
        raw *= 1.25
    return max(0.4, min(3.0, 1 + strength * (raw - 1)))


# ----------------------------------------------------------------------------
# Custom widgets
# ----------------------------------------------------------------------------
class FlatButton(tk.Label):
    STYLES = {
        "primary": (ACCENT, ACCENT_HOVER, "#ffffff"),
        "secondary": (CARD_2, BORDER, TEXT),
        "danger": ("#3a1f26", "#4b2630", "#ff8f8f"),
        "ghost": (CARD, CARD_2, MUTED),
    }

    def __init__(self, parent, text, command, style="secondary", font=None,
                 padx=18, pady=9):
        bg, hover, fg = self.STYLES[style]
        super().__init__(parent, text=text, bg=bg, fg=fg, font=font,
                         padx=padx, pady=pady, cursor="hand2")
        self._colors = (bg, hover, fg)
        self._command = command
        self._enabled = True
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", self._on_click)

    def _on_enter(self, _):
        if self._enabled:
            self.config(bg=self._colors[1])

    def _on_leave(self, _):
        if self._enabled:
            self.config(bg=self._colors[0])

    def _on_click(self, event):
        inside = 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        if self._enabled and inside and self._command:
            self._command()

    def set_enabled(self, enabled):
        self._enabled = enabled
        if enabled:
            self.config(bg=self._colors[0], fg=self._colors[2], cursor="hand2")
        else:
            self.config(bg=DISABLED_BG, fg=DISABLED_FG, cursor="arrow")

    def set_text(self, text):
        self.config(text=text)


class Slider(tk.Canvas):
    """A flat, canvas-drawn slider bound to a tk.DoubleVar."""

    def __init__(self, parent, variable, lo, hi, step=1, bg=CARD):
        super().__init__(parent, width=px(40), height=px(24), bg=bg, highlightthickness=0,
                         bd=0, cursor="hand2")
        self.var, self.lo, self.hi, self.step = variable, lo, hi, step
        self.bind("<Configure>", lambda e: self._redraw())
        self.bind("<Button-1>", self._on_mouse)
        self.bind("<B1-Motion>", self._on_mouse)
        self.var.trace_add("write", lambda *a: self._redraw())

    def _redraw(self):
        self.delete("all")
        w = self.winfo_width()
        if w < 30:
            return
        pad = px(10)
        cy = px(12)
        frac = (self.var.get() - self.lo) / (self.hi - self.lo)
        frac = min(1.0, max(0.0, frac))
        x = pad + frac * (w - 2 * pad)
        self.create_line(pad, cy, w - pad, cy, width=px(4), fill=BORDER,
                         capstyle="round")
        self.create_line(pad, cy, x, cy, width=px(4), fill=ACCENT, capstyle="round")
        r = px(8)
        self.create_oval(x - r, cy - r, x + r, cy + r, fill="#ffffff",
                         outline=ACCENT, width=px(2))

    def _on_mouse(self, event):
        w = self.winfo_width()
        pad = px(10)
        frac = min(1.0, max(0.0, (event.x - pad) / max(1, (w - 2 * pad))))
        val = self.lo + frac * (self.hi - self.lo)
        val = round(val / self.step) * self.step
        self.var.set(min(self.hi, max(self.lo, val)))


# ----------------------------------------------------------------------------
# Logo / icon
# ----------------------------------------------------------------------------
def logo_keys(s):
    """Key rectangles of the little keyboard used in the logo (size s x s)."""
    m, g, kh = s * 0.2, s * 0.05, s * 0.11
    kw = (s - 2 * m - 3 * g) / 4
    keys = []
    y = s * 0.28
    for i in range(4):
        x = m + i * (kw + g)
        keys.append((x, y, x + kw, y + kh))
    y += kh + g * 1.2
    off = kw / 2 + g / 2
    for i in range(3):
        x = m + off + i * (kw + g)
        keys.append((x, y, x + kw, y + kh))
    y += kh + g * 1.2
    keys.append((m + kw * 0.8, y, s - m - kw * 0.8, y + kh))
    return keys


def round_rect(c, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


def draw_logo(canvas, s):
    round_rect(canvas, 1, 1, s - 1, s - 1, s * 0.28, fill=ACCENT, outline="")
    for x1, y1, x2, y2 in logo_keys(s):
        canvas.create_rectangle(x1, y1, x2, y2, fill="#ece9ff", outline="")


def make_icon(size=64):
    """Window / taskbar icon drawn at runtime (no image files needed)."""
    img = tk.PhotoImage(width=size, height=size)
    r = size * 0.28
    top, bottom = (0x8B, 0x7C, 0xF6), (0x5B, 0x4B, 0xD6)
    for y in range(size):
        cy = min(max(y, r), size - 1 - r)
        xs = [x for x in range(size)
              if (x - min(max(x, r), size - 1 - r)) ** 2 + (y - cy) ** 2 <= r * r]
        if not xs:
            continue
        t = y / (size - 1)
        col = "#%02x%02x%02x" % tuple(int(a + (b - a) * t) for a, b in zip(top, bottom))
        img.put(col, to=(xs[0], y, xs[-1] + 1, y + 1))
    for x1, y1, x2, y2 in logo_keys(size):
        img.put("#f3f1ff", to=(int(x1), int(y1), max(int(x1) + 1, int(x2)),
                               max(int(y1) + 1, int(y2))))
    return img


def style_titlebar(root):
    """Windows 10/11: tint the native title bar to match the app (dark, seamless).
    Keeps all native behaviour (resize, minimize, snap). No effect on other systems."""
    if sys.platform != "win32":
        return
    try:
        from ctypes import wintypes
        user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                              ctypes.c_void_p, wintypes.DWORD]
        root.update_idletasks()
        hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()

        def set_attr(attr, value):
            v = ctypes.c_int(value)
            return dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), ctypes.sizeof(v))

        def colorref(h):  # "#rrggbb" -> 0x00bbggrr
            return int(h[1:3], 16) | (int(h[3:5], 16) << 8) | (int(h[5:7], 16) << 16)

        if set_attr(20, 1) != 0:       # immersive dark mode (Win10 2004+ / Win11)
            set_attr(19, 1)            # older Win10 builds
        set_attr(35, colorref(BG))     # caption color  (Win11)
        set_attr(36, colorref(MUTED))  # caption text   (Win11)
        set_attr(34, colorref(BORDER)) # window border  (Win11)
    except Exception:
        pass


# ----------------------------------------------------------------------------
# Application
# ----------------------------------------------------------------------------
class App:
    PRESETS = {
        "Relaxed": dict(wpm=40, variation=50, typos=3, pauses=3, dynamics=80),
        "Natural": dict(wpm=60, variation=40, typos=2, pauses=1, dynamics=70),
        "Fast": dict(wpm=110, variation=30, typos=1, pauses=0.5, dynamics=50),
        "Steady": dict(wpm=90, variation=5, typos=0, pauses=0, dynamics=0),
    }

    def __init__(self, root):
        self.root = root
        root.title("Typing Emulator")
        root.minsize(px(900), px(680))
        root.configure(bg=BG)
        w, h = px(1020), px(720)
        x = max(0, (root.winfo_screenwidth() - w) // 2)
        y = max(0, (root.winfo_screenheight() - h) // 2 - px(20))
        root.geometry(f"{w}x{h}+{x}+{y}")
        try:
            self._icon = make_icon(64)
            root.iconphoto(True, self._icon)
        except Exception:
            pass

        self.stop_flag = threading.Event()
        self.running = False

        self._setup_fonts()
        self._setup_styles()

        self.vars = {
            "wpm": tk.DoubleVar(value=60),
            "variation": tk.DoubleVar(value=40),
            "typos": tk.DoubleVar(value=2),
            "pauses": tk.DoubleVar(value=1),
            "dynamics": tk.DoubleVar(value=70),
            "countdown": tk.DoubleVar(value=5),
        }

        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        self._build_header()
        self._build_body()
        self._build_footer()

        self.vars["wpm"].trace_add("write", lambda *a: self._update_stats())
        self._update_stats()
        self._set_status("Ready  -  press Esc to stop at any time", "idle")

        self.listener = keyboard.Listener(on_press=self._on_key)
        self.listener.daemon = True
        self.listener.start()
        root.protocol("WM_DELETE_WINDOW", self._on_close)

        root.after(60, lambda: style_titlebar(root))

    # ------------------------------------------------------------- setup
    def _setup_fonts(self):
        fams = set(tkfont.families(self.root))

        def pick(*names):
            for n in names:
                if n in fams:
                    return n
            return "Helvetica"

        ui = pick("Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Helvetica Neue",
                  "Inter", "Ubuntu", "Noto Sans", "DejaVu Sans")
        self.f_title = (ui, 20, "bold")
        self.f_h2 = (ui, 12, "bold")
        self.f_body = (ui, 10)
        self.f_small = (ui, 9)
        self.f_text = (ui, 11)
        self.f_btn = (ui, 10, "bold")
        self.f_chip = (ui, 9, "bold")

    def _setup_styles(self):
        st = ttk.Style(self.root)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("Accent.Horizontal.TProgressbar", troughcolor=CARD_2, background=ACCENT,
                     bordercolor=BG, lightcolor=ACCENT, darkcolor=ACCENT, thickness=px(6))
        st.configure("Dark.Vertical.TScrollbar", background=CARD_2, troughcolor=INPUT,
                     bordercolor=INPUT, arrowcolor=MUTED, lightcolor=CARD_2,
                     darkcolor=CARD_2, gripcount=0)
        st.map("Dark.Vertical.TScrollbar", background=[("active", BORDER)])

    def _card(self, parent):
        outer = tk.Frame(parent, bg=BORDER)
        inner = tk.Frame(outer, bg=CARD)
        inner.pack(fill="both", expand=True, padx=1, pady=1)
        return outer, inner

    # ------------------------------------------------------------ header
    def _build_header(self):
        head = tk.Frame(self.root, bg=BG)
        head.grid(row=0, column=0, sticky="ew", padx=24, pady=(14, 14))
        head.columnconfigure(1, weight=1)

        left = tk.Frame(head, bg=BG)
        left.grid(row=0, column=0, sticky="w")
        logo = tk.Canvas(left, width=px(46), height=px(46), bg=BG, highlightthickness=0)
        logo.pack(side="left", padx=(0, 14))
        draw_logo(logo, px(46))
        titles = tk.Frame(left, bg=BG)
        titles.pack(side="left")
        tk.Label(titles, text="Typing Emulator", font=self.f_title, bg=BG,
                 fg=TEXT).pack(anchor="w")
        tk.Label(titles, text="Human-like typing for any text field", font=self.f_body,
                 bg=BG, fg=MUTED).pack(anchor="w")

        tk.Label(head, text="  Esc = stop  ", font=self.f_chip, bg=CARD_2, fg=MUTED,
                 padx=6, pady=5).grid(row=0, column=1, sticky="e")

    # -------------------------------------------------------------- body
    def _build_body(self):
        body = tk.Frame(self.root, bg=BG)
        body.grid(row=1, column=0, sticky="nsew", padx=24)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=0, minsize=px(390))
        body.rowconfigure(0, weight=1)

        self._build_text_card(body)
        self._build_settings_card(body)

    def _build_text_card(self, body):
        outer, inner = self._card(body)
        outer.grid(row=0, column=0, sticky="nsew", padx=(0, 14))

        head = tk.Frame(inner, bg=CARD)
        head.pack(fill="x", padx=18, pady=(16, 10))
        tk.Label(head, text="Text to type", font=self.f_h2, bg=CARD, fg=TEXT).pack(side="left")
        self.stats = tk.Label(head, text="", font=self.f_small, bg=CARD, fg=MUTED)
        self.stats.pack(side="right")

        box = tk.Frame(inner, bg=INPUT)
        box.pack(fill="both", expand=True, padx=18)
        self.text = tk.Text(box, wrap="word", undo=True, width=10, height=6, bg=INPUT, fg=TEXT,
                            insertbackground=ACCENT, selectbackground=ACCENT_DIM,
                            selectforeground="#ffffff", relief="flat", bd=0,
                            highlightthickness=0, padx=14, pady=12, font=self.f_text,
                            spacing3=4)
        sb = ttk.Scrollbar(box, orient="vertical", command=self.text.yview,
                           style="Dark.Vertical.TScrollbar")
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.bind("<<Modified>>", self._on_text_modified)

        self.placeholder = tk.Label(box, text="Paste or type the text you want typed out...",
                                    bg=INPUT, fg=MUTED, font=self.f_text)
        self.placeholder.place(x=16, y=12)
        self.placeholder.bind("<Button-1>", lambda e: self.text.focus_set())

        actions = tk.Frame(inner, bg=CARD)
        actions.pack(fill="x", padx=18, pady=(12, 16))
        for label, cmd in (("Paste", self._paste), ("Open file...", self._load_file),
                           ("Clear", self._clear)):
            FlatButton(actions, label, cmd, style="secondary", font=self.f_small,
                       padx=14, pady=6).pack(side="left", padx=(0, 8))

    def _build_settings_card(self, body):
        outer, inner = self._card(body)
        outer.configure(width=px(390), height=px(460))
        outer.pack_propagate(False)          # fixed width: content can never push the layout
        outer.grid(row=0, column=1, sticky="nsew")

        tk.Label(inner, text="Typing behavior", font=self.f_h2, bg=CARD,
                 fg=TEXT).pack(anchor="w", padx=18, pady=(16, 10))

        # presets
        presets = tk.Frame(inner, bg=CARD)
        presets.pack(fill="x", padx=18, pady=(0, 8))
        for i, name in enumerate(self.PRESETS):
            presets.columnconfigure(i, weight=1, uniform="p")
            FlatButton(presets, name, lambda n=name: self._apply_preset(n),
                       style="secondary", font=self.f_small, padx=4, pady=6
                       ).grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 4, 0))

        specs = [
            ("Speed", "words/min", "wpm", 10, 200, 1, "{:.0f} WPM"),
            ("Rhythm variation", "timing randomness", "variation", 0, 100, 1, "{:.0f}%"),
            ("Typo rate", "fixed by backspace", "typos", 0, 10, 0.5, "{:.1f}%"),
            ("Thinking pauses", "hesitations", "pauses", 0, 10, 0.5, "{:.1f}%"),
            ("Keyboard dynamics", "near/far keys", "dynamics", 0, 100, 1,
             "{:.0f}%"),
            ("Start countdown", "before it starts", "countdown", 2, 15, 1,
             "{:.0f} s"),
        ]
        for title, hint, key, lo, hi, step, fmt in specs:
            self._setting_row(inner, title, hint, self.vars[key], lo, hi, step, fmt)
        tk.Frame(inner, bg=CARD, height=10).pack()

    def _setting_row(self, parent, title, hint, var, lo, hi, step, fmt):
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", padx=18, pady=(7, 0))
        top = tk.Frame(row, bg=CARD)
        top.pack(fill="x")
        tk.Label(top, text=title, font=self.f_body, bg=CARD, fg=TEXT).pack(side="left")
        tk.Label(top, text="  " + hint, font=self.f_small, bg=CARD,
                 fg=MUTED).pack(side="left")
        value = tk.Label(top, text="", font=self.f_btn, bg=CARD, fg=ACCENT)
        value.pack(side="right")
        Slider(row, var, lo, hi, step, bg=CARD).pack(fill="x", pady=(2, 0))

        def refresh(*_):
            value.config(text=fmt.format(var.get()))
        var.trace_add("write", refresh)
        refresh()

    # ------------------------------------------------------------ footer
    def _build_footer(self):
        footer = tk.Frame(self.root, bg=BG)
        footer.grid(row=2, column=0, sticky="ew", padx=24, pady=(16, 20))

        self.progress = ttk.Progressbar(footer, style="Accent.Horizontal.TProgressbar",
                                        maximum=100, mode="determinate")
        self.progress.pack(fill="x", pady=(0, 14))

        row = tk.Frame(footer, bg=BG)
        row.pack(fill="x")

        left = tk.Frame(row, bg=BG)
        left.pack(side="left")
        self.dot = tk.Canvas(left, width=px(12), height=px(12), bg=BG, highlightthickness=0)
        self.dot.pack(side="left", padx=(0, 8))
        self._dot_item = self.dot.create_oval(1, 1, px(11), px(11), fill=MUTED, outline="")
        self.status = tk.Label(left, text="", font=self.f_body, bg=BG, fg=MUTED)
        self.status.pack(side="left")

        self.start_btn = FlatButton(row, "Start typing", self.start, style="primary",
                                    font=self.f_btn, padx=26, pady=10)
        self.start_btn.pack(side="right")
        self.stop_btn = FlatButton(row, "Stop", self.stop, style="danger", font=self.f_btn,
                                   padx=22, pady=10)
        self.stop_btn.pack(side="right", padx=(0, 10))
        self.stop_btn.set_enabled(False)

    # --------------------------------------------------------- UI helpers
    def ui(self, fn, *args):
        """Run `fn` on the Tk thread (safe to call from the worker)."""
        try:
            self.root.after(0, lambda: fn(*args))
        except (RuntimeError, tk.TclError):
            pass

    def _set_status(self, msg, kind="idle"):
        color = {"idle": MUTED, "run": ACCENT, "ok": SUCCESS, "warn": WARN,
                 "error": DANGER}[kind]
        self.status.config(text=msg, fg=TEXT if kind != "idle" else MUTED)
        self.dot.itemconfig(self._dot_item, fill=color)

    def _set_progress(self, value):
        self.progress["value"] = value

    def _set_running(self, running):
        self.running = running
        self.start_btn.set_enabled(not running)
        self.start_btn.set_text("Typing..." if running else "Start typing")
        self.stop_btn.set_enabled(running)

    @staticmethod
    def _fmt_time(secs):
        secs = int(round(secs))
        if secs < 60:
            return f"{secs}s"
        if secs < 3600:
            return f"{secs // 60}m {secs % 60:02d}s"
        return f"{secs // 3600}h {(secs % 3600) // 60:02d}m"

    def _update_stats(self):
        content = self.text.get("1.0", "end-1c")
        chars = len(content)
        words = len(content.split())
        if chars:
            self.placeholder.place_forget()
            wpm = max(1.0, self.vars["wpm"].get())
            eta = self._fmt_time(chars * 12 / wpm)
            self.stats.config(text=f"{chars:,} characters  |  {words:,} words  |  ~{eta}")
        else:
            self.placeholder.place(x=16, y=12)
            self.stats.config(text="0 characters")

    def _on_text_modified(self, _):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            self._update_stats()

    def _paste(self):
        try:
            clip = self.root.clipboard_get()
        except tk.TclError:
            self._set_status("Clipboard is empty", "warn")
            return
        self.text.insert("insert", clip)
        self.text.focus_set()

    def _clear(self):
        self.text.delete("1.0", "end")

    def _load_file(self):
        path = filedialog.askopenfilename(
            filetypes=[("Text files", "*.txt *.md"), ("All files", "*.*")])
        if path:
            with open(path, encoding="utf-8", errors="replace") as f:
                self.text.delete("1.0", "end")
                self.text.insert("1.0", f.read())

    def _apply_preset(self, name):
        for key, val in self.PRESETS[name].items():
            self.vars[key].set(val)

    def _on_close(self):
        self.stop_flag.set()
        try:
            self.listener.stop()
        except Exception:
            pass
        self.root.destroy()

    # ----------------------------------------------------------- control
    def _on_key(self, key):
        if key == keyboard.Key.esc and self.running:
            self.stop()

    def stop(self):
        self.stop_flag.set()

    def start(self):
        if self.running:
            return
        content = self.text.get("1.0", "end-1c")
        if not content.strip():
            self._set_status("Enter some text first", "error")
            return
        cfg = {k: v.get() for k, v in self.vars.items()}  # snapshot for the worker thread
        cfg["countdown"] = int(cfg["countdown"])
        self.stop_flag.clear()
        self._set_progress(0)
        self._set_running(True)
        threading.Thread(target=self.worker, args=(content, cfg), daemon=True).start()

    # ------------------------------------------------------------ typing
    def sleep(self, sec):
        """Interruptible sleep. Returns False if stop was requested."""
        end = time.time() + sec
        while time.time() < end:
            if self.stop_flag.is_set():
                return False
            time.sleep(min(0.02, max(0.0, end - time.time())))
        return not self.stop_flag.is_set()

    @staticmethod
    def char_delay(cfg, ch, base, nxt=None):
        """Pause after typing `ch`, before the next character `nxt`."""
        spread = cfg["variation"] / 100
        strength = cfg["dynamics"] / 100
        d = base * random.uniform(1 - spread, 1 + spread)
        if nxt is not None:
            d *= transition_multiplier(ch, nxt, strength)
            if rarity(nxt) > 0.8:            # hunting for a rare key
                d += random.uniform(0.08, 0.3) * strength
        if ch in ".!?":
            d += random.uniform(0.25, 0.6)
        elif ch in ",;:":
            d += random.uniform(0.1, 0.3)
        elif ch == "\n":
            d += random.uniform(0.3, 0.8)
        elif ch == " ":
            d += random.uniform(0, 0.05)
        return max(0.01, d)

    @staticmethod
    def type_char(ch):
        if ch == "\n":
            kb.press(keyboard.Key.enter)
            kb.release(keyboard.Key.enter)
        elif ch == "\t":
            kb.press(keyboard.Key.tab)
            kb.release(keyboard.Key.tab)
        else:
            kb.type(ch)

    @staticmethod
    def backspace():
        kb.press(keyboard.Key.backspace)
        kb.release(keyboard.Key.backspace)

    def worker(self, content, cfg):
        total = len(content)
        i = 0
        try:
            # countdown: time to click into the target document
            for s in range(cfg["countdown"], 0, -1):
                self.ui(self._set_status,
                        f"Click into your document...  starting in {s} s", "run")
                if not self.sleep(1):
                    self.ui(self._set_status, "Stopped before typing started", "warn")
                    return

            base = 60.0 / (cfg["wpm"] * 5)  # one word = 5 characters
            typo_p = cfg["typos"] / 100
            pause_p = cfg["pauses"] / 100

            while i < total:
                if self.stop_flag.is_set():
                    break
                ch = content[i]

                # typo: wrong key -> notice -> backspace -> correct key
                if ch.isalpha() and random.random() < typo_p and (wrong := neighbor(ch)):
                    self.type_char(wrong)
                    if not self.sleep(self.char_delay(cfg, ch, base) + random.uniform(0.1, 0.4)):
                        self.backspace()
                        break
                    extra = ""
                    for _ in range(random.choice([0, 0, 1, 2])):
                        j = i + 1 + len(extra)
                        if j < total and content[j] not in "\n\t":
                            extra += content[j]
                            self.type_char(content[j])
                            self.sleep(self.char_delay(cfg, content[j], base))
                    self.sleep(random.uniform(0.15, 0.4))
                    for _ in range(1 + len(extra)):
                        self.backspace()
                        self.sleep(random.uniform(0.04, 0.1))

                self.type_char(ch)
                i += 1

                if random.random() < pause_p:
                    self.sleep(random.uniform(0.8, 2.5))
                nxt = content[i] if i < total else None
                if not self.sleep(self.char_delay(cfg, ch, base, nxt)):
                    break

                if i % 8 == 0 or i == total:
                    self.ui(self._set_progress, i * 100 / total)
                    self.ui(self._set_status,
                            f"Typing...  {i:,} / {total:,} characters", "run")

            if self.stop_flag.is_set() and i < total:
                self.ui(self._set_status, f"Stopped at {i:,} / {total:,} characters", "warn")
            else:
                self.ui(self._set_progress, 100)
                self.ui(self._set_status, f"Done  -  {total:,} characters typed", "ok")
        finally:
            self.ui(self._set_running, False)


if __name__ == "__main__":
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # crisp text on HiDPI screens
        except Exception:
            pass
        try:  # own taskbar identity instead of being grouped under python.exe
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TypingEmulator.App")
        except Exception:
            pass
    root = tk.Tk()
    UI_SCALE = max(1.0, root.winfo_fpixels("1i") / 96)
    App(root)
    root.mainloop()
