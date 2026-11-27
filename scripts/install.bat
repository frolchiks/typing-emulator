@echo off
setlocal
title Typing Emulator - Setup
set "APP=TypingEmulator"
set "DEST=%LOCALAPPDATA%\%APP%"
set "SRC=%~dp0"
set "ROOT=%~dp0..\"
set "PY="

echo ==============================================
echo   Typing Emulator - Installer
echo ==============================================
echo.

if not exist "%ROOT%typing_emulator.py" goto nosrc

python --version >nul 2>&1 && set "PY=python"
if not defined PY py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY goto nopython

echo [1/4] Creating install folder: %DEST%
mkdir "%DEST%" 2>nul

echo [2/4] Creating virtual environment...
%PY% -m venv "%DEST%\venv"
if errorlevel 1 goto fail

echo [3/4] Installing dependencies (PySide6 + pynput, ~200 MB, please wait)...
"%DEST%\venv\Scripts\python.exe" -m pip install --upgrade pip pynput PySide6
if errorlevel 1 goto fail

copy /y "%ROOT%typing_emulator.py" "%DEST%\" >nul
copy /y "%SRC%uninstall.bat" "%DEST%\" >nul

echo [4/4] Creating shortcuts...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$q=[char]34; $w=New-Object -ComObject WScript.Shell; foreach($d in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){ $s=$w.CreateShortcut($d+'\Typing Emulator.lnk'); $s.TargetPath='%DEST%\venv\Scripts\pythonw.exe'; $s.Arguments=$q+'%DEST%\typing_emulator.py'+$q; $s.WorkingDirectory='%DEST%'; $s.Description='Typing Emulator'; $s.Save() }"

echo.
echo Done! Shortcut "Typing Emulator" created on Desktop and in Start Menu.
echo To uninstall run: %DEST%\uninstall.bat
echo.
choice /c YN /m "Launch now"
if errorlevel 2 goto end
start "" "%DEST%\venv\Scripts\pythonw.exe" "%DEST%\typing_emulator.py"
goto end

:nosrc
echo typing_emulator.py not found in the folder above install.bat.
goto fail2
:nopython
echo Python not found. Install Python 3.9+ from https://python.org
echo and check "Add python.exe to PATH" (Python 3.9 - 3.13 recommended). Then run this installer again.
goto fail2
:fail
echo Installation error (check your internet connection).
:fail2
echo.
pause
exit /b 1
:end
endlocal
