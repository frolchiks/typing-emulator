"""
Typing Emulator (PySide6 / Qt edition)
======================================
Types text into whatever field has focus (Google Docs, a browser, an editor...)
as if a person were typing it: variable speed, thinking pauses, realistic typos
that get corrected, and timing that follows the physical keyboard layout.

Install:  pip install pynput PySide6
Run:      python typing_emulator.py

How to use:
 1. Paste your text and pick a preset (or tune the sliders).
 2. Press "Start typing" and, during the countdown, click into the target
    document so the cursor is blinking there.
 3. Press Esc at any time to stop.
"""

import ctypes
import math
import random
import re
import sys
import threading
import time
import traceback
from collections import Counter

from pynput import keyboard
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QIcon, QLinearGradient,
                           QPainter, QPen, QPixmap)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QCheckBox, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar,
                               QPushButton, QScrollArea, QSlider, QVBoxLayout, QWidget)

kb = keyboard.Controller()

# ----------------------------------------------------------------------------
# Reliable control keys (Backspace / Enter / Tab)
# ----------------------------------------------------------------------------
# Browsers and web editors such as Google Docs can ignore a key whose press and
# release arrive in the same instant, or that has no hardware scan code. On Windows
# we therefore send real scan-code events with a short hold time (like a finger);
# elsewhere we fall back to pynput with the same hold time.
SCANCODES = {"backspace": 0x0E, "enter": 0x1C, "tab": 0x0F}
PYNPUT_KEYS = {"backspace": keyboard.Key.backspace, "enter": keyboard.Key.enter,
               "tab": keyboard.Key.tab}

if sys.platform == "win32":
    from ctypes import wintypes

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                    ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                    ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                    ("dwExtraInfo", ctypes.c_size_t)]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD),
                    ("wParamH", wintypes.WORD)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]

    # ВАЖНО: отдельный экземпляр WinDLL. ctypes.windll.user32 кэшируется и общий с pynput;
    # переопределение argtypes у общей SendInput ломало kb.type() в pynput (ArgumentError).
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
    _user32.SendInput.restype = wintypes.UINT

    def _send_scan(scan, up):
        flags = 0x0008 | (0x0002 if up else 0)          # SCANCODE [| KEYUP]
        inp = _INPUT(type=1, ki=_KEYBDINPUT(0, scan, flags, 0, 0))
        return _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)) == 1

    def _send_unit(unit, up):
        flags = 0x0004 | (0x0002 if up else 0)          # UNICODE [| KEYUP]
        inp = _INPUT(type=1, ki=_KEYBDINPUT(0, unit, flags, 0, 0))
        return _user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)) == 1

    def type_unicode(ch):
        """Type a character by its Unicode code, independent of the keyboard layout."""
        data = ch.encode("utf-16-le")
        units = [int.from_bytes(data[i:i + 2], "little") for i in range(0, len(data), 2)]
        for u in units:
            if not _send_unit(u, False):
                return False
            time.sleep(random.uniform(0.01, 0.03))
            _send_unit(u, True)
        return True
else:
    def _send_scan(scan, up):
        return False

    def type_unicode(ch):
        return False


def tap_key(name):
    """Press and release a control key with a human-like hold time."""
    hold = random.uniform(0.03, 0.08)
    scan = SCANCODES[name]
    if _send_scan(scan, False):
        time.sleep(hold)
        _send_scan(scan, True)
        return
    key = PYNPUT_KEYS[name]
    kb.press(key)
    time.sleep(hold)
    kb.release(key)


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

