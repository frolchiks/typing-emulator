#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/.."
python3 -m pip install --upgrade pip pynput PySide6 pyinstaller
python3 -m PyInstaller --noconfirm --onefile --windowed --name TypingEmulator typing_emulator.py
echo "Done! Output is in the dist/ folder."
