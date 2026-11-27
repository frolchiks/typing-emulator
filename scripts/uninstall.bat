@echo off
setlocal
set "DEST=%LOCALAPPDATA%\TypingEmulator"

echo Removing Typing Emulator...
powershell -NoProfile -ExecutionPolicy Bypass -Command "foreach($d in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){ Remove-Item -LiteralPath ($d+'\Typing Emulator.lnk') -ErrorAction SilentlyContinue }"

rem The app folder holds this very script, so delete it from a separate process after we exit.
start "" /min cmd /s /c "ping -n 5 127.0.0.1 >nul & rmdir /s /q "%DEST%""
echo Done. The app folder will be removed in a few seconds.
ping -n 2 127.0.0.1 >nul
endlocal
exit /b 0