QSS = f"""
#window {{ background: {BG}; }}
#panel  {{ background: {BG}; border: 1px solid {BORDER}; }}
#card   {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}

QLabel {{ color: {TEXT}; background: transparent; }}
#title    {{ font-size: 20pt; font-weight: 700; }}
#subtitle {{ color: {MUTED}; font-size: 10pt; }}
#chip     {{ background: {CARD_2}; color: {MUTED}; border-radius: 6px;
             padding: 5px 10px; font-size: 9pt; font-weight: 700; }}
#h2       {{ font-size: 12pt; font-weight: 700; }}
#muted    {{ color: {MUTED}; font-size: 9pt; }}
#rowTitle {{ font-size: 10pt; }}
#rowHint  {{ color: {MUTED}; font-size: 9pt; }}
#rowValue {{ color: {ACCENT}; font-size: 10pt; font-weight: 700; }}
#status   {{ color: {MUTED}; font-size: 10pt; }}

QPlainTextEdit {{
    background: {INPUT}; color: {TEXT}; border: none; border-radius: 8px;
    padding: 10px; font-size: 11pt;
    selection-background-color: {ACCENT_DIM}; selection-color: #ffffff;
}}
#settingsScroll, #settingsScroll > QWidget, #scrollInner {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: #2b3242; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #3a4258; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}

QPushButton {{
    background: {CARD_2}; color: {TEXT}; border: none; border-radius: 8px;
    padding: 8px 16px; font-weight: 600; font-size: 10pt;
}}
QPushButton:hover    {{ background: {BORDER}; }}
QPushButton:disabled {{ background: #1a1e27; color: #555d70; }}
QPushButton#small  {{ padding: 6px 14px; font-size: 9pt; }}
QPushButton#preset {{ padding: 6px 0; font-size: 9pt; }}
QPushButton#primary {{ background: {ACCENT}; color: #ffffff; padding: 10px 28px; }}
QPushButton#primary:hover    {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background: #1a1e27; color: #555d70; }}
QPushButton#danger  {{ background: #3a1f26; color: #ff8f8f; padding: 10px 24px; }}
QPushButton#danger:hover    {{ background: #4b2630; }}
QPushButton#danger:disabled {{ background: #1a1e27; color: #555d70; }}

QCheckBox {{ color: {TEXT}; spacing: 8px; font-size: 9pt; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 4px;
                       border: 1px solid #3a4258; background: {INPUT}; }}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}

QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: #ffffff; border: 2px solid {ACCENT};
    width: 12px; height: 12px; margin: -7px 0; border-radius: 8px;
}}

QProgressBar {{ background: {CARD_2}; border: none; border-radius: 3px;
               min-height: 6px; max-height: 6px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}
"""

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
# Typing plan: phrases, word length / frequency, repeated characters
# ----------------------------------------------------------------------------
WORD_RE = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*")
SENT_END = set(".!?…")
CLAUSE_END = set(",;:—–")
CLOSERS = set("\"'»”’)]}")


def word_factor(length, count, max_count, strength):
    """Speed factor for a word: short words are quicker than long ones, and words that
    repeat often in the text are quicker than rare ones. < 1 is faster."""
    len_f = min(1.4, max(0.75, 0.7 + 0.065 * length))
    freq_f = 1.0
    if max_count > 1 and count > 1:
        freq_f = 1.0 - 0.35 * math.log(count) / math.log(max_count)
    return 1 + strength * (len_f * freq_f - 1)


def pause_for(kind, phrase_pause, uniform):
    """Length of the break between two phrases."""
    if kind == "para":      # new line
        return phrase_pause * uniform(1.3, 2.4)
    if kind == "sent":      # . ! ? ...
        return phrase_pause * uniform(0.9, 1.8)
    if kind == "clause":    # , ; : dash
        return phrase_pause * uniform(0.4, 0.9)
    return phrase_pause * uniform(0.4, 0.8)   # phrase that got too long


