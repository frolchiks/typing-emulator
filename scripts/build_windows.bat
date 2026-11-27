@echo off
cd /d "%~dp0.."
echo === Building TypingEmulator.exe ===
python --version >nul 2>&1 || (echo Python not found. Install it from python.org and check "Add to PATH" & pause & exit /b 1)
python -m pip install --upgrade pip pynput PySide6 pyinstaller || (echo Install failed & pause & exit /b 1)
python -m PyInstaller --noconfirm --onefile --windowed --name TypingEmulator typing_emulator.py || (echo Build failed & pause & exit /b 1)
echo.
echo Done! Output: dist\TypingEmulator.exe
pause
