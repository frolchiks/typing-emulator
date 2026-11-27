# Typing Emulator

Human-like typing emulator for any text field: variable speed, natural pauses, realistic typos with corrections. Cross-platform, PySide6 + pynput.

**English** | [Русский](README.ru.md)

![Typing Emulator](docs/screenshot.png)

Paste your text, press **Start typing**, click into the target document (Google Docs, a browser, an editor, ...) and the app types it for you the way a person would.

## Features

- **Natural rhythm.** Short and frequent words are typed faster, long and rare ones slower. Speed varies randomly around the base WPM.
- **Phrase pauses.** Short breaks after commas, longer ones after sentences and paragraphs, and breaks inside very long phrases.
- **Keyboard-aware timing.** Neighbouring keys are quick, distant keys and rare symbols are slower, Shift costs extra time. Works for Latin and Cyrillic layouts.
- **Typos that get fixed.** A neighbouring key is hit by mistake, the app "notices", presses Backspace and types the right letter.
- **Random hesitations** and an adjustable start countdown.
- **Layout-independent input** for characters like `ö`, `ä`, `é`: they are typed by Unicode code, so the active keyboard layout does not matter (Windows).
- **Reliable control keys.** Enter, Tab and Backspace are sent as real key events with a short hold time, which browser editors such as Google Docs expect (Windows).
- **Pause / resume / stop** from the window or with hotkeys.
- **Presets:** Relaxed, Natural, Fast, Steady (constant speed, no typos).

## Install

Requires Python 3.9 - 3.13.

**Windows**

Run `scripts\install.bat`. It creates a virtual environment, installs the dependencies (PySide6 is about 200 MB), and adds *Typing Emulator* shortcuts to the Desktop and Start menu.

**macOS / Linux**

```bash
bash scripts/install.sh
typing-emulator
```

**Manually**

```bash
pip install -r requirements.txt
python typing_emulator.py
```

## Usage

1. Paste or load your text.
2. Pick a preset or tune the sliders.
3. Press **Start typing**.
4. During the countdown, click into the target document so the cursor is blinking there.

| Key | Action |
| --- | --- |
| `Esc` | Stop typing |
| `F9` | Pause / resume |

"Line breaks become spaces" (under the text box) turns a single line break into a space, which is handy for wrapped text. Blank lines still start a new paragraph. Turn it off to type every line break as Enter.

### Settings

| Setting | What it does |
| --- | --- |
| Speed | Base typing speed inside a phrase (WPM) |
| Phrase pause | Length of breaks between phrases |
| Phrase length | Average number of words per phrase |
| Word rhythm | How much word length and frequency affect speed |
| Rhythm variation | Randomness of the timing |
| Typo rate | Chance of a typo that is then corrected |
| Hesitations | Chance of a random stop |
| Keyboard dynamics | How much key distance and rare symbols affect timing |
| Start countdown | Seconds before typing starts |

## Build a standalone executable

```bash
# Windows
scripts\build_windows.bat

# macOS / Linux
bash scripts/build_mac_linux.sh
```

The result is placed in `dist/`.

## Notes and limitations

- **macOS:** grant *Accessibility* and *Input Monitoring* permissions to the terminal or app, otherwise nothing will be typed.
- **Linux:** works on X11 only. `pynput` does not work under Wayland.
- **Antivirus:** executables built with PyInstaller are sometimes flagged by antivirus software or SmartScreen. Running from source avoids this.
- Some apps (games, remote desktops, elevated windows) may ignore simulated input.

## Responsible use

This tool is meant for demos, testing, accessibility and automation of your own work. Do not use it where automated input or assisted writing is prohibited, such as exams or assignments with rules against it. You are responsible for how you use it.

## License

[MIT](LICENSE)