class TypingPlan:
    """Pre-computed structure of the text: where phrases end, how long each word is
    and how often it occurs. Gives the delay to wait after every character."""

    def __init__(self, content, max_words=7, jitter=True):
        self.content = content
        n = len(content)
        self.wlen = [0] * n          # length of the word a character belongs to
        self.wcnt = [1] * n          # how many times that word occurs in the text
        self.pauses = {}             # index of last char of a phrase -> break kind

        matches = list(WORD_RE.finditer(content))
        counts = Counter(m.group().lower() for m in matches)
        self.max_cnt = max(counts.values(), default=1)
        starts = set()
        for m in matches:
            starts.add(m.start())
            length, cnt = m.end() - m.start(), counts[m.group().lower()]
            for k in range(m.start(), m.end()):
                self.wlen[k], self.wcnt[k] = length, cnt

        def pick():
            if not jitter:
                return max(2, max_words)
            return random.randint(max(2, max_words - 2), max(2, max_words) + 2)

        target, words, pending = pick(), 0, None
        for i, ch in enumerate(content):
            if i in starts:
                if words >= target and i > 0 and (i - 1) not in self.pauses:
                    self.pauses[i - 1] = "len"           # phrase got long: break here
                    words, target, pending = 0, pick(), None
                words += 1
            if ch == "\n":
                if i + 1 < n and content[i + 1] != "\n":
                    self.pauses[i] = "para"
                words, target, pending = 0, pick(), None
            elif ch in SENT_END or ch in CLAUSE_END:
                pending = "sent" if (ch in SENT_END or pending == "sent") else "clause"
            elif ch in " \t":
                if pending and i + 1 < n and content[i + 1] not in " \t\n":
                    self.pauses[i] = pending             # phrase ends after ". " / ", "
                    words, target = 0, pick()
                pending = None
            elif ch not in CLOSERS:
                pending = None                           # e.g. 3.14 or a,b: not a break

    def delay_after(self, i, cfg, base, uniform):
        """Seconds to wait after typing content[i], before content[i + 1]."""
        c, n = self.content, len(self.content)
        if i + 1 >= n:
            return 0.0
        ch, nxt = c[i], c[i + 1]
        if ch == nxt:
            d = uniform(0.012, 0.045)            # identical keys in a row: almost instant
        else:
            spread = cfg["variation"] / 100
            d = base * uniform(1 - spread, 1 + spread)
            d *= transition_multiplier(ch, nxt, cfg["dynamics"] / 100)
            wi = i if self.wlen[i] else i + 1
            if self.wlen[wi]:
                d *= word_factor(self.wlen[wi], self.wcnt[wi], self.max_cnt,
                                 cfg["word_rhythm"] / 100)
            if rarity(nxt) > 0.8:                # hunting for a rare key
                d += uniform(0.08, 0.3) * cfg["dynamics"] / 100
            d = max(0.01, d)
        kind = self.pauses.get(i)
        if kind:
            d += pause_for(kind, cfg["phrase_pause"], uniform)
        return d


def prepare_text(text, join_lines=True):
    """Text exactly as it will be typed.
    With join_lines, a single line break (a wrapped line) becomes one space so words never
    stick together, while blank lines still start a new paragraph,
    and list items ("- ", "1. ") stay on their own line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not join_lines:
        return text
    parts = re.split(r"(\n[ \t]*\n\s*)", text)       # odd items = paragraph separators
    for k in range(0, len(parts), 2):
        parts[k] = re.sub(r"(?<=\S)[ \t]*\n[ \t]*(?=(?![-*•–—]\s|\d+[.)]\s)\S)", " ", parts[k])
    return "".join(parts)


def estimate_seconds(content, cfg):
    """Expected total typing time (no randomness)."""
    if not content:
        return 0.0
    sample = content[:30000]                     # keep the estimate cheap on huge texts
    plan = TypingPlan(sample, cfg["phrase_len"], jitter=False)
    mid = lambda a, b: (a + b) / 2
    base = 60.0 / (max(1.0, cfg["wpm"]) * 5)
    total = sum(plan.delay_after(i, cfg, base, mid) for i in range(len(sample)))
    letters = sum(ch.isalpha() for ch in sample)
    total += len(sample) * cfg["pauses"] / 100 * 1.65 + letters * cfg["typos"] / 100 * 0.9
    return total * len(content) / len(sample)


# ----------------------------------------------------------------------------
# Logo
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


def paint_logo(p, s):
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    grad = QLinearGradient(0, 0, 0, s)
    grad.setColorAt(0, QColor("#8b7cf6"))
    grad.setColorAt(1, QColor("#5b4bd6"))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.28, s * 0.28)
    p.setBrush(QColor("#f3f1ff"))
    for x1, y1, x2, y2 in logo_keys(s):
        p.drawRoundedRect(QRectF(x1, y1, x2 - x1, y2 - y1), s * 0.025, s * 0.025)


def logo_pixmap(size):
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    paint_logo(p, size)
    p.end()
    return pm


class LogoWidget(QWidget):
    def __init__(self, size):
        super().__init__()
        self._s = size
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        paint_logo(p, self._s)


# ----------------------------------------------------------------------------
# Custom widgets
# ----------------------------------------------------------------------------
class WindowButton(QAbstractButton):
    """Minimize / maximize / close button for the custom title bar."""

    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self._hover = False
        self.setFixedSize(46, 36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_kind(self, kind):
        self.kind = kind
        self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        close = self.kind == "close"
        if self._hover:
            p.fillRect(self.rect(), QColor(DANGER if close else CARD_2))
        col = "#ffffff" if (self._hover and close) else (TEXT if self._hover else MUTED)
        p.setPen(QPen(QColor(col), 1.2))
        cx, cy, r = self.width() / 2, self.height() / 2, 5.0
        if self.kind == "min":
            p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        elif self.kind == "max":
            p.drawRect(QRectF(cx - r, cy - r, 2 * r, 2 * r))
        elif self.kind == "restore":
            p.drawRect(QRectF(cx - r, cy - r + 2, 2 * r - 2, 2 * r - 2))
            p.drawPolyline([QPointF(cx - r + 2, cy - r + 2), QPointF(cx - r + 2, cy - r),
                            QPointF(cx + r, cy - r), QPointF(cx + r, cy + r - 2),
                            QPointF(cx + r - 2, cy + r - 2)])
        else:
            p.drawLine(QPointF(cx - r, cy - r), QPointF(cx + r, cy + r))
            p.drawLine(QPointF(cx - r, cy + r), QPointF(cx + r, cy - r))


class ClickSlider(QSlider):
    """Slider that jumps to the clicked position instead of paging."""

    def wheelEvent(self, e):
        e.ignore()   # let the surrounding scroll area handle the wheel

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            pad = 8
            frac = (e.position().x() - pad) / max(1, self.width() - 2 * pad)
            frac = min(1.0, max(0.0, frac))
            self.setValue(self.minimum() + round(frac * (self.maximum() - self.minimum())))
        super().mousePressEvent(e)


class SettingSlider(QWidget):
    """Title + hint + live value + slider; supports fractional steps."""
    changed = Signal()

    def __init__(self, title, hint, lo, hi, step, fmt, value):
        super().__init__()
        self.step, self.fmt = step, fmt
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(0)
        t = QLabel(title)
        t.setObjectName("rowTitle")
        h = QLabel(hint)
        h.setObjectName("rowHint")
        self.val = QLabel()
        self.val.setObjectName("rowValue")
        top.addWidget(t)
        top.addSpacing(8)
        top.addWidget(h)
        top.addStretch(1)
        top.addWidget(self.val)
        v.addLayout(top)

        self.slider = ClickSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(round(lo / step), round(hi / step))
        self.slider.setCursor(Qt.CursorShape.PointingHandCursor)
        self.slider.valueChanged.connect(self._on_change)
        v.addWidget(self.slider)
        self.set_value(value)

    def value(self):
        return self.slider.value() * self.step

    def set_value(self, v):
        self.slider.setValue(round(v / self.step))
        self._on_change()

    def _on_change(self, *_):
        self.val.setText(self.fmt.format(self.value()))
        self.changed.emit()


class TitleBar(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.win = window
        self.setFixedHeight(68)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        left = QWidget()
        ll = QHBoxLayout(left)
        ll.setContentsMargins(24, 12, 0, 8)
        ll.setSpacing(14)
        ll.addWidget(LogoWidget(46))
        titles = QVBoxLayout()
        titles.setSpacing(0)
        t1 = QLabel("Typing Emulator")
        t1.setObjectName("title")
        t2 = QLabel("Human-like typing for any text field")
        t2.setObjectName("subtitle")
        titles.addWidget(t1)
        titles.addWidget(t2)
        ll.addLayout(titles)
        lay.addWidget(left)
        lay.addStretch(1)

        chip = QLabel("Esc = stop   |   F9 = pause")
        chip.setObjectName("chip")
        lay.addWidget(chip, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addSpacing(16)

        self.btn_min = WindowButton("min")
        self.btn_max = WindowButton("max")
        self.btn_close = WindowButton("close")
        self.btn_min.clicked.connect(window.showMinimized)
        self.btn_max.clicked.connect(window.toggle_maximize)
        self.btn_close.clicked.connect(window.close)
        for b in (self.btn_min, self.btn_max, self.btn_close):
            lay.addWidget(b, 0, Qt.AlignmentFlag.AlignTop)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.win.windowHandle():
            self.win.windowHandle().startSystemMove()   # native drag, snapping included

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.win.toggle_maximize()


# ----------------------------------------------------------------------------
# Typing worker (runs in its own thread)
# ----------------------------------------------------------------------------
class TypingWorker(QThread):
    status = Signal(str, str)      # message, kind (idle/run/ok/warn/error)
    progress = Signal(int)         # 0..1000
    paused_changed = Signal(bool)  # True while paused

    def __init__(self, content, cfg):
        super().__init__()
        self.content, self.cfg = content, cfg
        self._stop_evt = threading.Event()
        self._pause_evt = threading.Event()
        self._resume_delay = 0
        self.typed, self.total = 0, len(content)

    def stop(self):
        self._stop_evt.set()

    def is_paused(self):
        return self._pause_evt.is_set()

    def toggle_pause(self, from_hotkey=False):
        """Pause / resume. After a click on the app's own button the target document has
        lost focus, so resuming that way gives a short countdown to click back into it."""
        if self._pause_evt.is_set():
            self._resume_delay = 0 if from_hotkey else 3
            self._pause_evt.clear()
        else:
            self._pause_evt.set()

    def _sleep(self, sec, pausable=True):
        """Interruptible sleep. Returns False if stop was requested.
        While paused the clock stands still; `pausable=False` is used inside a typo
        correction so a pause never leaves a wrong letter on the page."""
        end = time.time() + sec
        while True:
            if self._stop_evt.is_set():
                return False
            if pausable and self._pause_evt.is_set():
                t0 = time.time()
                self.status.emit(f"Paused at {self.typed:,} / {self.total:,}  -  "
                                 f"press F9 or Resume to continue", "warn")
                self.paused_changed.emit(True)
                while self._pause_evt.is_set() and not self._stop_evt.is_set():
                    time.sleep(0.05)
                if self._stop_evt.is_set():
                    return False
                for left in range(self._resume_delay, 0, -1):
                    self.status.emit(f"Click into your document...  resuming in {left} s", "run")
                    if not self._sleep(1, pausable=False):
                        return False
                self.paused_changed.emit(False)
                self.status.emit(f"Typing...  {self.typed:,} / {self.total:,} characters", "run")
                end += time.time() - t0
                continue
            remaining = end - time.time()
            if remaining <= 0:
                return True
            time.sleep(min(0.02, remaining))

    @staticmethod
    def plain_delay(cfg, base):
        spread = cfg["variation"] / 100
        return max(0.01, base * random.uniform(1 - spread, 1 + spread))

    @staticmethod
    def type_char(ch):
        if ch == "\n":
            tap_key("enter")
        elif ch == "\t":
            tap_key("tab")
        elif ord(ch) > 127 and type_unicode(ch):
            pass                    # ö, ä, é, ... typed by code, layout-independent
        else:
            kb.type(ch)

    @staticmethod
    def backspace():
        tap_key("backspace")

    def run(self):
        try:
            self._run()
        except Exception as exc:     # без этого поток тихо умирал, а статус застревал
            traceback.print_exc()
            self.status.emit(f"Error: {type(exc).__name__}: {exc}", "error")

    def _run(self):
        content, cfg = self.content, self.cfg
        total = len(content)
        i = 0
        plan = TypingPlan(content, cfg["phrase_len"])

        # countdown: time to click into the target document
        for s in range(cfg["countdown"], 0, -1):
            self.status.emit(f"Click into your document...  starting in {s} s", "run")
            if not self._sleep(1):
                self.status.emit("Stopped before typing started", "warn")
                return

        base = 60.0 / (cfg["wpm"] * 5)  # one word = 5 characters
        typo_p = cfg["typos"] / 100
        pause_p = cfg["pauses"] / 100

        while i < total:
            if self._stop_evt.is_set():
                break
            ch = content[i]

            # typo: wrong key -> notice -> backspace -> correct key
            if ch.isalpha() and random.random() < typo_p and (wrong := neighbor(ch)):
                self.type_char(wrong)
                if not self._sleep(self.plain_delay(cfg, base) + random.uniform(0.1, 0.4),
                                   pausable=False):
                    self.backspace()
                    break
                extra = ""
                for _ in range(random.choice([0, 0, 1, 2])):
                    j = i + 1 + len(extra)
                    if j < total and content[j] not in "\n\t":
                        extra += content[j]
                        self.type_char(content[j])
                        self._sleep(self.plain_delay(cfg, base), pausable=False)
                self._sleep(random.uniform(0.15, 0.4), pausable=False)
                for _ in range(1 + len(extra)):
                    self.backspace()
                    self._sleep(random.uniform(0.04, 0.1), pausable=False)

            self.type_char(ch)
            i += 1
            self.typed = i

            if random.random() < pause_p:                # random hesitation
                self._sleep(random.uniform(0.8, 2.5))
            # fast inside a phrase, a break between phrases
            if not self._sleep(plan.delay_after(i - 1, cfg, base, random.uniform)):
                break

            if i % 8 == 0 or i == total:
                self.progress.emit(int(i * 1000 / total))
                self.status.emit(f"Typing...  {i:,} / {total:,} characters", "run")

        if self._stop_evt.is_set() and i < total:
            self.status.emit(f"Stopped at {i:,} / {total:,} characters", "warn")
        else:
            self.progress.emit(1000)
            self.status.emit(f"Done  -  {total:,} characters typed", "ok")


# ----------------------------------------------------------------------------
# Main window
# ----------------------------------------------------------------------------
class MainWindow(QWidget):
    EDGE = 6   # invisible resize margin around the window
    PRESETS = {
        "Relaxed": dict(wpm=60, phrase_pause=1.8, phrase_len=5, word_rhythm=80,
                        variation=50, typos=3, pauses=3, dynamics=80),
        "Natural": dict(wpm=90, phrase_pause=1.0, phrase_len=7, word_rhythm=70,
                        variation=40, typos=2, pauses=1, dynamics=70),
        "Fast": dict(wpm=140, phrase_pause=0.5, phrase_len=10, word_rhythm=50,
                     variation=30, typos=1, pauses=0.5, dynamics=50),
        "Steady": dict(wpm=100, phrase_pause=0, phrase_len=20, word_rhythm=0,
                       variation=5, typos=0, pauses=0, dynamics=0),
    }

    def __init__(self):
        super().__init__()
        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowMinMaxButtonsHint)
        self.setWindowTitle("Typing Emulator")
        self.setMouseTracking(True)
        self.setMinimumSize(900, 660)
        self.resize(1020, 720)
        self.worker = None
        self._stats_timer = QTimer(self)      # debounce the time estimate
        self._stats_timer.setSingleShot(True)
        self._stats_timer.setInterval(150)
        self._stats_timer.timeout.connect(self._update_stats_now)

        # outer layout leaves an EDGE-wide strip that belongs to the window itself,
        # which is where we detect the mouse for native resizing
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(*(self.EDGE,) * 4)
        self.panel = QFrame()
        self.panel.setObjectName("panel")
        self.panel.setCursor(Qt.CursorShape.ArrowCursor)
        self.outer.addWidget(self.panel)

        root = QVBoxLayout(self.panel)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.titlebar = TitleBar(self)
        root.addWidget(self.titlebar)

        body = QHBoxLayout()
        body.setContentsMargins(24, 6, 24, 0)
        body.setSpacing(14)
        body.addWidget(self._build_text_card(), 1)
        body.addWidget(self._build_settings_card(), 0)
        root.addLayout(body, 1)
        root.addWidget(self._build_footer())

        for sl in self.sliders.values():
            sl.changed.connect(self._update_stats)
        self._update_stats_now()
        self._set_status("Ready  -  press Esc to stop at any time", "idle")

        self.listener = keyboard.Listener(on_press=self._on_key)
        self.listener.daemon = True
        self.listener.start()

    # ------------------------------------------------------------- build
    def _build_text_card(self):
        card = QFrame()
        card.setObjectName("card")
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)

        head = QHBoxLayout()
        h2 = QLabel("Text to type")
        h2.setObjectName("h2")
        self.stats = QLabel()
        self.stats.setObjectName("muted")
        head.addWidget(h2)
        head.addStretch(1)
        head.addWidget(self.stats)
        v.addLayout(head)

        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Paste or type the text you want typed out...")
        self.text.textChanged.connect(self._update_stats)
        v.addWidget(self.text, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        for label, cmd in (("Paste", self._paste), ("Open file...", self._load_file),
                           ("Clear", self.text.clear)):
            b = QPushButton(label)
            b.setObjectName("small")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(cmd)
            actions.addWidget(b)
        actions.addStretch(1)
        self.join_check = QCheckBox("Line breaks become spaces")
        self.join_check.setChecked(True)
        self.join_check.setCursor(Qt.CursorShape.PointingHandCursor)
        self.join_check.setToolTip("A single line break is typed as a space (wrapped text).\n"
                                   "Blank lines still start a new paragraph.")
        self.join_check.toggled.connect(self._update_stats)
        actions.addWidget(self.join_check)
        v.addLayout(actions)
        return card

    def _build_settings_card(self):
        card = QFrame()
        card.setObjectName("card")
        card.setFixedWidth(390)
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 16, 10, 16)
        v.setSpacing(12)

        h2 = QLabel("Typing behavior")
        h2.setObjectName("h2")
        v.addWidget(h2)

        presets = QHBoxLayout()
        presets.setSpacing(6)
        presets.setContentsMargins(0, 0, 8, 0)
        for name in self.PRESETS:
            b = QPushButton(name)
            b.setObjectName("preset")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, n=name: self._apply_preset(n))
            presets.addWidget(b, 1)
        v.addLayout(presets)

        specs = [
            ("Speed", "inside phrases", "wpm", 10, 250, 1, "{:.0f} WPM", 90),
            ("Phrase pause", "between phrases", "phrase_pause", 0, 5, 0.1, "{:.1f} s", 1.0),
            ("Phrase length", "words per phrase", "phrase_len", 2, 20, 1, "{:.0f} words", 7),
            ("Word rhythm", "short / frequent = fast", "word_rhythm", 0, 100, 1, "{:.0f}%", 70),
            ("Rhythm variation", "timing randomness", "variation", 0, 100, 1, "{:.0f}%", 40),
            ("Typo rate", "fixed by backspace", "typos", 0, 10, 0.5, "{:.1f}%", 2),
            ("Hesitations", "random stops", "pauses", 0, 10, 0.5, "{:.1f}%", 1),
            ("Keyboard dynamics", "near/far keys", "dynamics", 0, 100, 1, "{:.0f}%", 70),
            ("Start countdown", "before it starts", "countdown", 2, 15, 1, "{:.0f} s", 5),
        ]
        scroll = QScrollArea()
        scroll.setObjectName("settingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setStyleSheet("background: transparent;")
        inner = QWidget()
        inner.setObjectName("scrollInner")
        il = QVBoxLayout(inner)
        il.setContentsMargins(0, 4, 8, 0)
        il.setSpacing(14)
        self.sliders = {}
        for title, hint, key, lo, hi, step, fmt, default in specs:
            sl = SettingSlider(title, hint, lo, hi, step, fmt, default)
            self.sliders[key] = sl
            il.addWidget(sl)
        il.addStretch(1)
        scroll.setWidget(inner)
        v.addWidget(scroll, 1)
        return card

    def _build_footer(self):
        footer = QWidget()
        v = QVBoxLayout(footer)
        v.setContentsMargins(24, 16, 24, 20)
        v.setSpacing(14)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        v.addWidget(self.progress)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        self.status = QLabel()
        self.status.setObjectName("status")
        row.addWidget(self.dot)
        row.addSpacing(2)
        row.addWidget(self.status)
        row.addStretch(1)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.pause_btn.setEnabled(False)
        self.stop_btn = QPushButton("Stop")
        self.stop_btn.setObjectName("danger")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.clicked.connect(self.stop)
        self.stop_btn.setEnabled(False)
        self.start_btn = QPushButton("Start typing")
        self.start_btn.setObjectName("primary")
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_btn.clicked.connect(self.start)
        row.addWidget(self.pause_btn)
        row.addWidget(self.stop_btn)
        row.addWidget(self.start_btn)
        v.addLayout(row)
        return footer

    # ------------------------------------------------------------ helpers
    def _set_status(self, msg, kind="idle"):
        color = {"idle": MUTED, "run": ACCENT, "ok": SUCCESS, "warn": WARN,
                 "error": DANGER}[kind]
        self.status.setText(msg)
        self.status.setStyleSheet(f"color: {TEXT if kind != 'idle' else MUTED};")
        self.dot.setStyleSheet(f"background: {color}; border-radius: 5px;")

    def _set_running(self, running):
        self.start_btn.setEnabled(not running)
        self.start_btn.setText("Typing..." if running else "Start typing")
        self.stop_btn.setEnabled(running)
        self.pause_btn.setEnabled(running)
        if not running:
            self.pause_btn.setText("Pause")

    @staticmethod
    def _fmt_time(secs):
        secs = int(round(secs))
        if secs < 60:
            return f"{secs}s"
        if secs < 3600:
            return f"{secs // 60}m {secs % 60:02d}s"
        return f"{secs // 3600}h {(secs % 3600) // 60:02d}m"

    def _cfg(self):
        cfg = {k: sl.value() for k, sl in self.sliders.items()}
        cfg["countdown"] = int(cfg["countdown"])
        cfg["phrase_len"] = int(cfg["phrase_len"])
        return cfg

    def _update_stats(self, *_):
        if hasattr(self, "_stats_timer"):
            self._stats_timer.start()

    def _update_stats_now(self):
        if not hasattr(self, "sliders"):
            return
        content = prepare_text(self.text.toPlainText(), self.join_check.isChecked())
        chars, words = len(content), len(content.split())
        if chars:
            eta = self._fmt_time(estimate_seconds(content, self._cfg()))
            self.stats.setText(f"{chars:,} characters  |  {words:,} words  |  ~{eta}")
        else:
            self.stats.setText("0 characters")

    def _paste(self):
        clip = QApplication.clipboard().text()
        if not clip:
            self._set_status("Clipboard is empty", "warn")
            return
        self.text.insertPlainText(clip)
        self.text.setFocus()

    def _load_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open text file", "",
                                              "Text files (*.txt *.md);;All files (*)")
        if path:
            with open(path, encoding="utf-8", errors="replace") as f:
                self.text.setPlainText(f.read())

    def _apply_preset(self, name):
        for key, val in self.PRESETS[name].items():
            self.sliders[key].set_value(val)

    # ------------------------------------------------------------ control
    def _on_key(self, key):          # runs in the pynput thread
        if not (self.worker and self.worker.isRunning()):
            return
        if key == keyboard.Key.esc:
            self.worker.stop()
        elif key == keyboard.Key.f9:
            self.worker.toggle_pause(from_hotkey=True)

    def stop(self):
        if self.worker:
            self.worker.stop()

    def toggle_pause(self):
        if self.worker and self.worker.isRunning():
            self.worker.toggle_pause(from_hotkey=False)

    def _on_worker_finished(self):
        self._set_running(False)

    def _on_paused(self, paused):
        self.pause_btn.setText("Resume" if paused else "Pause")

    def start(self):
        if self.worker and self.worker.isRunning():
            return
        content = prepare_text(self.text.toPlainText(), self.join_check.isChecked())
        if not content.strip():
            self._set_status("Enter some text first", "error")
            return
        cfg = self._cfg()   # snapshot for the worker thread
        self.worker = TypingWorker(content, cfg)
        self.worker.status.connect(self._set_status)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.paused_changed.connect(self._on_paused)
        self.worker.finished.connect(self._on_worker_finished)
        self.progress.setValue(0)
        self._set_running(True)
        self.worker.start()

    # ------------------------------------------------- window management
    def toggle_maximize(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def changeEvent(self, e):
        if e.type() == QEvent.Type.WindowStateChange and hasattr(self, "titlebar"):
            maxed = self.isMaximized()
            m = 0 if maxed else self.EDGE
            self.outer.setContentsMargins(m, m, m, m)
            self.titlebar.btn_max.set_kind("restore" if maxed else "max")
        super().changeEvent(e)

    def _edges_at(self, pos):
        edges = Qt.Edge(0)
        if self.isMaximized() or self.isFullScreen():
            return edges
        m = self.EDGE
        if pos.x() < m:
            edges |= Qt.Edge.LeftEdge
        if pos.x() >= self.width() - m:
            edges |= Qt.Edge.RightEdge
        if pos.y() < m:
            edges |= Qt.Edge.TopEdge
        if pos.y() >= self.height() - m:
            edges |= Qt.Edge.BottomEdge
        return edges

    def mouseMoveEvent(self, e):
        edges = self._edges_at(e.position().toPoint())
        L, R = bool(edges & Qt.Edge.LeftEdge), bool(edges & Qt.Edge.RightEdge)
        T, B = bool(edges & Qt.Edge.TopEdge), bool(edges & Qt.Edge.BottomEdge)
        if (L and T) or (R and B):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif (R and T) or (L and B):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif L or R:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif T or B:
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            edges = self._edges_at(e.position().toPoint())
            if edges:
                self.windowHandle().startSystemResize(edges)
                return
        super().mousePressEvent(e)

    def closeEvent(self, e):
        if self.worker and self.worker.isRunning():
            self.worker.stop()
            self.worker.wait(2000)
        try:
            self.listener.stop()
        except Exception:
            pass
        super().closeEvent(e)


def main():
    if sys.platform == "win32":
        try:  # own taskbar identity instead of being grouped under python.exe
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("TypingEmulator.App")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setApplicationName("Typing Emulator")

    families = set(QFontDatabase.families())
    for fam in ("Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Helvetica Neue",
                "Inter", "Ubuntu", "Noto Sans"):
        if fam in families:
            app.setFont(QFont(fam, 10))
            break

    icon = QIcon()
    for size in (16, 32, 48, 64, 128, 256):
        icon.addPixmap(logo_pixmap(size))
    app.setWindowIcon(icon)
    app.setStyleSheet(QSS)

    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
